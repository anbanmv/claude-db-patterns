---
name: postgres-patterns
description: PostgreSQL patterns for query optimization, EXPLAIN ANALYZE, JSONB, full-text search, table partitioning, indexing, pgbouncer connection pooling, VACUUM tuning, advisory locks, RLS, backup/PITR, logical replication, and diagnostics.
origin: claude-db-patterns
author: anbanmv
---

# PostgreSQL Patterns

## How It Works

PostgreSQL is a full-featured relational database with MVCC concurrency, a rich type system
(JSONB, arrays, ranges, enums), and an extensible indexing architecture (B-tree, GIN, GiST,
BRIN, Hash). Queries go through a planner that picks index scans, seq scans, hash joins, or
merge joins based on table statistics. Dead tuples from UPDATE/DELETE accumulate until VACUUM
reclaims them. Connection overhead is high — always pool with pgbouncer in production.

## When to Activate

- Writing or reviewing SQL queries, schemas, or migrations
- Reading EXPLAIN ANALYZE output to diagnose slow queries
- Designing JSONB columns or querying semi-structured data
- Choosing index types (B-tree vs GIN vs partial vs covering)
- Configuring pgbouncer for connection pooling
- Tuning autovacuum for high-write tables
- Implementing Row Level Security (RLS) policies
- Using advisory locks for distributed coordination
- Implementing full-text search with tsvector/tsquery
- Partitioning large tables for query pruning and bulk purge
- Setting up logical replication between PostgreSQL instances
- Backing up and recovering databases with pg_dump or pg_basebackup

---

## EXPLAIN ANALYZE

Always run `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)` — `ANALYZE` executes the query and shows
actual row counts vs estimates; `BUFFERS` shows cache hit vs disk read.

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT u.id, u.email, count(o.id)
FROM users u
LEFT JOIN orders o ON o.user_id = u.id
WHERE u.created_at > '2024-01-01'
GROUP BY u.id, u.email;
```

### Reading the Plan

| Node | Meaning |
|------|---------|
| `Seq Scan` | Full table scan — OK for small tables or >20% row reads |
| `Index Scan` | Seeks index then fetches heap pages |
| `Index Only Scan` | Index covers all needed columns — best case |
| `Bitmap Heap Scan` | Batches index lookups for range queries |
| `Hash Join` | Builds in-memory hash table — good for large joins |
| `Nested Loop` | Row-by-row join — fast when inner side is indexed |
| `Merge Join` | Requires sorted inputs — good for large sorted sets |

### Key Numbers to Check

```
-> Seq Scan on orders  (cost=0.00..4821.00 rows=198000 width=36)
                              ^^^^^^ estimated rows
   (actual time=0.04..23.1 rows=192847 loops=1)
                                ^^^^^^ actual rows
   Buffers: shared hit=2185 read=652
                    ^^^^^^^^^^ cache  ^^^^ disk
```

- **rows estimate vs actual**: if off by >10× the planner has stale stats — run `ANALYZE tablename`
- **shared read** (disk): any disk reads on a hot path → add index or tune `shared_buffers`
- **loops**: multiply `actual time` by `loops` to get true node cost

### Fixing Bad Plans

```sql
-- Stale stats → wrong row estimates
ANALYZE orders;

-- Force fresh stats on a specific column (high-cardinality or skewed)
ALTER TABLE orders ALTER COLUMN status SET STATISTICS 500;
ANALYZE orders;

-- Disable seq scan to test if index scan would be faster (dev only)
SET enable_seqscan = off;
EXPLAIN (ANALYZE) SELECT ...;
SET enable_seqscan = on;
```

---

## Indexing Patterns

### Index Type Selection

| Query Pattern | Index Type | Notes |
|--------------|------------|-------|
| `col = value` | B-tree (default) | Covers equality, range, sort |
| `col > value` / `col BETWEEN` | B-tree | Leading column only |
| `col IS NULL` | B-tree | Nulls are indexable |
| `jsonb @> '{}'` | GIN | Containment, key existence |
| `to_tsvector @@ query` | GIN | Full-text search |
| `array && array` | GIN | Array overlap |
| `point <-> point` | GiST | Nearest-neighbour geo |
| `tsrange && tsrange` | GiST | Range overlap |
| Append-only time column | BRIN | 128× smaller than B-tree |
| `col = value` (hash only) | Hash | Marginally faster equality, no range |

### Composite Index Rule

Equality columns first, range/sort columns last:

```sql
-- Query: WHERE status = 'pending' AND created_at > '2024-01-01' ORDER BY created_at
CREATE INDEX idx_orders_status_created ON orders (status, created_at);
```

### Covering Index (Index Only Scan)

```sql
-- Avoids heap fetch entirely when SELECT columns are all in the index
CREATE INDEX idx_users_email_cover ON users (email) INCLUDE (name, created_at);
-- SELECT email, name, created_at FROM users WHERE email = $1  → Index Only Scan
```

### Partial Index

```sql
-- Index only the rows that matter — smaller, faster, cheaper to maintain
CREATE INDEX idx_orders_pending ON orders (created_at)
  WHERE status = 'pending';

