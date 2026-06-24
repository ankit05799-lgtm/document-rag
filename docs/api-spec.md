# API Design & Specification

## Base URL

```
http://localhost:8000
```

## OpenAPI Documentation

Auto-generated at: `http://localhost:8000/docs`

## Authentication

Currently uses API key header (configurable):
```
X-API-Key: your-api-key
```

## Endpoints

### 1. Upload Document

Upload a document for async processing.

```http
POST /documents
Content-Type: multipart/form-data
```

**Request Parameters:**
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| file | file | Yes | Document file (PDF, markdown, text, code, DOCX) |
| file_type | string | No | Override auto-detected file type |
| metadata | JSON string | No | Document metadata (see below) |

**Metadata Fields (all optional):**
| Field | Type | Description | Example |
|-------|------|-------------|---------|
| uploaded_by | string | User ID or email | `john.doe@company.com` |
| department | string | Team/department | `engineering`, `product` |
| project | string | Project name | `Internal AI Platform` |
| tags | list | Tags for filtering | `["api", "docs", "v2"]` |
| description | string | Document description | `API documentation for RAG` |
| language | string | Content language | `en`, `python` |
| visibility | string | Access level | `private`, `team`, `public` |
| repo_url | string | Source repo (code) | `https://github.com/...` |
| branch | string | Git branch | `main`, `feature/...` |
| doc_version | string | Document version | `2.1.0`, `v1` |
| last_reviewed | string | Last review date | `2024-01-15` |
| custom | object | Additional fields | `{ "key": "value" }` |

**Example Request:**
```bash
curl -X POST "http://localhost:8000/documents" \
  -F "file=@api-guide.pdf" \
  -F 'metadata={"uploaded_by":"john.doe@company.com","department":"engineering","project":"Internal AI Platform","tags":["api","docs","v2"],"description":"API documentation for the RAG system","language":"en","visibility":"team"}'
```

**Response (202 Accepted):**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "api-guide.pdf",
  "file_type": "pdf",
  "status": "pending",
  "message": "Document uploaded successfully. Processing in background."
}
```

**Error Responses:**
- `400` - Unsupported file type, file too large, or invalid metadata JSON
- `409` - Duplicate document (same content hash)

**Supported File Types:**
- `pdf` - PDF documents (.pdf)
- `markdown` - Markdown files (.md, .markdown)
- `text` - Plain text files (.txt)
- `code` - Code files (.py, .js, .ts, .java, .go, .rs, .cpp, .c, .rb, .php, .swift, .kt, .scala, .r, .sql, .sh, .bash, .zsh, .ps1, .json, .yaml, .yml, .xml, .html, .css, .scss, .less)
- `docx` - Word documents (.docx, .doc)

---

### 2. Query Documents

Query documents using natural language with semantic search.

```http
POST /query
Content-Type: application/json
```

**Request:**
```json
{
  "query": "How do we handle authentication in the API?",
  "top_k": 5,
  "filters": {
    "file_type": "code",
    "language": "python"
  },
  "document_id": null,
  "generate_answer": true,
  "user_id": "dev-123"
}
```

**Parameters:**
| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| query | string | Yes | - | Natural language query (1-2000 chars) |
| top_k | integer | No | 5 | Number of chunks to retrieve (1-50) |
| filters | object | No | null | Metadata filters for Qdrant search |
| document_id | UUID | No | null | Restrict to specific document |
| generate_answer | boolean | No | true | Generate LLM answer from retrieved chunks |
| user_id | string | No | null | User identifier for logging |

**Filter Operators:**
- Exact match: `"file_type": "code"`
- Match any: `"language": ["python", "javascript"]`
- Range: `"chunk_index": {"gte": 0, "lte": 10}`

**Response (200 OK):**
```json
{
  "query": "How do we handle authentication in the API?",
  "answer": "Based on the codebase, authentication is handled via JWT tokens...",
  "sources": [
    {
      "chunk_id": "550e8400-e29b-41d4-a716-446655440001",
      "document_id": "550e8400-e29b-41d4-a716-446655440000",
      "content": "def authenticate_user(token: str) -> User:...",
      "score": 0.89,
      "metadata": {
        "chunk_index": 3,
        "chunk_strategy": "code_function",
        "function_start": "def authenticate_user"
      },
      "document_name": "auth.py"
    }
  ],
  "total_results": 5,
  "response_time_ms": 1450,
  "user_id": "dev-123"
}
```

**Error Responses:**
- `400` - Invalid query parameters
- `500` - LLM generation failed (still returns sources)

---

### 3. Delete Document

Delete a document (soft or hard delete).

```http
DELETE /documents/{id}?hard=false
```

**Parameters:**
| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| id | UUID | Yes | - | Document ID |
| hard | boolean | No | false | Perform permanent deletion |

**Soft Delete Response (200 OK):**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "deleted": true,
  "deletion_type": "soft",
  "message": "Document soft deleted. Removed from search but data preserved. Use hard=true to permanently delete."
}
```

