"""push / installation / installation_repositories deliveries and import_default_branch: manifests
are fetched at a commit through a scoped installation token and ingested as production, once per
(service, sha), only for the services the event belongs to."""

import json
import uuid
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal, get_mongo
from app.routers import services
from app.services import github, github_import
from app.services.queries import normalize_repo_url
from tests.github_app import API, configure_app, installed, not_installed
from tests.test_pr_gate import SECRET, post
from tests.test_pr_gate_queue import CRON, make_due, row
from tests.upstream import mock_upstreams

FIXTURES = Path(__file__).parent / "fixtures"
# without its `-r base.txt`: these tests serve one file, and an unreadable include fails an import
REQS = (FIXTURES / "requirements_flask.txt").read_text().replace("-r base.txt\n", "")
REPO = "acme/api-gateway"  # seeded service 1 (team 1), root_path ''
SHA = "a" * 40


@pytest.fixture(autouse=True)
async def _cfg(monkeypatch):
    configure_app(monkeypatch)
    monkeypatch.setattr(settings, "github_webhook_secret", SECRET)
    await get_mongo()["import_sources"].delete_many({})  # reseed only resets Postgres


async def scalar(sql: str, **p):
    async with SessionLocal() as s:
        return (await s.execute(text(sql), p)).scalar_one()


async def run_sql(sql: str, **p) -> None:
    async with SessionLocal() as s, s.begin():
        await s.execute(text(sql), p)


async def deployments(service_id: int) -> int:
    return await scalar("SELECT count(*) FROM deployment WHERE service_id = :s", s=service_id)


async def add_service(name: str, root_path: str) -> int:
    async with SessionLocal() as s, s.begin():
        return (
            await s.execute(
                text(
                    "INSERT INTO service (team_id, name, repo_url, root_path) "
                    f"VALUES (1, :n, 'https://github.com/{REPO}', :r) RETURNING service_id"
                ),
                {"n": name, "r": root_path},
            )
        ).scalar_one()


def listing(router, root: str, names: list[str]) -> None:
    prefix = f"{root}/" if root else ""
    router.get(f"{API}/repos/{REPO}/contents/{root}".rstrip("/")).respond(
        200, json=[{"name": n, "path": prefix + n, "type": "file"} for n in names]
    )


def raw(router, path: str, content: str = REQS) -> respx.Route:
    return router.get(f"{API}/repos/{REPO}/contents/{path}").respond(200, text=content)


def head(router, sha: str = SHA, branch: str = "main") -> None:
    router.get(f"{API}/repos/{REPO}/git/ref/heads/{branch}").respond(
        200, json={"object": {"sha": sha}}
    )


def push(files=("requirements.txt",), *, sha=SHA, ref="refs/heads/main", **extra) -> dict:
    return {
        "ref": ref,
        "before": "b" * 40,
        "after": sha,
        "repository": {
            "id": 111,
            "full_name": REPO,
            "html_url": f"https://github.com/{REPO}",
            "default_branch": "main",
        },
        "installation": {"id": 5},
        "commits": [{"added": [], "modified": list(files), "removed": []}],
        **extra,
    }


def hdr() -> dict[str, str]:
    return {"X-GitHub-Delivery": uuid.uuid4().hex}


def ready(router, root="", names=("requirements.txt",)):
    """App installed, branch head = SHA, one manifest listed and readable."""
    token = installed(REPO, router=router)
    head(router)
    listing(router, root, list(names))
    raw(router, f"{root}/{names[0]}".lstrip("/"))
    return token


