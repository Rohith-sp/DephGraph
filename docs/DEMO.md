# DephGraph — demo runbook (live demo about 12 minutes, local course demo about 16 minutes)

## What DephGraph is

- **Problem:** services use hundreds of open-source packages, and some have known security holes. Teams need to know which holes are in production, what to fix first, and whether a pull request (PR, a proposed code change) adds something bad.
- **Users:** the org admin (creates teams), team admins (add services, invite people, open fixes), engineers and leads (read results, plan fixes).
- **Service:** one repository, or one folder of it, that a team runs. **Package:** an open-source library it uses.
- **Finding:** one vulnerability in one service. The same hole in two services is two findings.
- **Severity / CVSS:** a 0 to 10 danger score. 9 and above is Critical.
- **PR gate:** the automatic check on a PR. It answers Pass, Warning or Block.

## How it works, end to end

1. A GitHub App (an add-on with limited access to chosen repositories) is installed on a repository.
2. The user signs in with GitHub.
3. The user adds a service: a repository plus an optional folder.
4. The API (the Python server) reads the manifests and lockfiles through the App. A manifest lists what you asked for. A lockfile lists the exact versions installed.
5. It saves the raw files, reads out packages and versions, and asks OSV.dev (a public vulnerability database) for advisories and deps.dev (a public package database) for licences and release facts.
6. It saves everything to PostgreSQL in one step: either all of it is saved or none of it is. Findings are worked out from these tables.
7. The dashboard shows SQL query results, limited to your teams.

```mermaid
flowchart TB
    BR["Browser"]
    GH["GitHub repo"]
    WEB["Web app<br/>(receives webhook)"]
    API["API"]
    RD[("Redis<br/>(cache, rate limit)")]
    OSV["OSV.dev, deps.dev"]
    MG[("MongoDB<br/>raw files and replies")]
    PG[("PostgreSQL<br/>relational data")]
    CR["Check Run on the PR"]

    GH -->|"App reads files"| API
    GH -->|"push / PR webhook"| WEB
    BR <--> WEB
    WEB <--> API
    API <--> RD
    API --> OSV
    API --> MG
    API --> PG
    API --> CR
    classDef user fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef app fill:#e0e7ff,stroke:#4338ca,color:#0f172a
    classDef data fill:#dcfce7,stroke:#15803d,color:#0f172a
    classDef ext fill:#fef3c7,stroke:#b45309,color:#0f172a
    class BR user
    class WEB,API app
    class RD,MG,PG data
    class GH,OSV,CR ext
```

A webhook is a message GitHub sends when something happens. The web app checks its signature, answers at once, and passes it to the API.

**Automatic work**

- **Push to the main branch:** the service is imported again if a manifest or lockfile in its folder changed.
- **PR opened, updated or reopened:** the gate checks the packages the PR adds and posts a Check Run (a pass or fail line on the PR) named `DephGraph PR Gate`.
- **Daily:** ask OSV again about every package in production, save today's risk counts for the chart, and update alerts.
- **Daily:** refresh maintainer data from the npm, PyPI and crates.io registries.
- **Daily:** clustering groups packages that do similar jobs.
- **About every 10 minutes:** retry webhooks that failed, then update alerts. GitHub may start scheduled runs late.
- **Job monitoring:** **Settings** shows when each daily job last succeeded and warns if it failed; a failed scheduled run also opens a GitHub issue in the DephGraph repository.
- **Alerts** (if a team turns them on): open a GitHub issue for a serious vulnerability, and close it once fixed.

**How the gate decides** (default limits)

- **Block:** a vulnerability scoring 9 or higher, a copyleft licence (one that can force you to publish your code), or an abandonment score (0 to 100, how neglected a package is) of 80 or higher. If the service already uses the abandoned package, that is only a warning: blocking the upgrade would keep the older version.
- **Warning:** a score of 7 to under 9, an unknown score, no fixed version, abandonment 40 to 79, a package doing the same job as one you already use, or facts it could not check.
- **Pass:** none of the above.
- An AI step may turn a Warning into a Block. It can never make a result softer.

