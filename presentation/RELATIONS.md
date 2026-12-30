# DephGraph: Relations

Source of truth: `er-diagram/schema.sql` (MySQL 8.4, course schema). The appendix comes from `apps/api/migrations/001` to `021` (PostgreSQL, running application).
Slide diagram (Chen notation): `presentation/er-simplified.png` (source `er-simplified.mmd`). It shows all 14 entities and 16 relationships, with only key, multivalued and derived attributes.

## a. The 23 relations and how they are counted

The course ER model has 14 entities (9 strong, 5 weak), 16 relationships and 2 multivalued attributes. The 7-step ER-to-relational mapping turns them into 23 relations.

| Step | Construct | Relations added | Total |
|---|---|---|---|
| 1 | Strong entities | 9 | 9 |
| 2 | Weak entities (owner key + partial key) | 5 | 14 |
| 3 | 1:1 relationships (none) | 0 | 14 |
| 4 | Regular 1:N relationships (only foreign keys added) | 0 | 14 |
| 5 | M:N relationships, including recursive DEPENDS_ON | 6 | 20 |
| 6 | Multivalued attributes | 2 | 22 |
| 7 | Ternary relationship OBSERVES | 1 | **23** |

9 + 5 + 0 + 0 + 6 + 2 + 1 = **23**, which matches the 23 `CREATE TABLE` statements in `schema.sql`.
There are **26 foreign key constraints** (a composite foreign key counts once). This also matches `schema.sql`.

Where the 16 relationships went: 5 identifying 1:N (inside the weak entity keys), 4 regular 1:N (a foreign key column), 6 M:N (own table), 1 ternary (own table).

## b. All course relations

Notation: **bold** = primary key column, *italic* = foreign key column, ***bold italic*** = both.

