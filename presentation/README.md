# Presentation pack

| File | Use it for |
|---|---|
| [er-simplified.png](er-simplified.png) | One-slide Chen ER diagram of the course schema: 14 entities (5 weak), 16 relationships, keys only. Source: [er-simplified.mmd](er-simplified.mmd) |
| [er-mini.png](er-mini.png) | Compact Chen ER diagram: all 14 entities and 16 relationships with cardinality and participation; keys, partial keys, composite `contact`, multivalued, derived and relationship attributes. Source: [er-mini.mmd](er-mini.mmd) |
| [RELATIONS.md](RELATIONS.md) | All 23 course relations with columns, primary keys, foreign keys (with ON DELETE), unique keys, views, constraints; appendix with the 34 product PostgreSQL tables |
| [PROJECT-EXPLAINED.md](PROJECT-EXPLAINED.md) | The whole project in depth: problem, architecture, database design method, every feature in code, engineering choices, "why X and not Y", limitations, glossary |
| [QUESTIONS.md](QUESTIONS.md) | 120 likely questions from teachers, with model answers, grouped by topic |

Full-detail diagrams stay in [`../er-diagram/`](../er-diagram/). Where an older doc there disagrees with
`er-diagram/schema.sql` or the migrations, these files follow the SQL.
