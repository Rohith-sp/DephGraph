"""Fix pull requests, the SBOM and the risk history."""

import base64
import hashlib
import json
import uuid

import httpx
import pytest
import respx
from sqlalchemy import text

from app.database import SessionLocal
from app.services import fix_pr, risk_history, sbom
from tests.github_app import API, configure_app, installed

CRON = {"X-Cron-Secret": "test-cron-secret"}


async def sql(query: str, **p):
    async with SessionLocal() as s, s.begin():
        result = await s.execute(text(query), p)
        return [dict(r) for r in result.mappings()] if result.returns_rows else []


# ---- manifest edits -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("jinja2==2.4.1\n", "jinja2==3.1.6\n"),
        ("# Jinja2==2.4.1\r\nJinja2 == 2.4.1  # keep\r\nx==1\r\n", "# Jinja2==2.4.1\r\nJinja2 == 3.1.6  # keep\r\nx==1\r\n"),
        ("jinja2[i18n]>=2.4,<4 ; python_version > '3.8'", "jinja2[i18n]>=3.1.6,<4 ; python_version > '3.8'"),
        ("jinja2~=3.1.0", "jinja2~=3.1.6"),
        ("jinja2==3.1.6\n", None),  # already there
        ("jinja2==4.0\n", None),  # never downgraded
        ("jinja2\njinja2-time==0.2.0\n-r base.txt\n", None),  # unpinned / another package
    ],
)  # fmt: skip
def test_bump_requirements(before, after):
    assert fix_pr.bump_requirements(before, "Jinja2", "3.1.6") == after


@pytest.mark.parametrize(
    "line",
    ["jinja2>=2.4,<3", "jinja2==2.4.1 --hash=sha256:aa", "jinja2==2.4.1 \\\n  --hash=sha256:aa\n"],
)
def test_bump_requirements_refuses(line):
    with pytest.raises(ValueError):
        fix_pr.bump_requirements(line, "jinja2", "3.1.6")


def test_bump_package_json_keeps_everything_else():
    before = '{\n    "name": "x",\n  "dependencies": {"lodash":"^4.17.11", "lodash.merge": "4.6.0"},\n  "devDependencies": {"lodash": "4.17.11"}\n}'
    after = fix_pr.bump_package_json(before, "lodash", "4.17.21")
    assert after == before.replace("4.17.11", "4.17.21")
    assert fix_pr.bump_package_json(after, "lodash", "4.17.21") is None
    assert fix_pr.bump_package_json(before, "express", "4.0.0") is None


@pytest.mark.parametrize("spec", ["*", "4.x", ">=1 <5", "git+https://x/y", "npm:other@1.0.0", "4"])
def test_bump_package_json_refuses(spec):
    with pytest.raises(ValueError):
        fix_pr.bump_package_json(json.dumps({"dependencies": {"a": spec}}), "a", "9.0.0")


# ---- the endpoint -------------------------------------------------------------------------

REPO = "acme/shop"
URL = f"{API}/repos/{REPO}"


@pytest.fixture
async def target(client, auth, reseed):
    """(service id, step) of an upgrade a pull request can be opened for."""
    await sql("UPDATE service SET repo_url = 'https://github.com/x/' || service_id")
    for team in (1, 2, 3):
        steps = (await client.get(f"/remediation/plan/{team}", headers=auth)).json()["data"]
        for step in steps:
            for t in step["targets"]:
                if t["can_open_pr"] and step["ecosystem"] == "pypi":
                    sid = t["service_id"]
                    await sql(
                        f"UPDATE service SET repo_url = 'https://github.com/{REPO}', root_path = 'api' "
                        "WHERE service_id = :s",
                        s=sid,
                    )
                    return sid, step
    pytest.fail("the seed has no upgrade a pull request could be opened for")


def github_repo(gh, content: str, *extra: str) -> None:
    installed(REPO, router=gh)
    gh.get(URL).respond(200, json={"default_branch": "main"})
    gh.get(f"{URL}/git/ref/heads/main").respond(200, json={"object": {"sha": "abc"}})
    names = ["requirements.txt", *extra]
    gh.get(f"{URL}/contents/api").respond(
        200, json=[{"name": n, "path": f"api/{n}", "type": "file"} for n in names]
    )
    for n in names:
        gh.get(f"{URL}/contents/api/{n}").respond(200, text=content if n == names[0] else "")
    gh.get(f"{URL}/pulls").respond(200, json=[])


