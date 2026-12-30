"""Opens a GitHub pull request that raises one package in a service's own manifest.

Only what can be edited safely as text is: version pins in requirements*.txt and package.json.
Lockfiles are never rewritten here (that takes the package manager): the pull request says they must
be regenerated.
"""

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
import structlog
from fastapi import HTTPException
from packaging.requirements import InvalidRequirement, Requirement
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Member
from app.config import settings
from app.database import SessionLocal
from app.services import cache, github, github_import, http, upgrade
from app.services.manifest_parser import INCLUDE, is_lockfile, normalize_pypi
from app.services.queries import (
    Rows,
    open_vuln_rows,
    require_service,
    rows,
    version_key,
)
from app.services.teams import require_admin, require_repo_write

log = structlog.get_logger()
ECOSYSTEMS = ("pypi", "npm")
BRANCH_PREFIX = "dephgraph/service-"  # only branches named like this are ours to delete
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


@dataclass
class Upgrade:
    package_id: int
    package: str
    ecosystem: str
    version: str
    vulns: list[str]
    first: str  # the lowest version that fixes them


def _fixes(u: Upgrade) -> str:
    text = "\n".join(f"- [{v}](https://osv.dev/vulnerability/{v})" for v in u.vulns)
    if u.first != u.version:
        text += f"\n\n(`{u.first}` fixes these but has known vulnerabilities of its own)"
    return text


def _body(
    upgrades: list[Upgrade],
    skipped: list[dict[str, str]],
    manual: list[str],
    conflicts: list[str] | None,
) -> str:
    text = "\n\n".join(
        f"Raises `{u.package}` to `{u.version}`, the version that fixes:\n\n{_fixes(u)}"
        for u in upgrades
    )
    if skipped:
        text += "\n\n**Not changed by this pull request:**\n\n" + "\n".join(
            f"- `{s['package']}`: {s['reason']}" for s in skipped
        )
    if manual:
        files = ", ".join(f"`{name}`" for name in manual)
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


async def saved_prs(session: AsyncSession, team_id: int) -> Rows | None:
    """The team's saved fix pull requests; None when the table is not there yet (API deployed before
    migration 021). The savepoint keeps the caller's transaction usable.

    A merged one is OUTDATED once the service was deployed again after the merge: a finding that is
    still open then came back later, and needs a new pull request."""
    try:
        async with session.begin_nested():
            return await rows(
                session,
                "SELECT f.service_id, f.package_id, f.to_version, f.branch, f.pr_number, f.url, "
                "CASE WHEN f.state = 'MERGED' AND EXISTS (SELECT 1 FROM deployment d "
                "WHERE d.service_id = f.service_id AND d.environment = 'production' "
                "AND d.deployed_at > f.closed_at) THEN 'OUTDATED' ELSE f.state END AS state "
                "FROM fix_pull_request f JOIN service s ON s.service_id = f.service_id "
                "WHERE s.team_id = :t",
                t=team_id,
            )
    except ProgrammingError as e:
        if getattr(e.orig, "sqlstate", None) != "42P01":  # undefined_table
            raise
        log.warning("fix_pr_table_missing", team_id=team_id)
        return None


def _closed_branches(saved: Rows) -> set[str]:
    """Branches of ours whose saved pull requests are all over: closed without a merge, or outdated."""
    live = {p["branch"] for p in saved if p["state"] in ("OPEN", "MERGED")}
    return {p["branch"] for p in saved if p["branch"].startswith(BRANCH_PREFIX)} - live


async def _service(
    session: AsyncSession, member: Member, service_id: int
) -> tuple[int, dict[str, Any], Rows, Rows]:
    """(team id, service, the team's open findings, its saved pull requests) after the team admin
    check."""
    async with session.begin():
        team_id = (await require_service(session, service_id, member))["team_id"]
        await require_admin(session, member, team_id)
        (svc,) = await rows(
            session,
            "SELECT repo_url, root_path, github_installation_id FROM service WHERE service_id = :s",
            s=service_id,
        )
        found = await open_vuln_rows(session, team_id)
        return team_id, svc, found, await saved_prs(session, team_id) or []


