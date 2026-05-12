---
name: clickhouse-patterns
description: ClickHouse table engine selection, schema design, ORDER BY as primary index, partitioning, materialized views, aggregation functions, and connection management for analytical workloads.
origin: claude-db-patterns
author: anbanmv
---

# ClickHouse Patterns

Quick reference for ClickHouse best practices across analytical, time-series, and dashboard workloads.

## How It Works

ClickHouse is a columnar OLAP database designed for high-throughput analytical queries over large datasets. Data is stored column-by-column on disk, which means only the columns referenced by a query are read — a query touching 3 of 100 columns reads roughly 3% of the data a row-store would. Writes are batched into immutable data parts; background merge threads continuously compact parts in the background (the "merge" in MergeTree). The `ORDER BY` clause of a MergeTree table defines the **primary sort key**, which is stored as a sparse index — ClickHouse reads granules (chunks of ~8192 rows) rather than individual rows. Queries run in parallel across all CPU cores by default.

## When to Activate

- Designing ClickHouse tables for analytics, dashboards, or time-series
- Choosing between MergeTree engine variants (ReplacingMergeTree, AggregatingMergeTree, etc.)
- Writing analytical queries — aggregations, window functions, GROUP BY
- Modelling `ORDER BY` and `PARTITION BY` for a query workload
- Creating materialized views for pre-aggregated rollups
- Configuring connection pooling or integrating ClickHouse with Python / Go / Node.js
- Diagnosing slow queries with `EXPLAIN` and `system` tables

## Engine Cheat Sheet

| Engine | Use Case | Key Behaviour |
|---|---|---|
| **MergeTree** | General-purpose analytical tables | Base engine; all others extend it |
| **ReplacingMergeTree** | Deduplicate rows by primary key | Keeps latest version; dedup is eventual (happens at merge) |
| **SummingMergeTree** | Pre-aggregate numeric columns | Sums numeric columns with the same primary key during merge |
| **AggregatingMergeTree** | Custom pre-aggregations | Stores `AggregateFunction` states; used with materialized views |
| **CollapsingMergeTree** | OLAP updates/deletes via sign column | Rows with `sign = -1` cancel rows with `sign = 1` |
| **ReplicatedMergeTree** | High availability | Replicates data across nodes via ZooKeeper / ClickHouse Keeper |
| **Distributed** | Sharded cluster queries | Proxy engine — routes queries to shards |
| **Buffer** | High-rate inserts | Buffers writes in memory, flushes to backing table periodically |
| **MaterializedView** | Pre-aggregation | Automatically populated from a source table's inserts |

---

## Schema Design

### Table Template (MergeTree)

```sql
CREATE TABLE events
(
    -- Dimensions first, then metrics, then low-cardinality last
    event_date      Date,
    event_time      DateTime,
    user_id         UInt64,
    session_id      String,
    event_type      LowCardinality(String),   -- enum-like strings
    page_url        String,
    country_code    LowCardinality(String),
    duration_ms     UInt32,
    revenue_cents   Int64,
    properties      String                     -- JSON stored as String
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(event_date)              -- one partition per month
ORDER BY (event_date, user_id, event_time)     -- primary sort key (sparse index)
TTL event_date + INTERVAL 12 MONTH             -- auto-delete data older than 12 months
SETTINGS index_granularity = 8192;            -- default granule size
```

### Choosing ORDER BY

`ORDER BY` defines the primary sort key — it is the most important schema decision. Queries that filter on leading `ORDER BY` columns skip granules they don't need (like a B-tree seek, but coarser).

Rules:
- Put **high-cardinality, equality-filtered** columns first (e.g. `tenant_id`, `user_id`)
- Put **time columns** after high-cardinality dimensions for time-range queries
- Put **low-cardinality** columns last or omit them — they add little filtering power
- The `PRIMARY KEY` defaults to `ORDER BY`; you can set a shorter `PRIMARY KEY` for the sparse index while keeping a longer `ORDER BY` for deduplication

