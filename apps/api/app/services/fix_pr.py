"""Opens a GitHub pull request that raises one package in a service's own manifest.

Only what can be edited safely as text is: version pins in requirements*.txt and package.json.
Lockfiles are never rewritten (that takes the package manager), so when there is one the pull
request says it must be regenerated.
"""

import base64
import hashlib
import json
import re
from typing import Any

import httpx
import structlog
from fastapi import HTTPException
from packaging.requirements import InvalidRequirement, Requirement
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Member
from app.config import settings
from app.services import github, github_import, http, upgrade
from app.services.manifest_parser import INCLUDE, is_lockfile, normalize_pypi
from app.services.queries import open_vuln_rows, require_service, rows, version_key
from app.services.teams import require_admin, require_repo_write

log = structlog.get_logger()
ECOSYSTEMS = ("pypi", "npm")
# The App must be granted both; a token with less is refused by GitHub (docs/DEPLOY.md).
PERMISSIONS = {"contents": "write", "pull_requests": "write", "metadata": "read"}
NPM_SPEC = re.compile(r"([\^~]|>=)?\s*\d+\.\d+\.\d+(?:[-+][\w.+-]+)?")
VERSION = re.compile(r"\d[\w.+!-]*")  # advisory data that ends up in a file: nothing but a version
NPM_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies")


def bump_requirements(content: str, name: str, version: str) -> str | None:
    """`content` with every plain pin of `name` below `version` raised to it; None if there is none.

    ValueError when a line exists but cannot be raised safely (hashes, or another bound forbids it).
    """
    out, changed = [], False
    lines = content.splitlines(keepends=True)
    for i, line in enumerate(lines):
        code = re.split(r"\s#", line, maxsplit=1)[0].strip().rstrip("\\").strip()
        try:
            req = Requirement(re.split(r"\s--", code, maxsplit=1)[0]) if code else None
        except InvalidRequirement:
            req = None
        if req is None or normalize_pypi(req.name) != normalize_pypi(name) or not req.specifier:
            out.append(line)
            continue
        if "--hash" in line or (
            line.rstrip().endswith("\\") and "--hash" in "".join(lines[i + 1 : i + 2])
        ):
            raise ValueError(f"{name} is pinned with hashes")
        new = line
        for spec in req.specifier:
            if spec.operator not in ("==", "===", ">=", "~="):
                continue
            if version_key(spec.version.removesuffix(".*")) < version_key(version):
                new = re.sub(
                    rf"({re.escape(spec.operator)}\s*){re.escape(spec.version)}(?![\w.*])",
                    lambda found: found[1] + version,
                    new,
                    count=1,
                )
        if new != line:
            head = re.split(r"\s#|\s--", new, maxsplit=1)[0].strip()
            if not Requirement(head).specifier.contains(version, prereleases=True):
                raise ValueError(f"another version limit on {name} forbids {version}")
            changed = True
        out.append(new)
    return "".join(out) if changed else None


def bump_package_json(content: str, name: str, version: str) -> str | None:
    """`content` with the range of `name` raised to `version` (same prefix, same formatting); None
    if it is not declared below that. ValueError when its range is not a plain version."""
    doc = json.loads(content)
    changed = False
    for section in NPM_SECTIONS:
        spec = (doc.get(section) or {}).get(name)
        if spec is None:
            continue
        if not isinstance(spec, str) or not (m := NPM_SPEC.fullmatch(spec)):
            raise ValueError(f"the range of {name} is not a plain version")
        prefix = m[1] or ""
        if version_key(spec.removeprefix(prefix).strip(), "npm") >= version_key(version, "npm"):
            continue
        new = json.dumps(prefix + version)
        content, n = re.subn(
            rf"({re.escape(json.dumps(name))}\s*:\s*){re.escape(json.dumps(spec))}",
            lambda found, new=new: found[1] + new,
            content,
        )
        changed = changed or n > 0
    if not changed:
        return None
    json.loads(content)  # the edit is textual: refuse to commit a file it broke
    return content


BUMP = {"pypi": bump_requirements, "npm": bump_package_json}


