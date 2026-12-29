"""Parse dependency manifests into (name, version, is_direct) rows."""

import json
import posixpath
import re
import tomllib
from collections.abc import Awaitable, Callable, Hashable, Iterable
from dataclasses import dataclass
from urllib.parse import urlparse

import structlog
import yaml
from packaging.requirements import InvalidRequirement, Requirement

log = structlog.get_logger()

MAX_NAME, MAX_VERSION = 255, 100  # package.name / version_string column widths
MAX_PACKAGES = 20_000  # a 1 MB lockfile holds at most a few tens of thousands of entries


@dataclass(frozen=True)
class ParsedPackage:
    name: str
    version: str
    is_direct: bool = True
    deps: tuple[tuple[str, str], ...] = ()  # (name, version) edges, lockfiles only


def normalize_pypi(name: str) -> str:
    """PEP 503 name normalization."""
    return re.sub(r"[-_.]+", "-", name).lower()


# -r/-c/--requirement/--constraint <file>, with a space, "=" or nothing after the short forms
INCLUDE = re.compile(r"(-r|-c|--requirement(?=[\s=])|--constraint(?=[\s=]))[\s=]*([^\s#]+)")
MAX_INCLUDE_DEPTH, MAX_INCLUDES = 5, 20
# comment lines wrapping an inlined constraints file, so the flattened text stays self-contained
CONSTRAINTS_BEGIN, CONSTRAINTS_END = "#:constraints", "#:end-constraints"


class UnreadIncludeError(ValueError):
    """Nothing to report, but only because an included file was never read."""


def _requirement_lines(content: str) -> list[str]:
    return content.replace("\r\n", "\n").replace("\\\n", " ").splitlines()


async def expand_requirements(
    content: str, path: str, read: Callable[[str], Awaitable[str | None]]
) -> tuple[str, list[str]]:
    """Inline the files a requirements file includes, relative to the including file.

    `path` is the file's repo path, `read` returns a repo file's text or None when it cannot.
    Returns (flattened text, includes not read); an unread include keeps its line in the text.
    """
    unread: list[str] = []
    seen = {(False, path)}

    async def walk(text: str, path: str, depth: int, constraint: bool) -> list[str]:
        out: list[str] = []
        for line in _requirement_lines(text):
            if not (m := INCLUDE.match(line.strip())):
                out.append(line)
                continue
            is_c = constraint or m[1] in ("-c", "--constraint")
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), m[2]))
            if (is_c, target) in seen:
                continue
            outside = "://" in m[2] or m[2].startswith("/") or target.split("/")[0] == ".."
            child = None
            if not outside and depth < MAX_INCLUDE_DEPTH and len(seen) <= MAX_INCLUDES:
                child = await read(target)
            if child is None:
                unread.append(re.sub(r"//[^/@]*@", "//", m[2]))  # no URL credentials in errors
                out.append(line)
                continue
            seen.add((is_c, target))
            body = await walk(child, target, depth + 1, is_c)
            if is_c and not constraint:
                body = [CONSTRAINTS_BEGIN, *body, CONSTRAINTS_END]
            out += body
        return out

    return "\n".join(await walk(content, path, 0, False)), unread


def unread_requirements(expanded: str) -> list[str]:
    """-r targets left in `expand_requirements` output. Unread constraints are not listed: they only
    pin versions of packages named elsewhere."""
    missing, in_constraints = [], False
    for line in _requirement_lines(expanded):
        if line in (CONSTRAINTS_BEGIN, CONSTRAINTS_END):
            in_constraints = line == CONSTRAINTS_BEGIN
        elif (m := INCLUDE.match(line.strip())) and m[1] in ("-r", "--requirement"):
            if not in_constraints:
                missing.append(re.sub(r"//[^/@]*@", "//", m[2]))
    return missing


