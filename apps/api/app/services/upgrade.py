"""Which version an upgrade should go to: one without known vulnerabilities of its own, and which
other pins of a requirements file it would clash with."""

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import httpx
import structlog
from packaging.requirements import InvalidRequirement, Requirement

from app.config import USER_AGENT, settings
from app.services import http, osv_fetcher
from app.services.manifest_parser import PkgRef, normalize_pypi
from app.services.queries import version_key

log = structlog.get_logger()
ROUNDS = 6  # fixed versions to try per package before giving up
OSV_BUDGET = 10  # seconds
PYPI_BUDGET = 10
PYPI_URL = "https://pypi.org/pypi"

Package = tuple[str, str]  # ecosystem, name


@dataclass(frozen=True)
class Target:
    version: str
    vulns: tuple[str, ...] = ()  # advisories of `version` that no later version tried here avoids
    checked: bool = True  # False: OSV did not answer, so `version` is only the fix we know of


def first_fix(rows: Iterable[dict[str, Any]]) -> str:
    """The lowest version that fixes every given finding; it may have problems of its own."""
    return str(max((r["fixed_in"] for r in rows), key=version_key))


async def safe_targets(
    wanted: dict[Package, str], known: dict[Package, set[str]]
) -> dict[Package, Target]:
    """`wanted` versions raised until OSV knows nothing against them that a later version fixes.

    `known` are the advisories already open on each package: one without any fix is no reason
    against an upgrade, because staying does not avoid it either. Never raises.
    """
    targets = {p: Target(v, checked=False) for p, v in wanted.items()}
    if not wanted or not settings.gate_live_lookup:
        return targets
    pending = dict(wanted)
    try:
        async with asyncio.timeout(OSV_BUDGET):
            for _ in range(ROUNDS):
                refs = {p: PkgRef(0, *p, v) for p, v in pending.items()}
                hits, advisories = await osv_fetcher.fetch_advisories(list(refs.values()))
                pending = {}  # nothing below awaits, so a timeout always finds it complete
                for p, ref in refs.items():
                    ids = hits.get(ref, [])
                    fixes = [f for i in ids if (f := osv_fetcher.fixed_in(advisories[i], ref))]
                    new = ids if fixes else set(ids) - known.get(p, set())
                    targets[p] = Target(ref.version, tuple(sorted(new)))
                    if fixes:
                        pending[p] = max(fixes, key=version_key)
                if not pending:
                    break
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError) as e:
        log.warning("upgrade_check_failed", error=str(e) or type(e).__name__)
        for p in pending:  # those still being looked at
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
