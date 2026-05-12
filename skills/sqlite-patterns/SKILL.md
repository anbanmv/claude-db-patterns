---
name: sqlite-patterns
description: SQLite schema design, query optimization, indexing, transactions, WAL mode, and embedded database patterns for mobile, desktop, and server-side applications.
origin: claude-db-patterns
author: anbanmv
---

# SQLite Patterns

Quick reference for SQLite best practices across mobile, desktop, and embedded use cases.

## How It Works

SQLite is a self-contained, serverless, embedded relational database engine. The entire database lives in a single file on disk. There is no separate server process — the database engine runs inside the application. SQLite supports a large subset of SQL including transactions, indexes, triggers, and views. It uses dynamic typing with type affinity rather than strict column types. Concurrent reads are allowed; writes are serialized with a database-level lock. WAL (Write-Ahead Logging) mode significantly improves concurrent read/write performance and is the recommended mode for most applications.

## When to Activate

- Building Android, iOS, or desktop applications with a local database
- Using SQLite as an embedded database in a server-side application
- Working with Room (Android), Core Data (iOS), or direct SQLite APIs
- Optimizing SQLite query performance
- Configuring WAL mode, connection settings, or PRAGMA options
- Migrating SQLite schemas without losing data

## Index Cheat Sheet

| Query Pattern | Index Type | Example |
|--------------|------------|---------|
| `WHERE col = value` | Single column | `CREATE INDEX idx ON t (col)` |
| `WHERE a = x AND b > y` | Composite | `CREATE INDEX idx ON t (a, b)` |
| `ORDER BY col` without filter | Single column | `CREATE INDEX idx ON t (col)` |
| Covering query | Covering index | `CREATE INDEX idx ON t (a, b, c)` |
| Unique constraint | Unique | `CREATE UNIQUE INDEX idx ON t (email)` |
| Partial index (SQLite 3.8.9+) | Partial | `CREATE INDEX idx ON t (col) WHERE active = 1` |

**Composite index column order:** equality predicates first, then the sort column, then range predicates.

## Data Type Affinity

SQLite uses type affinity, not strict types. A column declared as `INTEGER` can store text; SQLite coerces values where possible.

| Use Case | Declared Type | Affinity |
|----------|--------------|----------|
| Primary key (auto) | `INTEGER PRIMARY KEY` | Integer (aliases rowid) |
| Text | `TEXT` | Text |
| Numbers | `REAL` | Real |
| Exact decimals (money) | `NUMERIC` or store as `INTEGER` cents | Numeric |
| Booleans | `INTEGER` (0/1) | Integer |
| Dates/times | `TEXT` (ISO 8601) or `INTEGER` (Unix epoch) | Text / Integer |
| Blobs | `BLOB` | Blob |

> SQLite has no native `BOOLEAN`, `DATE`, or `DATETIME` type. Store dates as ISO 8601 text (`2024-01-15T10:30:00Z`) or Unix epoch integers for easy sorting and comparison.

## Core Patterns

### Table Template

```sql
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','processing','shipped','cancelled')),
    total_cents INTEGER NOT NULL,              -- store money as integer cents
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    deleted_at  TEXT    DEFAULT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- Index frequently queried columns
CREATE INDEX IF NOT EXISTS idx_orders_user_status ON orders (user_id, status)
    WHERE deleted_at IS NULL;

-- Keep updated_at current via trigger
CREATE TRIGGER IF NOT EXISTS orders_updated_at
AFTER UPDATE ON orders
BEGIN
    UPDATE orders SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    WHERE id = NEW.id;
END;
```

### UPSERT (INSERT OR REPLACE / ON CONFLICT)

```sql
-- Insert or replace entire row (resets all fields including id if not careful)
INSERT OR REPLACE INTO user_settings (user_id, key, value)
VALUES (123, 'theme', 'dark');

-- Preferred: ON CONFLICT DO UPDATE (SQLite 3.24+) — only updates specified fields
INSERT INTO user_settings (user_id, key, value)
VALUES (123, 'theme', 'dark')
ON CONFLICT (user_id, key)
DO UPDATE SET value = excluded.value,
              updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now');
```