def _body(
    package: str,
    version: str,
    first: str,
    vulns: list[str],
    locks: list[str],
    conflicts: list[str] | None,
) -> str:
    text = f"Raises `{package}` to `{version}`, the version that fixes:\n\n"
    text += "\n".join(f"- [{v}](https://osv.dev/vulnerability/{v})" for v in vulns)
    if first != version:
        text += f"\n\n(`{first}` fixes these but has known vulnerabilities of its own)"
    if locks:
        files = ", ".join(f"`{name}`" for name in locks)
        text += (
            f"\n\n**Before merging:** {files} still has the old version. Check out this branch, run "
            "your package manager's install command and commit the updated lockfile."
        )
    if conflicts:
        text += (
            "\n\n**This will not install yet.** Change these pins on this branch as well:\n\n"
            + "\n".join(f"- {c}" for c in conflicts)
        )
    elif conflicts is None:
        text += "\n\nWhether the other pinned packages accept this version was not checked."
    return text + "\n\nOpened from DephGraph. Run your tests: an upgrade can change behaviour."


async def open_pr(
    session: AsyncSession, member: Member, service_id: int, package_id: int
) -> dict[str, Any]:
    """{"url", "created", "needs_lockfile"}. HTTPException with a readable reason when impossible."""
    async with session.begin():
        team_id = (await require_service(session, service_id, member))["team_id"]
        await require_admin(session, member, team_id)
        (svc,) = await rows(
            session,
            "SELECT repo_url, root_path, github_installation_id FROM service WHERE service_id = :s",
            s=service_id,
        )
        found = [r for r in await open_vuln_rows(session, team_id) if r["package_id"] == package_id]
    fixable = [r for r in found if r["fixed_in"]]
    hits = [r for r in fixable if r["service_id"] == service_id]
    if not hits:
        raise HTTPException(404, "Nothing to fix: no open vulnerability of this package has a fix")
    package, ecosystem = hits[0]["package_name"], hits[0]["ecosystem"]
    vulns = sorted({r["osv_id"] for r in hits})
    repo = github.full_name(svc["repo_url"])
    if repo is None or ecosystem not in ECOSYSTEMS:
        raise HTTPException(422, "Fix pull requests need a GitHub repository and pip or npm")
    if not github.configured():
        raise HTTPException(503, "The GitHub App is not configured")
    async with httpx.AsyncClient(timeout=15) as client:
        token = await github.repo_token(client, repo, PERMISSIONS, svc["github_installation_id"])
        if token is None:
            raise HTTPException(
                409,
                f"DephGraph may not write to {repo} yet: accept the GitHub App's request for "
                "contents and pull request access, then try again",
            )
        await require_repo_write(client, session, member, repo, token)
        # From the findings of the whole team, like the plan: both must name the same version.
        key = (ecosystem, package)
        targets = await upgrade.safe_targets(
            {key: upgrade.first_fix(fixable)}, {key: {r["osv_id"] for r in found}}, fresh=True
        )
        target = targets[key]
        version = target.version
        if not VERSION.fullmatch(version):
            raise HTTPException(
                422, "The fixed version is not one that can be written to a manifest"
            )
        if not target.checked and settings.gate_live_lookup:
            raise HTTPException(
                503, f"Could not check {package} {version} for vulnerabilities. Try again later."
            )
        if target.vulns:
            more = f" and {len(target.vulns) - 3} more" if len(target.vulns) > 3 else ""
            raise HTTPException(
                422,
                f"No safe version of {package} found: {version} still has "
                f"{', '.join(target.vulns[:3])}{more}",
            )
        return await _open(
            client,
            repo,
            token,
            svc["root_path"],
            service_id,
            package,
            ecosystem,
            version,
            vulns,
            upgrade.first_fix(fixable),
        )