-- Unique constraint only on non-deleted rows
CREATE UNIQUE INDEX idx_users_email_active ON users (email)
  WHERE deleted_at IS NULL;
```

### Concurrent Index Build (zero downtime)

```sql
-- Does not lock writes — takes longer, can fail on constraint violation
CREATE INDEX CONCURRENTLY idx_orders_user_id ON orders (user_id);
DROP INDEX CONCURRENTLY idx_old;
```

### Find Unused and Missing Indexes

```sql
-- Unused indexes (restart pg_stat_reset() clears counters)
SELECT schemaname, tablename, indexname, idx_scan
FROM pg_stat_user_indexes
WHERE idx_scan = 0
ORDER BY pg_relation_size(indexrelid) DESC;

-- Unindexed foreign keys (common join penalty)
SELECT c.conrelid::regclass AS table, a.attname AS fk_column
FROM pg_constraint c
JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
WHERE c.contype = 'f'
  AND NOT EXISTS (
    SELECT 1 FROM pg_index i
    WHERE i.indrelid = c.conrelid AND a.attnum = ANY(i.indkey)
  );
```

---

## JSONB Patterns

### Operators

| Operator | Meaning | Example |
|----------|---------|---------|
| `->` | Get JSON object field (returns JSON) | `data->'address'` |
| `->>` | Get JSON object field (returns text) | `data->>'email'` |
| `#>` | Get nested field (returns JSON) | `data#>'{address,city}'` |
| `#>>` | Get nested field (returns text) | `data#>>'{address,city}'` |
| `@>` | Contains | `data @> '{"role":"admin"}'` |
| `?` | Key exists | `data ? 'email'` |
| `?|` | Any key exists | `data ?| array['a','b']` |
| `?&` | All keys exist | `data ?& array['a','b']` |
| `||` | Merge (shallow) | `data || '{"x":1}'` |
| `- 'key'` | Delete key | `data - 'temp_field'` |

### Indexing JSONB

```sql
-- GIN index: supports @>, ?, ?|, ?& operators on the whole document
CREATE INDEX idx_events_data ON events USING gin (data);

-- jsonb_path_ops GIN: smaller, only supports @> (containment)
CREATE INDEX idx_events_data_path ON events USING gin (data jsonb_path_ops);

-- Expression index on a specific key: supports =, <, > on extracted value
CREATE INDEX idx_events_type ON events ((data->>'type'));
CREATE INDEX idx_events_score ON events ((data->>'score')::numeric);
```

### Querying Nested JSONB

```sql
-- Key existence
SELECT * FROM events WHERE data ? 'error_code';

-- Containment (uses GIN index)
SELECT * FROM events WHERE data @> '{"type": "login", "success": true}';

-- Nested path
SELECT * FROM events WHERE data #>> '{user, country}' = 'MY';

-- Type-cast extracted value for range queries
SELECT * FROM events
WHERE (data->>'score')::numeric > 90
  AND data->>'status' = 'active';

-- Aggregate a JSONB array column
SELECT jsonb_agg(elem)
FROM events, jsonb_array_elements(data->'tags') AS elem
WHERE data->>'type' = 'purchase';
```

### Update a JSONB Key Without Rewriting the Row

```sql
-- jsonb_set(target, path, new_value, create_if_missing)
UPDATE users
SET metadata = jsonb_set(metadata, '{preferences, theme}', '"dark"', true)
WHERE id = $1;

-- Remove a key
UPDATE users
SET metadata = metadata - 'temp_token'
WHERE id = $1;
```

---

## Full-Text Search

PostgreSQL's built-in FTS uses `tsvector` (a processed document) and `tsquery` (a search expression). It handles stemming, stop-words, and ranking without an external search engine — sufficient for most application search needs.

### Storing and Indexing tsvector

```sql
-- Add a generated tsvector column — stays in sync automatically
ALTER TABLE articles
  ADD COLUMN search_vector tsvector
    GENERATED ALWAYS AS (
      setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
      setweight(to_tsvector('english', coalesce(body,  '')), 'B')
    ) STORED;

-- GIN index on the generated column
CREATE INDEX idx_articles_fts ON articles USING gin (search_vector);
```

`setweight` assigns priority labels (`A`–`D`) so title matches rank higher than body matches.

### Querying

