---
name: dynamodb-patterns
description: Amazon DynamoDB table design, partition key and sort key selection, single-table design, GSI/LSI, condition expressions, DynamoDB Streams, cost optimisation, and connection management for serverless and Lambda workloads.
origin: claude-db-patterns
author: anbanmv
---

# DynamoDB Patterns

Quick reference for Amazon DynamoDB best practices across serverless, Lambda, and high-scale production workloads.

## How It Works

DynamoDB is a fully managed, serverless key-value and document store. Data is stored in **tables**; each item is identified by a **primary key**. The primary key is either a single **partition key** (hash key) or a composite **partition key + sort key** (range key). DynamoDB distributes data across storage partitions using consistent hashing on the partition key — items with the same partition key are stored together and sorted by the sort key. There is no query planner and no joins. All access patterns must be modelled into the key design upfront. Throughput is provisioned or on-demand. AWS charges per read/write request unit (RCU/WCU) and per GB stored, so key design directly affects cost.

## When to Activate

- Designing DynamoDB tables and choosing partition/sort key combinations
- Modelling access patterns using single-table design
- Adding Global Secondary Indexes (GSI) or Local Secondary Indexes (LSI)
- Writing condition expressions, update expressions, or filter expressions
- Implementing optimistic locking or transactions
- Processing change events with DynamoDB Streams
- Diagnosing hot partitions, throttling, or high costs
- Configuring DynamoDB clients in Lambda or containerised applications

---

## Key Design Fundamentals

### Primary Key Types

| Type | Components | When to Use |
|---|---|---|
| **Simple (hash only)** | `PK` | Lookups by a single unique identifier (e.g. `userId`) |
| **Composite (hash + range)** | `PK + SK` | Hierarchical data, one-to-many relationships, range queries |

### Rules for Choosing a Partition Key

- Must appear in every query — DynamoDB cannot retrieve items without the partition key
- Choose a key with **high cardinality** to spread load evenly across partitions
- Avoid low-cardinality keys (e.g. `status`, `country`) as partition keys — they create hot partitions
- A single partition is capped at **3,000 RCU and 1,000 WCU** per second; hot partitions throttle beyond that
- For write-heavy workloads with unavoidably skewed keys, add a **write sharding suffix** (e.g. `userId#1`, `userId#2`) and fan out reads across shards

### Sort Key Patterns

Sort keys enable range queries and hierarchical data within a partition:

```
PK=USER#u123    SK=PROFILE#u123         → user profile
PK=USER#u123    SK=ORDER#2024-01-15#o9  → an order (sorted by date)
PK=USER#u123    SK=ORDER#2024-01-20#o2  → another order
PK=ORDER#o9     SK=ITEM#sku-abc         → line item in an order
```

Sort key query operators: `=`, `begins_with`, `between`, `<`, `<=`, `>`, `>=`.

---

## Single-Table Design

Single-table design stores all entity types in one table using generic attribute names (`PK`, `SK`, `GSI1PK`, `GSI1SK`) and an `entity_type` attribute to distinguish record types. This avoids joins and reduces round trips.

### Naming Convention

```
PK = <ENTITY_TYPE>#<id>
SK = <ENTITY_TYPE>#<id>   (for the item itself)
SK = <RELATED_TYPE>#<id>  (for relationships)
```

### Example — E-Commerce Schema

```
# User item
PK=USER#u123        SK=USER#u123        entity_type=USER   name=Alice
# Order item
PK=ORDER#o9         SK=ORDER#o9         entity_type=ORDER  user_id=u123  total=49.99
# Order line item
PK=ORDER#o9         SK=ITEM#sku-abc     entity_type=ORDER_ITEM  qty=2  price=24.99
# User → Orders relationship
PK=USER#u123        SK=ORDER#2024-01-15#o9   GSI1PK=ORDER#o9   GSI1SK=USER#u123
```

Access patterns served without a scan:
- Get user by ID → `PK=USER#u123, SK=USER#u123`
- Get all orders for a user → `PK=USER#u123, SK begins_with ORDER#`
- Get all line items for an order → `PK=ORDER#o9, SK begins_with ITEM#`
- Get order by ID → GSI1: `GSI1PK=ORDER#o9`

