# Skill Writing Checklist

Quick reference for writing and reviewing skills in this repo. Based on lessons learned from the mysql-patterns ECC contribution cycle.

---

## Before You Write

- [ ] Skill directory name follows `<database>-patterns` (lowercase, hyphenated)
- [ ] No existing skill covers this database — check `skills/` first

---

## Frontmatter

- [ ] File is named `SKILL.md` (uppercase — CI validators scan for this exact name)
- [ ] Frontmatter is at the very top of the file, delimited by `---`
- [ ] `name:` exactly matches the directory name
- [ ] `description:` is a single inline string — **no block scalars** (`|` or `>`)
- [ ] `origin: claude-db-patterns` is present

```yaml
---
name: redis-patterns
description: Redis data structures, caching, distributed locks, rate limiting, pub/sub, and Streams for production applications.
origin: claude-db-patterns
---
```

---

## Required Sections (in order)

- [ ] `## How It Works` — engine overview and key concepts
- [ ] `## When to Activate` — bullet list of triggering situations
- [ ] Topic-specific cheat sheets and pattern sections
- [ ] `## Anti-Patterns` — table: anti-pattern | problem | fix
- [ ] `## Examples` — short narrative examples
- [ ] `## Quick Reference` — summary table
- [ ] `## Related` — links to related skills and agents

---

## Content Rules

- [ ] No sensitive data (passwords, API keys, real hostnames, internal paths)
- [ ] Version compatibility noted wherever behaviour differs (e.g. MySQL 8.0+ vs MariaDB)
- [ ] Engine-specific behaviour is clearly separated — never conflate MySQL and MariaDB syntax
- [ ] Code examples are runnable as-is, or clearly marked as pseudocode
- [ ] Under 500 lines (800 hard limit)

---

## Key Technical Gotchas (MySQL / MariaDB)

| Topic | Rule |
|---|---|
| UPSERT row alias | MySQL 8.0.20+: use `AS new ... new.value`. MariaDB: use `VALUES()` — `AS new` causes a syntax error |
| `pool_recycle` | Must be **lower** than server `wait_timeout` (e.g. `pool_recycle=240` when `wait_timeout=300`) |
| `FOR UPDATE SKIP LOCKED` | Requires MySQL 8.0+ or MariaDB 10.6+ — always note the version |
| Removing users | Use `DROP USER IF EXISTS` — never `DELETE FROM mysql.user` (unsafe in MySQL 8.0+) |
| Timezone | `DATETIME` is NOT timezone-aware; `TIMESTAMP` auto-converts on server TZ setting |
| Charset | Use `utf8mb4`, never `utf8` — MySQL's `utf8` is a 3-byte subset that drops emoji |

---

## Before Opening a PR

- [ ] Run `python3 .github/scripts/validate_skills.py` — all skills pass
- [ ] PR title follows convention: `feat(skills): add <database>-patterns skill`
- [ ] CHANGELOG.md updated under `[Unreleased]`
- [ ] README skills table updated (name, description, SKILL.md link)
- [ ] `plugin.json` version bumped if this is a release-worthy change
