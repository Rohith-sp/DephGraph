"""Regressions from the test run on 18 real repositories."""

import json

import pytest

from app.config import Settings
from app.database import SessionLocal, get_mongo
from app.models.mongo import raw_manifests
from app.routers.remediation import drop_undeclared
from app.services.manifest_parser import parse_manifest
from app.services.queries import latest_seq
from tests.github_app import installed
from tests.test_github_import import (  # noqa: F401 -- _cfg: fixture
    _cfg,
    add_service,
    head,
    listing,
    push,
    raw,
)
from tests.test_pr_gate import post
from tests.upstream import mock_upstreams

PNPM_ENV = """---
lockfileVersion: '9.0'
importers:
  .:
    packageManagerDependencies:
      pnpm: {specifier: 12.30.1, version: 12.30.1}
packages:
  pnpm@12.30.1: {resolution: {integrity: x}}
snapshots:
  pnpm@12.30.1: {}
---
"""


def versions(eco: str, content: str, filename: str) -> dict[tuple[str, str], bool]:
    return {(p.name, p.version): p.is_direct for p in parse_manifest(eco, content, filename)}


def test_pnpm_env_document_is_not_the_project():
    lock = PNPM_ENV + """lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      ms: {specifier: ^2, version: 2.1.3}
packages:
  ms@2.1.3: {}
snapshots:
  ms@2.1.3: {}
"""
    assert versions("npm", lock, "pnpm-lock.yaml") == {("ms", "2.1.3"): True}


def test_pnpm_lockfile_13():
    lock = PNPM_ENV + """{
	"lockfileVersion": "13.0",
	"projects": {
		".": {
			"dependencies": {"a": {"specifier": "^1", "version": "1.0.0"}},
			"devDependencies": {"jest": {"specifier": "^29", "version": "29.0.0"}},
		},
	},
	"packages": {
		"a@1.0.0": {
			"dependencies": {"b": "1.0.0", "l": {"specifier": "file:l", "version": "file:l"}},
			"snapshots": [{"peerDependencies": {"ts": {"version": "5.0.0"}}},
				{"peerDependencies": {"ts": {"version": "6.0.0"}}}],
		},
		"b@1.0.0": {},
		"jest@29.0.0": {},
		"ts@5.0.0": {},
		"ts@6.0.0": {},
	},
}
"""
    assert versions("npm", lock, "pnpm-lock.yaml") == {
        ("a", "1.0.0"): True,
        ("b", "1.0.0"): False,
        ("ts", "5.0.0"): False,
        ("ts", "6.0.0"): False,
    }


def test_uv_path_and_git_packages_are_not_roots():
    registry = 'source = { registry = "https://pypi.org/simple" }\n'
    lock = (
        '[[package]]\nname = "app"\nversion = "1"\nsource = { editable = "." }\n'
        'dependencies = [{ name = "anyio" }]\n'
        f'[[package]]\nname = "anyio"\nversion = "4.0"\n{registry}'
        '[[package]]\nname = "plugin"\nversion = "1"\nsource = { directory = "plugin" }\n'
        'dependencies = [{ name = "flask" }]\n'
        f'[[package]]\nname = "flask"\nversion = "3.0"\n{registry}'
    )
    assert versions("pypi", lock, "uv.lock") == {("anyio", "4.0"): True}


def test_dev_dependencies_are_not_production():
    manifest = json.dumps({"dependencies": {"a": "^1"}, "devDependencies": {"jest": "^29"}})
    assert versions("npm", manifest, "package.json") == {("a", "1"): True}
    cargo = '[dependencies]\na="1.0"\n[dev-dependencies]\nb="1.0"\n[build-dependencies]\nc="1.0"\n'
    assert set(versions("cargo", cargo, "Cargo.toml")) == {("a", "1.0"), ("c", "1.0")}


