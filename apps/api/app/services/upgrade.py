"""Which version an upgrade should go to: one without known vulnerabilities of its own, and which
other pins of a requirements file it would clash with."""

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import httpx
import structlog
from packaging.requirements import InvalidRequirement, Requirement
from redis.exceptions import RedisError

from app.config import USER_AGENT, settings
from app.database import get_redis
from app.services import http, osv_fetcher
from app.services.manifest_parser import PkgRef, normalize_pypi
from app.services.queries import version_key

log = structlog.get_logger()
ROUNDS = 6  # fixed versions to try per package before giving up
OSV_BUDGET = 10  # seconds
PYPI_BUDGET = 10
PYPI_URL = "https://pypi.org/pypi"
# seconds one version's OSV answer is reused, by every team (OSV data is public); a day, like the
# daily advisory sync. A fix PR asks OSV again.
OSV_TTL = 86400

Package = tuple[str, str]  # ecosystem, name


@dataclass(frozen=True)
class Target:
    version: str
    vulns: tuple[str, ...] = ()  # advisories of `version` that no later version tried here avoids
    checked: bool = True  # False: OSV did not answer, so `version` is only the fix we know of


def first_fix(rows: Iterable[dict[str, Any]]) -> str:
    """The lowest version that fixes every given finding; it may have problems of its own."""
    best = max(rows, key=lambda r: version_key(r["fixed_in"], r["ecosystem"]))
    return str(best["fixed_in"])


def _key(ref: PkgRef) -> str:
    return f"dephgraph:upgrade:{ref.ecosystem}:{ref.name}:{ref.version}"


async def _osv(refs: list[PkgRef], fresh: bool) -> dict[PkgRef, list[tuple[str, str | None]]]:
    """(advisory id, version that fixes it) for each ref. Redis keeps each answer for OSV_TTL, so a
    plan rebuilt after every write does not ask OSV again; `fresh` asks anyway and stores the
    answer. Redis errors only cost the lookup."""
    redis = get_redis()
    try:
        stored = [None] * len(refs) if fresh else await redis.mget([_key(r) for r in refs])
    except (RedisError, OSError) as e:
        log.warning("upgrade_cache_read_failed", error=str(e))
        stored = [None] * len(refs)
    found = {r: [(i, f) for i, f in json.loads(s)] for r, s in zip(refs, stored) if s}
    missing = [r for r in refs if r not in found]
    if not missing:
        return found
    hits, advisories = await osv_fetcher.fetch_advisories(missing)
    new = {
        r: [(i, osv_fetcher.fixed_in(advisories[i], r)) for i in hits.get(r, [])] for r in missing
    }
    try:
        async with redis.pipeline(transaction=False) as pipe:
            for r, v in new.items():
                pipe.set(_key(r), json.dumps(v), ex=OSV_TTL)
            await pipe.execute()
    except (RedisError, OSError) as e:
        log.warning("upgrade_cache_write_failed", error=str(e))
    return found | new


async def safe_targets(
    wanted: dict[Package, str], known: dict[Package, set[str]], fresh: bool = False
) -> dict[Package, Target]:
    """`wanted` versions raised until OSV knows nothing against them that a later version fixes.

    `known` are the advisories already open on each package: one without any fix is no reason
    against an upgrade, because staying does not avoid it either. `fresh`: do not reuse cached OSV
    answers (before a pull request is opened). Never raises.
    """
    targets = {p: Target(v, checked=False) for p, v in wanted.items()}
    if not wanted or not settings.gate_live_lookup:
        return targets
    pending = dict(wanted)
    try:
        async with asyncio.timeout(OSV_BUDGET):
            for _ in range(ROUNDS):
                refs = {p: PkgRef(0, *p, v) for p, v in pending.items()}
                found = await _osv(list(refs.values()), fresh)
                pending = {}  # nothing below awaits, so a timeout always finds it complete
                for p, ref in refs.items():
                    ids = [i for i, _ in found[ref]]
                    fixes = [f for _, f in found[ref] if f]
                    new = ids if fixes else set(ids) - known.get(p, set())
                    targets[p] = Target(ref.version, tuple(sorted(new)))
                    if fixes:
                        pending[p] = max(fixes, key=lambda f: version_key(f, p[0]))
                if not pending:
                    break
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError) as e:
        log.warning("upgrade_check_failed", error=str(e) or type(e).__name__)
    for p in pending:  # no verdict: OSV failed, or ROUNDS ran out with a fix still untried
        targets[p] = Target(wanted[p], checked=False)
    return targets


def _pins(files: Iterable[str]) -> dict[str, str]:
    """Normalized name -> version of every exact pin."""
    pins = {}
    for line in "\n".join(files).splitlines():
        try:
            req = Requirement(line.split(" #")[0].split(" --")[0].strip().rstrip("\\").strip())
        except InvalidRequirement:
            continue
        specs = list(req.specifier)
        if len(specs) == 1 and specs[0].operator == "==" and "*" not in specs[0].version:
            pins[normalize_pypi(req.name)] = specs[0].version
    return pins


async def pypi_conflicts(files: Iterable[str], package: str) -> list[str] | None:
    """Pins that pip would refuse together with `package` as pinned in `files`, as sentences.
    None when PyPI could not be asked."""
    pins = _pins(files)
    package = normalize_pypi(package)
    if not settings.gate_live_lookup:
        return None
    limit = asyncio.Semaphore(10)

    async def needs(client: httpx.AsyncClient, name: str) -> list[Requirement]:
        async with limit:
            r = await http.request(
                client, "GET", f"{PYPI_URL}/{name}/{pins[name]}/json", attempts=2
            )
        if r.status_code == 404:  # a private package
            return []
        r.raise_for_status()
        found = [Requirement(d) for d in r.json()["info"]["requires_dist"] or []]
        return [q for q in found if q.marker is None or q.marker.evaluate({"extra": ""})]

    try:
        async with (
            asyncio.timeout(PYPI_BUDGET),
            httpx.AsyncClient(timeout=10, headers={"User-Agent": USER_AGENT}) as client,
        ):
            required = await asyncio.gather(*(needs(client, name) for name in pins))
    except (httpx.HTTPError, TimeoutError, InvalidRequirement, KeyError, ValueError) as e:
        log.warning("pypi_conflict_check_failed", error=str(e) or type(e).__name__)
        return None
    return [
        f"`{name}=={pins[name]}` needs `{other}{q.specifier}`, but `{other}=={pins[other]}` is pinned"
        for name, qs in zip(pins, required, strict=True)
        for q in qs
        if (other := normalize_pypi(q.name)) in pins
        and package in (name, other)
        and not q.specifier.contains(pins[other], prereleases=True)
    ]