**Where each database fits**

- **PostgreSQL:** the core. Teams, services, packages, deployments and vulnerabilities. It has foreign keys and CHECK rules (the database rejects bad data), transactions, row-level security (per-row access rules) and numbered migrations (schema change files, never edited after use).
- **MongoDB:** raw data as received: manifests, OSV replies, runtime samples (reports of which packages a running service loaded).
- **Redis:** a cache (saved answers) that expires per team when that team's data changes, plus the request rate limit.
- **MySQL:** only for the course exercises below. The app does not use it.

## Choosing which repository to check

On **Services**, the **Add service** picker lists repositories where the DephGraph App is installed **and** you can write to.

- **Add** (in the list) imports the top folder of the repository only.
- If the files are in folders (a "monorepo"), use **Paste a link instead** and fill in **Directory (monorepo)**.
- The demo repo <https://github.com/PRATHVI9607/dephgraph-demo-shop> has nothing at the top. Add it **twice** with **Paste a link instead**: directory `api` (Python, `requirements.txt`) and directory `web` (Node, `package-lock.json`). Plain **Add** on it gives a service with no packages.
- Its packages are old and vulnerable on purpose. Never deploy it.

**To add any other repository:** the owner of the GitHub account where the App is installed opens <https://github.com/settings/installations>, clicks **Configure** next to the DephGraph App, picks the repository under **Only select repositories** and saves. Then add it on **Services**.

**Files DephGraph reads**