def parse_requirements(content: str) -> list[ParsedPackage]:
    listed: list[tuple[str, str | None, str | None]] = []  # (name, pinned, lower bound)
    constraints: dict[str, tuple[str | None, str | None]] = {}
    unread: list[str] = []
    in_constraints = False
    for raw in _requirement_lines(content):
        if raw in (CONSTRAINTS_BEGIN, CONSTRAINTS_END):
            in_constraints = raw == CONSTRAINTS_BEGIN
            continue
        if m := INCLUDE.match(raw.strip()):  # left in the text only when nobody read it
            unread.append(re.sub(r"//[^/@]*@", "//", m[2]))
            continue
        line = re.split(r"\s+#|\s--", raw.strip(), maxsplit=1)[0].strip()
        if not line or line.startswith(("#", "-")):  # comments, -e/--index-url
            continue
        try:
            req = Requirement(line)
        except InvalidRequirement:
            log.warning("requirement_unparseable", line=line)
            continue
        specs = {s.operator: s.version.removesuffix(".*") for s in req.specifier}
        # an exclusive bound (> or <) names a version that cannot be installed
        pinned = specs.get("==") or specs.get("===")
        lower = specs.get(">=") or specs.get("~=")
        if in_constraints:
            constraints[normalize_pypi(req.name)] = (pinned, lower)
        else:
            listed.append((normalize_pypi(req.name), pinned, lower))
    out: list[ParsedPackage] = []
    for name, pinned, lower in listed:
        c_pinned, c_lower = constraints.get(name, (None, None))
        if version := pinned or c_pinned or lower or c_lower:
            out.append(ParsedPackage(name, version))
        else:
            log.warning("requirement_unversioned", name=name)
    if unread:
        log.warning("requirement_includes_unread", includes=unread)
        if not out:
            raise UnreadIncludeError(
                f"No versioned packages: included file(s) not read: {', '.join(unread)}. "
                "Upload them too, or import the service from its repository."
            )
    return out


def _clean_range(spec: str) -> str | None:
    """'^1.2.3', '>=1.0 <2', '1.x' -> first concrete version, else None. Upper bounds, exclusive
    lower bounds and exclusions name no installable version."""
    spec = re.sub(r"([<>=!~^])\s+", r"\1", spec.strip()).split("||")[0]
    for tok in re.split(r"[\s,]+", spec):
        if tok.startswith(("<", "!")) or (tok.startswith(">") and not tok.startswith(">=")):
            continue
        ver = re.sub(r"\.[xX*]", ".0", re.sub(r"^[\^~>=v]+", "", tok))
        return ver if re.match(r"\d", ver) else None
    return None


def parse_package_json(content: str) -> list[ParsedPackage]:
    doc = json.loads(content)
    out = []
    for name, spec in (doc.get("dependencies") or {}).items():  # devDependencies: never production
        ver = _clean_range(str(spec))
        if ver is None:
            log.warning("npm_unversioned", name=name, spec=spec)
            continue
        out.append(ParsedPackage(name, ver))
    return out


def parse_cargo(content: str) -> list[ParsedPackage]:
    doc = tomllib.loads(content)
    out = []
    inherited = (doc.get("workspace") or {}).get("dependencies") or {}
    sections = ("dependencies", "build-dependencies")  # build deps are compiled in; dev are not
    targets = [doc, *(doc.get("target") or {}).values()]
    tables = [t.get(s) for t in targets for s in sections]
    for table in [*tables, inherited]:
        for name, spec in (table or {}).items():
            if isinstance(spec, dict) and spec.get("workspace"):
                spec = inherited.get(name, spec)
            raw = spec if isinstance(spec, str) else spec.get("version")
            ver = _clean_range(raw) if raw else None
            if ver is None:  # path/git deps carry no registry version
                log.warning("cargo_unversioned", name=name)
                continue
            real = name if isinstance(spec, str) else spec.get("package", name)
            out.append(ParsedPackage(real, ver))
    return out


