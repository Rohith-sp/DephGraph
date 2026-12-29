"""GitHub App auth, PR file diffs -> added deps, Check Runs."""

import base64
import re
import time
from typing import Any
from urllib.parse import quote

import httpx
import jwt
import structlog

from app.config import settings
from app.services import http
from app.services.manifest_parser import (
    INCLUDE,
    LOCKFILES,
    expand_requirements,
    parse_manifest,
)
from app.services.queries import normalize_repo_url

log = structlog.get_logger()
API = "https://api.github.com"
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
MANIFESTS = {"package.json": "npm", "cargo.toml": "cargo", "go.mod": "go"}
# manifests/lockfiles whose changes we cannot read: the gate says so instead of passing silently
UNPARSED = {"pipfile", "pipfile.lock", "npm-shrinkwrap.json", "go.sum"}
# Files whose '+' lines cannot be parsed alone: diffed as head vs base instead.
FULL_FILE_ECOSYSTEM = {
    "pyproject.toml": "pypi",
    "go.mod": "go",  # `replace` directives change versions of lines the diff never touches
    **{n: eco for n, (eco, _) in LOCKFILES.items()},
}
RAW = {"Accept": "application/vnd.github.raw+json"}
MAX_FILE_CHARS = 1_000_000  # same cap as the ingest upload
MAX_FULL_FILES = 10  # whole-file inspections per PR
MAX_ADDED_PER_FILE = 500
FILES_PER_PAGE = 100
MAX_PR_FILES = 3000  # GitHub's cap on the PR files API
NPM_LINE = re.compile(r'^\s*"[^"]+"\s*:\s*"[^"]*"\s*,?\s*$')


def configured() -> bool:
    return bool(settings.github_app_id and settings.github_private_key_base64)


def app_jwt() -> str:
    pem = base64.b64decode(settings.github_private_key_base64).decode()
    now = int(time.time())
    claims = {"iat": now - 60, "exp": now + 540, "iss": settings.github_app_id}
    return jwt.encode(claims, pem, algorithm="RS256")


async def repo_access(
    client: httpx.AsyncClient, full_name: str
) -> tuple[int, dict[str, Any], str] | None:
    """(installation id, repository, metadata token) when the App is installed on `full_name`.

    Raises httpx.HTTPError when GitHub is unreachable or the installation token cannot be minted.
    """
    r = await http.request(
        client,
        "GET",
        f"{API}/repos/{full_name}/installation",
        headers={**HEADERS, "Authorization": f"Bearer {app_jwt()}"},
    )
    if r.status_code == 404:
        return None
    r.raise_for_status()
    installation = int(r.json()["id"])
    token = await scoped_token(client, installation, full_name, {"metadata": "read"})
    repo = await http.request(
        client,
        "GET",
        f"{API}/repos/{full_name}",
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
    )
    repo.raise_for_status()
    return installation, repo.json(), token


async def user_can_write(
    client: httpx.AsyncClient, full_name: str, token: str, github_user_id: int
) -> bool:
    """Whether GitHub lets that user push to the repository (`token`: metadata read)."""
    headers = {**HEADERS, "Authorization": f"Bearer {token}"}
    # Looked up by id: a login can be renamed and then taken by someone else.
    user = await http.request(client, "GET", f"{API}/user/{github_user_id}", headers=headers)
    if user.status_code == 404:
        return False
    user.raise_for_status()
    role = await http.request(
        client,
        "GET",
        f"{API}/repos/{full_name}/collaborators/{user.json()['login']}/permission",
        headers=headers,
    )
    if role.status_code == 404:
        return False
    role.raise_for_status()
    return role.json().get("permission") in ("write", "admin")  # "maintain" is reported as write


# requirements-dev.txt, test-requirements.txt, requirements/tests.txt & co. are not production
# dependencies. Whole words only: requirements-latest.txt and device.txt are production files.
DEV_MARKERS = frozenset({"dev", "devel", "development", "test", "tests", "testing"})