| Language | Files |
|---|---|
| Python | `requirements*.txt`, `pyproject.toml`, `poetry.lock`, `uv.lock` |
| JavaScript | `package.json`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock` |
| Rust | `Cargo.toml`, `Cargo.lock` |
| Go | `go.mod` |

Files with `dev` or `test` in the name are skipped. A lockfile wins over its manifest.

## Before the demo (day before, 20 minutes)

Already done:

- [x] The App has **Contents**, **Pull requests**, **Issues** and **Checks** write access.
- [x] The App installation is limited to the demo repo.

To do:

- [ ] Sign in once at <https://dephgraph-loki.vercel.app>.
- [ ] Ask the repo owner (PRATHVI9607) to add your GitHub account as a collaborator with **Write** on dephgraph-demo-shop, at <https://github.com/PRATHVI9607/dephgraph-demo-shop/settings/access>. Accept the email invite. Without it, steps 3, 7 and 9 fail.
- [ ] Open **Settings**. If you see a **Create a team** section, you may create teams. If not, you need a team where you are admin: ask a team admin to invite your GitHub email with role admin in **Settings**, then sign out and in again. Production already has teams, so reusing one is fine. Either way, you need the admin role in the team you use.
- [ ] Open **Services**. If `dephgraph-demo-shop/api` and `/web` are already listed in a team where you are admin, keep them and skip steps 2 and 3 on the day. If adding them says "already registered", someone else's team has them: ask that team's admin to invite you as admin, or to remove both services. (On 2026-12-29 production had neither.)
- [ ] Do the whole live script once.
- [ ] Clean up after **each** rehearsal. If the demo services stay, step 3 fails on the next run ("already registered").
  - Open each demo service (the Service page), click **Remove service**, then **Remove**.
  - On GitHub, close the test PR. **Keep** the branch `add-xml-import`.
  - If you merged a fix PR, click **Revert** on it and merge the revert, so the old versions are back.
  - Delete the fix PR's branch (named `dephgraph/service-...`; GitHub shows **Delete branch** after merge or close). Close any alert issues.
  - The team stays (there is no delete button). Reuse it on the day.
  - Removing a service also deletes its saved fix PR links. If you **keep** the services (alerts option), a merged fix PR stays saved as merged, even after a revert: step 7 then shows a **Merged for ...** link instead of **Open fix PR**. To get the button back, remove and re-add the service, or in rehearsals close the fix PR instead of merging it.
- [ ] If you want to show alerts, turn them on (Lowest severity Critical) the day before, so the issues already exist. This needs the services added: keep them in your team, and skip steps 2 and 3 on the day.
- [ ] Record a screen video of the full run, as a backup.
- [ ] On the day, 5 minutes before: open <https://dephgraph-loki.vercel.app/overview>. The first page can take a few seconds while the server wakes up (a "cold start").

## Live demo script (about 12 minutes)

Keep two tabs open: DephGraph and the demo repo on GitHub.

Time budget: 1 sign in 0:30, 2 team 0:45, 3 services 1:30, 4 Overview 1:00, 5 Vulnerabilities 1:30, 6 tree 1:30, 7 Remediation 1:30, 8 PR gate 2:00, 9 merge 1:00, 10 clusters 0:30 (skip if past 11:00). Tip: create the PR of step 8 right after step 3, so its check is ready when you get there.

If a step fails: say one sentence about what it would show, read the error message aloud if there is one, and move on. Do not debug for more than 30 seconds. If step 3 fails, play the backup video for steps 3 to 9. If step 7 fails, skip step 9. Fix it after the demo with "Troubleshooting live".

**1. Sign in**

- **Do:** open <https://dephgraph-loki.vercel.app> and click **Continue with GitHub**.
- **Say:** "You sign in with GitHub. DephGraph only sees repositories we gave its App."
- **They see:** the dashboard. No password is stored in DephGraph for GitHub sign-in.

**2. Create a team**

- **Do:** **Settings**. If you see **Create a team**: type a name (for example `Shop`), click **Create team**, then click the new team's name in the **Team** row at the top. If you do not see it, click a team where you are admin and skip creating. Optional: under **GitHub issue alerts**, tick **Open an issue when a new vulnerability reaches a service** and set **Lowest severity** to Critical. It saves by itself.
- **Say:** "Everything belongs to a team. People only see their own teams' data."
- **They see:** you listed as the team's admin.

**3. Add the two services**

- **Do:** **Services**, **Add service**, **Paste a link instead**. Choose the team. In **GitHub repository URL** paste `https://github.com/PRATHVI9607/dephgraph-demo-shop`. In **Directory (monorepo)** type `api`. Click **Add service**. Repeat with `web`.
- **Say:** "DephGraph reads the files straight from GitHub and checks every package against OSV."
- **They see:** `dephgraph-demo-shop/api` and `dephgraph-demo-shop/web` with their package counts.

**4. Overview**

- **Do:** click **Overview**.
- **Say:** "This tells us where to start. The top banner names the single upgrade that fixes the most."
- **They see:** **Upgrade ... first**, counts of services, packages, unique vulnerabilities and unique critical ones (each counted once, even if in two services), and the chart **Open findings over time**. A new setup has one point only; the line grows with each daily check. If you are in other teams, their services count too.

**5. Vulnerabilities**

- **Do:** click **Vulnerabilities**, click the **Critical** button, click one row, click **Read the advisory**, then **Download CSV**. If **Critical** shows 0, click **High**.
- **Say:** "Each row is a real published advisory, with the version that fixes it. CSV opens in a spreadsheet."
- **They see:** score, **Upgrade to** version, which service it **Reaches**, and a link to osv.dev.

**6. Dependency tree**

- **Do:** **Services**, open `dephgraph-demo-shop/web`. In the tree, click a red package that is not in the left column. Then click **Download SBOM**.
- **Say:** "We never installed this package ourselves. Here is how it got in." Then: "An SBOM is a standard list of everything inside the software (CycloneDX format)."
- **They see:** the path from a package we asked for to the vulnerable one. Use `web`, because `api` has no lockfile, so it shows only the packages listed directly.

