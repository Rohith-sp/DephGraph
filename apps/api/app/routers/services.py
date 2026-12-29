import json
from typing import Any

import httpx
import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pymongo.errors import PyMongoError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentMember, Member, get_current_user
from app.config import settings
from app.database import DbSession, get_mongo
from app.models.mongo import raw_manifests
from app.schemas.analysis import GraphOut, PrunableOut, RisksOut, ServiceOut
from app.schemas.common import BigId, Envelope, ok
from app.schemas.teams import (
    Done,
    ServiceBrief,
    ServiceCreate,
    ServicePatch,
    TokenCreate,
    TokenCreated,
    TokenOut,
)
from app.services import cache, github, github_import, sbom, tokens
from app.services.blast_radius import EDGES_SQL, NODES_SQL
from app.services.cache import cached_json
from app.services.queries import (
    LATEST,
    PRUNABLE_SQL,
    json_rows,
    not_waived,
    require_service,
    rows,
    team_params,
)
from app.services.teams import require_admin, require_repo_write

log = structlog.get_logger()
router = APIRouter(prefix="/services", dependencies=[Depends(get_current_user)], tags=["services"])


def language_sql(deploy_seq: str) -> str:
    """Language of service `s`: the stored one, else derived from the packages of a deployment."""
    return f"""COALESCE(s.language, (
        SELECT string_agg(DISTINCT CASE p.ecosystem WHEN 'npm' THEN 'JavaScript'
                 WHEN 'pypi' THEN 'Python' WHEN 'cargo' THEN 'Rust' WHEN 'go' THEN 'Go' END, ', ')
        FROM resolves_to r JOIN package p ON p.package_id = r.package_id
        WHERE (r.service_id, r.deploy_seq) = (s.service_id, {deploy_seq}))) AS language"""


async def _last_errors(ids: list[int]) -> dict[int, str]:
    """Why each service's last upload or import was refused, where that was recorded."""
    try:
        cursor = await raw_manifests().aggregate(
            [
                {"$match": {"service_id": {"$in": ids}}},
                {"$sort": {"updated_at": -1}},
                {"$group": {"_id": "$service_id", "error": {"$first": "$error"}}},
            ]
        )
        # only refusals (422) were written for the user; a successful upload clears `error`
        found = {
            d["_id"]: d["error"].removeprefix("422: ")
            async for d in cursor
            if (d["error"] or "").startswith("422: ")
        }
        # an import refused before anything was stored (an unreadable include or lockfile)
        refused = get_mongo()["import_sources"].find({"_id": {"$in": ids}, "error": {"$ne": None}})
        async for d in refused:
            found[d["_id"]] = d["error"]
    except PyMongoError as e:
        log.warning("raw_store_unavailable", error=str(e))
        return {}
    return found


@router.get("", response_model=Envelope[list[ServiceOut]])
async def list_services(request: Request, session: DbSession, member: CurrentMember) -> Response:
    complete = True

    async def build() -> str:
        nonlocal complete
        found = await json_rows(
            session,
            f"""
            WITH {LATEST},
            sv AS (
              SELECT l.service_id, r.package_id, r.version_string, v.vuln_id, v.severity
              FROM latest l
              JOIN resolves_to r ON (r.service_id, r.deploy_seq) = (l.service_id, l.deploy_seq)
              LEFT JOIN affects a ON (a.package_id, a.version_string)
                                   = (r.package_id, r.version_string)
                                 AND {not_waived('a.vuln_id', 'l.service_id')}
              LEFT JOIN vulnerability v ON v.vuln_id = a.vuln_id)
            SELECT s.service_id, s.team_id, t.name AS team_name, s.name, s.repo_url, s.root_path,
                   {language_sql("(SELECT l.deploy_seq FROM latest l WHERE l.service_id = s.service_id)")},
                   COUNT(DISTINCT (sv.package_id, sv.version_string))
                     FILTER (WHERE sv.package_id IS NOT NULL) AS package_count,
                   COUNT(DISTINCT sv.vuln_id) AS vuln_count,
                   COUNT(DISTINCT sv.vuln_id) FILTER (WHERE sv.severity = 'CRITICAL')
                     AS critical_count,
                   (ARRAY['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'])[MIN(array_position(
                     ARRAY['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'], sv.severity::text))]
                     AS worst_severity,
                   NULL AS last_error
            FROM service s
            JOIN team t ON t.team_id = s.team_id
            LEFT JOIN sv ON sv.service_id = s.service_id
            WHERE s.team_id = ANY(:teams)
            GROUP BY s.service_id, t.name
            ORDER BY s.service_id
            """,
            **team_params(member),
        )
        services = json.loads(found)
        empty = [s["service_id"] for s in services if not s["package_count"]]
        if not empty:
            return found
        complete = False  # a refused import bumps no cache version: ask again next time
        errors = await _last_errors(empty)
        return json.dumps([{**s, "last_error": errors.get(s["service_id"])} for s in services])

    # v3 lacks last_error
    return await cached_json(request, build, member, ver="v4:", keep=lambda: complete)