async def _write_token(
    client: httpx.AsyncClient,
    session: AsyncSession,
    member: Member,
    repo: str,
    svc: dict[str, Any],
) -> str:
    """A token to write to `repo`, only for a caller whose own GitHub account may write to it."""
    token = await github.repo_token(client, repo, PERMISSIONS, svc["github_installation_id"])
    if token is None:
        raise HTTPException(
            409,
            f"DephGraph may not write to {repo} yet: accept the GitHub App's request for "
            "contents and pull request access, then try again",
        )
    await require_repo_write(client, session, member, repo, token)
    return token


async def _targets(
    found: Rows, packages: set[int]
) -> dict[int, tuple[upgrade.Target, str, str, str]]:
    """package id -> (safe target, name, ecosystem, first fix), asked from OSV afresh. From the
    findings of the whole team, like the plan: both must name the same version."""
    by_pkg: dict[int, Rows] = {}
    for r in found:
        if r["package_id"] in packages and r["fixed_in"]:
            by_pkg.setdefault(r["package_id"], []).append(r)
    keys = {p: (rs[0]["ecosystem"], rs[0]["package_name"]) for p, rs in by_pkg.items()}
    first = {keys[p]: upgrade.first_fix(rs) for p, rs in by_pkg.items()}
    known = {
        key: {r["osv_id"] for r in found if (r["ecosystem"], r["package_name"]) == key}
        for key in first
    }
    targets = await upgrade.safe_targets(first, known, fresh=True)
    return {p: (targets[k], k[1], k[0], first[k]) for p, k in keys.items()}


def _refusal(package: str, target: upgrade.Target) -> tuple[int, str] | None:
    """Why `target` may not be written to a manifest, as (status, reason)."""
    version = target.version
    if not VERSION.fullmatch(version):
        return 422, "The fixed version is not one that can be written to a manifest"
    if not target.checked and settings.gate_live_lookup:
        return 503, f"Could not check {package} {version} for vulnerabilities. Try again later."
    if target.vulns:
        more = f" and {len(target.vulns) - 3} more" if len(target.vulns) > 3 else ""
        return 422, (
            f"No safe version of {package} found: {version} still has "
            f"{', '.join(target.vulns[:3])}{more}"
        )
    return None


async def open_pr(
    session: AsyncSession, member: Member, service_id: int, package_id: int
) -> dict[str, Any]:
    """{"url", "created", "needs_lockfile"}. HTTPException with a readable reason when impossible."""
    team_id, svc, found, saved = await _service(session, member, service_id)
    hits = [
        r
        for r in found
        if r["package_id"] == package_id and r["service_id"] == service_id and r["fixed_in"]
    ]
    if not hits:
        raise HTTPException(404, "Nothing to fix: no open vulnerability of this package has a fix")
    repo = github.full_name(svc["repo_url"])
    if repo is None or hits[0]["ecosystem"] not in ECOSYSTEMS:
        raise HTTPException(422, "Fix pull requests need a GitHub repository and pip or npm")
    if not github.configured():
        raise HTTPException(503, "The GitHub App is not configured")
    async with httpx.AsyncClient(timeout=15) as client:
        token = await _write_token(client, session, member, repo, svc)
        target, package, ecosystem, first = (await _targets(found, {package_id}))[package_id]
        if refusal := _refusal(package, target):
            raise HTTPException(*refusal)
        vulns = sorted({r["osv_id"] for r in hits})
        item = Upgrade(package_id, package, ecosystem, target.version, vulns, first)
        slug = re.sub(r"[^A-Za-z0-9.-]+", "-", f"{package}-{target.version}").strip("-.")
        branch = f"{BRANCH_PREFIX}{service_id}-{slug}"
        result = await _open(
            client, repo, token, svc["root_path"], branch, [item], _closed_branches(saved)
        )
    await _record(session, team_id, service_id, result)
    return result