async def test_push_imports_once_per_sha_with_a_scoped_token(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        token = ready(router)
        first = hdr()
        r = await post(client, push(), event="push", headers_extra=first)
        assert r.status_code == 200 and r.json()["data"] == {"services": 1, "imported": 1}
        assert (await row(first["X-GitHub-Delivery"]))["status"] == "done"
        assert await deployments(1) == before + 1
        env = await scalar(
            "SELECT environment FROM deployment WHERE service_id = 1 AND deploy_seq = :q",
            q=before + 1,
        )
        assert env == "production"
        assert json.loads(token.calls[0].request.content) == {
            "repositories": ["api-gateway"],
            "permissions": {"contents": "read"},
        }
        assert (await post(client, push(), event="push", headers_extra=first)).json()["data"] == {
            "duplicate": True
        }
        other = await post(client, push(), event="push", headers_extra=hdr())
        assert other.json()["data"] == {"services": 1, "imported": 0}  # same sha, new delivery
        assert await deployments(1) == before + 1
        assert await scalar("SELECT status FROM service_import WHERE service_id = 1") == "done"


@respx.mock
async def test_non_default_branch_and_delete_are_skipped(client):
    for body in (push(ref="refs/heads/feature"), push() | {"deleted": True}):
        r = await post(client, body, event="push")
        assert r.status_code == 200 and r.json()["data"] == {"skipped": True}
    r = await post(client, {"action": "removed"}, event="installation_repositories")
    assert r.json()["data"] == {"skipped": True}
    r = await post(client, {"action": "deleted"}, event="installation")
    assert r.json()["data"] == {"skipped": True}
    assert not respx.calls


async def test_malformed_events_are_422(client):
    for event in ("push", "installation", "installation_repositories"):
        assert (await post(client, {"zen": "x"}, event=event)).status_code == 422


async def test_stale_push_is_dropped_when_it_is_no_longer_the_branch_head(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router, sha="c" * 40)  # a newer commit already landed
        r = await post(client, push(), event="push")
    assert r.json()["data"] == {"services": 1, "imported": 0}
    assert await deployments(1) == before


@respx.mock
async def test_unrelated_paths_touch_nothing_and_call_no_github(client, reseed):
    web = await add_service("mono-web", "web")
    for sid in (1, web):  # imported before, with no includes
        await get_mongo()["import_sources"].update_one(
            {"_id": sid}, {"$set": {"paths": []}}, upsert=True
        )
    body = push(("docs/readme.md", "src/requirements.txt", "web/sub/package.json", "x.json.bak"))
    r = await post(client, body, event="push")
    assert r.json()["data"] == {"services": 0, "imported": 0}
    assert not respx.calls


async def test_root_path_selects_the_service(client, reseed):
    mono = await add_service("mono-web", "web")
    before, mono_before = await deployments(1), await deployments(mono)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "web", ["package.json", "requirements-dev.txt"])
        raw(router, "web/package.json", (FIXTURES / "package_react.json").read_text())
        dev = raw(router, "web/requirements-dev.txt")
        r = await post(client, push(("web/package.json",)), event="push")
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(mono) == mono_before + 1 and await deployments(1) == before
    assert not dev.called  # dev requirement files are not production


@pytest.mark.parametrize(
    "extra",
    [
        {"commits": [{"added": [], "modified": ["docs/a.md"], "removed": []}] * 2048},
        {"commits": [], "before": "b" * 40},  # no commit details
        {"forced": True, "commits": [{"added": [], "modified": ["docs/a.md"], "removed": []}]},
    ],
)
async def test_incomplete_or_forced_pushes_import_anyway(client, reseed, extra):
    before = await deployments(1)
    with mock_upstreams() as router:
        ready(router)
        r = await post(client, push() | extra, event="push")
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1


async def test_service_is_matched_by_repo_id_and_installation(client, reseed):
    # service 1 belongs to repo id 111 / installation 5; 2 is unregistered in this payload
    await run_sql(
        "UPDATE service SET github_repo_id = 111, github_installation_id = 5 WHERE service_id = 1"
    )
    before = await deployments(1)
    with mock_upstreams() as router:  # the URL is the same but another installation sends it
        r = await post(client, push() | {"installation": {"id": 6}}, event="push")
        assert r.json()["data"] == {"services": 0, "imported": 0}
        other_repo = push()
        other_repo["repository"] = other_repo["repository"] | {"id": 222}
        r = await post(client, other_repo, event="push")  # renamed/transferred: id differs
        assert r.json()["data"] == {"services": 0, "imported": 0}
        ready(router)
        r = await post(client, push(), event="push")
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1


