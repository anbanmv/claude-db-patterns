---
name: database-migrations
description: Schema versioning, migration tools (Flyway, Liquibase, Alembic, Django, Prisma, golang-migrate), zero-downtime patterns, lock timeouts, migration testing, Kubernetes init containers, multi-tenant migrations, and rollback strategies for production databases.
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
- Setting up CI/CD to run and test migrations automatically
- Deploying migrations in Kubernetes with init containers
- Running migrations across multiple tenant schemas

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

## Prisma Migrate (TypeScript / JavaScript)

### Setup and initial migration

```bash
# Install
npm install prisma @prisma/client
npx prisma init                         # creates prisma/schema.prisma + .env

# Generate migration from schema changes (creates SQL + records in migration history)
npx prisma migrate dev --name add_email_index

# Apply pending migrations in production (no shadow DB, no prompts)
npx prisma migrate deploy
```

> `prisma migrate dev` uses a **shadow database** to diff your schema — requires a second database that Prisma can create and drop freely. In production, always use `prisma migrate deploy`.

### pgbouncer compatibility

```
# .env / DATABASE_URL
DATABASE_URL="postgresql://user:pass@localhost:6432/mydb?pgbouncer=true&connection_limit=1"
```

Prisma holds a single long-lived connection for migrations — `pgbouncer=true` disables prepared statements and `connection_limit=1` prevents competing connections during the migration run.

### Manual migration (bypass auto-diff)

```bash
# Create an empty migration file — write the SQL yourself
npx prisma migrate dev --name backfill_display_name --create-only
# Edit prisma/migrations/<timestamp>_backfill_display_name/migration.sql
# Then apply
npx prisma migrate dev
```

### Checking state

```bash
npx prisma migrate status               # show applied / pending / failed migrations
npx prisma db pull                      # reverse-engineer DB schema into schema.prisma
```

---

## Django Migrations

### Creating and applying

```bash
# Auto-generate migration from model changes
python manage.py makemigrations

# Apply pending migrations
python manage.py migrate

# Apply migrations for a specific app
python manage.py migrate myapp

# Show migration status
python manage.py showmigrations
```

### Writing a data migration

```python
# myapp/migrations/0005_backfill_display_name.py
from django.db import migrations

def backfill_display_name(apps, schema_editor):
    User = apps.get_model('myapp', 'User')
    # Use batched updates to avoid locking the table
    for user in User.objects.filter(display_name='').iterator(chunk_size=1000):
        user.display_name = user.full_name
        user.save(update_fields=['display_name'])

def reverse_backfill(apps, schema_editor):
    pass    # data migration — no meaningful reverse

class Migration(migrations.Migration):
    dependencies = [('myapp', '0004_add_display_name')]

    operations = [
        migrations.RunPython(backfill_display_name, reverse_backfill),
    ]
```

### RunSQL for raw DDL

```python
operations = [
    migrations.RunSQL(
        sql="CREATE INDEX CONCURRENTLY idx_users_email ON myapp_user (email);",
        reverse_sql="DROP INDEX IF EXISTS idx_users_email;",
        state_operations=[
            migrations.AlterField(
                model_name='user',
                name='email',
                field=models.EmailField(db_index=True),
            )
        ],
    )
]
```

> `CREATE INDEX CONCURRENTLY` cannot run inside a transaction. Wrap the migration class with `atomic = False` to disable Django's transaction wrapping:

```python
class Migration(migrations.Migration):
    atomic = False    # required for CONCURRENTLY on PostgreSQL
    ...
```

### Squashing migrations

```bash
# Collapse migrations 0001–0050 into a single file (reduces startup time)
python manage.py squashmigrations myapp 0001 0050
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

## Lock Timeouts

A migration waiting for a table lock queues behind any long-running query and **blocks every subsequent query on that table** for the duration of the wait — potentially cascading into an outage. Always set a lock timeout before any DDL in production.

### PostgreSQL

```sql
-- Set at the session level before your migration SQL
SET lock_timeout = '2s';            -- fail if lock not acquired within 2 s
SET statement_timeout = '30s';      -- fail if the statement runs longer than 30 s

-- Example: safe ALTER TABLE with lock timeout
SET lock_timeout = '2s';
ALTER TABLE orders ADD COLUMN notes TEXT;
```

Run the migration with retry logic — if the lock timeout fires, wait and retry rather than aborting the deploy:

```python
import time
import psycopg2