async def open_service_pr(session: AsyncSession, member: Member, service_id: int) -> dict[str, Any]:
    """One pull request that raises every package of the service that can be raised safely; the rest
    is listed in "skipped" with the reason. A package with an open fix pull request, or a merged one
    to the same version, is left out."""
    team_id, svc, found, saved = await _service(session, member, service_id)
    mine: dict[int, Rows] = {}
    for r in found:
        if r["service_id"] == service_id:
            mine.setdefault(r["package_id"], []).append(r)
    if not any(r["fixed_in"] for rs in mine.values() for r in rs):
        raise HTTPException(404, "Nothing to fix: no open vulnerability of this service has a fix")
    repo = github.full_name(svc["repo_url"])
    if repo is None:
        raise HTTPException(422, "Fix pull requests need a GitHub repository and pip or npm")
    if not github.configured():
        raise HTTPException(503, "The GitHub App is not configured")
    skipped: list[dict[str, str]] = []
    eligible: set[int] = set()
    for pid, rs in mine.items():
        if not any(r["fixed_in"] for r in rs):
            reason = "no fixed version yet"
        elif rs[0]["ecosystem"] not in ECOSYSTEMS:
            reason = "only pip and npm manifests can be edited"
        elif not any(r["is_direct"] for r in rs):
            reason = "transitive: it comes in through another package"
        else:
            eligible.add(pid)
            continue
        skipped.append({"package": rs[0]["package_name"], "reason": reason})
    async with httpx.AsyncClient(timeout=15) as client:
        token = await _write_token(client, session, member, repo, svc)
        items = []
        for pid, (target, package, ecosystem, first) in (await _targets(found, eligible)).items():
            if pr := next(
                (
                    p
                    for p in saved
                    if (p["service_id"], p["package_id"]) == (service_id, pid)
                    and (
                        p["state"] == "OPEN"
                        or (p["state"], p["to_version"]) == ("MERGED", target.version)
                    )
                ),
                None,
            ):
                reason = f"already in PR #{pr['pr_number']}"
                skipped.append({"package": package, "reason": reason, "url": pr["url"]})
                continue
            if refusal := _refusal(package, target):
                skipped.append({"package": package, "reason": refusal[1]})
                continue
            vulns = sorted({r["osv_id"] for r in mine[pid] if r["fixed_in"]})
            items.append(Upgrade(pid, package, ecosystem, target.version, vulns, first))
        if not items:
            raise HTTPException(422, _nothing(skipped))
        items.sort(key=lambda u: (u.ecosystem, u.package))
        # The same upgrades give the same branch, so asking twice finds the same pull request.
        wanted = "\n".join(f"{u.ecosystem}:{u.package}@{u.version}" for u in items)
        digest = hashlib.sha256(wanted.encode()).hexdigest()[:12]
        branch = f"{BRANCH_PREFIX}{service_id}-all-{digest}"
        result = await _open(
            client,
            repo,
            token,
            svc["root_path"],
            branch,
            items,
            _closed_branches(saved),
            skipped,
        )
    await _record(session, team_id, service_id, result)
    return result


def _nothing(skipped: list[dict[str, str]]) -> str:
    return "Nothing can be fixed automatically. " + "; ".join(
        f"{s['package']}: {s['reason']}" for s in skipped
    )


async def _record(
    session: AsyncSession, team_id: int, service_id: int, result: dict[str, Any]
) -> None:
    """Remember the pull request of every package it covers (result["branch"], ["number"]).

    Never raises on a database error: the pull request exists on GitHub by now.
    """
    try:
        async with session.begin():
            await session.execute(
                text(
                    "INSERT INTO fix_pull_request (service_id, package_id, to_version, branch, "
                    "pr_number, url) VALUES (:s, :p, :v, :b, :n, :u) "
                    "ON CONFLICT (service_id, package_id, to_version) DO UPDATE SET "
                    "branch = excluded.branch, pr_number = excluded.pr_number, url = excluded.url, "
                    "state = 'OPEN', closed_at = NULL, state_at = NULL"
                ),
                [
                    {
                        "s": service_id,
                        "p": p["package_id"],
                        "v": p["to_version"],
                        "b": result["branch"],
                        "n": result["number"],
                        "u": result["url"],
                    }
                    for p in result["packages"]
                ],
            )
    except (SQLAlchemyError, OSError) as e:
        log.warning("fix_pr_record_failed", url=result["url"], error=str(e))
        return
    await cache.bump([team_id])