| Relation | Kind | Attributes | Primary key | Foreign keys (column → table(column), ON DELETE) | Candidate / unique keys |
|---|---|---|---|---|---|
| team | strong entity | **team_id**, team_name, contact_email, contact_slack, created_at | team_id | none | team_name |
| service | strong entity | **service_id**, service_name, repo_url, criticality, *team_id* | service_id | team_id → team(team_id), RESTRICT | service_name |
| license | strong entity | **license_id**, spdx_id, license_name, is_copyleft, is_permissive | license_id | none | spdx_id |
| package | strong entity | **package_id**, package_name, ecosystem, is_internal, source_repo_url, *cluster_id* | package_id | cluster_id → semantic_cluster(cluster_id), SET NULL | (package_name, ecosystem) |
| maintainer | strong entity | **maintainer_id**, handle, display_name, last_active_at | maintainer_id | none | handle |
| scan_run | strong entity | **scan_id**, source_tool, started_at, ended_at | scan_id | none | none besides PK |
| semantic_cluster | strong entity | **cluster_id**, cluster_label, representative_package_id, cohesion_score | cluster_id | none (representative_package_id has no FK) | none besides PK |
| vulnerability | strong entity | **vuln_id**, osv_id, summary, severity, cvss_score, published_at | vuln_id | none | osv_id |
| remediation_plan | strong entity | **plan_id**, *team_id*, created_at, status | plan_id | team_id → team(team_id), RESTRICT | none besides PK |
| deployment | weak entity (of service) | ***service_id***, **deploy_seq**, environment, deployed_at, is_active | (service_id, deploy_seq) | service_id → service(service_id), CASCADE | none besides PK |
| package_version | weak entity (of package) | ***package_id***, **version_string**, published_at, *license_id*, sha256 | (package_id, version_string) | package_id → package(package_id), CASCADE; license_id → license(license_id), SET NULL | none besides PK |
| remediation_action | weak entity (of remediation_plan) | ***plan_id***, **action_seq**, action_type, target_version, est_effort_hrs | (plan_id, action_seq) | plan_id → remediation_plan(plan_id), CASCADE | none besides PK |
| pr_review | weak entity (of service) | ***service_id***, **pr_number**, title, author, opened_at, merged_at, filter_stage_exit | (service_id, pr_number) | service_id → service(service_id), CASCADE | none besides PK |
| pr_risk_verdict | weak entity (of pr_review) | ***service_id***, ***pr_number***, **dep_name**, dep_ecosystem, dep_version, verdict, reason, cve_count_seen, abandonment_seen, siblings_seen, context_tokens, model_used, decided_at | (service_id, pr_number, dep_name) | (service_id, pr_number) → pr_review(service_id, pr_number), CASCADE | none besides PK |
| maintained_by | relationship (M:N) | ***package_id***, ***maintainer_id***, role, since_date | (package_id, maintainer_id) | package_id → package(package_id), CASCADE; maintainer_id → maintainer(maintainer_id), CASCADE | none besides PK |
| depends_on | recursive M:N relationship | ***dependent_package_id***, ***dependent_version***, ***dependency_package_id***, ***dependency_version***, scope, is_direct | (dependent_package_id, dependent_version, dependency_package_id, dependency_version) | (dependent_package_id, dependent_version) → package_version(package_id, version_string), CASCADE; (dependency_package_id, dependency_version) → package_version(package_id, version_string), CASCADE | none besides PK |
| resolves_to | relationship (M:N) | ***service_id***, ***deploy_seq***, ***package_id***, ***version_string***, depth, resolved_at | (service_id, deploy_seq, package_id, version_string) | (service_id, deploy_seq) → deployment(service_id, deploy_seq), CASCADE; (package_id, version_string) → package_version(package_id, version_string), CASCADE | none besides PK |
| affects | relationship (M:N) | ***vuln_id***, ***package_id***, ***version_string***, fixed_in | (vuln_id, package_id, version_string) | vuln_id → vulnerability(vuln_id), CASCADE; (package_id, version_string) → package_version(package_id, version_string), CASCADE | none besides PK |
| waived_for | relationship (M:N) | ***vuln_id***, ***service_id***, reason, approved_by, expires_on | (vuln_id, service_id) | vuln_id → vulnerability(vuln_id), CASCADE; service_id → service(service_id), CASCADE | none besides PK |
| resolves | relationship (M:N) | ***plan_id***, ***action_seq***, ***vuln_id*** | (plan_id, action_seq, vuln_id) | (plan_id, action_seq) → remediation_action(plan_id, action_seq), CASCADE; vuln_id → vulnerability(vuln_id), CASCADE | none besides PK |
| package_alias | multivalued attribute (package.alias) | ***package_id***, **alias** | (package_id, alias) | package_id → package(package_id), CASCADE | none besides PK |
| maintainer_email | multivalued attribute (maintainer.email) | ***maintainer_id***, **email** | (maintainer_id, email) | maintainer_id → maintainer(maintainer_id), CASCADE | none besides PK |
| observes | ternary relationship | ***service_id***, ***deploy_seq***, ***package_id***, ***version_string***, ***scan_id***, exec_count, first_seen, last_seen, is_live | (service_id, deploy_seq, package_id, version_string, scan_id) | (service_id, deploy_seq) → deployment(service_id, deploy_seq), CASCADE; (package_id, version_string) → package_version(package_id, version_string), CASCADE; scan_id → scan_run(scan_id), CASCADE | none besides PK |

## c. Relational schema notation

**Bold** = primary key, *italic* = foreign key.

1. TEAM(**team_id**, team_name, contact_email, contact_slack, created_at)
2. SERVICE(**service_id**, service_name, repo_url, criticality, *team_id*)
3. LICENSE(**license_id**, spdx_id, license_name, is_copyleft, is_permissive)
4. PACKAGE(**package_id**, package_name, ecosystem, is_internal, source_repo_url, *cluster_id*)
5. MAINTAINER(**maintainer_id**, handle, display_name, last_active_at)
6. SCAN_RUN(**scan_id**, source_tool, started_at, ended_at)
7. SEMANTIC_CLUSTER(**cluster_id**, cluster_label, representative_package_id, cohesion_score)
8. VULNERABILITY(**vuln_id**, osv_id, summary, severity, cvss_score, published_at)
9. REMEDIATION_PLAN(**plan_id**, *team_id*, created_at, status)
10. DEPLOYMENT(***service_id***, **deploy_seq**, environment, deployed_at, is_active)
11. PACKAGE_VERSION(***package_id***, **version_string**, published_at, *license_id*, sha256)
12. REMEDIATION_ACTION(***plan_id***, **action_seq**, action_type, target_version, est_effort_hrs)
13. PR_REVIEW(***service_id***, **pr_number**, title, author, opened_at, merged_at, filter_stage_exit)
14. PR_RISK_VERDICT(***service_id***, ***pr_number***, **dep_name**, dep_ecosystem, dep_version, verdict, reason, cve_count_seen, abandonment_seen, siblings_seen, context_tokens, model_used, decided_at)
15. MAINTAINED_BY(***package_id***, ***maintainer_id***, role, since_date)
16. DEPENDS_ON(***dependent_package_id***, ***dependent_version***, ***dependency_package_id***, ***dependency_version***, scope, is_direct)
17. RESOLVES_TO(***service_id***, ***deploy_seq***, ***package_id***, ***version_string***, depth, resolved_at)
18. AFFECTS(***vuln_id***, ***package_id***, ***version_string***, fixed_in)
19. WAIVED_FOR(***vuln_id***, ***service_id***, reason, approved_by, expires_on)
20. RESOLVES(***plan_id***, ***action_seq***, ***vuln_id***)
21. PACKAGE_ALIAS(***package_id***, **alias**)
22. MAINTAINER_EMAIL(***maintainer_id***, **email**)
23. OBSERVES(***service_id***, ***deploy_seq***, ***package_id***, ***version_string***, ***scan_id***, exec_count, first_seen, last_seen, is_live)

