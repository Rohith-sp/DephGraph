"""Write the public demo's data (apps/web/src/lib/demo-data.json): the answers of a running API.

The demo on the website never touches the API or a database; it replays this file. Regenerate it when
a response shape changes: load the demo data (docs/DEMO.md), start the API, then
`python scripts/export_demo.py`. It only reads. `monolith-demo`, a synthetic stress test, is left out.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import httpx

API = os.environ.get("API_URL", "http://localhost:8000")
OUT = Path(__file__).parents[1] / "apps/web/src/lib/demo-data.json"
SKIP = "monolith-demo"
ME = "00000000-0000-0000-0000-000000000000"


def main() -> None:
    token = os.environ.get("DEV_API_TOKEN") or subprocess.check_output(
        [sys.executable, str(Path(__file__).with_name("make_dev_token.py"))], text=True
    ).strip()
    data: dict[str, object] = {}
    with httpx.Client(
        base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60
    ) as api:

        def get(path: str, key: str | None = None):
            r = api.get(path)
            r.raise_for_status()
            data[key or path] = r.json()["data"]
            return data[key or path]

        services = get("/services")
        if any(s["name"] == SKIP for s in services):
            sys.exit(f"Remove the {SKIP} service first: it would inflate every number")
        teams = [
            {"team_id": t, "name": name, "slug": name.lower(), "role": "member"}
            for t, name in sorted({(s["team_id"], s["team_name"]) for s in services})
        ]
        # Not the exporting account: nobody's id or address belongs in a public file.
        data["/me"] = {"user_id": ME, "allowed": True, "org_admin": False, "reason": None, "teams": teams}
        get("/stats/overview")
        for s in services:
            sid = s["service_id"]
            for part in ("graph", "prunable", "risks", "sbom"):
                get(f"/services/{sid}/{part}")
            get(f"/pr-gate/verdicts/{sid}")
        vulns = get("/vulnerabilities?page_size=200", "/vulnerabilities")
        for v in vulns["items"]:
            get(f"/vulnerabilities/{v['vuln_id']}")
        for t in teams:
            for step in get(f"/remediation/plan/{t['team_id']}"):
                step["plan_id"] = step["action_seq"] = step["action_status"] = None
            data[f"/teams/{t['team_id']}/members"] = [
                {"user_id": ME, "email": "you@example.com", "role": "member", "created_at": "2026-11-01T00:00:00Z"}
            ]
        get("/clusters")
        get("/clusters/redundancy")
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n"
    text = re.sub(r"[\w.+-]+@(?!example\.com)[\w-]+\.[a-z]{2,}\b(?!@)", "[email]", text)  # in advisory texts
    OUT.write_text(text.replace('"Seeded ', '"Sample '))
    print(f"{OUT}: {len(data)} answers, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