async def _open(
    client: httpx.AsyncClient,
    repo: str,
    token: str,
    root_path: str,
    service_id: int,
    package: str,
    ecosystem: str,
    version: str,
    vulns: list[str],
    first: str,
) -> dict[str, Any]:
    base = f"{github.API}/repos/{repo}"
    auth = {**github.HEADERS, "Authorization": f"Bearer {token}"}

    async def call(method: str, path: str, **kw: Any) -> httpx.Response:
        # A repeated write could create a second branch or pull request, so only reads are retried.
        attempts = http.ATTEMPTS if method == "GET" else 1
        r = await http.request(client, method, base + path, headers=auth, attempts=attempts, **kw)
        r.raise_for_status()
        return r

    default = (await call("GET", "")).json()["default_branch"]
    head = (await call("GET", f"/git/ref/heads/{default}")).json()["object"]["sha"]
    files = await github_import.read_files(client, repo, token, root_path, head)
    locks = [n for n, eco, _ in files if eco == ecosystem and is_lockfile(eco, n)]
    slug = re.sub(r"[^A-Za-z0-9.-]+", "-", f"{package}-{version}").strip("-.")
    branch = f"dephgraph/service-{service_id}-{slug}"

    async def open_pr() -> dict[str, Any] | None:
        head_ref = f"{repo.split('/')[0]}:{branch}"
        found = (await call("GET", "/pulls", params={"head": head_ref, "state": "open"})).json()
        if not found:
            return None
        return {"url": found[0]["html_url"], "created": False, "needs_lockfile": bool(locks)}

    if pr_open := await open_pr():
        return pr_open

    edits: list[tuple[str, str, str]] = []
    declares = {"pypi": "requirements", "npm": "package.json"}[ecosystem]
    for name, eco, content in files:
        if eco != ecosystem or not name.lower().startswith(declares):
            continue
        try:
            new = BUMP[ecosystem](content, package, version)
        except ValueError as e:
            raise HTTPException(422, f"{name} needs a change by hand: {e}") from None
        if new is not None:
            edits.append((name, content, new))
    if not edits:
        if ecosystem == "pypi":
            included: dict[str, str] = {}
            for name, eco, content in files:
                if eco == ecosystem and name.lower().startswith(declares):
                    path = f"{root_path.strip('/')}/{name}".lstrip("/")
                    await github_import._inline_includes(
                        client, repo, token, path, content, head, included
                    )
            for path, content in included.items():
                try:
                    pinned = bump_requirements(content, package, version) is not None
                except ValueError:  # pinned there, in a form only a person can edit
                    pinned = True
                if pinned:
                    raise HTTPException(
                        422,
                        f"{package} is pinned in {path}, an included file. Upgrade it to "
                        f"{version} there by hand.",
                    )
        kind = "requirements.txt" if ecosystem == "pypi" else "package.json"
        raise HTTPException(
            422, f"No {kind} in {repo} pins {package} below {version}. Upgrade it by hand."
        )

    conflicts: list[str] | None = []  # npm installs a second copy instead of refusing
    if any(INCLUDE.match(ln.strip()) for _, old, _ in edits for ln in old.splitlines()):
        conflicts = None  # pins in included files were not read
    elif ecosystem == "pypi":
        edited = {name: new for name, _, new in edits}
        conflicts = await upgrade.pypi_conflicts(
            (
                edited.get(n, c)
                for n, eco, c in files
                if eco == ecosystem and n.lower().startswith(declares)
            ),
            package,
        )

    title = f"Upgrade {package} to {version}"
    try:
        await call("POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": head})
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 422:
            raise
        if pr_open := await open_pr():  # a concurrent request got there first
            return pr_open
        raise HTTPException(
            409,
            f"A fix PR for branch {branch} in {repo} is being opened, or the branch is left over "
            "from a closed PR. Check GitHub before deleting it.",
        ) from None
    try:
        for name, old, new in edits:
            raw = old.encode()
            await call(
                "PUT",
                f"/contents/{f'{root_path}/{name}'.strip('/')}",
                json={
                    "message": title,
                    "content": base64.b64encode(new.encode()).decode(),
                    "branch": branch,
                    # git's own id of the file we edited: GitHub refuses if it is not that file
                    "sha": hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest(),
                },
            )
        pr = await call(
            "POST",
            "/pulls",
            json={
                "title": title,
                "head": branch,
                "base": default,
                "body": _body(package, version, first, vulns, locks, conflicts),
            },
        )
    except (httpx.HTTPError, HTTPException):
        try:  # leave nothing half done behind, or the next try finds the branch taken
            await call("DELETE", f"/git/refs/heads/{branch}")
        except httpx.HTTPError as e:
            log.warning("fix_pr_cleanup_failed", repo=repo, branch=branch, error=str(e))
        raise
    log.info("fix_pr_opened", repo=repo, service=service_id, package=package)
    return {"url": pr.json()["html_url"], "created": True, "needs_lockfile": bool(locks)}
