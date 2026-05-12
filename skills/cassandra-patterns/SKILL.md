---
name: cassandra-patterns
description: Apache Cassandra data modelling, partition key design, clustering columns, CQL patterns, consistency levels, connection management, and performance tuning for distributed workloads.
origin: claude-db-patterns
author: anbanmv
---

# Cassandra Patterns

Quick reference for Apache Cassandra best practices across high-throughput, distributed, and time-series workloads.

## How It Works

Cassandra is a wide-column distributed database designed for write-heavy, always-available workloads. Data is distributed across nodes using consistent hashing on the **partition key** — all rows with the same partition key are stored together on the same node(s). Within a partition, rows are sorted by **clustering columns**. There is no query planner in the relational sense — queries must be designed around the table structure, not the other way around. Cassandra trades consistency for availability and partition tolerance (AP in CAP): it supports tunable consistency levels, allowing you to choose between higher performance (eventual consistency) and stronger guarantees (quorum reads/writes). Replication is configured per keyspace; `NetworkTopologyStrategy` is required for multi-datacenter deployments.

## When to Activate

- Designing Cassandra tables and choosing partition keys
- Writing CQL queries, inserts, upserts, or deletes
- Choosing consistency levels for reads and writes
- Modelling time-series or IoT data
- Diagnosing hot partitions, tombstone issues, or slow queries
- Configuring replication strategy or connection pooling
- Migrating from a relational schema to Cassandra

## Data Modelling Fundamentals

Cassandra data modelling is **query-driven** — design tables around the queries you need, not around entities. It is normal and expected to duplicate data across multiple tables to serve different query patterns.

### Partition Key vs Clustering Columns

| Concept | Role | Example |
|---|---|---|
| **Partition key** | Determines which node(s) store the row; used in `WHERE` with `=` | `user_id`, `(tenant_id, date)` |
| **Clustering columns** | Sort order within a partition; used in `WHERE` with `=`, `<`, `>`, `IN` | `created_at DESC`, `event_id` |
| **Regular columns** | Data payload; cannot be filtered without `ALLOW FILTERING` | `name`, `amount`, `status` |

### Rules for Choosing a Partition Key

- Partition key must appear in every query `WHERE` clause with an equality condition
- Aim for **even data distribution** — avoid keys that concentrate all writes on one node (hot partition)
- Aim for **partition sizes under 100 MB** (practical limit; hard limit is 2 GB) and under ~100,000 rows per partition
- Composite partition keys `(col_a, col_b)` can help distribute data when a single column is too coarse

### Query-First Modelling Example

```
Queries needed:
  Q1: Get all events for a user, newest first
  Q2: Get all events for a user on a specific date, newest first

-- Q1 table
CREATE TABLE events_by_user (
    user_id     UUID,
    created_at  TIMESTAMP,
    event_id    UUID,
    event_type  TEXT,
    payload     TEXT,
    PRIMARY KEY (user_id, created_at, event_id)
) WITH CLUSTERING ORDER BY (created_at DESC, event_id ASC);

-- Q2 table — separate table for the date-scoped query
CREATE TABLE events_by_user_date (
    user_id     UUID,
    event_date  DATE,
    created_at  TIMESTAMP,
    event_id    UUID,
    event_type  TEXT,
    payload     TEXT,
    PRIMARY KEY ((user_id, event_date), created_at, event_id)
) WITH CLUSTERING ORDER BY (created_at DESC, event_id ASC);
```

Write to both tables in the same logged batch when inserting.

---

## CQL Patterns

### Keyspace and Table Creation

```sql
-- Keyspace with NetworkTopologyStrategy (required for multi-DC)
CREATE KEYSPACE IF NOT EXISTS myapp
WITH replication = {
    'class': 'NetworkTopologyStrategy',
    'dc1': 3,       -- 3 replicas in dc1
    'dc2': 3        -- 3 replicas in dc2
}
AND durable_writes = true;

USE myapp;

-- Table template
CREATE TABLE IF NOT EXISTS user_events (
    user_id     UUID,
    created_at  TIMESTAMP,
    event_id    UUID,
    event_type  TEXT,
    metadata    MAP<TEXT, TEXT>,
    tags        SET<TEXT>,
    PRIMARY KEY (user_id, created_at, event_id)
) WITH CLUSTERING ORDER BY (created_at DESC, event_id ASC)
  AND default_time_to_live = 0          -- set TTL here or per-write
  AND gc_grace_seconds = 864000         -- 10 days; must exceed repair interval
  AND compaction = {
      'class': 'TimeWindowCompactionStrategy',
      'compaction_window_unit': 'DAYS',
      'compaction_window_size': 1
  };
```

