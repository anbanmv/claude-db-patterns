---
name: mysql-patterns
description: MySQL/MariaDB query optimization, schema design, indexing, transactions, replication, and connection management for production applications.
origin: claude-db-patterns
author: anbanmv
---

# MySQL/MariaDB Patterns

Quick reference for MySQL and MariaDB best practices across common backend use cases.

## How It Works

MySQL and MariaDB are relational databases using the InnoDB storage engine by default. InnoDB provides ACID transactions, row-level locking, and foreign key constraints. Queries are optimized by the query planner using available indexes; `EXPLAIN` reveals the execution plan. Connection pooling is essential — each connection consumes ~4–8 MB of RAM and establishing one takes ~10 ms. MariaDB is a drop-in MySQL-compatible fork with additional features (e.g. Aria engine, window functions from 10.2, temporal tables).

## When to Activate

- Writing SQL queries or migrations
- Designing or reviewing database schemas
- Diagnosing slow queries or deadlocks
- Configuring replication, connection pooling, or backups
- Hardening a MySQL/MariaDB instance for production
- Migrating from one MySQL/MariaDB version to another

## Index Cheat Sheet

| Query Pattern | Index Type | Example |
|--------------|------------|---------|
| `WHERE col = value` | B-tree (default) | `CREATE INDEX idx ON t (col)` |
| `WHERE col > value` | B-tree | `CREATE INDEX idx ON t (col)` |
| `WHERE a = x AND b > y` | Composite | `CREATE INDEX idx ON t (a, b)` |
| `FULLTEXT MATCH ... AGAINST` | FULLTEXT | `CREATE FULLTEXT INDEX idx ON t (col)` |
| JSON path queries | Functional (MySQL 8.0+) | `CREATE INDEX idx ON t ((col->>'$.field'))` |
| Spatial queries | SPATIAL | `CREATE SPATIAL INDEX idx ON t (geom)` |

**Composite index column order:** equality predicates first, then range predicates. The query planner stops using the index at the first range column.

## Data Type Quick Reference

| Use Case | Correct Type | Avoid |
|----------|-------------|-------|
| Surrogate PK (auto-increment) | `BIGINT UNSIGNED AUTO_INCREMENT` | `INT` (overflows at ~2B rows) |
| UUIDs stored as PK | `BINARY(16)` + `UUID_TO_BIN()` | `VARCHAR(36)` (wastes index space) |
| Short strings | `VARCHAR(n)` | `CHAR` for variable-length data |
| Timestamps (store in UTC) | `DATETIME` + store UTC in app | `TIMESTAMP` (Y2038 limit; auto-converts based on server TZ setting) |
| Exact decimals (money) | `DECIMAL(15,2)` | `FLOAT`, `DOUBLE` |
| Boolean flags | `TINYINT(1)` or `BIT(1)` | `ENUM('Y','N')` |
| Large text | `TEXT` / `MEDIUMTEXT` | `BLOB` for character data |
| JSON documents | `JSON` (MySQL 8.0+ / MariaDB 10.2+) | `TEXT` — no schema validation |

## Core Patterns

### UPSERT (INSERT ... ON DUPLICATE KEY UPDATE)

```sql
INSERT INTO user_settings (user_id, `key`, value)
VALUES (123, 'theme', 'dark')
ON DUPLICATE KEY UPDATE value = VALUES(value);
```

> **MySQL 8.0.20+:** `VALUES()` is deprecated — use the row alias syntax instead: `INSERT INTO user_settings (user_id, \`key\`, value) VALUES (123, 'theme', 'dark') AS new ON DUPLICATE KEY UPDATE value = new.value;`
> **MariaDB:** `VALUES()` is supported and remains the correct approach — the row alias syntax (`AS new`) is a MySQL-only feature and will cause a syntax error on MariaDB.

### Cursor Pagination (Keyset)

