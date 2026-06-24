# Scaling Strategy

## Current Scale

- **Users:** ~100 internal developers
- **Documents:** ~10,000 estimated
- **Chunks:** ~100,000 estimated (10 chunks/doc avg)
- **Queries:** ~1,000/day estimated
- **Infrastructure:** Single Docker Compose deployment

## Scaling Dimensions

### 1. Horizontal Scaling (Add More Instances)

```
┌─────────────────────────────────────────────────────────────┐
│                      Load Balancer                           │
│                      (Nginx/HAProxy)                        │
└──────────────┬──────────────────────────────┬───────────────┘
               │                              │
        ┌──────┴──────┐                ┌──────┴──────┐
        │  FastAPI 1  │                │  FastAPI 2  │
        │  (API)      │                │  (API)      │
        └──────┬──────┘                └──────┬──────┘
               │                              │
               └──────────────┬───────────────┘
                              │
                    ┌─────────┴─────────┐
                    │   PostgreSQL      │
                    │   (Primary)       │
                    └─────────┬─────────┘
                              │
                    ┌─────────┴─────────┐
                    │  PostgreSQL       │
                    │  (Read Replica)   │
                    └───────────────────┘

        ┌─────────────────────────────────────────┐
        │           Celery Workers               │
        │  ┌────────┐ ┌────────┐ ┌────────┐    │
        │  │Worker 1│ │Worker 2│ │Worker 3│    │
        │  └────────┘ └────────┘ └────────┘    │
        └─────────────────────────────────────────┘
```

**Actions:**
- Run multiple FastAPI instances behind a load balancer
- Add Celery workers for parallel document processing
- Use PostgreSQL read replicas for query-heavy operations

---

### 2. Database Scaling

#### Read Replicas
- Route read queries (document listing, status checks) to replicas
- Keep writes (uploads, status updates) on primary
- Automatic failover with PostgreSQL streaming replication

#### Connection Pooling
- Use PgBouncer for connection pooling
- Reduce connection overhead from 100+ concurrent developers
- Pool size: 100 connections, max 200 with overflow

#### Partitioning (When Needed)
- **Documents:** Partition by `created_at` (monthly) when > 100K records
- **Query logs:** Partition by `created_at` (monthly) when > 1M records
- **Chunks:** Partition by `document_id` hash for even distribution

#### Archiving
- Move old query logs (> 1 year) to cold storage (S3/Parquet)
- Keep recent data in PostgreSQL for fast queries
- Archive job runs monthly via Celery beat

---

### 3. Vector Search Scaling (Qdrant)

#### Vertical Scaling
- Increase Qdrant memory for larger HNSW indexes
- Use SSD for faster vector storage
- Current: ~100K vectors = ~150MB RAM

#### Horizontal Scaling (Qdrant Cluster)
```
┌─────────────────────────────────────────────┐
│              Qdrant Cluster                │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐ │
│  │  Node 1  │  │  Node 2  │  │  Node 3  │ │
│  │ Shard A  │  │ Shard B  │  │ Shard C  │ │
│  │ (Replica)│  │ (Primary)│  │ (Replica)│ │
│  └──────────┘  └──────────┘  └──────────┘ │
└─────────────────────────────────────────────┘
```

- Shard collections across multiple nodes
- Replicate shards for high availability
- Automatic failover and rebalancing

**When to cluster:**
- > 10M vectors (current: ~100K)
- > 1000 QPS on vector search (current: ~10)
- Need 99.99% availability (current: 99.9%)

---

### 4. Caching Scaling

#### Redis Cluster
```
┌─────────────────────────────────────────────┐
│              Redis Cluster                 │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐ │
│  │ Master 1 │  │ Master 2 │  │ Master 3 │ │
│  │ Replica  │  │ Replica  │  │ Replica  │ │
│  └──────────┘  └──────────┘  └──────────┘ │
└─────────────────────────────────────────────┘
```

- Distribute cache across multiple Redis nodes
- Automatic sharding by key hash
- Replicas for read scaling and failover

#### Cache Warming
- Pre-compute embeddings for common queries
- Warm cache on startup with popular queries
- Background task to refresh expiring cache entries

---