**7. Remediation**

- **Do:** click **Remediation**, and pick your demo team if a team choice is shown. Show the numbered upgrades. The first step is usually for `web`, so go to a step that has **Open fix PR in dephgraph-demo-shop/api** (not **Fix all in ...**, which upgrades every package it can in one PR), click it, then **View pull request for dephgraph-demo-shop/api**.
- **Say:** "Each step picks the upgrade that clears the most findings still open. DephGraph can write the change for us."
- **They see:** a real PR on GitHub that raises a version in `api/requirements.txt`.
- **Say also:** "For `web` the PR changes `package.json` only. The lockfile must be rebuilt with `npm install`, which DephGraph does not run. Until then `web` numbers stay the same." So fix `api` in this demo.

**8. PR gate**

- **Do:** on GitHub, **Pull requests**, **New pull request**, base `main`, compare `add-xml-import`, **Create pull request**. Wait for the check **DephGraph PR Gate** (usually under a minute), then open **Details**. Do **not** merge this PR.
- **Say:** "A developer adds two packages: `lxml==4.6.2` and `pillow==8.1.0`. DephGraph stops it before it reaches production."
- **They see:** the check failed, titled `DephGraph: BLOCK`, with one line and reason per new package. The `api` service page lists it under **Pull request checks**. (On GitHub a Warning appears as `DephGraph: ADVISORY`, grey, not red.)

**9. Merge the fix**

- **Do:** open the fix PR from step 7 and click **Merge pull request**. Wait about 30 seconds. Reload **Overview**.
- **Say:** "Nobody clicked anything in DephGraph. GitHub told it about the change."
- **They see:** fewer findings. If alerts were turned on at least 15 minutes earlier, the matching alert issues on GitHub close too.

**10. Clusters (only if time)**

- **Do:** click **Clusters**, then **Group again now**.
- **Say:** "A text-embedding model reads each package's description, and packages with similar descriptions are grouped, so we can spot two packages doing the same job."
- **They see:** **Grouping started**. It takes a few minutes, so show the groups already on screen. A new setup may have none yet.

## Likely questions

**Why both PostgreSQL and MongoDB?**
PostgreSQL holds related facts with strict rules. MongoDB keeps the original files and replies, whose shape varies, so they can be checked or processed again.

**How does one team not see another's data?**
The API filters every query by your team membership. Row-level security in PostgreSQL also guards direct database access (the API itself connects as owner and bypasses it).

**What happens if a new vulnerability is published tomorrow?**
The daily check asks OSV about every package in production. It appears on the dashboard and, if alerts are on, as a GitHub issue. A service page also has **Check again now**.

**Why only the latest production deployment?**
It is what is running. Older ones are kept as history and would inflate the counts.

**Is any data simulated?**
Not on the live site. Packages come from the repository and advisories from OSV. The demo repo is made vulnerable on purpose. The local course demo below does use seed data.

**How does the PR gate decide?**
Fixed rules on severity, licence, abandonment and duplicates (see "How the gate decides"). The AI step can only make a result stricter.

**What if OSV is down?**
Existing results stay. New imports fail and can be run again. The gate does not pass what it could not check: it gives at least a Warning.

**Does it fix code by itself?**
No. It opens a PR. A person reviews, tests and merges it.
## Words you may be asked about

- **Deployment:** one stored snapshot of a service's packages. Screens use the latest production one.
- **Vulnerability (advisory):** a published description of a security hole in some package versions.
- **Waiver:** a recorded decision to ignore one vulnerability for one service. No button creates one today.
- **Remediation plan:** an ordered list of upgrades, the one that clears the most findings first.

## Troubleshooting live