@respx.mock
async def test_app_not_installed_imports_nothing(client):
    not_installed(REPO)
    d = hdr()
    body = push()
    del body["installation"]
    r = await post(client, body, event="push", headers_extra=d)
    assert r.status_code == 200 and r.json()["data"] == {"services": 0, "imported": 0}
    assert (await row(d["X-GitHub-Delivery"]))["status"] == "done"


async def test_failed_fetch_releases_the_claim_and_is_retried_by_the_sweeper(client, reseed):
    before = await deployments(1)
    d = hdr()
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        router.get(f"{API}/repos/{REPO}/contents").respond(500)
        r = await post(client, push(), event="push", headers_extra=d)
        assert r.status_code == 502 and await deployments(1) == before
        assert await scalar("SELECT count(*) FROM service_import") == 0  # claim released
        assert (await row(d["X-GitHub-Delivery"]))["status"] == "pending"
    with mock_upstreams() as router:
        ready(router)
        await make_due(d["X-GitHub-Delivery"])
        swept = await client.post("/internal/pr-gate/retry", headers=CRON)
    assert swept.json()["data"]["processed"] == 1
    assert await deployments(1) == before + 1


async def test_a_fresh_claim_blocks_and_a_stale_one_is_retaken(client, reseed):
    await run_sql("INSERT INTO service_import (service_id, sha) VALUES (1, :h)", h=SHA)
    before = await deployments(1)
    with mock_upstreams() as router:
        ready(router)
        r = await post(client, push(), event="push")
        assert r.json()["data"] == {"services": 1, "imported": 0}  # another worker is importing
        await run_sql("UPDATE service_import SET started_at = now() - interval '11 minutes'")
        r = await post(client, push(), event="push", headers_extra=hdr())
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1


@pytest.mark.parametrize(
    "event,body",
    [
        ("installation_repositories", {"action": "added", "repositories_added": []}),
        ("installation", {"action": "created", "repositories": []}),
    ],
)
async def test_app_install_imports_default_branch(client, reseed, event, body):
    key = "repositories_added" if event == "installation_repositories" else "repositories"
    body = body | {
        "installation": {"id": 5},
        key: [{"id": 111, "full_name": REPO}, {"id": 9, "full_name": "acme/unregistered"}],
    }
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        router.get(f"{API}/repos/{REPO}").respond(200, json={"default_branch": "trunk"})
        head(router, branch="trunk")
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt")
        r = await post(client, body, event=event)
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1
    assert await scalar("SELECT sha FROM service_import WHERE service_id = 1") == SHA


async def test_import_default_branch_statuses(reseed):
    async with SessionLocal() as s:
        with mock_upstreams() as router:
            installed(REPO, router=router)
            router.get(f"{API}/repos/{REPO}").respond(200, json={"default_branch": "main"})
            head(router)
            router.get(f"{API}/repos/{REPO}/contents").respond(404)  # no manifests at all
            got = await github_import.import_default_branch(s, 1)
            assert got["status"] == "imported" and got["manifests"] == 0
            assert (await github_import.import_default_branch(s, 1))["status"] == "unchanged"
        with respx.mock:
            not_installed("acme/auth-service")
            assert await github_import.import_default_branch(s, 2) == {"status": "not_installed"}
        async with s.begin():
            await s.execute(
                text("UPDATE service SET repo_url = 'https://gitlab.com/a/b' WHERE service_id = 3")
            )
        assert await github_import.import_default_branch(s, 3) == {"status": "no_repo"}
        with pytest.raises(Exception, match="Service not found"):
            await github_import.import_default_branch(s, 999)


