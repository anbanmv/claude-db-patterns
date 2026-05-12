---
name: database-migrations
description: Schema versioning, migration tools (Flyway, Liquibase, Alembic, golang-migrate), zero-downtime patterns, and rollback strategies for production databases.
origin: claude-db-patterns
author: anbanmv
---

# Database Migrations

Quick reference for safe, repeatable schema migrations across MySQL, PostgreSQL, SQLite, and MongoDB.

## How It Works

A migration is a versioned, ordered script that transforms a database schema from one state to the next. Migration tools track which scripts have already run (typically in a metadata table like `flyway_schema_history` or `alembic_version`) and apply only the new ones on startup or on demand. Every migration should be:

- **Idempotent where possible** — safe to re-run without side effects
- **Reversible** — a corresponding `down` migration undoes the change
- **Incremental** — one logical change per migration, not a bundle of unrelated changes
- **Backward compatible** — the old application code must still work while the new migration is deployed

## When to Activate

- Adding, removing, or renaming columns, tables, or indexes
- Choosing or configuring a migration tool for a new project
- Planning a zero-downtime schema change on a live production database
- Writing rollback strategies for schema changes
- Diagnosing a failed or stuck migration
- Setting up CI/CD to run migrations automatically

## Tool Comparison

| Tool | Languages / Ecosystems | Format | Reversible | Best For |
|---|---|---|---|---|
| **Flyway** | Java, any (SQL-first) | SQL files | Optional `U__` undo scripts | JVM apps, SQL-heavy teams |
| **Liquibase** | Java, any | XML / YAML / JSON / SQL | `<rollback>` blocks | Enterprise, multi-DB support |
| **Alembic** | Python (SQLAlchemy) | Python scripts | `downgrade()` function | Python/FastAPI/Django projects using SQLAlchemy |
| **Django migrations** | Python (Django ORM) | Python auto-generated | `reverse_sql` / `RunSQL` | Django projects |
| **golang-migrate** | Go, any (SQL-first) | SQL files | `*.down.sql` files | Go services, minimal deps |
| **Prisma Migrate** | TypeScript/JavaScript | Prisma schema diff | Not built-in (shadow DB) | Node/TypeScript projects using Prisma |
| **Room (Android)** | Kotlin/Java | Kotlin `Migration` objects | Manual | Android apps using Room |
| **Mongoose** | JavaScript | Manual scripts | Manual | MongoDB + Node.js |

---

## Flyway

Flyway discovers migration scripts by filename convention and applies them in version order.

### Naming convention

```
V{version}__{description}.sql          -- versioned (runs once)
U{version}__{description}.sql          -- undo (Flyway Teams)
R__{description}.sql                   -- repeatable (runs on checksum change)

Examples:
V1__create_users_table.sql
V2__add_email_index.sql
U2__add_email_index.sql                -- undo for V2
R__refresh_reporting_view.sql
```

### Minimal configuration (`flyway.conf`)

```properties
flyway.url=jdbc:postgresql://localhost:5432/myapp
flyway.user=app
flyway.password=secret
flyway.locations=filesystem:db/migrations
flyway.baselineOnMigrate=true          # set true if migrating an existing DB
flyway.validateOnMigrate=true          # fail fast if checksums mismatch
```

### Running via Maven

```xml
<plugin>
  <groupId>org.flywaydb</groupId>
  <artifactId>flyway-maven-plugin</artifactId>
  <version>10.10.0</version>
</plugin>
```

```bash
mvn flyway:migrate      # apply pending migrations
mvn flyway:info         # show migration status
mvn flyway:validate     # check checksums without migrating
mvn flyway:repair       # clear failed migration records
```

### Spring Boot auto-migration

Add `flyway-core` to `pom.xml` — Spring Boot auto-runs `flyway.migrate()` on startup. Place scripts in `src/main/resources/db/migration/`.

---

## Liquibase

Liquibase uses a `changelog` file that lists `changeSets`. Each `changeSet` has an `id` and `author` as its unique identifier.

