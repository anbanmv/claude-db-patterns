#!/usr/bin/env python3
"""Validate every skill directory under skills/."""

import os
import re
import sys

SKILLS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "skills")
SKILLS_DIR = os.path.normpath(SKILLS_DIR)

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---", re.DOTALL)
FIELD_RE = re.compile(r"^(\w+):\s*(.+)$", re.MULTILINE)
BLOCK_SCALAR_RE = re.compile(r"^description:\s*[|>]", re.MULTILINE)

errors = []

skill_dirs = [
    d for d in os.listdir(SKILLS_DIR)
    if os.path.isdir(os.path.join(SKILLS_DIR, d))
]

if not skill_dirs:
    print(f"ERROR: No skill directories found under {SKILLS_DIR}")
    sys.exit(1)

for skill_dir in sorted(skill_dirs):
    skill_path = os.path.join(SKILLS_DIR, skill_dir)
    skill_file = os.path.join(skill_path, "SKILL.md")

    if not os.path.isfile(skill_file):
        errors.append(f"{skill_dir}: missing SKILL.md")
        continue

    with open(skill_file, encoding="utf-8") as f:
        content = f.read()

    match = FRONTMATTER_RE.match(content)
    if not match:
        errors.append(f"{skill_dir}: no valid YAML frontmatter found")
        continue

    frontmatter = match.group(1)
    fields = dict(FIELD_RE.findall(frontmatter))

    name = fields.get("name", "").strip()
    if name != skill_dir:
        errors.append(
            f"{skill_dir}: frontmatter 'name' is '{name}', expected '{skill_dir}'"
        )

    if "description" not in fields:
        errors.append(f"{skill_dir}: frontmatter missing 'description'")
    elif BLOCK_SCALAR_RE.search(frontmatter):
        errors.append(
            f"{skill_dir}: 'description' must be an inline string, not a block scalar (| or >)"
        )

    if "origin" not in fields or not fields["origin"].strip():
        errors.append(f"{skill_dir}: frontmatter missing 'origin'")

if errors:
    print("Skill validation FAILED:\n")
    for e in errors:
        print(f"  - {e}")
    sys.exit(1)

print(f"All {len(skill_dirs)} skill(s) passed validation.")