| Symptom | Cause | Fix |
|---|---|---|
| First page is slow | Server cold start | Wait, reload once. Warm up 5 minutes before |
| Service shows "No packages" | Added without a directory | **Remove service**, add again with `api` or `web` |
| Repo missing from picker | App not installed on it, or you cannot write to it | Ask the account owner to add the repo to the App (see "To add any other repository"), and check you have write access |
| Picker says **Reconnect GitHub** | GitHub sign-in expired (8 hours) | Click it, or use **Paste a link instead** |
| **Create a team** is missing | Your email is not in `ORG_ADMIN_EMAILS` | Fix the setting, or get invited to a team |
| **Open fix PR** shows an error | Old fix branch left over, or App lacks write access | Delete the old branch on GitHub, or accept the App's permission request, then retry |
| No check on the PR | Service not added, or the webhook was lost | Add the service. In the App's settings, **Advanced**, **Redeliver**. Or push a small commit to the PR |
| Numbers unchanged after merge | Import not finished, or you merged a `web` fix (lockfile still old) | Wait, reload, then **Check again now**. Note that button re-checks OSV, it does not re-read files. For files, redeliver the webhook |
| Anything else is stuck | Network or GitHub trouble | Play the backup video |

## Local demo: course database and Docker stack

Two parts: **A. the database course work on MySQL** (what is graded), then **B. the running
application on PostgreSQL + MongoDB + Redis**, ending with one live pipeline run. Part B uses the local
Docker stack (it has seed data and a dev token); **C** is a one-minute health check of production, for when the live script above is not run. Every command is run
from the repo root. Expected outputs are shapes, not fixed numbers: counts depend on seed data and live OSV / registry data.

### 0. Setup (30 minutes before)

```bash
git pull
docker compose up -d --build --wait        # --build: otherwise an old web image is reused
scripts/mysql.sh up                        # course MySQL 8.4
scripts/mysql.sh run er-diagram/schema.sql && scripts/mysql.sh run sql/seed.sql   # reset course DB
```

First time on a fresh Docker volume only (the extra demo data and clusters):

```bash
docker run --rm --network dephgraph_default -v "$PWD:/srv/dephgraph:z" -w /srv/dephgraph \
  -e DATABASE_URL=postgresql+asyncpg://dephgraph:dephgraph@postgres:5432/dephgraph \
  dephgraph-api python scripts/seed_demo_extra.py
T=$(docker exec dephgraph-web-1 cat /shared/dev_token)
docker compose --profile ml run --rm cluster   # ~1 min (builds the ~2.3 GB ML image the first time)
```

The `init` container applies pending migrations with `scripts/migrate.py` at every `up`. A volume created before the
runner existed has no migration history; record it once (use the last migration it already had) and `up` does the rest:
`docker compose run --rm init python ../../scripts/migrate.py --baseline 010`

Open in the browser: http://localhost:3000/overview, and the ER figures from `er-diagram/images/`.
Keep two terminals open. In the second one set the variables used in part B:

```bash
T=$(docker exec dephgraph-web-1 cat /shared/dev_token)   # local dev token minted by the stack
H="Authorization: Bearer $T"
```

Dry-run every step once, then reset with "Between runs" below.

### Between runs (local, about 10 seconds)

Run after every rehearsal, with the stack and MySQL up. It deletes and reloads all local demo data.
Never point these at production.

```bash
scripts/mysql.sh run er-diagram/schema.sql && scripts/mysql.sh run sql/seed.sql       # course DB (MySQL)
docker compose run --rm init python ../../scripts/seed_db.py                          # stack PostgreSQL
docker compose run --rm init python ../../scripts/seed_demo_extra.py                  # extra demo data
docker exec dephgraph-mongo-1 mongosh dephgraph --quiet --eval 'db.raw_manifests.deleteMany({})'
docker exec dephgraph-redis-1 redis-cli flushdb                                       # cached answers
```

This restores the two seeded clusters. If you had run the `cluster` job (first-time step), run it again.

### A. Database design and SQL (MySQL), about 7 minutes