### `db.changelog-master.yaml`

```yaml
databaseChangeLog:
  - include:
      file: db/changelog/0001_create_users.yaml
  - include:
      file: db/changelog/0002_add_email_index.yaml
```

### Individual changeset (`0001_create_users.yaml`)

```yaml
databaseChangeLog:
  - changeSet:
      id: 0001
      author: anban
      changes:
        - createTable:
            tableName: users
            columns:
              - column:
                  name: id
                  type: BIGINT
                  autoIncrement: true
                  constraints:
                    primaryKey: true
              - column:
                  name: email
                  type: VARCHAR(255)
                  constraints:
                    nullable: false
                    unique: true
              - column:
                  name: created_at
                  type: TIMESTAMP
                  defaultValueComputed: CURRENT_TIMESTAMP
      rollback:
        - dropTable:
            tableName: users
```

### Running Liquibase

```bash
liquibase update                        # apply pending changesets
liquibase rollbackCount 1               # roll back last changeset
liquibase status                        # show unapplied changesets
liquibase validate                      # check changelog for errors
```

---

## Alembic (Python / SQLAlchemy)

### Setup

```bash
pip install alembic sqlalchemy
alembic init alembic                    # creates alembic.ini + alembic/ directory
```

Configure `alembic.ini`:

```ini
sqlalchemy.url = postgresql+psycopg2://user:pass@localhost/myapp
```

### Generate a migration

```bash
alembic revision --autogenerate -m "add_email_index"
```

### Migration script (`alembic/versions/xxxx_add_email_index.py`)

```python
from alembic import op
import sqlalchemy as sa

revision = "xxxx"
down_revision = "yyyy"
branch_labels = None
depends_on = None

def upgrade():
    op.create_index("idx_users_email", "users", ["email"], unique=True)

def downgrade():
    op.drop_index("idx_users_email", table_name="users")
```

### Running Alembic

```bash
alembic upgrade head                    # apply all pending migrations
alembic downgrade -1                    # roll back one migration
alembic current                         # show current revision
alembic history --verbose               # show full migration history
alembic upgrade +2                      # apply next 2 migrations
```

### Running in application startup (FastAPI example)

```python
from alembic.config import Config
from alembic import command

def run_migrations():
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
```

---

## golang-migrate

### File naming

```
{version}_{description}.up.sql
{version}_{description}.down.sql

Examples:
000001_create_users_table.up.sql
000001_create_users_table.down.sql
000002_add_email_index.up.sql
000002_add_email_index.down.sql
```

### Running via CLI

```bash
migrate -path db/migrations -database "postgres://user:pass@localhost/myapp?sslmode=disable" up
migrate -path db/migrations -database "..." down 1      # roll back 1 step
migrate -path db/migrations -database "..." version     # show current version
migrate -path db/migrations -database "..." force 3     # force version without running SQL
```

### Running in Go code

```go
import (
    "github.com/golang-migrate/migrate/v4"
    _ "github.com/golang-migrate/migrate/v4/database/postgres"
    _ "github.com/golang-migrate/migrate/v4/source/file"
)

func runMigrations(dsn string) error {
    m, err := migrate.New("file://db/migrations", dsn)
    if err != nil {
        return err
    }
    if err := m.Up(); err != nil && err != migrate.ErrNoChange {
        return err
    }
    return nil
}
```

### Dirty state recovery

If a migration fails partway through, `golang-migrate` marks the version as "dirty". Fix the underlying issue, then:

```bash
migrate ... force {last_good_version}   # reset dirty flag to known-good version
migrate ... up                          # re-run from that version
```

---

## Zero-Downtime Migration Patterns

Schema changes that require a table lock or break existing application code cannot be applied to a live database without downtime — unless you decompose them into multiple backward-compatible steps.

### The Expand–Contract pattern

Deploy schema changes in three phases, each fully independent:

**Phase 1 — Expand:** Add the new column/table alongside the old. Old code still works.