```sql
-- Query: SELECT ... WHERE tenant_id = ? AND event_date BETWEEN ? AND ?
ORDER BY (tenant_id, event_date, event_time)  -- good

-- Query: SELECT ... WHERE event_date BETWEEN ? AND ?
ORDER BY (event_date, tenant_id)              -- good for date-range scans
```

### Choosing PARTITION BY

Partitions are the unit of data pruning and TTL. ClickHouse skips entire partitions that don't match a `WHERE` clause on the partition key.

```sql
PARTITION BY toYYYYMM(event_date)   -- monthly — good for most time-series
PARTITION BY toYYYYWW(event_date)   -- weekly — for short retention windows
PARTITION BY tenant_id              -- by tenant — for multi-tenant data isolation
```

> Keep partition count under ~1,000 total. Too many small partitions slow merges and metadata operations. If you need fine-grained pruning, use `ORDER BY` instead.

### Data Types Quick Reference

| Use Case | Type | Notes |
|---|---|---|
| Timestamps | `DateTime` / `DateTime64(3)` | `DateTime64` for millisecond precision |
| Dates (no time) | `Date` / `Date32` | `Date` covers 1970–2149; `Date32` extends to 1900–2299 |
| IDs (auto-increment style) | `UInt64` | Use `UInt32` only if values fit |
| UUIDs | `UUID` | 16 bytes; stored as fixed-width binary |
| Enum / status fields | `LowCardinality(String)` | Better than `Enum` for extensible values; ~4x compression |
| Exact decimals (money) | `Decimal(18, 2)` | Avoid `Float64` for financial data |
| Nullable fields | `Nullable(T)` | Use sparingly — nullables disable some optimisations; prefer sentinel values (0, '') |
| JSON / semi-structured | `String` + `JSONExtract*` | Or `Map(String, String)` for known-key maps |
| IP addresses | `IPv4` / `IPv6` | Native types; stored as integers |

---

## Core Patterns

### Inserting Data (batch — always)

```python
import clickhouse_connect

client = clickhouse_connect.get_client(host='localhost', port=8123)

# Insert as a list of rows — always batch, never one row at a time
client.insert(
    'events',
    [
        ['2024-01-15', '2024-01-15 10:30:00', 1001, 'sess_abc', 'page_view', '/home', 'SG', 450, 0],
        ['2024-01-15', '2024-01-15 10:30:05', 1002, 'sess_def', 'purchase', '/checkout', 'MY', 1200, 4999],
    ],
    column_names=['event_date','event_time','user_id','session_id','event_type','page_url','country_code','duration_ms','revenue_cents']
)
```

> Minimum recommended batch size: **1,000 rows**. Inserting rows one by one creates one part per insert, rapidly exhausting the part merge budget and triggering `Too many parts` errors.

### ReplacingMergeTree (Upsert / Deduplication)

```sql
CREATE TABLE user_profiles
(
    user_id     UInt64,
    name        String,
    email       String,
    updated_at  DateTime
)
ENGINE = ReplacingMergeTree(updated_at)   -- keeps the row with highest updated_at
ORDER BY user_id;

-- Insert new version — old version is removed during the next merge
INSERT INTO user_profiles VALUES (1001, 'Alice', 'alice@example.com', now());
```

> Deduplication is **eventual** — it happens during background merges, not immediately. Use `FINAL` keyword to force dedup at query time (slower):
> ```sql
> SELECT * FROM user_profiles FINAL WHERE user_id = 1001;
> ```

### SummingMergeTree (Running Totals)

```sql
CREATE TABLE daily_revenue
(
    event_date      Date,
    country_code    LowCardinality(String),
    revenue_cents   Int64,
    order_count     UInt64
)
ENGINE = SummingMergeTree
ORDER BY (event_date, country_code);

-- Each insert adds to the running total during merge
INSERT INTO daily_revenue VALUES ('2024-01-15', 'SG', 49900, 10);
INSERT INTO daily_revenue VALUES ('2024-01-15', 'SG', 29900, 6);
-- After merge: one row with revenue_cents=79800, order_count=16
```