@router.get("/{service_id}/graph", response_model=Envelope[GraphOut])
async def service_graph(
    service_id: BigId, request: Request, session: DbSession, member: CurrentMember
) -> Response:
    async def build() -> str:
        svc = await require_service(session, service_id, member)
        (latest,) = await rows(
            session,
            f"SELECT t.name AS team_name, {language_sql('d.deploy_seq')}, d.deploy_seq, d.closure_truncated FROM service s "
            "JOIN team t USING (team_id) LEFT JOIN deployment d ON d.service_id = s.service_id "
            "AND d.environment = 'production' WHERE s.service_id = :id "
            "ORDER BY d.deploy_seq DESC NULLS LAST LIMIT 1",
            id=service_id,
        )
        params = {"s": service_id, "q": latest["deploy_seq"]}
        nodes = edges = "[]"
        truncated = False
        if latest["deploy_seq"] is not None:
            truncated = bool(latest["closure_truncated"])
            nodes_sql = (
                "SELECT n.package_id || '@' || n.version AS id, n.*, "
                "(SELECT a.fixed_in FROM affects a JOIN vulnerability v USING (vuln_id) "
                " WHERE (a.package_id, a.version_string) = (n.package_id, n.version) "
                f" AND {not_waived('a.vuln_id', ':s')} "
                " ORDER BY v.cvss_score DESC NULLS LAST, v.vuln_id LIMIT 1) AS fixed_in, "
                "(SELECT bool_or(o.is_live) FROM observes o WHERE (o.service_id, o.deploy_seq, "
                " o.package_id, o.version_string) = (:s, :q, n.package_id, n.version)) AS running "
                f"FROM ({NODES_SQL}) n"
            )
            edges_sql = (
                "SELECT dep_package_id || '@' || dep_version_string || '->' || ref_package_id "
                "|| '@' || ref_version_string AS id, "
                "dep_package_id || '@' || dep_version_string AS source, "
                f"ref_package_id || '@' || ref_version_string AS target FROM ({EDGES_SQL}) e"
            )
            found = await session.execute(  # one statement, so one round trip
                text(
                    f"SELECT (SELECT coalesce(json_agg(x), '[]'::json)::text FROM ({nodes_sql}) x), "
                    f"(SELECT coalesce(json_agg(x), '[]'::json)::text FROM ({edges_sql}) x)"
                ),
                params,
            )
            nodes, edges = found.one()
        service = {
            "service_id": svc["service_id"],
            "name": svc["name"],
            "team_name": latest["team_name"],
            "language": latest["language"],
        }
        return (
            f'{{"service":{json.dumps(service)},"nodes":{nodes},"edges":{edges},'
            f'"truncated":{json.dumps(truncated)}}}'
        )

    return await cached_json(request, build, member, ver="v5:")  # v4 lacks package descriptions


@router.get("/{service_id}/prunable", response_model=Envelope[list[PrunableOut]])
async def service_prunable(
    service_id: BigId, request: Request, session: DbSession, member: CurrentMember
) -> Response:
    async def build() -> str:
        await require_service(session, service_id, member)
        return await json_rows(
            session,
            "SELECT package_id, name, ecosystem, version, exec_count, deploy_seq "
            f"FROM ({PRUNABLE_SQL}) p",
            sid=service_id,
            **team_params(member),
        )

    return await cached_json(request, build, member)


