# System Architecture

## Internal AI Knowledge Platform

### Overview

A production-ready RAG (Retrieval-Augmented Generation) system that enables ~100 internal developers to:
- Upload documents (PDF, Markdown, Text, Code, DOCX)
- Query documents using natural language
- Perform semantic search over uploaded knowledge
- Access LLMs through a centralized AI Gateway

### Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              Docker Network                                    │
│                                                                              │
│  ┌─────────────┐     ┌──────────────────────────────────────────────────┐   │
│  │   Client    │────▶│              FastAPI API Layer                    │   │
│  │  (100 devs) │◀────│              Port: 8000                          │   │
│  └─────────────┘     └──────────────────────────────────────────────────┘   │
│                               │                                              │
│                               │                                              │
│              ┌────────────────┼────────────────┐                              │
│              │                │                │                              │
│              ▼                ▼                ▼                              │
│  ┌─────────────────┐ ┌──────────────┐ ┌─────────────────┐                 │
│  │   PostgreSQL    │ │    Redis     │ │     Qdrant      │                 │
│  │    Port: 5432   │ │  Port: 6379  │ │   Port: 6333    │                 │
│  │                 │ │              │ │                 │                 │
│  │ • documents     │ │ • Celery     │ │ • embeddings    │                 │
│  │ • chunks        │ │   broker     │ │ • similarity    │                 │
│  │ • query_logs    │ │ • Cache      │ │   search (HNSW) │                 │
│  │ • metadata      │ │ • Rate limit │ │ • metadata      │                 │
│  │                 │ │              │ │   filtering     │                 │
│  └─────────────────┘ └──────────────┘ └─────────────────┘                 │
│                                                                              │
│                               │                                              │
│                               ▼                                              │
│                    ┌─────────────────────┐                                  │
│                    │    Celery Worker     │                                  │
│                    │  (Async Pipeline)    │                                  │
│                    │                      │                                  │
│                    │  1. Extract text     │                                  │
│                    │  2. Chunk document   │                                  │
│                    │  3. Generate embeds  │                                  │
│                    │  4. Store in PG      │                                  │
│                    │  5. Store in Qdrant  │                                  │
│                    └─────────────────────┘                                  │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Data Flow

#### Upload Flow (Asynchronous)

```
Client ──▶ POST /documents
              │
              ▼
         ┌─────────┐
         │ Validate│
         │  file   │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Compute │
         │  hash   │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │  Check  │
         │duplicate│
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Save to │
         │ storage │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Create  │
         │  record │
         │   in PG │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Queue   │
         │ Celery  │
         │  task   │
         └────┬────┘
              │
              ▼
         Return 202
         (Accepted)
              │
              ▼
    ┌─────────────────┐
    │  Celery Worker  │
    │   (Background)  │
    │                 │
    │ 1. Extract text │
    │ 2. Chunk        │
    │ 3. Embed        │
    │ 4. Store chunks │
    │    in PG        │
    │ 5. Store embeds │
    │    in Qdrant    │
    │ 6. Update status│
    │    to completed │
    └─────────────────┘
```

#### Query Flow (Synchronous)

```
Client ──▶ POST /query
              │
              ▼
         ┌─────────┐
         │ Embed   │
         │ query   │
         │(local  │
         │ model) │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Qdrant  │
         │ similarity│
         │ search   │
         │ + filters│
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Retrieve│
         │ top-K   │
         │ chunks  │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │  Get    │
         │ doc names│
         │ from PG │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │  LLM    │
         │ Gateway │
         │ Generate│
         │ answer  │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Log query│
         │ in PG   │
         └────┬────┘
              │
              ▼
         Return answer
         + sources
```

#### Delete Flow

```
Client ──▶ DELETE /documents/{id}?hard=false
              │
              ▼
         ┌─────────┐
         │ Delete  │
         │ vectors │
         │ from    │
         │ Qdrant  │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Mark as │
         │ soft    │
         │ deleted │
         │ in PG   │
         └────┬────┘
              │
              ▼
         Return 200


Client ──▶ DELETE /documents/{id}?hard=true
              │
              ▼
         ┌─────────┐
         │ Delete  │
         │ vectors │
         │ from    │
         │ Qdrant  │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Delete  │
         │ chunks  │
         │ (CASCADE)│
         │ from PG │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Delete  │
         │ document│
         │ from PG │
         └────┬────┘
              │
              ▼
         ┌─────────┐
         │ Delete  │
         │ file    │
         │ from    │
         │ storage │
         └────┬────┘
              │
              ▼
         Return 200
```

### Component Responsibilities

