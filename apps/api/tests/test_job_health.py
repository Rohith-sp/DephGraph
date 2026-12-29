"""Scheduled-job health (job_run) and request timing."""

import pytest
from sqlalchemy import text
from structlog.testing import capture_logs

from app import observability
from app.database import SessionLocal
from app.services import job_health, maintainers

CRON = {"X-Cron-Secret": "test-cron-secret"}


@pytest.fixture(autouse=True)
async def no_runs():
    async with SessionLocal() as session, session.begin():
        await session.execute(text("DELETE FROM job_run"))


async def jobs(client, auth) -> dict:
    r = await client.get("/stats/jobs", headers=auth)
    assert r.status_code == 200
    return {j["job"]: j for j in r.json()["data"]}


async def test_jobs_need_a_signed_in_user(client):
    assert (await client.get("/stats/jobs")).status_code == 401


async def test_never_run_is_stale_but_not_failed(client, auth):
    got = await jobs(client, auth)
    assert set(got) == {"osv-sync", "maintainers-sync", "cluster"}
    assert all(
        j["stale"] and not j["failed"] and j["last_success_at"] is None for j in got.values()
    )


async def test_failure_is_recorded_scrubbed_then_cleared_by_success(client, auth, monkeypatch):
    async def boom(_):
        raise RuntimeError("no postgresql://u:hunter2@db/x token=abc123 " + "y" * 600 + "\nSQL")

    monkeypatch.setattr(maintainers, "fetch_all", boom)
    r = await client.post("/internal/maintainers-sync", headers=CRON)
    assert r.status_code == 500  # the job's own response is unchanged
    job = (await jobs(client, auth))["maintainers-sync"]
    assert job["failed"] and job["stale"] and job["last_started_at"]
    error = job["last_error"]
    assert error.startswith("RuntimeError: no <url> token=***") and len(error) == 500
    assert "hunter2" not in error and "abc123" not in error and "SQL" not in error

    async def nothing(_):
        return {}

    monkeypatch.setattr(maintainers, "fetch_all", nothing)
    assert (await client.post("/internal/maintainers-sync", headers=CRON)).status_code == 200
    job = (await jobs(client, auth))["maintainers-sync"]
    assert not job["failed"] and not job["stale"] and job["last_duration_ms"] >= 0


async def test_old_success_is_stale(client, auth):
    async with job_health.tracked("cluster"):
        pass
    async with SessionLocal() as session, session.begin():
        await session.execute(
            text("UPDATE job_run SET last_success_at = now() - interval '27 hours'")
        )
    assert (await jobs(client, auth))["cluster"]["stale"]


async def test_unrecordable_job_still_runs(monkeypatch):
    def broken():
        raise OSError("db down")

    monkeypatch.setattr(job_health, "SessionLocal", broken)
    ran = []
    async with job_health.tracked("osv-sync"):
        ran.append(1)
    with pytest.raises(KeyError):
        async with job_health.tracked("osv-sync"):
            raise KeyError("the job's own error")
    assert ran == [1]


async def test_server_timing_and_slow_request_log(client, auth, monkeypatch):
    r = await client.get("/stats/jobs", headers=auth)
    app_ms, db_ms = (float(p.split("dur=")[1]) for p in r.headers["Server-Timing"].split(", "))
    assert app_ms >= db_ms > 0
    monkeypatch.setattr(observability, "SLOW_MS", -1)
    with capture_logs() as logs:
        await client.get("/services/999999/graph?secret=1", headers=auth)
    (slow,) = [e for e in logs if e["event"] == "slow_request"]
    assert slow["route"].startswith("/services/{") and "999999" not in str(slow)
    assert set(slow) == {"event", "log_level", "route", "status", "duration_ms"}


async def test_only_team_admins_read_the_error_message(client, auth):
    with pytest.raises(RuntimeError):
        async with job_health.tracked("cluster"):
            raise RuntimeError("relation team_x_plans missing")
    assert (await jobs(client, auth))["cluster"]["last_error"].endswith("plans missing")
    async with SessionLocal() as session, session.begin():
        roles = (
            await session.execute(text("SELECT user_id, team_id, role FROM team_member"))
        ).all()
        await session.execute(text("UPDATE team_member SET role = 'member'"))
    try:
        assert (await jobs(client, auth))["cluster"]["last_error"] == "RuntimeError"
    finally:
        async with SessionLocal() as session, session.begin():
            await session.execute(
                text("UPDATE team_member SET role = :r WHERE user_id = :u AND team_id = :t"),
                [{"u": u, "t": t, "r": r} for u, t, r in roles],
            )
