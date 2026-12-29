"""Imports a service's manifests from GitHub as its production deployment.

Entry points: `import_default_branch` (service created) and `handle` (stored push / installation /
installation_repositories deliveries). Services are matched by GitHub's numeric repository id (the
normalised URL only while a service has none) and, when a service records its installation, only
that installation's events count. Each import claims (service, commit sha) in service_import, so
redeliveries and overlapping triggers ingest a commit once; a push whose commit is no longer the
default branch head is dropped (checked again right before writing, because fetching advisories takes
seconds), so an older delivery can never overwrite a newer import. A commit without any supported
manifest empties the service. A yarn berry
lockfile comes with its workspaces' package.json files. The other files an import read (includes,
workspace manifests) are kept in Mongo `import_sources`, so a push changing one imports again. A
requirements
file is stored with the files it includes (-r/-c) inlined; if a -r file cannot be read, or a lockfile
cannot be parsed, the import
fails and the last one stays (an unread -c is skipped). Files come
from the repo at that sha through a contents:read token and go through the normal ingest path.
"""

import posixpath
from typing import Any
from urllib.parse import quote

import httpx
import structlog
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal, get_mongo
from app.routers.ingest import ingest_many, record_empty
from app.schemas.ingest import IngestRequest
from app.services import alerts, cache, github, http
from app.services.manifest_parser import (
    berry_workspaces,
    expand_requirements,
    is_lockfile,
    parse_manifest,
    unread_requirements,
)
from app.services.queries import REPO_URL_SQL, normalize_repo_url, rows

log = structlog.get_logger()
EVENTS = {"push", "installation", "installation_repositories"}
PERMISSIONS = {"contents": "read"}
COMMIT_CAP = 2048  # GitHub lists at most this many commits in a push payload
STALE_CLAIM_MINUTES = 10
MAX_WORKSPACES = 100  # package.json fetches per yarn berry import


class _IncludeError(Exception):
    """A requirements include or a lockfile cannot be read: recording without it would lose packages."""


class _StaleError(Exception):
    """The branch moved on while this commit was being imported."""


def _ecosystem(name: str) -> str | None:
    """Ecosystem of a manifest, pyproject or lockfile by file name; None for anything else."""
    return github.ecosystem_of(name) or github.FULL_FILE_ECOSYSTEM.get(name.lower())


def _supported(name: str) -> bool:
    return _ecosystem(name) is not None and not github.is_dev(name)


def wanted(event: str, payload: dict[str, Any]) -> bool:
    """Whether a delivery is worth storing; ValueError when malformed."""
    try:
        if event == "installation":
            return payload["action"] == "created"
        if event == "installation_repositories":
            return payload["action"] == "added"
        default = payload["repository"]["default_branch"]
        return payload["ref"] == f"refs/heads/{default}" and not payload.get("deleted")
    except (KeyError, TypeError) as e:
        raise ValueError(f"Malformed {event} payload") from e


async def _services(
    session: AsyncSession, repo_id: int | None, repo_url: str, installation_id: int | None
) -> list[dict[str, Any]]:
    async with session.begin():
        return await rows(
            session,
            "SELECT service_id, team_id, repo_url, root_path, github_installation_id FROM service "
            f"WHERE (github_repo_id = :rid OR (github_repo_id IS NULL AND {REPO_URL_SQL} = :url)) "
            "AND (github_installation_id IS NULL OR github_installation_id = :inst) "
            "ORDER BY service_id",
            rid=repo_id,
            url=normalize_repo_url(repo_url),
            inst=installation_id,
        )


async def follow_rename(
    session: AsyncSession, service_ids: list[int], repo_id: int | None, html_url: str
) -> None:
    """Store a renamed or transferred repository's new URL (matched by repository id): alerts and fix
    PRs use it, and GitHub answers the old one with a redirect we do not follow."""
    if not (service_ids and repo_id and html_url):
        return
    async with session.begin():
        moved = await rows(
            session,
            "UPDATE service s SET repo_url = :u WHERE s.service_id = ANY(:ids) "
            "AND s.github_repo_id = :rid AND s.repo_url IS DISTINCT FROM :u "
            "AND NOT EXISTS (SELECT 1 FROM service o "  # (repo_url, root_path) is unique
            "WHERE o.repo_url = :u AND o.root_path = s.root_path) RETURNING s.team_id",
            ids=service_ids,
            rid=repo_id,
            u=normalize_repo_url(html_url),
        )
    await cache.bump([m["team_id"] for m in moved])