### AggregatingMergeTree + Materialized View (Pre-aggregation)

```sql
-- Source table
CREATE TABLE page_views
(
    event_date  Date,
    page_url    String,
    user_id     UInt64
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(event_date)
ORDER BY (event_date, page_url);

-- Pre-aggregated state table
CREATE TABLE page_views_daily_agg
(
    event_date  Date,
    page_url    String,
    views       AggregateFunction(count, UInt64),
    unique_users AggregateFunction(uniq, UInt64)
)
ENGINE = AggregatingMergeTree
ORDER BY (event_date, page_url);

-- Materialized view populates state table on every insert into source
CREATE MATERIALIZED VIEW page_views_daily_mv
TO page_views_daily_agg
AS SELECT
    event_date,
    page_url,
    countState()          AS views,
    uniqState(user_id)    AS unique_users
FROM page_views
GROUP BY event_date, page_url;

-- Query using Merge combinators to finalise aggregate states
SELECT
    event_date,
    page_url,
    countMerge(views)         AS views,
    uniqMerge(unique_users)   AS unique_users
FROM page_views_daily_agg
WHERE event_date >= today() - 7
GROUP BY event_date, page_url
ORDER BY views DESC
LIMIT 20;
```

---

## Analytical Query Patterns

### Time-Series Aggregation with Fill

```sql
-- Hourly event count with zero-fill for missing hours
SELECT
    toStartOfHour(event_time)   AS hour,
    count()                     AS events
FROM events
WHERE event_date >= today() - 7
GROUP BY hour
ORDER BY hour
WITH FILL                                  -- fills gaps with 0 between min and max hour
    FROM toStartOfHour(now() - INTERVAL 7 DAY)
    TO   toStartOfHour(now())
    STEP INTERVAL 1 HOUR;
```

### Window Functions

```sql
-- 7-day rolling average revenue per country
SELECT
    event_date,
    country_code,
    sum(revenue_cents)                                          AS daily_revenue,
    avg(sum(revenue_cents)) OVER (
        PARTITION BY country_code
        ORDER BY event_date
        ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
    )                                                           AS rolling_7d_avg
FROM events
WHERE event_date >= today() - 30
GROUP BY event_date, country_code
ORDER BY country_code, event_date;
```

### Funnel Analysis

```sql
-- Conversion funnel: page_view → add_to_cart → purchase
SELECT
    countIf(has(events, 'page_view'))   AS step1_views,
    countIf(has(events, 'add_to_cart')) AS step2_add_to_cart,
    countIf(has(events, 'purchase'))    AS step3_purchase
FROM (
    SELECT
        user_id,
        groupArray(event_type) AS events
    FROM events
    WHERE event_date = today()
    GROUP BY user_id
);
```

### Top-N with LIMIT BY

```sql
-- Top 3 pages per country by view count
SELECT
    country_code,
    page_url,
    count() AS views
FROM events
WHERE event_date = today()
GROUP BY country_code, page_url
ORDER BY country_code, views DESC
LIMIT 3 BY country_code;
```

### Approximate Aggregations (for dashboards)

```sql
-- Approximate distinct user count — much faster than COUNT(DISTINCT)
SELECT uniq(user_id) AS approx_users FROM events WHERE event_date = today();

-- Approximate quantiles
SELECT quantile(0.95)(duration_ms) AS p95_duration FROM events WHERE event_date = today();

-- Multiple quantiles in one pass
SELECT quantiles(0.50, 0.90, 0.95, 0.99)(duration_ms) AS latency_quantiles
FROM events WHERE event_date = today();
```

---

## Materialized Views