def is_dev(filename: str) -> bool:
    stem = filename.rsplit("/", 1)[-1].lower().rsplit(".", 1)[0]
    return not DEV_MARKERS.isdisjoint(re.split(r"[^a-z0-9]+", stem))


def ecosystem_of(filename: str) -> str | None:
    base = filename.rsplit("/", 1)[-1].lower()
    in_dir = filename.lower().split("/")[-2:-1] == ["requirements"]  # requirements/prod.txt
    if base.endswith(".txt") and (base.startswith("requirements") or in_dir):
        return "pypi"
    return MANIFESTS.get(base)


def _sibling(pyproject: str, lock: str) -> bool:
    d = lock.rpartition("/")[0]
    return lock.lower().endswith("poetry.lock") and pyproject == f"{d}/pyproject.toml".lstrip("/")


class TooLarge(Exception):
    """A file over MAX_FILE_CHARS: unlike an absent file, it cannot be treated as empty."""


async def _file_at(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], **params: str
) -> str | None:
    """Raw file text, None when absent (404); raises TooLarge over the size cap."""
    r = await http.request(client, "GET", url, headers={**headers, **RAW}, params=params)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    if len(r.text) > MAX_FILE_CHARS:
        raise TooLarge
    return r.text


async def changed_full_file_deps(
    client: httpx.AsyncClient,
    full_name: str,
    f: dict,
    base_sha: str,
    headers: dict[str, str],
    pyproject_url: str | None = None,
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(deps, notes): (ecosystem, name, version) in the head lockfile/pyproject but not the base."""
    filename = f["filename"]
    eco = FULL_FILE_ECOSYSTEM[filename.rsplit("/", 1)[-1].lower()]
    try:
        head = await _file_at(client, f["contents_url"], headers)
        pyproject = await _file_at(client, pyproject_url, headers) if pyproject_url else None
        old_name = f.get("previous_filename", filename)
        base = (
            None
            if f["status"] == "added"
            else await _file_at(
                client, f"{API}/repos/{full_name}/contents/{old_name}", headers, ref=base_sha
            )
        )
    except TooLarge:
        return [], [f"{filename}: too large to inspect, not inspected"]
    except httpx.HTTPError as e:  # one unreadable file must not sink the whole gate
        log.warning("pr_lockfile_unreadable", file=filename, error=str(e))
        return [], [f"{filename}: could not be fetched, not inspected"]
    if head is None:
        return [], [f"{filename}: could not be fetched, not inspected"]
    try:
        new = {
            (p.name, p.version) for p in parse_manifest(eco, head, filename, pyproject=pyproject)
        }
        old = (
            {(p.name, p.version) for p in parse_manifest(eco, base, filename, pyproject=pyproject)}
            if base
            else set()
        )
    except ValueError as e:
        log.warning("pr_manifest_unparseable", file=filename, error=str(e))
        return [], [f"{filename}: could not be parsed, not inspected"]
    added = [(eco, n, v) for n, v in sorted(new - old)]
    if len(added) > MAX_ADDED_PER_FILE:
        return added[:MAX_ADDED_PER_FILE], [
            f"{filename}: {len(added)} new packages, only the first {MAX_ADDED_PER_FILE} inspected"
        ]
    return added, []


def added_deps(filename: str, patch: str) -> list[tuple[str, str, str]]:
    """(ecosystem, name, version) from a diff's '+' lines.

    shortcut: parses added lines in isolation (npm: line-wise JSON, so non-dependency
    `"key": "value"` lines parse too and simply miss the DB). FULL_FILE_ECOSYSTEM files are
    diffed whole in `changed_full_file_deps` instead.
    """
    eco = ecosystem_of(filename)
    if eco is None or eco == "go":
        return []
    lines = [ln[1:] for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    body = {
        "pypi": "\n".join(lines),
        "npm": '{"dependencies":{'
        + ",".join(ln.strip().rstrip(",") for ln in lines if NPM_LINE.match(ln))
        + "}}",
        "cargo": "[dependencies]\n" + "\n".join(lines),
    }[eco]
    try:
        return [(eco, p.name, p.version) for p in parse_manifest(eco, body)]
    except ValueError as e:
        log.warning("pr_manifest_unparseable", file=filename, error=str(e))
        return []


async def included_deps(
    client: httpx.AsyncClient, full_name: str, f: dict, headers: dict[str, str]
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(deps, notes) of the files that '+' lines of a requirements patch newly include."""
    name = f["filename"]
    lines = [ln[1:].strip() for ln in (f.get("patch") or "").splitlines() if ln.startswith("+")]
    includes = [m for ln in lines if (m := INCLUDE.match(ln))]
    if not includes:
        return [], []
    unchecked = [f"{name}: {m[0]} is not inspected" for m in includes]
    ref = httpx.URL(f.get("contents_url", "")).params.get("ref")
    requirements = [m[0] for m in includes if m[1] in ("-r", "--requirement")]
    if not ref or len(requirements) != len(includes):  # new constraints re-pin unseen lines
        return [], unchecked

    async def read(target: str) -> str | None:
        url = f"{API}/repos/{full_name}/contents/{quote(target)}"
        try:
            return await _file_at(client, url, headers, ref=ref)
        except (TooLarge, httpx.HTTPError):
            return None

    content, unread = await expand_requirements("\n".join(requirements), name, read)
    notes = [f"{name}: included {t} could not be read, not inspected" for t in unread]
    try:
        found = [("pypi", p.name, p.version) for p in parse_manifest("pypi", content)]
    except ValueError:
        return [], notes or unchecked
    if len(found) > MAX_ADDED_PER_FILE:
        notes.append(f"{name}: only the first {MAX_ADDED_PER_FILE} included packages inspected")
    return found[:MAX_ADDED_PER_FILE], notes


async def _merge_base(
    client: httpx.AsyncClient, full_name: str, number: int, headers: dict[str, str]
) -> str | None:
    """Merge-base commit of the PR (what GitHub's own diff is against); None (logged) on failure."""
    try:
        pr = await http.request(
            client, "GET", f"{API}/repos/{full_name}/pulls/{number}", headers=headers
        )
        pr.raise_for_status()
        base, head = pr.json()["base"]["sha"], pr.json()["head"]["sha"]
        cmp = await http.request(
            client, "GET", f"{API}/repos/{full_name}/compare/{base}...{head}", headers=headers
        )
        cmp.raise_for_status()
        return cmp.json()["merge_base_commit"]["sha"]
    except (httpx.HTTPError, KeyError, ValueError) as e:
        log.warning("pr_merge_base_failed", pr=number, error=str(e))
        return None


async def pr_added_deps(
    client: httpx.AsyncClient,
    full_name: str,
    number: int,
    token: str | None,
    prefix: str = "",
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(added deps, notes) for files under `prefix` ('' = the whole repo). A note names a changed
    manifest we could not inspect (missing patch, unreadable lockfile): the caller must not let
    such a PR pass silently."""
    headers = {**HEADERS, **({"Authorization": f"Bearer {token}"} if token else {})}
    deps: list[tuple[str, str, str]] = []
    notes: list[str] = []
    full: list[dict] = []
    for page in range(1, MAX_PR_FILES // FILES_PER_PAGE + 1):
        r = await http.request(
            client,
            "GET",
            f"{API}/repos/{full_name}/pulls/{number}/files",
            headers=headers,
            params={"per_page": FILES_PER_PAGE, "page": page},
        )
        r.raise_for_status()
        batch = r.json()
        for f in batch:
            name, patch = f["filename"], f.get("patch")
            if not name.startswith(prefix):  # another service's root_path in a monorepo
                continue
            if f.get("status") == "removed" or is_dev(name):
                continue
            base = name.rsplit("/", 1)[-1].lower()
            if base in FULL_FILE_ECOSYSTEM:
                full.append(f)
            elif base in UNPARSED:
                notes.append(f"{name}: {base} changes are not inspected")
            elif ecosystem_of(name) and patch is None and f.get("changes", 1) > 0:
                notes.append(f"{name}: diff too large for GitHub to include, not inspected")
            else:
                deps.extend(added_deps(name, patch or ""))
                if ecosystem_of(name) == "pypi":
                    found, note = await included_deps(client, full_name, f, headers)
                    deps += found
                    notes += note
        if len(batch) < FILES_PER_PAGE:
            break
    else:
        notes.append(f"PR touches {MAX_PR_FILES}+ files: files beyond GitHub's cap not inspected")
    if full:  # the merge base is only needed for these, so the extra calls are skipped otherwise
        base_sha = await _merge_base(client, full_name, number, headers)
        for f in full[:MAX_FULL_FILES]:
            if base_sha is None:
                notes.append(f"{f['filename']}: merge base unavailable, not inspected")
                continue
            sibling = next(  # poetry.lock 2.0 needs its pyproject.toml to tell dev from main
                (g["contents_url"] for g in full if _sibling(g["filename"], f["filename"])), None
            )
            found, note = await changed_full_file_deps(
                client, full_name, f, base_sha, headers, sibling
            )
            deps += found
            notes += note
        for f in full[MAX_FULL_FILES:]:
            notes.append(f"{f['filename']}: more than {MAX_FULL_FILES} lockfiles, not inspected")
    return list(dict.fromkeys(deps)), notes


async def post_check_run(
    client: httpx.AsyncClient, full_name: str, head_sha: str, token: str, verdict: str, summary: str
) -> None:
    conclusion = {"PASS": "success", "ADVISORY": "neutral", "BLOCK": "failure"}[verdict]
    r = await http.request(
        client,
        "POST",
        f"{API}/repos/{full_name}/check-runs",
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
        json={
            "name": "DephGraph PR Gate",
            "head_sha": head_sha,
            "status": "completed",
            "conclusion": conclusion,
            "output": {"title": f"DephGraph: {verdict}", "summary": summary[:60000]},
        },
    )
    r.raise_for_status()


def full_name(repo_url: str | None) -> str | None:
    """'owner/name' of a github.com repository URL, else None (other hosts, no URL)."""
    m = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)", normalize_repo_url(repo_url or ""))
    return m[1] if m else None


async def scoped_token(
    client: httpx.AsyncClient, installation_id: int, repo: str, permissions: dict[str, str]
) -> str:
    """Installation token limited to `repo` ('owner/name') and `permissions`; raises on failure."""
    r = await http.request(
        client,
        "POST",
        f"{API}/app/installations/{installation_id}/access_tokens",
        headers={**HEADERS, "Authorization": f"Bearer {app_jwt()}"},
        json={"repositories": [repo.split("/", 1)[1]], "permissions": permissions},
    )
    r.raise_for_status()
    return str(r.json()["token"])


async def repo_token(
    client: httpx.AsyncClient,
    repo: str,
    permissions: dict[str, str],
    installation_id: int | None = None,
) -> str | None:
    """Minimal-scope token for `repo` through `installation_id` (looked up from the repo when
    None). None when the App is not configured or not installed there; other failures raise."""
    if not configured():
        return None
    if installation_id is None:
        r = await http.request(
            client,
            "GET",
            f"{API}/repos/{repo}/installation",
            headers={**HEADERS, "Authorization": f"Bearer {app_jwt()}"},
        )
        if r.status_code == 404:
            return None
        r.raise_for_status()
        installation_id = int(r.json()["id"])
    try:
        return await scoped_token(client, installation_id, repo, permissions)
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (404, 422):  # installation removed / repo not selected in it
            return None
        raise