```sql
-- Safe: adding a nullable column never locks the table on Postgres 11+ / MySQL 8.0+
ALTER TABLE users ADD COLUMN display_name TEXT;
```

**Phase 2 — Migrate:** Back-fill data and update application code to write to both old and new columns.

```sql
-- Back-fill in batches to avoid long-running locks
UPDATE users SET display_name = full_name WHERE display_name IS NULL LIMIT 1000;
-- Repeat until all rows are filled
```

**Phase 3 — Contract:** Once all app instances use the new column, remove the old one.

```sql
ALTER TABLE users DROP COLUMN full_name;
```

### Adding a NOT NULL column safely

Never add a `NOT NULL` column with no default to a table that has existing rows — it locks the table on most databases.

```sql
-- Step 1: add as nullable
ALTER TABLE orders ADD COLUMN region TEXT;

-- Step 2: back-fill in batches
UPDATE orders SET region = 'unknown' WHERE region IS NULL LIMIT 5000;

-- Step 3: add NOT NULL constraint + default (fast on Postgres 11+ with a constant default)
ALTER TABLE orders ALTER COLUMN region SET NOT NULL;
ALTER TABLE orders ALTER COLUMN region SET DEFAULT 'unknown';
```

### Renaming a column safely

```sql
-- Step 1: add new column
ALTER TABLE users ADD COLUMN username TEXT;

-- Step 2: copy data + keep in sync via trigger
UPDATE users SET username = login_name;

-- Step 3: deploy app to read/write new column
-- Step 4: drop old column and trigger
ALTER TABLE users DROP COLUMN login_name;
```

### Adding an index without locking (PostgreSQL)

```sql
-- CONCURRENTLY builds the index without holding a table lock
-- Cannot run inside a transaction block
CREATE INDEX CONCURRENTLY idx_orders_user_id ON orders (user_id);
```

MySQL/MariaDB builds most indexes online by default (`ALGORITHM=INPLACE`). For large tables, monitor with `SHOW PROCESSLIST`.

### Large table back-fills (batched updates)

Never run a single `UPDATE` on millions of rows — it holds locks for the entire duration.

```python
import time

BATCH = 5000
last_id = 0

while True:
    rows = db.execute(
        "UPDATE orders SET region = 'unknown' WHERE region IS NULL AND id > %s LIMIT %s",
        (last_id, BATCH)
    ).rowcount
    if rows == 0:
        break
    last_id += BATCH
    time.sleep(0.05)    # brief pause to release lock pressure
```

---

## Rollback Strategies

### Automated rollback (tool-managed)

Most tools provide a `down` or `rollback` command. Write `down` migrations as you write `up` migrations — not after the fact.

```bash
# Alembic
alembic downgrade -1

# golang-migrate
migrate ... down 1

# Flyway (Teams only)
flyway undo

# Liquibase
liquibase rollbackCount 1
```

### Manual rollback script

For destructive changes (DROP TABLE, DROP COLUMN), always prepare a rollback script before applying the migration:

```sql
-- rollback_V5.sql — run this if V5 migration needs to be reversed
CREATE TABLE archived_sessions AS SELECT * FROM sessions_backup;
-- (preserve data backup before dropping)
```

### What cannot be automatically rolled back

| Change | Why | Mitigation |
|---|---|---|
| `DROP TABLE` | Data is gone | Back up first; use soft-delete pattern |
| `DROP COLUMN` | Data is gone | Use Expand–Contract; keep column nullable before dropping |
| Data back-fills | Cannot undo data writes | Write idempotent migrations; back up before running |
| `TRUNCATE` | Data is gone | Never truncate in a migration |

---

## Version Tracking

### Schema version table (example — golang-migrate)

```sql
CREATE TABLE schema_migrations (
    version    BIGINT  NOT NULL,
    dirty      BOOLEAN NOT NULL
);
```