| # | Show / run | Say | Expected |
|---|---|---|---|
| A1 | `er-diagram/images/er_chen.png` | 14 entities, 5 weak; recursive DEPENDS_ON; ternary OBSERVES | — |
| A2 | `relational-model/README.md`, the 7-step table | 9 + 5 + 0 + 0 + 6 + 2 + 1 = 23 relations, 26 FKs | — |
| A3 | `normalization/README.md`, flat SCAN_REPORT → BCNF | minimal cover; both methods end at the same tables | — |
| A4 | `scripts/mysql.sh run --force sql/constraint_demos.sql` | each constraint rejects bad data; cascade / set null | `DONE with 10 error(s)`: 1452, 1048, 1062, 3819, 1451; D2 removes 11 rows |
| A5 | `scripts/mysql.sh run sql/queries.sql`, open `logs/queries.log`, Q1b and Q6 | recursive CTE = transitive closure; division with double NOT EXISTS | Q1: payments-svc reaches log4j-core 2.14.1 at level 1; each query prints its expected result first |
| A6 | `bash scripts/tx_two_sessions.sh deadlock`, then `cat logs/tx_deadlock.log` | opposite lock order → wait-for cycle → InnoDB rolls one back | `ERROR 1213 (40001): Deadlock found…`, `data restored: yes` |

Optional: `bash scripts/tx_two_sessions.sh lostupdate` (plain SELECT loses an update, FOR UPDATE does not).

### B. The application, about 8 minutes

#### B1. Dashboard (browser, http://localhost:3000/overview)

| Page | Say |
|---|---|
| Overview | same 23-table design running on PostgreSQL; counts come from SQL views |
| Services → api-gateway | dependency tree; blast radius with the shortest path to each vulnerable package (recursive closure + BFS, cached in Redis 24 h) |
| Vulnerabilities | OSV advisories with CVSS and affected services |
| Remediation → team Platform | greedy set cover: each step = one upgrade, with cumulative coverage % |
| Clusters | NLP: SBERT embeddings → UMAP → HDBSCAN → c-TF-IDF labels; cluster count depends on the data; redundancy = a service using 2+ packages of one cluster |

#### B2. Live pipeline (second terminal)

1. **Ingest a manifest: MongoDB first, then PostgreSQL.**

   ```bash
   python3 -c "import json;print(json.dumps({'service_id':1,'ecosystem':'pypi','filename':'requirements.txt','content':open('apps/api/tests/fixtures/requirements_flask.txt').read()}))" > /tmp/ing.json
   curl -s -X POST -H "$H" -H 'Content-Type: application/json' -d @/tmp/ing.json localhost:8000/ingest/manifest
   ```
   Expected: `{"data":{"manifest_id":"…","deploy_seq":N,"packages_parsed":8,…,"vulns_fetched":N,…}}`
   (needs internet: live OSV.dev). Say: raw file stored in MongoDB, advisories stored raw, then one
   PostgreSQL transaction with an advisory lock writes packages, vulnerabilities, the deployment and
   its closure.

2. **Show both sides of the one-way flow.**

   ```bash
   docker exec dephgraph-mongo-1 mongosh dephgraph --quiet --eval 'db.raw_manifests.find({},{raw_content:0,parsed_packages:0}).sort({_id:-1}).limit(1)'
   docker exec dephgraph-postgres-1 psql -U dephgraph dephgraph -c "SELECT service_id, deploy_seq, deployed_at FROM deployment WHERE service_id = 1 ORDER BY deploy_seq DESC LIMIT 2;"
   ```
   Expected: the Mongo document has `status: 'projected'` and the `deploy_seq` that Postgres shows.