@pytest.mark.parametrize(
    "eco,filename,content,message",
    [
        (
            "npm",
            "package-lock.json",
            '{\n  "a" 1}',
            "package-lock.json is not valid JSON (line 2, column 7)",
        ),
        ("cargo", "Cargo.lock", "a =", "cargo.lock is not valid TOML"),
        ("npm", "pnpm-lock.yaml", "a: [", "pnpm-lock.yaml is not valid YAML (line 1, column 5)"),
        (
            "npm",
            "pnpm-lock.yaml",
            "lockfileVersion: '5.4'",
            "unsupported pnpm lockfile version 5.4",
        ),
        ("npm", "package.json", "[]", "package.json does not have the expected structure"),
    ],
)
def test_parser_errors_are_sentences(eco, filename, content, message):
    with pytest.raises(ValueError) as e:
        parse_manifest(eco, content, filename)
    assert str(e.value).startswith(message)


def upload(service_id: int, content: str) -> dict:
    return {
        "service_id": service_id,
        "ecosystem": "pypi",
        "content": content,
        "filename": "requirements.txt",
    }


async def test_upload_with_an_unread_include_is_refused(client, auth):
    r = await client.post(
        "/ingest/manifest", json=upload(1, "-r base.txt\nflask==2.0.1\n"), headers=auth
    )
    assert r.status_code == 422 and "base.txt" in r.json()["error"]


async def test_service_filter_lists_only_that_services_hits(client, auth, reseed):
    with mock_upstreams():
        for service_id, version in ((1, "2.0.1"), (2, "2.0.2")):
            body = upload(service_id, f"flask=={version}\n")
            assert (await client.post("/ingest/manifest", json=body, headers=auth)).is_success
    r = await client.get("/vulnerabilities?service=1&q=GHSA-test-0001", headers=auth)
    (item,) = r.json()["data"]["items"]
    assert [h["version"] for h in item["hits"]] == ["2.0.1"]
    assert [s["service_id"] for s in item["services"]] == [1]


async def test_fix_pr_only_where_the_manifest_declares_the_package():
    async with SessionLocal() as s:
        async with s.begin():
            seq = await latest_seq(s, 1)
        await raw_manifests().delete_many({"service_id": 1})

        def steps() -> list[dict]:
            return [
                {
                    "package": name,
                    "ecosystem": "npm",
                    "to_version": "2.0.0",
                    "targets": [{"service_id": 1, "can_open_pr": True}],
                }
                for name in ("express", "qs")
            ]

        async def flags() -> list[bool]:
            found = steps()
            assert await drop_undeclared(s, found)
            return [f["targets"][0]["can_open_pr"] for f in found]

        def doc(filename: str, content: str) -> dict:
            return {
                "service_id": 1,
                "ecosystem": "npm",
                "filename": filename,
                "raw_content": content,
                "sha256": filename,
                "deploy_seqs": [seq],
            }

        await raw_manifests().insert_one(doc("yarn.lock", "# yarn lockfile v1\n"))
        assert await flags() == [False, False]  # a lockfile alone declares nothing
        manifest = json.dumps({"dependencies": {"express": "^1.0.0"}})
        await raw_manifests().insert_one(doc("package.json", manifest))
        assert await flags() == [True, False]


async def test_unreadable_lockfile_fails_the_import_and_the_list_says_why(client, auth, reseed):
    sid = await add_service("broken-lock", "web")
    with mock_upstreams() as router:
        installed("acme/api-gateway", router=router)
        head(router)
        listing(router, "web", ["package.json", "pnpm-lock.yaml"])
        raw(router, "web/package.json", json.dumps({"dependencies": {"ms": "^2"}}))
        raw(router, "web/pnpm-lock.yaml", "lockfileVersion: '99.0'\n")
        await get_mongo()["import_sources"].delete_many({})
        await post(client, push(("web/package.json",)), event="push")
    listed = (await client.get("/services", headers=auth)).json()["data"]
    mine = next(s for s in listed if s["service_id"] == sid)
    assert mine["package_count"] == 0
    assert "unsupported pnpm lockfile version 99.0" in mine["last_error"]


def test_api_docs_are_off_in_production():
    assert Settings.model_construct(environment="production").openapi_url is None
    assert Settings.model_construct(environment="development").openapi_url == "/openapi.json"