def _touches(payload: dict[str, Any], root_path: str, sources: set[str] | None) -> bool:
    """Whether the push changed a supported manifest directly under root_path, or another file the
    last import read (`sources`; None = never recorded, so any .txt may be one). A payload at
    GitHub's commit cap is incomplete, and a forced push or one without commit details
    (before != after) may have changed anything: all count as touching."""
    commits = payload.get("commits") or []
    if len(commits) >= COMMIT_CAP or payload.get("forced"):
        return True
    if not commits:
        return payload.get("before") != payload.get("after")
    root = root_path.strip("/")
    for c in commits:
        for path in (*c.get("added", ()), *c.get("modified", ()), *c.get("removed", ())):
            directory, _, name = path.rpartition("/")
            if directory == root and _supported(name):
                return True
            if path in sources if sources is not None else name.endswith(".txt"):
                return True
    return False


async def read_files(
    client: httpx.AsyncClient, repo: str, token: str, root_path: str, sha: str
) -> list[tuple[str, str, str]]:
    """(filename, ecosystem, content) of the supported manifests directly under root_path."""
    auth = {**github.HEADERS, "Authorization": f"Bearer {token}"}
    base = f"{github.API}/repos/{repo}/contents"
    r = await http.request(
        client,
        "GET",
        f"{base}/{root_path.strip('/')}".rstrip("/"),
        headers=auth,
        params={"ref": sha},
    )
    if r.status_code == 404:
        return []  # root_path does not exist at this commit
    r.raise_for_status()
    if not isinstance(listing := r.json(), list):
        return []  # root_path is a file
    found = []
    for entry in sorted(listing, key=lambda e: e["name"]):
        name = entry["name"]
        if entry["type"] != "file" or not _supported(name):
            continue
        raw = await http.request(
            client,
            "GET",
            f"{base}/{entry['path']}",
            headers={**auth, "Accept": "application/vnd.github.raw+json"},
            params={"ref": sha},
        )
        raw.raise_for_status()
        found.append((name, str(_ecosystem(name)), raw.text))
    return found


def _sources_of(service_id: int) -> tuple[Any, dict[str, int]]:
    return get_mongo()["import_sources"], {"_id": service_id}


async def _read_sources(service_id: int) -> set[str] | None:
    collection, key = _sources_of(service_id)
    doc = await collection.find_one(key)
    return None if doc is None else set(doc["paths"])


async def _workspace_manifests(
    client: httpx.AsyncClient,
    repo: str,
    token: str,
    root_path: str,
    lockfile: str,
    sha: str,
    sources: set[str],
) -> list[tuple[str, str]]:
    """(path relative to root_path, content) of a yarn berry lockfile's member package.json files.
    A missing or unreadable one is left out: that workspace's dependencies all stay production."""
    auth = {**github.HEADERS, "Authorization": f"Bearer {token}"}
    members = berry_workspaces(lockfile)
    if len(members) > MAX_WORKSPACES:
        # shortcut: members past the cap keep their devDependencies; raise it if a repo needs more
        log.warning("import_workspaces_capped", repo=repo, count=len(members))
    found = []
    for member in members[:MAX_WORKSPACES]:
        name = f"{member}/package.json"
        path = f"{root_path.strip('/')}/{name}".lstrip("/")
        # the lockfile is untrusted: stay inside its own directory
        if posixpath.normpath(name) != name or name.startswith(("/", "../")) or len(name) > 255:
            continue
        sources.add(path)
        url = f"{github.API}/repos/{repo}/contents/{quote(path)}"
        try:
            content = await github._file_at(client, url, auth, ref=sha)
            if content:
                parse_manifest("npm", content, name)
                found.append((name, content))
        except (github.TooLarge, ValueError):
            log.warning("import_workspace_skipped", repo=repo, file=path, sha=sha)
    return found


async def _inline_includes(
    client: httpx.AsyncClient,
    repo: str,
    token: str,
    path: str,
    content: str,
    sha: str,
    included: dict[str, str] | None = None,
    tried: set[str] | None = None,
) -> tuple[str, list[str]]:
    """(requirements text with its -r/-c files inlined, includes that could not be read).
    `included`, when given, collects path -> text of every file read; `tried` every path asked for.
    """
    auth = {**github.HEADERS, "Authorization": f"Bearer {token}"}

    async def read(target: str) -> str | None:
        url = f"{github.API}/repos/{repo}/contents/{quote(target)}"
        if tried is not None:
            tried.add(target)
        try:
            found = await github._file_at(client, url, auth, ref=sha)
        except github.TooLarge:
            return None
        if found is not None and included is not None:
            included[target] = found
        return found

    return await expand_requirements(content, path, read)


async def _head(client: httpx.AsyncClient, repo: str, token: str, branch: str) -> str:
    r = await http.request(
        client,
        "GET",
        f"{github.API}/repos/{repo}/git/ref/heads/{branch}",
        headers={**github.HEADERS, "Authorization": f"Bearer {token}"},
    )
    r.raise_for_status()
    return str(r.json()["object"]["sha"])