def parse_go_mod(content: str) -> list[ParsedPackage]:
    out = []
    in_block = False
    replaced: dict[tuple[str, str | None], list[str]] = {}  # (module, version or any) -> target
    for raw in content.splitlines():
        code, _, comment = raw.partition("//")
        line = code.strip()
        if "=>" in line:  # only replace directives have it, single-line or inside a block
            old, new = (side.split() for side in line.removeprefix("replace ").split("=>", 1))
            if old and new:
                replaced[old[0], old[1] if len(old) > 1 else None] = new
        elif line == "require (":
            in_block = True
        elif in_block and line == ")":
            in_block = False
        elif in_block or line.startswith("require "):
            parts = line.removeprefix("require ").split()
            if len(parts) == 2:
                out.append(ParsedPackage(parts[0], parts[1], "indirect" not in comment))
    resolved = []
    for p in out:
        new = replaced.get((p.name, p.version)) or replaced.get((p.name, None))
        if new is None:
            resolved.append(p)
        elif not new[0].startswith((".", "/")) and len(new) > 1:  # a local path has no version
            resolved.append(ParsedPackage(new[0], new[1], p.is_direct))
    return resolved


def _walk[K: Hashable](start: Iterable[K], children: Callable[[K], Iterable[K]]) -> set[K]:
    """Everything reachable from `start` (inclusive) in a dependency graph."""
    seen: set[K] = set()
    todo = list(start)
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(children(node))
    return seen


def _registry_version(ver: str) -> bool:
    """False for link:/file:/git/alias specifiers, which carry no registry version."""
    return bool(re.match(r"\d", ver)) and not re.search(r"[:/]", ver)


def parse_pyproject(content: str) -> list[ParsedPackage]:
    """PEP 621 `dependencies` + Poetry main group; optional extras and dev groups are ignored."""
    doc = tomllib.loads(content)
    out = parse_requirements("\n".join(doc.get("project", {}).get("dependencies") or []))
    poetry = doc.get("tool", {}).get("poetry", {})
    main = {**(poetry.get("dependencies") or {})}
    main.update(poetry.get("group", {}).get("main", {}).get("dependencies") or {})
    for name, spec in main.items():
        if name.lower() == "python":
            continue
        if isinstance(spec, dict):
            spec = spec.get("version")
        ver = _clean_range(spec) if isinstance(spec, str) else None
        if ver is None:
            log.warning("poetry_unversioned", name=name)
            continue
        out.append(ParsedPackage(normalize_pypi(name), ver))
    return out


def parse_uv_lock(content: str) -> list[ParsedPackage]:
    pkgs = tomllib.loads(content).get("package") or []
    by_name: dict[str, list[int]] = {}
    for i, p in enumerate(pkgs):
        by_name.setdefault(p["name"], []).append(i)

    def match(d: dict) -> list[int]:
        return [
            j
            for j in by_name.get(d["name"], [])
            if "version" not in d or pkgs[j].get("version") == d["version"]
        ]

    wanted: dict[int, set[str]] = {}  # extras any package asks of another: httpx[http2]
    for p in pkgs:
        for d in p.get("dependencies") or []:
            for j in match(d):
                wanted.setdefault(j, set()).update(d.get("extra") or [])

    def deps(i: int) -> list[int]:
        optional = pkgs[i].get("optional-dependencies") or {}
        extra = [d for x in wanted.get(i, ()) for d in optional.get(x, [])]
        return [j for d in [*(pkgs[i].get("dependencies") or []), *extra] for j in match(d)]

    def registry(i: int) -> bool:
        return "registry" in pkgs[i].get("source", {})

    # only the project and its workspace members are roots; git/url/path packages are dependencies
    roots = [i for i, p in enumerate(pkgs) if {"editable", "virtual"} & p.get("source", {}).keys()]
    direct = {j for i in roots for j in deps(i)}
    prod = _walk(direct, deps)  # dev-dependencies sit under their own key, so are never reached
    return [
        ParsedPackage(
            normalize_pypi(pkgs[i]["name"]),
            pkgs[i]["version"],
            i in direct,
            tuple(
                (normalize_pypi(pkgs[j]["name"]), pkgs[j]["version"])
                for j in deps(i)
                if registry(j)
            ),
        )
        for i in sorted(prod)
        if registry(i)
    ]