def run_with_lock_retry(conn, sql, retries=5, delay=5):
    for attempt in range(retries):
        try:
            with conn.cursor() as cur:
                cur.execute("SET lock_timeout = '2s'")
                cur.execute(sql)
            conn.commit()
            return
        except psycopg2.errors.LockNotAvailable:
            conn.rollback()
            if attempt == retries - 1:
                raise
            time.sleep(delay)
```

### MySQL / MariaDB

```sql
-- innodb_lock_wait_timeout: seconds to wait before giving up on a row lock
SET SESSION innodb_lock_wait_timeout = 5;

-- For DDL: lock_wait_timeout controls metadata lock wait
SET SESSION lock_wait_timeout = 10;

-- Check for blocking queries before running migration
SELECT id, time, state, info FROM information_schema.PROCESSLIST
WHERE command != 'Sleep'
ORDER BY time DESC;
```

### ALTER TABLE lock behaviour reference

| Operation | PostgreSQL | MySQL 8.0 | MariaDB 10.6+ |
|-----------|-----------|-----------|---------------|
| Add nullable column | No lock (instant) | No lock (`INSTANT`) | No lock (`INSTANT`) |
| Add NOT NULL column with default | No lock (pg 11+, constant default) | Rebuild (brief lock) | Rebuild |
| Add index | No lock (`CONCURRENTLY`) | Online (`INPLACE`) | Online (`INPLACE`) |
| Drop column | Short lock | Rebuild | Rebuild |
| Change column type | Rebuild (exclusive lock) | Rebuild | Rebuild |
| Add foreign key | Short lock | Rebuild | Short lock |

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

## Testing Migrations in CI

Never deploy a migration that has only been tested against the target production database. A CI pipeline should validate both the `up` and `down` paths against a real database on every PR.

### GitHub Actions — full up/down test

```yaml
jobs:
  test-migrations:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_DB: testdb
          POSTGRES_USER: app
          POSTGRES_PASSWORD: secret
        ports: ['5432:5432']
        options: >-
          --health-cmd pg_isready
          --health-interval 5s
          --health-timeout 5s
          --health-retries 5

    steps:
      - uses: actions/checkout@v4

      - name: Apply all migrations (up)
        run: alembic upgrade head
        env:
          DATABASE_URL: postgresql://app:secret@localhost:5432/testdb

      - name: Roll back all migrations (down)
        run: alembic downgrade base
        env:
          DATABASE_URL: postgresql://app:secret@localhost:5432/testdb

      - name: Re-apply (verify idempotency)
        run: alembic upgrade head
        env:
          DATABASE_URL: postgresql://app:secret@localhost:5432/testdb
```

The up → down → up cycle catches:
- Migrations that fail to roll back
- Down migrations that leave the schema in an inconsistent state
- Errors in the up migration that only appear on a clean database

### Testing with golang-migrate

```yaml
      - name: Migrate up
        run: migrate -path db/migrations -database "$DATABASE_URL" up

      - name: Migrate down (full)
        run: migrate -path db/migrations -database "$DATABASE_URL" down -all

      - name: Migrate up again
        run: migrate -path db/migrations -database "$DATABASE_URL" up
```

### Validate migration SQL before applying (Flyway)

```bash
# Validate checksums + SQL without applying
mvn flyway:validate

# Dry-run (Flyway Teams): generate SQL without executing
mvn flyway:dryRun
```

---

## Kubernetes — Init Container Pattern

In Kubernetes, run migrations in an **init container** that completes before the application container starts. This guarantees the schema is up to date before the first request is served, and prevents race conditions when multiple app pods start simultaneously.

```yaml
# deployment.yaml
spec:
  initContainers:
    - name: migrate
      image: myapp:latest           # same image as the app — contains migration files
      command: ["alembic", "upgrade", "head"]
      env:
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: db-secret
              key: url
      resources:
        requests:
          memory: "128Mi"
          cpu: "100m"
        limits:
          memory: "256Mi"
          cpu: "500m"

  containers:
    - name: app
      image: myapp:latest
      # App container only starts after initContainers all exit 0
```

**Key properties of this pattern:**
- If the migration fails (non-zero exit), Kubernetes retries the init container and holds the app container.
- In a rolling deploy, new pods run the migration before accepting traffic — old pods continue serving with the old schema. **Migrations must be backward compatible** (Expand–Contract) for this to be safe.
- Use a Kubernetes `Job` instead of an init container when you want migrations to run exactly once across the cluster (not once per pod).

```yaml
# migration-job.yaml — run once per deploy, not per pod
apiVersion: batch/v1
kind: Job
metadata:
  name: db-migrate-{{ .Release.Revision }}   # Helm: unique name per release
