"""Fix pull requests, the SBOM and the risk history."""

import base64
import hashlib
import hmac
import json
import uuid

import httpx
import pytest
import respx
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal, get_redis
from app.services import cache, fix_pr, risk_history, sbom, upgrade
from app.services.queries import open_vuln_rows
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


def github_repo(gh, content: str, *extra: str, pulls: bool = True) -> None:
    installed(REPO, router=gh)
    gh.get(URL).respond(200, json={"default_branch": "main"})
    gh.get(f"{URL}/git/ref/heads/main").respond(200, json={"object": {"sha": "abc"}})
    names = ["requirements.txt", *extra]
    gh.get(f"{URL}/contents/api").respond(
        200, json=[{"name": n, "path": f"api/{n}", "type": "file"} for n in names]
    )
    for n in names:
        gh.get(f"{URL}/contents/api/{n}").respond(200, text=content if n == names[0] else "")
    if pulls:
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
        pr = gh.post(f"{URL}/pulls").respond(
            201, json={"html_url": "https://github.com/pr/1", "number": 1}
        )
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["data"] == {
        "url": "https://github.com/pr/1",
        "created": True,
        "needs_lockfile": True,
    }
    assert await saved() == [(sid, step["package_id"], step["to_version"], 1, "OPEN")]
    branch = json.loads(ref.calls[0].request.content)["ref"].removeprefix("refs/heads/")
    sent = json.loads(put.calls[0].request.content)
    written = base64.b64decode(sent["content"]).decode()
    assert written == content.replace("0.0.1", step["to_version"]) and sent["branch"] == branch
    raw = content.encode()
    assert sent["sha"] == hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    opened = json.loads(pr.calls[0].request.content)
    assert (opened["head"], opened["base"]) == (branch, "main")
    assert step["vulns_fixed"][0] in opened["body"] and "poetry.lock" in opened["body"]


async def saved():
    return [
        (r["service_id"], r["package_id"], r["to_version"], r["pr_number"], r["state"])
        for r in await sql("SELECT * FROM fix_pull_request ORDER BY package_id")
    ]