```sql
-- More efficient than LIMIT/OFFSET for deep pages
SELECT id, name, created_at
FROM products
WHERE (created_at, id) < (:last_created_at, :last_id)
ORDER BY created_at DESC, id DESC
LIMIT 20;
```

### Window Functions (MySQL 8.0+ / MariaDB 10.2+)

```sql
-- Running total per user
SELECT
    user_id,
    order_date,
    amount,
    SUM(amount) OVER (PARTITION BY user_id ORDER BY order_date) AS running_total
FROM orders;

-- Row number for deduplication
WITH ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY email ORDER BY created_at DESC) AS rn
    FROM users
)
DELETE FROM users WHERE id IN (SELECT id FROM ranked WHERE rn > 1);
```

### Soft Delete Pattern

```sql
ALTER TABLE orders ADD COLUMN deleted_at DATETIME DEFAULT NULL;
CREATE INDEX idx_orders_active ON orders (user_id, deleted_at);

-- Query active rows only
SELECT * FROM orders WHERE user_id = ? AND deleted_at IS NULL;

-- Soft delete
UPDATE orders SET deleted_at = NOW() WHERE id = ?;
```

### Full-Text Search

```sql
ALTER TABLE articles ADD FULLTEXT INDEX ft_idx (title, body);

-- Natural language mode
SELECT id, title, MATCH(title, body) AGAINST (:term) AS score
FROM articles
WHERE MATCH(title, body) AGAINST (:term IN NATURAL LANGUAGE MODE)
ORDER BY score DESC
LIMIT 20;

-- Boolean mode (prefix / exclusion)
SELECT id, title FROM articles
WHERE MATCH(title, body) AGAINST ('+mysql -oracle' IN BOOLEAN MODE);
```

### JSON Columns (MySQL 8.0+ / MariaDB 10.2+)

```sql
CREATE TABLE events (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    payload JSON NOT NULL,
    -- Functional index on a JSON path (MySQL 8.0+)
    created_at DATETIME AS (payload->>'$.created_at') STORED,
    INDEX idx_created_at (created_at)
);

-- Query JSON path
SELECT id, payload->>'$.user_id' AS user_id
FROM events
WHERE payload->>'$.type' = 'purchase';
```

## Transactions

```python
import mysql.connector

conn = mysql.connector.connect(
    host='localhost', user='app', password='secret', database='shop'
)
conn.autocommit = False
cursor = conn.cursor()

try:
    cursor.execute(
        "UPDATE accounts SET balance = balance - %s WHERE id = %s",
        (amount, from_id)
    )
    cursor.execute(
        "UPDATE accounts SET balance = balance + %s WHERE id = %s",
        (amount, to_id)
    )
    conn.commit()
except Exception:
    conn.rollback()
    raise
finally:
    cursor.close()
    conn.close()
```

**Isolation levels** (set per-session or globally):

| Level | Dirty Read | Non-Repeatable Read | Phantom Read |
|-------|-----------|---------------------|--------------|
| `READ UNCOMMITTED` | Yes | Yes | Yes |
| `READ COMMITTED` | No | Yes | Yes |
| `REPEATABLE READ` *(default)* | No | No | No (InnoDB gap locks) |
| `SERIALIZABLE` | No | No | No |

```sql
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
```

### Deadlock Avoidance

- Always lock rows in the same order across transactions.
- Keep transactions short — acquire locks late, release early.
- Use `SELECT ... FOR UPDATE SKIP LOCKED` for queue-style workloads (MySQL 8.0+ / MariaDB 10.6+):

```sql
START TRANSACTION;
SELECT id FROM jobs
WHERE status = 'pending'
ORDER BY created_at
LIMIT 1
FOR UPDATE SKIP LOCKED;

UPDATE jobs SET status = 'processing', started_at = NOW() WHERE id = ?;
COMMIT;
```

- Inspect the last deadlock: `SHOW ENGINE INNODB STATUS\G`