spec:
  ttlSecondsAfterFinished: 300               # clean up completed job after 5 min
  template:
    spec:
      restartPolicy: OnFailure
      containers:
        - name: migrate
          image: myapp:latest
          command: ["alembic", "upgrade", "head"]
          env:
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: db-secret
                  key: url
```

---

## Multi-Tenant Migrations

In a schema-per-tenant architecture (common with PostgreSQL `search_path`), the same migration must be applied to every tenant schema. Run migrations iteratively rather than duplicating migration files.

### PostgreSQL — search_path per tenant (Python)

```python
import psycopg2

TENANTS = ["tenant_acme", "tenant_globex", "tenant_initech"]

def migrate_all_tenants(dsn: str, tenants: list[str]):
    conn = psycopg2.connect(dsn)
    try:
        for schema in tenants:
            with conn.cursor() as cur:
                # Scope all DDL to this tenant's schema
                cur.execute(f"SET search_path TO {schema}, public")
                cur.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS notes TEXT")
            conn.commit()
            print(f"Migrated {schema}")
    finally:
        conn.close()
```

> Use `ADD COLUMN IF NOT EXISTS` (PostgreSQL 9.6+) to make per-tenant migrations idempotent — safe to re-run if a previous run was interrupted.

### Alembic with dynamic schema (multi-tenant)

```python
# env.py — run migrations once per schema
from alembic import context
from sqlalchemy import engine_from_config, text

def run_migrations_online():
    connectable = engine_from_config(config.get_section(config.config_ini_section))
    tenants = get_tenant_list()   # fetch from a tenants registry table or config

    with connectable.connect() as connection:
        for schema in tenants:
            connection.execute(text(f"SET search_path TO {schema}"))
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                version_table_schema=schema,   # keep alembic_version per schema
            )
            with context.begin_transaction():
                context.run_migrations()
```

### MySQL — database-per-tenant

```python
import subprocess

TENANT_DATABASES = ["tenant_acme", "tenant_globex"]

for db in TENANT_DATABASES:
    result = subprocess.run(
        ["migrate", "-path", "db/migrations",
         "-database", f"mysql://user:pass@localhost/{db}", "up"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"Failed for {db}: {result.stderr}")
        raise SystemExit(1)
    print(f"Migrated {db}")
```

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
| No lock timeout on DDL in production | Lock wait queues behind long queries; cascades into table-wide outage | Always `SET lock_timeout = '2s'` before DDL; retry on `LockNotAvailable` |
| Only testing `up` migrations in CI | Down migration bugs discovered in a production incident | Run up → down → up in CI on every PR |
| Running `prisma migrate dev` in production | Requires a shadow DB it can create/drop; unsafe against production data | Use `prisma migrate deploy` in all non-development environments |
| Django `atomic = True` (default) with `CREATE INDEX CONCURRENTLY` | CONCURRENTLY cannot run inside a transaction — migration fails | Set `atomic = False` on migrations that use `CONCURRENTLY` |
| One migration file per pod in Kubernetes rolling deploy | Multiple pods run the same migration concurrently — race condition | Use an init container or a pre-deploy Job to run migrations exactly once |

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
| Lock timeout (PostgreSQL) | `SET lock_timeout = '2s'` before DDL; retry on `LockNotAvailable` |
| Lock timeout (MySQL) | `SET SESSION lock_wait_timeout = 10` before DDL |
| Prisma production deploy | `npx prisma migrate deploy` (no shadow DB, no prompts) |
| Django CONCURRENTLY index | Set `atomic = False` on the migration class |
| Kubernetes migration | Init container with migration command; app container waits for exit 0 |
| CI migration test | Run up → down → up against a real DB in GitHub Actions |
| Multi-tenant (PostgreSQL) | `SET search_path TO {schema}` per tenant; use `ADD COLUMN IF NOT EXISTS` |

---

## Related

- Skill: `mysql-patterns` — MySQL/MariaDB schema design and index patterns
- Skill: `postgres-patterns` — PostgreSQL-specific migration and index patterns
- Skill: `sqlite-patterns` — SQLite migrations and Room migration patterns
- Skill: `mongodb-patterns` — MongoDB schema evolution patterns