## d. Derived-attribute views

| View | What it computes | From |
|---|---|---|
| `v_package_abandonment` | Per package: maintainer_count, last_activity, days_idle, abandonment_score from 0 to 100 (higher is worse). Score = 50 if at most one maintainer, plus idle days (capped at 730) / 14.6. Unknown activity counts as 730 days. | package, maintained_by, maintainer |
| `v_service_exposure` | Per service: open_vulns, critical_vulns, avg_cvss. Counts only active PROD deployments, ignores vulnerabilities with an unexpired waiver, counts each vulnerability once. Services with none are not listed. | service, deployment, resolves_to, affects, vulnerability, waived_for |
| `v_cluster_redundancy` | Per cluster with more than one package: member_count and the package names (redundant alternatives). | semantic_cluster, package |

`observes.is_live` is also derived: a `STORED` generated column equal to `exec_count > 0`.

## e. Important CHECK constraints and indexes

| CHECK constraint | Table | Rule |
|---|---|---|
| chk_no_self_dep | depends_on | a version cannot depend on itself |
| chk_depth | resolves_to | depth >= 0 |
| chk_scan_window | scan_run | ended_at is NULL or >= started_at |
| chk_exec_count | observes | exec_count >= 0 |
| chk_cohesion | semantic_cluster | cohesion_score between 0 and 1 |
| chk_cvss | vulnerability | cvss_score between 0 and 10 |
| chk_pr_dates | pr_review | merged_at is NULL or >= opened_at |
| chk_abandon_seen | pr_risk_verdict | abandonment_seen between 0 and 100 |
| chk_cve_seen | pr_risk_verdict | cve_count_seen >= 0 |

| Index | On | Purpose |
|---|---|---|
| idx_depends_reverse | depends_on(dependency_package_id, dependency_version) | "who depends on me", used by blast radius |
| idx_rt_version | resolves_to(package_id, version_string) | which deployments ship a version |
| idx_affects_version | affects(package_id, version_string) | vulnerabilities of a version |
| idx_observes_live | observes(is_live, package_id, version_string) | find never-executed packages |
| idx_deployment_env_active | deployment(environment, is_active) | filter active production |
| idx_pr_stage | pr_review(filter_stage_exit, opened_at) | PR gate reporting |
| idx_verdict_dep | pr_risk_verdict(dep_name, dep_ecosystem, verdict) | history of one dependency |
| idx_verdict_outcome | pr_risk_verdict(verdict, decided_at) | verdicts over time |
| idx_service_team, idx_pv_license, idx_package_cluster, idx_plan_team | the FK column of each | joins on foreign keys |

## f. Appendix: product PostgreSQL schema (after migrations 001 to 021)

No migration drops or renames a table or column. Access column:
- **members**: RLS policy lets signed-in members read only their own team's rows.
- **any signed-in**: RLS policy lets any authenticated user read.
- **private**: RLS on, no policy. Only the API can read it.

The API connects as the table owner, bypasses RLS and does all writes.

### Catalogue

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| package | package_id | none | private |
| package_version | (package_id, version_string) | package_id → package (CASCADE); license_id → license (SET NULL); cluster_id → semantic_cluster (SET NULL) | private |
| package_alias | (package_id, alias) | package_id → package (CASCADE) | private |
| maintainer | maintainer_id | none | private |
| maintainer_email | (maintainer_id, email) | maintainer_id → maintainer (CASCADE) | private |
| maintained_by | (package_id, maintainer_id) | package_id → package (CASCADE); maintainer_id → maintainer (CASCADE) | private |
| license | license_id | none | any signed-in |
| semantic_cluster | cluster_id | none | private |