3. **Runtime liveness → prunable packages.**

   ```bash
   curl -s -X POST -H "$H" -H 'Content-Type: application/json' localhost:8000/runtime/samples \
     -d '{"service_id":1,"complete":true,"samples":[{"name":"flask","version":"2.0.1","exec_count":120},{"name":"werkzeug","version":"2.0.1","exec_count":80}]}'
   ```
   Expected: `observes_written` 8, `live_packages` 2. Say: packages that never ran are now prunable
   (refresh api-gateway in the dashboard: **Not seen running** list).

4. **PR gate with the LLM stage (Groq).**

   ```bash
   export GROQ_API_KEY=$(sed -n 's/^GROQ_API_KEY=//p' .env.local | tr -d '"')
   docker run --rm --network dephgraph_default -v "$PWD:/srv/dephgraph:z" -w /srv/dephgraph \
     -e GROQ_API_KEY \
     -e DATABASE_URL=postgresql+asyncpg://dephgraph:dephgraph@postgres:5432/dephgraph \
     -e MONGO_URI=mongodb://mongo:27017 -e REDIS_URL=redis://redis:6379/0 \
     dephgraph-api python scripts/pr_gate_dry_run.py --service 1 \
       --dep pypi:httpx:0.27.0 --dep pypi:werkzeug:2.0.1 --dep npm:lodash:4.17.15
   ```
   Expected: httpx ADVISORY, `same job as requests (cluster 'HTTP client')`; werkzeug ADVISORY,
   abandonment and CVEs (CVSS 7 to 9); lodash ADVISORY or BLOCK, from its CVEs and abandonment score.
   Scores follow live OSV and registry data, so a verdict can move (abandonment 80 or more is a
   BLOCK). With the Groq key, ADVISORY rows also get an LLM reason. Say: stage 1 = fast exit, stage 2 = SQL rule table (CVSS, copyleft, abandonment,
   redundancy), stage 3 = LLM may only escalate, never relax.

### C. The live deployment, about 1 minute

The production copy runs on Vercel (Mumbai) with Supabase, MongoDB Atlas and Upstash Redis
(details in [`DEPLOY.md`](DEPLOY.md)). It has no seed data: everything on it comes from real repositories such as the demo repo. If you already ran the live script, skip this part. Otherwise use it to show that the deployment is up:

```bash
curl -s -w '  %{http_code} %{time_total}s\n' https://dephgraph-loki-api.vercel.app/health
curl -s -o /dev/null -w '%{http_code}\n' https://dephgraph-loki-api.vercel.app/me
```

Expected: `{"data":{"status":"ok"},"error":null}  200` in well under a second, then `401` (no token, so the API refuses).
Then open https://dephgraph-loki.vercel.app in the browser: the login page, with GitHub sign-in.
Say: two Vercel projects from one monorepo (web and API), invite-only access, schedules and clustering
run in GitHub Actions. The product walkthrough is the live script above; part B shows the internals on the local stack.

### If something breaks (local demo)

| Problem | Do |
|---|---|
| No internet (OSV / Groq) | skip B2.1 and B2.4; show `docs/COURSEWORK.md` §Phase 6 (real stored documents) and report Table 7.3 |
| Dashboard down | `docker compose ps`, `docker compose logs api --tail 30`; show report appendix screenshots |
| MySQL container | `scripts/mysql.sh down && scripts/mysql.sh up`; logs in `logs/*.log` from the dry run |
| Groq error | the gate keeps the stage-2 verdict by design; say so |
| Port busy | set `WEB_PORT`, `API_PORT`, `MYSQL_PORT` before `up` |
| Live site slow or down | see "Troubleshooting live" above; for part C, retry once, then skip it |

### Do not show

- Any password, token or key: `scripts/mysql.sh password`, `~/.config/dephgraph/*`, `echo $T`.
- The old ER renders marked "older design" in `er-diagram/README.md`.
- The Vercel / Supabase / Atlas / Upstash dashboards or their environment variables, and other teams' data on production.
- Claims that production holds seed data: the seed and demo scripts run only on the local stack. Production data comes only from real repositories.
