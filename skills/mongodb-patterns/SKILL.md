---
name: mongodb-patterns
description: MongoDB schema design, indexing, aggregation pipelines, transactions, connection management, and performance patterns for production applications.
origin: claude-db-patterns
author: anbanmv
---

# MongoDB Patterns

Quick reference for MongoDB best practices across common backend use cases.

## How It Works

MongoDB is a document-oriented database that stores data as BSON (binary JSON) documents grouped into collections. Unlike relational databases, there is no fixed schema — each document can have different fields. Queries use a JSON-like filter syntax; the query planner uses indexes when available. MongoDB 4.0+ supports multi-document ACID transactions. Replica sets provide high availability; sharded clusters provide horizontal scaling. Clients communicate via the MongoDB Wire Protocol; connection pooling is built into all official drivers.

## When to Activate

- Designing MongoDB collections and document schemas
- Writing queries, aggregation pipelines, or update operations
- Adding indexes to improve query performance
- Implementing transactions across multiple documents or collections
- Configuring connection pooling or replica sets
- Diagnosing slow queries using explain plans
- Migrating data or evolving schemas without downtime

## Index Cheat Sheet

| Query Pattern | Index Type | Example |
|--------------|------------|---------|
| `{ field: value }` equality | Single field | `db.col.createIndex({ field: 1 })` |
| Multiple equality/range fields | Compound | `db.col.createIndex({ a: 1, b: -1 })` |
| Text search | Text | `db.col.createIndex({ body: "text" })` |
| Geospatial queries | 2dsphere | `db.col.createIndex({ loc: "2dsphere" })` |
| Array field membership | Multikey (auto) | `db.col.createIndex({ tags: 1 })` |
| Queries on a subset of documents | Partial | `db.col.createIndex({ age: 1 }, { partialFilterExpression: { active: true } })` |
| Unique constraint | Unique | `db.col.createIndex({ email: 1 }, { unique: true })` |
| TTL (auto-expiry) | TTL | `db.col.createIndex({ createdAt: 1 }, { expireAfterSeconds: 3600 })` |

**Compound index field order:** equality fields first, then sort fields, then range fields (ESR rule).

## Schema Design

### Embed vs. Reference

| Scenario | Approach | Example |
|----------|----------|---------|
| One-to-few, data always read together | **Embed** | User → addresses |
| One-to-many, child data grows unboundedly | **Reference** | Order → line items |
| Many-to-many | **Reference with arrays** | Posts ↔ tags |
| Frequently updated child data | **Reference** | Product → inventory count |
| Child data rarely accessed alone | **Embed** | Blog post → comments (< 100) |

### Document Template

```javascript
// Always include audit fields
{
  _id: ObjectId(),           // default; or use custom string/UUID
  createdAt: new Date(),
  updatedAt: new Date(),
  // domain fields...
}
```

### Bucket Pattern (Time-Series)

```javascript
// Instead of one document per event, bucket by hour
{
  _id: ObjectId(),
  sensor_id: "sensor_42",
  bucket_start: ISODate("2024-01-01T10:00:00Z"),
  count: 60,
  readings: [23.1, 23.3, 23.0, /* ... */],
  min: 22.8,
  max: 23.5,
  avg: 23.1
}
// Index: { sensor_id: 1, bucket_start: -1 }
```

> Reduces document count, improves range query performance, lowers index size.

### Outlier Pattern

```javascript
// Main document with capped array
{
  _id: "post_123",
  title: "...",
  comments: [ /* first 100 */ ],
  comment_count: 4200,
  has_extra_comments: true     // flag when array is capped
}
// Overflow documents
{ post_id: "post_123", comments: [ /* next batch */ ] }
```

## Core Patterns

### CRUD Operations

```python
from pymongo import MongoClient
from datetime import datetime, timezone

client = MongoClient("mongodb://localhost:27017/")
db = client["shop"]
orders = db["orders"]

# Insert
result = orders.insert_one({
    "user_id": "user_123",
    "items": [{"sku": "ABC", "qty": 2, "price": 9.99}],
    "total": 19.98,
    "status": "pending",
    "createdAt": datetime.now(timezone.utc),
    "updatedAt": datetime.now(timezone.utc),
})

# Find with projection (only fetch needed fields)
order = orders.find_one(
    {"_id": result.inserted_id},
    {"user_id": 1, "total": 1, "status": 1}
)

# Update (always use $set — never replace whole document accidentally)
orders.update_one(
    {"_id": result.inserted_id},
    {"$set": {"status": "shipped", "updatedAt": datetime.now(timezone.utc)}}
)

# Delete
orders.delete_one({"_id": result.inserted_id})
```

### Upsert