```sql
-- to_tsquery: requires explicit operators (& | !)
SELECT id, title, ts_rank(search_vector, query) AS rank
FROM articles, to_tsquery('english', 'postgres & index') query
WHERE search_vector @@ query
ORDER BY rank DESC
LIMIT 20;

-- plainto_tsquery: converts plain user input — safer for search boxes
SELECT id, title
FROM articles
WHERE search_vector @@ plainto_tsquery('english', 'postgresql indexing tips');

-- websearch_to_tsquery: parses Google-style input ("postgres" -oracle)
SELECT id, title
FROM articles
WHERE search_vector @@ websearch_to_tsquery('english', '"postgres" -oracle');
```

### Highlighting Matches

```sql
SELECT
  id,
  ts_headline(
    'english',
    body,
    plainto_tsquery('english', $1),
    'MaxWords=35, MinWords=15, StartSel=<b>, StopSel=</b>'
  ) AS snippet
FROM articles
WHERE search_vector @@ plainto_tsquery('english', $1);
```

### Multi-Language Support

```sql
-- Use a separate config column to support per-row language
ALTER TABLE articles ADD COLUMN lang regconfig NOT NULL DEFAULT 'english';

-- Query with per-row config
SELECT * FROM articles
WHERE to_tsvector(lang, body) @@ plainto_tsquery(lang::text, $1);
```

**FTS vs pg_trgm:**

| Need | Use |
|------|-----|
| Word-based search, stemming, ranking | `tsvector` + GIN |
| Substring / fuzzy matching (`LIKE '%term%'`, typos) | `pg_trgm` GIN index |
| Both | Add both indexes — query planner picks the right one |

```sql
-- pg_trgm for fuzzy / ILIKE queries
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX idx_products_name_trgm ON products USING gin (name gin_trgm_ops);

SELECT name FROM products
WHERE name ILIKE '%postgre%'
ORDER BY similarity(name, 'postgre') DESC;
```

---

## Table Partitioning

Declarative partitioning (pg 10+) splits a table into child tables. The planner prunes irrelevant partitions when the `WHERE` clause matches the partition key — only possible with direct column predicates, not expressions.

**Key constraints:**
- Unique indexes (including the PRIMARY KEY) must include the partition key column.
- Foreign key references *to* a partitioned table are supported in pg 12+; FK references *from* a partitioned table require pg 11+.

### PARTITION BY RANGE (time-series / log tables)

```sql
CREATE TABLE events (
  id          bigint GENERATED ALWAYS AS IDENTITY,
  occurred_at timestamptz NOT NULL,
  type        text NOT NULL,
  payload     jsonb,
  PRIMARY KEY (id, occurred_at)    -- partition key must be in every unique index
) PARTITION BY RANGE (occurred_at);

-- Create partitions — one per month
CREATE TABLE events_2024_01 PARTITION OF events
  FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');

CREATE TABLE events_2024_02 PARTITION OF events
  FOR VALUES FROM ('2024-02-01') TO ('2024-03-01');

-- Default partition catches anything not matched by explicit ranges
CREATE TABLE events_default PARTITION OF events DEFAULT;
```

**Partition maintenance:**

```sql
-- Add a new month partition (run before the month starts)
CREATE TABLE events_2025_06 PARTITION OF events
  FOR VALUES FROM ('2025-06-01') TO ('2025-07-01');

-- Detach and archive old partition (non-blocking in pg 14+ with CONCURRENTLY)
ALTER TABLE events DETACH PARTITION events_2024_01 CONCURRENTLY;
-- Now drop or archive it independently
DROP TABLE events_2024_01;
```

> Detaching / dropping a partition is orders of magnitude faster than `DELETE FROM events WHERE occurred_at < '2024-02-01'` — no row locks, no VACUUM needed.

### PARTITION BY LIST (discrete values)

```sql
CREATE TABLE orders (
  id     bigint GENERATED ALWAYS AS IDENTITY,
  region text NOT NULL,
  total  numeric(15,2) NOT NULL,
  PRIMARY KEY (id, region)
) PARTITION BY LIST (region);

CREATE TABLE orders_na   PARTITION OF orders FOR VALUES IN ('NA');
CREATE TABLE orders_eu   PARTITION OF orders FOR VALUES IN ('EU');
CREATE TABLE orders_apac PARTITION OF orders FOR VALUES IN ('APAC');
CREATE TABLE orders_rest PARTITION OF orders DEFAULT;
```

### PARTITION BY HASH (even distribution)

```sql
CREATE TABLE audit_log (
  id      bigint GENERATED ALWAYS AS IDENTITY,
  user_id bigint NOT NULL,
  action  text NOT NULL,
  PRIMARY KEY (id, user_id)
) PARTITION BY HASH (user_id);

-- 4 evenly-distributed partitions (modulus = total, remainder = partition index)
CREATE TABLE audit_log_0 PARTITION OF audit_log FOR VALUES WITH (MODULUS 4, REMAINDER 0);
CREATE TABLE audit_log_1 PARTITION OF audit_log FOR VALUES WITH (MODULUS 4, REMAINDER 1);
CREATE TABLE audit_log_2 PARTITION OF audit_log FOR VALUES WITH (MODULUS 4, REMAINDER 2);
CREATE TABLE audit_log_3 PARTITION OF audit_log FOR VALUES WITH (MODULUS 4, REMAINDER 3);
```