def _poetry_main_names(pyproject: str) -> set[str]:
    doc = tomllib.loads(pyproject)
    names = {
        normalize_pypi(Requirement(r).name)
        for r in doc.get("project", {}).get("dependencies") or []
    }
    poetry = doc.get("tool", {}).get("poetry", {})
    main = {**(poetry.get("dependencies") or {})}
    main.update(poetry.get("group", {}).get("main", {}).get("dependencies") or {})
    return names | {normalize_pypi(n) for n in main if n.lower() != "python"}


def parse_poetry_lock(content: str, pyproject: str | None = None) -> list[ParsedPackage]:
    """Dev packages are told apart by `category`/`groups` (lock-version < 2.0 or >= 2.1); a 2.0
    lock has neither, so the sibling pyproject.toml's main dependencies decide, if given."""
    pkgs = tomllib.loads(content).get("package") or []
    pkgs = [p for p in pkgs if p.get("source", {}).get("type", "legacy") == "legacy"]
    # two versions of one name can be locked (different python markers)
    by_key = {(normalize_pypi(p["name"]), p["version"]): p for p in pkgs}
    versions: dict[str, list[tuple[str, str]]] = {}
    for key in by_key:
        versions.setdefault(key[0], []).append(key)

    def children(key: tuple[str, str]) -> list[tuple[str, str]]:
        deps = map(normalize_pypi, by_key[key].get("dependencies") or {})
        return [k for d in deps for k in versions.get(d, [])]

    # poetry.lock does not mark direct deps, so without a pyproject all count as direct
    direct = None if pyproject is None else _poetry_main_names(pyproject)
    if any("category" in p or "groups" in p for p in pkgs):
        keep = {
            k
            for k, p in by_key.items()
            if p.get("category", "main") == "main" and "main" in p.get("groups", ["main"])
        }
    elif direct is not None:
        keep = _walk([k for k in by_key if k[0] in direct], children)
    else:
        # shortcut: a lock-version 2.0 poetry.lock alone cannot tell dev from main, so dev
        # packages are included; upgrade by ingesting pyproject.toml alongside.
        log.warning("poetry_lock_dev_unknown")
        keep = set(by_key)
    return [
        ParsedPackage(
            *k,
            direct is None or k[0] in direct,
            tuple(c for c in children(k) if c in keep),
        )
        for k in by_key
        if k in keep
    ]


def parse_cargo_lock(content: str) -> list[ParsedPackage]:
    pkgs = tomllib.loads(content).get("package") or []
    versions: dict[str, list[str]] = {}
    for p in pkgs:
        versions.setdefault(p["name"], []).append(p["version"])

    def edges(p: dict) -> tuple[tuple[str, str], ...]:
        out = []
        for d in p.get("dependencies") or []:  # "name", "name 1.2.3" or "name 1.2.3 (source)"
            name, *rest = d.split()
            ver = rest[0] if rest else versions.get(name, [""])[0]
            if ver in versions.get(name, ()):
                out.append((name, ver))
        return tuple(out)

    direct = {n for p in pkgs if "source" not in p for n, _ in edges(p)}  # workspace members
    # Cargo.lock does not separate dev-dependencies, so those of workspace members are included
    return [
        ParsedPackage(p["name"], p["version"], p["name"] in direct, edges(p))
        for p in pkgs
        if p.get("source", "").startswith("registry+")
    ]


def _npm_registry(e: dict) -> bool:
    """False for git/file/tarball installs, which carry no registry version."""
    resolved = e.get("resolved")
    return resolved is None or (
        resolved.startswith(("http://", "https://"))
        # npm.pkg.github.com is a registry; only these hosts serve repository tarballs
        and urlparse(resolved).hostname not in ("github.com", "codeload.github.com")
    )