### INSERT (always an upsert in Cassandra)

```python
from cassandra.cluster import Cluster
from cassandra.query import SimpleStatement
import uuid
from datetime import datetime, timezone

cluster = Cluster(['localhost'])
session = cluster.connect('myapp')

insert_stmt = session.prepare("""
    INSERT INTO user_events (user_id, created_at, event_id, event_type, metadata)
    VALUES (?, ?, ?, ?, ?)
    USING TTL 2592000
""")  # TTL = 30 days in seconds

session.execute(insert_stmt, [
    uuid.UUID('some-user-uuid'),
    datetime.now(timezone.utc),
    uuid.uuid4(),
    'page_view',
    {'page': '/home', 'referrer': 'google'}
])
```

> In Cassandra, `INSERT` and `UPDATE` are both upserts — there is no "insert or fail if exists". If you need true insert-only semantics, use `INSERT ... IF NOT EXISTS` (lightweight transaction — expensive, use sparingly).

### SELECT with clustering column range

```python
select_stmt = session.prepare("""
    SELECT event_id, created_at, event_type
    FROM user_events
    WHERE user_id = ?
      AND created_at >= ?
      AND created_at <= ?
    LIMIT 50
""")

rows = session.execute(select_stmt, [
    user_id,
    start_ts,
    end_ts,
])
```

> Always filter on the full partition key first. Range conditions on clustering columns are allowed. Never use `ALLOW FILTERING` in production — it triggers a full cluster scan.

### Lightweight Transactions (LWT)

```sql
-- Conditional insert (IF NOT EXISTS) — only if the row does not exist
INSERT INTO user_profiles (user_id, email, created_at)
VALUES (?, ?, ?)
IF NOT EXISTS;

-- Conditional update (IF condition)
UPDATE user_profiles
SET email = ?
WHERE user_id = ?
IF email = ?;   -- optimistic lock on current value
```

> LWTs use Paxos and are ~4–10x slower than regular writes. Use only where true compare-and-swap semantics are required (e.g. account creation, optimistic locking). Never use LWT for normal inserts.

### Logged Batch (multi-table write atomicity)

```python
from cassandra.query import BatchStatement, BatchType

batch = BatchStatement(batch_type=BatchType.LOGGED)
batch.add(insert_events_by_user_stmt, [user_id, created_at, event_id, event_type])
batch.add(insert_events_by_date_stmt, [user_id, event_date, created_at, event_id, event_type])
session.execute(batch)
```

> Use logged batches **only** to keep denormalised tables in sync (atomicity across tables). Do not use batches as a performance optimisation — Cassandra batches are not faster than individual writes and increase coordinator load.

### TTL (Time-To-Live)

```sql
-- Per-row TTL at write time
INSERT INTO sessions (session_id, user_id, data)
VALUES (?, ?, ?)
USING TTL 86400;   -- expires after 24 hours

-- Check remaining TTL
SELECT TTL(data) FROM sessions WHERE session_id = ?;

-- Update TTL without changing data
UPDATE sessions USING TTL 86400 SET data = ? WHERE session_id = ?;
```

### Collections

```sql
-- MAP: key-value metadata
UPDATE user_events SET metadata = metadata + {'source': 'mobile'} WHERE ...;

-- SET: unique tags (no duplicates)
UPDATE user_events SET tags = tags + {'beta', 'new_user'} WHERE ...;

-- LIST: ordered items (use sparingly — prepend/append is O(n))
UPDATE user_events SET steps = steps + ['step3'] WHERE ...;

-- Remove from collection
UPDATE user_events SET tags = tags - {'beta'} WHERE ...;
```

> Avoid large collections (> a few hundred elements). Collections are read and written in full — a large MAP or SET makes every read fetch the entire collection.

---

## Time-Series Pattern

ClickHouse or TimescaleDB are better for heavy analytics, but Cassandra is a strong choice for high-write time-series with point lookups and range scans.

```sql
-- Bucket by day to keep partition size bounded
CREATE TABLE sensor_readings (
    sensor_id   TEXT,
    bucket_date DATE,                           -- partition bucket
    recorded_at TIMESTAMP,
    reading_id  UUID,
    value       DOUBLE,
    unit        TEXT,
    PRIMARY KEY ((sensor_id, bucket_date), recorded_at, reading_id)
) WITH CLUSTERING ORDER BY (recorded_at DESC, reading_id ASC)
  AND default_time_to_live = 7776000            -- 90 days
  AND compaction = {
      'class': 'TimeWindowCompactionStrategy',
      'compaction_window_unit': 'DAYS',
      'compaction_window_size': 1
  };
```

