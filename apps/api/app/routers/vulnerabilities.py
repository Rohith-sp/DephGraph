import json
from typing import Annotated, Any, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pymongo.errors import PyMongoError
from sqlalchemy import text

from app.auth import CurrentMember, get_current_user
from app.database import DbSession
from app.models.mongo import osv_advisories
from app.schemas.analysis import BlastRadiusOut, SeverityCounts, VulnDetail, VulnPage
from app.schemas.common import BigId, Envelope, Pagination, ok
from app.services.blast_radius import get_blast_radius
from app.services.cache import cached_json
from app.services.queries import (
    LATEST,
    MY_SERVICES,
    not_waived,
    require_service,
    rows,
    short_description,
    team_params,
)

log = structlog.get_logger()
router = APIRouter(dependencies=[Depends(get_current_user)], tags=["vulnerabilities"])

SORT_COLUMNS = {"cvss_score": "v.cvss_score", "published_at": "v.published_at"}  # whitelist
LIKE_ESCAPES = str.maketrans({c: f"\\{c}" for c in "\\%_"})  # search text is literal


# `mine`: (vuln, package, service) hits in the caller's latest production deployments. A vulnerability
# is visible only if it has a hit, and its counts are within the caller's teams. Waived hits do not
# count, as in the overview, the plan and the alerts.
def _mine(extra: str = "") -> str:
    return f"""{LATEST},
mine AS (
  SELECT DISTINCT a.vuln_id, a.package_id, a.version_string, a.fixed_in, l.service_id
  FROM latest l
  JOIN resolves_to r ON (r.service_id, r.deploy_seq) = (l.service_id, l.deploy_seq)
  JOIN affects a ON (a.package_id, a.version_string) = (r.package_id, r.version_string)
  WHERE l.service_id IN ({MY_SERVICES}) AND {not_waived('a.vuln_id', 'l.service_id')} {extra})"""


MINE = _mine()
# the list narrowed to one service: its hits, counts and filters see that service only
MINE_OF_SERVICE = _mine(
    "AND (CAST(:service AS BIGINT) IS NULL OR l.service_id = CAST(:service AS BIGINT))"
)
SELECT = """
SELECT v.vuln_id, v.osv_id, v.title, v.severity, v.cvss_score, v.published_at,
  (SELECT COUNT(DISTINCT m.package_id) FROM mine m WHERE m.vuln_id = v.vuln_id)
    AS affected_packages,
  (SELECT COUNT(DISTINCT m.service_id) FROM mine m WHERE m.vuln_id = v.vuln_id)
    AS affected_services,
  EXISTS (SELECT 1 FROM mine m WHERE m.vuln_id = v.vuln_id AND m.fixed_in IS NOT NULL)
    AS has_fix
FROM vulnerability v
"""
ROW_SELECT = SELECT.replace(
    "FROM vulnerability v",
    f""", (SELECT json_agg(json_build_object('name', h.name, 'ecosystem', h.ecosystem, 'version', h.version_string,
                                       'fixed_in', h.fixed_in,
       'description', h.description) ORDER BY h.name, h.version_string)
     FROM (SELECT DISTINCT p.name, p.ecosystem, m.version_string, m.fixed_in,
          {short_description('p.description')} AS description FROM mine m
           JOIN package p ON p.package_id = m.package_id WHERE m.vuln_id = v.vuln_id) h) AS hits,
  (SELECT json_agg(json_build_object('service_id', s.service_id, 'name', s.name) ORDER BY s.name)
     FROM service s WHERE s.service_id IN
       (SELECT m.service_id FROM mine m WHERE m.vuln_id = v.vuln_id)) AS services
FROM vulnerability v""",
)
BAND = "coalesce(nullif(v.severity, 'NONE'), 'UNSCORED')"
SEVERITY = f"AND (CAST(:severity AS TEXT) IS NULL OR {BAND} = CAST(:severity AS TEXT))"
FILTERS = """
WHERE EXISTS (SELECT 1 FROM mine m WHERE m.vuln_id = v.vuln_id)
  AND (CAST(:q AS TEXT) IS NULL OR v.osv_id ILIKE CAST(:q AS TEXT) OR v.title ILIKE CAST(:q AS TEXT)
       OR EXISTS (SELECT 1 FROM mine m JOIN package p ON p.package_id = m.package_id
                  WHERE m.vuln_id = v.vuln_id AND p.name ILIKE CAST(:q AS TEXT)))
  AND (CAST(:ecosystem AS TEXT) IS NULL OR EXISTS (
        SELECT 1 FROM mine m JOIN package p ON p.package_id = m.package_id
        WHERE m.vuln_id = v.vuln_id AND p.ecosystem = CAST(:ecosystem AS TEXT)))
"""