## Connection Management

### Connection Pooling (Python — mysql-connector-python / SQLAlchemy)

```python
from sqlalchemy import create_engine

engine = create_engine(
    "mysql+mysqlconnector://user:pass@host/db",
    pool_size=10,          # Persistent connections
    max_overflow=5,        # Burst connections above pool_size
    pool_timeout=30,       # Seconds to wait for a connection
    pool_recycle=240,      # Must be below server wait_timeout (e.g. 240 if wait_timeout=300)
    pool_pre_ping=True,    # Validate connection before use
    connect_args={"connect_timeout": 5},
)
```

> Set `pool_recycle` strictly below the server's `wait_timeout` value. If `wait_timeout=300` (5 min), use `pool_recycle=240` or less — otherwise the pool reuses connections the server has already dropped, causing `Lost connection to MySQL server` errors.

### Connection Pooling (Node.js — mysql2)

```javascript
import mysql from 'mysql2/promise';

const pool = mysql.createPool({
  host: 'localhost',
  user: 'app',
  password: 'secret',
  database: 'shop',
  waitForConnections: true,
  connectionLimit: 10,
  queueLimit: 0,
  enableKeepAlive: true,
  keepAliveInitialDelay: 30000,
});

// Always use the pool, never individual connections in a web server
const [rows] = await pool.query('SELECT * FROM products WHERE id = ?', [id]);
```

## Performance Diagnostics

### EXPLAIN / EXPLAIN ANALYZE

```sql
-- Check query plan
EXPLAIN SELECT * FROM orders WHERE user_id = 123 AND status = 'pending';

-- EXPLAIN ANALYZE runs the query and shows actual row estimates (MySQL 8.0.18+ / MariaDB 10.9+)
EXPLAIN ANALYZE SELECT * FROM orders WHERE user_id = 123;
```

Key columns to watch in `EXPLAIN` output:

| Column | Bad Sign |
|--------|----------|
| `type` | `ALL` (full table scan) |
| `key` | `NULL` (no index used) |
| `rows` | Very high estimate |
| `Extra` | `Using filesort`, `Using temporary` |

### Slow Query Log

```sql
-- Enable at runtime
SET GLOBAL slow_query_log = 'ON';
SET GLOBAL long_query_time = 1;          -- Log queries > 1 s
SET GLOBAL slow_query_log_file = '/var/log/mysql/slow.log';
SET GLOBAL log_queries_not_using_indexes = 'ON';
```

Parse the log with `pt-query-digest` (Percona Toolkit) for aggregated analysis.

### Useful Diagnostics Queries

```sql
-- Currently running queries
SELECT id, user, host, db, time, state, info
FROM information_schema.PROCESSLIST
WHERE command != 'Sleep'
ORDER BY time DESC;

-- Find missing indexes on foreign keys
SELECT
    kcu.table_name,
    kcu.column_name,
    kcu.constraint_name
FROM information_schema.KEY_COLUMN_USAGE kcu
LEFT JOIN information_schema.STATISTICS s
    ON s.table_schema = kcu.table_schema
    AND s.table_name = kcu.table_name
    AND s.column_name = kcu.column_name
WHERE kcu.table_schema = DATABASE()
    AND kcu.referenced_table_name IS NOT NULL
    AND s.column_name IS NULL;

-- Table sizes
SELECT
    table_name,
    ROUND((data_length + index_length) / 1024 / 1024, 2) AS size_mb,
    table_rows
FROM information_schema.TABLES
WHERE table_schema = DATABASE()
ORDER BY size_mb DESC;
```

## Schema Design

### Auto-Increment Primary Keys

