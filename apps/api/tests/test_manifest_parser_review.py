"""Regressions for reviewed parser bugs: includes, berry reachability, multi-version poetry,
go replace, cargo workspaces, npm workspaces/hosts, exclusive bounds."""

import json

import pytest

from app.services.manifest_parser import (
    berry_workspaces,
    expand_requirements,
    parse_manifest,
)


def got(eco: str, content: str, filename: str = "", **kw) -> dict[tuple[str, str], bool]:
    return {(p.name, p.version): p.is_direct for p in parse_manifest(eco, content, filename, **kw)}


async def expand(files: dict[str, str], path: str = "requirements.txt"):
    async def read(target: str) -> str | None:
        return files.get(target)

    return await expand_requirements(files[path], path, read)


async def test_requirement_includes_are_inlined_relative_to_the_including_file():
    files = {
        "requirements.txt": "-r requirements/prod.txt\n",
        "requirements/prod.txt": "--requirement=base.txt\n-c ../constraints.txt\nflask>=2\n",
        "requirements/base.txt": "django\n-r prod.txt\n",  # cycle
        "constraints.txt": "django==4.2\nflask==3.0\nunlisted==1.0\n",
    }
    content, unread = await expand(files)
    assert unread == []
    assert got("pypi", content) == {("django", "4.2"): True, ("flask", "3.0"): True}


@pytest.mark.parametrize("target", ["missing.txt", "../up.txt", "/etc/x", "https://x/r.txt"])
async def test_unreadable_include_is_reported_never_silently_empty(target):
    content, unread = await expand({"requirements.txt": f"-r {target}\n"})
    assert unread == [target]
    with pytest.raises(ValueError, match="not read"):
        parse_manifest("pypi", content, "requirements.txt")


def test_exclusive_and_upper_bounds_name_no_version():
    assert got("pypi", "a>1.0\nb<2.0\nc>1.0,>=1.2\n") == {("c", "1.2"): True}
    deps = {"a": "<2.0.0", "b": "> 1.0", "c": "<=3", "d": "<3 >=1.5", "e": "^1.x"}
    assert got("npm", json.dumps({"dependencies": deps})) == {
        ("d", "1.5"): True,
        ("e", "1.0"): True,
    }


def test_go_replace_swaps_versions_and_drops_local_paths():
    mod = """require (
    a/b v1.2.3
    c/d v1.0.0 // indirect
    e/f v1.0.0
    g/h v1.0.0
)
replace a/b => a/b v1.2.5
replace (
    c/d v1.0.0 => fork/d v1.0.1
    e/f => ../f
    g/h v9.9.9 => g/h v9.9.10
)
"""
    assert got("go", mod) == {
        ("a/b", "v1.2.5"): True,
        ("fork/d", "v1.0.1"): False,
        ("g/h", "v1.0.0"): True,
    }


def test_cargo_workspace_and_target_dependencies():
    toml = """[workspace.dependencies]
serde = "1.0"
rand = { version = "0.8" }
[dependencies]
serde = { workspace = true }
[target.'cfg(unix)'.dependencies]
libc = "0.2"
[target.'cfg(unix)'.dev-dependencies]
nope = "1"
"""
    assert set(got("cargo", toml)) == {("serde", "1.0"), ("rand", "0.8"), ("libc", "0.2")}


def lock_entry(name: str, version: str, extra: str = "") -> str:
    return f'[[package]]\nname = "{name}"\nversion = "{version}"\n{extra}'


def test_poetry_lock_keeps_both_versions_of_a_name():
    lock = (
        lock_entry("numpy", "1.24.4")
        + lock_entry("numpy", "1.26.0")
        + lock_entry("pandas", "2.0.0", '[package.dependencies]\nnumpy = "*"\n')
    )
    pyproject = '[tool.poetry.dependencies]\npandas = "^2"\n'
    out = parse_manifest("pypi", lock, "poetry.lock", pyproject=pyproject)
    assert {p.version for p in out if p.name == "numpy"} == {"1.24.4", "1.26.0"}
    assert len(next(p for p in out if p.name == "pandas").deps) == 2