Flyway uses `flyway_schema_history`; Alembic uses `alembic_version`; Liquibase uses `databasechangelog`. Never edit these tables manually except to recover from a dirty/failed state.

### Checking current state

```bash
# Flyway
flyway info

# Alembic
alembic current
alembic history

# golang-migrate
migrate ... version

# Liquibase
liquibase status
```

---

## CI/CD Integration

### Run migrations before deploying the new app version

```yaml
# GitHub Actions example
jobs:
  deploy:
    steps:
      - name: Run database migrations
        run: |
          alembic upgrade head
        env:
          DATABASE_URL: ${{ secrets.DATABASE_URL }}

      - name: Deploy application
        run: ./deploy.sh
```

### Migration health check pattern (Go / startup)

```go
func main() {
    if err := runMigrations(os.Getenv("DATABASE_URL")); err != nil {
        log.Fatalf("migration failed: %v", err)
    }
    startServer()
}
```

Fail fast on migration errors — never start the application with an out-of-date schema.

---

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| Editing an already-applied migration | Tool checksum mismatch; other environments diverge | Never edit applied migrations — create a new one |
| `DROP COLUMN` without Expand–Contract | Data loss if rollback needed; breaks old app code during deploy | Use Expand–Contract; make column nullable first |
| Back-filling millions of rows in one `UPDATE` | Long-running lock; blocks reads/writes | Batch updates with `LIMIT` and a short sleep between batches |
| `NOT NULL` column with no default on existing table | Full table rewrite / lock on most databases | Add as nullable, back-fill, then add constraint |
| Mixing DDL and DML in one migration | Partial failure leaves schema in unknown state | One logical change per migration |
| Running migrations inside the app process without a lock | Concurrent deploys run the same migration twice | Use advisory locks or a dedicated migration job |
| Skipping `down` migrations | No safe rollback path | Write `downgrade()` / `.down.sql` alongside every `upgrade()` |
| Manual schema changes in production | Schema drifts from migration history; unrepeatable | All changes must go through migration scripts |

---

## Examples

**Add a new indexed column to a 50M-row table with zero downtime:**
Add the column as `NULL` first (no table lock), back-fill in batches of 5,000 rows with a short sleep between batches, then add the `NOT NULL` constraint and create the index with `CONCURRENTLY` (PostgreSQL) or `ALGORITHM=INPLACE` (MySQL).

**Rename a column across a rolling deploy:**
Use Expand–Contract: add the new column, back-fill, deploy app code that writes to both columns, then in a later deploy drop the old column.

**Recover from a dirty migration in golang-migrate:**
Fix the SQL that failed, then run `migrate ... force {version}` to mark the version as clean, followed by `migrate ... up` to re-apply.

**Run Alembic migrations automatically at FastAPI startup:**
Call `alembic upgrade head` via Python in the app startup event. Guard with a distributed lock (e.g. a PostgreSQL advisory lock) when running multiple instances.

---

## Quick Reference

| Task | Command / Pattern |
|---|---|
| Apply all pending | `alembic upgrade head` / `flyway migrate` / `migrate up` |
| Roll back one step | `alembic downgrade -1` / `migrate down 1` / `liquibase rollbackCount 1` |
| Check current version | `alembic current` / `flyway info` / `migrate version` |
| Add column, no lock | Add as `NULL` first, back-fill in batches, then add constraint |
| Add index, no lock | `CREATE INDEX CONCURRENTLY` (PostgreSQL) |
| Rename column safely | Expand–Contract over two deploys |
| Recover dirty state | `migrate force {version}` then `migrate up` |
| Large back-fill | Batch `UPDATE ... LIMIT 5000` with sleep between batches |

---

## Related

- Skill: `mysql-patterns` — MySQL/MariaDB schema design and index patterns
- Skill: `postgres-patterns` — PostgreSQL-specific migration and index patterns
- Skill: `sqlite-patterns` — SQLite migrations and Room migration patterns
- Skill: `mongodb-patterns` — MongoDB schema evolution patterns