async def _import_at(
    session: AsyncSession,
    client: httpx.AsyncClient,
    svc: dict[str, Any],
    repo: str,
    token: str,
    branch: str,
    sha: str,
) -> dict[str, Any]:
    sid = svc["service_id"]

    async def still_head() -> None:
        if await _head(client, repo, token, branch) != sha:
            raise _StaleError(sha)

    async with session.begin():  # atomic claim; a claim older than STALE_CLAIM_MINUTES is retaken
        claimed = await rows(
            session,
            "INSERT INTO service_import (service_id, sha) VALUES (:s, :h) "
            "ON CONFLICT (service_id, sha) DO UPDATE SET started_at = now() "
            "WHERE service_import.status = 'importing' "
            "AND service_import.started_at < now() - make_interval(mins => :m) RETURNING 1 AS ok",
            s=sid,
            h=sha,
            m=STALE_CLAIM_MINUTES,
        )
    if not claimed:
        return {"status": "unchanged", "sha": sha, "manifests": 0, "team_id": svc["team_id"]}
    ingested = 0
    sources: set[str] = set()
    collection, key = _sources_of(sid)
    try:
        bodies = []
        files = await read_files(client, repo, token, svc["root_path"], sha)
        broken: dict[str, str] = {}  # ecosystem -> why its lockfile is unreadable
        locked: set[str] = set()
        for name, ecosystem, content in files:
            if ecosystem == "pypi" and name.lower().endswith(".txt"):
                path = f"{svc['root_path'].strip('/')}/{name}".lstrip("/")
                content, _ = await _inline_includes(
                    client, repo, token, path, content, sha, tried=sources
                )
                if len(content) > github.MAX_FILE_CHARS:
                    raise _IncludeError(f"{path} with its includes is too large")
                if missing := unread_requirements(content):
                    # recording without them would make their vulnerabilities vanish
                    raise _IncludeError(
                        f"{path} includes {', '.join(missing)}, which could not be read"
                    )
            try:
                parse_manifest(ecosystem, content, name)
                # an emptied file is readable, but IngestRequest refuses ""
                bodies.append(
                    IngestRequest(
                        service_id=sid, ecosystem=ecosystem, content=content or "\n", filename=name  # type: ignore[arg-type]
                    )
                )
                if is_lockfile(ecosystem, name):
                    locked.add(ecosystem)
            except (ValueError, ValidationError) as e:
                log.warning("import_manifest_skipped", service=sid, file=name, sha=sha)
                if is_lockfile(ecosystem, name):
                    why = "it is too large" if isinstance(e, ValidationError) else str(e)
                    broken[ecosystem] = f"{name} could not be read: {why}"
                continue
            if name.lower() == "yarn.lock":
                members = await _workspace_manifests(
                    client, repo, token, svc["root_path"], content, sha, sources
                )
                bodies += [
                    IngestRequest(service_id=sid, ecosystem="npm", content=c, filename=n)
                    for n, c in members
                ]
        if unread := [why for eco, why in broken.items() if eco not in locked]:
            # falling back to the manifest would silently drop every transitive dependency
            raise _IncludeError("; ".join(unread))
        imported = {"$set": {"paths": sorted(sources)}, "$unset": {"error": ""}}
        await collection.update_one(key, imported, upsert=True)
        if bodies:  # every readable manifest becomes ONE deployment (a lockfile beats its manifest)
            try:
                await ingest_many(session, bodies, still_head)
                ingested = len(bodies)
            except HTTPException as e:
                if e.status_code != 422:
                    raise  # Mongo/DB trouble: let the delivery be retried
                if e.detail == "No versioned packages found in manifest":
                    await still_head()
                    await record_empty(session, sid)
                log.warning("import_manifests_empty", service=sid, sha=sha)
        elif not files:  # not when a manifest is there but unreadable: then the last import stays
            await still_head()
            await record_empty(session, sid)
        async with session.begin():
            await session.execute(
                text(
                    "UPDATE service_import SET status = 'done' WHERE service_id = :s AND sha = :h"
                ),
                {"s": sid, "h": sha},
            )
    except Exception as e:
        async with session.begin():  # release the claim so the retry starts at once
            await session.execute(
                text(
                    "DELETE FROM service_import WHERE service_id = :s AND sha = :h "
                    "AND status = 'importing'"
                ),
                {"s": sid, "h": sha},
            )
        if isinstance(e, _IncludeError):  # retrying the same commit cannot help
            # a later push that only fixes the included file must import
            add = {"$addToSet": {"paths": {"$each": sorted(sources)}}, "$set": {"error": str(e)}}
            await collection.update_one(key, add, upsert=True)
            log.warning("import_failed", service=sid, sha=sha, error=str(e))
            return {"status": "failed", "error": str(e), "sha": sha, "team_id": svc["team_id"]}
        if isinstance(e, _StaleError):  # the newer commit has its own push delivery
            log.info("import_skipped_stale_push", repo=repo, sha=sha)
            return {"status": "stale", "sha": sha, "manifests": 0, "team_id": svc["team_id"]}
        raise
    return {"status": "imported", "sha": sha, "manifests": ingested, "team_id": svc["team_id"]}


