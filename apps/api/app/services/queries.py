"""Shared read queries (parameterized text SQL against the latest production deployment per service)."""

import re
from collections.abc import Iterator
from typing import Any

from fastapi import HTTPException
from packaging.version import InvalidVersion, Version
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Member

# Only production deployments are analysed: staging/preview ingests never change risk numbers.
LATEST = (
    "latest AS (SELECT DISTINCT ON (service_id) service_id, deploy_seq "
    "FROM deployment WHERE environment = 'production' ORDER BY service_id, deploy_seq DESC)"
)
# Services of the caller's teams (bind :teams with member.team_ids via team_params).
MY_SERVICES = "SELECT service_id FROM service WHERE team_id = ANY(:teams)"

Rows = list[dict[str, Any]]
INSERT_CHUNK = 1000

_REPO_URL_TAIL = r"(\.git)?/*$"
# SQL twin of normalize_repo_url (same rules, so stored and payload URLs meet in the middle)
REPO_URL_SQL = (
    "regexp_replace(regexp_replace(lower(btrim(repo_url)), '^http://', 'https://'), "
    f"'{_REPO_URL_TAIL}', '')"
)


def normalize_repo_url(url: str) -> str:
    """Lowercase, https, no trailing '/' or '.git': https://GitHub.com/Acme/X.git/ -> .../acme/x"""
    return re.sub(_REPO_URL_TAIL, "", re.sub(r"^http://", "https://", url.strip().lower()))


# semver as real data writes it: leading "v", missing minor/patch, build metadata ignored
_SEMVER = re.compile(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?")


def version_key(v: str, ecosystem: str = "pypi") -> tuple[int, Any]:
    """Sort key: real versions in order, after anything that does not parse as one. PEP 440 for
    pypi, semver precedence (so Go pseudo-versions too) for the others. Compare keys of one
    ecosystem only."""
    if ecosystem == "pypi":
        try:
            return (1, Version(v))
        except InvalidVersion:
            return (0, v)
    if not (m := _SEMVER.fullmatch(v)):
        return (0, v)
    release = tuple(int(x or 0) for x in m.group(1, 2, 3))
    # a prerelease sorts before its release; numeric identifiers before alphanumeric ones
    pre = tuple(
        (0, int(p), "") if p.isdigit() else (1, 0, p) for p in (m[4].split(".") if m[4] else ())
    )
    return (1, (release, not pre, pre))


def not_waived(vuln: str, service: str) -> str:
    """SQL condition: no active waiver covers the finding (`vuln`, `service`: columns or binds)."""
    return (
        f"NOT EXISTS (SELECT 1 FROM waived_for w WHERE w.vuln_id = {vuln} "
        f"AND w.service_id = {service} "
        "AND (w.expires_on IS NULL OR w.expires_on >= CURRENT_DATE))"
    )


def short_description(column: str) -> str:
    """SQL: registry text is untrusted, so one line, trimmed, at most 300 chars; NULL if blank."""
    return f"nullif(btrim(left(btrim(regexp_replace({column}, '\\s+', ' ', 'g')), 300)), '')"


def chunks(items: list[Any]) -> Iterator[list[Any]]:
    """asyncpg caps a statement at 32767 bind params; 1000 rows x <=6 columns stays far below."""
    for i in range(0, len(items), INSERT_CHUNK):
        yield items[i : i + INSERT_CHUNK]


async def rows(session: AsyncSession, sql: str, **params: Any) -> Rows:
    return [dict(r) for r in (await session.execute(text(sql), params)).mappings()]


async def json_rows(session: AsyncSession, sql: str, **params: Any) -> str:
    """The query's rows as a JSON array built by Postgres: no per-row Python objects to dump."""
    result = await session.execute(
        text(f"SELECT coalesce(json_agg(t), '[]'::json)::text FROM ({sql}) t"), params
    )
    return str(result.scalar_one())


def team_params(member: Member) -> dict[str, Any]:
    return {"teams": sorted(member.team_ids)}


async def require_service(
    session: AsyncSession, service_id: int, member: Member | None
) -> dict[str, Any]:
    """The service, or 404. With a member, a service of another team is indistinguishable from a
    missing one; pass None only for system actors (webhook, cron) and re-checks under a lock.
    """
    found = await rows(
        session,
        "SELECT service_id, name, team_id FROM service WHERE service_id = :id "
        "AND (CAST(:scoped AS BOOLEAN) IS NOT TRUE OR team_id = ANY(:teams))",
        id=service_id,
        scoped=member is not None,
        teams=sorted(member.team_ids) if member else [],
    )
    if not found:
        raise HTTPException(404, "Service not found")
    return found[0]


async def lock_service(session: AsyncSession, service_id: int) -> None:
    """Serialize writers per service until the transaction ends (no row lock held on `service`)."""
    await session.execute(text("SELECT pg_advisory_xact_lock(:s)"), {"s": service_id})


async def latest_seq(session: AsyncSession, service_id: int) -> int | None:
    """Latest production deployment, or None when the service has none to analyse."""
    r = await rows(
        session,
        "SELECT max(deploy_seq) AS seq FROM deployment "
        "WHERE service_id = :id AND environment = 'production'",
        id=service_id,
    )
    return r[0]["seq"]


async def open_vuln_rows(session: AsyncSession, team_id: int) -> Rows:
    """One row per (service, vulnerable package version, vuln) in the team's latest production
    deployments, minus waivers. The caller has already checked the team membership."""
    return await rows(
        session,
        f"""
        WITH {LATEST}
        SELECT s.service_id, s.name AS service_name, p.package_id, p.name AS package_name,
               p.ecosystem, a.version_string, v.vuln_id, v.osv_id, v.severity,
               {short_description('p.description')} AS description,
               v.cvss_score, a.fixed_in, r.is_direct, s.repo_url
        FROM latest l
        JOIN service s ON s.service_id = l.service_id
        JOIN resolves_to r ON (r.service_id, r.deploy_seq) = (l.service_id, l.deploy_seq)
        JOIN affects a ON (a.package_id, a.version_string) = (r.package_id, r.version_string)
        JOIN vulnerability v ON v.vuln_id = a.vuln_id
        JOIN package p ON p.package_id = a.package_id
        WHERE s.team_id = :team_id
          AND {not_waived('v.vuln_id', 's.service_id')}
        ORDER BY s.service_id, p.name, v.vuln_id
        """,
        team_id=team_id,
    )


PRUNABLE_SQL = f"""
    WITH {LATEST}
    SELECT r.service_id, p.package_id, p.name, p.ecosystem, r.version_string AS version,
           COALESCE(max(o.exec_count), 0) AS exec_count, r.deploy_seq
    FROM latest l
    JOIN resolves_to r ON (r.service_id, r.deploy_seq) = (l.service_id, l.deploy_seq)
    JOIN package p ON p.package_id = r.package_id
    JOIN observes o ON (o.service_id, o.deploy_seq, o.package_id, o.version_string)
                     = (r.service_id, r.deploy_seq, r.package_id, r.version_string)
    WHERE (CAST(:sid AS BIGINT) IS NULL OR r.service_id = CAST(:sid AS BIGINT))
      AND r.service_id IN ({MY_SERVICES})
    GROUP BY r.service_id, p.package_id, p.name, p.ecosystem, r.version_string, r.deploy_seq
    HAVING NOT bool_or(o.is_live)
    ORDER BY p.name, r.service_id
"""  # observed in the latest production deployment, never live (v_prunable); binds :sid, :teams