async def test_open_pull_request_is_reused(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    body = {"service_id": target[0], "package_id": target[1]["package_id"]}
    with respx.mock as gh:
        github_repo(gh, "")
        gh.get(f"{URL}/pulls").respond(
            200, json=[{"html_url": "https://github.com/pr/7", "number": 7}]
        )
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
                httpx.Response(200, json=[{"html_url": "https://github.com/pr/7", "number": 7}]),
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


# ---- which version ------------------------------------------------------------------------


def osv(package: str, bad: dict[str, dict[str, str | None]]):
    """A stand-in for OSV: version -> {advisory: the version that fixes it}."""

    async def fetch(refs):
        hits = {r: list(bad[r.version]) for r in refs if r.version in bad}
        docs = {
            i: {
                "affected": [
                    {
                        "package": {"name": package, "ecosystem": "PyPI"},
                        "ranges": [{"type": "ECOSYSTEM", "events": [{"fixed": f}] if f else []}],
                    }
                ]
            }
            for found in bad.values()
            for i, f in found.items()
        }
        return hits, docs

    return fetch


async def forget_osv():
    """Drop OSV answers cached by `upgrade`: they belong to the data a test replaced."""
    if found := await get_redis().keys("dephgraph:upgrade:*"):
        await get_redis().delete(*found)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(settings, "gate_live_lookup", True)

    async def use(package, bad):
        monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", osv(package, bad))
        await forget_osv()

    return use


async def test_target_moves_up_to_a_clean_version(live):
    key = ("pypi", "django")

    async def target(known=()):
        return (await upgrade.safe_targets({key: "5.2.19"}, {key: set(known)}))[key]

    await live("django", {"5.2.19": {"A": "5.2.20"}, "5.2.20": {"B": "5.2.21"}})
    assert await target() == upgrade.Target("5.2.21")
    await live("django", {"5.2.19": {"A": "5.2.20"}, "5.2.20": {"B": None}})
    assert await target() == upgrade.Target("5.2.20", ("B",))
    assert await target(["B"]) == upgrade.Target("5.2.20")  # staying does not avoid B either
    await live("django", {f"5.2.{n}": {f"A{n}": f"5.2.{n + 1}"} for n in range(19, 40)})
    assert await target() == upgrade.Target("5.2.19", checked=False)  # gives up


async def test_osv_answers_are_reused(live, monkeypatch):
    await live("django", {"5.2.19": {"A": "5.2.20"}})
    key = ("pypi", "django")
    assert (await upgrade.safe_targets({key: "5.2.19"}, {}))[key] == upgrade.Target("5.2.20")

    async def down(refs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", down)
    assert (await upgrade.safe_targets({key: "5.2.19"}, {}))[key] == upgrade.Target("5.2.20")


async def test_target_is_unchecked_when_osv_is_down(live, monkeypatch):
    async def down(refs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", down)
    got = await upgrade.safe_targets({("npm", "a"): "1.0.0"}, {})
    assert got == {("npm", "a"): upgrade.Target("1.0.0", checked=False)}


async def test_plan_and_pull_request_name_the_same_clean_version(
    client, auth, monkeypatch, target, live
):
    configure_app(monkeypatch)
    sid, step = target
    old = step["to_version"]
    package = step["package"]
    body = {"service_id": sid, "package_id": step["package_id"]}
    await live(package, {old: {"NEW-1": "99.0"}})
    await cache.bump(catalog=True)
    team = (await sql("SELECT team_id FROM service WHERE service_id = :s", s=sid))[0]["team_id"]
    plan = (await client.get(f"/remediation/plan/{team}", headers=auth)).json()["data"]
    assert next(s for s in plan if s["package"] == package)["to_version"] == "99.0"

    with respx.mock as web:
        github_repo(web, f"{package}==0.0.1\nhelper==1.0  # why\nprivate==1\n")
        pypi = {
            package: ["helper>=2; python_version > '3'", "helper>=9; extra == 'x'"],
            "helper": [f"{package}<5"],
        }
        for name, needs in pypi.items():
            web.get(url__startswith=f"{upgrade.PYPI_URL}/{name}/").respond(
                200, json={"info": {"requires_dist": needs}}
            )
        web.get(f"{upgrade.PYPI_URL}/private/1/json").respond(404)
        web.post(f"{URL}/git/refs").respond(201, json={})
        put = web.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        pr = web.post(f"{URL}/pulls").respond(
            201, json={"html_url": "https://github.com/pr/1", "number": 1}
        )
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == 201, r.text
    written = base64.b64decode(json.loads(put.calls[0].request.content)["content"]).decode()
    assert written.startswith(f"{package}==99.0\n")
    text_ = json.loads(pr.calls[0].request.content)["body"]
    assert f"`{package}==99.0` needs `helper>=2`, but `helper==1.0` is pinned" in text_
    assert f"`helper==1.0` needs `{package}<5`" in text_ and "helper>=9" not in text_
    assert f"(`{old}` fixes these but has known vulnerabilities of its own)" in text_

    # Nothing safe to go to, or no answer: no branch and no pull request.
    async def down(refs):
        raise httpx.ConnectError("down")

    for fetch, status, words in [
        (osv(package, {old: {"NEW-1": None}}), 422, "NEW-1"),
        (down, 503, "Try again"),
    ]:
        monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", fetch)
        with respx.mock as web:
            installed(REPO, router=web)
            r = await client.post("/remediation/fix-pr", json=body, headers=auth)
        assert r.status_code == status and words in r.json()["error"], r.text


async def test_plan_flags_the_version_and_keeps_saved_actions(
    client, auth, monkeypatch, target, live
):
    sid, step = target
    old, package = step["to_version"], step["package"]
    team = (await sql("SELECT team_id FROM service WHERE service_id = :s", s=sid))[0]["team_id"]

    async def planned():
        plan = (await client.get(f"/remediation/plan/{team}", headers=auth)).json()["data"]
        return next(s for s in plan if s["package"] == package)

    async def down(refs):
        raise httpx.ConnectError("down")

    await live(package, {})
    await cache.bump(catalog=True)
    r = await client.post("/remediation/plan", json={"team_id": team}, headers=auth)
    assert r.status_code == 201, r.text
    monkeypatch.setattr("app.services.osv_fetcher.fetch_advisories", down)
    await forget_osv()
    got = await planned()
    assert (got["to_version_checked"], got["to_version_vulns"]) == (False, [])
    # no cache bump: the unchecked answer was not kept, and the saved action survives a new version
    await live(package, {old: {"NEW-1": "99.0"}, "99.0": {"NEW-2": None}})
    got = await planned()
    assert (got["to_version"], got["to_version_vulns"]) == ("99.0", ["NEW-2"])
    assert got["to_version_checked"] and got["plan_id"] == r.json()["data"]["plan_id"]


async def test_pin_in_an_included_file_is_named(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid, step = target
    body = {"service_id": sid, "package_id": step["package_id"]}
    with respx.mock as gh:
        github_repo(gh, "-r base.txt\n")
        gh.get(f"{URL}/contents/api/base.txt").respond(200, text=f"{step['package']}==0.0.1\n")
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == 422, r.text
    assert "pinned in api/base.txt" in r.json()["error"]


async def test_includes_mean_conflicts_were_not_checked(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid, step = target
    body = {"service_id": sid, "package_id": step["package_id"]}
    with respx.mock as gh:
        github_repo(gh, f"-r base.txt\n{step['package']}==0.0.1\n")
        gh.post(f"{URL}/git/refs").respond(201, json={})
        gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        pr = gh.post(f"{URL}/pulls").respond(
            201, json={"html_url": "https://github.com/pr/1", "number": 1}
        )
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == 201, r.text
    assert "was not checked" in json.loads(pr.calls[0].request.content)["body"]


# ---- saved pull requests ------------------------------------------------------------------


async def test_plan_shows_the_saved_pull_request_and_the_webhook_updates_it(
    client, auth, monkeypatch, target
):
    configure_app(monkeypatch)
    monkeypatch.setattr(settings, "github_webhook_secret", "hook")
    sid, step = target
    team = (await sql("SELECT team_id FROM service WHERE service_id = :s", s=sid))[0]["team_id"]

    async def shown():
        plan = (await client.get(f"/remediation/plan/{team}", headers=auth)).json()["data"]
        found = next(s for s in plan if s["package_id"] == step["package_id"])
        return next(
            (t["pr_url"], t["pr_state"]) for t in found["targets"] if t["service_id"] == sid
        )

    async def no_review(*_):  # "reopened" is also reviewed by the gate; not what is tested here
        return {}

    monkeypatch.setattr("app.routers.pr_gate.process", no_review)
    assert await shown() == (None, None)
    with respx.mock as gh:
        github_repo(gh, "")
        gh.get(f"{URL}/pulls").respond(
            200, json=[{"html_url": "https://github.com/pr/7", "number": 7}]
        )
        await client.post(
            "/remediation/fix-pr",
            json={"service_id": sid, "package_id": step["package_id"]},
            headers=auth,
        )
    assert await shown() == ("https://github.com/pr/7", "OPEN")
    branch = (await sql("SELECT branch FROM fix_pull_request"))[0]["branch"]

    await sql("UPDATE service SET github_repo_id = 99 WHERE service_id = :s", s=sid)

    async def deliver(action, at, merged=False, repo_id=99, name=REPO):
        url = f"https://github.com/{name}/pull/7"
        body = json.dumps(
            {
                "action": action,
                "pull_request": {
                    "number": 7,
                    "html_url": url,
                    "merged": merged,
                    "updated_at": at,
                    "head": {"sha": "abc", "ref": branch},
                },
                "repository": {
                    "id": repo_id,
                    "full_name": name,
                    "html_url": f"https://github.com/{name}",
                },
            }
        ).encode()
        signature = hmac.new(b"hook", body, hashlib.sha256).hexdigest()
        r = await client.post(
            "/pr-gate/webhook",
            content=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": f"sha256={signature}",
                "X-GitHub-Delivery": uuid.uuid4().hex,
            },
        )
        assert r.status_code == 200, r.text
        return r.json()["data"]

    await deliver("closed", "2030-01-01T00:00:02Z", repo_id=1, name="other/shop")
    assert (await shown())[1] == "OPEN"
    assert await deliver("closed", "2030-01-01T00:00:02Z") == {"fix_prs_updated": 1}
    assert (await shown())[1] == "CLOSED"
    assert await deliver("closed", "2030-01-01T00:00:01Z", merged=True) == {"fix_prs_updated": 0}
    await deliver("reopened", "2030-01-01T00:00:03Z")
    assert (await shown())[1] == "OPEN"
    await deliver("closed", "2030-01-01T00:00:04Z", merged=True, name="acme/store")  # renamed
    await deliver("reopened", "2030-01-01T00:00:05Z")  # a merge is final
    assert await shown() == ("https://github.com/acme/store/pull/7", "MERGED")
    # deployed again since the merge and still vulnerable: the old version came back
    await sql("UPDATE fix_pull_request SET closed_at = '2000-01-01'")
    await cache.bump(catalog=True)
    assert await shown() == (None, None)


# ---- fix all ------------------------------------------------------------------------------


async def all_direct(sid: int) -> list[str]:
    """Make two vulnerable packages of the service direct and one not, all with a fix."""
    team = (await sql("SELECT team_id FROM service WHERE service_id = :s", s=sid))[0]["team_id"]
    async with SessionLocal() as session:
        found = await open_vuln_rows(session, team)  # latest deployment, minus waivers
    names = sorted({r["package_name"] for r in found if r["service_id"] == sid and r["fixed_in"]})
    assert len(names) >= 2, "the seed service needs two fixable packages"
    await sql("UPDATE resolves_to SET is_direct = true WHERE service_id = :s", s=sid)
    await cache.bump(catalog=True)
    return names


async def test_fix_all_opens_one_pull_request(client, auth, monkeypatch, target):
    configure_app(monkeypatch)
    sid = target[0]
    names = await all_direct(sid)
    pinned, missing = names[:-1], names[-1]
    content = "".join(f"{n}==0.0.1\n" for n in pinned)
    body = {"service_id": sid}
    with respx.mock as gh:
        github_repo(gh, content)
        ref = gh.post(f"{URL}/git/refs").respond(201, json={})
        put = gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        pr = gh.post(f"{URL}/pulls").respond(
            201, json={"html_url": "https://github.com/pr/2", "number": 2}
        )
        r = await client.post("/remediation/fix-pr/service", json=body, headers=auth)
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert sorted(p["package"] for p in data["packages"]) == pinned
    assert missing in [s["package"] for s in data["skipped"]]
    assert put.call_count == 1 and missing in json.loads(pr.calls[0].request.content)["body"]
    assert len(await saved()) == len(pinned)
    branch = json.loads(ref.calls[0].request.content)["ref"]

    with respx.mock as gh:  # all of them have an open pull request now: no second one
        github_repo(gh, content)
        r = await client.post("/remediation/fix-pr/service", json=body, headers=auth)
    assert r.status_code == 422, r.text
    assert all(f"{n}: already in PR #2" in r.json()["error"] for n in pinned)

    await sql("DELETE FROM fix_pull_request")  # as if saving had failed
    with respx.mock as gh:  # the same upgrades again: the same branch, so the same pull request
        github_repo(gh, content)
        found = gh.get(f"{URL}/pulls").respond(
            200, json=[{"html_url": "https://github.com/pr/2", "number": 2}]
        )
        r = await client.post("/remediation/fix-pr/service", json=body, headers=auth)
    assert r.json()["data"]["created"] is False, r.text
    assert branch.endswith(found.calls[0].request.url.params["head"].split(":")[1])

    await sql("UPDATE team_member SET role = 'member'")
    with respx.mock:
        r = await client.post("/remediation/fix-pr/service", json=body, headers=auth)
    assert r.status_code == 403


@pytest.mark.parametrize("state", ["OPEN", "MERGED"])
async def test_fix_all_leaves_out_what_already_has_a_pull_request(
    client, auth, monkeypatch, target, state
):
    configure_app(monkeypatch)
    sid = target[0]
    names = await all_direct(sid)
    content = "".join(f"{n}==0.0.1\n" for n in names)

    async def fix_all(number: int):
        with respx.mock(assert_all_called=False) as gh:
            github_repo(gh, content)
            gh.post(f"{URL}/git/refs").respond(201, json={})
            gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
            gh.post(f"{URL}/pulls").respond(
                201, json={"html_url": f"https://github.com/pr/{number}", "number": number}
            )
            r = await client.post(
                "/remediation/fix-pr/service", json={"service_id": sid}, headers=auth
            )
        assert r.status_code == 201, r.text
        return r.json()["data"]

    first = (await fix_all(1))["packages"][0]
    await sql("DELETE FROM fix_pull_request WHERE package_id <> :p", p=first["package_id"])
    await sql("UPDATE fix_pull_request SET state = :s", s=state)
    data = await fix_all(2)
    assert first["package"] not in [p["package"] for p in data["packages"]]
    (skip,) = [s for s in data["skipped"] if s["package"] == first["package"]]
    assert skip == {
        "package": first["package"],
        "reason": "already in PR #1",
        "url": "https://github.com/pr/1",
    }

    if state == "MERGED":  # and the service was deployed with the old version since
        await sql("UPDATE fix_pull_request SET closed_at = '2000-01-01'")
        assert first["package"] in [p["package"] for p in (await fix_all(3))["packages"]]


@pytest.fixture
async def no_fix_table(target):
    """The API is deployed, migration 021 is not."""
    await sql("ALTER TABLE fix_pull_request RENAME TO fix_pull_request_away")
    await cache.bump(catalog=True)
    try:
        yield
    finally:
        await sql("ALTER TABLE fix_pull_request_away RENAME TO fix_pull_request")


async def test_plan_and_fix_pr_work_without_the_table(
    client, auth, monkeypatch, target, no_fix_table
):
    configure_app(monkeypatch)
    sid, step = target
    for team in (1, 2, 3):
        r = await client.get(f"/remediation/plan/{team}", headers=auth)
        assert r.status_code == 200, r.text
        assert all(t["pr_url"] is None for s in r.json()["data"] for t in s["targets"])
    with respx.mock as gh:  # the pull request exists even though it cannot be saved
        github_repo(gh, f"{step['package']}==0.0.1\n")
        gh.post(f"{URL}/git/refs").respond(201, json={})
        gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        gh.post(f"{URL}/pulls").respond(
            201, json={"html_url": "https://github.com/pr/1", "number": 1}
        )
        body = {"service_id": sid, "package_id": step["package_id"]}
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["data"]["url"] == "https://github.com/pr/1"


@pytest.mark.parametrize(
    ("state", "tip", "status"),
    [
        ("CLOSED", "old", 201),
        ("CLOSED", "pushed-since", 409),
        ("MERGED", "old", 409),
        ("OUTDATED", "old", 201),
        ("OUTDATED", "pushed-since", 409),
    ],
)
async def test_branch_left_by_a_closed_pull_request_is_replaced(
    client, auth, monkeypatch, target, state, tip, status
):
    configure_app(monkeypatch)
    sid, step = target
    body = {"service_id": sid, "package_id": step["package_id"]}
    branch = f"dephgraph/service-{sid}-{step['package']}-{step['to_version']}"
    await sql(
        "INSERT INTO fix_pull_request (service_id, package_id, to_version, branch, pr_number, url, "
        "state) VALUES (:s, :p, :v, :b, 1, 'https://github.com/pr/1', :st)",
        s=sid,
        p=step["package_id"],
        v=step["to_version"],
        b=branch,
        st="MERGED" if state == "OUTDATED" else state,
    )
    merged_at = None
    if state == "OUTDATED":  # merged, then deployed again with the old version
        merged_at = "2000-01-01T00:00:00Z"
        await sql("UPDATE fix_pull_request SET closed_at = '2000-01-01'")
    with respx.mock(assert_all_called=False) as gh:
        github_repo(gh, f"{step['package']}==0.0.1\n", pulls=False)
        gh.get(f"{URL}/pulls", params={"state": "closed"}).respond(
            200, json=[{"head": {"sha": "old"}, "merged_at": merged_at}]
        )
        gh.get(f"{URL}/pulls", params={"state": "open"}).respond(200, json=[])
        gh.get(f"{URL}/git/ref/heads/{branch}").respond(200, json={"object": {"sha": tip}})
        gone = gh.delete(f"{URL}/git/refs/heads/{branch}").respond(204)
        gh.post(f"{URL}/git/refs").mock(
            side_effect=[httpx.Response(422, json={}), httpx.Response(201, json={})]
        )
        gh.put(f"{URL}/contents/api/requirements.txt").respond(200, json={})
        gh.post(f"{URL}/pulls").respond(
            201, json={"html_url": "https://github.com/pr/2", "number": 2}
        )
        r = await client.post("/remediation/fix-pr", json=body, headers=auth)
    assert r.status_code == status, r.text
    assert gone.called == (status == 201)
