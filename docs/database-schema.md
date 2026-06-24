# Database Schema Design

## PostgreSQL Schema

### 1. Documents Table

Stores metadata about uploaded documents.

```sql
CREATE TABLE documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename TEXT NOT NULL,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'markdown', 'text', 'code', 'docx', 'other')),
    file_size_bytes INTEGER,
    content_hash TEXT UNIQUE,              -- SHA-256 for deduplication
    storage_path TEXT NOT NULL,            -- local path or S3 key
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'soft_deleted')),
    error_message TEXT,                    -- populated if status = 'failed'
    metadata JSONB DEFAULT '{}',           -- flexible: author, tags, source, language
    total_chunks INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE    -- NULL = active, set = soft deleted
);
```

**Indexes:**
```sql
CREATE INDEX idx_documents_status ON documents(status) WHERE deleted_at IS NULL;
CREATE INDEX idx_documents_file_type ON documents(file_type) WHERE deleted_at IS NULL;
CREATE INDEX idx_documents_metadata ON documents USING GIN(metadata);
CREATE INDEX idx_documents_created_at ON documents(created_at DESC);
```

**Purpose:** Central document registry with deduplication, status tracking, and flexible metadata.

---

### 2. Chunks Table

Stores text segments extracted from documents.

```sql
CREATE TABLE chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,          -- 0-based position in document
    content TEXT NOT NULL,                 -- the actual text chunk
    char_count INTEGER,
    token_count INTEGER,                   -- approximate token count
    metadata JSONB DEFAULT '{}',           -- page number, heading, code language
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(document_id, chunk_index)
);
```

**Indexes:**
```sql
CREATE INDEX idx_chunks_document ON chunks(document_id);
```

**Purpose:** Stores chunk content for retrieval display and source attribution.

---

### 3. Query Logs Table

Tracks all search queries for analytics and debugging.

```sql
CREATE TABLE query_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_text TEXT NOT NULL,
    filters JSONB DEFAULT '{}',            -- metadata filters applied
    top_k INTEGER DEFAULT 10,
    results_count INTEGER,
    response_time_ms INTEGER,              -- total time for query + retrieval
    user_id TEXT,                          -- which developer made the query
    session_id TEXT,
    llm_model TEXT,                        -- which LLM was used for generation
    llm_response_time_ms INTEGER,
    total_tokens_used INTEGER,
    was_successful BOOLEAN DEFAULT TRUE,
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

**Indexes:**
```sql
CREATE INDEX idx_query_logs_user ON query_logs(user_id, created_at DESC);
CREATE INDEX idx_query_logs_created ON query_logs(created_at DESC);
```

**Purpose:** Analytics, debugging, usage tracking, cost monitoring.

---

## Qdrant Collection Schema

**Collection Name:** `document_chunks`

**Vector Configuration:**
- Vector size: 384 (all-MiniLM-L6-v2)
- Distance: Cosine
- Index: HNSW (Hierarchical Navigable Small World)

**Payload Schema:**
```json
{
  "chunk_id": "uuid",
  "document_id": "uuid",
  "content": "chunk text preview (first 1000 chars)",
  "chunk_index": 0,
  "chunk_strategy": "recursive|markdown_header|code_function|paragraph",
  "filename": "document name",
  "file_type": "pdf|markdown|text|code|docx",
  "language": "python|javascript|...",
  "header": "section header (for markdown)",
  "function_start": "function signature (for code)"
}
```

**Why Qdrant for vectors:**
- HNSW indexing for fast approximate nearest neighbor search
- Built-in metadata filtering (no need for pre-filtering in PostgreSQL)
- Efficient vector storage and retrieval
- Supports batch operations for bulk uploads

---

## Entity Relationship Diagram

```
┌─────────────────┐         ┌─────────────────┐         ┌─────────────────┐
│   documents     │         │     chunks      │         │  query_logs     │
├─────────────────┤         ├─────────────────┤         ├─────────────────┤
│ PK id: UUID     │◄───────│ FK document_id  │         │ PK id: UUID     │
│ filename: TEXT  │    1:N │ chunk_index: INT│         │ query_text: TEXT│
│ file_type: TEXT │         │ content: TEXT   │         │ filters: JSONB  │
│ content_hash: TX│         │ char_count: INT │         │ top_k: INT      │
│ storage_path: TX│         │ token_count: INT│         │ results_count: I│
│ status: TEXT    │         │ metadata: JSONB │         │ response_time_ms│
│ error_message: TX         │ created_at: TZ  │         │ user_id: TEXT   │
│ metadata: JSONB │         └─────────────────┘         │ llm_model: TEXT │
│ total_chunks: INT                                   │ total_tokens: INT│
│ created_at: TZ                                       │ was_successful: B│
│ updated_at: TZ                                       │ error_message: TX│
│ deleted_at: TZ                                       │ created_at: TZ  │
└─────────────────┘                                    └─────────────────┘
         │
         │ (referenced by)
         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         Qdrant (external)                              │
