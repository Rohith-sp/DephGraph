"""CycloneDX 1.6 bill of materials of a service's latest production deployment."""

import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.blast_radius import EDGES_SQL
from app.services.queries import latest_seq, rows

PURL_TYPE = {"go": "golang"}  # the others have the same name


def purl(ecosystem: str, name: str, version: str) -> str:
    """Package URL: 'pkg:npm/%40scope/name@1.0.0' (the '/' of a scope or Go path stays)."""
    return f"pkg:{PURL_TYPE.get(ecosystem, ecosystem)}/{quote(name, safe='/')}@{quote(version, safe='')}"


async def build(session: AsyncSession, service: dict[str, Any]) -> dict[str, Any]:
    params = {"s": service["service_id"], "q": await latest_seq(session, service["service_id"])}
    packages = await rows(
        session,
        "SELECT p.ecosystem, p.name, r.version_string AS version, r.is_direct, l.spdx_id "
        "FROM resolves_to r JOIN package p USING (package_id) "
        "JOIN package_version pv USING (package_id, version_string) "
        "LEFT JOIN license l ON l.license_id = pv.license_id "
        "WHERE r.service_id = :s AND r.deploy_seq = :q "
        "ORDER BY p.ecosystem, p.name, r.version_string",
        **params,
    )
    edges = await rows(
        session,
        "SELECT a.ecosystem AS from_eco, a.name AS from_name, e.dep_version_string AS from_version, "
        "b.ecosystem AS to_eco, b.name AS to_name, e.ref_version_string AS to_version "
        f"FROM ({EDGES_SQL}) e JOIN package a ON a.package_id = e.dep_package_id "
        "JOIN package b ON b.package_id = e.ref_package_id ORDER BY 1, 2, 3, 4, 5, 6",
        **params,
    )
    root = f"service-{service['service_id']}"
    refs = {purl(p["ecosystem"], p["name"], p["version"]) for p in packages}
    needs: dict[str, list[str]] = {root: [], **{ref: [] for ref in sorted(refs)}}
    needs[root] = [
        purl(p["ecosystem"], p["name"], p["version"]) for p in packages if p["is_direct"]
    ]
    for e in edges:
        source = purl(e["from_eco"], e["from_name"], e["from_version"])
        target = purl(e["to_eco"], e["to_name"], e["to_version"])
        if source in refs and target in refs:
            needs[source].append(target)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": {"components": [{"type": "application", "name": "DephGraph"}]},
            "component": {"type": "application", "bom-ref": root, "name": service["name"]},
        },
        "components": [
            {
                "type": "library",
                "bom-ref": ref,
                "name": p["name"],
                "version": p["version"],
                "purl": ref,
                # by name, not id: deps.dev also returns expressions and "non-standard"
                **({"licenses": [{"license": {"name": p["spdx_id"]}}]} if p["spdx_id"] else {}),
            }
            for p in packages
            for ref in [purl(p["ecosystem"], p["name"], p["version"])]
        ],
        "dependencies": [
            {"ref": ref, "dependsOn": sorted(set(targets))} for ref, targets in needs.items()
        ],
    }