```sql
CREATE TABLE orders (
    id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id   BIGINT UNSIGNED NOT NULL,
    status    ENUM('pending','processing','shipped','cancelled') NOT NULL DEFAULT 'pending',
    total     DECIMAL(15,2) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    INDEX idx_user_status (user_id, status),
    INDEX idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

> Use `utf8mb4` (not `utf8`) — MySQL's `utf8` is a 3-byte subset that cannot store emoji or supplementary Unicode characters.

### UUID as Binary Primary Key

```sql
CREATE TABLE sessions (
    id      BINARY(16)  NOT NULL DEFAULT (UUID_TO_BIN(UUID(), TRUE)),
    user_id BIGINT UNSIGNED NOT NULL,
    data    JSON,
    expires_at DATETIME NOT NULL,
    PRIMARY KEY (id)
) ENGINE=InnoDB;

-- Insert / select
INSERT INTO sessions (user_id, data, expires_at) VALUES (?, ?, ?);
SELECT BIN_TO_UUID(id, TRUE) AS id, user_id FROM sessions WHERE id = UUID_TO_BIN(?, TRUE);
```

### Collation Reference

| Collation | Behaviour | Use When |
|-----------|-----------|----------|
| `utf8mb4_unicode_ci` | Case + accent insensitive; correct Unicode sort | General default (MySQL 5.x / MariaDB) |
| `utf8mb4_0900_ai_ci` | Same but UCA 9.0 — faster | New schemas on MySQL 8.0+ |
| `utf8mb4_bin` | Byte-exact, case-sensitive | Tokens, hashes, case-sensitive identifiers |
| `utf8mb4_general_ci` | Case insensitive; incorrect Unicode sort | Legacy — avoid on new schemas |

Mixed collations across `JOIN` columns cause implicit conversion and prevent index use. Keep the same collation on every column that participates in a join or comparison.

## Table Partitioning

Partitioning splits a large table into smaller physical segments. The planner prunes irrelevant partitions automatically when the `WHERE` clause filters on the partition key — but only when the predicate matches the partition expression exactly.

**Key constraints:**
- Foreign keys are not supported on partitioned tables (neither side).
- Every unique index (including the PRIMARY KEY) must include the partition column.

### PARTITION BY RANGE (time-series and log tables)

```sql
-- COLUMNS variant (MySQL 8.0+ / MariaDB 10.2+) accepts DATETIME directly —
-- no YEAR() or TO_DAYS() wrapping needed, and pruning is more precise.
CREATE TABLE events (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    occurred_at DATETIME NOT NULL,
    type        VARCHAR(64) NOT NULL,
    payload     JSON,
    PRIMARY KEY (id, occurred_at)   -- partition key must appear in every unique index
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
PARTITION BY RANGE COLUMNS (occurred_at) (
    PARTITION p2024_q1 VALUES LESS THAN ('2024-04-01'),
    PARTITION p2024_q2 VALUES LESS THAN ('2024-07-01'),
    PARTITION p2024_q3 VALUES LESS THAN ('2024-10-01'),
    PARTITION p2024_q4 VALUES LESS THAN ('2025-01-01'),
    PARTITION pmax     VALUES LESS THAN (MAXVALUE)
);
```

**Partition maintenance:**
```sql
-- Carve a new quarter out of pmax before it fills up
ALTER TABLE events REORGANIZE PARTITION pmax INTO (
    PARTITION p2025_q1 VALUES LESS THAN ('2025-04-01'),
    PARTITION pmax     VALUES LESS THAN (MAXVALUE)
);

-- Purge old data instantly — removes the data file with no row-by-row DELETE scan
ALTER TABLE events DROP PARTITION p2024_q1;
```

> Dropping a partition is orders of magnitude faster than `DELETE FROM events WHERE occurred_at < '2024-04-01'` — it removes the data file directly with no row locking and no undo log growth.

### PARTITION BY LIST (discrete values)

```sql
CREATE TABLE orders (
    id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    region TINYINT NOT NULL,   -- 1=NA, 2=EU, 3=APAC
    total  DECIMAL(15,2) NOT NULL,
    PRIMARY KEY (id, region)
) ENGINE=InnoDB
PARTITION BY LIST (region) (
    PARTITION p_na   VALUES IN (1),
    PARTITION p_eu   VALUES IN (2),
    PARTITION p_apac VALUES IN (3)
);
```

### PARTITION BY HASH / KEY (even write distribution)

```sql
-- Hash on PK to spread writes evenly across 8 partitions
CREATE TABLE audit_log (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id    BIGINT UNSIGNED NOT NULL,
    action     VARCHAR(128) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id)
) ENGINE=InnoDB
PARTITION BY HASH (id) PARTITIONS 8;
```

Use `PARTITION BY KEY` (not `HASH`) for non-integer partition keys — it uses MySQL's internal hashing function and accepts any column type.

**When to partition vs. when to index:**

| Situation | Recommendation |
|-----------|----------------|
| Table < 50 GB | Index only — partition overhead slows simple point queries |
| Table > 100 GB, queries always filter on a date/range column | `RANGE` partition |
| Need instant bulk deletes by date (log retention, GDPR purge) | `RANGE` + `DROP PARTITION` |
| Unavoidable write hot-spot on a single partition key value | `HASH` partition or write sharding |
| All queries filter on a low-cardinality discrete column | `LIST` partition |

## Replication & High Availability

### Primary/Replica Read Split (Python — SQLAlchemy)

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

write_engine = create_engine("mysql+mysqlconnector://user:pass@primary/db", pool_pre_ping=True)
read_engine  = create_engine("mysql+mysqlconnector://user:pass@replica/db", pool_pre_ping=True)

WriteSession = sessionmaker(bind=write_engine)
ReadSession  = sessionmaker(bind=read_engine)
```