async def test_opens_a_pull_request(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid, step = target
    content = f"flask==9.9.9\n{step['package']}==0.0.1\n"
    body = {"service_id": sid, "package_id": step["package_id"]}
    with respx.mock as gh:
        github_repo(gh, content, "poetry.lock")
        ref = gh.post(f"{URL}/git/refs").respond(201, json={})
        put = gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        pr = gh.post(f"{URL}/pulls").respond(201, json={"html_url": "https://github.com/pr/1"})
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["data"] == {
        "url": "https://github.com/pr/1",
        "created": True,
        "needs_lockfile": True,
    }
    branch = json.loads(ref.calls[0].request.content)["ref"].removeprefix("refs/heads/")
    sent = json.loads(put.calls[0].request.content)
    written = base64.b64decode(sent["content"]).decode()
    assert written == content.replace("0.0.1", step["to_version"]) and sent["branch"] == branch
    raw = content.encode()
    assert sent["sha"] == hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    opened = json.loads(pr.calls[0].request.content)
    assert (opened["head"], opened["base"]) == (branch, "main")
    assert step["vulns_fixed"][0] in opened["body"] and "poetry.lock" in opened["body"]


async def test_open_pull_request_is_reused(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    body = {"service_id": target[0], "package_id": target[1]["package_id"]}
    with respx.mock as gh:
        github_repo(gh, "")
        gh.get(f"{URL}/pulls").respond(200, json=[{"html_url": "https://github.com/pr/7"}])
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.json()["data"]["url"] == "https://github.com/pr/7"
    assert r.json()["data"]["created"] is False


async def test_branch_taken_by_a_concurrent_request(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid, step = target
    with respx.mock as gh:
        github_repo(gh, f"{step['package']}==0.0.1\n")
        gh.get(f"{URL}/pulls").mock(
            side_effect=[
                httpx.Response(200, json=[]),
                httpx.Response(200, json=[{"html_url": "https://github.com/pr/7"}]),
            ]
        )
        gh.post(f"{URL}/git/refs").respond(422, json={})
        r = await client.post(
            "/remediation/fix-pr",
            json={"service_id": sid, "package_id": step["package_id"]},
            headers=auth,
        )
    assert r.json()["data"]["url"] == "https://github.com/pr/7", r.text
    assert r.json()["data"]["created"] is False


async def test_failed_pull_request_leaves_no_branch(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid, step = target
    with respx.mock as gh:
        github_repo(gh, f"{step['package']}==0.0.1\n")
        gh.post(f"{URL}/git/refs").respond(201, json={})
        gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        gh.post(f"{URL}/pulls").respond(500)
        gone = gh.delete(url__startswith=f"{URL}/git/refs/heads/dephgraph/").respond(204)
        r = await client.post(
            "/remediation/fix-pr",
            json={"service_id": sid, "package_id": step["package_id"]},
            headers=auth,
        )
    assert r.status_code == 502 and gone.called


async def test_fix_pr_explains_what_is_missing(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid, step = target
    body = {"service_id": sid, "package_id": step["package_id"]}

    async def post():
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
        return r.status_code, r.json()["error"]

    with respx.mock as gh:  # the App was never granted write access
        gh.get(f"{URL}/installation").respond(200, json={"id": 5})
        gh.post(f"{API}/app/installations/5/access_tokens").respond(422, json={})
        status, error = await post()
        assert status == 409 and "accept" in error
    with respx.mock as gh:  # nothing in the repository pins it
        github_repo(gh, "other==1.0\n")
        status, error = await post()
        assert status == 422 and "by hand" in error
    await sql("UPDATE team_member SET role = 'member'")
    with respx.mock:  # not an admin: GitHub is never contacted
        assert (await post())[0] == 403
    body["service_id"] = 999
    assert (await post())[0] == 404


async def test_fix_pr_needs_the_callers_own_write_access(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    monkeypatch.setattr("app.services.teams.on_supabase", _yes)
    monkeypatch.setattr("app.services.teams.github_user_id", _account)
    sid, step = target
    with respx.mock as gh:
        installed(REPO, router=gh)
        gh.get(f"{API}/user/42").respond(200, json={"login": "eve"})
        gh.get(f"{URL}/collaborators/eve/permission").respond(200, json={"permission": "read"})
        r = await client.post(
            "/remediation/fix-pr",
            json={"service_id": sid, "package_id": step["package_id"]},
            headers=auth,
        )
    assert r.status_code == 403 and "no write access" in r.json()["error"]


async def _yes(_):
    return True


async def _account(*_):
    return 42


# ---- SBOM ---------------------------------------------------------------------------------


async def test_sbom(client, auth):
    graph = (await client.get("/services/1/graph", headers=auth)).json()["data"]
    bom = (await client.get("/services/1/sbom", headers=auth)).json()["data"]
    assert (bom["bomFormat"], bom["specVersion"]) == ("CycloneDX", "1.6")
    refs = [c["bom-ref"] for c in bom["components"]]
    assert len(refs) == len(set(refs)) == len(graph["nodes"])
    needs = {d["ref"]: d["dependsOn"] for d in bom["dependencies"]}
    assert set(needs) == {*refs, "service-1"} and all(x in refs for v in needs.values() for x in v)
    assert sum(map(len, needs.values())) == len(graph["edges"]) + sum(
        n["is_direct"] for n in graph["nodes"]
    )
    assert (await client.get("/services/999/sbom", headers=auth)).status_code == 404
    assert (await client.get("/services/1/sbom")).status_code == 401


def test_purl():
    assert sbom.purl("npm", "@babel/core", "7.0.0") == "pkg:npm/%40babel/core@7.0.0"
    assert sbom.purl("go", "github.com/a/b", "v1.0.0+x") == "pkg:golang/github.com/a/b@v1.0.0%2Bx"


# ---- history ------------------------------------------------------------------------------


async def test_history_matches_the_plan_and_other_teams_stay_out(client, auth, reseed):
    totals = {}
    for team in (1, 2, 3):
        steps = (await client.get(f"/remediation/plan/{team}", headers=auth)).json()["data"]
        totals[team] = steps[0]["total_findings"] if steps else 0
    async with SessionLocal() as s, s.begin():
        await risk_history.record(s)
        await risk_history.record(s)  # the same day again
    stored = {
        r["team_id"]: r["open_findings"]
        for r in await sql("SELECT team_id, open_findings FROM risk_snapshot")
    }
    assert {t: n for t, n in totals.items() if n} == {t: n for t, n in stored.items() if n}

    await sql("UPDATE risk_snapshot SET day = CURRENT_DATE - 1, open_findings = open_findings + 5")
    await sql("INSERT INTO risk_snapshot VALUES (1, CURRENT_DATE - 200, 1, 0)")  # out of the window
    points = (await client.get("/stats/history", headers=auth)).json()["data"]
    total = sum(stored.values())
    assert [p["open_findings"] for p in points] == [total + 5 * len(stored), total]
    assert points[0]["day"] < points[1]["day"]

    from tests.test_onboarding import hdr

    outsider = (await client.get("/stats/history", headers=hdr(uuid.uuid4()))).json()["data"]
    assert outsider == []


async def test_daily_sync_records_the_day(client, reseed, monkeypatch):
    async def nothing(refs):
        return {}, {}

    monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", nothing)
    await sql("DELETE FROM risk_snapshot")
    assert (await client.post("/internal/osv-sync", headers=CRON)).status_code == 200
    teams = await sql("SELECT count(*) AS n FROM team")
    assert (await sql("SELECT count(*) AS n FROM risk_snapshot"))[0] == teams[0]


async def test_failed_snapshot_keeps_the_synced_advisories(client, reseed, monkeypatch):
    async def nothing(refs):
        return {}, {}

    async def upsert(session, *_):
        await session.execute(text("UPDATE team SET name = 'synced' WHERE team_id = 1"))
        return 0

    async def broken(session):
        await session.execute(text("SELECT * FROM no_such_table"))

    monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", nothing)
    monkeypatch.setattr("app.services.osv_fetcher.upsert_advisories", upsert)
    monkeypatch.setattr(risk_history, "record", broken)
    assert (await client.post("/internal/osv-sync", headers=CRON)).status_code == 200
    assert (await sql("SELECT name FROM team WHERE team_id = 1"))[0]["name"] == "synced"