Materialized views in ClickHouse are **insert triggers** — they run on every insert into the source table and write transformed/aggregated rows to a target table. They do **not** backfill historical data.

```sql
-- Backfill pattern: insert historical data into the target manually
INSERT INTO page_views_daily_agg
SELECT
    event_date,
    page_url,
    countState()        AS views,
    uniqState(user_id)  AS unique_users
FROM page_views
GROUP BY event_date, page_url;
```

> Always create the **target table first**, then the materialized view. Dropping the MV does not drop the target table.

---

## Connection Management

### Python — clickhouse-connect (official)

```python
import clickhouse_connect

# HTTP interface (recommended for most use cases)
client = clickhouse_connect.get_client(
    host='localhost',
    port=8123,
    username='default',
    password='',
    database='analytics',
    connect_timeout=10,
    query_limit=0,              # no row limit on results
    compress=True,              # compress HTTP responses
)

# Query — returns a QueryResult; use result_rows for list of tuples
result = client.query(
    'SELECT event_date, count() FROM events WHERE event_date >= {start:Date} GROUP BY event_date',
    parameters={'start': '2024-01-01'}
)
print(result.result_rows)

# Insert DataFrame (pandas)
import pandas as pd
client.insert_df('events', df)
```

### Python — Connection Pooling with SQLAlchemy

```python
from sqlalchemy import create_engine

engine = create_engine(
    'clickhouse+http://default:@localhost:8123/analytics',
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_pre_ping=True,
)
```

### Node.js — @clickhouse/client

```javascript
import { createClient } from '@clickhouse/client';

const client = createClient({
  host: 'http://localhost:8123',
  database: 'analytics',
  username: 'default',
  password: '',
  max_open_connections: 10,     // connection pool size
  request_timeout: 30_000,
  compression: { response: true },
});

const result = await client.query({
  query: 'SELECT event_date, count() FROM events WHERE event_date >= {start:Date} GROUP BY event_date',
  query_params: { start: '2024-01-01' },
  format: 'JSONEachRow',
});
const rows = await result.json();
```

### Go — clickhouse-go

```go
import "github.com/ClickHouse/clickhouse-go/v2"

conn, err := clickhouse.Open(&clickhouse.Options{
    Addr: []string{"localhost:9000"},   // native TCP interface — faster than HTTP for bulk
    Auth: clickhouse.Auth{
        Database: "analytics",
        Username: "default",
        Password: "",
    },
    MaxOpenConns:    10,
    MaxIdleConns:    5,
    ConnMaxLifetime: time.Hour,
    DialTimeout:     5 * time.Second,
    ReadTimeout:     30 * time.Second,
    Compression: &clickhouse.Compression{Method: clickhouse.CompressionLZ4},
})
```

---

## Performance Diagnostics

### EXPLAIN

```sql
-- Check query plan and which granules are read
EXPLAIN indexes = 1 SELECT count() FROM events WHERE event_date = today() AND user_id = 1001;
-- Look for: Granules — fewer is better
-- Look for: PK range — confirms primary key is being used

-- Full pipeline breakdown
EXPLAIN PIPELINE SELECT count() FROM events WHERE event_date = today();
```

### system tables

```sql
-- Recent slow queries (> 1 second)
SELECT
    query_start_time,
    round(query_duration_ms / 1000, 2) AS duration_s,
    read_rows,
    formatReadableSize(read_bytes)  AS read_size,
    query
FROM system.query_log
WHERE type = 'QueryFinish'
  AND query_duration_ms > 1000
  AND event_date = today()
ORDER BY query_duration_ms DESC
LIMIT 20;

-- Current running queries
SELECT query_id, elapsed, read_rows, query FROM system.processes ORDER BY elapsed DESC;

-- Kill a slow query
KILL QUERY WHERE query_id = 'abc123';

-- Part count per table (high count = merges falling behind)
SELECT table, count() AS parts, sum(rows) AS total_rows
FROM system.parts
WHERE active AND database = currentDatabase()
GROUP BY table
ORDER BY parts DESC;

-- Merge backlog
SELECT table, count() AS merges_running FROM system.merges GROUP BY table;
```