---

## Indexes

### Global Secondary Index (GSI)

A GSI has its own partition key and optional sort key, independent of the base table's primary key. It is eventually consistent by default.

```python
import boto3

dynamodb = boto3.resource('dynamodb', region_name='us-east-1')
table = dynamodb.Table('AppTable')

# Query a GSI — get all orders for a user, sorted by date
response = table.query(
    IndexName='GSI1',
    KeyConditionExpression=Key('GSI1PK').eq('USER#u123') &
                           Key('GSI1SK').begins_with('ORDER#'),
    ScanIndexForward=False,   # newest first
)
items = response['Items']
```

**GSI rules:**
- Maximum 20 GSIs per table
- GSI writes consume additional WCUs — every write to the base table that projects to a GSI incurs a WCU on that GSI
- Project only the attributes you need (`KEYS_ONLY`, `INCLUDE`, or `ALL`) — `ALL` doubles storage cost
- GSIs do not enforce uniqueness

### Local Secondary Index (LSI)

An LSI shares the base table's partition key but has a different sort key. Must be defined at table creation — cannot be added later.

```python
# LSI query — orders for a user sorted by total (not date)
response = table.query(
    IndexName='LSI_by_total',
    KeyConditionExpression=Key('PK').eq('USER#u123') &
                           Key('total').between(Decimal('10'), Decimal('100')),
)
```

**LSI rules:**
- LSIs share the same partition as the base table — limited to 10 GB per partition key
- Maximum 5 LSIs per table
- Prefer GSIs unless you need strong consistency on an alternate sort key within the same partition

---

## Core Operations

### PutItem / GetItem

```python
from boto3.dynamodb.conditions import Key, Attr
from decimal import Decimal
from datetime import datetime, timezone

# PutItem — creates or replaces the item
table.put_item(Item={
    'PK': 'USER#u123',
    'SK': 'USER#u123',
    'entity_type': 'USER',
    'name': 'Alice',
    'email': 'alice@example.com',
    'created_at': datetime.now(timezone.utc).isoformat(),
})

# GetItem — strongly consistent read
response = table.get_item(
    Key={'PK': 'USER#u123', 'SK': 'USER#u123'},
    ConsistentRead=True,        # default is eventually consistent
)
item = response.get('Item')
```

### Query

```python
# All orders for a user in 2024, newest first
response = table.query(
    KeyConditionExpression=Key('PK').eq('USER#u123') &
                           Key('SK').begins_with('ORDER#2024'),
    ScanIndexForward=False,          # descending sort on SK
    Limit=20,
    ProjectionExpression='SK, total, #s',
    ExpressionAttributeNames={'#s': 'status'},  # 'status' is a reserved word
)
```

> Never use `Scan` in production hot paths — it reads every item in the table and consumes RCUs proportional to table size. Use `Scan` only for batch exports, backfills, or admin tooling.

### UpdateItem with Update Expressions

```python
from boto3.dynamodb.conditions import Attr

# Atomic counter increment + field update
table.update_item(
    Key={'PK': 'ORDER#o9', 'SK': 'ORDER#o9'},
    UpdateExpression='SET #s = :s, updated_at = :ts ADD view_count :one',
    ExpressionAttributeNames={'#s': 'status'},
    ExpressionAttributeValues={
        ':s': 'shipped',
        ':ts': datetime.now(timezone.utc).isoformat(),
        ':one': 1,
    },
)
```

Update expression verbs: `SET` (set/add field), `REMOVE` (delete field), `ADD` (numeric increment or set union), `DELETE` (set subtraction).

### Condition Expressions

Condition expressions make writes conditional — they fail with `ConditionalCheckFailedException` if the condition is not met.

```python
# Insert only if item does not exist (true PUT, not upsert)
try:
    table.put_item(
        Item={'PK': 'USER#u123', 'SK': 'USER#u123', 'email': 'alice@example.com'},
        ConditionExpression=Attr('PK').not_exists(),
    )
except dynamodb.meta.client.exceptions.ConditionalCheckFailedException:
    raise ValueError("User already exists")

# Optimistic locking — only update if version matches
table.update_item(
    Key={'PK': 'PRODUCT#p1', 'SK': 'PRODUCT#p1'},
    UpdateExpression='SET price = :p, version = :new_ver',
    ConditionExpression=Attr('version').eq(current_version),
    ExpressionAttributeValues={':p': Decimal('19.99'), ':new_ver': current_version + 1},
)
```

