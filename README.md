# claude-db-patterns

A [Claude Code](https://claude.ai/code) plugin providing production-ready database skill patterns.

## Skills

| Skill | Description |
|-------|-------------|
| `mysql-patterns` | MySQL/MariaDB query optimization, schema design, indexing, transactions, replication, and connection management |
| `redis-patterns` | Redis data structure patterns, caching strategies, distributed locks, rate limiting, pub/sub, and connection management |

**Coming soon:**
- `mongodb-patterns` — Document database patterns, aggregation pipelines, indexing, and schema design
- `sqlite-patterns` — Embedded database patterns for mobile and desktop applications
- `postgresql-patterns` — Advanced PostgreSQL patterns beyond the basics

## Installation

```bash
claude plugin install anbanmv/claude-db-patterns
```

Or clone and install locally:

```bash
git clone https://github.com/anbanmv/claude-db-patterns
claude plugin install ./claude-db-patterns
```

## Usage

Once installed, Claude Code will auto-activate the relevant skill based on context. For example:

- Working on MySQL queries → `mysql-patterns` activates automatically
- Adding Redis caching → `redis-patterns` activates automatically

You can also invoke them explicitly:

```
How do I paginate a large MySQL table efficiently?
Show me Redis rate limiting patterns.
```

## Compatibility

Works standalone or alongside [everything-claude-code (ECC)](https://github.com/affaan-m/everything-claude-code).

## Contributing

Issues and PRs welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## License

MIT — see [LICENSE](LICENSE)