### Verifying Partition Pruning

```sql
-- Confirm planner prunes to one partition
EXPLAIN SELECT * FROM events WHERE occurred_at >= '2024-03-01' AND occurred_at < '2024-04-01';
-- Output should show: "Partitions selected: 1" and only events_2024_03
```

**When to partition vs. when to index:**

| Situation | Recommendation |
|-----------|----------------|
| Table < 100 GB | Index only — partition overhead slows point queries |
| Table > 200 GB, queries always filter on a date column | `RANGE` partition |
| Need fast bulk deletes by date (log retention, GDPR) | `RANGE` + `DETACH PARTITION` |
| Low-cardinality discrete split column (region, tenant) | `LIST` partition |
| No natural range, want even write spread | `HASH` partition |

---

## Backup & Point-in-Time Recovery

### Logical Backup with `pg_dump`

```bash
# Dump a single database in custom format (compressed, supports parallel restore)
pg_dump \
  -h localhost -U postgres -d myapp \
  -Fc -Z 5 \
  -f /backups/myapp_$(date +%F).dump

# Restore
pg_restore \
  -h localhost -U postgres -d myapp \
  -j 4 \                        # parallel jobs — speeds up large restores
  /backups/myapp_2024-03-01.dump

# Dump only schema (no data)
pg_dump -h localhost -U postgres -d myapp -s -f /backups/schema.sql

# Dump all databases + global objects (roles, tablespaces)
pg_dumpall -h localhost -U postgres -f /backups/all_$(date +%F).sql
```

> `-Fc` (custom format) is preferred over plain SQL — it supports `pg_restore -j` for parallel restores and selective table/object extraction.

### Physical Backup with `pg_basebackup`

```bash
# Hot physical backup — consistent snapshot while PostgreSQL is running
pg_basebackup \
  -h localhost -U replicator \
  -D /backups/base \
  -Ft -z \                      # tar + gzip
  -Xs \                         # include WAL via streaming
  -P                            # show progress

# Restore: extract to a clean data directory, then start postgres
tar -xzf /backups/base/base.tar.gz -C /var/lib/postgresql/data
tar -xzf /backups/base/pg_wal.tar.gz -C /var/lib/postgresql/data/pg_wal
pg_ctl start -D /var/lib/postgresql/data
```

### WAL Archiving for PITR

Enable WAL archiving in `postgresql.conf`:

```ini
wal_level = replica             # minimum level required for archiving
archive_mode = on
archive_command = 'cp %p /wal_archive/%f'   # or: 'aws s3 cp %p s3://bucket/wal/%f'
archive_timeout = 60            # force a WAL switch every 60 s (limits RPO)
```

Recover to a point in time with a `recovery_signal` file and `postgresql.conf`:

```bash
# 1. Restore base backup to data directory
# 2. Create recovery signal file
touch /var/lib/postgresql/data/recovery.signal

# 3. Configure recovery target in postgresql.conf
cat >> /var/lib/postgresql/data/postgresql.conf <<EOF
restore_command = 'cp /wal_archive/%f %p'
recovery_target_time = '2024-03-01 14:30:00 UTC'
recovery_target_action = 'promote'
EOF

# 4. Start PostgreSQL — it replays WAL up to the target time and promotes
pg_ctl start -D /var/lib/postgresql/data
```

**Backup strategy summary:**

| Method | RPO | RTO | Best For |
|--------|-----|-----|----------|
| `pg_dump` (daily) | 24 h | Hours | Small DBs (< 10 GB), dev environments |
| `pg_dump` + WAL archiving | Minutes | Hours | Medium DBs, simple setup |
| `pg_basebackup` + WAL archiving | Seconds–minutes | 15–30 min | Large production DBs |
| Streaming replica promotion | Seconds | < 2 min | HA — always keep a hot standby |

---

## Logical Replication

Logical replication streams individual row changes (INSERT/UPDATE/DELETE) rather than binary WAL blocks — safe across major PostgreSQL versions and lets you replicate a single table or database subset.

### Publisher (source database)

```ini
# postgresql.conf
wal_level = logical    # must be 'logical' (higher than 'replica')
```

```sql
-- Create a publication for the tables you want to replicate
CREATE PUBLICATION my_pub FOR TABLE orders, products;

-- Or replicate all tables in the database
CREATE PUBLICATION my_pub FOR ALL TABLES;

-- Check what's published
SELECT * FROM pg_publication_tables WHERE pubname = 'my_pub';
```