> Reads from the replica may lag by milliseconds to seconds. Never send a read-your-own-write query to the replica immediately after a write.

### Checking Replication Lag

```sql
-- On the replica
SHOW SLAVE STATUS\G        -- MySQL
SHOW REPLICA STATUS\G      -- MySQL 8.0+ / MariaDB 10.6+ (preferred alias)
-- Key fields: Seconds_Behind_Master, Slave_IO_Running, Slave_SQL_Running
```

## Backup & Point-in-Time Recovery

### Logical Backup with `mysqldump`

```bash
# Full backup — consistent snapshot using single-transaction (no table locks, InnoDB only)
mysqldump \
  --single-transaction \
  --routines \
  --triggers \
  --set-gtid-purged=OFF \
  -h 127.0.0.1 -u backup_user -p \
  myapp > /backups/myapp_$(date +%F).sql

# Restore
mysql -h 127.0.0.1 -u root -p myapp < /backups/myapp_2024-03-01.sql
```

> `--single-transaction` starts a `REPEATABLE READ` transaction before dumping — InnoDB tables are consistent without locking. **Does not work for MyISAM tables.** If you have mixed engines, use `--lock-all-tables` instead (blocks writes).

### Physical Backup with `xtrabackup` (Percona) / `mariabackup`

```bash
# Full backup — hot backup, no downtime
xtrabackup --backup \
  --user=backup_user \
  --password=secret \
  --target-dir=/backups/full

# Prepare (apply transaction log — makes it consistent)
xtrabackup --prepare --target-dir=/backups/full

# Restore (stop MySQL first, then copy-back)
systemctl stop mysqld
xtrabackup --copy-back --target-dir=/backups/full
chown -R mysql:mysql /var/lib/mysql
systemctl start mysqld
```

`xtrabackup` copies InnoDB data files directly without a full table lock — safe for large databases (hundreds of GB+) where `mysqldump` would be too slow.

### Binary Log — Point-in-Time Recovery (PITR)

Binary logging must be enabled (`log_bin = ON`) before the incident to replay changes.

