"""When each scheduled job last succeeded or failed (table job_run)."""

import asyncio
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal
from app.models.sql import JobRun
from app.schemas.jobs import JobHealthOut
from app.services.queries import rows

log = structlog.get_logger()

# All run daily; the extra 2 hours absorb GitHub's late cron starts.
STALE_AFTER = {job: timedelta(hours=26) for job in ("osv-sync", "maintainers-sync", "cluster")}
ERROR_LIMIT = 500
WRITE_TIMEOUT = 5  # seconds: recording must never hang the job

# Whole URLs go: they can carry credentials, and registry paths name teams' private packages.
_URL = re.compile(r"[a-z][a-z0-9+.-]*://[^\s'\"]+", re.I)
_SECRET = re.compile(r"(password|passwd|token|secret|api_?key|bearer)(\s*[=:]\s*|\s+)\S+", re.I)


def scrub(error: BaseException) -> str:
    """Exception type and first line only (later lines carry SQL and parameters), no secrets."""
    first = next(iter(str(error).splitlines()), "")
    text = _SECRET.sub(r"\1\2***", _URL.sub("<url>", f"{type(error).__name__}: {first}"))
    return text[:ERROR_LIMIT]


async def _write(job: str, **values: object) -> None:
    """Own session and transaction, so a failure survives the job's rollback."""
    stmt = insert(JobRun).values(job=job, **values)
    stmt = stmt.on_conflict_do_update(index_elements=[JobRun.job], set_=values)
    try:
        async with asyncio.timeout(WRITE_TIMEOUT), SessionLocal() as session, session.begin():
            await session.execute(stmt)
    except Exception as e:  # noqa: BLE001 -- monitoring must never change the job's outcome
        log.warning("job_run_write_failed", job=job, error=scrub(e))


@asynccontextmanager
async def tracked(job: str) -> AsyncIterator[None]:
    """Record the start, then the success or failure, of the wrapped job."""
    start = time.perf_counter()

    def took() -> int:
        return round((time.perf_counter() - start) * 1000)

    await _write(job, last_started_at=datetime.now(UTC))
    try:
        yield
    except BaseException as e:  # including cancellation: a timed-out job failed too
        await _write(
            job,
            last_failure_at=datetime.now(UTC),
            last_error=scrub(e),
            last_duration_ms=took(),
        )
        raise
    await _write(job, last_success_at=datetime.now(UTC), last_duration_ms=took())


async def report(session: AsyncSession, user_id: uuid.UUID) -> list[JobHealthOut]:
    """Every known job, including those that never ran. Jobs cover every team's data, so only a team
    admin reads the error message; others get the exception type."""
    admin = await rows(
        session,
        "SELECT 1 FROM team_member WHERE user_id = :u AND role = 'admin' LIMIT 1",
        u=user_id,
    )
    runs = {r.job: r for r in await session.scalars(select(JobRun))}
    now = datetime.now(UTC)
    out = []
    for job, limit in STALE_AFTER.items():
        r = runs.get(job) or JobRun(job=job)
        ok, bad = r.last_success_at, r.last_failure_at
        out.append(
            JobHealthOut(
                job=job,
                last_started_at=r.last_started_at,
                last_success_at=ok,
                last_failure_at=bad,
                last_error=(
                    r.last_error if admin or r.last_error is None else r.last_error.split(":")[0]
                ),
                last_duration_ms=r.last_duration_ms,
                stale=ok is None or now - ok > limit,
                failed=bad is not None and (ok is None or bad > ok),
            )
        )
    return out