def parse_package_lock(content: str) -> list[ParsedPackage]:
    doc = json.loads(content)
    entries = doc.get("packages")
    if not isinstance(entries, dict):
        raise ValueError("package-lock.json needs lockfileVersion 2 or 3")
    # the root and every workspace member (a path outside node_modules) are the project's own
    roots = {p: e for p, e in entries.items() if "node_modules/" not in p and not e.get("link")}

    def resolve(path: str, dep: str) -> str | None:
        """Node resolution: the nearest node_modules/<dep> walking up from `path`."""
        cur = path
        while True:
            found = f"{cur}/node_modules/{dep}".lstrip("/")
            if found in entries or not cur:
                return found if found in entries else None
            cur = cur.rpartition("/")[0]

    wanted = {
        resolve(path, n)
        for path, r in roots.items()
        for section in ("dependencies", "optionalDependencies")
        for n in r.get(section) or {}
    }

    def edges(path: str, e: dict) -> tuple[tuple[str, str], ...]:
        out = []
        for dep in {**(e.get("dependencies") or {}), **(e.get("optionalDependencies") or {})}:
            hit = entries.get(resolve(path, dep) or "")
            if hit and hit.get("version"):
                out.append((hit.get("name", dep), hit["version"]))
        return tuple(out)

    out = []
    for path, e in entries.items():
        if "node_modules/" not in path or e.get("dev") or e.get("link"):
            continue
        if not e.get("version") or not _npm_registry(e):
            continue
        key = path.rsplit("node_modules/", 1)[-1]  # the alias when installed as npm:real@x
        out.append(ParsedPackage(e.get("name", key), e["version"], path in wanted, edges(path, e)))
    return out


def _pnpm_key(name: str, ver: object) -> str:
    """Snapshot/package key of a dependency entry: a plain version, or an alias like 'bar@1.0.0'."""
    ver = str(ver).lstrip("/")
    return ver if "@" in ver.split("(")[0] else f"{name}@{ver}"


def _pnpm_split(key: str) -> tuple[str, str]:
    """'/@a/b@1.0.0(peer@2)' or 'b@1.0.0' -> ('@a/b', '1.0.0')."""
    spec = key.lstrip("/").split("(")[0]
    name, _, ver = spec.rpartition("@")
    return name, ver


def _pnpm_children(entry: dict | None) -> list[str]:
    entry = entry or {}
    deps = {**(entry.get("optionalDependencies") or {}), **(entry.get("dependencies") or {})}
    keys = [_pnpm_key(n, v) for n, v in deps.items()]
    return [k for k in keys if _registry_version(_pnpm_split(k)[1])]


class _NoAliasLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):  # type: ignore[no-untyped-def]
        if self.check_event(yaml.AliasEvent):  # alias expansion is the YAML bomb vector
            raise yaml.YAMLError("YAML aliases are not supported")
        return super().compose_node(parent, index)


def _load_yaml(content: str) -> dict:
    # pnpm 10+ writes its own env lockfile first, then `---` and the project's: the last one counts
    # lockfileVersion 13 is JSON-like and tab-indented, which only the C loader takes
    content = re.sub(r"(?m)^\t+", lambda m: " " * len(m[0]), content)
    docs = [d for d in yaml.load_all(content, _NoAliasLoader) if d is not None]  # noqa: S506
    doc = docs[-1] if docs else None
    if not isinstance(doc, dict):
        raise ValueError("expected a YAML mapping")
    return doc


def _pnpm_package(key: str, direct: bool, entry: dict | None) -> ParsedPackage:
    return ParsedPackage(*_pnpm_split(key), direct, tuple(map(_pnpm_split, _pnpm_children(entry))))