**Hard Delete Response (200 OK):**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "deleted": true,
  "deletion_type": "hard",
  "message": "Document permanently deleted. All data removed."
}
```

**Error Responses:**
- `404` - Document not found
- `400` - Already soft-deleted (use hard=true)

---

### 4. Get Document Status

Check the processing status of a document.

```http
GET /documents/{id}
```

**Response (200 OK):**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "api-design.md",
  "file_type": "markdown",
  "status": "completed",
  "total_chunks": 12,
  "error_message": null,
  "created_at": "2024-01-15T10:30:00Z",
  "updated_at": "2024-01-15T10:31:45Z"
}
```

**Status Values:**
- `pending` - Upload received, waiting for processing
- `processing` - Currently being extracted, chunked, embedded
- `completed` - Successfully processed and searchable
- `failed` - Processing failed (see error_message)
- `soft_deleted` - Marked as deleted, not searchable

---

### 5. List Documents

List all active documents with optional filtering.

```http
GET /documents?limit=20&offset=0&file_type=code&status=completed&metadata_filter={"department":"engineering"}
```

**Parameters:**
| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| limit | integer | No | 20 | Page size (1-100) |
| offset | integer | No | 0 | Pagination offset |
| file_type | string | No | null | Filter by file type (pdf, markdown, text, code, docx) |
| status | string | No | null | Filter by status (pending, processing, completed, failed) |
| metadata_filter | JSON string | No | null | Filter by metadata fields |

**Metadata Filter Examples:**
- `{"department": "engineering"}` - Filter by department
- `{"project": "Internal AI Platform"}` - Filter by project
- `{"visibility": "team"}` - Filter by visibility

**Response (200 OK):**
```json
{
  "items": [
    {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "filename": "auth.py",
      "file_type": "code",
      "status": "completed",
      "file_size_bytes": 4500,
      "total_chunks": 8,
      "metadata": {
        "language": "python",
        "author": "John",
        "department": "engineering",
        "tags": ["api", "auth"]
      },
      "created_at": "2024-01-15T10:30:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

---

### 6. Health Check

Check system health.

```http
GET /health
```

**Response (200 OK):**
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "components": {
    "postgresql": "healthy",
    "qdrant": "healthy",
    "redis": "healthy"
  }
}
```

**Degraded Response (200 OK):**
```json
{
  "status": "degraded",
  "version": "1.0.0",
  "components": {
    "postgresql": "healthy",
    "qdrant": "unhealthy: connection refused",
    "redis": "healthy"
  }
}
```

---

## Error Response Format

All errors follow this format:

```json
{
  "detail": "Error message describing what went wrong"
}
```

Common HTTP status codes:
- `200` - Success
- `202` - Accepted (async processing)
- `400` - Bad Request (validation error)
- `404` - Not Found
- `409` - Conflict (duplicate)
- `429` - Rate Limit Exceeded
- `500` - Internal Server Error

---

## Rate Limiting

- Default: 60 requests per minute per IP
- Configurable via `RATE_LIMIT_PER_MINUTE` environment variable
- Returns `429` when exceeded

## Pagination

List endpoints use offset-based pagination:
- `limit`: Items per page (default 20, max 100)
- `offset`: Skip this many items
- Response includes `total` for total count

## Metadata Filtering

Query filters support various operators:

```json
{
  "file_type": "code",           // Exact match
  "language": ["python", "js"],   // Match any value
  "chunk_index": {"gte": 0, "lte": 10}  // Range
}
```

Document list metadata_filter supports exact match on metadata fields:
```json
{
  "department": "engineering",
  "project": "Internal AI Platform"
}
```
