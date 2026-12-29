"""Open findings over time: one row per team and day, written by the daily OSV sync."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Member
from app.services.queries import LATEST, json_rows, team_params

DAYS = 90


# Every team gets a row, zero included: a missing day then means the sync did not run, for anybody.
def _counts(service: str = "TRUE", team: str = "TRUE") -> str:
    return f"""
WITH {LATEST}, open AS (
  SELECT DISTINCT s.team_id, s.service_id, a.package_id, a.vuln_id, v.severity
  FROM latest l
  JOIN service s ON s.service_id = l.service_id
  JOIN resolves_to r ON (r.service_id, r.deploy_seq) = (l.service_id, l.deploy_seq)
  JOIN affects a ON (a.package_id, a.version_string) = (r.package_id, r.version_string)
  JOIN vulnerability v ON v.vuln_id = a.vuln_id
  WHERE {service} AND NOT EXISTS (
    SELECT 1 FROM waived_for w
    WHERE w.vuln_id = a.vuln_id AND w.service_id = l.service_id
      AND (w.expires_on IS NULL OR w.expires_on >= CURRENT_DATE)))
SELECT t.team_id, CURRENT_DATE AS day, COUNT(o.vuln_id) AS open_findings,
       COUNT(o.vuln_id) FILTER (WHERE o.severity = 'CRITICAL') AS critical_findings
FROM team t LEFT JOIN open o ON o.team_id = t.team_id
WHERE {team}
GROUP BY t.team_id
"""


COUNTS = _counts()
# Filtered inside the query, so one member's read does not count the whole organisation.
TEAM_COUNTS = _counts("s.team_id = ANY(:teams)", "t.team_id = ANY(:teams)")


async def record(session: AsyncSession) -> None:
    """Store today's counts of every team; a second run on the same day replaces them."""
    await session.execute(
        text(
            "INSERT INTO risk_snapshot (team_id, day, open_findings, critical_findings) "
            f"SELECT * FROM ({COUNTS}) c ON CONFLICT (team_id, day) DO UPDATE SET "
            "open_findings = EXCLUDED.open_findings, critical_findings = EXCLUDED.critical_findings"
        )
    )


async def series(session: AsyncSession, member: Member) -> str:
    """The caller's teams added up per day, as a JSON array; today is counted live."""
    return await json_rows(
        session,
        "SELECT day, SUM(open_findings)::int AS open_findings, "
        "SUM(critical_findings)::int AS critical_findings FROM ("
        "  SELECT team_id, day, open_findings, critical_findings FROM risk_snapshot"
        "  WHERE day < CURRENT_DATE AND day > CURRENT_DATE - CAST(:days AS INT)"
        f"  UNION ALL SELECT * FROM ({TEAM_COUNTS}) today) p "
        "WHERE team_id = ANY(:teams) GROUP BY day ORDER BY day",
        days=DAYS,
        **team_params(member),
    )