def _pnpm13_snapshot(entry: dict | None) -> dict:
    """A lockfileVersion 13 `packages` entry as a v9 snapshot. Dependencies sit inline; resolved
    peers are listed per variant under `snapshots`."""
    entry = entry or {}
    out = {}
    for section in ("dependencies", "optionalDependencies"):
        out[section] = {
            n: v["version"] if isinstance(v, dict) else v
            for n, v in (entry.get(section) or {}).items()
        }
    for i, variant in enumerate(entry.get("snapshots") or []):
        for name, peer in (variant.get("peerDependencies") or {}).items():
            # one key per variant; the value carries the real name (read like an alias)
            out["dependencies"][f"{name}#{i}"] = f"{name}@{peer['version']}"
    return out


def parse_pnpm_lock(content: str) -> list[ParsedPackage]:
    doc = _load_yaml(content)
    version = str(doc.get("lockfileVersion", "?"))
    major = version.split(".")[0]
    if major not in ("6", "9", "13"):
        raise ValueError(f"unsupported pnpm lockfile version {version} (6, 9 and 13 are read)")
    # v6 without workspaces keeps them top-level
    importers = doc.get("projects" if major == "13" else "importers") or {".": doc}
    direct: set[str] = set()
    for imp in importers.values():
        for section in ("dependencies", "optionalDependencies"):  # not devDependencies
            for name, d in (imp.get(section) or {}).items():
                key = _pnpm_key(name, d.get("version", "") if isinstance(d, dict) else d)
                if _registry_version(_pnpm_split(key)[1]):
                    direct.add(key)
    snapshots = doc.get("snapshots")
    if major == "13":
        snapshots = {k: _pnpm13_snapshot(v) for k, v in (doc.get("packages") or {}).items()}
    if snapshots is None:  # v6: packages carry an explicit `dev` flag
        return [
            _pnpm_package(k, k.lstrip("/") in direct, v)
            for k, v in (doc.get("packages") or {}).items()
            if not v.get("dev") and _registry_version(_pnpm_split(k)[1])
        ]
    prod = _walk(direct, lambda k: _pnpm_children(snapshots.get(k)))
    return [_pnpm_package(k, k in direct, snapshots[k]) for k in prod if k in snapshots]


def _yarn_name(spec: str) -> str:
    """Real package name of a spec: 'x@^1' -> x, 'x@npm:@s/y@^4' -> @s/y (an alias of y)."""
    i = spec.index("@", 1)
    name, rng = spec[:i], spec[i + 1 :]
    return rng[4:].rpartition("@")[0] if rng.startswith("npm:") and "@" in rng[4:] else name


def _yarn_edges(
    deps: dict[str, str], by_spec: dict[str, tuple[str, str]], prefix: str
) -> tuple[tuple[str, str], ...]:
    found = (by_spec.get(f"{n}@{prefix}{r}") or by_spec.get(f"{n}@{r}") for n, r in deps.items())
    return tuple(f for f in found if f)


def berry_workspaces(content: str) -> list[str]:
    """Directories of a yarn berry lockfile's member workspaces (the root, ".", excluded), relative
    to the lockfile. Empty for yarn v1 and unreadable lockfiles."""
    if "__metadata:" not in content:
        return []
    try:
        found = [v.get("resolution", "") for v in _load_yaml(content).values()]
        return sorted({r.rpartition("@workspace:")[2] for r in found if "@workspace:" in r} - {"."})
    except MANIFEST_ERRORS:
        return []  # parse_manifest reports it


def _dev_only(package_json: str | None) -> set[str]:
    doc = json.loads(package_json) if package_json else {}
    prod = {**(doc.get("dependencies") or {}), **(doc.get("optionalDependencies") or {})}
    return set(doc.get("devDependencies") or {}) - set(prod)