---

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| Inserting one row at a time | Creates one part per insert; triggers `Too many parts` error | Batch inserts — minimum 1,000 rows per batch |
| Low-cardinality column first in `ORDER BY` | Poor granule pruning; full scan instead of skip | Put high-cardinality equality columns first |
| Too many partitions (> 1,000) | Slow metadata operations; memory pressure | Partition by month or quarter; use `ORDER BY` for fine-grained pruning |
| `SELECT *` on wide tables | Reads all columns — negates columnar advantage | Select only required columns |
| `COUNT(DISTINCT col)` on large tables | Exact distinct is expensive | Use `uniq()` for approximate counts on dashboards |
| `Nullable` on every column | Disables some optimisations; larger on-disk | Use sentinel values (0, empty string) for non-critical nulls |
| Querying `ReplacingMergeTree` without `FINAL` | Returns duplicate rows until background merge runs | Use `FINAL` or query at a safe lag after insert |
| No materialized view for repeated aggregations | Aggregation re-runs on raw data at query time | Pre-aggregate with `AggregatingMergeTree` + materialized view |
| Using `Float64` for money | Floating-point rounding errors | Use `Decimal(18, 2)` or store as integer cents |
| `ALTER TABLE ... DELETE` for large deletes | Rewrites entire partitions; slow | Use `TTL` for time-based expiry; or `DROP PARTITION` for bulk deletes |

---

## Examples

**Count unique visitors per day for the last 30 days:**
Use `uniq(user_id)` grouped by `toDate(event_time)` with a `WHERE event_date >= today() - 30` filter. Add a covering index by putting `event_date` as the leading `ORDER BY` column.

**Pre-aggregate hourly revenue for a dashboard:**
Create a `SummingMergeTree` target table keyed on `(event_date, hour, country_code)` and a materialized view that projects `toStartOfHour(event_time)` and `revenue_cents` from the raw events table.

**Deduplicate user profile updates:**
Use `ReplacingMergeTree(updated_at)` keyed on `user_id`. Query with `FINAL` in low-traffic scenarios or accept eventual consistency for dashboards.

**Backfill a new materialized view on existing data:**
Create the target table and MV, then run a manual `INSERT INTO target SELECT ... FROM source` to populate historical data before the MV takes over for new inserts.

---

## Quick Reference

| Pattern | When to Use |
|---|---|
| `MergeTree` | Default for any new analytical table |
| `ReplacingMergeTree(ver)` | Upsert / last-write-wins deduplication |
| `SummingMergeTree` | Pre-summed counters and totals |
| `AggregatingMergeTree` + MV | Custom pre-aggregations (uniq, quantile, etc.) |
| `LowCardinality(String)` | Any string column with < ~10k distinct values |
| `uniq()` | Approximate distinct count on dashboards |
| `quantiles(0.5, 0.95, 0.99)` | Latency percentiles in one pass |
| `PARTITION BY toYYYYMM(date)` | Time-series data with monthly retention |
| `TTL col + INTERVAL n MONTH` | Automatic data expiry |
| `WITH FILL` | Zero-fill gaps in time-series results |
| Batch inserts (≥ 1,000 rows) | Always — avoid `Too many parts` |
| `EXPLAIN indexes = 1` | Check granule pruning before optimising |

---

## Related

- Skill: `postgres-patterns` — PostgreSQL for transactional workloads alongside ClickHouse
- Skill: `mysql-patterns` — MySQL as the OLTP source feeding ClickHouse via CDC
- Skill: `redis-patterns` — Redis cache layer in front of ClickHouse for repeated dashboard queries
- Skill: `database-migrations` — schema versioning strategies (ClickHouse has limited `ALTER` support)