| Component | Technology | Responsibility |
|-----------|-----------|---------------|
| **API Layer** | FastAPI | REST endpoints, validation, auth, rate limiting |
| **PostgreSQL** | PostgreSQL 16 | Relational data: documents, chunks, query logs, metadata |
| **Qdrant** | Qdrant | Vector storage, HNSW similarity search, metadata filtering |
| **Redis** | Redis 7 | Celery broker, query result cache, rate limiting |
| **Celery** | Celery + Redis | Async document processing pipeline |
| **Embeddings** | sentence-transformers | Local embedding generation (all-MiniLM-L6-v2) |
| **LLM Gateway** | LiteLLM + Groq | Unified interface to fast inference LLMs via Groq |

### Design Decisions

1. **Qdrant for vectors, PostgreSQL for relations**: Separation of concerns. Qdrant is purpose-built for vector search with HNSW indexing. PostgreSQL provides ACID guarantees for relational data.

2. **Async processing for uploads**: Document processing (extraction, chunking, embedding) can take seconds to minutes. Async processing via Celery keeps the API responsive.

3. **Soft delete default**: Safe deletion that preserves data. Hard delete available for permanent removal. This handles partial failures gracefully — if Qdrant deletion fails, the document is still marked deleted in PG.

4. **Local embeddings**: Using `sentence-transformers` avoids external API dependencies and costs. 384-dimensional embeddings are fast and sufficient for this scale.

5. **LLM Gateway via LiteLLM + Groq**: Uses LiteLLM's unified OpenAI-compatible interface to call Groq's fast inference API. Single model (Llama 3.1 8B Instant) for simplicity and speed. No need to manage multiple provider APIs.

---

## Semantic Search Service (Part 2 Explanations)

### Chunking Strategy
- **Approach**: Recursive character text splitting is used as the primary strategy.
- **Parameters**: Chunk size of 1000 characters with a 200-character overlap.
- **Why**: This ensures that context isn't lost at the boundaries of chunks, which is critical for natural language questions. It provides an optimal balance between giving the LLM enough context and fitting within the context window limits.

### Embedding Lifecycle
1. **Generation**: Embeddings are generated asynchronously by Celery workers using `sentence-transformers/all-MiniLM-L6-v2` during the document upload process.
2. **Storage**: Vectors are inserted into Qdrant in batches alongside their metadata payload.
3. **Retrieval**: At query time, the user's natural language query is synchronously embedded using the same model to perform a vector search.
4. **Deletion**: When a document is deleted (hard or soft), the corresponding embeddings are immediately wiped from Qdrant to ensure they are no longer retrievable.

### Similarity Search Approach
- **Method**: Cosine similarity.
- **Why**: Cosine similarity is the standard and most effective metric for dense text embeddings like `all-MiniLM-L6-v2`, as it measures the angle between vectors (semantic meaning) rather than their magnitude (length of text).
- **Process**: The system first performs the similarity search in Qdrant, filtering by any provided metadata, and returns the top-K highest scoring chunks.

### Vector Database Choice
- **Choice**: Qdrant.
- **Why**: Qdrant was selected because it is written in Rust (highly performant and memory-safe), supports HNSW for lightning-fast approximate nearest neighbor search, and critically, has first-class support for rich JSON payload filtering. This allows us to perform metadata filtering and vector search in a single atomic database operation.

### Ranking / Reranking Strategy
- **Ranking**: Initial ranking is purely based on the Cosine similarity score returned by Qdrant's HNSW index.
- **Dynamic Thresholding**: The system uses a strict confidence threshold (e.g., 0.15) to filter out irrelevant chunks. If no chunks meet the threshold, a broader fallback search is executed.
- **Reranking**: While advanced cross-encoder reranking is omitted for simplicity in this V1, the retrieved chunks are ordered by relevance score before being injected into the LLM context window to optimize attention mechanism weighting.

### Failure Handling
- **Partial Upload Failures**: If the Celery background task fails during extraction, chunking, or embedding, the PostgreSQL document status is marked as `failed` with the error message. Any partially inserted Qdrant vectors for that document are rolled back.
- **Retrieval Failures**: The query endpoint uses graceful fallback mechanisms. If the LLM generation fails due to rate limits or API errors, the system catches the exception and returns a 503 error without crashing the server.
- **Deletion Failures**: Soft deletion is used as the primary safety net. If deleting from Qdrant fails due to a network partition, the PostgreSQL record is still marked `deleted_at = NOW()`. The API filters out soft-deleted documents, ensuring data consistency from the user's perspective while allowing background cleanup jobs to retry the Qdrant deletion later.
