# DephGraph: likely questions and model answers

Use this to prepare for questions from the DBMS teachers. Each answer is short on purpose: say it in your own words, then point to the file if they want proof. Full explanations are in [PROJECT-EXPLAINED.md](PROJECT-EXPLAINED.md); every relation and key is listed in [RELATIONS.md](RELATIONS.md); the slide diagram is [er-simplified.png](er-simplified.png).

Two schemas appear in the answers. The **course schema** is MySQL 8.4, `er-diagram/schema.sql` (23 tables). The **product schema** is PostgreSQL, `apps/api/migrations/001` to `021` (the same 23 core tables plus 11 operational ones, 34 in total). Say which one you mean.

## Contents

- [A. ER and conceptual design](#a-er-and-conceptual-design) (Q1 to Q13)
- [B. Relational mapping and keys](#b-relational-mapping-and-keys) (Q14 to Q25)
- [C. Normalization](#c-normalization) (Q26 to Q36)
- [D. SQL and transactions](#d-sql-and-transactions) (Q37 to Q57)
- [E. Relational algebra](#e-relational-algebra) (Q58 to Q64)
- [F. Polyglot persistence and NoSQL](#f-polyglot-persistence-and-nosql) (Q65 to Q74)
- [G. Application and architecture](#g-application-and-architecture) (Q75 to Q84)
- [H. Algorithms](#h-algorithms) (Q85 to Q95)
- [I. Security and multi-tenancy](#i-security-and-multi-tenancy) (Q96 to Q104)
- [J. Testing, deployment, scalability and performance](#j-testing-deployment-scalability-and-performance) (Q105 to Q112)
- [K. Tricky questions](#k-tricky-questions) (Q113 to Q120)

---

## A. ER and conceptual design

**Q1. Why is DEPLOYMENT a weak entity instead of a strong one with its own id?**
A deployment number only means something inside its service: "deployment 3" of payments-svc and "deployment 3" of auth-svc are different things. So its key is the owner's key plus the partial key, `(service_id, deploy_seq)`, and it cannot exist without the service. In the table this becomes a composite primary key and a foreign key with `ON DELETE CASCADE`. The same reasoning makes PACKAGE_VERSION, REMEDIATION_ACTION, PR_REVIEW and PR_RISK_VERDICT weak.

**Q2. PR_RISK_VERDICT is weak, and its owner PR_REVIEW is also weak. How does that work, and what is its key?**
A weak entity's key is its owner's full key plus its partial key. PR_REVIEW's key is `(service_id, pr_number)`, so PR_RISK_VERDICT's key is `(service_id, pr_number, dep_name)`, with a composite foreign key to PR_REVIEW. During mapping, PR_REVIEW must be mapped first so it can pass on its two-column key (`relational-model/README.md`, step 2). Verdicts are a separate entity because one PR can add several dependencies, each with its own verdict; putting them in PR_REVIEW would need a repeating group, which breaks 1NF.

**Q3. Why is OBSERVES a ternary relationship and not three binary ones?**
One row says "package version X executed N times in deployment D during scan window S". The count belongs to the combination of all three. If you split it into DEPLOYMENT-VERSION, VERSION-SCAN and DEPLOYMENT-SCAN, you can no longer tell which window produced which count, so "zero executions in this window for this deployment" cannot be answered, and that is exactly what the prune feature needs. Its key is all five columns of the three participants: `(service_id, deploy_seq, scan_id, package_id, version_string)`.

**Q4. How did you check that the ternary cannot be decomposed?**
A ternary relationship can be replaced by binaries only if joining the binary projections gives back exactly the original rows, and only if it has no attribute of its own. OBSERVES has `exec_count`, which depends on all three keys together, so no binary projection can hold it. Even without the attribute, joining "D used V", "V seen in S" and "D observed in S" would create rows for versions that were never observed in that deployment in that window.

**Q5. What is the cardinality of the recursive DEPENDS_ON relationship, and how do you tell the two ends apart?**
It is M:N on PACKAGE_VERSION: one version needs many versions, and one version is needed by many. The two ends are told apart by role names: the dependent (the version that needs something) and the dependency (the version it needs). In the course table the columns are `dependent_package_id, dependent_version, dependency_package_id, dependency_version`; in the product they are `dep_*` and `ref_*`. Participation is partial on both roles, because a leaf package needs nothing and a top-level package is needed by nothing.

**Q6. Where did you use total and partial participation, and how is each enforced?**
Total: every SERVICE must be owned by a TEAM (OWNS), and every REMEDIATION_PLAN must be raised by a TEAM (RAISED_BY), so those foreign keys are `NOT NULL`. Weak entities are always total in their identifying relationship, enforced by the foreign key being part of the primary key. Partial: GROUPED_INTO (HDBSCAN leaves some packages as noise) and LICENSED_UNDER (licence data is often missing), so `cluster_id` and `license_id` are the only two nullable foreign keys, with `ON DELETE SET NULL`.

**Q7. Which attributes are multivalued, and how did you map them?**
PACKAGE.alias (for example `log4j2` and `org.apache.logging.log4j:log4j-core`) and MAINTAINER.email. Each became its own relation, PACKAGE_ALIAS(package_id, alias) and MAINTAINER_EMAIL(maintainer_id, email), with both columns in the primary key (mapping step 6). Keeping a list in one cell, such as `"log4j2, log4j-core"`, would break first normal form.

**Q8. Which attributes are derived, and why don't you store them?**
Six: SERVICE.exposure_score, PACKAGE.abandonment_score, PACKAGE_VERSION.age, SEMANTIC_CLUSTER.member_count, PR_RISK_VERDICT.context_tokens and OBSERVES.is_live. A stored derived value depends on other rows, which no normal form protects, so it goes stale: age changes every day, member_count changes whenever a package moves cluster. They are computed by views (`v_package_abandonment`, `v_service_exposure`, `v_cluster_redundancy`) and, for `is_live`, by a generated column `AS (exec_count > 0) STORED` in MySQL.

**Q9. Why is the licence on PACKAGE_VERSION and not on PACKAGE?**
Projects change licence between releases, so the licence is a fact about a version. We checked the functional dependency `package_id → license_id` and rejected it for that reason (`normalization/README.md`, "Dependencies we checked and rejected"). Attaching it to PACKAGE would give one package one licence and silently be wrong for older or newer releases.

**Q10. Why does `pr_risk_verdict.dep_name` have no foreign key to PACKAGE?**
A pull request can add a package DephGraph has never seen. A foreign key would reject the verdict for exactly the new dependencies the gate most needs to judge. The link is made later, when the next import adds the package (`er-diagram/schema.sql`, comment on `pr_risk_verdict`). This is a deliberate trade of referential integrity for a real requirement.

**Q11. How did you handle the composite attribute?**
TEAM.contact is composite: an email and a Slack channel. In mapping step 1 a composite attribute is replaced by its simple parts, so TEAM got `contact_email` and `contact_slack`. There is no separate table, because each team has exactly one contact.

**Q12. Why is SEMANTIC_CLUSTER an entity and not just a label column on PACKAGE?**
A cluster has its own attributes: a label, a representative package and a cohesion score in the course schema, and a label, centroid, member count and keywords in the product. Many packages share one cluster, so a label column would repeat those facts on every package and create update anomalies. As an entity it is a clean N:1 relationship (GROUPED_INTO) with partial participation for noise packages.

**Q13. Did you use specialisation or generalisation?**
No. Mapping step 8 does not apply because the model has no superclass and subclass hierarchy (`relational-model/README.md`). We considered nothing that needed one: for example, internal and external packages differ only by a boolean `is_internal`, not by different attributes.

---

## B. Relational mapping and keys

**Q14. Summarise the 7-step mapping and the count.**
Step 1, strong entities: 9 relations. Step 2, weak entities with owner key plus partial key: 5. Step 3, 1:1 relationships: none. Step 4, regular 1:N: no new relation, 4 foreign keys on the N side. Step 5, M:N including recursive DEPENDS_ON: 6 junction relations. Step 6, multivalued attributes: 2. Step 7, the ternary OBSERVES: 1. Total 9 + 5 + 6 + 2 + 1 = 23 relations with 26 foreign keys.

**Q15. What is the primary key of RESOLVES_TO, and why four columns?**
`(service_id, deploy_seq, package_id, version_string)`. It is an M:N between two weak entities, so it carries the whole composite key of each: `(service_id, deploy_seq)` from DEPLOYMENT and `(package_id, version_string)` from PACKAGE_VERSION. The version must be in the key because one npm deployment can resolve two versions of the same package, each at its own depth.

**Q16. Why does the DEPENDS_ON key have four columns and not five with `scope`?**
One dependency edge has one scope (runtime, dev, optional or peer), so `scope` is a non-key attribute that depends on the full edge. The first draft of `schema.sql` had a 5-column key; it was corrected to 4 in phase 4 to match the relational model and the normalization proof (`sql/README.md`, "DDL fixes"). With `scope` in the key, the same edge could be stored twice with two scopes, which is meaningless.

**Q17. Give an example of a composite foreign key.**
`affects (package_id, version_string)` references `package_version (package_id, version_string)`. Both columns together identify a version; `package_id` alone cannot, which is why AFFECTS carries the full version key (`docs/COURSEWORK.md`, viva checkpoints). Another one: `pr_risk_verdict (service_id, pr_number)` references `pr_review`.

**Q18. Which ON DELETE actions did you use, and why?**
CASCADE for weak entities and relationship tables, because they have no meaning without their owner. SET NULL for the partial relationships, `package_version.license_id` and the cluster link, because the row is still valid without the link. RESTRICT for `remediation_plan.team_id` (both schemas) and `service.team_id` (course schema), so a team that still owns plans or services cannot disappear silently (`relational-algebra/README.md`, section 1.4).

**Q19. What happens when you delete a service?**
In the course demo D2, deleting service 10 cascades to 11 rows: 2 deployments, then their 3 RESOLVES_TO and 2 OBSERVES rows, 1 PR_REVIEW and its 2 PR_RISK_VERDICT rows, and 1 WAIVED_FOR row (`sql/constraint_demos.sql`, output in `sql/README.md`). The cascade follows the chain of weak entities. Deleting team 1, by contrast, is rejected with error 1451 because of RESTRICT.

**Q20. Why surrogate keys?**
Strong entities use a generated key (`AUTO_INCREMENT`, `BIGSERIAL`). Foreign keys stay short: a package id is repeated in every version, edge, resolution, observation and advisory row, and a 255-character name there would grow every table and index. Natural identifiers can change or be ambiguous, and updating a referenced key is rejected (demo U2). We still keep the natural identifiers as UNIQUE candidate keys, for example `osv_id`, `spdx_id` and `(ecosystem, name)`.

**Q21. If `vuln_id` is the key, why is `osv_id` also UNIQUE?**
`osv_id` is the real-world identifier and a second candidate key. The UNIQUE constraint stops the same advisory being inserted twice under two surrogate ids. The product relies on it: advisories are upserted with `ON CONFLICT (osv_id) DO UPDATE` (`services/osv_fetcher.py`). In normalization it also explains why VULNERABILITY is in BCNF: `osv_id → vuln_id` has a key on the left.

**Q22. Why was the update of `version_string` rejected in demo U2?**
`(100, '2.14.1')` is referenced by RESOLVES_TO, DEPENDS_ON, AFFECTS and OBSERVES, and no `ON UPDATE CASCADE` is defined, so MySQL refuses with error 1451. This is intended: a version string is the identity of a released version and should never change. A new version is a new row.

**Q23. Why are there two schemas, and how do they map?**
The synopsis and course phases use MySQL 8.0/8.4, and all syllabus demos run on `er-diagram/schema.sql`. On 22 November 2026 the team decided PostgreSQL is the system of record for the product, mainly for row-level security, transactional DDL, advisory locks and Supabase's free tier with Auth. Both implement the same logical design: the same 23 core tables and nearly the same keys. The documented differences are, for example, the cluster link on `package_version` instead of `package`, `scan_run.service_id`, and PASS/ADVISORY/BLOCK instead of RISK/WARN/APPROVE (`er-diagram/README.md`, mapping table).

**Q24. In the product, `service.team_id` is ON DELETE CASCADE, but in the course it is RESTRICT. Isn't that inconsistent?**
It is a deliberate physical difference. In the product, deleting a team is an administrative action that should remove its services and everything under them. The course schema shows RESTRICT as the conservative textbook choice. In both schemas `remediation_plan.team_id` stays RESTRICT, so a team with saved plans still cannot be deleted by accident.

**Q25. How many foreign keys are there, and how many are nullable?**
26 in the course schema, all listed in `relational-model/README.md`. Only two are nullable, `package.cluster_id` and `package_version.license_id`, both because of partial participation. Every other foreign key is `NOT NULL`, most of them part of a composite primary key.

---

## C. Normalization

**Q26. Which functional dependencies did you identify? Give examples.**
From the flat scan report: `service_id → service_name, team_id, team_name`; `team_id → team_name`; `package_id → package_name`; `package_id, version_string → license_id`; `license_id → spdx_id, is_copyleft`; `spdx_id → license_id`; `vuln_id → osv_id, cvss_score`; `osv_id → vuln_id`; and `package_id, version_string, vuln_id → fixed_in`. Some were deliberately redundant, as real requirement lists are, so the minimal cover step has something to remove (`normalization/README.md`, A.2).

**Q27. Show how you computed the minimal cover.**
Step 1: split every right side into single attributes. Step 2: remove extraneous left attributes; in `package_id, version_string → package_name`, the closure `{package_id}⁺` already contains `package_name`, so `version_string` is extraneous. Step 3: remove redundant FDs; `service_id → team_name` is implied by `service_id → team_id` and `team_id → team_name`, so it goes. The result has 12 FDs, and F ≡ G is shown by checking each set lies in the closure of the other.

**Q28. How did you find the candidate keys?**
Attributes that never appear on any right side must be in every key: `service_id`, `package_id`, `version_string`. Their closure does not reach `vuln_id` or `osv_id`, so one of them must be added. `{service_id, package_id, version_string, vuln_id}⁺` gives all 14 attributes and no proper subset does, so it is a candidate key. Replacing `vuln_id` by `osv_id` gives the second key, because `osv_id → vuln_id`.

**Q29. What is the difference between 3NF and BCNF? Do they differ anywhere in your schema?**
3NF allows a non-trivial `X → A` if X is a superkey or A is prime; BCNF requires X to be a superkey always. They differ only when a non-key determinant points at a prime attribute. In our relations every extra determinant is itself a candidate key: in LICENSE, `spdx_id → license_id` and `spdx_id` is unique; in VULNERABILITY, `osv_id → vuln_id` and `osv_id` is unique. So nothing is in 3NF but not BCNF, and all 23 relations are in BCNF.

**Q30. Prove that AFFECTS is in BCNF.**
AFFECTS(package_id, version_string, vuln_id, fixed_in) has one non-trivial FD: `package_id, version_string, vuln_id → fixed_in`. Its left side is the key. We checked the smaller FD `package_id, vuln_id → fixed_in` and rejected it: Log4Shell was fixed in 2.15.0 on the main line but back-ported to 2.12.2 and 2.3.1, so the fix depends on the version too. With the only determinant being the key, AFFECTS is in BCNF.

**Q31. How did you show the decomposition is lossless?**
For each binary split, the shared attributes must be a key of one side. For example, splitting SERVICE and TEAM shares `team_id`, which is TEAM's key. Every split was checked this way in a table (`normalization/README.md`, A.9). One step, dropping `vuln_id` from the service-usage relation, is lossless because of the multivalued dependency `package_id, version_string ↠ vuln_id`: a version's vulnerabilities do not depend on which service uses it.

**Q32. Is the decomposition dependency preserving?**
Yes. Every FD of the minimal cover lies entirely inside one final relation: G1 and G2 in SERVICE, G3 in TEAM, G4 in PACKAGE, G5 in PACKAGE_VERSION, G6 to G8 in LICENSE, G9 to G11 in VULNERABILITY, G12 in AFFECTS. So each can be enforced without a join. BCNF does not always allow lossless join and dependency preservation together; here it does.

**Q33. What do you mean by "both methods" of normalization?**
We verified the design two independent ways. Top-down: we took the 23 relations produced by the ER mapping and checked each one is in BCNF (Part B). Bottom-up: we started from one flat scan-report table and decomposed it through 1NF, 2NF, 3NF and BCNF (Part A). Both arrived at the same relations, which is our evidence that the ER design is correct.

**Q34. Did you denormalize anything?**
In the course schema the main one is RESOLVES_TO: it stores the transitive closure that could in principle be derived from DEPENDS_ON, because relational algebra cannot compute unbounded closure and a lockfile is the real source of what a deployment resolved. In the product, a few more, each deliberate: `semantic_cluster.member_count` and centroid are written only by the clustering job in one transaction; `remediation_plan.coverage_pct` is a snapshot when the plan was saved; and `risk_snapshot` stores history that cannot be derived later. Each table is still in BCNF by its own FDs; the redundancy is across tables and owned by one writer.

**Q35. Why store `severity` if you also store `cvss_score`? Isn't that a transitive dependency?**
We checked `cvss_score → severity` and rejected it. Severity is copied from the advisory database, may not match the score band, and the score may be missing or from another CVSS version. So severity is an independent fact, and `vuln_id → severity` is direct. In the product, when a CVSS vector exists, severity is computed from the score bands; when it does not, the GitHub label is used and the score is NULL, which is exactly why both columns are needed.

**Q36. Is 4NF relevant to your design?**
Yes, in one place, and we say so openly. In the flat table, a version's vulnerabilities are independent of which service uses it: the multivalued dependency `package_id, version_string ↠ vuln_id`. Separating service usage (RESOLVES_TO) from vulnerabilities (AFFECTS) removes it, which also fixes the insertion anomaly where a version with no vulnerability could not be stored. Multivalued dependencies are one step past the syllabus, and the normalization document marks that.

---

## D. SQL and transactions

**Q37. Show the blast-radius query. How does the recursion stop?**
A recursive CTE starts from the affected version (the anchor) and repeatedly adds versions that depend on what is already reached, by joining `depends_on` on the dependency columns. It stops when a step adds no new rows. We also add a depth guard (`WHERE r.depth < 15` in the course query, `depth < 10` in the product view) and, in PostgreSQL, `UNION` instead of `UNION ALL`, so rows already seen are not added again. The course versions are in `er-diagram/schema.sql` (Q1) and `sql/complex_queries.sql` (C23).

**Q38. Why did you change UNION ALL to UNION in the recursive view?**
With `UNION ALL`, a diamond-shaped graph (A needs B and C, both need D) produces D once per path, and the rows multiply. Migration 006 switched to `UNION`, which removes duplicates at each step. Migration 008 then grouped by version with `MIN(depth)`, because the same version reached at different depths still gave several rows. The course data includes such a diamond, `express → body-parser → qs` and `express → qs`.

**Q39. Explain division with double NOT EXISTS.**
The question "which maintainers maintain every logging package" becomes "maintainers for whom there is no logging package they do not maintain". The outer `NOT EXISTS` looks for a logging package; the inner `NOT EXISTS` checks that the maintainer does not maintain it. If no such package exists, the maintainer qualifies. We also wrote it as `GROUP BY ... HAVING COUNT(DISTINCT package_id) = (number of logging packages)`; both gave ∅, and {mdev} after adding one row inside a rolled-back transaction (`sql/queries.sql`, Q6).

**Q40. What is the NOT IN pitfall?**
`x NOT IN (subquery)` means `x <> v1 AND x <> v2 AND ...`. If any v is NULL, that part is UNKNOWN, so the whole condition is never TRUE and the query returns nothing. Our C6a returned 0 rows because one cluster's representative package is NULL; adding `IS NOT NULL` or using `NOT EXISTS` returned the correct 19 rows. `>= ALL` has the same problem (C11a).

**Q41. Which views did you create, and what is WITH CHECK OPTION?**
Three views implement derived attributes: `v_package_abandonment`, `v_service_exposure` and `v_cluster_redundancy`; the product has five, including `v_blast_radius` and `v_prunable`. In C22 we made an updatable view `v_prod_deployment` (one table, no aggregates) with `WITH CHECK OPTION`. Inserting a PROD row through it was accepted; inserting a DEV row was rejected with error 1369, because the view could not show that row.

**Q42. Which indexes did you create, and why each?**
Every index answers a known access path. The reverse edge index `(dependency_package_id, dependency_version)` serves "who depends on me", the hot query for blast radius. `resolves_to (package_id, version_string)` finds which deployments use a version, and `affects (package_id, version_string)` (course) or `affects (vuln_id)` (product) joins advisories to versions. PostgreSQL does not index foreign keys automatically, so migration 003 adds them; migration 008 dropped three that duplicated a primary-key prefix and added five missing ones that cascades needed.

**Q43. Give an example of a partial index and why it helps.**
`CREATE INDEX idx_observes_live ON observes(service_id, deploy_seq) WHERE is_live = TRUE` in migration 003. Only live rows are indexed, so the index is small and serves exactly the prune check "is there a live observation". Another one is `idx_pr_gate_delivery_due ... WHERE status IN ('pending','processing')`, so the retry sweeper never scans finished deliveries. MySQL has no partial indexes; that is one reason we chose PostgreSQL for the product.

**Q44. Did you use triggers?**
No, in neither schema. Derived values are computed by views at read time, integrity is enforced by keys and CHECK constraints, and every write goes through the API, which does related writes in one transaction. Triggers would hide logic from the code that is reviewed and tested, and they would make the one-way MongoDB-to-PostgreSQL projection harder to reason about.

**Q45. What exactly is inside one transaction in the product?**
For an import: the advisory lock on the service, a re-check that the service still exists, upserts of packages, versions, licences, metadata, vulnerabilities and affects, then the new deployment, its `resolves_to` rows, its `deployment_edge` rows or the closure, and a `scan_run`. It is one `async with session.begin():` block in `routers/ingest.py`; any exception rolls everything back. The OSV and deps.dev calls happen before it opens, so no lock is held during network calls.

**Q46. What did your isolation-level demos show?**
In `scripts/tx_two_sessions.sh` on MySQL 8.4: under READ UNCOMMITTED a reader saw an uncommitted "MEDIUM 5.0" that was later rolled back (dirty read). Under READ COMMITTED a reader saw `fixed_in` change from 2.15.0 to 2.17.1 and a row count go from 1 to 2 inside one transaction (non-repeatable read and phantom). Under REPEATABLE READ the same reads gave the same answers, because InnoDB keeps the first snapshot. A locking read (`FOR SHARE`) inside REPEATABLE READ still saw the newest committed value.

**Q47. Explain your deadlock demo.**
Session A (an OSV sync) updated the AFFECTS row, then wanted the VULNERABILITY row. Session B (a planner) locked the VULNERABILITY row with `FOR UPDATE`, then wanted the AFFECTS row. Each waited for the other, a cycle in the wait-for graph. InnoDB detected it at once and rolled back B, the transaction with fewer changes, with ERROR 1213 (SQLSTATE 40001); A continued, and B's retry then committed. Prevention: lock in one global order, keep transactions short, or take one coarse lock first, which the product does with an advisory lock per service.

**Q48. What is a lost update, and how does FOR UPDATE prevent it?**
Two sessions each read an estimate of 4.0 hours and wrote back read + 2; the result was 6.0, not 8.0, so one update was lost, and MySQL's REPEATABLE READ did not stop it. With `SELECT ... FOR UPDATE`, the first reader takes an exclusive lock, the second reader waits until the first commits, then reads 6.0 and writes 8.0. A single statement `UPDATE ... SET est = est + 2` is also safe, because the read and write happen under one row lock (`transactions/README.md`, 7.4).

**Q49. What is an advisory lock, and why use it instead of row locks?**
An advisory lock is a lock on a number the application chooses, managed by PostgreSQL. Every write transaction for a service first runs `SELECT pg_advisory_xact_lock(service_id)`, which is released automatically at commit or rollback. Two imports of the same service then queue up instead of interleaving, so they cannot compute the same `deploy_seq` or mix their rows. It locks no row of `service`, so readers are not blocked, and it covers rows that do not exist yet, which row locks cannot do.

**Q50. Does MySQL roll back the whole transaction when one statement fails?**
No. In our ingest demo the third INSERT failed on a foreign key; MySQL undid only that statement, and the deployment row and the first two RESOLVES_TO rows stayed inside the open transaction until the client sent ROLLBACK. PostgreSQL is stricter: after an error it refuses every further statement until ROLLBACK. In the application, SQLAlchemy's `session.begin()` block rolls back automatically on any exception.

**Q51. Where would you use a SAVEPOINT?**
Our demo (c) stores a deployment and its direct dependencies, sets `SAVEPOINT direct_deps_done`, then tries the transitive ones. When a bad version fails, `ROLLBACK TO SAVEPOINT` undoes only the transitive part, keeps the deployment and direct rows, and the job retries and commits. It is useful when a long transaction has a step that may fail and can be retried without starting over.

**Q52. Which isolation level does the product use?**
The API does not set one, so PostgreSQL's default, READ COMMITTED, applies. Correctness does not depend on a stronger level: writers for one service are serialised by the advisory lock, the retry sweeper uses `FOR UPDATE SKIP LOCKED`, admin checks use `FOR SHARE`, and critical facts are re-checked inside the write transaction, for example a rescan answers 409 if a new deployment appeared meanwhile.

**Q53. Explain conflict serializability with a precedence graph.**
Two operations conflict if they are in different transactions, touch the same item, and at least one is a write. Draw an edge Ti → Tj when an operation of Ti comes before a conflicting one of Tj. A schedule is conflict serializable exactly when the graph has no cycle. Our S3 (`r1(X) w1(X) r2(Y) r2(X) c2 r1(Y) w1(Y) c1`) has T1 → T2 on X and T2 → T1 on Y, a cycle, so it is not serializable: the planner read the new `fixed_in` with the old CVSS.

**Q54. What is two-phase locking, and which variant does InnoDB use?**
2PL means every transaction takes all its locks before releasing any: a growing phase, then a shrinking phase. It guarantees conflict serializability, because lock points give a serial order. Strict 2PL also holds exclusive locks until commit, preventing dirty reads and cascading aborts; rigorous 2PL holds all locks until commit. InnoDB holds every row lock until COMMIT or ROLLBACK, so it is rigorous 2PL for the rows it locks, combined with MVCC snapshots for plain SELECTs.

**Q55. How do you find each service's latest production deployment in SQL?**
In PostgreSQL: `SELECT DISTINCT ON (service_id) service_id, deploy_seq FROM deployment WHERE environment = 'production' ORDER BY service_id, deploy_seq DESC`. This fragment is defined once as `LATEST` in `services/queries.py` and used by every analysis query, so all screens agree. Older deployments stay as history and do not inflate counts.

**Q56. How is "not seen running" written in SQL?**
In the course schema it is a set difference: resolved versions `EXCEPT` versions with `exec_count > 0`, or the same with `NOT EXISTS`. In the product, `PRUNABLE_SQL` joins the latest deployment's `resolves_to` to `observes`, groups by version, and keeps `HAVING NOT bool_or(o.is_live)`. Because it is an inner join, a version that was never observed at all is not listed; that avoids calling every package of a never-scanned deployment prunable, a bug fixed in migration 008.

**Q57. Did you check the stored closure against the graph?**
Yes. Query C24 walks `depends_on` downwards from auth-svc's direct dependencies with a recursive CTE, takes the minimum level per version, and compares it with the depth stored in RESOLVES_TO. All seven versions matched (`sql/README.md`, C24). That shows the materialised closure is consistent with the edges.

---

## E. Relational algebra

**Q58. Write the blast-radius query Q1 in relational algebra.**
`V ← π_vuln_id(σ_osv_id='GHSA-jfh8-c2jp-5v3q'(VULNERABILITY))`, then `AV ← π_package_id,version_string(AFFECTS ⋈ V)`, then `PROD ← σ_environment='PROD' ∧ is_active=TRUE(DEPLOYMENT)`, then `S ← π_service_id(PROD ⋈ RESOLVES_TO ⋈ AV)`, and finally `π_service_name(SERVICE ⋈ S)`. On the sample data the answer is {payments-svc}. Natural joins work because every foreign key kept the name of the key it references.

**Q59. Why can't relational algebra compute the blast radius through DEPENDS_ON directly?**
Basic relational algebra has no transitive-closure operator. Following one more level of dependencies needs one more join, and a chain can be any length, so no fixed expression covers every depth. That is why the design stores the resolved closure in RESOLVES_TO, and why SQL uses a recursive CTE, added in SQL:1999. The relational-algebra document shows LEVEL0, LEVEL1, LEVEL2 to make the point.

**Q60. Express division with the basic operators.**
`R ÷ S = π_A(R) − π_A((π_A(R) × S) − R)`. In words: take every candidate, pair it with every required item, remove the pairs that really exist, and what is left are the missing pairs; candidates with a missing pair are removed. For Q6 this gives ∅ on the sample data, and {mdev} once mdev also maintains logback-classic.

**Q61. Write the prune query Q2.**
`RES ← π_service_id,deploy_seq,package_id,version_string(RESOLVES_TO)`, `LIVE ← π_same(σ_exec_count>0(OBSERVES))`, `DEAD ← RES − LIVE`, then join with PACKAGE for names. The two relations are union compatible because they have the same attributes with the same domains. On the sample data it returns spring-boot-starter-log4j2 and logback-classic.

**Q62. Is the aggregation in Q3 part of basic relational algebra?**
No. Counting needs the aggregate function operator ℱ (γ in some books), an extension to basic relational algebra. Q3 groups by package version and counts services and vulnerabilities. It is one round of greedy set cover: pick the top row, remove what it covers, repeat; the loop itself runs in the application.

**Q63. In Q5, why the condition `package_id < package_id2`?**
Q5 joins the service-package-cluster relation with a renamed copy of itself on the same service and cluster. Without a condition, every package pairs with itself, and each real pair appears twice as (a, b) and (b, a). `<` keeps only pairs of different packages and lists each pair once. On the sample data it finds log4j-core and logback-classic, both logging, in payments-svc.

**Q64. What does union compatible mean, and where did you need it?**
Two relations are union compatible when they have the same number of attributes and the corresponding attributes have the same domains. Q7 needs it for ∩ and −: AFF and WAIVED are both (vuln_id, service_id), giving waived exposure {(901, 10)} and open exposure {(900, 10)}. Q7c needs it for ∪ of two package-id sets.

---

## F. Polyglot persistence and NoSQL

**Q65. Why three databases?**
Each holds the data it suits. PostgreSQL is the system of record: related facts with keys, constraints, transactions and row-level security. MongoDB holds raw input as received (manifests, OSV advisories, runtime batches, LLM replies) and derived vectors, whose shape varies or which are read whole. Redis holds disposable things that must be fast and shared across serverless instances: cache entries, rate-limit counters and locks. Nothing in MongoDB or Redis is authoritative.

**Q66. Why not store raw documents in PostgreSQL JSONB?**
JSONB would work technically. We chose a document store because upstream payloads change shape without notice, they are written once and read whole, and TTL indexes expire runtime batches after 90 days and LLM logs after 30 days with no cleanup job. It also keeps bulky raw text out of the system of record. The cost is no foreign keys and no shared transaction, which is why MongoDB is never authoritative.

**Q67. What is in each MongoDB collection?**
`raw_manifests`: one uploaded file with its status, unique per (service_id, sha256). `osv_advisories`: one advisory's verbatim JSON, unique per osv_id. `package_embeddings`: one package's 384-number vector, 2-D position and cluster. `runtime_samples`: one collector batch, TTL 90 days. `review_responses`: one LLM prompt and reply, TTL 30 days. Indexes are created at every cold start by `ensure_indexes()` in `models/mongo.py`.

**Q68. What is the one-way flow, and why does it matter?**
PostgreSQL rows are only ever derived from MongoDB documents, never the reverse. An import first stores the raw file in MongoDB, then parses it, stores raw advisories, and projects into PostgreSQL in one transaction. Because the raw input is kept, `POST /ingest/replay/{id}` can rebuild a deployment from MongoDB at any time, for example after a parser fix.

**Q69. What happens if MongoDB is down during an import?**
The request fails with 503 and PostgreSQL is not touched, because the projection may only come from what the raw layer holds. Other paths are deliberately softer: a rescan and the daily OSV sync log the failure and still refresh PostgreSQL, and a runtime batch is projected with `raw_stored: false`.

**Q70. Is there a distributed transaction across MongoDB and PostgreSQL?**
No. Upstream calls happen before the PostgreSQL transaction, and MongoDB writes happen before or after it. The design makes this safe instead: MongoDB is written first and PostgreSQL is derived from it, so a failure leaves at worst a raw document marked `failed`, which can be replayed. The clustering job writes PostgreSQL first and MongoDB second; if the second step fails, the next run heals it, and the code says so in a `shortcut:` comment.

**Q71. How do you invalidate the Redis cache?**
With generation counters, one per team and one for the shared catalogue. Every cache key embeds the current generations of the caller's teams and the catalogue. After a write commits, the API increments the affected counter, so old keys are never read again and expire after 120 seconds. Generations are read before the value is computed, so a reader racing a write stores under the old generation and can never bring back stale data, which simple key deletion cannot guarantee.

**Q72. What about replication and the CAP theorem?**
In production, Atlas M0 is a managed replica set and Upstash manages Redis replication; our code does not configure it. Under a partition a default MongoDB replica set favours consistency: the minority side cannot elect a primary and refuses writes. Redis is used the other way: if it is unreachable, the API logs and reads PostgreSQL directly, so the dashboard stays available. PostgreSQL stays the single source of truth in both cases (`docs/COURSEWORK.md`, phase 6, section 8).

**Q73. How do TTL indexes work, and where do you use them?**
A TTL index on a date field makes MongoDB delete each document a fixed time after that date, in the background. `runtime_samples` expires 90 days after `captured_at`, and `review_responses` 30 days after `responded_at`. PostgreSQL keeps what matters long term: the aggregated `observes` rows and the authoritative verdict in `pr_risk_verdict`.

**Q74. If the data grew, how would you shard MongoDB?**
`raw_manifests` by hashed `service_id`, because access is per service and the unique index `(service_id, sha256)` must contain the shard key; the risk is one huge service becoming a hot shard. `osv_advisories` by `osv_id`, looked up by exact id. `package_embeddings` by `package_id`, although the clustering job reads everything, so it would scatter across shards. The current volume does not need sharding (`docs/COURSEWORK.md`, section 9).

---

## G. Application and architecture

**Q75. Walk me through what happens when a developer pushes to main.**
GitHub sends a signed webhook to the Next.js route, which checks the HMAC signature, answers 202 and forwards it to FastAPI. FastAPI checks the signature again and stores the delivery in `pr_gate_delivery`, so a redelivery is a no-op. It claims (service, commit) in `service_import`, reads the manifests and lockfiles with a scoped installation token, stores them in MongoDB, fetches OSV and deps.dev, and writes everything to PostgreSQL in one transaction as a new deployment. Then it bumps the cache generations and opens or closes alert issues if the team turned alerts on.

**Q76. Why does the webhook go to the Next.js app and not straight to the API?**
GitHub drops a delivery not answered within 10 seconds, but a review can take about 30 seconds, and a Python function on Vercel cannot keep working after its response. The Next.js route answers at once and finishes the call to FastAPI inside `after()`, which Vercel keeps alive for up to 300 seconds. If FastAPI fails, the delivery is already stored and the 10-minute retry job processes it.

**Q77. Why Next.js Server Components?**
They run on the server, so the page fetches data from the API with the user's JWT, and the token never reaches browser JavaScript. Pages arrive with their data, and only interactive parts (forms, charts, the dependency tree) ship JavaScript; 16 of 59 component files are client components. Server Components by default is project rule 4.

**Q78. Why FastAPI, and why async everywhere?**
The API spends most of its time waiting on OSV, deps.dev, GitHub, PostgreSQL, MongoDB and Redis. Async lets one instance serve other requests while waiting, and project rule 3 forbids synchronous database calls. FastAPI validates requests with Pydantic and produces OpenAPI automatically, which we turn into TypeScript types. Python also gives us the libraries we need: `packaging` for PEP 440, `cvss`, and the machine-learning stack for clustering.

**Q79. What is the response envelope?**
Every API response is `{"data": T | null, "error": string | null}` (project rule 5). Exception handlers in `main.py` convert HTTP errors, validation errors, upstream failures (502) and unhandled errors (500, without a traceback) into that shape. The frontend has one unwrap function that throws when `error` is set, so error handling is uniform.

**Q80. How does the frontend stay in sync with the API's types?**
`scripts/export_openapi.py` exports FastAPI's OpenAPI schema, and `openapi-typescript` writes `apps/web/src/lib/api-schema.ts`. The CI job `api-types` regenerates it and fails if the committed file differs. So a backend change that breaks the contract is caught before merge.

**Q81. The API cannot run clustering. How is it triggered?**
`POST /clusters/recompute` checks the Redis lock and, if no run is active, dispatches the `cluster.yml` GitHub Actions workflow through the GitHub App. The workflow also runs daily at 03:17 UTC. Clustering needs torch and runs for minutes, which a Vercel Python function cannot hold and cannot do after its response.

**Q82. Why analyse only the latest production deployment?**
It is what is running. Older deployments are kept as history, and staging or preview imports should not change risk numbers. Counting all deployments would inflate every number, because the same vulnerability would appear once per old deployment.

**Q83. How does a lockfile change the import compared with a manifest?**
A lockfile lists exact versions and every transitive package with its edges, so DephGraph uses that set exactly, computes depth by BFS over its own edges, and stores the edges in `deployment_edge` for that deployment only. A manifest lists only direct dependencies and ranges, so DephGraph takes the first installable version of each range. When both exist in one ecosystem, the lockfile wins.

**Q84. Why a monorepo with Turborepo?**
The web app, the API, the course SQL, the collectors and the workflows change together, for example a new API field and the page that shows it. One repository keeps them in one review and one CI run. Turborepo runs the workspaces' tasks and caches build outputs; each app is still deployed as its own Vercel project.

---

## H. Algorithms

**Q85. Explain greedy set cover and its guarantee.**
The universe is the open findings; each package upgrade covers some of them. Greedy repeatedly picks the upgrade that covers the most still-uncovered findings, until nothing more can be covered, breaking ties by key for determinism. Chvátal (1979) proved it uses at most H(n) ≤ ln n + 1 times the optimal number of sets, where n is the largest set size, and no polynomial algorithm does much better in general unless P = NP. The code is 37 lines in `services/set_cover.py`.

**Q86. Why not solve set cover exactly with integer programming? Is greedy optimal here?**
Set cover is NP-hard, so an exact solver has no time bound and would add a dependency, inside requests limited to 300 seconds. In our use the answer is also already optimal: elements are (service, package, vulnerability) triples, so each finding is fixed by exactly one package's upgrade and the sets are disjoint. With disjoint sets, every package with a finding is needed, and taking the largest first maximises coverage after every step. The docstring states this; greedy stays because it is correct for any input.

**Q87. Why are the elements triples and not just vulnerability ids?**
If the elements were vulnerability ids, upgrading package P in one service would mark the same vulnerability fixed in another service or in another package, which is false. A triple (service, package, vulnerability) is one concrete finding (`routers/remediation.py`: "upgrading P in one service must not mark Q's rows fixed"). It is also the unit the overview and risk history count.

**Q88. How do you find the shortest dependency path, and why BFS?**
`shortest_paths` in `services/blast_radius.py` runs breadth-first search from the service's direct dependencies over the deployment's edges. BFS visits nodes level by level, so the first time it reaches a node is along a path with the fewest hops; that is the path shown to the user. DFS would find some path, not necessarily the shortest. The dictionary of found paths doubles as the visited set, so cycles cannot loop.

**Q89. Explain the clustering pipeline and why each step.**
Each described package becomes the text "name: description". SBERT `all-MiniLM-L6-v2` turns it into a 384-number vector, so similar meanings are close even with different words. UMAP reduces it to 2 dimensions while keeping neighbourhoods, which also gives the map in the dashboard. HDBSCAN finds dense groups without being told how many, and leaves outliers as noise. c-TF-IDF picks three label words per cluster. The job is `apps/api/app/jobs/cluster.py`.

**Q90. What happens to HDBSCAN noise points in the database?**
They get label −1 and no cluster row, so their `package_version.cluster_id` stays NULL. That is why GROUPED_INTO has partial participation and its foreign key is nullable with `ON DELETE SET NULL`. A noise package is never flagged as redundant, which is the point: something unique should not be forced into a group.

**Q91. How is a cluster label produced?**
With class-based TF-IDF: all texts of one cluster are joined into one document, and each word scores `tf × log(1 + average words per cluster / total frequency of the word)`. Words frequent in this cluster but rare across clusters score high. The top three, after removing English stop words, form the label, for example "web / requests / http".

**Q92. How do you decide if a version is vulnerable? PEP 440 or semver?**
OSV decides it: DephGraph sends (ecosystem, name, version) and OSV returns the advisories that affect that exact version. Local comparison is used to pick the fix version and to sort: PEP 440 for PyPI via the `packaging` library, semantic-versioning precedence for npm, crates.io and Go. They differ in real ways: in PEP 440 `1.0rc1 < 1.0` and `1.0.post1 > 1.0`, and in semver a prerelease sorts before its release while build metadata is ignored. Keys are only compared within one ecosystem.

**Q93. How do you choose the version a fix should go to?**
Start with the lowest version that fixes every open finding of that package. Then ask OSV about that version itself; if it has advisories that a later version fixes, raise the target, for up to 6 rounds within 10 seconds. Advisories with no fix anywhere do not block the upgrade, because staying does not avoid them. If OSV does not answer, the step is shown as "unchecked" and not cached (`services/upgrade.py`).

**Q94. How is the abandonment score computed?**
It is 0 to 100, higher is worse. With maintainer data: 50 if there is at most one maintainer, plus `min(days since last activity, 730) / 14.6` (0 to 50 over two years), plus 40 if the version is yanked, capped at 100. Without maintainer data (never synced, or Go), it falls back to publish age in years × 15 minus 8 per known maintainer. It is a view, `v_abandonment`, so it is always current; the PR gate warns at 40 and blocks at 80.

**Q95. How do you turn CVSS into a severity?**
The base score is computed from the advisory's CVSS v3 or v4 vector with the `cvss` library, and the highest one counts. Then 9.0 and above is CRITICAL, 7.0 to 8.9 HIGH, 4.0 to 6.9 MEDIUM, above 0 LOW, and 0 NONE (`osv_fetcher.classify`). Without any vector the GitHub label is used (MODERATE becomes MEDIUM) and the score stays NULL; the PR gate treats an unknown score as ADVISORY, never as safe.

---

## I. Security and multi-tenancy

**Q96. How do you stop one team from seeing another team's data?**
The API checks it in every query: it loads the caller's teams from `team_member` and filters by `team_id = ANY(:teams)`. A service of another team gives the same 404 as a missing one, so ids cannot be probed. Cache keys include the caller's sorted team list, so a cached payload is never served across teams. Playwright has a tenancy spec that checks this end to end.

**Q97. What is row-level security, and why have it if the API bypasses it?**
RLS is a PostgreSQL feature where a policy filters which rows a database role may see. The API connects as the table owner and enforces membership itself. RLS guards the other door: Supabase exposes tables through PostgREST to the `anon` and `authenticated` roles. Migration 010 gives team tables membership policies; system tables and, since migration 019, the shared catalogue have RLS on with no policy and grants revoked, so they are API-only.

**Q98. How is a user authenticated?**
Users sign in with Supabase Auth, using GitHub or email, and get a JWT. The API verifies every token: audience `authenticated`, expiry required, and the signature against the project's public keys (ES256 or RS256 from the JWKS endpoint) or the legacy HS256 secret. The algorithm is pinned to the key type, so `alg: none` and the HS256-with-a-public-key confusion attack fail (`apps/api/app/auth.py`).

**Q99. How does invite-only access work?**
Only the emails in `ORG_ADMIN_EMAILS` may create teams. Team admins invite people by email; an invite lasts 7 days and is claimed automatically when that person signs in with the same confirmed email. The confirmed email is read from Supabase's `auth.users`, never from user metadata, which users can edit. A signed-in user with no team gets 403 "Access is by invitation" everywhere.

**Q100. How are webhooks and scheduled jobs protected?**
Webhooks carry an HMAC-SHA256 signature of the raw body made with a shared secret; both the Next.js route and FastAPI recompute it and compare in constant time, and a bad signature gets 401 before any work. Scheduled jobs call `/internal/*` routes with an `X-Cron-Secret` header, also compared with `hmac.compare_digest`. In production the API refuses to start if these secrets are missing, default or shorter than 32 characters.

**Q101. Why doesn't DephGraph update lockfiles in its fix pull requests?**
Fix PRs only edit what is safe to edit as text: version pins in `requirements*.txt` and `package.json`. Regenerating a lockfile needs the package manager. We built an automatic lockfile job, then removed it after our own security review: npm runs the `prepare` script of git-hosted dependencies even with `--ignore-scripts`, so a malicious dependency could have run code on a runner holding the GitHub App's private key. So the PR tells the developer to regenerate the lockfile with their own install command, on their machine or CI.

**Q102. How are runtime collector tokens stored?**
A token is `dgs_` plus 32 random bytes. Only its SHA-256 hash is stored in `service_token`; the plaintext is shown once at creation and never kept. A token is scoped to one service and can be revoked; `last_used_at` is updated on each use. A database leak therefore does not reveal usable tokens.

**Q103. How do you prevent SQL injection?**
Every value goes into SQL as a bound parameter (`:name` with `text()`, or SQLAlchemy's insert builders), never by string formatting. The only interpolated pieces are fixed SQL fragments defined in our own code, such as `LATEST`. Values from external data that end up in files, such as a fix version from an advisory, must also match a version pattern before use.

**Q104. Could the LLM in the PR gate be tricked into passing a dangerous dependency?**
No. Stage 3 may only keep ADVISORY or raise it to BLOCK; a reply of PASS or anything malformed is rejected and the rule-based verdict stays (`pr_gate_engine.stage3`). The LLM only sees dependencies that stage 2 already flagged, and BLOCK results never reach it. So the worst a wrong or manipulated reply can do is add a stricter warning.

---

## J. Testing, deployment, scalability and performance

**Q105. How did you test the system?**
888 backend tests with pytest (counted with `--collect-only` while preparing), run against real PostgreSQL, MongoDB and Redis, with a CI coverage gate of 70 %. About 60 Playwright end-to-end tests in 16 spec files, run in two modes: with real Supabase sign-in and with auth disabled on seeded data. Plus collector tests, formatting checks (black, isort), ESLint, TypeScript checks and a production build in CI.

**Q106. How do you know the production schema matches the migrations?**
`scripts/verify_schema.py` compares the live database with what the migration files declare: tables, columns, views, indexes, RLS, policies, private tables, valid foreign keys and migration history. It parses the migrations themselves rather than a hand-kept list, so a new migration is checked as soon as it exists. CI runs it after the tests, and project rule 2 says to run it after every schema change.

**Q107. What if someone edits an old migration?**
`scripts/migrate.py` stores a SHA-256 checksum of every applied file in `schema_migrations` and refuses to run if an applied file changed ("applied migration changed on disk (immutable)"). Schema changes always go in a new numbered file; project rule 1 forbids editing migrations. Each migration runs in its own transaction, and an advisory lock stops two deploys migrating at once.

**Q108. Where is it deployed, and why there?**
Web and API are two Vercel projects in `bom1` (Mumbai), with Supabase, Atlas and Upstash in Mumbai (`ap-south-1`) where the free tier allows. Keeping the API next to the databases matters because every query pays the round trip. Everything runs on free tiers, and GitHub Actions runs all schedules.

**Q109. What did you do for performance?**
Indexes for every hot access path, including foreign keys and partial indexes. The materialised closure in `resolves_to` turns graph questions into indexed joins. A Redis read cache with generation keys, one batched API call per page, network calls outside transactions, and `json_agg` so PostgreSQL builds response JSON directly. Every response carries a `Server-Timing` header with total time and SQL time, and requests over 1 second are logged as slow.

**Q110. How far does it scale, and what breaks first?**
The first limits are platform ones: a 300-second maximum per request on Vercel Hobby, so a very large import or the daily OSV sync over every package must finish within it; and Upstash's free 500K commands a month, roughly 150K requests. The data model itself is not the bottleneck: each service's graph is depth-capped and indexed. Next steps would be paid tiers, splitting the OSV sync into batches, and sharding the raw layer by service.

**Q111. How are backups done?**
`backup.yml` runs weekly (Sunday 03:17 UTC): `pg_dump` of the `public` schema plus `auth.users` and `auth.identities`, so team memberships still map to users after a restore, encrypted with AES256 by gpg and kept as an artifact for 30 days. Supabase's free tier has no point-in-time recovery, which is why this exists. Restore steps are in `docs/DEPLOY.md`, section 8.

**Q112. How does rate limiting work?**
100 requests per minute by default, per signed-in user (the verified JWT subject) or per client IP for requests without a valid token, so a forged token cannot dodge it. It is a fixed window in Redis, shared by all serverless instances, with one atomic Lua script per request. `/health`, the signed webhook and `/batch` are exempt; if Redis is down, the limit falls back to per-instance counters.

---

## K. Tricky questions

**Q113. What if OSV.dev is down?**
Existing results stay as they are. A new import fails with a 502 and changes nothing, and can be re-run; the raw manifest is already stored in MongoDB. The PR gate never passes what it could not check: an unverified dependency is at least ADVISORY with a "could not verify" reason. Remediation steps whose target could not be checked are shown as "unchecked" and not cached.

**Q114. What if two imports of the same service run at the same time?**
Both open their write transaction with `pg_advisory_xact_lock(service_id)`, so the second waits until the first commits. Each then computes its own `deploy_seq` as max + 1, so they get consecutive numbers, and the composite primary key would reject a duplicate anyway. For GitHub imports, `service_import (service_id, sha)` also ensures the same commit is ingested once, and an older commit is dropped if it is no longer the branch head.

**Q115. How do you prevent cycles in the dependency graph?**
We cannot stop real ecosystems from having cycles, so every walk is cycle-safe instead. The course schema forbids the trivial cycle with `CHECK chk_no_self_dep`. The recursive CTEs use `UNION`, which drops rows already seen, plus a depth cap (10 in the product, 15 in the course query). The BFS in the API keeps a visited set, and the ingest closure is capped at depth 10 with `closure_truncated` recording a cut.

**Q116. Why not a graph database such as Neo4j?**
Graph walks are a small part of the workload; most questions join the graph to vulnerabilities, waivers, teams and deployments with keys and transactions, which is relational work. A graph database would be a fourth store with no transaction shared with PostgreSQL. Each service's graph is small and depth-capped, the closure is materialised once in `resolves_to`, and `WITH RECURSIVE` covers the remaining walks inside the same transaction. For a DBMS course, the closure limit of relational algebra and its SQL answer are also part of the story.

**Q117. How do you know the data is correct?**
Several independent checks. Constraints reject bad data at the database (keys, foreign keys, CHECKs). The course queries were computed by hand first and the SQL results matched (Q1 to Q7), and C24 checks the stored closure against the graph. On the product side, 888 backend tests, `verify_schema.py` against the migrations, and the advisories come from OSV live, not from us. The team also tested the parsers on 18 real projects and fixed what they found (commit "fix: parser and page bugs found by testing 18 real projects").

**Q118. Is any of the data simulated?**
Not in production: packages come from the repositories and advisories from OSV.dev, and production has no seed data (`docs/STATUS.md`). The course MySQL database uses small hand-made sample rows (the log4j story) so results can be checked by hand, and the local Docker demo uses seed data. The demo repository is made vulnerable on purpose.

**Q119. What is the weakest part of the system?**
Be honest: services imported without a lockfile show only their direct dependencies, because the app does not fill the global `depends_on` catalogue, and manifest versions are the lower bound of a range rather than what is installed. Maven and Gradle are not supported. Fix PRs leave the lockfile to the developer. And everything runs on free tiers with a 300-second request limit. Each of these is listed in PROJECT-EXPLAINED.md, section 8, with what we would do next.

**Q120. What did you personally do in the team?**
Do not invent anything here; describe only your real work. A template:

> "My part of the project was **[area: for example the ER model and normalization / the SQL and transaction demos / the ingest pipeline / the dashboard pages / deployment]**. Concretely I **[two or three things you built or wrote, with file names you can open]**. The hardest problem I solved was **[one problem]**, and I solved it by **[how]**. I also reviewed **[what]**. I can explain the other parts too: for example **[one part someone else built]** works like this: **[one sentence]**."

Before the presentation, check your own commits with `git log --author="<your name>" --oneline` and open the files you name, so every claim can be shown on screen.