# Licences and upkeep of what the latest production deployment contains. The score threshold is the
# PR gate's, so a package is called abandoned here exactly when the gate would remark on it.
RISKS_SQL = f"""
WITH {LATEST}, used AS (
  SELECT r.package_id, r.version_string, p.name, p.ecosystem, r.is_direct
  FROM latest l JOIN resolves_to r ON (r.service_id, r.deploy_seq) = (l.service_id, l.deploy_seq)
  JOIN package p ON p.package_id = r.package_id
  WHERE l.service_id = :s)
SELECT json_build_object(
  'licences', (SELECT coalesce(json_agg(x), '[]'::json) FROM (
     SELECT u.name, u.version_string AS version, l.spdx_id AS licence, u.is_direct
     FROM used u JOIN package_version pv USING (package_id, version_string)
     JOIN license l ON l.license_id = pv.license_id WHERE l.is_copyleft
     ORDER BY u.name, u.version_string) x),
  'abandoned', (SELECT coalesce(json_agg(x), '[]'::json) FROM (
     SELECT u.name, u.version_string AS version, a.abandonment_score AS score
     FROM used u JOIN v_abandonment a ON (a.name, a.ecosystem, a.version_string)
                                       = (u.name, u.ecosystem, u.version_string)
     WHERE a.abandonment_score >= :abandoned
     ORDER BY a.abandonment_score DESC, u.name) x))::text
"""


@router.get("/{service_id}/risks", response_model=Envelope[RisksOut])
async def service_risks(
    service_id: BigId, request: Request, session: DbSession, member: CurrentMember
) -> Response:
    async def build() -> str:
        await require_service(session, service_id, member)
        params = {"s": service_id, "abandoned": settings.gate_advisory_abandonment}
        return str((await session.execute(text(RISKS_SQL), params)).scalar_one())

    return await cached_json(request, build, member)