### Subscriber (target database)

```sql
-- Tables must already exist on the subscriber with the same schema
CREATE SUBSCRIPTION my_sub
  CONNECTION 'host=source-host port=5432 dbname=myapp user=replicator password=secret'
  PUBLICATION my_pub;

-- Check replication lag
SELECT
  subname,
  received_lsn,
  latest_end_lsn,
  pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), received_lsn)) AS lag_size
FROM pg_stat_subscription;
```

### Replication Slot Health (publisher side)

```sql
-- Replication slots that are not consumed accumulate WAL — monitor for bloat
SELECT
  slot_name,
  active,
  pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)) AS lag_size,
  confirmed_flush_lsn
FROM pg_replication_slots;

-- DANGER: drop a slot only if the subscriber is permanently decommissioned
-- An inactive slot with growing lag will eventually fill your disk
SELECT pg_drop_replication_slot('my_sub');
```

> A stale replication slot prevents WAL from being cleaned up. If lag exceeds available disk space the publisher will crash. Set `max_slot_wal_keep_size` (pg 13+) as a safety limit.

```ini
# postgresql.conf — limit WAL retained for lagging slots (pg 13+)
max_slot_wal_keep_size = 10GB
```

---

## Common Query Patterns

### UPSERT

```sql
INSERT INTO settings (user_id, key, value)
VALUES (123, 'theme', 'dark')
ON CONFLICT (user_id, key)
DO UPDATE SET
  value = EXCLUDED.value,
  updated_at = now();

-- Ignore duplicates
INSERT INTO events (id, payload)
VALUES ($1, $2)
ON CONFLICT (id) DO NOTHING;
```

### Cursor Pagination (O(1) vs OFFSET O(n))

```sql
-- Forward: WHERE id > last_seen_id
SELECT * FROM products
WHERE id > $last_id
ORDER BY id
LIMIT 20;

-- Keyset pagination on non-unique column
SELECT * FROM events
WHERE (created_at, id) > ($last_ts, $last_id)
ORDER BY created_at, id
LIMIT 20;
```

### Queue Processing (skip-locked)

```sql
UPDATE jobs SET status = 'processing', started_at = now()
WHERE id = (
  SELECT id FROM jobs
  WHERE status = 'pending'
  ORDER BY priority DESC, created_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
RETURNING *;
```

### Bulk Insert with Conflict Handling

```sql
INSERT INTO products (sku, name, price)
SELECT sku, name, price
FROM json_populate_recordset(NULL::products, $1)  -- $1 = JSON array
ON CONFLICT (sku) DO UPDATE SET
  name = EXCLUDED.name,
  price = EXCLUDED.price,
  updated_at = now();
```

### Window Functions

```sql
-- Running total per user
SELECT user_id, order_date, amount,
       sum(amount) OVER (PARTITION BY user_id ORDER BY order_date) AS running_total
FROM orders;

-- Rank within group
SELECT *, rank() OVER (PARTITION BY category ORDER BY score DESC) AS rnk
FROM products;

-- Lag/lead for delta calculation
SELECT date, revenue,
       revenue - lag(revenue) OVER (ORDER BY date) AS day_over_day
FROM daily_stats;
```

---

## Row Level Security

Always use `(SELECT auth.uid())` wrapper to prevent per-row function evaluation:

```sql
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders FORCE ROW LEVEL SECURITY;  -- applies to table owner too

-- User sees only their own rows (optimised — uid() evaluated once)
CREATE POLICY orders_select ON orders FOR SELECT
  USING ((SELECT auth.uid()) = user_id);

-- Admin bypass via role
CREATE POLICY orders_admin ON orders
  USING (current_setting('app.current_role', true) = 'admin');

-- Check policy performance (should show Filter on user_id, not Seq Scan)
EXPLAIN SELECT * FROM orders;
```

---

## Connection Pooling — pgbouncer

PostgreSQL connection setup is expensive (~5 ms, ~5 MB RAM each). Use pgbouncer in
**transaction mode** for APIs; **session mode** for tools needing `SET` or temp tables.

### pgbouncer.ini

```ini
[databases]
mydb = host=127.0.0.1 port=5432 dbname=mydb

[pgbouncer]
listen_port = 6432
listen_addr = 127.0.0.1
auth_type = scram-sha-256
auth_file = /etc/pgbouncer/userlist.txt

pool_mode = transaction          ; transaction | session | statement
max_client_conn = 1000           ; total connections from your app
default_pool_size = 20           ; connections per db/user pair to PostgreSQL
min_pool_size = 5
reserve_pool_size = 5
reserve_pool_timeout = 3

server_idle_timeout = 600
client_idle_timeout = 0
server_lifetime = 3600

log_connections = 0              ; disable in high-traffic prod
log_disconnections = 0
stats_period = 60
```