def test_poetry_lock_with_marks_takes_direct_from_pyproject():
    mark = 'category = "main"\n'
    lock = lock_entry("django", "4.2", mark) + lock_entry("asgiref", "3.7", mark)
    pyproject = '[tool.poetry.dependencies]\ndjango = "^4"\n'
    assert got("pypi", lock, "poetry.lock", pyproject=pyproject) == {
        ("django", "4.2"): True,
        ("asgiref", "3.7"): False,
    }


def berry(name: str, rng: str, ver: str, deps: str = "") -> str:
    return f'"{name}@npm:{rng}":\n  resolution: "{name}@npm:{ver}"\n{deps}\n'


def test_yarn_berry_keeps_only_what_production_reaches():
    lock = (
        "__metadata:\n  version: 8\n\n"
        '"app@workspace:.":\n  resolution: "app@workspace:."\n'
        "  dependencies:\n    a: ^1\n    jest: ^29\n"
        '    p: "patch:p@npm%3A^1#./x.patch"\n\n'
        + berry("a", "^1", "1.0.0", "  dependencies:\n    b: ^1\n")
        + berry("b", "^1", "1.0.0")
        + berry("jest", "^29", "29.0.0", "  dependencies:\n    jest-core: ^29\n")
        + berry("jest-core", "^29", "29.0.0")
        + berry("orphan", "^1", "1.0.0")
        + '"p@patch:p@npm%3A^1#./x.patch":\n'
        + '  resolution: "p@patch:p@npm%3A1.2.0#./x.patch::hash=1"\n'
    )
    manifest = json.dumps({"dependencies": {"a": "^1"}, "devDependencies": {"jest": "^29"}})
    assert got("npm", lock, "yarn.lock", package_json=manifest) == {
        ("a", "1.0.0"): True,
        ("b", "1.0.0"): False,
        ("p", "1.2.0"): True,
    }
    assert ("orphan", "1.0.0") not in got("npm", lock, "yarn.lock")


def test_yarn_berry_member_dev_dependencies_are_dropped():
    lock = (
        "__metadata:\n  version: 8\n\n"
        '"app@workspace:.":\n  resolution: "app@workspace:."\n  dependencies:\n    a: ^1\n\n'
        '"web@workspace:packages/web":\n  resolution: "web@workspace:packages/web"\n'
        "  dependencies:\n    b: ^1\n    jest: ^29\n\n"
        + berry("a", "^1", "1.0.0")
        + berry("b", "^1", "1.0.0")
        + berry("jest", "^29", "29.0.0")
    )
    manifests = {
        ".": json.dumps({"dependencies": {"a": "^1"}}),
        "packages/web": json.dumps(
            {"dependencies": {"b": "^1"}, "devDependencies": {"jest": "^29"}}
        ),
    }
    assert berry_workspaces(lock) == ["packages/web"]
    assert set(got("npm", lock, "yarn.lock", package_json=manifests)) == {
        ("a", "1.0.0"),
        ("b", "1.0.0"),
    }


def test_npm_workspace_nested_dependency_is_direct():
    lock = {
        "packages": {
            "": {"dependencies": {"lodash": "^4"}},
            "packages/a": {"dependencies": {"lodash": "^3"}},
            "node_modules/lodash": {"version": "4.0.0"},
            "packages/a/node_modules/lodash": {"version": "3.0.0"},
        }
    }
    assert got("npm", json.dumps(lock), "package-lock.json") == {
        ("lodash", "4.0.0"): True,
        ("lodash", "3.0.0"): True,
    }


def test_npm_github_packages_registry_is_kept():
    def at(url: str) -> dict:
        return {"version": "1.0.0", "resolved": url}

    lock = {
        "packages": {
            "node_modules/reg": at("https://npm.pkg.github.com/download/@o/reg/1.0.0/x"),
            "node_modules/tar": at("https://codeload.github.com/o/r/tar.gz/abc"),
            "node_modules/rel": at("https://github.com/o/r/releases/download/v1/x.tgz"),
        }
    }
    assert set(got("npm", json.dumps(lock), "package-lock.json")) == {("reg", "1.0.0")}