async def test_unparseable_manifest_is_skipped_not_fatal(client, reseed):
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt", "package.json"])
        raw(router, "requirements.txt", "# only comments\n")  # 422: no versioned packages
        raw(router, "package.json", "{not json")
        r = await post(client, push(("requirements.txt",)), event="push")
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await scalar("SELECT status FROM service_import WHERE service_id = 1") == "done"


async def test_all_manifests_become_one_deployment_and_a_lockfile_beats_its_manifest(
    client, reseed
):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt", "uv.lock", "package.json"])
        raw(router, "requirements.txt")  # shadowed by uv.lock
        raw(router, "uv.lock", (FIXTURES / "uv.lock").read_text())
        raw(router, "package.json", (FIXTURES / "package_react.json").read_text())
        r = await post(client, push(("uv.lock",)), event="push")
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1  # not one per file
    q = before + 1
    ecosystems = await scalar(
        "SELECT array_agg(DISTINCT p.ecosystem) FROM resolves_to r JOIN package p USING (package_id) "
        "WHERE r.service_id = 1 AND r.deploy_seq = :q",
        q=q,
    )
    assert sorted(ecosystems) == ["npm", "pypi"]
    edges = "SELECT count(*) FROM deployment_edge WHERE service_id = 1 AND deploy_seq = :q"
    assert await scalar(edges, q=q) > 0  # pypi came from the lockfile
    locked = "SELECT locked FROM deployment WHERE service_id = 1 AND deploy_seq = :q"
    assert await scalar(locked, q=q) is False  # package.json is a plain manifest


async def test_replaying_one_file_replays_the_whole_import(client, auth, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt", "package.json"])
        raw(router, "requirements.txt")
        raw(router, "package.json", (FIXTURES / "package_react.json").read_text())
        await post(client, push(), event="push")
        doc = await get_mongo()["raw_manifests"].find_one(
            {"service_id": 1, "filename": "requirements.txt"}
        )
        r = await client.post(f"/ingest/replay/{doc['_id']}", headers=auth)
    assert r.status_code == 200, r.text
    assert await deployments(1) == before + 2
    ecosystems = await scalar(
        "SELECT array_agg(DISTINCT p.ecosystem) FROM resolves_to r JOIN package p USING (package_id) "
        "WHERE r.service_id = 1 AND r.deploy_seq = :q",
        q=before + 2,
    )
    assert sorted(ecosystems) == ["npm", "pypi"]  # not just the replayed requirements.txt


async def test_mixed_deployment_takes_depends_on_edges_only_for_manifest_ecosystems(
    client, auth, reseed
):
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["uv.lock", "package.json"])
        raw(router, "uv.lock", (FIXTURES / "uv.lock").read_text())
        raw(router, "package.json", (FIXTURES / "package_react.json").read_text())
        await post(client, push(("uv.lock",)), event="push")
    ids = {
        n: await scalar(
            "SELECT package_id FROM package WHERE name = :n AND ecosystem = 'pypi'", n=n
        )
        for n in ("flask", "werkzeug")
    }
    await run_sql(  # another project resolved werkzeug -> flask: it must not appear here
        "INSERT INTO depends_on (dep_package_id, dep_version_string, ref_package_id, "
        "ref_version_string) VALUES (:w, '3.0.1', :f, '3.0.0') ON CONFLICT DO NOTHING",
        w=ids["werkzeug"],
        f=ids["flask"],
    )
    graph = (await client.get("/services/1/graph", headers=auth)).json()["data"]
    edges = {(e["source"], e["target"]) for e in graph["edges"]}
    flask, werk = f"{ids['flask']}@3.0.0", f"{ids['werkzeug']}@3.0.1"
    assert (flask, werk) in edges and (werk, flask) not in edges