async def _import_default(
    session: AsyncSession, svc: dict[str, Any], installation_id: int | None = None
) -> dict[str, Any]:
    repo = github.full_name(svc["repo_url"])
    if repo is None:
        return {"status": "no_repo"}
    async with httpx.AsyncClient(timeout=15) as client:
        token = await github.repo_token(
            client, repo, PERMISSIONS, svc["github_installation_id"] or installation_id
        )
        if token is None:
            return {"status": "not_installed"}
        info = await http.request(
            client,
            "GET",
            f"{github.API}/repos/{repo}",
            headers={**github.HEADERS, "Authorization": f"Bearer {token}"},
        )
        info.raise_for_status()
        branch = info.json()["default_branch"]
        head = await _head(client, repo, token, branch)
        return await _import_at(session, client, svc, repo, token, branch, head)


async def import_default_branch(session: AsyncSession, service_id: int) -> dict[str, Any]:
    """Import the service's manifests from the head of its repo's default branch.

    `session` must have no open transaction (the service row must already be committed).
    Returns {"status": "imported" | "unchanged" | "stale" | "not_installed" | "no_repo", ...};
    "imported" carries `manifests`, 0 when the repo has none we can read; "not_installed" means the GitHub App cannot read the repo: tell the user to install it. 404 for unknown ids.
    """
    async with session.begin():
        found = await rows(
            session,
            "SELECT service_id, team_id, repo_url, root_path, github_installation_id "
            "FROM service WHERE service_id = :s",
            s=service_id,
        )
    if not found:
        raise HTTPException(404, "Service not found")
    return await _import_default(session, found[0])


async def _push(session: AsyncSession, payload: dict[str, Any]) -> list[dict[str, Any]]:
    repo = payload["repository"]
    installation_id = (payload.get("installation") or {}).get("id")
    matched = await _services(session, repo.get("id"), repo["html_url"], installation_id)
    await follow_rename(
        session, [s["service_id"] for s in matched], repo.get("id"), repo["html_url"]
    )
    services = [
        s
        for s in matched
        if _touches(payload, s["root_path"], await _read_sources(s["service_id"]))
    ]
    results = []
    async with httpx.AsyncClient(timeout=15) as client:
        for svc in services:
            token = await github.repo_token(
                client,
                repo["full_name"],
                PERMISSIONS,
                svc["github_installation_id"] or installation_id,
            )
            if token is None:
                log.info("import_skipped_no_installation", repo=repo["full_name"])
                continue
            if (
                await _head(client, repo["full_name"], token, repo["default_branch"])
                != payload["after"]
            ):
                log.info("import_skipped_stale_push", repo=repo["full_name"], sha=payload["after"])
                results.append({"status": "stale", "team_id": svc["team_id"]})
                continue
            results.append(
                await _import_at(
                    session,
                    client,
                    svc,
                    repo["full_name"],
                    token,
                    repo["default_branch"],
                    payload["after"],
                )
            )
    return results


async def handle(event: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Process a stored delivery (raises -> retried), then raise alerts for the teams it changed."""
    async with SessionLocal() as session:
        if event == "push":
            results = await _push(session, payload)
        else:  # installation (created) lists `repositories`; installation_repositories `..._added`
            installation_id = (payload.get("installation") or {}).get("id")
            added = payload.get(
                "repositories_added" if event == "installation_repositories" else "repositories"
            )
            ids = [r["id"] for r in added or [] if r.get("id")]
            if installation_id and ids:  # a reinstall comes with a new installation id
                async with session.begin():
                    await session.execute(
                        text(
                            "UPDATE service SET github_installation_id = :i "
                            "WHERE github_repo_id = ANY(:ids) "
                            "AND github_installation_id IS DISTINCT FROM :i"
                        ),
                        {"i": installation_id, "ids": ids},
                    )
            results = [
                await _import_default(session, svc, installation_id)
                for repo in added or []
                for svc in await _services(
                    session,
                    repo.get("id"),
                    f"https://github.com/{repo['full_name']}",
                    installation_id,
                )
            ]
    teams = sorted({r["team_id"] for r in results if r["status"] == "imported"})
    if teams:
        await alerts.run(teams)
    return {"services": len(results), "imported": sum(r["status"] == "imported" for r in results)}