### 5. Async Processing Scaling

#### Celery Worker Scaling
- Start with 2 workers, scale to 10+ as needed
- Use auto-scaling based on queue length
- Separate queues for different priorities:
  - `high`: User-facing operations
  - `normal`: Document processing
  - `low`: Analytics, cleanup

```python
# Celery routing
celery_app.conf.task_routes = {
    'app.tasks.documents.process_document_task': {'queue': 'normal'},
    'app.tasks.analytics.*': {'queue': 'low'},
}
```

#### Batch Processing
- Process multiple documents in a single batch
- Batch embedding generation (32 chunks at once)
- Bulk insert into PostgreSQL and Qdrant

---

### 6. Storage Scaling

#### File Storage (S3)
- Replace local filesystem with S3-compatible storage
- Benefits: Unlimited scale, durability, CDN integration
- Path: `s3://rag-documents/{hash}/{filename}`

#### Backup Strategy
- PostgreSQL: Daily snapshots + WAL archiving
- Qdrant: Regular snapshots to S3
- Files: S3 versioning and cross-region replication

---

## Scaling Triggers

| Metric | Current | Scale Trigger | Action |
|--------|---------|---------------|--------|
| API latency (p95) | < 100ms | > 500ms | Add FastAPI instances |
| Document processing time | < 30s | > 2min | Add Celery workers |
| PostgreSQL CPU | < 20% | > 70% | Add read replicas |
| Qdrant memory | < 500MB | > 4GB | Add Qdrant nodes |
| Redis memory | < 100MB | > 1GB | Add Redis cluster nodes |
| Storage usage | < 10GB | > 100GB | Migrate to S3 |
| Concurrent users | 100 | > 500 | Add API instances + connection pooling |
| Query logs | < 1M/year | > 10M/year | Partition + archive |

---

## Cost Optimization

### Current Costs (Estimated)

| Component | Instance | Monthly Cost |
|-----------|----------|-------------|
| FastAPI | 1x t3.medium | $30 |
| PostgreSQL | 1x db.t3.medium | $60 |
| Qdrant | 1x t3.medium | $30 |
| Redis | 1x cache.t3.micro | $15 |
| Celery Workers | 1x t3.medium | $30 |
| **Total** | | **~$165/month** |

### Scaled Costs (10x users)

| Component | Instances | Monthly Cost |
|-----------|-----------|-------------|
| FastAPI | 3x t3.medium | $90 |
| PostgreSQL | 1x primary + 2x replica | $180 |
| Qdrant | 3x cluster | $90 |
| Redis | 3x cluster | $45 |
| Celery Workers | 5x t3.medium | $150 |
| Load Balancer | 1x ALB | $25 |
| **Total** | | **~$580/month** |

---

## Disaster Recovery

### RPO/RTO Targets
- **RPO (Recovery Point Objective):** 1 hour (daily backups + WAL)
- **RTO (Recovery Time Objective):** 30 minutes (automated failover)

### Backup Strategy
1. **PostgreSQL:**
   - Continuous WAL archiving to S3
   - Daily pg_dump to S3
   - Point-in-time recovery capability

2. **Qdrant:**
   - Hourly snapshots to S3
   - Full collection backup daily

3. **Redis:**
   - AOF persistence enabled
   - RDB snapshots every hour

### Failover Procedure
1. Detect failure via health checks
2. Promote read replica to primary (PostgreSQL)
3. Redirect traffic to healthy Qdrant nodes
4. Restart failed services from last snapshot
5. Notify on-call engineer

---

## Monitoring & Alerting

### Key Metrics
- API latency (p50, p95, p99)
- Error rate (4xx, 5xx)
- Document processing queue depth
- Database connection pool utilization
- Qdrant search latency
- Redis cache hit rate
- LLM API latency and cost

### Alert Thresholds
- API p95 latency > 1s for 5 minutes
- Error rate > 1% for 2 minutes
- Queue depth > 100 for 10 minutes
- Database connections > 80% of pool
- Qdrant search latency > 500ms
- Cache hit rate < 50%

### Tools
- Prometheus + Grafana for metrics
- PagerDuty/Opsgenie for alerts
- Structured logging (JSON) for traceability