async def test_a_moved_service_imports_the_same_commit_again(client, reseed):
    from tests.test_onboarding import hdr, new_team

    h = hdr(uuid.uuid4())
    tid = await new_team(client, h)
    with mock_upstreams() as router:
        installed("acme/shop", router=router, installation=77)
        router.get(f"{API}/repos/acme/shop").respond(
            200, json={"id": 555, "default_branch": "main"}
        )
        head_ref = router.get(f"{API}/repos/acme/shop/git/ref/heads/main")
        head_ref.respond(200, json={"object": {"sha": SHA}})
        router.get(f"{API}/repos/acme/shop/contents").respond(404)
        router.get(f"{API}/repos/acme/shop/contents/api").respond(404)
        body = {"team_id": tid, "repo_url": "https://github.com/acme/shop"}
        r = await client.post("/services", json=body, headers=h)
        assert r.json()["data"]["import_status"] == "no_manifest"
        sid = r.json()["data"]["service_id"]
        again = await client.patch(f"/services/{sid}", json={"name": "x"}, headers=h)
        assert again.json()["data"]["import_status"] is None
        moved = await client.patch(f"/services/{sid}", json={"root_path": "api"}, headers=h)
        assert moved.json()["data"]["import_status"] == "no_manifest"  # not "unchanged"


async def test_reinstall_refreshes_the_installation_id_and_still_matches(client, reseed):
    await run_sql(
        "UPDATE service SET github_repo_id = 111, github_installation_id = 4 WHERE service_id = 1"
    )
    body = {
        "action": "added",
        "installation": {"id": 5},
        "repositories_added": [{"id": 111, "full_name": REPO}],
    }
    with mock_upstreams() as router:
        installed(REPO, router=router)
        router.get(f"{API}/repos/{REPO}").respond(200, json={"default_branch": "main"})
        head(router)
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt")
        r = await post(client, body, event="installation_repositories")
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await scalar("SELECT github_installation_id FROM service WHERE service_id = 1") == 5


@respx.mock
async def test_token_for_a_repo_outside_the_installation_selection_is_none(monkeypatch):

    respx.post(f"{API}/app/installations/5/access_tokens").respond(422, json={})
    async with httpx.AsyncClient() as c:
        assert await github.repo_token(c, REPO, {"contents": "read"}, 5) is None