```python
orders.update_one(
    {"user_id": "user_123", "status": "cart"},
    {
        "$set": {"updatedAt": datetime.now(timezone.utc)},
        "$setOnInsert": {"createdAt": datetime.now(timezone.utc), "items": []},
    },
    upsert=True
)
```

### Cursor Pagination (Keyset)

```python
# First page
cursor = orders.find(
    {"status": "pending"},
    {"_id": 1, "createdAt": 1, "total": 1}
).sort([("createdAt", -1), ("_id", -1)]).limit(20)

# Next page — pass last seen (createdAt, _id) as cursor
cursor = orders.find(
    {
        "status": "pending",
        "$or": [
            {"createdAt": {"$lt": last_created_at}},
            {"createdAt": last_created_at, "_id": {"$lt": last_id}},
        ]
    }
).sort([("createdAt", -1), ("_id", -1)]).limit(20)
```

> Never use `skip()` for deep pagination — it scans and discards documents, O(n) cost.

### Soft Delete

```python
# Soft delete
orders.update_one(
    {"_id": order_id},
    {"$set": {"deletedAt": datetime.now(timezone.utc)}}
)

# Always filter deleted documents in queries
orders.find({"user_id": user_id, "deletedAt": {"$exists": False}})

# Partial index to exclude deleted docs from main index
db.orders.create_index(
    [("user_id", 1), ("status", 1)],
    partialFilterExpression={"deletedAt": {"$exists": False}}
)
```

## Aggregation Pipeline

```python
# Sales summary per user for the last 30 days
from datetime import timedelta

pipeline = [
    # Stage 1: filter
    {"$match": {
        "status": "completed",
        "createdAt": {"$gte": datetime.now(timezone.utc) - timedelta(days=30)}
    }},
    # Stage 2: group
    {"$group": {
        "_id": "$user_id",
        "order_count": {"$sum": 1},
        "total_spent": {"$sum": "$total"},
        "avg_order": {"$avg": "$total"},
    }},
    # Stage 3: sort
    {"$sort": {"total_spent": -1}},
    # Stage 4: limit
    {"$limit": 100},
    # Stage 5: reshape output
    {"$project": {
        "user_id": "$_id",
        "order_count": 1,
        "total_spent": {"$round": ["$total_spent", 2]},
        "avg_order": {"$round": ["$avg_order", 2]},
        "_id": 0,
    }},
]

results = list(orders.aggregate(pipeline))
```

### $lookup (Join)

```python
# Enrich orders with user details
pipeline = [
    {"$match": {"status": "pending"}},
    {"$lookup": {
        "from": "users",
        "localField": "user_id",
        "foreignField": "_id",
        "as": "user",
        "pipeline": [{"$project": {"name": 1, "email": 1}}],  # limit joined fields
    }},
    {"$unwind": {"path": "$user", "preserveNullAndEmptyArrays": True}},
]
```

> `$lookup` across large collections is expensive. Prefer embedding frequently co-read data.

## Transactions (MongoDB 4.0+)

```python
with client.start_session() as session:
    with session.start_transaction():
        try:
            accounts.update_one(
                {"_id": from_id},
                {"$inc": {"balance": -amount}},
                session=session
            )
            accounts.update_one(
                {"_id": to_id},
                {"$inc": {"balance": amount}},
                session=session
            )
            session.commit_transaction()
        except Exception:
            session.abort_transaction()
            raise
```

> Transactions require a **replica set** (even a single-node replica set). Standalone mongod does not support multi-document transactions. Keep transactions short — they hold locks and have a 60-second default timeout.

## Connection Management

### Connection Pooling (Python — pymongo)

```python
from pymongo import MongoClient

client = MongoClient(
    "mongodb://user:pass@host:27017/db",
    maxPoolSize=20,           # Max connections in pool
    minPoolSize=5,            # Keep at least 5 connections open
    connectTimeoutMS=5000,    # Fail fast on connect
    socketTimeoutMS=10000,    # Fail fast on slow operations
    serverSelectionTimeoutMS=5000,
    retryWrites=True,         # Automatically retry transient write failures
    retryReads=True,
    w="majority",             # Write concern — wait for majority of replica set
)

# MongoClient is thread-safe and should be a singleton — create once, reuse everywhere
db = client["shop"]
```

### Connection Pooling (Node.js — mongodb driver)

```javascript
import { MongoClient } from 'mongodb';

const client = new MongoClient('mongodb://user:pass@host:27017', {
  maxPoolSize: 20,
  minPoolSize: 5,
  connectTimeoutMS: 5000,
  socketTimeoutMS: 10000,
  retryWrites: true,
  retryReads: true,
  writeConcern: { w: 'majority' },
});

// Connect once at application startup
await client.connect();
const db = client.db('shop');

// Reuse db across requests — never call connect() per request
```