```bash
# List available binary log files
mysqlbinlog --no-defaults --list-binary-logs -u root -p

# Replay changes from a specific log position or timestamp
# (restore last full backup first, then replay forward)
mysqlbinlog \
  --start-datetime="2024-03-01 02:00:00" \
  --stop-datetime="2024-03-01 03:45:00" \
  /var/lib/mysql/mysql-bin.000123 | mysql -u root -p

# Skip a bad statement by position (e.g., an accidental DROP TABLE)
mysqlbinlog \
  --start-position=4 \
  --stop-position=1234 \
  mysql-bin.000123 | mysql -u root -p
mysqlbinlog \
  --start-position=5678 \        # skip the bad statement between 1234 and 5678
  mysql-bin.000123 | mysql -u root -p
```

**Backup strategy summary:**

| Method | RPO | RTO | Best For |
|--------|-----|-----|----------|
| `mysqldump` (daily) | 24 h | Hours | Small DBs (< 5 GB) |
| `mysqldump` + binlog replay | Minutes | Hours | Medium DBs, simple setup |
| `xtrabackup` (daily) + binlog | Minutes | 15–30 min | Large DBs, production |
| Replica promotion | Seconds | < 5 min | HA — always keep a hot replica |

## Security Hardening

```sql
-- Create a least-privilege application user
CREATE USER 'app'@'%' IDENTIFIED BY 'strong-random-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON myapp.* TO 'app'@'%';
-- Never GRANT ALL or GRANT ON *.* to the application account

-- Revoke anonymous access (use DROP USER, not direct DML on mysql.user)
DROP USER IF EXISTS ''@'localhost';
DROP USER IF EXISTS ''@'%';

-- Require TLS for the app user
ALTER USER 'app'@'%' REQUIRE SSL;

-- Audit: find users with no password (MySQL 5.x)
SELECT user, host FROM mysql.user WHERE authentication_string = '';
```

## Production Configuration Snippets (`my.cnf`)

```ini
[mysqld]
# InnoDB buffer pool — set to 70-80% of available RAM on dedicated DB hosts
innodb_buffer_pool_size = 4G
innodb_buffer_pool_instances = 4      # 1 per GB of buffer pool

# Durability vs. performance
innodb_flush_log_at_trx_commit = 1    # 1 = full ACID; 2 = ~1s data loss risk (faster)
sync_binlog = 1                       # Required for crash-safe replication

# Connection limits
max_connections = 300
thread_cache_size = 50

# Timeouts
wait_timeout = 300                    # Drop idle connections after 5 min
interactive_timeout = 300
innodb_lock_wait_timeout = 10         # Fail fast on lock waits

# Slow query log
slow_query_log = ON
long_query_time = 1
log_queries_not_using_indexes = ON

# Binary logging (required for replication and PITR)
log_bin = mysql-bin
binlog_format = ROW
expire_logs_days = 7                  # MariaDB; use binlog_expire_logs_seconds in MySQL 8.0+
```

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| `SELECT *` in application code | Over-fetches columns; breaks if schema changes | Select only needed columns |
| `OFFSET n` pagination on large tables | O(n) scan to skip rows | Use keyset/cursor pagination |
| `utf8` charset instead of `utf8mb4` | Cannot store emoji / 4-byte Unicode | Use `utf8mb4` with `utf8mb4_unicode_ci` |
| No index on FK columns | Full table scan on every join | Index every FK column |
| Long-running transactions | Holds row/gap locks; inflates undo log | Keep transactions short; commit often |
| Storing images/binaries in `BLOB` | Bloats DB; slow backups | Store in object storage; keep URL in DB |
| `ENUM` for extensible status values | Schema change needed to add values | Use a `VARCHAR` or a lookup table |
| Auto-increment `INT` PK | Overflows at ~2.1B rows | Use `BIGINT UNSIGNED` |
| `NOW()` in `DEFAULT` expression (MySQL < 8.0) | Only `TIMESTAMP` supported defaults | Use `DATETIME DEFAULT CURRENT_TIMESTAMP` or migrate to 8.0+ |
| `DELETE FROM` large table for data retention | Row-by-row deletion causes undo log bloat and long lock holds | Use `PARTITION BY RANGE` on the date column; purge with `ALTER TABLE ... DROP PARTITION` |
| FK column on a partitioned table | MySQL does not support foreign keys on partitioned tables — silently ignored in some versions | Enforce referential integrity in the application or use an un-partitioned child table |
| Mismatched collations in JOINs | Implicit conversion breaks index use; comparison may silently return wrong results | Standardise on `utf8mb4_unicode_ci` (MySQL 5.x/MariaDB) or `utf8mb4_0900_ai_ci` (MySQL 8.0+) across all joined columns |
| `mysqldump` without `--single-transaction` on InnoDB | Acquires `FLUSH TABLES WITH READ LOCK` — blocks writes for the entire dump duration | Always use `--single-transaction` for InnoDB-only databases |