async def test_lockfile_only_import_is_a_locked_deployment(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt", "uv.lock"])
        raw(router, "requirements.txt")
        raw(router, "uv.lock", (FIXTURES / "uv.lock").read_text())
        await post(client, push(("uv.lock",)), event="push")
    q = before + 1
    locked = "SELECT locked FROM deployment WHERE service_id = 1 AND deploy_seq = :q"
    assert await scalar(locked, q=q) is True
    names = await scalar(
        "SELECT array_agg(p.name) FROM resolves_to r JOIN package p USING (package_id) "
        "WHERE r.service_id = 1 AND r.deploy_seq = :q",
        q=q,
    )
    assert "flask" in names and "werkzeug" in names


async def test_create_service_imports_and_survives_an_import_failure(client, monkeypatch):
    from tests.test_onboarding import hdr, new_team

    monkeypatch.setattr(github, "app_jwt", lambda: "app-jwt")
    h = hdr(uuid.uuid4())
    tid = await new_team(client, h)
    ref = f"{API}/repos/acme/shop/git/ref/heads/main"
    with mock_upstreams() as router:
        installed("acme/shop", router=router, installation=77)
        info = {"id": 555, "default_branch": "main"}
        router.get(f"{API}/repos/acme/shop").respond(200, json=info)
        failing = router.get(ref).respond(500)
        body = {"team_id": tid, "repo_url": "https://github.com/acme/shop"}
        r = await client.post("/services", json=body, headers=h)
        assert r.status_code == 201 and r.json()["data"]["import_status"] == "failed"
        sid = r.json()["data"]["service_id"]
        failing.respond(200, json={"object": {"sha": SHA}})
        router.get(f"{API}/repos/acme/shop/contents/api").respond(404)
        moved = await client.patch(f"/services/{sid}", json={"root_path": "api"}, headers=h)
        assert moved.status_code == 200 and moved.json()["data"]["import_status"] == "no_manifest"
        renamed = await client.patch(f"/services/{sid}", json={"name": "shop-api"}, headers=h)
        assert renamed.json()["data"]["import_status"] is None  # nothing moved: no re-import


LATEST_PACKAGES = (
    "SELECT count(*) FROM resolves_to WHERE service_id = 1 AND deploy_seq = "
    "(SELECT max(deploy_seq) FROM deployment WHERE service_id = 1 AND environment = 'production')"
)


async def test_deleting_the_last_manifest_empties_the_service_once(client, auth, reseed):
    before = await deployments(1)
    assert await scalar(LATEST_PACKAGES) > 0
    gone = {"commits": [{"added": [], "modified": [], "removed": ["requirements.txt"]}]}
    for sha in (SHA, "c" * 40):  # the second push finds nothing left to clear
        with mock_upstreams() as router:
            installed(REPO, router=router)
            head(router, sha)
            listing(router, "", ["README.md"])
            r = await post(client, push(sha=sha, **gone), event="push", headers_extra=hdr())
        assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await scalar(LATEST_PACKAGES) == 0 and await deployments(1) == before + 1
    services = (await client.get("/services", headers=auth)).json()["data"]
    assert next(s["vuln_count"] for s in services if s["service_id"] == 1) == 0
    assert (await client.get("/services/1/graph", headers=auth)).json()["data"]["nodes"] == []


async def test_a_manifest_with_no_packages_left_empties_the_service(client, reseed):
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt", "")
        await post(client, push(), event="push", headers_extra=hdr())
    assert await scalar(LATEST_PACKAGES) == 0


async def test_an_unreadable_manifest_keeps_the_last_import(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["package.json"])
        raw(router, "package.json", "{not json")
        await post(client, push(("package.json",)), event="push")
    assert await deployments(1) == before and await scalar(LATEST_PACKAGES) > 0


@pytest.mark.parametrize("names", [["requirements.txt"], ["README.md"]])
async def test_a_commit_overtaken_during_its_import_is_not_written(client, reseed, names):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        shas = [httpx.Response(200, json={"object": {"sha": s}}) for s in (SHA, "d" * 40)]
        router.get(f"{API}/repos/{REPO}/git/ref/heads/main").mock(side_effect=shas)
        listing(router, "", names)
        raw(router, "requirements.txt")
        r = await post(client, push(), event="push")
    assert r.status_code == 200 and r.json()["data"] == {"services": 1, "imported": 0}
    assert await deployments(1) == before
    assert await scalar("SELECT count(*) FROM service_import") == 0  # a later push back may import


async def test_included_requirements_are_imported(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt", "-r requirements/prod.txt\n")
        raw(router, "requirements/prod.txt", REQS)
        r = await post(client, push(["requirements/prod.txt"]), event="push", headers_extra=hdr())
        assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1
    assert await scalar(
        "SELECT count(*) FROM resolves_to WHERE service_id = 1 AND deploy_seq = :q", q=before + 1
    )


async def test_a_push_to_an_included_file_alone_imports_again(client, reseed):
    before, newer = await deployments(1), "e" * 40
    with mock_upstreams() as router:
        installed(REPO, router=router)
        shas = [SHA] * 2 + [newer] * 2
        router.get(f"{API}/repos/{REPO}/git/ref/heads/main").mock(
            side_effect=[httpx.Response(200, json={"object": {"sha": s}}) for s in shas]
        )
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt", "-r deps/base.txt\n")
        raw(router, "deps/base.txt", REQS)
        await post(client, push(), event="push", headers_extra=hdr())
        body = push(["deps/base.txt"], sha=newer)
        r = await post(client, body, event="push", headers_extra=hdr())
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 2


async def test_berry_workspace_dev_dependencies_are_not_imported(client, reseed):
    lock = (
        "__metadata:\n  version: 8\n\n"
        '"web@workspace:packages/web":\n  resolution: "web@workspace:packages/web"\n'
        "  dependencies:\n    lodash: ^4\n    jest: ^29\n\n"
        '"lodash@npm:^4":\n  resolution: "lodash@npm:4.17.21"\n\n'
        '"jest@npm:^29":\n  resolution: "jest@npm:29.0.0"\n'
    )
    member = json.dumps({"dependencies": {"lodash": "^4"}, "devDependencies": {"jest": "^29"}})
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["yarn.lock"])
        raw(router, "yarn.lock", lock)
        raw(router, "packages/web/package.json", member)
        r = await post(client, push(["yarn.lock"]), event="push", headers_extra=hdr())
    assert r.json()["data"] == {"services": 1, "imported": 1}
    assert (
        await scalar(
            "SELECT string_agg(p.name, ',') FROM resolves_to r JOIN package p USING (package_id) "
            "WHERE r.service_id = 1 AND r.deploy_seq = "
            "(SELECT max(deploy_seq) FROM deployment WHERE service_id = 1)"
        )
        == "lodash"
    )
    assert await github_import._read_sources(1) == {"packages/web/package.json"}


async def test_unreadable_include_keeps_the_last_deployment(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt", "-r requirements/prod.txt\n")
        router.get(f"{API}/repos/{REPO}/contents/requirements/prod.txt").respond(404)
        r = await post(client, push(), event="push", headers_extra=hdr())
        assert r.json()["data"] == {"services": 1, "imported": 0}
    assert await deployments(1) == before
    assert await scalar("SELECT count(*) FROM service_import WHERE service_id = 1") == 0


async def test_unread_constraints_do_not_fail_the_import(client, reseed):
    before = await deployments(1)
    with mock_upstreams() as router:
        installed(REPO, router=router)
        head(router)
        listing(router, "", ["requirements.txt"])
        raw(router, "requirements.txt", "-c https://releases.example.org/upper.txt\n" + REQS)
        r = await post(client, push(), event="push", headers_extra=hdr())
        assert r.json()["data"] == {"services": 1, "imported": 1}
    assert await deployments(1) == before + 1


async def test_add_service_returns_why_the_import_failed(monkeypatch):
    why = "requirements.txt includes requirements/prod.txt, which could not be read"

    async def failed(session, service_id):
        return {"status": "failed", "error": why}

    monkeypatch.setattr(github_import, "import_default_branch", failed)
    assert await services._import(None, 1) == {"import_status": "failed", "import_error": why}


async def test_push_stores_a_renamed_repository_url(client, reseed):
    await run_sql("UPDATE service SET github_repo_id = 111 WHERE service_id = 1")
    body = push(["README.md"])
    body["repository"]["html_url"] = "https://github.com/Acme/Renamed"
    r = await post(client, body, event="push", headers_extra=hdr())
    assert r.status_code == 200, r.text
    url = await scalar("SELECT repo_url FROM service WHERE service_id = 1")
    assert url == normalize_repo_url("https://github.com/Acme/Renamed")


async def test_pr_gate_inspects_a_newly_included_file():
    with mock_upstreams() as router:
        router.get(f"{API}/repos/{REPO}/contents/extra.txt").respond(200, text="flask==2.0.1\n")
        f = {
            "filename": "requirements.txt",
            "patch": "@@ -0,0 +1 @@\n+-r extra.txt",
            "contents_url": f"{API}/repos/{REPO}/contents/requirements.txt?ref={SHA}",
        }
        async with httpx.AsyncClient() as http_client:
            deps, notes = await github.included_deps(http_client, REPO, f, {})
    assert deps == [("pypi", "flask", "2.0.1")] and notes == []


@pytest.mark.parametrize(
    "name, dev",
    [
        ("requirements-dev.txt", True),
        ("test-requirements.txt", True),
        ("requirements/tests.txt", True),
        ("requirements.testing.txt", True),
        ("requirements-latest.txt", False),  # "test" inside a word is not a dev marker
        ("requirements/device.txt", False),
        ("requirements.txt", False),
    ],
)
def test_dev_files_are_named_by_whole_words(name, dev):
    assert github.is_dev(name) is dev