def _parse_yarn_berry(
    content: str, package_json: str | dict[str, str] | None
) -> list[ParsedPackage]:
    """Only what a workspace reaches is kept. Berry lists a workspace's devDependencies among its
    dependencies, so each workspace's package.json says which are dev-only (without it, all count
    as production)."""
    doc = _load_yaml(content)
    by_spec: dict[str, tuple[str, str]] = {}
    by_name: dict[str, list[tuple[str, str]]] = {}
    nodes: dict[tuple[str, str], dict] = {}  # (name, version | resolution) -> its dependencies
    workspaces: list[tuple[str, dict]] = []
    for k, v in doc.items():
        if k == "__metadata":
            continue
        res, deps = v.get("resolution", ""), v.get("dependencies") or {}
        if "@workspace:" in res:
            workspaces.append((res, deps))
            continue
        name, _, ver = res.rpartition("@npm:")  # the real name, also for aliases
        if "@patch:" in res and (m := re.search(r"^(.+?)@patch:.*?npm%3A([^#:&]+)", res)):
            name, ver = m[1], m[2]  # a patched package is still that registry version
        if not name or not _registry_version(ver):  # git/portal/...: walked through, not listed
            name, ver = k[: k.index("@", 1)], res
        node = (name, ver)
        nodes.setdefault(node, {}).update(deps)
        for spec in k.split(","):
            by_spec[spec.strip()] = node
            by_name.setdefault(spec.strip()[: spec.strip().index("@", 1)], []).append(node)

    def children(deps: dict) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for n, r in deps.items():
            hit = by_spec.get(f"{n}@npm:{r}") or by_spec.get(f"{n}@{r}")
            # a `resolutions` override renames the descriptor: keep every version of that name
            out += [hit] if hit else by_name.get(n, [])
        return out

    manifests = {".": package_json} if isinstance(package_json, str) else package_json or {}
    direct: set[tuple[str, str]] = set()
    for res, deps in workspaces:
        dev = _dev_only(manifests.get(res.rpartition("@workspace:")[2]))
        direct.update(children({n: r for n, r in deps.items() if n not in dev}))
    keep = _walk(direct, lambda n: children(nodes[n])) if workspaces else set(nodes)
    return [
        ParsedPackage(
            *node,
            not workspaces or node in direct,
            tuple(c for c in children(deps) if _registry_version(c[1])),
        )
        for node, deps in nodes.items()
        if node in keep and _registry_version(node[1])
    ]


def parse_yarn_lock(
    content: str, package_json: str | dict[str, str] | None = None
) -> list[ParsedPackage]:
    if "__metadata:" in content:  # berry
        return _parse_yarn_berry(content, package_json)
    by_spec: dict[str, tuple[str, str]] = {}
    parsed = []
    for block in re.split(r"\n\s*\n", content):
        lines = [ln for ln in block.splitlines() if ln and not ln.startswith("#")]
        if not lines or lines[0][0] == " " or not lines[0].endswith(":"):
            continue
        specs = [s.strip().strip('"') for s in lines[0].rstrip(":").split(",")]
        name = _yarn_name(specs[0])
        m = next((m for ln in lines if (m := re.match(r'^  version "?([^"\s]+)"?$', ln))), None)
        if not name or not m or not _registry_version(m[1]):
            continue
        deps: dict[str, str] = {}
        in_deps = False
        for ln in lines[1:]:
            if ln.startswith("    ") and in_deps:
                dn, _, dr = ln.strip().partition(" ")
                deps[dn.strip('"')] = dr.strip('"')
            else:
                in_deps = ln in ("  dependencies:", "  optionalDependencies:")
        by_spec.update({s: (name, m[1]) for s in specs})
        parsed.append((name, m[1], deps))
    # shortcut: yarn v1 does not mark direct or dev deps, so all count as direct prod
    return [ParsedPackage(n, v, True, _yarn_edges(d, by_spec, "")) for n, v, d in parsed]


PARSERS = {
    "pypi": parse_requirements,
    "npm": parse_package_json,
    "cargo": parse_cargo,
    "go": parse_go_mod,
}


