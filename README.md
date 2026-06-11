# claude-db-patterns

[![Skills](https://img.shields.io/badge/skills-9-blue)](skills/)
[![Commands](https://img.shields.io/badge/commands-5-orange)](commands/)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-green)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/anbanmv/claude-db-patterns?style=flat)](https://github.com/anbanmv/claude-db-patterns/stargazers)

**A database knowledge and tooling plugin for Claude Code.**

## What is this?

When you write code that talks to a database, there are hundreds of small decisions to make like how to structure your data, which index to use, how to avoid common mistakes, how to keep things fast as your app grows. Getting these decisions wrong can lead to slow applications, data loss, or security problems.

This plugin teaches Claude Code those best practices so you don't have to look them up yourself. Once installed, Claude will automatically give you better, safer database advice whenever you are working on database related code without you needing to ask.

Think of it as having a database expert looking over your shoulder while you code.

## What databases does it cover?

| Database | What it's used for | Skill |
|---|---|---|
| **MySQL / MariaDB** | The most widely used relational database for web applications | [mysql-patterns](skills/mysql-patterns/SKILL.md) |
| **PostgreSQL** | A powerful open-source relational database popular in modern apps | [postgres-patterns](skills/postgres-patterns/SKILL.md) |
| **MongoDB** | A flexible document database good for varied or nested data | [mongodb-patterns](skills/mongodb-patterns/SKILL.md) |
| **Redis** | A lightning-fast in-memory database used for caching and sessions | [redis-patterns](skills/redis-patterns/SKILL.md) |
| **SQLite** | A lightweight embedded database used in mobile and desktop apps | [sqlite-patterns](skills/sqlite-patterns/SKILL.md) |
| **ClickHouse** | A columnar OLAP database built for high-speed analytics and time-series data | [clickhouse-patterns](skills/clickhouse-patterns/SKILL.md) |
| **Cassandra** | A distributed wide-column database designed for high availability at scale | [cassandra-patterns](skills/cassandra-patterns/SKILL.md) |
| **DynamoDB** | AWS managed NoSQL for serverless and Lambda stacks — single-table design, GSI, Streams | [dynamodb-patterns](skills/dynamodb-patterns/SKILL.md) |
| **Database Migrations** | Tool-agnostic migration patterns covering Flyway, Liquibase, Alembic, and more | [database-migrations](skills/database-migrations/SKILL.md) |

## Commands

In addition to passive skill guidance, the plugin adds five slash commands you can invoke directly:

| Command | What it does |
|---|---|
| `/db-review` | Audit a schema, query, or migration for anti-patterns and bugs. Returns a severity-graded findings table. |
| `/db-mr-review` | Automated database review for merge requests. Scans changed files, skips non-DB files silently, and produces a self-contained report with file and line references suitable for posting as an MR comment. |
| `/db-choose` | Answer a few questions about your project and get a database recommendation with honest trade-offs. |
| `/db-migrate` | Describe a schema change in plain English and get a ready-to-use migration file (Flyway, Liquibase, Alembic, golang-migrate, or Room). |
| `/db-innodb-deadlock-analysis` | Paste `SHOW ENGINE INNODB STATUS` output and get a structured breakdown of both transactions, the lock cycle, root cause, and targeted fixes. |

## How does it work?

You install the plugin once. After that, Claude Code reads the relevant best-practice guides automatically based on what you are working on. You just code normally and Claude handles the rest.

For example:
- Writing a MySQL query → Claude suggests the right index type and warns you about common pitfalls
- Adding Redis caching → Claude recommends the right data structure and expiry strategy
- Building an Android app with SQLite → Claude reminds you to enable WAL mode and enforce foreign keys

You can also ask questions directly:

> *"How do I paginate a large table without slowing down my app?"*
> *"What's the safest way to store money amounts in a database?"*
> *"How do I set up connection pooling for PostgreSQL?"*

## Installation

Requires [Claude Code](https://claude.ai/code). Run this once in your terminal:

```bash
claude plugin install anbanmv/claude-db-patterns
```

That's it. The plugin is active in all your Claude Code sessions from that point on.

## Who is this for?

- **Developers new to databases:** get expert guidance without years of experience
- **Experienced developers:** a quick reference so you don't have to memorise every edge case
- **Mobile developers:** SQLite and embedded database patterns ready to use
- **Backend developers:** production-grade patterns for MySQL, PostgreSQL, MongoDB, and Redis

## Compatibility

Works on its own or alongside other Claude Code plugins.

## Related Tools

**[dbcli](https://github.com/tteamtm/dbcli)** — if you want Claude to execute queries against a live database, dbcli pairs well with this plugin. This plugin teaches Claude the right patterns; dbcli gives Claude the ability to run them.

## License

Apache 2.0 — free to use, modify, and share with attribution. See [LICENSE](LICENSE).
