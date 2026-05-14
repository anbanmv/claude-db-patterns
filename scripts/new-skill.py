#!/usr/bin/env python3
"""
Scaffold a new skill directory with a pre-filled SKILL.md.

Usage:
    python3 scripts/new-skill.py <skill-name>

Example:
    python3 scripts/new-skill.py elasticsearch-patterns
"""

import os
import re
import sys

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
SKILLS_DIR = os.path.join(REPO_ROOT, "skills")

SLUG_RE = re.compile(r"^[a-z][a-z0-9-]+$")

TEMPLATE = """\
---
name: {name}
description: TODO: one-line description of what this skill covers.
origin: claude-db-patterns
author: anbanmv
---

# TODO: Title

TODO: One or two sentences summarising the database and its key characteristics.

## How It Works

TODO: Explain the database engine, data model, and any key internals a developer
should understand before writing queries or designing schemas.

## When to Activate

- TODO: list the situations where this skill should be applied
- Writing queries or migrations for this database
- Designing or reviewing schemas
- Diagnosing slow queries or connection issues
- Configuring the database for production

## TODO: Core Patterns

TODO: Add cheat sheets, pattern tables, and code examples here.
Replace this section heading and add more sections as needed.

## Anti-Patterns

| Anti-pattern | Why it hurts | Fix |
|---|---|---|
| TODO | TODO | TODO |

## Examples

### TODO: Example title

```sql
-- TODO: add a representative query or config snippet
```

## Quick Reference

| Setting / Command | Purpose |
|---|---|
| TODO | TODO |

## Related

- skills/database-migrations — migration tooling for this database
"""


def main():
    if len(sys.argv) != 2:
        print("Usage: python3 scripts/new-skill.py <skill-name>")
        print("Example: python3 scripts/new-skill.py elasticsearch-patterns")
        sys.exit(1)

    name = sys.argv[1].strip().lower()

    if not SLUG_RE.match(name):
        print(f"ERROR: '{name}' is not a valid skill name.")
        print("  Use lowercase letters, digits, and hyphens only (e.g. elasticsearch-patterns).")
        sys.exit(1)

    skill_dir = os.path.join(SKILLS_DIR, name)
    skill_file = os.path.join(skill_dir, "SKILL.md")

    if os.path.exists(skill_dir):
        print(f"ERROR: '{skill_dir}' already exists. Choose a different name or edit it directly.")
        sys.exit(1)

    os.makedirs(skill_dir)

    with open(skill_file, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.format(name=name))

    print(f"Created: skills/{name}/SKILL.md")
    print()
    print("Next steps:")
    print(f"  1. Edit skills/{name}/SKILL.md — fill in all TODO placeholders")
    print(f"  2. Validate: python3 .github/scripts/validate_skills.py")
    print(f"  3. Commit:   git add skills/{name}/ && git commit -m 'feat(skills): add {name} skill'")


if __name__ == "__main__":
    main()