### Cursor Pagination (Keyset)

```sql
-- First page
SELECT id, title, created_at FROM articles
WHERE deleted_at IS NULL
ORDER BY created_at DESC, id DESC
LIMIT 20;

-- Next page — pass last seen (created_at, id) as cursor
SELECT id, title, created_at FROM articles
WHERE deleted_at IS NULL
  AND (created_at < :last_created_at
       OR (created_at = :last_created_at AND id < :last_id))
ORDER BY created_at DESC, id DESC
LIMIT 20;
```

> Avoid `LIMIT n OFFSET m` for deep pages — SQLite scans and discards all preceding rows.

### Full-Text Search (FTS5)

```sql
-- Create FTS5 virtual table
CREATE VIRTUAL TABLE articles_fts USING fts5(
    title,
    body,
    content='articles',     -- content table (external content)
    content_rowid='id'
);

-- Keep FTS in sync via triggers
CREATE TRIGGER articles_fts_insert AFTER INSERT ON articles BEGIN
    INSERT INTO articles_fts(rowid, title, body) VALUES (new.id, new.title, new.body);
END;
CREATE TRIGGER articles_fts_delete AFTER DELETE ON articles BEGIN
    INSERT INTO articles_fts(articles_fts, rowid, title, body)
    VALUES ('delete', old.id, old.title, old.body);
END;
CREATE TRIGGER articles_fts_update AFTER UPDATE ON articles BEGIN
    INSERT INTO articles_fts(articles_fts, rowid, title, body)
    VALUES ('delete', old.id, old.title, old.body);
    INSERT INTO articles_fts(rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- Query
SELECT articles.id, articles.title, rank
FROM articles_fts
JOIN articles ON articles.id = articles_fts.rowid
WHERE articles_fts MATCH 'sqlite patterns'
ORDER BY rank
LIMIT 20;
```

### JSON Support (SQLite 3.38+)

```sql
-- Store JSON in a TEXT column
CREATE TABLE events (
    id      INTEGER PRIMARY KEY,
    payload TEXT NOT NULL   -- store as JSON string
);

-- Query JSON fields
SELECT id, json_extract(payload, '$.user_id') AS user_id
FROM events
WHERE json_extract(payload, '$.type') = 'purchase';

-- Index a JSON path (generated column + index)
ALTER TABLE events ADD COLUMN event_type TEXT
    GENERATED ALWAYS AS (json_extract(payload, '$.type')) VIRTUAL;
CREATE INDEX idx_events_type ON events (event_type);
```

## Transactions

```python
import sqlite3
from contextlib import contextmanager

conn = sqlite3.connect("app.db", check_same_thread=False)
conn.row_factory = sqlite3.Row   # access columns by name

@contextmanager
def transaction(conn):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise

# Usage
with transaction(conn):
    conn.execute(
        "UPDATE accounts SET balance = balance - ? WHERE id = ?",
        (amount, from_id)
    )
    conn.execute(
        "UPDATE accounts SET balance = balance + ? WHERE id = ?",
        (amount, to_id)
    )
```

### Savepoints (Nested Transactions)

```sql
SAVEPOINT outer_op;
    -- do work
    SAVEPOINT inner_op;
        -- do more work
    RELEASE SAVEPOINT inner_op;   -- commit inner
RELEASE SAVEPOINT outer_op;      -- commit outer

-- Or rollback just the inner part
ROLLBACK TO SAVEPOINT inner_op;
```

## WAL Mode and PRAGMA Configuration

WAL mode should be enabled for almost all applications. It allows concurrent readers while a write is in progress and is significantly faster for write-heavy workloads.