LOCKFILES = {
    "uv.lock": ("pypi", parse_uv_lock),
    "poetry.lock": ("pypi", parse_poetry_lock),
    "package-lock.json": ("npm", parse_package_lock),
    "pnpm-lock.yaml": ("npm", parse_pnpm_lock),
    "yarn.lock": ("npm", parse_yarn_lock),
    "cargo.lock": ("cargo", parse_cargo_lock),
}
MANIFEST_ERRORS = (
    ValueError,  # incl. JSONDecodeError
    tomllib.TOMLDecodeError,
    yaml.YAMLError,
    AttributeError,
    TypeError,
    KeyError,
    IndexError,
    RecursionError,
)


def _readable(e: Exception, name: str) -> str:
    """A parser exception as a sentence for the user."""
    if isinstance(e, json.JSONDecodeError):
        return f"{name} is not valid JSON (line {e.lineno}, column {e.colno})"
    if isinstance(e, tomllib.TOMLDecodeError):
        at = re.search(r"line (\d+), column (\d+)", str(e))
        return f"{name} is not valid TOML" + (f" (line {at[1]}, column {at[2]})" if at else "")
    if isinstance(e, yaml.YAMLError):
        mark = getattr(e, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        return f"{name} is not valid YAML{where}"
    if type(e) is ValueError:  # raised here, already written for the user
        return str(e)
    return f"{name} does not have the expected structure"


def is_lockfile(ecosystem: str, filename: str) -> bool:
    lock = LOCKFILES.get(filename.rsplit("/", 1)[-1].lower())
    return bool(lock and lock[0] == ecosystem)


def parse_manifest(
    ecosystem: str,
    content: str,
    filename: str = "",
    *,
    pyproject: str | None = None,
    package_json: str | dict[str, str] | None = None,
) -> list[ParsedPackage]:
    """Raises ValueError on malformed input. `pyproject` / `package_json` are the sibling manifest
    of a poetry.lock / yarn.lock, which cannot tell dev from production alone (`package_json`: the
    root's, or workspace directory -> text).

    A lockfile (picked by filename) lists exact versions plus transitives, so it is deduped by
    (name, version) and needs no resolution; a manifest is deduped by name (first wins).
    """
    base = filename.rsplit("/", 1)[-1].lower()
    lock = LOCKFILES.get(base)
    lock = lock if lock and lock[0] == ecosystem else None
    if ecosystem not in PARSERS:
        raise ValueError(f"unsupported ecosystem: {ecosystem}")
    if lock:
        parser = lock[1]
    elif base == "pyproject.toml" and ecosystem == "pypi":
        parser = parse_pyproject
    else:
        parser = PARSERS[ecosystem]
    try:
        if parser is parse_poetry_lock:
            parsed = parse_poetry_lock(content, pyproject)
        elif parser is parse_yarn_lock:
            parsed = parse_yarn_lock(content, package_json)
        else:
            parsed = parser(content)
    except UnreadIncludeError:
        raise  # already says what to do
    except MANIFEST_ERRORS as e:
        raise ValueError(_readable(e, base or f"{ecosystem} manifest")) from e
    fits = [
        p
        for p in parsed
        if 0 < len(p.name) <= MAX_NAME
        and len(p.version) <= MAX_VERSION
        and "\x00" not in p.name + p.version  # Postgres text cannot hold NUL
    ]
    if len(fits) < len(parsed):
        log.warning("manifest_overlong_dropped", count=len(parsed) - len(fits))
    if len(fits) > MAX_PACKAGES:
        raise ValueError(f"too many packages (limit {MAX_PACKAGES})")
    if lock:
        merged: dict[tuple[str, str], ParsedPackage] = {}
        for p in fits:
            old = merged.get((p.name, p.version))
            merged[(p.name, p.version)] = (
                p
                if old is None
                else ParsedPackage(
                    p.name,
                    p.version,
                    old.is_direct or p.is_direct,
                    tuple(dict.fromkeys(old.deps + p.deps)),
                )
            )
        return list(merged.values())
    return list({p.name: p for p in reversed(fits)}.values())[::-1]


@dataclass(frozen=True)
class PkgRef:
    """A package version already present in the DB."""

    package_id: int
    ecosystem: str
    name: str
    version: str