### Deployments and graph

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| deployment | (service_id, deploy_seq) | service_id → service (CASCADE) | members |
| resolves_to | (service_id, deploy_seq, package_id, version_string) | (service_id, deploy_seq) → deployment (CASCADE); (package_id, version_string) → package_version (CASCADE) | members |
| depends_on | (dep_package_id, dep_version_string, ref_package_id, ref_version_string) | (dep_package_id, dep_version_string) → package_version (CASCADE); (ref_package_id, ref_version_string) → package_version (CASCADE) | private |
| deployment_edge | (service_id, deploy_seq, dep_package_id, dep_version_string, ref_package_id, ref_version_string) | (service_id, deploy_seq) → deployment (CASCADE); (dep_package_id, dep_version_string) → package_version (CASCADE); (ref_package_id, ref_version_string) → package_version (CASCADE) | members |
| scan_run | scan_id | service_id → service (CASCADE) | members |
| observes | (service_id, deploy_seq, scan_id, package_id, version_string) | (service_id, deploy_seq) → deployment (CASCADE); scan_id → scan_run (CASCADE); (package_id, version_string) → package_version (CASCADE) | members |

### Vulnerabilities

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| vulnerability | vuln_id | none | private |
| affects | (package_id, version_string, vuln_id) | (package_id, version_string) → package_version (CASCADE); vuln_id → vulnerability (CASCADE) | private |
| waived_for | (vuln_id, service_id) | vuln_id → vulnerability (CASCADE); service_id → service (CASCADE) | members |

### Teams and auth

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| team | team_id | none | members |
| team_member | (team_id, user_id) | team_id → team (CASCADE) | members (own membership rows only) |
| team_invite | (team_id, email) | team_id → team (CASCADE) | private |
| service | service_id | team_id → team (CASCADE) | members |
| service_token | token_id | service_id → service (CASCADE) | private |

### Remediation

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| remediation_plan | plan_id | team_id → team (RESTRICT) | members |
| remediation_action | (plan_id, action_seq) | plan_id → remediation_plan (CASCADE) | members |
| resolves | (plan_id, action_seq, vuln_id) | (plan_id, action_seq) → remediation_action (CASCADE); vuln_id → vulnerability (CASCADE) | members |
| fix_pull_request | (service_id, package_id, to_version) | service_id → service (CASCADE); package_id → package (CASCADE) | private |

### PR gate

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| pr_review | (service_id, pr_number) | service_id → service (CASCADE) | members |
| pr_risk_verdict | (service_id, pr_number, dep_name) | (service_id, pr_number) → pr_review (CASCADE) | members |
| pr_gate_delivery | delivery_id | none | private |

### Alerts

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| alert_issue | alert_id | service_id → service (SET NULL); vuln_id → vulnerability (CASCADE) | private |
| alert_skip | repo | none | private |

### Jobs and system

| Table | PK | Foreign keys (ON DELETE) | Access |
|---|---|---|---|
| service_import | (service_id, sha) | service_id → service (CASCADE) | private |
| risk_snapshot | (team_id, day) | team_id → team (CASCADE) | private |
| job_run | job | none | private |

Access totals: 14 members, 1 any signed-in (license), 19 private.

### Course relation → product table

All 23 course relations exist as product tables with the same names. The differences (from `er-diagram/README.md`):

| Area | Course / MySQL | Product / PostgreSQL |
|---|---|---|
| Package clustering | package.cluster_id | package_version.cluster_id |
| Scan ownership | scan_run is independent | scan_run.service_id ties a scan to a service |
| PR verdict | RISK / WARN / APPROVE with reason and observed risk values | PASS / ADVISORY / BLOCK with stage reached |
| Remediation action | action_type, target_version, est_effort_hrs | description, status |
| Dependency edge | dependent_* / dependency_* columns, scope, is_direct | dep_* / ref_* columns; is_direct is on resolves_to |
| Naming | team_name, service_name, package_name, cluster_label, handle | name, label, username, plus fields such as team.slug |

11 product tables have no course relation: team_member, team_invite, service_token, service_import, deployment_edge, pr_gate_delivery, alert_issue, alert_skip, risk_snapshot, job_run, fix_pull_request.

## Verified table counts

- Course schema (`er-diagram/schema.sql`): **23 tables**, 26 foreign keys, 3 views.
- Product schema (migrations 001 to 021): **34 tables** (23 + 11).