```python
import sqlite3

def get_connection(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row

    # Enable WAL mode — survives connection restarts
    conn.execute("PRAGMA journal_mode = WAL")

    # Foreign key enforcement (off by default — must set per connection)
    conn.execute("PRAGMA foreign_keys = ON")

    # Increase cache size (negative = KiB; -64000 = 64 MB)
    conn.execute("PRAGMA cache_size = -64000")

    # Synchronous mode: NORMAL is safe with WAL; FULL is slower but extra safe
    conn.execute("PRAGMA synchronous = NORMAL")

    # Auto-vacuum to reclaim space from deleted rows
    conn.execute("PRAGMA auto_vacuum = INCREMENTAL")

    # Busy timeout — wait up to 5s before returning SQLITE_BUSY
    conn.execute("PRAGMA busy_timeout = 5000")

    return conn
```

> **PRAGMA settings are per-connection.** `journal_mode` and `auto_vacuum` persist to the database file; others (`foreign_keys`, `cache_size`, `synchronous`, `busy_timeout`) must be set on every new connection.

## Android / Room Integration

Room is the recommended SQLite abstraction on Android. It generates boilerplate and enforces schema migrations.

```kotlin
// Entity
@Entity(
    tableName = "orders",
    indices = [Index(value = ["user_id", "status"])]
)
data class Order(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    @ColumnInfo(name = "user_id") val userId: Long,
    val status: String = "pending",
    @ColumnInfo(name = "total_cents") val totalCents: Int,
    @ColumnInfo(name = "created_at") val createdAt: String = Instant.now().toString(),
)

// DAO
@Dao
interface OrderDao {
    @Query("SELECT * FROM orders WHERE user_id = :userId AND deleted_at IS NULL ORDER BY created_at DESC")
    fun getOrdersByUser(userId: Long): Flow<List<Order>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(order: Order): Long

    @Query("UPDATE orders SET status = :status WHERE id = :id")
    suspend fun updateStatus(id: Long, status: String)
}

// Database — enable WAL via openHelperFactory or SupportSQLiteOpenHelper
@Database(entities = [Order::class], version = 1)
abstract class AppDatabase : RoomDatabase() {
    abstract fun orderDao(): OrderDao

    companion object {
        fun build(context: Context) = Room.databaseBuilder(
            context, AppDatabase::class.java, "app.db"
        ).setJournalMode(JournalMode.WRITE_AHEAD_LOGGING)
         .build()
    }
}
```

### Room Migrations

```kotlin
val MIGRATION_1_2 = object : Migration(1, 2) {
    override fun migrate(db: SupportSQLiteDatabase) {
        // Always use ALTER TABLE ADD COLUMN for additive changes
        db.execSQL("ALTER TABLE orders ADD COLUMN notes TEXT DEFAULT NULL")
        // Never DROP and re-CREATE in a migration — data loss risk
    }
}

Room.databaseBuilder(context, AppDatabase::class.java, "app.db")
    .addMigrations(MIGRATION_1_2)
    .build()
```

## Performance Diagnostics

```sql
-- Check query plan (does it use an index?)
EXPLAIN QUERY PLAN
SELECT * FROM orders WHERE user_id = 1 AND status = 'pending';
-- Look for: "SEARCH orders USING INDEX" (good) vs "SCAN orders" (bad)

-- List all indexes on a table
PRAGMA index_list('orders');

-- Show columns in an index
PRAGMA index_info('idx_orders_user_status');

-- Table statistics (updated by ANALYZE)
SELECT * FROM sqlite_stat1 WHERE tbl = 'orders';

-- Rebuild statistics after bulk inserts
ANALYZE orders;

-- Reclaim space after deletes (with auto_vacuum = NONE)
VACUUM;

-- Incremental vacuum (with auto_vacuum = INCREMENTAL)
PRAGMA incremental_vacuum(100);   -- reclaim 100 pages
```

## Schema Migrations (Without ORM)