### Sizing Formula

```
default_pool_size = (num_pg_cores × 2) + effective_spindle_count
max_client_conn  = app_thread_count × app_instances + headroom
```

### Monitoring pgbouncer

```sql
-- Connect to pgbouncer admin (psql -p 6432 pgbouncer)
SHOW POOLS;    -- cl_active, sv_active, sv_idle, sv_used
SHOW CLIENTS;
SHOW STATS;    -- total_requests, avg_query_time
SHOW CONFIG;
RELOAD;        -- reload pgbouncer.ini without restart
```

### Application Connection String

```
# Point app at pgbouncer port (6432), not Postgres (5432)
postgresql://user:pass@127.0.0.1:6432/mydb?sslmode=require

# In transaction mode, disable prepared statements (not supported)
# SQLAlchemy:
postgresql+psycopg2://...?prepared_statement_cache_size=0
# Prisma: add ?pgbouncer=true to the connection URL
```

---

## VACUUM and Autovacuum

PostgreSQL MVCC leaves dead tuples after UPDATE/DELETE. VACUUM reclaims them;
ANALYZE updates statistics. Autovacuum runs both automatically.

### Check Dead Tuple Accumulation

```sql
SELECT relname,
       n_live_tup,
       n_dead_tup,
       round(n_dead_tup::numeric / nullif(n_live_tup + n_dead_tup, 0) * 100, 1) AS dead_pct,
       last_vacuum,
       last_autovacuum,
       last_analyze,
       last_autoanalyze
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 20;
```

### Manual VACUUM

```sql
VACUUM tablename;              -- reclaim dead tuples, no lock
VACUUM ANALYZE tablename;      -- reclaim + update stats
VACUUM FULL tablename;         -- rewrites table, exclusive lock — last resort
VACUUM VERBOSE tablename;      -- show what it's doing
```

### Autovacuum Tuning for High-Write Tables

```sql
-- Per-table autovacuum override (avoids touching postgresql.conf)
ALTER TABLE events SET (
  autovacuum_vacuum_scale_factor = 0.01,   -- vacuum at 1% dead (default 20%)
  autovacuum_analyze_scale_factor = 0.005, -- analyze at 0.5% change (default 10%)
  autovacuum_vacuum_cost_delay = 2,        -- ms delay between cost chunks (default 20ms)
  autovacuum_vacuum_cost_limit = 400       -- higher = more I/O per pass (default 200)
);
```

### postgresql.conf Autovacuum Settings

```ini
autovacuum = on
autovacuum_max_workers = 5          # default 3 — increase for many tables
autovacuum_naptime = 30s            # how often to scan for needy tables
autovacuum_vacuum_threshold = 50    # min dead tuples before triggering
autovacuum_vacuum_scale_factor = 0.05   # fraction of table size
autovacuum_analyze_threshold = 50
autovacuum_analyze_scale_factor = 0.02
autovacuum_vacuum_cost_delay = 2ms  # lower = faster but more I/O pressure
```

### Table Bloat Query

```sql
SELECT
  schemaname || '.' || tablename AS table,
  pg_size_pretty(pg_total_relation_size(schemaname || '.' || tablename)) AS total_size,
  pg_size_pretty(pg_relation_size(schemaname || '.' || tablename)) AS table_size,
  pg_size_pretty(
    pg_total_relation_size(schemaname || '.' || tablename)
    - pg_relation_size(schemaname || '.' || tablename)
  ) AS index_size
FROM pg_tables
WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
ORDER BY pg_total_relation_size(schemaname || '.' || tablename) DESC
LIMIT 20;
```

---

## Advisory Locks

Application-level locks not tied to any table row. Useful for preventing concurrent
processing of a shared resource (cron job, file import, billing run).

```sql
-- Session-level: held until released or session ends
SELECT pg_try_advisory_lock(12345);         -- returns true if acquired
SELECT pg_advisory_lock(12345);             -- blocks until acquired
SELECT pg_advisory_unlock(12345);

-- Transaction-level: released automatically at transaction end (preferred)
SELECT pg_try_advisory_xact_lock(12345);    -- returns false if already held

-- Namespace with two ints to avoid key collisions between features
-- Use hashtext() to convert string keys to int4
SELECT pg_try_advisory_xact_lock(hashtext('billing'), hashtext('user_99'));
```

### Pattern: One Worker Per Job

```sql
-- Each worker tries to lock on the job id; only one succeeds
SELECT id, payload
FROM jobs
WHERE status = 'pending'
  AND pg_try_advisory_xact_lock(id)  -- locks job for this transaction
ORDER BY created_at
LIMIT 1
FOR UPDATE SKIP LOCKED;  -- belt-and-suspenders: skip rows locked by others
```

