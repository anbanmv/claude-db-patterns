# Contributing to claude-db-patterns

Thank you for taking the time to improve this plugin. Contributions are welcome — whether that is fixing a mistake in an existing skill, improving an example, or proposing a new database skill.

---

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Ways to Contribute](#ways-to-contribute)
- [Skill Format Guide](#skill-format-guide)
- [Naming Conventions](#naming-conventions)
- [Validation](#validation)
- [Pull Request Process](#pull-request-process)

---

## Code of Conduct

Be respectful and constructive. Criticism of content is welcome; personal criticism is not.

---

## Ways to Contribute

| Type | How |
|---|---|
| Fix incorrect or outdated content | Edit the relevant `SKILL.md` and open a PR |
| Improve an example | Edit the relevant `SKILL.md` and open a PR |
| Request a new database skill | Open an issue using the **Skill Request** template |
| Report incorrect content | Open an issue using the **Bug Report** template |
| Add a new skill | Follow the skill format guide below, then open a PR |

---

## Skill Format Guide

Each skill lives in its own directory under `skills/` and contains a single `SKILL.md` file.

### Directory structure

```
skills/
└── <database-name>-patterns/
    └── SKILL.md
```

### Frontmatter (required)

Every `SKILL.md` must start with YAML frontmatter:

```yaml
---
name: <database-name>-patterns
description: One-line inline description of what the skill covers.
origin: claude-db-patterns
---
```

Rules:
- `name` must exactly match the directory name (e.g. directory `mysql-patterns` → `name: mysql-patterns`)
- `description` must be a single inline string — no block scalars (`|` or `>`)
- `origin` must be `claude-db-patterns`

### Required sections

Include these sections in order:

1. `## How It Works` — brief explanation of the database engine and key concepts
2. `## When to Activate` — bullet list of situations where this skill applies
3. Topic-specific cheat sheets and patterns (e.g. `## Index Cheat Sheet`, `## Core Patterns`)
4. `## Anti-Patterns` — table of common mistakes and how to fix them
5. `## Examples` — short narrative examples of applying the skill
6. `## Quick Reference` — summary table of patterns and when to use them
7. `## Related` — links to related skills, agents, or external docs

### Length

- Target: under 500 lines
- Hard limit: 800 lines
- Split content across multiple skills rather than writing one very long skill

### Content rules

- No sensitive data (passwords, API keys, real hostnames)
- Note version compatibility wherever behaviour differs between versions
- Separate engine-specific behaviour clearly (e.g. MySQL vs MariaDB)
- Code examples must be runnable as-is or clearly marked as pseudocode

---

## Naming Conventions

| Item | Convention | Example |
|---|---|---|
| Skill directory | `<database>-patterns` (lowercase, hyphenated) | `redis-patterns` |
| Skill file | `SKILL.md` (uppercase) | `SKILL.md` |
| Frontmatter `name` | Must match directory name exactly | `redis-patterns` |
| GitHub branch | `skill/<database>-patterns` | `skill/cassandra-patterns` |

---

## Test Locally

Verify your skill works with Claude Code before opening a PR. There are two ways to do this.

**Option A — Install the whole plugin from your local fork (recommended):**

```bash
claude plugin install /path/to/your/claude-db-patterns
```

This installs all skills from your local copy. Claude Code picks them up immediately without a restart. When you're done testing, uninstall with:

```bash
claude plugin remove claude-db-patterns
```

**Option B — Copy a single skill directly:**

```bash
cp -r skills/<skill-name> ~/.claude/skills/
```

Example:

```bash
cp -r skills/clickhouse-patterns ~/.claude/skills/
```

Claude Code loads skills from `~/.claude/skills/` automatically. Remove it when done:

```bash
rm -rf ~/.claude/skills/<skill-name>
```

**How to verify the skill activates:**

Open a Claude Code session and ask something the skill should respond to — for example, for `clickhouse-patterns`:

> *"How should I design the ORDER BY for a ClickHouse events table?"*

Claude should draw on the skill content without you needing to reference ClickHouse explicitly in every message. If it does not activate, check that the `name` in the frontmatter exactly matches the directory name and that the `description` is a clear, specific inline string.

---

## Validation

Before opening a PR, run the local validator to catch frontmatter issues:

```bash
python3 .github/scripts/validate_skills.py
```

The CI workflow runs the same check automatically on every PR. A PR will not be merged if validation fails.

What the validator checks:

- Every skill directory contains a `SKILL.md` file
- Frontmatter `name` matches the directory name
- `description` is an inline string (not a block scalar)
- `origin` is present and set to `claude-db-patterns`

---

## Pull Request Process

1. Fork the repository and create a branch: `skill/<database>-patterns` for new skills, or `fix/<brief-description>` for fixes.
2. Make your changes following the skill format guide above.
3. Run the validator locally and confirm it passes.
4. Open a pull request against `main`.
5. Fill in the PR description — what changed and why.
6. A maintainer will review within a few days. Address any feedback and the PR will be merged.

For significant new skills, consider opening a **Skill Request** issue first to confirm the scope before writing content.