## Examples

**Add a composite index to speed up a filtered list query:**
Run `EXPLAIN` first. If `type = ALL` and `Extra = Using where`, add an index on the equality column(s) followed by the sort column.

**Paginate a large product catalog:**
Use keyset pagination on `(created_at DESC, id DESC)` with a composite index on those two columns.

**Transfer money between accounts safely:**
Use an explicit transaction with `REPEATABLE READ` isolation. Update rows in a consistent order (lower `id` first) to prevent deadlocks.

**Back-fill a new NOT NULL column without downtime:**
Add the column as `NULL` first, back-fill in batches using `UPDATE ... LIMIT 1000`, then `ALTER TABLE ... MODIFY COLUMN ... NOT NULL`.

**Purge 90-day-old log rows without a long DELETE scan:**
Create the log table with `PARTITION BY RANGE COLUMNS (created_at)` in monthly partitions. Run `ALTER TABLE logs DROP PARTITION p_<month>` on a schedule — completes in milliseconds regardless of row count.

**Point-in-time recovery after an accidental DROP TABLE:**
Restore the last `xtrabackup` snapshot to a staging instance. Identify the binary log position of the bad statement using `mysqlbinlog | grep -i DROP`. Replay binlogs up to that position, then replay again from just after it to catch up to the current time.

## Quick Reference

| Pattern | When to Use |
|---------|-------------|
| Composite index (equality + range) | Multi-column `WHERE` clauses |
| Covering index | Avoid table lookups for hot read paths |
| Keyset pagination | Deep pagination on large tables |
| `FOR UPDATE SKIP LOCKED` | Queue-style job processing |
| `INSERT ... ON DUPLICATE KEY UPDATE` | Upsert without a separate SELECT |
| `EXPLAIN ANALYZE` | Diagnose slow queries with actual row counts |
| `utf8mb4_unicode_ci` | Default charset for all new tables |
| Binary UUID PK | High-insert-rate tables needing UUID PKs |
| Read replica | Offload analytics / reporting queries |
| `RANGE COLUMNS` partition | Time-series / log tables needing fast bulk purge |
| `LIST` partition | Tables with a low-cardinality discrete split column (region, tenant) |
| `HASH` / `KEY` partition | Spread writes evenly when no natural range exists |
| `mysqldump --single-transaction` | Logical backup of InnoDB databases without write locks |
| `xtrabackup` + binlog | Physical backup + PITR for large production databases |
| `utf8mb4_0900_ai_ci` | Default collation for new MySQL 8.0+ schemas |

## Related

- Skill: `postgres-patterns` — PostgreSQL-specific patterns
- Skill: `redis-patterns` — caching and session storage alongside MySQL
- Skill: `database-migrations` — schema versioning and migration workflows
- Skill: `backend-patterns` — API and service layer patterns
- Skill: `django-patterns` — Django ORM and MySQL integration
- Agent: `database-reviewer` — database review workflow (primarily PostgreSQL/Supabase; some patterns apply)