## Performance Diagnostics

### Explain Plan

```javascript
// Check if query uses an index
db.orders.find({ user_id: "user_123", status: "pending" }).explain("executionStats")
// Look for: IXSCAN (good) vs COLLSCAN (bad)
// Check: nReturned vs totalDocsExamined — ratio should be close to 1:1
```

### Current Operations

```javascript
// Find long-running operations (> 5 seconds)
db.currentOp({ "secs_running": { "$gt": 5 } })

// Kill a specific operation
db.killOp(<opid>)
```

### Slow Query Log (Profiler)

```javascript
// Enable profiling for queries > 100ms
db.setProfilingLevel(1, { slowms: 100 })

// Query the profiler
db.system.profile.find().sort({ ts: -1 }).limit(10)

// Disable profiling
db.setProfilingLevel(0)
```

### Index Usage Stats

```javascript
// Check which indexes are being used
db.orders.aggregate([{ $indexStats: {} }])

// Find unused indexes (hint: drop them — they slow down writes)
db.orders.aggregate([
    { $indexStats: {} },
    { $match: { "accesses.ops": 0 } }
])
```

## Security Hardening

```javascript
// Create least-privilege application user
use admin
db.createUser({
    user: "app",
    pwd: "strong-random-password",
    roles: [{ role: "readWrite", db: "shop" }]
    // Never use: root, dbAdminAnyDatabase, or clusterAdmin for app accounts
})

// Enable authentication in mongod.conf
// security:
//   authorization: enabled

// Restrict network binding (mongod.conf)
// net:
//   bindIp: 127.0.0.1,10.0.0.5   # never 0.0.0.0 in production

// Enable TLS (mongod.conf)
// net:
//   tls:
//     mode: requireTLS
//     certificateKeyFile: /etc/ssl/mongodb.pem
//     CAFile: /etc/ssl/ca.pem
```

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| Using `skip()` for pagination | O(n) scan to skip documents | Use keyset pagination on `_id` or `(createdAt, _id)` |
| Unbounded arrays in documents | Document grows past 16 MB limit; slow updates | Cap arrays; use reference pattern or bucket pattern |
| Replacing whole documents with `update()` | Overwrites fields set by concurrent writers | Always use `$set`, `$inc`, `$push` operators |
| No index on query fields | Full collection scan on every query | Run `explain()` and add indexes for frequent queries |
| Single mongod in production | No failover; no transaction support | Use a replica set (minimum 3 nodes) |
| Storing large files as BSON | 16 MB document limit; slow queries | Use GridFS or object storage (S3); store URL in document |
| `w:0` write concern | Fire-and-forget; data loss on crash | Use `w: "majority"` for important writes |
| Transactions for every write | High latency; lock contention | Use atomic single-document operations where possible |
| `$where` with JavaScript | Slow (runs JS engine); injection risk | Use native query operators |
| Indexing every field | Slows writes; wastes RAM | Index only fields used in queries/sorts |

## Examples

**Model a blog with posts and comments:**
Embed the first 20 comments in the post document. Use the outlier pattern with a `has_extra_comments` flag and separate overflow documents for posts with > 20 comments.

**Paginate an activity feed efficiently:**
Use keyset pagination on `(createdAt DESC, _id DESC)` with a compound index `{ createdAt: -1, _id: -1 }`.

**Auto-expire user sessions:**
Store sessions with a `createdAt` field and create a TTL index: `db.sessions.createIndex({ createdAt: 1 }, { expireAfterSeconds: 86400 })`.

**Track running totals without transactions:**
Use `$inc` operator — it is atomic at the single-document level and does not require a transaction.

**Aggregate daily revenue:**
Use a `$match` → `$group` pipeline with `$sum` on the `total` field, bucketed by date using `$dateToString`.

## Quick Reference

| Pattern | When to Use |
|---------|-------------|
| Embed | Data always read together, bounded size |
| Reference | Unbounded relationships, independently queried data |
| Bucket | Time-series or high-volume append-only data |
| TTL index | Auto-expiring sessions, logs, cache documents |
| Partial index | Index only a subset of documents to save space |
| `$inc` / `$set` | Atomic field-level updates without transactions |
| Aggregation pipeline | Multi-stage transformations, grouping, joins |
| Keyset pagination | Deep pagination on large collections |
| Replica set | Always — required for HA and transactions |
| `w: "majority"` | Critical writes that must survive a failover |

## Related

- Skill: `mysql-patterns` — relational database patterns
- Skill: `postgres-patterns` — PostgreSQL patterns
- Skill: `redis-patterns` — caching layer alongside MongoDB