---

## Transactions

DynamoDB transactions group up to 100 operations (across up to 100 items) into an all-or-nothing unit. They cost 2× the normal RCU/WCU.

```python
client = boto3.client('dynamodb', region_name='us-east-1')

# Transfer credit between accounts — atomic debit + credit
client.transact_write_items(Items=[
    {
        'Update': {
            'TableName': 'AppTable',
            'Key': {'PK': {'S': 'ACCOUNT#a1'}, 'SK': {'S': 'ACCOUNT#a1'}},
            'UpdateExpression': 'SET balance = balance - :amt',
            'ConditionExpression': 'balance >= :amt',
            'ExpressionAttributeValues': {':amt': {'N': '50'}},
        }
    },
    {
        'Update': {
            'TableName': 'AppTable',
            'Key': {'PK': {'S': 'ACCOUNT#a2'}, 'SK': {'S': 'ACCOUNT#a2'}},
            'UpdateExpression': 'SET balance = balance + :amt',
            'ExpressionAttributeValues': {':amt': {'N': '50'}},
        }
    },
])
```

> Use transactions only when atomicity is genuinely required. For single-item atomicity, a condition expression on `UpdateItem` is sufficient and costs half as much.

---

## Pagination

DynamoDB returns a `LastEvaluatedKey` when more results exist. Pass it back as `ExclusiveStartKey` to continue.

```python
def query_all_pages(table, **kwargs):
    items = []
    while True:
        response = table.query(**kwargs)
        items.extend(response['Items'])
        last_key = response.get('LastEvaluatedKey')
        if not last_key:
            break
        kwargs['ExclusiveStartKey'] = last_key
    return items
```

> For API responses, return `LastEvaluatedKey` (base64-encoded for safety) as a cursor to the client rather than fetching all pages server-side.

---

## DynamoDB Streams

Streams capture a time-ordered log of item-level changes (INSERT, MODIFY, REMOVE). Common uses: triggering Lambda functions, replicating to search indexes (OpenSearch), cache invalidation, event sourcing.

```python
# Lambda handler — processes a batch of stream records
def handler(event, context):
    for record in event['Records']:
        event_name = record['eventName']   # INSERT | MODIFY | REMOVE
        new_image = record['dynamodb'].get('NewImage', {})
        old_image = record['dynamodb'].get('OldImage', {})

        if event_name == 'INSERT':
            handle_new_item(new_image)
        elif event_name == 'MODIFY':
            handle_updated_item(old_image, new_image)
        elif event_name == 'REMOVE':
            handle_deleted_item(old_image)
```

**Stream view types:**

| View Type | Content |
|---|---|
| `KEYS_ONLY` | Only PK and SK |
| `NEW_IMAGE` | Full item after change |
| `OLD_IMAGE` | Full item before change |
| `NEW_AND_OLD_IMAGES` | Both — required for MODIFY diff logic |

---

## Connection Management

### Python — boto3 (Lambda-optimised)

```python
import boto3
from boto3.dynamodb.conditions import Key

# Initialise outside the handler — reused across warm Lambda invocations
dynamodb = boto3.resource(
    'dynamodb',
    region_name='us-east-1',
    config=boto3.session.Config(
        max_pool_connections=10,
        connect_timeout=2,
        read_timeout=5,
        retries={'max_attempts': 3, 'mode': 'adaptive'},
    ),
)
table = dynamodb.Table('AppTable')

def handler(event, context):
    response = table.get_item(Key={'PK': event['pk'], 'SK': event['sk']})
    return response.get('Item')
```

> In Lambda, declare `dynamodb` and `table` at module level (outside `handler`). The execution environment is reused across warm invocations, so the connection pool is shared — no reconnect overhead per request.

### Node.js — AWS SDK v3 (Lambda-optimised)

