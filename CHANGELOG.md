# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
This project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

---

## [1.6.0] — 2026-05-16

### Added

- **`/db-mr-review` command** — automated database review for merge requests. Accepts a diff or list of changed files, silently skips non-DB files, and produces a self-contained report with file name and line number references for every finding. Output is suitable for posting directly as an MR comment. Overall verdict (PASS / PASS WITH WARNINGS / FAIL) is determined automatically based on finding severity.

---

## [1.5.0] — 2026-05-13

### Added

- **`/db-innodb-deadlock-analysis` command** — paste `SHOW ENGINE INNODB STATUS` output (or just the `LATEST DETECTED DEADLOCK` block) and receive a structured breakdown of both transactions, the locks held and waited, a plain-English explanation of the lock cycle, root cause classification (opposite row order, missing index, gap lock, auto-increment, foreign key cascade, long transaction), targeted SQL and config fixes, and an application-level retry template for error 1213.

### Changed

- **postgres-patterns** skill expanded from 147 to 642 lines. Adds: `EXPLAIN ANALYZE` plan reading, full index type selection guide (B-tree, GIN, GiST, BRIN, partial, covering, concurrent), JSONB operators and indexing strategies, pgbouncer configuration and sizing, VACUUM/autovacuum tuning, advisory locks, `pg_stat_statements` diagnostics, anti-patterns table, and configuration reference. Skill is now fully original content (Supabase attribution removed).

### Fixed

- `plugin.json` license field corrected from `"MIT"` to `"Apache-2.0"` to match the LICENSE file.

---

## [1.4.0] — 2026-05-12

### Added

- **`/db-review` command** — structured anti-pattern and correctness review for any schema, query, migration, or connection config. Produces a severity-graded findings table (Critical / Warning / Suggestion) and a plain-English verdict.
- **`/db-choose` command** — interactive database recommender. Asks up to six targeted questions (access pattern, scale, schema structure, hosting, consistency, team experience) and returns a ranked recommendation with honest trade-offs, tied directly to the project's constraints.
- **`/db-migrate` command** — scaffolds a production-ready migration file from a plain-English description of the schema change. Supports Flyway, Liquibase, Alembic, golang-migrate, and Room. Applies zero-downtime patterns automatically (Expand-Contract, `CONCURRENTLY` indexes, batched backfills) and always includes a rollback migration.

---

## [1.3.0] — 2026-05-12

### Added

- **dynamodb-patterns** skill — AWS DynamoDB table design, partition key and sort key selection, single-table design, GSI/LSI, condition expressions, optimistic locking, transactions, DynamoDB Streams, pagination, cost optimisation, and connection management for Lambda and serverless workloads.

---

## [1.2.0] — 2026-05-12

### Added

- **database-migrations** skill — Flyway, Liquibase, Alembic, golang-migrate, and Room migrations. Zero-downtime patterns: Expand-Contract, batched back-fills, CONCURRENTLY indexes, rollback strategies, and CI/CD integration.
- **clickhouse-patterns** skill — MergeTree engine family (Replacing, Summing, Aggregating, Collapsing, Replicated), ORDER BY/PARTITION BY design, LowCardinality types, materialized views, analytical queries (time-series fill, window functions, funnel analysis, Top-N, approximate aggregations), connection management, and diagnostics.
- **cassandra-patterns** skill — Query-driven data modelling, partition key and clustering column design, CQL patterns (upsert, range queries, LWT, logged batches, TTL, collections), time-series day-bucket pattern with TimeWindowCompactionStrategy, consistency levels, connection management, and diagnostics.

---

## [1.1.0] — 2026-05-11

### Added

- **postgres-patterns** skill — PostgreSQL query optimization, schema design, indexing, row-level security, and connection pooling.
- **mongodb-patterns** skill — Schema design, CRUD, aggregation pipeline, transactions, connection pooling, diagnostics, and security hardening.
- **sqlite-patterns** skill — Schema design, WAL mode, PRAGMA configuration, FTS5, Android/Room integration, migrations, and diagnostics.

---

## [1.0.0] — 2026-05-11

### Added

- Initial release of the **claude-db-patterns** plugin.
- **mysql-patterns** skill — MySQL/MariaDB query optimization, schema design, indexing, transactions, replication, and connection management. Includes pool_recycle guidance, MySQL 8.0 row alias syntax, MariaDB compatibility notes, and DROP USER safety.
- **redis-patterns** skill — Redis data structures, caching strategies, distributed locks, rate limiting, pub/sub, and Streams.
- Plugin manifest (`.claude-plugin/plugin.json`) with MIT license.
- `README.md` with plain-English description for non-technical readers.

[Unreleased]: https://github.com/anbanmv/claude-db-patterns/compare/v1.6.0...HEAD
[1.6.0]: https://github.com/anbanmv/claude-db-patterns/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/anbanmv/claude-db-patterns/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/anbanmv/claude-db-patterns/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/anbanmv/claude-db-patterns/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/anbanmv/claude-db-patterns/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/anbanmv/claude-db-patterns/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/anbanmv/claude-db-patterns/releases/tag/v1.0.0