@router.get("/{service_id}/sbom", response_model=Envelope[dict[str, Any]])
async def service_sbom(
    service_id: BigId, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    """CycloneDX bill of materials of the latest production deployment."""
    service = await require_service(session, service_id, member)
    return ok(await sbom.build(session, service))


SERVICE_COLUMNS = "service_id, team_id, name, repo_url, root_path"
DUPLICATE = "This repository and directory is already registered, or the name is taken"


async def _verify_repo(
    repo_url: str, session: DbSession, member: Member
) -> tuple[int | None, int | None]:
    """(installation id, repository id) of the GitHub App's access to the repository.

    Registering a repository means receiving its PR data, so the App must be installed on it (an
    owner granted access) and the caller's own GitHub account must be able to push to it.
    Without a configured App (dev, CI) there is nothing to check and both ids stay NULL.
    """
    if not github.configured():
        return None, None
    full_name = repo_url.removeprefix("https://github.com/")
    async with httpx.AsyncClient(timeout=15) as client:
        access = await github.repo_access(client, full_name)
        if access is None:
            raise HTTPException(422, f"Install the DephGraph GitHub App on {full_name} first")
        installation, repo, token = access
        await require_repo_write(client, session, member, full_name, token)
    return installation, int(repo["id"])


@router.post("", response_model=Envelope[ServiceBrief], status_code=201)
async def create_service(
    body: ServiceCreate, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    """Register a repository (or a monorepo subdirectory of it) as a service; team admins only."""
    async with session.begin():
        await require_admin(session, member, body.team_id)
    installation_id, repo_id = await _verify_repo(body.repo_url, session, member)
    repo = body.repo_url.rsplit("/", 1)[1]
    name = body.name or (f"{repo}/{body.root_path}" if body.root_path else repo)
    try:
        async with session.begin():
            await require_admin(session, member, body.team_id)
            created = (
                await rows(
                    session,
                    "INSERT INTO service (team_id, name, repo_url, root_path, "
                    "github_installation_id, github_repo_id) VALUES (:t, :n, :r, :p, :i, :g) "
                    f"RETURNING {SERVICE_COLUMNS}",
                    t=body.team_id,
                    n=name[:120],
                    r=body.repo_url,
                    p=body.root_path,
                    i=installation_id,
                    g=repo_id,
                )
            )[0]
    except IntegrityError:
        raise HTTPException(409, DUPLICATE) from None
    await cache.bump([body.team_id])
    return ok({**created, **await _import(session, created["service_id"])})


async def _import(session: DbSession, service_id: int) -> dict[str, str | None]:
    """Import the service's default branch; the outcome, never an error: registering the service
    must succeed even when GitHub or the raw store is down (a later push or reinstall retries)."""
    if not github.configured():
        return {"import_status": None}
    try:
        done = await github_import.import_default_branch(session, service_id)
        if done["status"] == "imported" and not done["manifests"]:
            return {"import_status": "no_manifest"}
        return {"import_status": str(done["status"]), "import_error": done.get("error")}
    except Exception:  # noqa: BLE001 -- see docstring
        log.exception("initial_import_failed", service=service_id)
        return {"import_status": "failed"}


async def _admin_service(session: DbSession, service_id: int, member: CurrentMember) -> int:
    """team_id of the service once the caller is confirmed admin of its team."""
    team_id = (await require_service(session, service_id, member))["team_id"]
    await require_admin(session, member, team_id)
    return team_id


@router.patch("/{service_id}", response_model=Envelope[ServiceBrief])
async def update_service(
    service_id: BigId, body: ServicePatch, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    moved = "repo_url" in changes or "root_path" in changes
    async with session.begin():
        await _admin_service(session, service_id, member)
    if "repo_url" in changes:  # a new repository is verified like a new registration
        changes["github_installation_id"], changes["github_repo_id"] = await _verify_repo(
            changes["repo_url"], session, member
        )
    assignments = ", ".join(
        f"{col} = :{col}" for col in changes
    )  # column names are ours, not input
    try:
        async with session.begin():
            team_id = await _admin_service(session, service_id, member)
            updated = await rows(
                session,
                f"UPDATE service SET {assignments} WHERE service_id = :id "
                f"RETURNING {SERVICE_COLUMNS}",
                id=service_id,
                **changes,
            )
            if moved:  # other files, other manifests: the head commit must import again
                await session.execute(
                    text("DELETE FROM service_import WHERE service_id = :id"), {"id": service_id}
                )
    except IntegrityError:
        raise HTTPException(409, DUPLICATE) from None
    await cache.bump([team_id])
    return ok({**updated[0], **(await _import(session, service_id) if moved else {})})


@router.delete("/{service_id}", response_model=Envelope[Done])
async def delete_service(
    service_id: BigId, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    async with session.begin():
        team_id = await _admin_service(session, service_id, member)
        await rows(
            session, "DELETE FROM service WHERE service_id = :id RETURNING 1 AS x", id=service_id
        )
    await cache.bump([team_id])
    return ok({"ok": True})


@router.get("/{service_id}/tokens", response_model=Envelope[list[TokenOut]])
async def list_tokens(
    service_id: BigId, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    async with session.begin():
        await _admin_service(session, service_id, member)
        found = await rows(
            session,
            "SELECT token_id, name, created_at, last_used_at, revoked_at FROM service_token "
            "WHERE service_id = :s ORDER BY token_id",
            s=service_id,
        )
    return ok(found)


@router.post("/{service_id}/tokens", response_model=Envelope[TokenCreated], status_code=201)
async def create_token(
    service_id: BigId, body: TokenCreate, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    """Mint an ingest token for runtime collectors; the secret is in this response only."""
    async with session.begin():
        await _admin_service(session, service_id, member)
        created = await tokens.create(session, service_id, body.name)
    return ok(created)


@router.delete("/{service_id}/tokens/{token_id}", response_model=Envelope[Done])
async def revoke_token(
    service_id: BigId, token_id: BigId, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    async with session.begin():
        await _admin_service(session, service_id, member)
        found = await rows(
            session,
            "UPDATE service_token SET revoked_at = coalesce(revoked_at, now()) "
            "WHERE token_id = :t AND service_id = :s RETURNING token_id",
            t=token_id,
            s=service_id,
        )
    if not found:
        raise HTTPException(404, "Token not found")
    return ok({"ok": True})