Query across multiple day buckets in the application layer:

```python
from datetime import date, timedelta

def get_readings(sensor_id: str, start: date, end: date):
    results = []
    current = start
    while current <= end:
        rows = session.execute(select_stmt, [sensor_id, current, start_ts, end_ts])
        results.extend(rows)
        current += timedelta(days=1)
    return results
```

---

## Consistency Levels

| Level | Reads | Writes | Use Case |
|---|---|---|---|
| `ONE` | Fastest; may read stale | Fastest; no durability guarantee | Metrics, non-critical logs |
| `LOCAL_ONE` | Fastest within local DC | Same | Multi-DC; avoid cross-DC latency |
| `QUORUM` | Majority of all replicas | Majority of all replicas | Strong consistency across DCs |
| `LOCAL_QUORUM` | Majority within local DC | Majority within local DC | Strong consistency, single DC latency |
| `ALL` | All replicas | All replicas | Maximum consistency; fails if any node is down |

**Rule of thumb:** use `LOCAL_QUORUM` for writes and `LOCAL_QUORUM` for reads in production. This provides strong consistency within a DC without cross-DC latency on every operation.

```python
from cassandra import ConsistencyLevel
from cassandra.query import SimpleStatement

stmt = SimpleStatement(
    "INSERT INTO user_events ...",
    consistency_level=ConsistencyLevel.LOCAL_QUORUM
)
session.execute(stmt)
```

---

## Connection Management

### Python — cassandra-driver

```python
from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
from cassandra.policies import DCAwareRoundRobinPolicy, RetryPolicy
from cassandra import ConsistencyLevel
from cassandra.query import dict_factory

profile = ExecutionProfile(
    load_balancing_policy=DCAwareRoundRobinPolicy(local_dc='dc1'),
    retry_policy=RetryPolicy(),
    consistency_level=ConsistencyLevel.LOCAL_QUORUM,
    row_factory=dict_factory,
    request_timeout=10.0,
)

cluster = Cluster(
    contact_points=['cassandra-node-1', 'cassandra-node-2'],
    execution_profiles={EXEC_PROFILE_DEFAULT: profile},
    protocol_version=5,
    port=9042,
)

session = cluster.connect('myapp')

# Always use prepared statements — compiled once, executed many times
insert_stmt = session.prepare("INSERT INTO user_events (...) VALUES (...)")
```

> `Cluster` and `Session` are thread-safe singletons. Create them once at application startup and reuse across all requests. The driver manages an internal connection pool per host automatically.

### Node.js — cassandra-driver

```javascript
import { Client, policies, types } from 'cassandra-driver';

const client = new Client({
  contactPoints: ['cassandra-node-1', 'cassandra-node-2'],
  localDataCenter: 'dc1',
  keyspace: 'myapp',
  policies: {
    loadBalancing: new policies.loadBalancing.DCAwareRoundRobinPolicy('dc1'),
    retry: new policies.retry.RetryPolicy(),
  },
  queryOptions: {
    consistency: types.consistencies.localQuorum,
    prepare: true,          // auto-prepare all queries
  },
  pooling: {
    coreConnectionsPerHost: {
      [types.distance.local]: 2,
      [types.distance.remote]: 1,
    },
  },
});

await client.connect();
```

### Go — gocql

```go
import "github.com/gocql/gocql"

cluster := gocql.NewCluster("cassandra-node-1", "cassandra-node-2")
cluster.Keyspace = "myapp"
cluster.Consistency = gocql.LocalQuorum
cluster.ProtoVersion = 4
cluster.ConnectTimeout = 10 * time.Second
cluster.Timeout = 10 * time.Second
cluster.NumConns = 2                            // connections per host

session, err := cluster.CreateSession()
if err != nil {
    log.Fatal(err)
}
defer session.Close()

// Prepared statement
stmt := `INSERT INTO user_events (user_id, created_at, event_id, event_type) VALUES (?, ?, ?, ?)`
if err := session.Query(stmt, userID, createdAt, eventID, eventType).Exec(); err != nil {
    log.Printf("insert failed: %v", err)
}
```

---

## Performance Diagnostics

