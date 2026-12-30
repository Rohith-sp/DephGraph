# DephGraph explained, end to end

This document is for the team member who presents DephGraph to the DBMS course teachers. It explains what the project does, how it is built, why each choice was made, and where each claim can be checked in the repository. Read it once from top to bottom. Then use the table of contents to find a topic again during questions.

Every fact here comes from the repository: the code in `apps/`, the course folders (`er-diagram/`, `relational-model/`, `normalization/`, `relational-algebra/`, `sql/`, `transactions/`, `dfd/`), and the documents in `docs/` and `DephGraph_BUILD_PRD.md`. File paths are given so you can open the source if a teacher asks "show me".

Related slides material, written separately: [RELATIONS.md](RELATIONS.md) (all relations, keys and the product-table appendix) and the simplified Chen diagram [er-simplified.png](er-simplified.png) (source `er-simplified.mmd`). Likely questions with model answers are in [QUESTIONS.md](QUESTIONS.md).

## Table of contents

1. [The problem and what DephGraph answers](#1-the-problem-and-what-dephgraph-answers)
2. [Architecture](#2-architecture)
3. [Database design, end to end](#3-database-design-end-to-end)
4. [Polyglot persistence: PostgreSQL, MongoDB and Redis](#4-polyglot-persistence-postgresql-mongodb-and-redis)
5. [Every feature and how it works in code](#5-every-feature-and-how-it-works-in-code)
6. [Engineering methodology](#6-engineering-methodology)
7. [Why X and not Y](#7-why-x-and-not-y)
8. [Limitations, trade-offs and future work](#8-limitations-trade-offs-and-future-work)
9. [Glossary](#9-glossary)

Colour key used in every diagram: blue = people, indigo = our application, green = data stores, amber = external services, purple = scheduled jobs, red = risk or failure.

---

## 1. The problem and what DephGraph answers

### 1.1 Basic terms

- A **package** is a reusable library published to a public registry, for example `flask` on PyPI or `express` on npm.
- A **dependency** is a package that your code needs. A **direct dependency** is one you list yourself. A **transitive dependency** is one that a dependency of yours needs, at any depth.
- A **manifest** is the file where you list what you asked for, for example `requirements.txt` or `package.json`. It often gives a version range, such as `^4.17.0`.
- A **lockfile** is the file the package manager writes with the exact versions it installed, including every transitive package, for example `package-lock.json` or `poetry.lock`.
- A **vulnerability advisory** is a published description of a security hole in certain versions of a package. It has an identifier such as a CVE number (`CVE-2021-44228`) or a GitHub advisory id (`GHSA-jfh8-c2jp-5v3q`).
- **CVSS** (Common Vulnerability Scoring System) gives an advisory a score from 0.0 to 10.0. Higher means more severe.
- The **software supply chain** is everything your product is built from that you did not write: packages, their packages, and the people who maintain them.

### 1.2 Why this is a real problem

A typical service lists 20 to 50 direct dependencies, and its lockfile can hold hundreds of transitive ones. Most of the risk is in packages nobody on the team chose.

Two well-known incidents show the two kinds of risk DephGraph tracks:

- **Log4Shell** (CVE-2021-44228, December 2021) was a remote-code-execution hole in the Java logging library `log4j-core`, scored CVSS 10.0. Many teams did not know they used it, because it came in transitively, for example through a Spring Boot starter. The first question every company asked was "which of our services reach `log4j-core`, and through which path?". The course sample data is built on exactly this case: `payments-svc` reaches `log4j-core 2.14.1` through `spring-boot-starter-log4j2 2.5.0` (`relational-model/README.md`, sample rows).
- **The xz-utils backdoor** (CVE-2024-3094, March 2024) came from a project with essentially one overworked maintainer, whose trust was taken over. This is a maintainer risk, not a code bug. The course schema calls the abandonment view "the xz-utils early-warning signal" (`er-diagram/schema.sql`, `v_package_abandonment`).

### 1.3 What DephGraph answers

Most scanners stop at "this package has a CVE". DephGraph stores the whole dependency graph of every service of an organisation in a relational database and answers questions a security team needs before it can act (`README.md`, "Why DephGraph"):

| Question | Feature | Section |
|---|---|---|
| Which services reach a vulnerable package, and through which path? | Blast radius | [5.5](#55-blast-radius) |
| Which dependencies ship to production but never run? | Runtime liveness, "Not seen running" | [5.6](#56-runtime-liveness-and-prune) |
| Which single upgrade fixes the most findings, and in which order? | Remediation plan (greedy set cover) | [5.7](#57-remediation-greedy-set-cover) |
| Should the dependency this pull request adds be allowed? | PR gate | [5.10](#510-pr-gate) |
| Which services use several packages that do the same job? | Semantic clustering, consolidation | [5.11](#511-semantic-clustering) |
| Which packages are copyleft or at risk of abandonment? | Licence and abandonment risk | [5.12](#512-licence-and-abandonment-risk) |

The product one-liner from the PRD: "Every tool tells you which packages have vulnerabilities. DephGraph tells you which you can delete, which are redundant, and which single upgrade fixes the most services, org-wide" (`DephGraph_BUILD_PRD.md`, section 0).

### 1.4 What DephGraph does not do

- It does not change code by itself. It opens a pull request, and a person reviews and merges it (`docs/DEMO.md`, "Likely questions").
- It does not find new vulnerabilities. It uses published advisories from OSV.dev.
- It does not regenerate lockfiles (see [5.9](#59-fix-pull-requests-and-fix-all)).

---

## 2. Architecture

### 2.1 Monorepo layout

A **monorepo** is one Git repository that holds several applications. DephGraph uses **npm workspaces** and **Turborepo** (a task runner that runs and caches build steps across the workspaces) (`package.json`, `turbo.json`).

| Folder | What it is |
|---|---|
| `apps/web` | Next.js 16 dashboard (React 19, TypeScript, Tailwind CSS, shadcn/ui), deployed on Vercel |
| `apps/api` | FastAPI backend (Python 3.12, SQLAlchemy 2 async, Pydantic v2, structlog), deployed as one Vercel Python function |
| `apps/api/migrations` | PostgreSQL schema, 21 numbered migration files `001` to `021` |
| `apps/api/app/jobs/cluster.py` | Clustering batch job, run in GitHub Actions, never imported by the API |
| `collectors/` | Runtime collectors for Python and Node (one dependency-free file each) |
| `scripts/` | Migration runner, schema checker, seeding, demo, MySQL course helpers, two-session transaction demo |
| `er-diagram/`, `relational-model/`, `normalization/`, `relational-algebra/`, `sql/`, `transactions/`, `dfd/` | Course work, built on the MySQL 8.4 schema `er-diagram/schema.sql` |
| `.github/workflows/` | CI and every scheduled job |

### 2.2 Components

| Component | Technology | Role |
|---|---|---|
| Dashboard | Next.js 16 App Router on Vercel, region `bom1` (Mumbai) | Pages, sign-in, receives GitHub webhooks and forwards them |
| API | FastAPI on Vercel Python functions, region `bom1`, `maxDuration` 300 s (`apps/api/vercel.json`) | All business logic and every database write |
| System of record | PostgreSQL on Supabase | 34 tables, views, constraints, row-level security |
| Raw layer | MongoDB Atlas M0 | Raw manifests, raw OSV advisories, embeddings, runtime batches, LLM replies |
| Cache and coordination | Upstash Redis | Read cache, rate-limit counters, locks, membership cache |
| Sign-in | Supabase Auth | GitHub sign-in and email; issues JWTs the API verifies |
| GitHub App | `dephgraph-rohith` | Reads repository files, sends push and pull-request webhooks, posts Check Runs, opens issues and fix pull requests |
| Scheduled work | GitHub Actions | Daily OSV and maintainer sync, daily clustering, PR-gate retry every 10 minutes, weekly backup, weekly dependency audit |
| Advisories | OSV.dev | Which versions are vulnerable, and which version fixes them |
| Package facts | deps.dev, plus npm, PyPI and crates.io registries | Licence, publish date, yanked flag, maintainers, descriptions |
| LLM | Groq, model `openai/gpt-oss-120b` | Stage 3 of the PR gate only |

The three databases are placed in Mumbai (`ap-south-1`) where the free tier allows it, because a far-away database adds its round-trip time to every query (`docs/DEPLOY.md`, top).

### 2.3 Architecture diagram

```mermaid
flowchart LR
    U["Browser<br/>security engineer"]
    GH["GitHub App<br/>push, pull_request"]
    COL["Runtime collectors<br/>Python, Node"]
    WEB["Next.js 16 dashboard<br/>Vercel bom1"]
    API["FastAPI API<br/>Vercel bom1, 300 s max"]
    PG[("PostgreSQL, Supabase<br/>system of record")]
    MG[("MongoDB Atlas<br/>raw documents")]
    RD[("Upstash Redis<br/>cache, locks, rate limit")]
    OSV["OSV.dev"]
    DD["deps.dev and registries"]
    GROQ["Groq LLM"]
    AUTH["Supabase Auth"]
    GA["GitHub Actions<br/>cron, clustering, retry, backup"]

    U --> WEB
    U --> AUTH
    GH -->|"HMAC-signed webhook"| WEB
    WEB -->|"JWT, server side only"| API
    WEB -->|"forwards webhook"| API
    COL -->|"service token dgs_"| API
    API --> PG
    API --> MG
    API --> RD
    API --> OSV
    API --> DD
    API --> GROQ
    API -->|"Check Runs, issues, fix PRs"| GH
    GA -->|"X-Cron-Secret"| API
    GA -->|"clustering job"| PG
    GA --> MG
    GA -->|"pg_dump"| PG

    classDef user fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef app fill:#e0e7ff,stroke:#4338ca,color:#0f172a
    classDef data fill:#dcfce7,stroke:#15803d,color:#0f172a
    classDef ext fill:#fef3c7,stroke:#b45309,color:#0f172a
    classDef job fill:#f3e8ff,stroke:#7e22ce,color:#0f172a
    class U user
    class WEB,API,COL app
    class PG,MG,RD data
    class GH,OSV,DD,GROQ,AUTH ext
    class GA job
```

Two design points to explain:

1. **The browser never calls the API directly.** Pages are React Server Components. They run on the Vercel server, read the Supabase session, and call FastAPI with the user's JWT (`apps/web/src/lib/api.ts`, comment "shortcut: server-only"). Mutations go through server actions. So tokens and the development token never reach browser code.
2. **Webhooks go to the web app first.** GitHub drops a delivery that is not answered within 10 seconds, but a review can take up to about 30 seconds, and a Python function on Vercel cannot keep working after it has answered. So the Next.js route checks the signature, answers `202` at once, and forwards the delivery to FastAPI inside Next.js `after()` (`apps/web/src/app/api/webhooks/github/route.ts`).

### 2.4 Sequence of an import (push to the default branch)

```mermaid
sequenceDiagram
    autonumber
    box rgb(254,243,199) External
    participant GH as GitHub
    participant OSV as OSV.dev and deps.dev
    end
    box rgb(224,231,255) DephGraph
    participant WEB as Next.js webhook route
    participant API as FastAPI
    end
    box rgb(220,252,231) Data stores
    participant MG as MongoDB
    participant PG as PostgreSQL
    participant RD as Redis
    end

    GH->>WEB: push webhook, X-Hub-Signature-256
    WEB->>WEB: verify HMAC-SHA256, constant-time compare
    WEB-->>GH: 202 accepted
    WEB->>API: forward inside after(), up to 3 tries
    API->>API: verify HMAC again
    API->>PG: insert pr_gate_delivery (delivery id is the primary key)
    API->>PG: claim (service, commit sha) in service_import
    API->>GH: read manifests and lockfiles with a scoped installation token
    API->>MG: upsert raw_manifests by (service_id, sha256), status received
    API->>API: parse files into packages and versions
    API->>OSV: query advisories and metadata, no transaction open
    API->>MG: store raw advisories in osv_advisories
    API->>PG: BEGIN, pg_advisory_xact_lock(service_id)
    API->>PG: upsert package, package_version, licence, vulnerability, affects
    API->>PG: insert deployment, resolves_to, deployment_edge, scan_run
    API->>PG: COMMIT (all or nothing)
    API->>MG: mark documents projected with deploy_seq
    API->>RD: bump team and catalogue generations
    API->>GH: open or close alert issues if the team enabled alerts
```

Source: `apps/web/src/app/api/webhooks/github/route.ts`, `apps/api/app/routers/pr_gate.py` (`webhook`, `attempt`), `apps/api/app/services/github_import.py`, `apps/api/app/routers/ingest.py` (`_project_many`).

### 2.5 How a dashboard page loads

1. The Next.js middleware checks the Supabase session. It verifies the JWT locally against the cached JWKS, without a round trip per request (`apps/web/src/middleware.ts`).
2. The server component calls the API. Several reads of one page are grouped into one `POST /batch` call of up to 10 paths (`apps/web/src/lib/api.ts`, `apps/api/app/routers/batch.py`).
3. The API verifies the JWT, finds the caller's teams, and serves the read from the Redis cache if the team's data has not changed, else from PostgreSQL ([5.19](#519-caching-strategy)).
4. Every answer has the shape `{"data": ..., "error": null}` ([5.21](#521-response-envelope-and-errors)).

### 2.6 Scheduled work

All schedules are GitHub Actions workflows that call the API's `/internal/*` routes with a shared secret header, except clustering and backup, which run their own code (`.github/workflows/`).

| Workflow | When | What |
|---|---|---|
| `cron.yml` | daily 02:23 and 03:41 UTC | `POST /internal/osv-sync` (re-ask OSV about every package in a latest production deployment, write the day's risk snapshot, update alerts) and `POST /internal/maintainers-sync` (registry data). Every run also calls `/internal/keepalive` so the free databases never go idle |
| `cluster.yml` | daily 03:17 UTC and on dispatch | `python -m app.jobs.cluster` |
| `retry.yml` | every 10 minutes | `POST /internal/pr-gate/retry`: retries stored webhook deliveries that failed |
| `backup.yml` | weekly, Sunday 03:17 UTC | encrypted `pg_dump`, kept 30 days as an artifact |
| `audit.yml` | weekly and when dependency files change | `pip-audit` and `npm audit` of DephGraph's own dependencies |
| `ci.yml` | every push and pull request | tests, schema check, type generation check, lint, build, end-to-end tests |

A failed scheduled run opens a GitHub issue named "Scheduled job failed: ..." and closes it when the job succeeds again (report step in `cron.yml` and `cluster.yml`).

---

## 3. Database design, end to end

### 3.1 The method and the two schemas

The database was designed first, on paper, and the application was built on it (`README.md`, "Database design"). The course phases follow the textbook method of Elmasri and Navathe:

```mermaid
flowchart LR
    R["Requirements<br/>questions to answer"]
    ER["ER model, Chen<br/>14 entities, 16 relationships"]
    RM["Relational mapping<br/>7 steps, 23 relations"]
    NF["Normalization<br/>FDs, minimal cover, BCNF"]
    RA["Relational algebra<br/>Q1 to Q7"]
    SQL["MySQL 8.4 course schema<br/>DDL, demos, queries, transactions"]
    PG["PostgreSQL product schema<br/>migrations 001 to 021"]
    NOSQL["NoSQL layer<br/>MongoDB, Redis"]
    R --> ER --> RM --> NF --> RA --> SQL
    NF --> PG
    PG --> NOSQL
    classDef app fill:#e0e7ff,stroke:#4338ca,color:#0f172a
    classDef data fill:#dcfce7,stroke:#15803d,color:#0f172a
    class R,ER,RM,NF,RA app
    class SQL,PG,NOSQL data
```

There are **two physical schemas** of the same logical design:

- **The course schema**, MySQL 8.4, `er-diagram/schema.sql`: 23 tables, 26 foreign keys, 9 CHECK constraints, 3 views. All syllabus work (constraint demos, Q1 to Q7, complex SQL, transactions) runs on it.
- **The product schema**, PostgreSQL on Supabase, `apps/api/migrations/001` to `021`: the same 23 core tables with nearly the same keys, plus 11 operational tables, 34 in total.

Why two: the synopsis named MySQL 8.0, and the course work is built on it. On 22 November 2026 the team decided that PostgreSQL is the system of record for the running product (`er-diagram/README.md`, "Course schema and product schema"; `docs/COURSEWORK.md`). The MySQL schema stays as the course demonstration of the normalised design. Neither schema was generated from the other. The differences are documented and intentional (see [3.8](#38-the-product-postgresql-schema)).

### 3.2 Requirements

The requirements are the questions in [1.3](#13-what-dephgraph-answers). They imply these facts must be stored:

- teams own services; a service is deployed many times; each deployment resolves to a set of package versions;
- package versions depend on other package versions (a graph);
- advisories affect specific package versions and are fixed in a later version;
- a runtime observer reports how often each package version executed in a deployment during an observation window;
- maintainers maintain packages; licences apply to versions; packages fall into clusters of similar purpose;
- teams raise remediation plans made of ordered actions, each resolving some vulnerabilities;
- pull requests are reviewed, with one verdict per added dependency;
- a team may accept (waive) a vulnerability for a service until a date.

### 3.3 The ER model (Chen notation)

Files: `er-diagram/README.md`, `er-diagram/er_chen.mmd`, `er-diagram/er_chen.drawio`, image `er-diagram/images/er_chen.png`. Simplified slide version: [er-simplified.png](er-simplified.png).

**Entities (14, of which 5 are weak):**

| Entity | Type | Key | Meaning |
|---|---|---|---|
| TEAM | strong | team_id | engineering team |
| SERVICE | strong | service_id | a deployable application or repository |
| DEPLOYMENT | weak, owner SERVICE | (service_id, deploy_seq) | one release of a service |
| PACKAGE | strong | package_id | a library in one ecosystem |
| PACKAGE_VERSION | weak, owner PACKAGE | (package_id, version_string) | one released version |
| MAINTAINER | strong | maintainer_id | a person who maintains packages |
| LICENSE | strong | license_id | an SPDX licence |
| SEMANTIC_CLUSTER | strong | cluster_id | packages that do the same job |
| SCAN_RUN | strong | scan_id | one observation window of a scanner |
| VULNERABILITY | strong | vuln_id | one advisory |
| REMEDIATION_PLAN | strong | plan_id | a fix plan raised by a team |
| REMEDIATION_ACTION | weak, owner REMEDIATION_PLAN | (plan_id, action_seq) | one step of a plan |
| PR_REVIEW | weak, owner SERVICE | (service_id, pr_number) | a pull request checked by the gate |
| PR_RISK_VERDICT | weak, owner PR_REVIEW | (service_id, pr_number, dep_name) | the verdict for one added dependency |

**Relationships (16):** OWNS (TEAM 1:N SERVICE, total on SERVICE), DEPLOYED_AS (identifying), RAISED_BY (TEAM 1:N REMEDIATION_PLAN, total on the plan), TARGETS (identifying), HAS_VERSION (identifying), GROUPED_INTO (PACKAGE N:1 SEMANTIC_CLUSTER, partial), LICENSED_UNDER (PACKAGE_VERSION N:1 LICENSE, partial), MAINTAINED_BY (M:N), DEPENDS_ON (recursive M:N on PACKAGE_VERSION), RESOLVES_TO (DEPLOYMENT M:N PACKAGE_VERSION), OBSERVES (ternary), AFFECTS (M:N), WAIVED_FOR (M:N), CONTAINS (identifying), RESOLVES (REMEDIATION_ACTION M:N VULNERABILITY), PRODUCED_FOR (identifying).

**Attributes of note:** two multivalued attributes (PACKAGE.alias, MAINTAINER.email), one composite attribute (TEAM.contact = contact_email + contact_slack), and six derived attributes (SERVICE.exposure_score, PACKAGE.abandonment_score, PACKAGE_VERSION.age, SEMANTIC_CLUSTER.member_count, PR_RISK_VERDICT.context_tokens, OBSERVES.is_live) (`relational-model/README.md`, "Input").

**Key ER decisions and the reason for each:**

1. **Weak entities.** A deployment number, a version string, an action number, a PR number and a dependency name are unique only inside their owner. "Version 2.14.1" means nothing without the package; "PR 42" means nothing without the repository. So each is weak, its key is the owner's key plus a partial key, and it is deleted with its owner (`ON DELETE CASCADE`). PR_RISK_VERDICT is weak on another weak entity (PR_REVIEW), so it inherits a two-column owner key.
2. **Recursive DEPENDS_ON.** A dependency edge joins a package version to another package version, so both ends are the same entity type. The two ends are distinguished by **role names**: the dependent (the version that needs something) and the dependency (the version it needs). The cardinality is M:N: one version needs many versions, and one version is needed by many. Participation is partial on both roles: a leaf package needs nothing, and a top-level package is needed by nothing. A CHECK in MySQL forbids a version depending on itself (`chk_no_self_dep`).
3. **Ternary OBSERVES.** A row says "package version X executed N times in deployment D during scan window S". The execution count belongs to all three together. Splitting it into three binary relationships (DEPLOYMENT-VERSION, VERSION-SCAN, DEPLOYMENT-SCAN) loses which window produced which count, so "zero executions in this window for this deployment" can no longer be answered. That is exactly the fact the prune feature needs (`er-diagram/README.md`, "Why OBSERVES is ternary").
4. **Multivalued attributes.** A package can have several aliases and a maintainer several emails. Storing a list in one cell breaks first normal form, so each becomes its own relation.
5. **Derived attributes are not stored.** They are computed by views or a generated column. Storing them would add a dependency on other rows that no normal form protects, so the value would go stale (for example, `age` changes every day) (`normalization/README.md`, "Why derived attributes are not stored").
6. **LICENSED_UNDER is on PACKAGE_VERSION, not PACKAGE.** Projects change licence between releases, so the licence belongs to the version (`normalization/README.md`, rejected FD `package_id → license_id`).
7. **PR_RISK_VERDICT.dep_name has no foreign key to PACKAGE.** A pull request can add a package DephGraph has never seen. Forcing the foreign key would stop the gate from judging exactly the new dependencies it most needs to judge (`er-diagram/schema.sql`, comment on `pr_risk_verdict`).
8. **Partial participation where data can be missing.** GROUPED_INTO is partial because HDBSCAN leaves some packages as noise. LICENSED_UNDER is partial because licence data is often missing. These become the only two nullable foreign keys.

### 3.4 ER-to-relational mapping (7 steps)

File: `relational-model/README.md`. The standard algorithm from Elmasri and Navathe, chapter 9.

| Step | Rule | Result | Running total |
|---|---|---|---|
| 1 | One relation per strong entity; composite attributes split into parts; multivalued left for step 6; derived dropped | 9 relations | 9 |
| 2 | One relation per weak entity; primary key = owner's key + partial key; foreign key to owner with `ON DELETE CASCADE`. Owners mapped first (PR_REVIEW before PR_RISK_VERDICT) | 5 | 14 |
| 3 | 1:1 relationships: foreign key on one side | none in this model | 14 |
| 4 | Regular 1:N: foreign key on the N side; `NOT NULL` when participation is total, nullable when partial | 0 new relations, 4 foreign keys (OWNS, RAISED_BY, LICENSED_UNDER, GROUPED_INTO) | 14 |
| 5 | M:N: a junction relation whose key is both foreign keys. When a side is weak, its whole composite key is carried. DEPENDS_ON gets role-named columns | 6 | 20 |
| 6 | Multivalued attribute: relation (owner key, value), both in the key | 2 (PACKAGE_ALIAS, MAINTAINER_EMAIL) | 22 |
| 7 | n-ary relationship: relation with the keys of all participants | 1 (OBSERVES) | 23 |

Step 8 (specialisation) does not apply; there are no class hierarchies. The result has 26 foreign keys, all listed in `relational-model/README.md`, "Referential integrity constraints". [RELATIONS.md](RELATIONS.md) lists every relation in schema notation.

### 3.5 Normalization

File: `normalization/README.md`. It proves the design is good in two independent ways, which is what "both methods" means here:

- **Top-down (analysis):** take the 23 relations from the ER mapping and check each one. All 23 are in BCNF (Part B of the file).
- **Bottom-up (synthesis by decomposition):** start from one flat "scan report" table with every column a scanner would print, and normalise it step by step. The result is the same set of relations the ER model produced (Part A). Two methods agreeing is the evidence that the ER design is right.

**Functional dependencies (FDs).** `X → Y` means two rows that agree on X must agree on Y. The flat table has ten stated FDs, F1 to F10, for example `service_id → service_name, team_id, team_name`, `license_id → spdx_id, is_copyleft`, `spdx_id → license_id`, and `package_id, version_string, vuln_id → fixed_in`. Armstrong's rules (reflexivity, augmentation, transitivity, and the derived union, decomposition and pseudo-transitivity) are used for closures.

**Minimal cover.** A minimal cover is an equivalent set of FDs with (1) one attribute on each right side, (2) no extraneous attribute on any left side and (3) no redundant FD. The worked steps:

1. Split right sides (decomposition rule).
2. Remove extraneous left attributes: in `package_id, version_string → package_name`, the closure `{package_id}⁺` already contains `package_name`, so `version_string` is extraneous.
3. Remove redundant FDs: `service_id → team_name` follows from `service_id → team_id` and `team_id → team_name` by transitivity, so it is removed. `package_id, version_string → spdx_id` follows through `license_id`, so it is removed.

The result G has 12 FDs (G1 to G12), and F ≡ G is shown by checking each set lies in the closure of the other.

**Candidate keys.** Attributes that never appear on a right side must be in every key: `service_id`, `package_id`, `version_string`. Adding `vuln_id` gives the key; replacing `vuln_id` by `osv_id` gives a second candidate key, because `osv_id → vuln_id`.

**Normal forms, step by step:**

| Form | Rule | What was wrong in the flat table | Fix |
|---|---|---|---|
| 1NF | atomic values only | `aliases` held a set | move to PACKAGE_ALIAS(package_id, alias) |
| 2NF | no non-prime attribute depends on part of a key | service, package, licence, CVSS and even `fixed_in` depended on parts of the 4-column key | one relation per partial dependency (R1 to R6) |
| 3NF | for every non-trivial X → A, X is a superkey or A is prime | `service_id → team_id → team_name`; `(package_id, version_string) → license_id → spdx_id` | split TEAM out of SERVICE and LICENSE out of PACKAGE_VERSION |
| BCNF | for every non-trivial X → A, X is a superkey | nothing left: the extra determinants (`spdx_id`, `osv_id`, `team_name`, `service_name`, `handle`, `(package_name, ecosystem)`) are all candidate keys | none needed |

**Lossless join.** A binary split of R into R1 and R2 is lossless when the shared attributes are a key of one side. Each split was checked this way. The step that drops `vuln_id` from the service-usage relation is lossless because of the multivalued dependency `package_id, version_string ↠ vuln_id`: the vulnerabilities of a version do not depend on which service uses it. Multivalued dependencies are the 4NF topic, one step past the syllabus, and the document says so.

**Dependency preservation.** Every FD of the minimal cover lies inside one final relation, so each can be enforced without a join. BCNF does not always allow both lossless join and dependency preservation; here it does.

**FDs that were checked and rejected.** These would have broken a normal form if they held, and each was checked against real data:

| Suspected FD | Why it does not hold |
|---|---|
| `package_id, vuln_id → fixed_in` | Log4Shell was fixed in 2.15.0 on the main line but back-ported to 2.12.2 (Java 7) and 2.3.1 (Java 6), so the fix depends on the affected version too |
| `package_id → license_id` | projects change licence between releases |
| `cvss_score → severity` | severity is copied from the advisory database and need not match the score band, and the score may be missing |
| `service_id, deploy_seq, package_id → depth` | npm can resolve two versions of one package in one deployment |
| `service_id, pr_number → verdict` | one PR can add several dependencies |
| `dependent_package_id, dependent_version → scope` | one version declares different scopes for different dependencies |

### 3.6 Relational algebra

File: `relational-algebra/README.md`. It first lists the constraints (domain, key, entity integrity, referential integrity) and 12 insert, delete and update cases that violate them. Then seven queries, each checked by hand on the sample rows:

| Query | Question | Operators shown | Sample answer |
|---|---|---|---|
| Q1 | which services run a version affected by Log4Shell | σ, π, ⋈, ρ | {payments-svc} |
| Q2 | which versions are deployed but never executed | set difference − | starter and logback-classic |
| Q3 | which upgrade fixes the most | aggregate function ℱ (one round of greedy set cover) | log4j-core 2.14.1: 1 service, 2 vulns |
| Q4 | which services ship copyleft code | multi-way ⋈ | logback-classic, LGPL-2.1-only |
| Q5 | which services use two packages of one cluster | self-join with ρ | payments-svc, logging |
| Q6 | which maintainers maintain every logging package | division ÷, also × | ∅ (and {mdev} with one extra row) |
| Q7 | waived versus open exposure | ∩, −, ∪ | waived {(901,10)}, open {(900,10)} |

**The key teaching point (Q1).** Basic relational algebra cannot express **transitive closure**: following DEPENDS_ON to any depth needs one more join per level, and a chain can be any length. That is why the design stores the resolved closure in RESOLVES_TO, and why SQL uses a recursive common table expression (`WITH RECURSIVE`), added in SQL:1999.

Division is written with basic operators to show how it works: `R ÷ S = π_A(R) − π_A((π_A(R) × S) − R)`.

### 3.7 SQL on the MySQL course schema

Files: `er-diagram/schema.sql`, `sql/` and `sql/README.md`, `transactions/README.md`. Every output in those documents was pasted from a real run on MySQL 8.4.13 in Docker.

- **DDL.** 23 InnoDB tables, 26 foreign keys, 9 CHECK constraints (`chk_no_self_dep`, `chk_depth`, `chk_scan_window`, `chk_exec_count`, `chk_cohesion`, `chk_cvss`, `chk_pr_dates`, `chk_abandon_seen`, `chk_cve_seen`), ENUM domains, and 3 views for derived attributes (`v_package_abandonment`, `v_service_exposure`, `v_cluster_redundancy`). `observes.is_live` is a generated column: `BOOLEAN AS (exec_count > 0) STORED`. Two DDL fixes were made in phase 4: the `depends_on` primary key went from 5 columns to 4 (`scope` is a non-key attribute), and the two "≥ 0" CHECKs were added.
- **Constraint demos** (`sql/constraint_demos.sql`): the 12 cases plus two CHECK cases, each in a rolled-back transaction. MySQL gives errors 1452 (foreign key), 1048 (NULL in key), 1062 (duplicate), 3819 (CHECK), 1451 (restricted delete). Deleting service 10 cascades to 11 rows.
- **Q1 to Q7 in SQL** (`sql/queries.sql`): division is written two ways, double `NOT EXISTS` and `GROUP BY ... HAVING COUNT(*) =`. Every result matches the hand-computed one.
- **Complex SQL** (`sql/complex_queries.sql`, C1 to C25, on extra rows from `sql/seed_extra.sql`): nested and correlated subqueries, `EXISTS`, `NOT EXISTS`, `IN`, `ALL`, `ANY`, the two NULL pitfalls (`NOT IN` with a NULL in the list returns nothing; so does `>= ALL`), outer joins including an emulated FULL OUTER JOIN, `GROUP BY`/`HAVING`, a pivot with `SUM(CASE ...)`, an updatable view `WITH CHECK OPTION` (a DEV row is rejected with error 1369), and recursive CTEs that walk the graph upwards (blast radius) and downwards (rebuild a dependency tree and check it matches the stored depth in RESOLVES_TO).
- **Transactions** (`transactions/README.md`): ACID with DephGraph examples; an atomic ingest with ROLLBACK, COMMIT, SAVEPOINT and autocommit (`sql/tx_ingest_demo.sql`); `sql/transaction_demo.sql` (two good inserts, a deliberate FK error, rollback, counts unchanged); schedules with precedence graphs (serial, conflict-serializable, not serializable); two-phase locking and its variants; and five real two-session demos run by `scripts/tx_two_sessions.sh`: lock wait (ERROR 1205 after a 1 s timeout), deadlock (ERROR 1213, InnoDB rolls back the smaller transaction), dirty read under READ UNCOMMITTED, non-repeatable read and phantom under READ COMMITTED but not REPEATABLE READ, and lost update fixed by `SELECT ... FOR UPDATE`.

### 3.8 The product PostgreSQL schema

**Tables (34).** The 23 core tables (migration `001`), plus 11 operational tables added later:

| Table | Migration | Purpose |
|---|---|---|
| `team_member` | 010 | which user belongs to which team, role member or admin |
| `pr_gate_delivery` | 011 | durable store of webhook deliveries, so redeliveries are no-ops and failures are retried |
| `team_invite` | 012 | pending email invitations, valid 7 days |
| `service_token` | 012 | runtime collector credentials; only the SHA-256 of the token is stored |
| `alert_issue` | 013 | one GitHub issue per (service, vulnerability) |
| `alert_skip` | 013 | repositories the App cannot write to right now |
| `service_import` | 013 | one row per (service, commit), so a commit is imported once |
| `deployment_edge` | 014 | lockfile dependency edges, stored per deployment |
| `risk_snapshot` | 018 | open findings per team per day, for the history chart |
| `job_run` | 020 | when each scheduled job last succeeded or failed |
| `fix_pull_request` | 021 | the fix pull requests DephGraph opened |

(Older documents say 31 or 32 tables; they were written before migrations 018 to 021.)

**Differences from the course schema** (`er-diagram/README.md`, mapping table; `docs/STATUS.md`):

| Area | Course (MySQL) | Product (PostgreSQL) | Why |
|---|---|---|---|
| Cluster link | `package.cluster_id` | `package_version.cluster_id` | the product assigns clustering output to versions; a new version inherits its siblings' cluster on ingest |
| Scan ownership | `scan_run` independent | `scan_run.service_id` | product scans are run per service |
| PR verdict | RISK / WARN / APPROVE | PASS / ADVISORY / BLOCK + `stage_reached` | models the gate's real outcome and stage |
| Remediation action | `action_type`, `target_version`, `est_effort_hrs` | `description`, `status` (PENDING, DONE, SKIPPED) | the product tracks execution state |
| Dependency edge | `dependent_*` / `dependency_*`, `is_direct` | `dep_*` / `ref_*`; directness on `resolves_to.is_direct` | product query conventions |
| Deleting a team | `service.team_id ON DELETE RESTRICT` | `service.team_id ON DELETE CASCADE` | in the product, team deletion is an admin action that should remove its services; `remediation_plan.team_id` stays RESTRICT in both |
| `observes.is_live` | generated column | ordinary column set by the API as `exec_count > 0` | written in the same insert by `services/runtime.py` |
| Names | `team_name`, `service_name`, `package_name`, `handle` | `name`, `username` | |

**Views (5).** `v_blast_radius` (recursive CTE), `v_prunable`, `v_abandonment`, `v_copyleft_risk`, `v_cluster_redundancy`, all `WITH (security_invoker = true)` so row-level security applies inside them. Each later fix used `CREATE OR REPLACE VIEW` in a new migration, keeping column names and order so existing grants survive (migrations 005 to 010).

### 3.9 Key design decisions in the physical schemas

**Surrogate versus natural keys.** Strong entities use a surrogate key (`BIGSERIAL` in PostgreSQL, `AUTO_INCREMENT` in MySQL). The natural identifier is kept as a UNIQUE constraint, so it is still a candidate key: `osv_id`, `spdx_id`, `(ecosystem, name)` for packages, `(platform, username)` for maintainers, team `name` and `slug`. Reasons:

- Foreign keys stay short. A package id is referenced by every version, edge, resolution, observation and advisory row; repeating a 255-character name there would grow every table and index.
- Natural identifiers can change or be ambiguous. The course demo U2 shows that updating a referenced key is rejected, because no `ON UPDATE CASCADE` is defined.
- Weak entities keep natural partial keys (`version_string`, `pr_number`, `dep_name`), because those are their real identity inside the owner.

**`deploy_seq` versioning.** Every import creates a new deployment instead of overwriting the old one. The number is computed inside the insert: `COALESCE(MAX(deploy_seq), 0) + 1` for that service (`routers/ingest.py`, `_record_deployment`). Because the same transaction first takes `pg_advisory_xact_lock(service_id)`, two imports of one service cannot compute the same number; the composite primary key would reject a duplicate anyway. History is kept, and every analysis reads only the **latest production deployment** per service, through one shared SQL fragment (`services/queries.py`, `LATEST`, using `DISTINCT ON (service_id) ... ORDER BY deploy_seq DESC`). Staging and preview imports never change risk numbers.

**Materialised transitive closure.** `resolves_to` stores every package version a deployment reaches, with its `depth` and `is_direct`. Migration 001 calls it a "materialized transitive closure" and cites Agrawal and Borgida (1989). Because of it, most questions are plain joins, not graph walks. For a manifest-only ecosystem, the closure over `depends_on` is computed once at ingest with a recursive CTE capped at depth 10 (`settings.max_transitive_depth`), and `deployment.closure_truncated` records if the cap cut it short (migration 016).

**`deployment_edge` versus `depends_on`.** `depends_on` is global catalogue data: "this version depends on that version", true for every project. A lockfile, however, pins the exact versions of one project. Writing its edges to the global table made other projects inherit them, so lockfile edges live in `deployment_edge`, keyed by deployment (migration 014). `deployment.manifest_ecosystems` (migration 015) records which ecosystems of a deployment came from plain manifests, so the graph takes `depends_on` edges only for those.

**Constraints.** CHECK constraints guard domains in both schemas, for example `severity IN ('CRITICAL','HIGH','MEDIUM','LOW','NONE')`, `stage_reached BETWEEN 1 AND 3`, `risk_level IN ('PASS','ADVISORY','BLOCK')`, `critical_findings BETWEEN 0 AND open_findings`, `email = lower(email)`, `char_length(last_error) <= 500`. Foreign-key actions follow one rule:

| Action | Used for | Reason |
|---|---|---|
| CASCADE | weak entities and relationship tables | they have no meaning without their owner |
| SET NULL | `package_version.license_id`, `package_version.cluster_id`, `alert_issue.service_id` | partial participation; for alerts, an orphaned issue must still be closable |
| RESTRICT | `remediation_plan.team_id` (both schemas), `service.team_id` (course) | a team with plans must not disappear silently |

**Indexes, and why each exists.** PostgreSQL does not index foreign keys automatically (comment in migration 003), so cascades and joins would scan whole child tables. Migration 003 adds foreign-key indexes and query-pattern indexes. Migration 008 drops three that duplicated a primary-key prefix or a UNIQUE index, and adds five missing foreign-key indexes found during review. Notable ones:

| Index | Serves |
|---|---|
| `idx_depends_on_ref (ref_package_id, ref_version_string)` | "who depends on me": the reverse walk of blast radius |
| `idx_resolves_to_pkg_ver` | "which deployments use this version" |
| `idx_affects_vuln_id` | advisory to affected versions |
| `idx_observes_live ... WHERE is_live = TRUE` | a **partial index**: only live rows, for prune |
| `idx_vulnerability_cvss (cvss_score DESC)` | worst-first lists |
| `idx_pr_gate_delivery_due ... WHERE status IN ('pending','processing')` | the retry sweeper finds due work only |
| `service_repo_root_key UNIQUE (repo_url, root_path)` | one owner per repository folder, because a webhook is routed to every service with that repository |

The course schema has the equivalent reverse index `idx_depends_reverse` with the comment "who depends on me is the hot query for impact analysis".

**Row-level security (RLS) and private tables.** RLS is a PostgreSQL feature that filters rows per database role with a policy. The API connects as the table owner, which bypasses RLS, and enforces team membership itself in every query. RLS protects the other way into the data: Supabase exposes tables through PostgREST to the `anon` and `authenticated` roles.

- `004` enabled RLS on every table with a read-only policy for signed-in users.
- `010` replaced those with membership rules: a team row is visible only if `team_id` is in the caller's `team_member` rows; child tables reuse the parent's policy through a subquery, so the rule lives in one place. Maintainer emails were revoked (personal data).
- `011`, `012`, `013`, `015`, `018`, `020`, `021` create system tables with RLS on, no policy and all grants revoked: API only.
- `019` made the shared catalogue private too (`package`, `package_version`, `affects`, `depends_on`, `vulnerability`, and others), because its rows name the packages other teams use.

**Numbered, immutable migrations.** Rule 1 of the project: never edit a migration; add the next number (`CLAUDE.md`). `scripts/migrate.py` enforces it:

- it applies `apps/api/migrations/*.sql` in order, each in its own transaction, and records version, filename and SHA-256 checksum in `schema_migrations`;
- it refuses to run if an applied file's checksum changed ("applied migration changed on disk (immutable)");
- it holds a session advisory lock (`pg_advisory_lock(7261999)`) so two deploys never migrate at once;
- `--status`, `--dry-run` and `--baseline N` (adopt a database built by hand).

`scripts/verify_schema.py` then checks the live database against what the migration files declare: tables, columns, views, indexes, RLS, policies, private tables, valid foreign keys, and migration history. It has no hand-kept list or count; it parses the migrations themselves, so a new migration is checked the moment it exists. CI runs it after the backend tests.

**Deliberate departures from the textbook in the product schema.** Be ready to name these honestly:

- `semantic_cluster.member_count`, `centroid_vec` (JSONB) and `keywords` (TEXT[]) are stored, although member count is derivable. The clustering job rebuilds every cluster in one transaction, and nothing else writes these columns, so they cannot drift between runs.
- `remediation_plan.coverage_pct` is stored: it is a snapshot of the plan when saved, not a live value.
- `deployment.manifest_ecosystems TEXT[]` and `semantic_cluster.keywords TEXT[]` are arrays, which strict 1NF forbids. They are small lists always read and written whole, never searched by element in a join.
- `risk_snapshot` stores history because past days cannot be derived: waivers and later deployments change what is open now, not what was open then (migration 018 comment).

---

## 4. Polyglot persistence: PostgreSQL, MongoDB and Redis

**Polyglot persistence** means using several kinds of database in one system, each for the data it suits.

### 4.1 What lives where

| Store | Holds | Authoritative? |
|---|---|---|
| PostgreSQL | every entity and relationship, constraints, history, access control | yes, the system of record |
| MongoDB | `raw_manifests`, `osv_advisories`, `package_embeddings`, `runtime_samples`, `review_responses`, plus `import_sources` | no; raw input and derived vectors |
| Redis | cache entries, data-generation counters, membership cache, rate-limit counters, locks, cached LLM replies and OSV answers | no; everything can be lost safely |

MongoDB collections and indexes (`apps/api/app/models/mongo.py`, `ensure_indexes`, created at every cold start):

| Collection | One document is | Indexes |
|---|---|---|
| `raw_manifests` | one uploaded file and its processing status | `(service_id, uploaded_at desc)`, unique `(service_id, sha256)` |
| `osv_advisories` | one advisory's verbatim OSV JSON | unique `osv_id`, `fetched_at desc` |
| `package_embeddings` | one package's 384-number vector and 2-D map position | unique `package_id`, `cluster_id` |
| `runtime_samples` | one collector batch | `(service_id, scan_id)`, TTL 90 days on `captured_at` |
| `review_responses` | one LLM prompt and reply | `(service_id, pr_number)`, TTL 30 days on `responded_at` |

A **TTL index** makes MongoDB delete documents automatically after a time. The unique index on `(service_id, sha256)` replaced an older global unique index on `sha256` alone, which lost a second service's identical upload.

### 4.2 Why each store

From `docs/COURSEWORK.md`, phase 6, "NoSQL motivation":

- **Upstream payloads change shape without notice.** Storing OSV advisories and uploaded files verbatim in documents avoids a schema migration every time OSV adds a field. PostgreSQL keeps only the columns that are queried (`vulnerability`, `affects`).
- **Some data is one blob read and written whole:** a 384-number embedding, an LLM prompt and response. Rows and joins add nothing.
- **Aggregates.** An aggregate is a unit read and written as a whole. A runtime batch carries up to 5000 samples inside one document. The dependency graph is the opposite case (many-to-many, queried by traversal), so it stays relational.
- **Hot, disposable results** need millisecond reads and expiry, which a key-value store gives directly.
- **Cost of the choice:** no foreign keys and no cross-store transactions. So nothing in MongoDB or Redis is authoritative.

### 4.3 One-way flow: MongoDB first, then a PostgreSQL projection

```mermaid
flowchart LR
    IN["Manifest upload<br/>or GitHub import"]
    MG[("MongoDB raw_manifests<br/>status received")]
    P["Parse, then fetch OSV<br/>and deps.dev, no transaction"]
    OA[("MongoDB osv_advisories")]
    TX["One PostgreSQL transaction<br/>advisory lock, upserts,<br/>deployment, resolves_to"]
    PG[("PostgreSQL")]
    MK["Mark document projected<br/>or failed"]
    RP["POST /ingest/replay/id<br/>rebuild from Mongo"]
    FAIL["Mongo down: 503,<br/>PostgreSQL untouched"]
    IN --> MG --> P --> OA --> TX --> PG
    TX --> MK
    RP --> P
    MG -.-> FAIL
    classDef user fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef app fill:#e0e7ff,stroke:#4338ca,color:#0f172a
    classDef data fill:#dcfce7,stroke:#15803d,color:#0f172a
    classDef risk fill:#fee2e2,stroke:#b91c1c,color:#0f172a
    class IN user
    class P,TX,MK,RP app
    class MG,OA,PG data
    class FAIL risk
```

PostgreSQL rows are only ever derived from MongoDB documents, never the reverse (`routers/ingest.py` module docstring). If MongoDB cannot store the raw manifest, the request fails with 503 and PostgreSQL is not touched, because PostgreSQL may only be projected from what the raw layer holds. `POST /ingest/replay/{manifest_id}` loads a stored document and runs the projection again as a new deployment; a multi-file import is replayed whole.

Not every path is this strict, on purpose:

- A rescan (`POST /ingest/scan/{id}`) and the daily OSV sync store raw advisories best-effort: a Mongo outage is logged and the refresh continues.
- Runtime batches are stored raw first, but a Mongo failure only logs; the batch is still projected (`raw_stored: false`).
- The clustering job writes PostgreSQL first and MongoDB embeddings after. That is not atomic; a failed Mongo step heals on the next run (code comment marked `shortcut:` in `jobs/cluster.py`).

### 4.4 Transactions and concurrency in the product

- **One transaction per import.** All PostgreSQL writes of one import (packages, versions, licences, metadata, advisories, affects, deployment, resolves_to, deployment_edge, scan_run) run inside one `async with session.begin():`. Any exception rolls all of them back. This is **not** a distributed transaction: the OSV and deps.dev calls happen before it opens, and MongoDB writes happen before or after it (`docs/COURSEWORK.md`, phase 5).
- **No slow work inside a transaction.** Network calls run with no transaction and no connection held (`_fetch_upstream`, "no DB connection held"). This keeps locks short; the deadlock demo in `transactions/README.md` names "keep transactions short" as a prevention.
- **Advisory locks.** An advisory lock is an application-defined lock on a number, managed by PostgreSQL. `pg_advisory_xact_lock(service_id)` is taken first in every write transaction for a service (`services/queries.py`, `lock_service`) and released automatically at commit or rollback. Two imports of the same service queue up instead of interleaving. It locks no row of `service`, so readers are not blocked.
- **Global lock order.** Package names are inserted sorted, ecosystems are processed in sorted order, and affects rows are inserted sorted, so concurrent imports take row locks in the same order and cannot deadlock on each other (comments in `services/packages.py`, `routers/ingest.py`, `services/osv_fetcher.py`).
- **Row locks where needed.** The webhook retry sweeper claims work with `FOR UPDATE SKIP LOCKED`, so two sweepers never take the same delivery. Admin checks read the caller's role `FOR SHARE`, so a concurrent demotion cannot slip in between the check and the write (`services/teams.py`). A new package version takes its siblings' cluster with `FOR KEY SHARE` on the cluster, so it skips a cluster the clustering job is deleting.
- **Isolation level.** The API does not set one, so PostgreSQL's default, READ COMMITTED, applies. Correctness comes from the advisory lock, row locks and the "re-check under the lock" pattern: for example, a rescan re-reads the latest deployment inside its write transaction and answers 409 if a manifest landed meanwhile.
- **Redis locks across processes.** The clustering job takes `SET dephgraph:lock:cluster_recompute <token> NX EX 900`; renewal and release are Lua scripts that act only if the stored token is still ours, so a run that outlives its lock cannot free a newer holder's lock. The alert runner uses a Redis lock too.

### 4.5 Idempotent re-ingest

**Idempotent** means doing the same thing twice has the same effect as doing it once.

- Raw documents: upsert by `(service_id, sha256)`; an identical re-upload reuses the document.
- Catalogue rows: `INSERT ... ON CONFLICT` for packages `(ecosystem, name)`, versions, vulnerabilities `(osv_id)`, affects and raw advisories.
- `affects` is made to match the latest OSV answer exactly: rows OSV no longer reports for the queried versions are deleted, so a withdrawn advisory stops being a false positive.
- Webhooks: `pr_gate_delivery.delivery_id` is the primary key, so a redelivery is a no-op.
- GitHub imports: `service_import (service_id, sha)` is claimed first, so one commit is ingested once; a push whose commit is no longer the branch head is dropped, checked again right before writing.
- Each projection itself creates a new deployment on purpose: that is history, not duplication.

### 4.6 What happens when a store is down

| Down | Effect |
|---|---|
| PostgreSQL | the request fails; nothing else is authoritative |
| MongoDB | new imports fail with 503 and change nothing; rescans, syncs and runtime batches continue |
| Redis | reads are computed from PostgreSQL directly; cache writes are skipped; the rate limiter falls back to per-process counters (a documented `shortcut:` in `limiter.py`); a cluster dispatch skips the lock check because the job takes the lock itself |
| OSV | existing results stay; new imports fail and can be re-run; the PR gate never passes what it could not check (at least ADVISORY) |

---

## 5. Every feature and how it works in code

### 5.1 Manifest parsing

File: `apps/api/app/services/manifest_parser.py`. Each parser turns a file into `ParsedPackage(name, version, is_direct, deps)`.

| Ecosystem | Manifests | Lockfiles |
|---|---|---|
| PyPI | `requirements*.txt`, `pyproject.toml` (PEP 621 and Poetry main group) | `uv.lock`, `poetry.lock` |
| npm | `package.json` | `package-lock.json` (v2/v3), `pnpm-lock.yaml` (v6, v9), `yarn.lock` (v1 and berry) |
| crates.io | `Cargo.toml` | `Cargo.lock` |
| Go | `go.mod` (including `// indirect` and `replace` directives) | none (`go.sum` is not a dependency list) |

Rules worth knowing:

- **Lockfile beats manifest.** Within one ecosystem of an import, if a lockfile exists, its exact versions and edges are used and the manifests are ignored (`routers/ingest.py`, `_groups`). Only the first lockfile per ecosystem (by filename) is used, a documented `shortcut:`.
- **Manifest versions.** From a range such as `^1.2.3` or `>=1.0 <2`, the parser takes the first concrete installable version (here 1.2.3); exclusive bounds and upper bounds name no installable version (`_clean_range`). A requirements line needs `==`, `===`, `>=` or `~=` to yield a version.
- **Dev dependencies are excluded.** `devDependencies` are never production; Cargo dev-dependencies are skipped (build-dependencies count, because they are compiled in); package-lock entries flagged `dev` are skipped; uv and pnpm dev groups are not reached; for yarn berry, each workspace's `package.json` says which are dev-only. Files whose name contains `dev`, `devel`, `development`, `test`, `tests` or `testing` are skipped by the GitHub import (`services/github.py`, `DEV_MARKERS`).
- **`-r` and `-c` includes.** A requirements file can include other files. The GitHub import inlines them relative to the including file, to depth 5 and at most 20 files, refusing paths outside the repository and URLs (`expand_requirements`). A single upload that includes a file it cannot read is refused with 422, because recording it without them would make their vulnerabilities vanish.
- **Workspaces.** The root and every workspace member of package-lock and yarn berry are treated as the project's own packages; Cargo workspace dependencies are inherited.
- **Safety limits.** At most 20,000 packages per file, names up to 255 characters and versions up to 100 (column widths), files up to 1,000,000 characters. Malformed files give a readable 422, for example "package.json is not valid JSON (line 3, column 5)".

### 5.2 GitHub import and webhooks

Files: `services/github_import.py`, `services/github.py`, `routers/pr_gate.py`, `services/pr_gate_queue.py`.

- **Adding a service** (team admins only) checks that the DephGraph GitHub App is installed on the repository, stores the installation and repository ids, and imports the default branch at once (`routers/services.py`, `create_service`). One repository can back several services through `root_path` (a monorepo folder).
- **Push to the default branch** imports the service again if a manifest or lockfile in its folder changed. App-installation events import newly added repositories.
- **Tokens.** The App signs a short JWT with its private key (RS256, 9 minutes) and exchanges it for an **installation token scoped to one repository and the minimum permissions** for the job, for example `contents: read, pull_requests: read, checks: write` for the PR gate (`services/github.py`, `scoped_token`).
- **Durability.** Every accepted delivery is stored in `pr_gate_delivery` before it is processed. States: `processing` (with a 10-minute lease), `pending` (failed, waiting for backoff), `done`, `failed` (5 attempts exhausted). `retry.yml` calls the sweeper every 10 minutes; finished rows are purged after 30 days.
- **Signatures.** Both the Next.js route and FastAPI verify `X-Hub-Signature-256` (HMAC-SHA256 over the raw body) with a constant-time comparison. A bad signature gets 401 before any database or network work.

### 5.3 The ingest pipeline

File: `routers/ingest.py`, function `_project_many` (the only write path; both upload and GitHub import use it).

1. Check the service exists and belongs to the caller (short transaction).
2. Store each raw file in MongoDB `raw_manifests`, status `received`.
3. Parse every document; group by ecosystem; lockfile wins.
4. Fetch OSV advisories and deps.dev metadata **in parallel** (`asyncio.TaskGroup`), with no transaction open. An OSV failure cancels the deps.dev call.
5. Store raw advisories in MongoDB `osv_advisories` (required on this path).
6. Optional `before_write` hook: the GitHub import re-checks that the commit is still the branch head.
7. **One PostgreSQL transaction:** advisory lock on the service; re-check the service still exists; upsert packages and versions per ecosystem in sorted order; apply licence and publish-date metadata; upsert vulnerabilities and affects; insert the deployment and its `resolves_to` rows (and `deployment_edge` for lockfiles, or the `depends_on` closure for manifest ecosystems); insert a `scan_run`.
8. On commit, mark the documents `projected` with `deploy_seq`; on any error, mark them `failed` with the error text, then re-raise.
9. Bump the team's and the catalogue's cache generations.

For lockfiles, depth is computed by **breadth-first search** (BFS) from the direct packages over the lockfile's own edges (`_lock_depths`); BFS gives each node its shallowest depth.

### 5.4 OSV matching, version ranges and severity

File: `services/osv_fetcher.py`, `services/queries.py` (`version_key`).

- **Which versions are affected is decided by OSV.** DephGraph sends `(ecosystem, name, version)` in batches of up to 1000 to `POST /v1/querybatch`, follows `next_page_token` pages, and then fetches each advisory's details with up to 10 parallel requests. If pagination never ends it raises instead of using a partial answer, because a truncated answer would delete valid affects rows.
- **Version comparison is done locally only to pick the fix and to sort.** `version_key` uses **PEP 440** (Python's version standard, through the `packaging` library) for PyPI, and **semantic versioning** precedence for npm, crates.io and Go (leading `v` allowed, missing minor or patch treated as 0, a prerelease sorts before its release, build metadata ignored). Keys are compared only within one ecosystem. Example of why this matters: in PEP 440 `1.0rc1 < 1.0` and `1.0.post1 > 1.0`, which plain string comparison gets wrong.
- **`fixed_in`** is the smallest `fixed` event above the current version in the advisory's ECOSYSTEM or SEMVER ranges for the same package. GIT ranges (commit hashes) are skipped. There is deliberately no fallback to an arbitrary fix.
- **Severity bands.** The CVSS base score is computed from the advisory's CVSS v3 or v4 vector with the `cvss` library; the highest one counts. Then: ≥ 9.0 CRITICAL, ≥ 7.0 HIGH, ≥ 4.0 MEDIUM, > 0 LOW, 0 NONE. Without a vector, the GitHub label is used (MODERATE maps to MEDIUM) and the score stays NULL (`classify`).
- **Freshness.** Every OSV query sets `package_version.osv_checked_at` (migration 016). The daily sync re-asks OSV about every version in a latest production deployment.

### 5.5 Blast radius

File: `services/blast_radius.py`; route `GET /blast-radius/{service_id}`.

1. Load the nodes of the service's latest production deployment from `resolves_to`, with each node's open (unwaived) vulnerability count and worst CVSS.
2. Load the edges: `deployment_edge` rows of that deployment, plus `depends_on` rows whose both ends are in the deployment and whose ecosystem came from a manifest (`EDGES_SQL`, a `UNION`).
3. Run BFS from the direct dependencies (`shortest_paths`). The first time BFS reaches a node is along a shortest path, so each vulnerable package gets the shortest chain "direct@v → ... → vulnerable@v". The `paths` dictionary doubles as the visited set, so a cycle cannot loop.
4. Join the nodes to `affects` and `vulnerability`, minus active waivers, and report vulnerable packages with path, depth and vulnerabilities, plus `truncated` if the closure hit the depth cap.
5. Cache the JSON in Redis under the team's generation (`blast_radius:v2:{service_id}`, 120 s TTL).

The recursive SQL form exists too: view `v_blast_radius` (migration 008) walks `depends_on` upwards from every affected version with `WITH RECURSIVE ... UNION ... WHERE depth < 10` and keeps the minimum depth per version. The API's per-service query does not use the view; it works on the stored closure instead.

### 5.6 Runtime liveness and prune

Files: `collectors/`, `routers/runtime.py`, `services/runtime.py`, `services/queries.py` (`PRUNABLE_SQL`).

- A collector (one file for Python, one for Node, no dependencies) reports which packages actually loaded, about a minute after start, then every interval (default 3600 s), and at exit. It authenticates with a **service token** `dgs_<random>`; only the SHA-256 of the token is stored (`services/tokens.py`).
- `POST /runtime/samples` stores the raw batch in `runtime_samples`, then in one transaction inserts a `scan_run` (one batch = one observation window) and upserts `observes` rows with `exec_count` and `is_live = exec_count > 0`. With `complete: true`, resolved packages missing from the batch get `exec_count = 0`.
- **"Not seen running" (prunable):** a package version of the latest production deployment that has at least one `observes` row and was never live in any of them (`HAVING NOT bool_or(o.is_live)`). A deployment that was never observed does not make all its packages prunable; that was a bug fixed in migration 008.
- Limits: the Node collector sees CommonJS modules only, and `process.exit()` or a kill signal skips the exit flush (`collectors/README.md`). The course design calls the source an "eBPF agent"; the product uses these in-process collectors instead.

### 5.7 Remediation: greedy set cover

Files: `services/set_cover.py`, `routers/remediation.py` (`build_plan`), `services/upgrade.py`.

**The problem.** A **finding** is one triple (service, package, vulnerability) that is open in a latest production deployment and not waived. Upgrading a package in a service clears some findings. We want the fewest upgrades that clear the most findings, in the best order. This is the **set cover problem**: given a universe U of elements and a family of subsets, choose the fewest subsets whose union is U. Set cover is NP-hard, so no known algorithm solves every instance exactly in polynomial time.

**The greedy algorithm** (`greedy_set_cover`):

```
remaining = all findings
while remaining is not empty:
    pick the package whose set covers the most remaining findings (ties: smallest key, for determinism)
    if it covers none, stop
    record the step: package, findings fixed, cumulative coverage %
    remaining = remaining − that set
```

**Guarantee.** Chvátal (1979) proved greedy uses at most H(n) times the optimal number of sets, where n is the size of the largest set and H(n) = 1 + 1/2 + ... + 1/n ≤ ln n + 1. Unless P = NP, no polynomial algorithm does much better than ln n in general, so greedy is essentially the best possible polynomial-time approximation. The code cites this in its docstring.

**Why greedy here, and an honest detail.** The elements are `(service, package, vulnerability)` triples, so each finding is cleared by exactly one package's upgrade: the sets are disjoint. With disjoint sets, greedy simply ranks packages by how many findings they clear, and that order is optimal: every package with at least one finding is needed anyway, and taking the biggest first maximises coverage after every step. The docstring says this ("greedy reduces to ranking packages by open coverage; overlapping sets get the full H(n) guarantee"). The general algorithm stays because it is correct for any input, deterministic, and fast. The elements are triples and not vulnerability ids on purpose: "upgrading P in one service must not mark Q's rows fixed".

**Choosing the target version** (`services/upgrade.py`, `safe_targets`). The first candidate is the lowest version that fixes every finding of that package. Then OSV is asked about that version itself; if it has advisories that a later version fixes, the target is raised, up to 6 rounds within a 10-second budget. Advisories with no fix anywhere are not a reason against an upgrade, because staying does not avoid them either. If OSV does not answer, the step is marked "unchecked" and the answer is not cached, so the next request asks again. OSV answers per version are cached in Redis for one day.

### 5.8 Saved plans

`POST /remediation/plan` stores the current greedy plan: one `remediation_plan` row (status DRAFT, `coverage_pct` = final cumulative coverage), one `remediation_action` per step (`action_seq` = step number, description "Upgrade X a -> b (fixes N vulnerabilities)", status PENDING), and one `resolves` row per (action, vulnerability). `PATCH /remediation/plan/{plan_id}/actions/{seq}` sets an action to DONE or SKIPPED, only for plans of the caller's teams. The live plan page matches steps to the team's most recent saved plan by description, because `action_seq` shifts whenever the greedy order changes.

### 5.9 Fix pull requests and fix-all

File: `services/fix_pr.py`.

- **Who can:** a team admin whose own linked GitHub account has write access to the repository, and only if the App has `contents: write` and `pull_requests: write` there.
- **What it edits:** only what can be edited safely as text: version pins in `requirements*.txt` and dependency specs in `package.json` (sections `dependencies`, `devDependencies`, `optionalDependencies`). It refuses hash-pinned requirements and bounds that forbid the new version. `pyproject.toml` and files in subfolders are not edited. Supported ecosystems for fix PRs: PyPI and npm.
- **Fix-all** (`POST /remediation/fix-pr/service`) opens one pull request for every fixable package of one service, on one branch named `dephgraph/service-...`.
- **For Python**, it lists other pins in the same requirements file that pip would refuse together with the new version, using each pin's `requires_dist` from PyPI (`pypi_conflicts`).
- **Lockfiles are never rewritten.** The pull request says the lockfile must be regenerated with the package manager's install command (`fix_pr.py`: regenerating it "takes the package manager"). We did build an automatic version: a GitHub Actions job that ran `npm install --package-lock-only --ignore-scripts` on the fix branch. A security review before release found that npm still runs the `prepare` script of git-hosted dependencies despite `--ignore-scripts`, so anyone able to push to a customer repository could run code on a runner that held the GitHub App's private key, which can write to every installed repository. We removed the feature instead of shipping it. Keeping that step on the developer's machine or CI keeps DephGraph a text editor, not a code runner.
- Values from advisory data that end up in a file must match a version pattern (`VERSION` regex), and branch names come from a sanitised slug, so a hostile advisory cannot inject text. PR state is tracked from webhooks in `fix_pull_request`.

### 5.10 PR gate

Files: `services/pr_gate_engine.py`, `routers/pr_gate.py`, `config.py` (thresholds).

When a pull request is opened, updated or reopened, the gate finds the dependencies the PR adds (diffing manifests line by line, and lockfiles, `pyproject.toml` and `go.mod` as whole files head versus base), evaluates each one, and posts a GitHub Check Run named "DephGraph PR Gate": PASS = success, ADVISORY = neutral, BLOCK = failure. The overall verdict is the worst dependency verdict. Verdicts are stored in `pr_review` and `pr_risk_verdict`; `pr_review.evaluated_at` (GitHub's event time) stops an older delivery from overwriting newer verdicts (migration 009).

```mermaid
flowchart TD
    A["Dependency added by the PR"]
    L["Refresh unknowns live<br/>OSV and deps.dev, 20 s budget"]
    S1{"Stage 1<br/>no affects row, not copyleft,<br/>abandonment below 40,<br/>not redundant, all verified?"}
    P1["PASS, stage 1"]
    S2["Stage 2: SQL rule table"]
    B["BLOCK<br/>CVSS 9.0 or more, copyleft,<br/>or abandonment 80 or more"]
    AD["ADVISORY<br/>CVSS 7.0 to 8.9, unknown CVSS,<br/>no fixed version, abandonment 40 to 79,<br/>redundant, or could not verify"]
    P2["PASS, stage 2"]
    S3["Stage 3: Groq LLM<br/>may keep ADVISORY or raise to BLOCK,<br/>never PASS"]
    SK["Redundancy or unverified only:<br/>stage 3 skipped"]
    A --> L --> S1
    S1 -->|yes| P1
    S1 -->|no| S2
    S2 --> B
    S2 --> AD
    S2 --> P2
    AD --> S3
    AD --> SK
    classDef app fill:#e0e7ff,stroke:#4338ca,color:#0f172a
    classDef ext fill:#fef3c7,stroke:#b45309,color:#0f172a
    classDef risk fill:#fee2e2,stroke:#b91c1c,color:#0f172a
    classDef data fill:#dcfce7,stroke:#15803d,color:#0f172a
    class A,S1,S2,SK app
    class L,S3 ext
    class B,AD risk
    class P1,P2 data
```

- **Unknown is never safe.** A version not in the database, with OSV data older than 48 hours, with an unknown licence, or with no way to compute abandonment, is looked up live (at most 200 lookups per PR). What stays unverified makes the dependency at least ADVISORY with a "could not verify" reason. A vulnerability with a NULL CVSS is ADVISORY.
- **Stage 2 is a pure function** (`stage2`) over thresholds in settings: `gate_block_cvss = 9.0`, `gate_advisory_cvss = 7.0`, `gate_block_abandonment = 80`, `gate_advisory_abandonment = 40`. The bands follow the CVSS v3 ratings used elsewhere (≥ 9 critical, ≥ 7 high).
- **Redundancy signal:** the added package shares a semantic cluster with a different package of the same ecosystem that the service's latest deployment already uses. Only packages new to the service count; a version bump adds no redundancy.
- **Stage 3, the LLM, can only escalate.** The prompt (at most 1200 characters) carries the rule verdict and facts and asks for JSON `{"verdict": "ADVISORY" | "BLOCK", "reasoning": ...}`. A reply of PASS or anything else is rejected and the stage 2 verdict is kept (`if verdict not in ("ADVISORY", "BLOCK")`). Any failure, timeout (8 s per call, 15 s for all) or missing API key keeps the stage 2 verdict and says why in the reasoning. Replies are cached in Redis by prompt hash for 7 days, and logged to MongoDB `review_responses` (30-day TTL). Redundancy-only and unverified-only findings skip stage 3, because they are advisory by nature.

Why the LLM may only escalate: the rule table is deterministic and auditable, and the LLM is not. Letting the LLM downgrade a rule result would let a model's mistake pass a risky dependency. Letting it only add caution means its worst error is an extra warning.

### 5.11 Semantic clustering

File: `apps/api/app/jobs/cluster.py`, run daily by `cluster.yml` and on demand from Settings (`POST /clusters/recompute` dispatches the workflow through the GitHub App).

1. **Text.** For each package with a description (from the registries), the document is `"name: description"`. Packages without a description are skipped; they would only form noise clusters.
2. **Embeddings.** **SBERT** (Sentence-BERT, a neural model that maps a sentence to a vector so that similar meanings get nearby vectors) model `all-MiniLM-L6-v2`, about 80 MB, gives a 384-number vector per package.
3. **UMAP** (Uniform Manifold Approximation and Projection, a nonlinear dimensionality reduction) reduces the vectors to 2 dimensions, with `n_neighbors` up to 15 and `random_state=42` for repeatable results. The 2-D coordinates are also the cluster map in the dashboard.
4. **HDBSCAN** (a density-based clustering algorithm) groups the 2-D points with `min_cluster_size = 5`. Points in no dense region get label −1, **noise**; they stay unclustered. This is why GROUPED_INTO has partial participation.
5. **c-TF-IDF labels.** All texts of a cluster are joined into one document; each term scores `tf × log(1 + average words per cluster / term frequency)`; the top 3 terms form the label, for example "web / requests / http" (`top_keywords`).
6. **Write.** One PostgreSQL transaction deletes all clusters (the foreign key sets `package_version.cluster_id` to NULL), inserts the new ones with label, centroid, member count and keywords, and assigns versions. Then MongoDB embeddings are upserted, and embeddings of packages left out are deleted.

Why it runs in GitHub Actions and not in the API: the Vercel Python function "has no room for torch and cannot work after its response" (`cluster.yml` comment). The job installs a CPU-only torch wheel (the default one downloads about 2.5 GB of CUDA libraries) and caches the model. A Redis lock (900 s, renewed) ensures one run at a time, and `concurrency: cluster` in the workflow does the same at the GitHub level.

### 5.12 Licence and abandonment risk

- **Licence:** from deps.dev per version; an SPDX id containing GPL, AGPL, LGPL, EUPL or SSPL is marked copyleft (`deps_dev_client.py`). A **copyleft** licence can oblige you to publish your own source code if you distribute software that includes it. View `v_copyleft_risk` lists copyleft versions in each service's latest production deployment. In the PR gate, copyleft means BLOCK.
- **Abandonment score** (0 to 100, higher is worse), view `v_abandonment` (migrations 007 and 008), the same formula as the course view when maintainer data exists: 50 if the package has one maintainer or fewer, plus `min(days since last activity, 730) / 14.6` (0 to 50 over two years), plus 40 if the version is yanked. Without maintainer data (never synced, or Go, which has no registry data) it falls back to "publish age in years × 15, minus 8 per known maintainer", 50 if the publish date is unknown. Maintainer data comes from the npm, PyPI and crates.io registries, without API keys (`services/maintainers.py`).

### 5.13 Alerts as GitHub issues

File: `services/alerts.py`. A team can turn alerts on and choose a minimum severity (default HIGH, off by default; migration 013). Then DephGraph opens one GitHub issue per (service repository, vulnerability) that reaches a production service at or above that severity, and closes it when the vulnerability no longer reaches it. GitHub's own notifications deliver it. Safety: a Redis lock per run, at most 20 GitHub writes per run, and an `alert_issue` row in state `opening` written before the issue is created, so a crash or an overlapping run cannot open a second issue. Runs after GitHub imports, after the daily OSV sync and after the retry sweep, never inside a user request.

### 5.14 Risk history chart

The daily OSV sync writes one `risk_snapshot` row per team: open findings and critical findings that day, zero included, so a missing day means the sync did not run (`services/risk_history.py`). The overview shows 90 days. History is stored because it cannot be recomputed later. The snapshot runs in its own transaction, so a failure there cannot roll back the day's advisories.

### 5.15 SBOM and CSV export

- **SBOM** (software bill of materials, a machine-readable list of components): `GET /services/{id}/sbom` returns **CycloneDX 1.6** for the latest production deployment, with a **package URL** (purl, a standard identifier like `pkg:npm/%40scope/name@1.0.0`) and licence per component (`services/sbom.py`).
- **CSV:** the filtered vulnerability list can be downloaded (`apps/web/src/app/(dashboard)/vulnerabilities/export/route.ts`). Cells starting with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'`, so a spreadsheet does not run them as formulas (CSV injection protection in that route).

### 5.16 Job monitoring

Table `job_run` (migration 020) holds, per scheduled job, the last start, success, failure, error (at most 500 characters) and duration. Jobs wrap their work in `job_health.tracked(...)`. Settings shows the state and warns when `osv-sync`, `maintainers-sync` or `cluster` has not succeeded for 26 hours (daily plus 2 hours for GitHub's late cron starts) (`services/job_health.py`).

### 5.17 Teams, roles and invites

- **Organisation admins** are the emails in `ORG_ADMIN_EMAILS`. Only they create teams; the creator becomes the team's admin.
- **Team roles:** `member` and `admin` (`team_member.role`). Admins invite by email, change roles, remove members, add services and tokens, open fix PRs.
- **Invites** (`team_invite`) are valid for 7 days. When the invited person signs in with that **confirmed** email, `GET /me` claims the invite into `team_member` automatically.
- A user with no team who is not an org admin gets 403 "Access is by invitation" on every route. `ALLOWED_EMAIL_DOMAINS` optionally restricts sign-in to some domains.

### 5.18 Authentication

Files: `apps/api/app/auth.py`, `apps/web/src/middleware.ts`.

- Users sign in with **Supabase Auth** using GitHub (OAuth) or email. Supabase issues a **JWT** (JSON Web Token: a signed JSON object stating who the user is, with an expiry).
- The API verifies every token: audience must be `authenticated`, `exp` and `aud` are required. Current Supabase projects sign with ES256 or RS256, and the API fetches the public keys from the project's JWKS endpoint (refetch at most every 30 s, so forged key ids cannot hammer Supabase). Legacy projects use HS256 with the shared secret. The algorithm is pinned to the key type, so `alg: none` and the "HS256 signed with a public key" confusion attack never verify.
- **Email trust.** The email in user metadata is writable by the user, so it is never trusted. On Supabase the email and its confirmation are read from `auth.users`. In production, if `auth.users` is missing, the API answers 503 rather than fall back to the token claim.
- **Team membership** is read from `team_member`, cached in Redis under the membership generation and for 1.5 s in process; a membership change bumps the generation, so it takes effect at once.

### 5.19 Caching strategy

File: `services/cache.py`. Read endpoints are cached in Redis with **generation keys**.

- There are counters: one per team (`dephgraph:datagen:team:{id}`), one for the shared catalogue (`dephgraph:datagen:catalog`: vulnerabilities, packages, clusters, maintainers) and one for memberships.
- A cache key embeds the catalogue generation and the generation of every team in the caller's set, plus the path and query: `dephgraph:cache:c=7,12=3:<scope>:<path>?<query>`.
- After a write commits, `bump()` increments the affected team's counter (and the catalogue's for shared data). Old keys are simply never read again and expire after 120 s.
- **Why generations and not deleting keys:** the generations are read before the value is computed. A reader racing a write stores its result under the old generation, which nobody reads any more, so it can never bring back stale data. A write for one team leaves other teams' entries alone.
- Generations and memberships are also held in process memory for 1.5 s, so a burst of requests shares one Redis read (Upstash bills per command).
- One tenant's payload is never served to another, because the scope in the key is the caller's sorted team list.
- A Redis error never fails a request: the value is computed directly.

### 5.20 Rate limiting

File: `apps/api/app/limiter.py`. Default 100 requests per minute, per signed-in user (the verified JWT `sub`), or per client IP for requests without a valid token. A forged token falls back to the IP bucket, so a made-up `sub` cannot dodge the limit. It is a fixed window in Redis, shared by every serverless instance: one atomic Lua script does `INCR` and sets the expiry on the first hit. Exempt: `/health` (keep-alive pings), `/pr-gate/webhook` (HMAC-verified, and GitHub drops throttled deliveries), and `/batch` (each read inside it counts on its own). The client IP is taken from `X-Forwarded-For` only as far as the trusted proxy hops, because entries further left are client-supplied and spoofable.

### 5.21 Response envelope and errors

Every API response has the shape `{"data": T | null, "error": string | null}` (project rule 5). Exception handlers in `apps/api/app/main.py` turn HTTP errors, validation errors (422 with the field path), upstream failures (502 "Upstream service unavailable") and unhandled errors (500 "Internal server error", no traceback) into that shape. A NUL character, which PostgreSQL text cannot store, gives 422.

### 5.22 Frontend

- Next.js 16 App Router, React 19, TypeScript, Tailwind CSS. Pages: landing, sign-in and password pages, and the dashboard pages overview, services (list and detail with the dependency tree), vulnerabilities, remediation plan, clusters, settings.
- **Server Components by default** (project rule 4); only 16 of 59 `.tsx` files declare `"use client"`, for browser interaction (forms, charts, the tree, the cluster map).
- API types are generated from FastAPI's OpenAPI schema into `src/lib/api-schema.ts` ([6.2](#62-type-generation-from-openapi)).

---

## 6. Engineering methodology

### 6.1 Testing

| Suite | Size | Where |
|---|---|---|
| Backend, pytest | 888 tests collected (checked with `pytest --collect-only` while writing this document) in 47 files | `apps/api/tests/` |
| Coverage gate | CI fails below 70 % (`--cov-fail-under=70`); the README records 97.66 % on an earlier `main` | `.github/workflows/ci.yml` |
| End-to-end, Playwright | 16 spec files, about 60 tests | `apps/web/e2e/` |
| Collectors | Python `unittest`, Node `node --test` | `collectors/` |

- The backend tests run against real PostgreSQL, MongoDB and Redis; `scripts/test_api.sh` runs them in Docker with an isolated test database per run.
- Playwright runs in two modes: **AUTH_DISABLED** (CI: a seeded database and a development token, no Supabase) and **real auth** (a local Supabase stack). Specs cover tenancy (one team cannot see another's data), security, onboarding, ingest, remediation, exports, keyboard use and mobile layout.
- The schema tests and `verify_schema.py` derive their expectations from the migration files, not from literal counts (`docs/STATUS.md`).

### 6.2 Type generation from OpenAPI

FastAPI produces an OpenAPI description of every route from the Pydantic models. `scripts/export_openapi.py` exports it and `openapi-typescript` writes `apps/web/src/lib/api-schema.ts` (`npm run gen:api`). The CI job `api-types` regenerates the file and fails on `git diff --exit-code`, so the frontend types can never drift from the API.

### 6.3 CI jobs

| Job | Does |
|---|---|
| `backend-test` | black and isort check, pytest with the coverage gate, then `verify_schema.py` |
| `api-types` | generated types are up to date |
| `collectors` | collector tests |
| `frontend-build` | ESLint, TypeScript type check, production build |
| `playwright-e2e` | PostgreSQL, MongoDB and Redis as services; `migrate.py`; seed; build the web app; start the API; run Playwright |

### 6.4 Review process

The git history shows changes went through explicit review passes before merge, for example "Full review: fix 89 findings", "S2 review fixes", "fix: root-cause pass over backend, data, parsers and web (29 reviewed bugs)" and "fix: parser and page bugs found by testing 18 real projects". Project rules require the backend tests and the web build to pass before a task is marked done (`CLAUDE.md`, rules 6 and 7), and the feature order schema migration → model → Pydantic schema → router → service → tests → frontend.

### 6.5 Security choices

- **Secrets only in environment variables** and gitignored `.env.local` files, never committed (rule 8). Logs and Sentry reports strip the `authorization`, `cookie`, `x-hub-signature-256` and `x-cron-secret` headers and request bodies (`observability.py`, `scrub_event`).
- **Production guards:** on Vercel the API refuses to start with a default or short secret (under 32 characters), without `ORG_ADMIN_EMAILS` or a webhook secret, or with a database, Redis or MongoDB URL that points at localhost (`config.py`, `production_guards`). The development auth bypass throws on Vercel.
- **Webhook signatures** (HMAC-SHA256, constant time) in both the web route and the API.
- **Cron secret:** every `/internal/*` route requires `X-Cron-Secret`, compared with `hmac.compare_digest`.
- **Private tables** through RLS with no policy and revoked grants ([3.9](#39-key-design-decisions-in-the-physical-schemas)).
- **API docs off in production:** `openapi_url` is None, which also disables `/docs` and `/redoc`.
- **Security headers:** the API sends `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and HSTS; the web app sets a Content-Security-Policy (`apps/web/next.config.*`).
- **Parameterised SQL everywhere:** values are bound parameters (`:name`), never string-formatted into queries.
- **Least-privilege GitHub tokens:** one repository, minimal permissions, short-lived.
- **No code execution of dependency data:** lockfiles are not regenerated on the server ([5.9](#59-fix-pull-requests-and-fix-all)).
- **Own supply chain:** `audit.yml` runs `pip-audit` and `npm audit` weekly and when dependency files change, and Dependabot is configured (`docs/STATUS.md`).

### 6.6 Observability

- **Structured logs** with structlog: JSON in production, one `request` line per call with method, path, status and duration, a request id (from `X-Request-ID` or generated), and a `slow_request` warning above 1 second that logs the route template (no ids, no query string).
- **`Server-Timing` header** on every response: `app;dur=<ms>, db;dur=<ms>`. The database time is summed from SQLAlchemy cursor events, so the browser's developer tools show how much of a response was SQL.
- Sentry error reporting is opt-in (`SENTRY_DSN`).

### 6.7 Deployment and regions

- Two Vercel projects from the monorepo (Root Directory `apps/web` and `apps/api`), both in `bom1` (Mumbai). The API's install command is `pip install -r requirements.txt` with no build command; otherwise Vercel detected Turborepo and never installed the Python packages (a real problem found during the deploy, `docs/STATUS.md`).
- The API on Vercel uses Supabase's **transaction pooler** (port 6543) with asyncpg's prepared-statement cache turned off and unique statement names, because a pooler hands one server connection to many clients (`database.py`). Migrations and the clustering job use the **session pooler** (port 5432), because they hold an advisory lock or prepared statements.
- Free tiers throughout: Vercel Hobby, Supabase free, Atlas M0, Upstash free, GitHub Actions. `cron.yml` keeps them awake (Supabase pauses a free project after a week without activity, Atlas M0 after 60 days, `docs/DEPLOY.md`).
- Weekly encrypted backup (AES256 with gpg) of schema `public` plus `auth.users` and `auth.identities`, so `team_member.user_id` still maps after a restore. Restore steps are in `docs/DEPLOY.md`, section 8.

---

## 7. Why X and not Y

Only reasons that can be defended from the repository or from well-known facts are given. Where the repository records a reason, the source is named.

### 7.1 PostgreSQL for the product, not MySQL

| Alternative | Reason for PostgreSQL |
|---|---|
| MySQL 8 | Team decision of 22 November 2026 (`er-diagram/README.md`). Features the code relies on that MySQL lacks: **row-level security** (MySQL has none), **transactional DDL** (`migrate.py` runs each migration in one transaction; MySQL commits implicitly after DDL, so a failed migration could leave a half-applied schema), **partial indexes** (`... WHERE is_live = TRUE`), **transaction-scoped advisory locks** (`pg_advisory_xact_lock`), `INSERT ... ON CONFLICT ... RETURNING`, `DISTINCT ON`, arrays and JSONB, `json_agg` (the API has PostgreSQL build the JSON array directly), and `security_invoker` views |
| Hosting | Supabase gives PostgreSQL plus Auth plus PostgREST on a free tier (PRD tech stack: "500MB free, Auth, RLS, PostgREST") |

### 7.2 MySQL for the course work

The synopsis named MySQL 8.0, and the course phases 4 and 5 use it: MySQL Workbench reverse-engineers the EER diagram from `schema.sql`, and the InnoDB lock and isolation demos (`performance_schema.data_locks`, error 1213) are MySQL-specific. The course and product schemas are kept separate and their mapping is documented, rather than pretending one is the other.

### 7.3 MongoDB for raw documents, not PostgreSQL JSONB

| Alternative | Reason |
|---|---|
| JSONB columns in PostgreSQL | JSONB would work technically. The recorded reasons for a document store (`docs/COURSEWORK.md`, phase 6): payloads change shape without notice; blobs are read and written whole; built-in **TTL indexes** expire runtime batches after 90 days and LLM logs after 30 days with no cleanup job; and raw volume stays out of the system-of-record database. The NoSQL unit of the course is also demonstrated on real data. The cost, admitted in the same document: no foreign keys and no cross-store transaction, so MongoDB is never authoritative and PostgreSQL can always be rebuilt from it by replay |

### 7.4 Redis, not in-process memory

| Alternative | Reason |
|---|---|
| A Python dictionary per process | On Vercel the API runs as many short-lived serverless instances that share no memory. A rate limit or a lock kept in one instance's memory does not limit the others ("shared by every serverless instance", `limiter.py`). The clustering lock must be seen by both the API and the GitHub Actions job. In-process memory is still used, but only as a 1.5-second layer in front of Redis |

### 7.5 FastAPI, not Django, Flask or Express

| Alternative | Reason |
|---|---|
| Django | Its ORM and admin assume the framework owns the schema; here the schema is owned by hand-written SQL migrations designed in the course. FastAPI is "async native, auto-docs" (PRD) |
| Flask | No built-in async request handling or request validation; FastAPI validates with Pydantic and produces OpenAPI, which feeds the generated TypeScript types |
| Express (Node) | The project needs Python libraries: `packaging` for PEP 440 versions, `cvss` for scores, sentence-transformers, UMAP and HDBSCAN for clustering. One language for API and job keeps shared code (`app.database`, `app.services`) in one place |

Rule 3 of the project is "always async/await, zero sync DB calls": the API waits on OSV, deps.dev, GitHub, PostgreSQL, MongoDB and Redis, and async lets one instance serve other requests meanwhile.

### 7.6 Next.js Server Components, not a single-page app

| Alternative | Reason |
|---|---|
| A client-side SPA calling the API from the browser | Server Components fetch on the server, so the JWT and the development token never reach browser JavaScript (`lib/api.ts`), pages arrive with their data, and only interactive parts ship JavaScript. Next.js also hosts the webhook route that must answer GitHub within 10 seconds, and it is "Vercel native" (PRD) |

### 7.7 Vercel, not a virtual machine

| Alternative | Reason |
|---|---|
| A VM or the originally planned Render free tier | The PRD planned Render, whose free tier "sleeps after 15min inactivity, ~30s cold start". The shipped product moved to Vercel: free, no server to patch, deploys on push, and the web and API sit in the same region. The costs are known and handled: a 300-second limit per request, and no work after a Python response, which is why webhooks are acknowledged by Next.js `after()` and clustering runs in GitHub Actions |

### 7.8 OSV.dev, not NVD or Snyk

| Alternative | Reason |
|---|---|
| NVD (National Vulnerability Database) | NVD identifies products by CPE names, not by package names in an ecosystem, so mapping `npm/qs 6.7.0` to it is guesswork. OSV is keyed by (ecosystem, package name, version) and gives machine-readable affected ranges and fixed versions in the ecosystem's own version scheme |
| Snyk | Commercial, needs an account and a key. OSV is "free, no auth" (PRD) and has a batch API (`/v1/querybatch`, 1000 queries per call) |

OSV aggregates GitHub advisories, PyPI advisories, RustSec and the Go vulnerability database, which is why ids like `GHSA-...` and `PYSEC-...` appear.

### 7.9 Greedy set cover, not an exact ILP solver

| Alternative | Reason |
|---|---|
| Integer linear programming (exact) | Set cover is NP-hard; an exact solver needs an extra dependency and has no time bound, inside a request limited to 300 seconds. Greedy has the proven H(n) ≤ ln n + 1 bound (Chvátal 1979, cited in `set_cover.py`), is deterministic and runs in milliseconds. And with DephGraph's disjoint finding sets, greedy's order is already optimal ([5.7](#57-remediation-greedy-set-cover)), so an exact solver would return the same plan |

### 7.10 HDBSCAN, not k-means

| Alternative | Reason |
|---|---|
| k-means | k-means needs the number of clusters k in advance and puts every point in some cluster. HDBSCAN finds the number itself, handles clusters of different density, and labels outliers as noise. The PRD lists it as "noise-tolerant, GROUPED_INTO justification": a package that does something unique should not be forced into a cluster and then flagged as redundant |

### 7.11 SBERT embeddings, not TF-IDF alone

| Alternative | Reason |
|---|---|
| TF-IDF vectors of the descriptions | Package descriptions are one short sentence. TF-IDF only matches shared words, so "HTTP client" and "library for making web requests" look unrelated. Sentence embeddings place meanings, not words, near each other. TF-IDF is still used, in its class-based form, to label clusters, where shared words are exactly what is wanted. The model is small and fast ("80MB, fast", PRD) |

### 7.12 UMAP, not PCA or t-SNE

| Alternative | Reason |
|---|---|
| PCA | Linear; it keeps directions of greatest variance and can merge neighbourhoods in 384-dimensional text space. UMAP is nonlinear and keeps local neighbourhoods, which density clustering then relies on |
| t-SNE | Also nonlinear and good for pictures, but slower and weaker at keeping global structure. UMAP also gives the 2-D scatter shown in the dashboard ("UMAP 2D for scatter viz", PRD), with `random_state=42` for repeatable layouts |

### 7.13 GitHub App, not personal access tokens

| Alternative | Reason |
|---|---|
| A user's personal token | A personal token acts as that person on everything they can reach. A GitHub App is installed by the repository owner on chosen repositories, and DephGraph mints short-lived installation tokens scoped to one repository and the minimum permissions per job. Apps receive webhooks for push and pull requests, and GitHub's Checks API (the pass or fail line on a PR) is available only to GitHub Apps |

### 7.14 Hand-written SQL, not ORM query building

| Alternative | Reason |
|---|---|
| ORM queries for reads | The read queries are recursive CTEs, `DISTINCT ON`, anti-joins with `NOT EXISTS`, `bool_or` aggregates, and `json_agg` that builds the response JSON inside PostgreSQL ("no per-row Python objects to dump", `queries.py`). Written as parameterised text SQL they are readable, reviewable against the course SQL, and run exactly as written. The SQLAlchemy ORM and Core are still used where they help: model definitions (`models/sql.py`) and bulk upserts with `insert(...).on_conflict_do_update(...)` |

### 7.15 Surrogate keys, not natural keys

See [3.9](#39-key-design-decisions-in-the-physical-schemas): short foreign keys, stable identity, and natural identifiers kept as UNIQUE candidate keys. Weak entities keep their natural partial keys.

### 7.16 Recursive CTE in PostgreSQL, not a graph database (Neo4j)

| Alternative | Reason |
|---|---|
| Neo4j or another graph database | Graph walks are only one part of the workload; most questions join the graph to vulnerabilities, waivers, teams and deployments, with foreign keys and transactions, which is relational work. A graph database would be a fourth store to operate and keep consistent, with no transaction spanning it and PostgreSQL. Each service's graph is small and depth-capped at 10, and the closure is materialised once at ingest in `resolves_to`, so most queries are plain indexed joins. Where a walk is needed, `WITH RECURSIVE` does it inside the same transaction. It also matches the course: the transitive-closure limit of relational algebra and its SQL:1999 answer are part of the design story ([3.6](#36-relational-algebra)) |

---

## 8. Limitations, trade-offs and future work

### 8.1 Known limitations

- **Ecosystems.** PyPI, npm, crates.io and Go only. Maven and Gradle (Java) and NuGet (.NET) are allowed by the `package.ecosystem` CHECK but have no parser, and the course sample is Maven only as illustration. `Pipfile`, `Pipfile.lock`, `npm-shrinkwrap.json` and `go.sum` are not read; the PR gate says so instead of passing silently (`services/github.py`, `UNPARSED`).
- **Manifest-only imports have no transitive edges in practice.** The ingest never writes the global `depends_on` table (only seed scripts do), so a service imported without a lockfile shows only its directly listed packages. The demo guide says this about its `api` service (`docs/DEMO.md`). Lockfiles give the full graph through `deployment_edge`.
- **Manifest versions are a lower bound.** From `^1.2.3`, the parser records 1.2.3, not the version actually installed. A lockfile gives the real version.
- **Parser shortcuts** (each marked `shortcut:` in the code): yarn v1 does not mark direct or dev dependencies, so all count as direct production; a `poetry.lock` of lock-version 2.0 cannot tell dev from main without its `pyproject.toml`; `Cargo.lock` does not separate dev-dependencies; only the first lockfile of an ecosystem is used.
- **Fix PRs do not update lockfiles.** After merging a fix to `package.json`, numbers stay the same until someone runs `npm install` and commits the lockfile (`docs/DEMO.md`). Fix PRs support PyPI and npm only.
- **Vercel's 300-second limit.** One function serves every route, so a very large import (thousands of packages, many OSV pages) must finish within 300 seconds. The same limit applies to the daily OSV sync over every production package. The retry sweeper stops claiming new deliveries after 200 seconds to stay inside it (`RETRY_BUDGET` in `routers/internal.py`).
- **Clustering is daily** (or on demand), not on every import. A new version takes its package's existing cluster at once, but a brand-new package waits for the next run. Packages without a registry description are never clustered.
- **Free tiers.** Upstash free allows 500K commands a month, roughly 150K requests with the limiter and cache (`docs/DEPLOY.md`). Supabase free has no point-in-time recovery, hence the weekly backup. Vercel Hobby is for non-commercial use.
- **Not a distributed transaction.** MongoDB and PostgreSQL are not committed together. The design makes this safe (PostgreSQL is derived from MongoDB and can be replayed), but the cluster job's MongoDB half can lag until the next run.
- **Runtime evidence.** The collectors are in-process (Python, and Node CommonJS only), not an eBPF agent as the course design names it. "Not seen running" means "not seen in the windows we observed", not proof of dead code.
- **Waivers** exist in the schema and are honoured in every query, but no screen creates one yet (`docs/DEMO.md`, "Words you may be asked about").
- **Rate limit fallback.** When Redis is down, the limit is counted per instance, so the effective limit becomes the limit times the number of instances (`limiter.py`, `shortcut:`).

### 8.2 Future work (from the code's own notes and the limitations above)

- Parsers for Maven and Gradle, and for `Pipfile.lock`.
- Merge several lockfiles of one ecosystem.
- An ESM loader hook for the Node collector.
- A waiver screen with reason, approver and expiry.
- Fill the global `depends_on` catalogue from deps.dev dependency graphs, so manifest-only services also get transitive edges.
- Upgrade the clustering job's pinned `torch` and `sentence-transformers` versions, whose known advisories are listed as accepted in `audit.yml` (they run only offline on package names).

---

## 9. Glossary

| Term | Meaning |
|---|---|
| ACID | Atomicity, Consistency, Isolation, Durability: the four guarantees of a database transaction |
| Advisory (vulnerability) | A published description of a security hole in some versions of a package |
| Advisory lock | A PostgreSQL lock on an application-chosen number; `pg_advisory_xact_lock` is held until the transaction ends |
| Aggregate (NoSQL) | A unit of data read and written as a whole, stored as one document |
| Blast radius | The set of services, and the paths, through which a vulnerable package is reached |
| BCNF | Boyce-Codd normal form: every determinant of a non-trivial FD is a superkey |
| BFS | Breadth-first search: visits a graph level by level, so the first visit to a node is along a shortest path |
| c-TF-IDF | Class-based TF-IDF: term weighting where each cluster is one document; used for cluster labels |
| Candidate key | A minimal set of attributes that uniquely identifies a row |
| Check Run | A pass, neutral or fail result that a GitHub App posts on a commit of a pull request |
| Chen notation | ER diagram style with rectangles for entities, diamonds for relationships and ellipses for attributes |
| Closure (attribute) | X⁺, every attribute X determines under a set of FDs |
| Closure (transitive) | Every node reachable from a node by following edges any number of times |
| Copyleft | A licence that can oblige you to publish your own source code if you distribute software containing it (GPL, AGPL, LGPL and similar) |
| CVE / GHSA / PYSEC | Advisory identifiers from MITRE's CVE list, GitHub's advisory database and the PyPI advisory database |
| CVSS | Common Vulnerability Scoring System, a 0.0 to 10.0 severity score |
| CycloneDX | A standard format for software bills of materials |
| Deployment | One stored snapshot of a service's resolved packages; analysis uses the latest production one |
| Derived attribute | A value computed from others, shown as a dashed ellipse; here computed by views |
| Finding | One open (service, package, vulnerability) triple |
| Functional dependency | X → Y: rows equal on X are equal on Y |
| Generation key | A Redis counter embedded in cache keys; incrementing it invalidates every key of that team at once |
| GitHub App | An integration installed on chosen repositories with fine-grained permissions and webhooks |
| HDBSCAN | Hierarchical density-based clustering that finds the number of clusters itself and labels outliers as noise |
| Idempotent | Doing an operation twice has the same effect as doing it once |
| Installation token | A short-lived GitHub token for one App installation, here scoped to one repository |
| JWT / JWKS | JSON Web Token (a signed identity claim with expiry); JSON Web Key Set (the public keys to verify it) |
| Lockfile | A file listing the exact installed version of every direct and transitive package |
| Lossless join | A decomposition whose natural join gives back exactly the original relation |
| Manifest | A file listing the dependencies you asked for, often as version ranges |
| Minimal cover | An equivalent FD set with single right sides, no extraneous left attributes and no redundant FDs |
| Monorepo | One repository holding several applications |
| Multivalued attribute | An attribute with several values per entity, such as a package's aliases |
| OSV | Open Source Vulnerabilities, a free database of advisories keyed by ecosystem, package and version |
| Partial key | The attribute that identifies a weak entity among the entities of one owner |
| PEP 440 | The Python standard for version numbers and their ordering |
| Polyglot persistence | Using several kinds of database in one system |
| purl | Package URL, a standard identifier for a package version, such as `pkg:pypi/flask@2.0.1` |
| Recursive CTE | `WITH RECURSIVE`: a SQL query that repeats a step on its own output until nothing new appears |
| Row-level security (RLS) | PostgreSQL policies that filter which rows a database role can see |
| SBERT | Sentence-BERT, a model that turns sentences into vectors so similar meanings are close |
| SBOM | Software bill of materials, a list of every component in a piece of software |
| Semantic versioning | MAJOR.MINOR.PATCH versions with defined ordering, used by npm, Cargo and Go |
| Server Component | A React component that runs only on the server and sends rendered output to the browser |
| Set cover | Choosing the fewest subsets whose union covers all elements; NP-hard |
| Surrogate key | A meaningless generated key (such as `BIGSERIAL`) used instead of a natural identifier |
| Ternary relationship | A relationship among three entity types at once |
| Transitive dependency | A package needed by one of your dependencies, at any depth |
| TTL | Time to live: an expiry after which data is deleted automatically |
| UMAP | A nonlinear method that maps high-dimensional vectors to few dimensions while keeping neighbourhoods |
| Waiver | A recorded decision to accept one vulnerability for one service until a date |
| Weak entity | An entity that cannot be identified without its owner entity |
| Webhook | An HTTP message a service such as GitHub sends when an event happens |