```python
MIGRATIONS = [
    # Version 1 → 2
    """ALTER TABLE orders ADD COLUMN notes TEXT DEFAULT NULL""",
    # Version 2 → 3
    """
    CREATE TABLE IF NOT EXISTS tags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE
    )
    """,
]

def migrate(conn: sqlite3.Connection):
    conn.execute("PRAGMA foreign_keys = OFF")   # disable during migration
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for i, sql in enumerate(MIGRATIONS[current:], start=current + 1):
        conn.execute(sql)
        conn.execute(f"PRAGMA user_version = {i}")
        conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")
```

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| Not enabling WAL mode | Readers block writers; poor concurrency | Set `PRAGMA journal_mode = WAL` on first connect |
| Not enabling foreign keys | FK constraints silently not enforced | Set `PRAGMA foreign_keys = ON` on every connection |
| `LIMIT n OFFSET m` pagination | O(n) scan to skip rows | Use keyset pagination |
| Storing money as `REAL` | Floating-point rounding errors | Store as `INTEGER` cents |
| `INSERT OR REPLACE` for updates | Deletes and re-inserts the row; resets auto-generated fields | Use `ON CONFLICT DO UPDATE` (SQLite 3.24+) |
| Opening a new connection per query | Overhead of file open + PRAGMA setup on every query | Use a connection pool or single long-lived connection |
| No `busy_timeout` | `SQLITE_BUSY` errors under concurrent writes | Set `PRAGMA busy_timeout = 5000` |
| Dropping and re-creating tables in migrations | Data loss; irreversible | Use `ALTER TABLE ADD COLUMN`; create new tables |
| Storing dates as localised strings | Sort and comparison errors across timezones | Store as ISO 8601 UTC text or Unix epoch integer |
| Large `BLOB` columns in main table | Slows full-table queries and vacuums | Store large blobs in a separate table or on disk |

## Examples

**Add a settings table with upsert:**
Use `CREATE TABLE IF NOT EXISTS` with a `UNIQUE` constraint on `(user_id, key)`, then `INSERT ... ON CONFLICT DO UPDATE` to upsert.

**Implement full-text search in an Android app:**
Create an FTS5 virtual table backed by your main content table. Maintain it with `AFTER INSERT/UPDATE/DELETE` triggers. Query with `MATCH` and sort by `rank`.

**Schema migration in Room:**
Implement `Migration(oldVersion, newVersion)` using only `ALTER TABLE ADD COLUMN` for additive changes. Never re-create tables — use a new table + data copy + drop if a structural change is needed.

**Enable WAL mode for an Android Room database:**
Call `.setJournalMode(JournalMode.WRITE_AHEAD_LOGGING)` on the `RoomDatabase.Builder`. Room will set the PRAGMA automatically.

## Quick Reference

| Pattern | When to Use |
|---------|-------------|
| `PRAGMA journal_mode = WAL` | Always — improves concurrent read/write |
| `PRAGMA foreign_keys = ON` | Always — FK constraints off by default |
| `PRAGMA busy_timeout = 5000` | Any multi-threaded or multi-process access |
| `INTEGER PRIMARY KEY` | Auto-increment rowid alias — most efficient PK |
| Store money as `INTEGER` cents | Avoid floating-point rounding |
| Store dates as ISO 8601 UTC text | Portable, sortable, human-readable |
| `ON CONFLICT DO UPDATE` | Upsert without resetting unrelated fields |
| Keyset pagination | Deep pagination on large tables |
| FTS5 virtual table | Full-text search without external engine |
| `ANALYZE` after bulk insert | Keep query planner statistics fresh |

## Related

- Skill: `mysql-patterns` — MySQL/MariaDB for server-side relational workloads
- Skill: `postgres-patterns` — PostgreSQL for server-side relational workloads
- Skill: `mongodb-patterns` — document database patterns
- Skill: `redis-patterns` — caching layer to complement SQLite in mobile apps