```sql
-- Check partition size estimates (Cassandra 4.0+)
SELECT partitions_count, mean_partition_size, max_partition_size
FROM system.size_estimates
WHERE keyspace_name = 'myapp' AND table_name = 'user_events';

-- Inspect compaction activity
SELECT keyspace_name, columnfamily_name, compaction_completed_tasks, compaction_pending_tasks
FROM system.compaction_history LIMIT 20;

-- Trace a slow query (run in cqlsh)
TRACING ON;
SELECT * FROM user_events WHERE user_id = ? LIMIT 10;
TRACING OFF;

-- Check for tombstone-heavy reads (nodetool)
-- nodetool tpstats | grep TombstoneScanned
```

### nodetool essentials

```bash
nodetool status                        # cluster health — UN = Up/Normal
nodetool tpstats                       # thread pool stats — check Dropped for backpressure
nodetool tablestats myapp.user_events  # SSTable count, partition size, tombstones
nodetool compactionstats               # pending compactions
nodetool repair myapp                  # trigger anti-entropy repair (run regularly)
```

---

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| `ALLOW FILTERING` in production | Full cluster scan on every query; O(n) cost | Redesign table with query-appropriate partition key |
| Designing tables around entities, not queries | Queries fail or require `ALLOW FILTERING` | Model tables for each distinct query pattern; duplicate data |
| Hot partition | All traffic hits one node; limits throughput | Add a bucket or random suffix to the partition key to spread load |
| Unbounded partition growth | Partition exceeds 100 MB; read performance degrades | Bucket by time (day/month) or add a bucketing column |
| Large collections (MAP, SET, LIST) | Entire collection read/written on every access | Flatten into clustering columns or a separate table |
| Batches for performance | Increases coordinator load; slower than individual writes | Use batches only for multi-table atomicity, not throughput |
| Lightweight transactions everywhere | Paxos overhead — 4–10x slower than normal writes | Use LWT only for true compare-and-swap requirements |
| No TTL on ephemeral data | Tombstones accumulate; slow reads and compaction pressure | Set `default_time_to_live` on the table or `USING TTL` per write |
| Skipping repairs | Replica divergence; stale reads after node failures | Run `nodetool repair` on a schedule shorter than `gc_grace_seconds` |
| `SELECT *` with no partition key | Full scan; almost always wrong in Cassandra | Always provide the full partition key in `WHERE` |

---

## Examples

**Store and retrieve a user's activity feed, newest first:**
Create a table with `user_id` as partition key and `(created_at DESC, event_id)` as clustering columns. Query with `WHERE user_id = ? LIMIT 20` — no range condition needed for the latest items.

**Keep partition size bounded for a high-write IoT sensor:**
Use a composite partition key `(sensor_id, bucket_date)` where `bucket_date = toDate(recorded_at)`. Each day's data lives in its own partition. Query the last N days by iterating buckets in the application layer.

**Deduplicate user registrations:**
Use `INSERT INTO users (...) IF NOT EXISTS` (LWT) exactly once at signup. After that, use normal writes — LWTs on every profile update are not needed.

**Expire sessions automatically:**
Set `USING TTL 86400` on the INSERT. Cassandra will delete the row after 24 hours without any application-side cleanup job.

---

## Quick Reference

| Pattern | When to Use |
|---|---|
| Composite partition key `(tenant, date)` | Distribute high-volume data evenly; bound partition size |
| `CLUSTERING ORDER BY (ts DESC)` | Newest-first reads without `ORDER BY` at query time |
| `TimeWindowCompactionStrategy` | Time-series tables with TTL |
| `LOCAL_QUORUM` read + write | Default for production — strong consistency, local DC latency |
| Prepared statements | Always — avoid re-parsing on every query |
| Logged batch | Multi-table atomic write for denormalised tables only |
| `USING TTL` | Sessions, tokens, cache entries, ephemeral data |
| `IF NOT EXISTS` LWT | True insert-once semantics (e.g. user signup) |
| `nodetool repair` | Schedule regularly — must run within `gc_grace_seconds` |
| Day-bucket partitioning | Time-series with predictable, bounded partition growth |

---

## Related

- Skill: `redis-patterns` — Redis as a cache layer in front of Cassandra for hot reads
- Skill: `clickhouse-patterns` — ClickHouse for analytical queries on data ingested via Cassandra
- Skill: `database-migrations` — schema evolution strategies (Cassandra `ALTER TABLE` is limited)
- Skill: `mongodb-patterns` — document database alternative for flexible schema workloads