```javascript
import { DynamoDBClient } from '@aws-sdk/client-dynamodb';
import { DynamoDBDocumentClient, GetCommand, QueryCommand } from '@aws-sdk/lib-dynamodb';

// Module-level singleton — reused across warm Lambda invocations
const client = new DynamoDBClient({
  region: 'us-east-1',
  requestHandler: { requestTimeout: 5000 },
  maxAttempts: 3,
});
const ddb = DynamoDBDocumentClient.from(client, {
  marshallOptions: { removeUndefinedValues: true },
});

export async function handler(event) {
  const result = await ddb.send(new GetCommand({
    TableName: 'AppTable',
    Key: { PK: event.pk, SK: event.sk },
    ConsistentRead: false,
  }));
  return result.Item;
}
```

### Go — AWS SDK v2

```go
import (
    "context"
    "github.com/aws/aws-sdk-go-v2/config"
    "github.com/aws/aws-sdk-go-v2/feature/dynamodb/attributevalue"
    "github.com/aws/aws-sdk-go-v2/service/dynamodb"
    "github.com/aws/aws-sdk-go-v2/service/dynamodb/types"
)

// Package-level client — reused across Lambda invocations
var ddbClient *dynamodb.Client

func init() {
    cfg, _ := config.LoadDefaultConfig(context.Background(), config.WithRegion("us-east-1"))
    ddbClient = dynamodb.NewFromConfig(cfg)
}

func getItem(ctx context.Context, pk, sk string) (map[string]interface{}, error) {
    out, err := ddbClient.GetItem(ctx, &dynamodb.GetItemInput{
        TableName: aws.String("AppTable"),
        Key: map[string]types.AttributeValue{
            "PK": &types.AttributeValueMemberS{Value: pk},
            "SK": &types.AttributeValueMemberS{Value: sk},
        },
    })
    if err != nil {
        return nil, err
    }
    var item map[string]interface{}
    attributevalue.UnmarshalMap(out.Item, &item)
    return item, nil
}
```

---

## Cost Optimisation

| Technique | Saving |
|---|---|
| Use **eventually consistent reads** (default) where stale reads are acceptable | 50% fewer RCUs vs strongly consistent |
| Use **`ProjectionExpression`** to fetch only needed attributes | Reduces item size charged per read |
| Use **on-demand capacity** for unpredictable or spiky traffic; switch to **provisioned + Auto Scaling** for steady-state workloads | Provisioned with Auto Scaling is ~60–70% cheaper at sustained load |
| Set **TTL** on short-lived items (sessions, tokens, temp state) | Expired items are deleted for free — no WCU charged |
| Use **`BatchGetItem`** and **`BatchWriteItem`** to reduce per-request overhead | Up to 100 items per call; fewer HTTP round trips |
| **Compress large attribute values** (gzip → base64) before storing | Reduces item size → fewer RCUs and lower storage cost |
| Choose **`KEYS_ONLY` or `INCLUDE` GSI projections** over `ALL` | Halves GSI storage cost; reduces GSI write WCU |
| Avoid **sparse GSIs** on high-write tables | Only items with the GSI key consume GSI WCUs |

---

## Performance Diagnostics

```python
# Check consumed capacity on a query
response = table.query(
    KeyConditionExpression=Key('PK').eq('USER#u123'),
    ReturnConsumedCapacity='TOTAL',
)
print(response['ConsumedCapacity'])  # {'TableName': ..., 'CapacityUnits': 1.5}

# Detect throttling — check CloudWatch metrics:
# ConsumedReadCapacityUnits, ConsumedWriteCapacityUnits
# ThrottledRequests, SystemErrors
```

```bash
# AWS CLI — describe table throughput and partition count
aws dynamodb describe-table --table-name AppTable \
  --query 'Table.{RCU:ProvisionedThroughput.ReadCapacityUnits,WCU:ProvisionedThroughput.WriteCapacityUnits,ItemCount:ItemCount,SizeBytes:TableSizeBytes}'

# List GSIs and their throughput
aws dynamodb describe-table --table-name AppTable \
  --query 'Table.GlobalSecondaryIndexes[*].{Name:IndexName,RCU:ProvisionedThroughput.ReadCapacityUnits,WCU:ProvisionedThroughput.WriteCapacityUnits}'
```

---

## Anti-Patterns