def is_fix_pr(payload: dict[str, Any]) -> bool:
    """Whether a pull_request delivery is about a branch this module names."""
    ref = (payload["pull_request"].get("head") or {}).get("ref")
    return str(ref).startswith(BRANCH_PREFIX)


async def record_state(payload: dict[str, Any]) -> int:
    """Apply a closed / reopened delivery to the saved pull request; the number of rows changed.

    The repository's services are found as for a push (repository id first, so a rename still
    matches), then the row by pull request number and branch. A merge is final, and a delivery older
    than the last one applied (a retry) changes nothing.
    """
    pr, repo = payload["pull_request"], payload["repository"]
    if payload["action"] == "reopened":
        state = "OPEN"
    else:
        state = "MERGED" if pr.get("merged") else "CLOSED"
    at = pr.get("updated_at")
    html_url = str(repo.get("html_url", ""))
    install_id = (payload.get("installation") or {}).get("id")
    async with SessionLocal() as session:
        services = await github_import._services(session, repo.get("id"), html_url, install_id)
        ids = [s["service_id"] for s in services]
        if not ids:
            return 0
        await github_import.follow_rename(session, ids, repo.get("id"), html_url)
        async with session.begin():
            changed = await rows(
                session,
                "UPDATE fix_pull_request f SET state = CAST(:state AS varchar), url = :url, "
                "state_at = CAST(:at AS timestamptz), closed_at = CASE WHEN "
                "CAST(:state AS varchar) = 'OPEN' THEN NULL ELSE CAST(:at AS timestamptz) END "
                "FROM service s WHERE s.service_id = f.service_id AND f.service_id = ANY(:ids) "
                "AND f.pr_number = :number AND f.branch = :branch "
                "AND f.state <> 'MERGED' AND (f.state_at IS NULL OR f.state_at <= :at) "
                "RETURNING s.team_id",
                state=state,
                url=pr["html_url"],
                ids=ids,
                number=pr["number"],
                branch=pr["head"]["ref"],
                at=datetime.fromisoformat(at) if at else datetime.now().astimezone(),
            )
    await cache.bump({r["team_id"] for r in changed})
    return len(changed)


async def _included_pin(
    client: httpx.AsyncClient,
    repo: str,
    token: str,
    root_path: str,
    files: list[tuple[str, str, str]],
    head: str,
    package: str,
    version: str,
) -> str | None:
    """The file pulled in with -r / -c that pins `package` below `version`, if one does."""
    included: dict[str, str] = {}
    for name, eco, content in files:
        if eco == "pypi" and name.lower().startswith("requirements"):
            path = f"{root_path.strip('/')}/{name}".lstrip("/")
            await github_import._inline_includes(client, repo, token, path, content, head, included)
    for path, content in included.items():
        try:
            pinned = bump_requirements(content, package, version) is not None
        except ValueError:  # pinned there, in a form only a person can edit
            pinned = True
        if pinned:
            return path
    return None