---

## Monitoring — pg_stat_statements

```sql
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- Top queries by total time
SELECT
  left(query, 80) AS query,
  calls,
  round(mean_exec_time::numeric, 2) AS mean_ms,
  round(total_exec_time::numeric, 2) AS total_ms,
  round(stddev_exec_time::numeric, 2) AS stddev_ms,
  rows
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 20;

-- Queries with high row estimates error (planner calibration problems)
SELECT left(query, 80), calls,
       rows / nullif(calls, 0) AS rows_per_call
FROM pg_stat_statements
ORDER BY rows / nullif(calls, 0) DESC
LIMIT 10;

-- Reset stats (after index changes)
SELECT pg_stat_statements_reset();
```

### Key Diagnostic Queries

```sql
-- Cache hit rate (should be > 99% for OLTP)
SELECT
  sum(heap_blks_hit) / nullif(sum(heap_blks_hit) + sum(heap_blks_read), 0) AS table_hit_rate,
  sum(idx_blks_hit)  / nullif(sum(idx_blks_hit)  + sum(idx_blks_read),  0) AS index_hit_rate
FROM pg_statio_user_tables;

-- Active queries and wait events
SELECT pid, now() - pg_stat_activity.query_start AS duration,
       wait_event_type, wait_event, left(query, 80)
FROM pg_stat_activity
WHERE state = 'active'
  AND query_start < now() - interval '5 seconds'
ORDER BY duration DESC;

-- Lock waits
SELECT blocked.pid, blocked.query,
       blocking.pid AS blocking_pid, blocking.query AS blocking_query
FROM pg_stat_activity blocked
JOIN pg_stat_activity blocking
  ON blocking.pid = ANY(pg_blocking_pids(blocked.pid))
WHERE NOT blocked.granted;
```

---

## Anti-Patterns

| Anti-pattern | Why it hurts | Fix |
|---|---|---|
| `SELECT *` in application code | Over-fetches, breaks covering indexes | List columns explicitly |
| `OFFSET n` pagination | O(n) — scans and discards n rows | Keyset pagination on indexed column |
| `LIKE '%term%'` | Can't use B-tree index | `pg_trgm` GIN index + `ILIKE` |
| Functions on indexed column | `WHERE lower(email) = $1` bypasses index | Expression index: `CREATE INDEX ON t (lower(email))` |
| `NOT IN (subquery)` with NULLs | Returns empty if subquery has any NULL | Use `NOT EXISTS` instead |
| UUIDs as primary key (random) | Random writes fragment B-tree, kills insert perf | Use `bigint` or `uuid_generate_v7()` (ordered) |
| `VACUUM FULL` on live table | Exclusive lock blocks all reads+writes | Schedule in maintenance window; prefer regular autovacuum |
| `max_connections` > 200 with no pooler | Each connection is a process, ~5 MB RAM each | Add pgbouncer in front |
| RLS without `(SELECT fn())` wrapper | Function evaluated per row — full table cost | Wrap in `(SELECT auth.uid())` |
| Unbounded `IN (...)` list | Parser overhead, plan cache misses | Use `= ANY($1::bigint[])` with array parameter |
| `LIKE '%term%'` for search instead of FTS | Can't use any index | `tsvector` + GIN for word search; `pg_trgm` GIN for substring/fuzzy |
| Partition key not in PRIMARY KEY | PostgreSQL rejects the table definition outright | Always include the partition column in every unique and primary key |
| Leaving a stale replication slot | Slot prevents WAL cleanup; disk fills up and crashes the publisher | Monitor `pg_replication_slots.lag_size`; drop unused slots; set `max_slot_wal_keep_size` |
| `pg_dump` plain SQL format for large databases | No parallel restore; one big file is slow to restore under pressure | Use `-Fc` (custom format) + `pg_restore -j N` for parallel restores |

---

## Configuration Reference

```sql
-- Memory (set in postgresql.conf or ALTER SYSTEM)
-- shared_buffers: 25% of RAM
ALTER SYSTEM SET shared_buffers = '4GB';
-- effective_cache_size: 75% of RAM (planner hint only)
ALTER SYSTEM SET effective_cache_size = '12GB';
-- work_mem: RAM per sort/hash node (can multiply by max_connections × nodes)
ALTER SYSTEM SET work_mem = '32MB';
-- maintenance_work_mem: VACUUM, CREATE INDEX
ALTER SYSTEM SET maintenance_work_mem = '512MB';

-- Connections
ALTER SYSTEM SET max_connections = 100;       -- use pgbouncer instead of raising this
ALTER SYSTEM SET idle_in_transaction_session_timeout = '30s';
ALTER SYSTEM SET statement_timeout = '30s';   -- prevents runaway queries

-- WAL / durability
ALTER SYSTEM SET wal_level = 'replica';
ALTER SYSTEM SET synchronous_commit = 'on';   -- set 'off' for high-write non-critical tables

-- Parallel query
ALTER SYSTEM SET max_parallel_workers_per_gather = 4;

-- Monitoring
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
ALTER SYSTEM SET pg_stat_statements.track = 'all';

-- Security
REVOKE ALL ON SCHEMA public FROM public;
GRANT USAGE ON SCHEMA public TO app_user;

SELECT pg_reload_conf();   -- applies non-restart settings immediately
```