│  Collection: document_chunks                                            │
│  - Vector: 384-dim float (Cosine distance)                              │
│  - Payload: chunk_id, document_id, content, metadata                   │
│  - Index: HNSW (m=16, ef_construction=64)                              │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Indexing Strategy

### PostgreSQL Indexes

| Index | Table | Columns | Purpose |
|-------|-------|---------|---------|
| `idx_documents_status` | documents | status (partial) | Fast filtering by status |
| `idx_documents_file_type` | documents | file_type (partial) | Filter by file type |
| `idx_documents_metadata` | documents | metadata (GIN) | JSON metadata search |
| `idx_documents_created_at` | documents | created_at DESC | Sort by date |
| `idx_chunks_document` | chunks | document_id | Retrieve chunks by document |
| `idx_query_logs_user` | query_logs | user_id, created_at DESC | User query history |
| `idx_query_logs_created` | query_logs | created_at DESC | Recent queries |

### Qdrant Indexing

- **HNSW** (Hierarchical Navigable Small World) for approximate nearest neighbor search
- **Payload indexes** on `document_id`, `file_type`, `chunk_index` for metadata filtering
- Parameters: `m=16`, `ef_construction=64` (balance between speed and accuracy)

---

## Partitioning Strategy

### Current Scale (100 developers)

No partitioning needed at this scale. Single PostgreSQL instance handles:
- ~10,000 documents
- ~100,000 chunks
- ~1,000,000 query logs/year

### Future Scale Considerations

**Documents table:**
- Partition by `created_at` (monthly) when > 100K documents
- Or partition by `file_type` for type-specific queries

**Query logs table:**
- Partition by `created_at` (monthly) when > 1M records
- Archive old partitions to cold storage

**Chunks table:**
- Partition by `document_id` hash for even distribution
- Or use table inheritance by file type

---

## Metadata Modeling

### Document Metadata (JSONB)

```json
{
  "author": "John Doe",
  "tags": ["api", "authentication", "jwt"],
  "source": "github",
  "repository": "company/auth-service",
  "branch": "main",
  "language": "python",
  "version": "2.1.0"
}
```

### Chunk Metadata (JSONB)

```json
{
  "page_number": 3,
  "heading": "Authentication Flow",
  "code_language": "python",
  "function_name": "authenticate_user",
  "line_start": 45,
  "line_end": 67
}
```

**Why JSONB:**
- Flexible schema for varying metadata across file types
- GIN indexes for fast key/value lookups
- PostgreSQL native support with ACID guarantees
- No schema migrations needed for new metadata fields

---

## Query Patterns

### 1. Get Document with Chunks
```sql
SELECT d.*, c.id as chunk_id, c.content, c.chunk_index
FROM documents d
LEFT JOIN chunks c ON d.id = c.document_id
WHERE d.id = $1 AND d.deleted_at IS NULL
ORDER BY c.chunk_index;
```

### 2. List Active Documents
```sql
SELECT * FROM documents
WHERE deleted_at IS NULL
  AND ($1::text IS NULL OR file_type = $1)
  AND ($2::text IS NULL OR status = $2)
ORDER BY created_at DESC
LIMIT $3 OFFSET $4;
```

### 3. Search by Metadata
```sql
SELECT * FROM documents
WHERE deleted_at IS NULL
  AND metadata @> '{"language": "python"}'
ORDER BY created_at DESC;
```

### 4. Query Analytics
```sql
SELECT 
  DATE_TRUNC('day', created_at) as day,
  COUNT(*) as query_count,
  AVG(response_time_ms) as avg_response_time,
  SUM(total_tokens_used) as total_tokens
FROM query_logs
WHERE created_at > NOW() - INTERVAL '30 days'
GROUP BY day
ORDER BY day DESC;
```

---

## Caching Strategy

### Redis Cache Layers

1. **Query Result Cache**
   - Key: `rag:query:<hash>`
   - TTL: 5 minutes
   - Stores: Full query response (sources + answer)
   - Invalidation: On document upload/delete

2. **Embedding Cache**
   - Key: `rag:embed:<text_hash>`
   - TTL: 1 hour
   - Stores: Pre-computed embeddings for common queries
   - Benefit: Avoids recomputing embeddings for repeated queries

3. **Document Status Cache**
   - Key: `rag:doc:<id>:status`
   - TTL: 1 minute
   - Stores: Document status for polling
   - Benefit: Reduces DB load from status checks

### Cache Invalidation

- **Upload**: Invalidate query caches that might match new document
- **Delete**: Invalidate all caches related to deleted document
- **TTL**: Automatic expiration for stale data

---

## Scaling Strategy

### Read Scaling
- PostgreSQL read replicas for query logs and document listing
- Redis Cluster for cache scaling
- Qdrant distributed mode for vector search scaling

### Write Scaling
- Celery worker horizontal scaling (add more workers)
- Batch embedding generation (process multiple chunks together)
- Async document processing (non-blocking uploads)

### Storage Scaling
- S3-compatible storage for file uploads (replace local filesystem)
- PostgreSQL table partitioning for large datasets
- Qdrant sharding for distributed vector storage
