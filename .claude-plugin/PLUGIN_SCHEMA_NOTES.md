# Plugin Schema Notes

Gotchas and rules learned while developing and maintaining this plugin.

---

## Minimal Known-Good plugin.json

```json
{
  "name": "claude-db-patterns",
  "version": "1.0.0",
  "skills": ["./skills/"],
  "mcpServers": {}
}
```

This is the smallest valid manifest. Everything else is optional metadata.

---

## Field Rules

### `version` — MANDATORY

The `version` field is required. Omitting it causes the plugin to fail to load. Use semver (e.g. `"1.0.0"`).

### `skills` and `commands` — must be ARRAYS

Even if you only have one entry, these fields must be arrays:

```json
"skills": ["./skills/"]
```

Not:

```json
"skills": "./skills/"
```

### `agents` — do NOT add this field

Agents are auto-discovered from the `agents/` directory by Claude Code. Adding an explicit `agents` field to `plugin.json` causes an **"Invalid input"** error. Leave it out entirely.

### `hooks` — do NOT add this field

Hooks are auto-loaded from `hooks/hooks.json` by convention in Claude Code v2.1+. Adding a `hooks` field to `plugin.json` causes validation errors. Leave it out entirely.

### `mcpServers` — keep as empty object if unused

```json
"mcpServers": {}
```

Omitting this field entirely may cause the plugin loader to attempt auto-discovery of MCP definitions. Set it to `{}` to explicitly disable that behaviour.

---

## Skill Auto-Discovery

Pointing `skills` at a directory path (e.g. `"./skills/"`) causes Claude Code to scan all subdirectories for `SKILL.md` files. This is preferred over listing individual skill paths — new skills are picked up automatically without touching `plugin.json`.

---

## Validator Behaviour Notes

- The CI validator (`validate_skills.py`) scans for files named exactly `SKILL.md` (uppercase). Files named `skill.md` or `Skill.md` are ignored.
- Frontmatter `description` must be an inline string. Block scalars (`|` or `>`) pass YAML parsing but fail the validator and may cause truncated descriptions in the Claude Code UI.
- `name` in frontmatter must exactly match the parent directory name — including hyphens and case. A mismatch means Claude Code may load the skill under the wrong identifier.

---

## Commands

Commands are `.md` files in a `commands/` directory at the repo root. They are auto-discovered — no explicit listing in `plugin.json` needed — but adding `"commands": ["./commands/"]` makes the path explicit and is recommended.

### Command frontmatter

```yaml
---
description: One-line description shown in /help output.
---
```

- `description` is the only frontmatter field needed.
- Use `$ARGUMENTS` in the body to capture anything the user types after the command name.
- The body is prose instruction — write it as a prompt that Claude will follow when the command is invoked.

### Gotchas

- Command files must be **flat `.md` files** directly inside `commands/` — do not nest them in subdirectories.
- `disable-model-invocation: true` can be set in frontmatter to prevent Claude from auto-running the command; omit it for normal interactive commands.

---

## Version Bumping Convention

| Change | Version bump |
|---|---|
| New skill added | Minor (`1.0.0` → `1.1.0`) |
| New command added | Minor (`1.0.0` → `1.1.0`) |
| Bug fix in existing skill or command | Patch (`1.1.0` → `1.1.1`) |
| Breaking change to manifest structure | Major (`1.x.x` → `2.0.0`) |