| Anti-Pattern | Problem | Fix |
|---|---|---|
| `Scan` in production hot paths | Reads every item; O(n) RCU cost; throttles at scale | Model access patterns as `Query` on PK/SK or GSI |
| Low-cardinality partition key | All traffic hits 1–2 partitions; hard throttling at 3,000 RCU / 1,000 WCU | Choose high-cardinality keys; add a write-sharding suffix for unavoidable hot keys |
| One table per entity type (relational mindset) | Multiple round trips for related data; high Lambda latency | Adopt single-table design; co-locate related entities by PK |
| `FilterExpression` as a substitute for key design | Reads and charges for all items in the partition before filtering | Move filter criteria into the SK or a GSI key |
| GSI with `ALL` projection | Double storage cost; GSI WCU charged on every base-table write | Use `KEYS_ONLY` or `INCLUDE` with only the attributes needed |
| No TTL on ephemeral items | Table grows unboundedly; higher storage cost | Set `ttl` attribute (epoch seconds) and enable TTL on the table |
| Storing floats as IEEE 754 Number | Floating-point precision loss for monetary values | Store money as integer cents (`Decimal` in Python, `BigInt` in JS) |
| Large items (> 100 KB) | Single item limited to 400 KB; slow reads; high RCU cost | Extract large blobs to S3; store only the S3 key in DynamoDB |
| Transactions for every write | 2× RCU/WCU cost; lower throughput | Use condition expressions for single-item atomicity |
| Ignoring `LastEvaluatedKey` | Silent truncation of results at 1 MB page limit | Always paginate until `LastEvaluatedKey` is absent |

---

## Examples

**User profile with order history:**
Use composite key `PK=USER#<id>` with `SK=USER#<id>` for the profile item and `SK=ORDER#<ISO-date>#<orderId>` for orders. Fetch the profile with `GetItem`; fetch recent orders with `Query(PK=USER#<id>, SK begins_with ORDER#, ScanIndexForward=False, Limit=20)`.

**Unique email constraint:**
Create a separate item `PK=EMAIL#alice@example.com, SK=EMAIL#alice@example.com` with a condition expression `attribute_not_exists(PK)`. If the email is already taken, the write fails with `ConditionalCheckFailedException`.

**Session store with auto-expiry:**
Store `PK=SESSION#<token>` items with a `ttl` attribute set to `int(time.time()) + 86400`. Enable TTL on the `ttl` attribute in the table settings. DynamoDB deletes expired sessions automatically at no WCU cost.

**Fan-out notifications via Streams:**
Enable Streams with `NEW_IMAGE` view on the orders table. Attach a Lambda function that triggers on INSERT events and publishes to SNS or SQS for downstream notification services.

**Leaderboard / Top-N:**
Store scores as `PK=LEADERBOARD#game1, SK=SCORE#<zero-padded-score>#<userId>`. Query with `ScanIndexForward=False, Limit=10` to get the top 10 without a Scan.

---

## Quick Reference

| Pattern | When to Use |
|---|---|
| Composite `PK + SK` | Almost always — enables range queries and hierarchical data |
| Single-table design | Multiple entity types with relational access patterns |
| GSI with `KEYS_ONLY` projection | Reverse lookups and alternate access patterns; minimise cost |
| Condition expression `attribute_not_exists` | True insert-once semantics (unique constraint) |
| Optimistic locking with `version` attribute | Concurrent updates where last-write-wins is unacceptable |
| `UpdateItem ADD` | Atomic counter increments without transactions |
| TTL attribute | Sessions, tokens, cache entries, rate-limit windows |
| `BatchWriteItem` | Bulk loads and migrations — up to 25 puts/deletes per call |
| On-demand capacity | Unpredictable or spiky traffic with unknown baseline |
| Provisioned + Auto Scaling | Steady-state throughput — significantly cheaper than on-demand |
| DynamoDB Streams + Lambda | Event-driven side effects: search indexing, cache invalidation, audit logs |

---

## Related

- Skill: `database-migrations` — schema evolution and migration strategies
- Skill: `redis-patterns` — Redis as a caching layer in front of DynamoDB for hot reads
- Skill: `mongodb-patterns` — document database alternative for flexible schema workloads