@router.get("/vulnerabilities", response_model=Envelope[VulnPage])
async def list_vulnerabilities(
    request: Request,
    session: DbSession,
    member: CurrentMember,
    page: Annotated[Pagination, Depends()],
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNSCORED"] | None = None,
    ecosystem: Literal["npm", "pypi", "cargo", "go"] | None = None,
    service: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Literal["cvss_score", "published_at"] = "cvss_score",
    order: Literal["asc", "desc"] = "desc",
) -> Response:
    async def build() -> str:
        found = await session.execute(
            text(f"""
            WITH {MINE_OF_SERVICE}
            SELECT (SELECT coalesce(json_agg(i), '[]'::json)::text FROM (
                      {ROW_SELECT} {FILTERS} {SEVERITY}
                      ORDER BY {SORT_COLUMNS[sort]} {order.upper()} NULLS LAST, v.vuln_id
                      LIMIT :limit OFFSET :offset) i) AS items,
                   (SELECT coalesce(json_object_agg(band, n), '{{}}'::json)::text FROM (
                      SELECT {BAND} AS band, COUNT(*) AS n FROM vulnerability v {FILTERS}
                      GROUP BY 1) c) AS counts
            """),
            {
                "severity": severity,
                "ecosystem": ecosystem,
                "service": service,
                "q": f"%{q.translate(LIKE_ESCAPES)}%" if q else None,
                "limit": page.page_size,
                "offset": page.offset,
                **team_params(member),
            },
        )
        items, raw = found.one()
        counts = {**SeverityCounts().model_dump(), **json.loads(raw)}
        total = counts[severity] if severity else sum(counts.values())
        return f'{{"items":{items},"total":{total},"page":{page.page},"page_size":{page.page_size},"severity_counts":{json.dumps(counts)}}}'

    return await cached_json(
        request, build, member, ver="v4:"
    )  # v3 lists other services' hits under ?service=


@router.get("/vulnerabilities/{vuln_id}", response_model=Envelope[VulnDetail])
async def get_vulnerability(
    vuln_id: BigId, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    found = await rows(
        session,
        f"WITH {MINE}, base AS ({SELECT} WHERE v.vuln_id = :id AND EXISTS "
        "(SELECT 1 FROM mine m WHERE m.vuln_id = v.vuln_id)) "
        "SELECT base.*, (SELECT coalesce(json_agg(json_build_object('package_id', p.package_id, "
        "'name', p.name, 'ecosystem', p.ecosystem, 'version', a.version_string, "
        "'fixed_in', a.fixed_in, "
        f"'description', {short_description('p.description')}) "
        "ORDER BY p.name, a.version_string), '[]'::json)::text "
        "FROM (SELECT DISTINCT package_id, version_string, fixed_in FROM mine "
        "WHERE mine.vuln_id = base.vuln_id) a JOIN package p ON p.package_id = a.package_id) "
        "AS affected FROM base",
        id=vuln_id,
        **team_params(member),
    )
    if not found:
        raise HTTPException(404, "Vulnerability not found")
    vuln = found[0]
    vuln["affected"] = json.loads(vuln["affected"])
    raw: dict[str, Any] = {}
    try:
        doc = await osv_advisories().find_one({"osv_id": vuln["osv_id"]})
        raw = (doc or {}).get("raw_osv", {})
    except PyMongoError as e:
        log.warning("osv_raw_read_failed", error=str(e))
    return ok({**vuln, "summary": raw.get("summary"), "details": raw.get("details")})


@router.get("/blast-radius/{service_id}", response_model=Envelope[BlastRadiusOut])
async def blast_radius(
    service_id: BigId, session: DbSession, member: CurrentMember
) -> dict[str, Any]:
    await require_service(session, service_id, member)
    return ok(await get_blast_radius(session, service_id, member.team_ids))