async def _open(
    client: httpx.AsyncClient,
    repo: str,
    token: str,
    root_path: str,
    branch: str,
    upgrades: list[Upgrade],
    closed: set[str],
    skipped: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Open (or find) the pull request of `branch`. `closed`: branches that may be replaced when
    left over. `skipped` None: a single upgrade, where whatever
    cannot be edited is an error; a list: it is added there and the rest goes ahead."""
    batch = skipped is not None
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
    ecosystems = {u.ecosystem for u in upgrades}
    locks = [n for n, eco, _ in files if eco in ecosystems and is_lockfile(eco, n)]
    done = list(upgrades)  # what the pull request raises

    def result(found: dict[str, Any], created: bool) -> dict[str, Any]:
        return {
            "url": found["html_url"],
            "number": found["number"],
            "branch": branch,
            "created": created,
            "needs_lockfile": bool(locks),
            "packages": [
                {"package_id": u.package_id, "package": u.package, "to_version": u.version}
                for u in done
            ],
            "skipped": skipped or [],
        }

    head_ref = f"{repo.split('/')[0]}:{branch}"

    async def open_already() -> dict[str, Any] | None:
        found = (await call("GET", "/pulls", params={"head": head_ref, "state": "open"})).json()
        return result(found[0], False) if found else None

    if not batch and (pr_open := await open_already()):
        return pr_open

    declares = {"pypi": "requirements", "npm": "package.json"}
    old = {
        name: content
        for name, eco, content in files
        if eco in ecosystems and name.lower().startswith(declares[eco])
    }
    new = dict(old)
    done = []
    for u in upgrades:
        bumped: dict[str, str] = {}
        problem = None
        for name, eco, _ in files:
            if eco != u.ecosystem or name not in new:
                continue
            try:
                text_ = BUMP[eco](new[name], u.package, u.version)
            except ValueError as e:
                problem = f"{name} needs a change by hand: {e}"
                break
            if text_ is not None:
                bumped[name] = text_
        if problem is None and not bumped:
            path = None
            if u.ecosystem == "pypi":
                path = await _included_pin(
                    client, repo, token, root_path, files, head, u.package, u.version
                )
            kind = "requirements.txt" if u.ecosystem == "pypi" else "package.json"
            problem = (
                f"{u.package} is pinned in {path}, an included file. Upgrade it to "
                f"{u.version} there by hand."
                if path
                else f"No {kind} in {repo} pins {u.package} below {u.version}. Upgrade it by hand."
            )
        if problem is None:
            new.update(bumped)
            done.append(u)
        elif skipped is None:
            raise HTTPException(422, problem)
        else:
            skipped.append({"package": u.package, "reason": problem})
    if not done:
        raise HTTPException(422, _nothing(skipped or []))
    if batch and (pr_open := await open_already()):
        return pr_open
    edits = [(name, old[name], new[name]) for name in new if new[name] != old[name]]

    conflicts: list[str] | None = []  # npm installs a second copy instead of refusing
    if any(INCLUDE.match(ln.strip()) for _, was, _ in edits for ln in was.splitlines()):
        conflicts = None  # pins in included files were not read
    else:
        for u in done:
            if u.ecosystem != "pypi":
                continue
            found = await upgrade.pypi_conflicts(
                (c for n, c in new.items() if n.lower().startswith("requirements")), u.package
            )
            if found is None:
                conflicts = None
                break
            conflicts += [c for c in found if c not in conflicts]

    title = (
        f"Upgrade {done[0].package} to {done[0].version}"
        if len(done) == 1
        else f"Upgrade {len(done)} vulnerable packages"
    )

    async def left_over() -> bool:
        """Whether the branch is still exactly what a closed or merged pull request left: commits
        pushed to it since then are someone's work and are never deleted."""
        if branch not in closed:
            return False
        params = {"head": head_ref, "state": "closed"}
        prs = (await call("GET", "/pulls", params=params)).json()
        tip = (await call("GET", f"/git/ref/heads/{branch}")).json()["object"]["sha"]
        return any(p["head"]["sha"] == tip for p in prs)

    new_ref = {"ref": f"refs/heads/{branch}", "sha": head}
    try:
        await call("POST", "/git/refs", json=new_ref)
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 422:
            raise
        if pr_open := await open_already():  # a concurrent request got there first
            return pr_open
        if not await left_over():
            raise HTTPException(
                409,
                f"A fix PR for branch {branch} in {repo} is being opened, or the branch is left "
                "over from a closed PR. Check GitHub before deleting it.",
            ) from None
        await call("DELETE", f"/git/refs/heads/{branch}")
        await call("POST", "/git/refs", json=new_ref)
    try:
        for name, was, now in edits:
            raw = was.encode()
            await call(
                "PUT",
                f"/contents/{f'{root_path}/{name}'.strip('/')}",
                json={
                    "message": title,
                    "content": base64.b64encode(now.encode()).decode(),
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
                "body": _body(done, skipped or [], locks, conflicts),
            },
        )
    except (httpx.HTTPError, HTTPException):
        try:  # leave nothing half done behind, or the next try finds the branch taken
            await call("DELETE", f"/git/refs/heads/{branch}")
        except httpx.HTTPError as e:
            log.warning("fix_pr_cleanup_failed", repo=repo, branch=branch, error=str(e))
        raise
    log.info("fix_pr_opened", repo=repo, branch=branch, packages=len(done))
    return result(pr.json(), True)