---

## Data Type Quick Reference

| Use Case | Correct Type | Avoid |
|----------|-------------|-------|
| Auto-increment PK | `bigint GENERATED ALWAYS AS IDENTITY` | `serial` (deprecated) |
| Ordered UUID PK | `uuid` with `uuid_generate_v7()` | random `gen_random_uuid()` as PK |
| Variable text | `text` | `varchar(255)` (no performance benefit) |
| Timestamps | `timestamptz` | `timestamp` (no timezone info) |
| Money / exact decimal | `numeric(15,2)` | `float` / `double precision` |
| Boolean flags | `boolean` | `int`, `char(1)`, `varchar` |
| Enum-like column | `text` + CHECK constraint | DB-level `ENUM` (hard to alter) |
| IP addresses | `inet` / `cidr` | `text` |
| JSON with querying | `jsonb` | `json` (not indexed, slower ops) |

---

## Examples

**Find slow queries and add a covering index:**
Run `SELECT query, mean_exec_time FROM pg_stat_statements ORDER BY mean_exec_time DESC LIMIT 20`. Take the top offender, run `EXPLAIN (ANALYZE, BUFFERS)`, and add a covering index that includes both the `WHERE` columns and the `SELECT` columns.

**Paginate a large feed without `OFFSET`:**
Use keyset pagination on `(created_at DESC, id DESC)` with a matching composite index. Pass the last row's values as `WHERE (created_at, id) < ($1, $2)`.

**Enable full-text search on a blog post table:**
Add `ALTER TABLE posts ADD COLUMN search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(title,'') || ' ' || coalesce(body,''))) STORED`. Create a GIN index on it, then query with `WHERE search_vector @@ plainto_tsquery('english', $1)`.

**Partition a large events table by month:**
Create with `PARTITION BY RANGE (created_at)`, add monthly child partitions, and drop old partitions with `DROP TABLE events_y2024m01` — DDL-only operation that completes in milliseconds regardless of row count.

**Protect per-tenant rows with RLS:**
`ALTER TABLE documents ENABLE ROW LEVEL SECURITY`. Create a policy: `CREATE POLICY tenant_isolation ON documents USING (tenant_id = (SELECT current_setting('app.tenant_id')::bigint))`. Wrap the setting in `SELECT` to evaluate once per query, not per row.

**Recover a dropped table from a WAL archive:**
Stop writes to the instance. Restore a `pg_basebackup` snapshot, configure `recovery.signal` with `recovery_target_time` set to just before the DROP, start PostgreSQL in recovery mode. Once it reaches the target LSN, promote and dump the recovered table.

---

## Quick Reference

| Pattern | When to Use |
|---------|-------------|
| `EXPLAIN (ANALYZE, BUFFERS)` | Diagnose any slow query — read actual rows vs estimated |
| Covering index | Eliminate heap fetch for hot read paths |
| Partial index | Index only rows that actually appear in queries |
| `CREATE INDEX CONCURRENTLY` | Add indexes on live tables without locking |
| Keyset pagination | Deep pagination on large tables — O(log n) vs O(n) for OFFSET |
| `jsonb` + GIN index | Semi-structured data with ad-hoc key queries |
| `to_tsvector` + GIN | Full-text keyword search |
| `pg_trgm` GIN | Substring / fuzzy / trigram search |
| `PARTITION BY RANGE` | Time-series or log tables needing fast bulk purge |
| `pg_basebackup` + WAL archive | Physical backup + point-in-time recovery |
| Logical replication | Cross-version upgrades, read replicas, CDC pipelines |
| pgbouncer (transaction mode) | Cap real backend connections; scale past `max_connections` |
| RLS with `(SELECT fn())` | Per-row tenant isolation without application enforcement |
| `pg_stat_statements` | Identify top N slowest / most-called queries in production |
| `VACUUM ANALYZE` | Reclaim dead rows and refresh planner statistics after bulk ops |

---

## Related

- Skill: `mysql-patterns` — MySQL/MariaDB relational database patterns
- Skill: `redis-patterns` — caching and session storage alongside PostgreSQL
- Skill: `database-migrations` — Flyway, Liquibase, Alembic, golang-migrate zero-downtime migrations
