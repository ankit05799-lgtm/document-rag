# RAG System Design Assignment

## Quick Start (How to Start the Project)

### Step 1: Start Infrastructure Services

Make sure you have Docker installed. Then, start PostgreSQL, Qdrant, and Redis:

```powershell
docker-compose up -d
```

### Step 2: Install Python Dependencies

Create a virtual environment (optional but recommended) and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements-local.txt
```

### Step 3: Initialize the Database (Optional)

You can run the check_db script to ensure the database and Qdrant collections are initialized:

```powershell
python check_db.py
```

### Step 4: Start FastAPI Application

Run the uvicorn server on localhost:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

The API will be available at:
- Swagger UI (API Docs): http://localhost:8001/docs
- API Root: http://localhost:8001
- Health: http://localhost:8001/health

---

## Internal AI Knowledge Platform

A production-ready RAG (Retrieval-Augmented Generation) backend platform built with FastAPI, PostgreSQL, Qdrant, Redis, and Celery.

## Architecture

### Hybrid Deployment Model

- **Infrastructure services** (PostgreSQL, Qdrant, Redis) run in Docker
- **FastAPI + Celery** run directly on Windows (avoiding heavy PyTorch Docker builds)

```
┌─────────────┐     ┌─────────────┐     ┌─────────────────────────────┐
│   Client    │────▶│  FastAPI    │────▶│   PostgreSQL                 │
│  (100 devs) │◀────│   :8001     │◀────│   :5432                      │
└─────────────┘     └──────┬──────┘     │  • documents                 │
                           │            │  • chunks                    │
                           │            │  • query_logs                │
                           │            └─────────────────────────────┘
                           │
                           │            ┌─────────────────────────────┐
                           ├───────────▶│   Qdrant                    │
                           │            │   :6333                      │
                           │            │  • embeddings (vectors)      │
                           │            │  • similarity search (HNSW)  │
                           │            │  • metadata filtering        │
                           │            └─────────────────────────────┘
                           │
                           ▼
                    ┌─────────────┐
                    │    Redis    │
                    │  :6379      │
                    │  • Celery   │
                    │    broker   │
                    │  • Cache    │
                    └─────────────┘
                           │
                           ▼
                    ┌─────────────┐
                    │   Celery    │
                    │   Worker    │
                    │  (async     │
                    │   pipeline) │
                    └─────────────┘
```

## Tech Stack

| Component | Technology |
|-----------|-----------|
| API Framework | FastAPI |
| Database | PostgreSQL (documents, chunks, query logs) |
| Vector DB | Qdrant (embeddings, similarity search) |
| Task Queue | Celery + Redis |
| Cache | Redis |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) |
| LLM Gateway | Abstracted (OpenAI/Anthropic/local/mock) |
| Container | Docker + Docker Compose |

## Project Structure

```
.
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app entry
│   ├── config.py            # Settings & env vars
│   ├── celery_app.py        # Celery configuration
│   ├── db/
│   │   ├── connection.py    # Async SQLAlchemy engine
│   │   ├── models.py        # SQLAlchemy models
│   │   └── repositories.py  # Data access layer
│   ├── api/
│   │   ├── __init__.py
│   │   ├── documents.py     # Upload, Delete endpoints
│   │   ├── query.py         # Query endpoint
│   │   └── health.py        # Health check endpoint
│   ├── processing/
│   │   ├── extractors.py    # PDF, MD, text, code extraction
│   │   ├── chunkers.py      # Text chunking strategies
│   │   ├── embedders.py     # Embedding generation
│   │   └── vector_store.py  # Qdrant vector operations
│   ├── tasks/
│   │   └── documents.py     # Celery async tasks
│   ├── llm/
│   │   └── gateway.py       # LLM Gateway abstraction
│   └── cache/
│       └── redis_cache.py   # Query result caching
├── docs/                    # Architecture, API spec, scaling
├── docker-compose.yml       # Infrastructure services
├── requirements.txt         # Docker dependencies
├── requirements-local.txt   # Local development dependencies
├── .env                     # Environment variables
└── README.md
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/documents` | Upload document (async) |
| POST | `/query` | Natural language query |
| DELETE | `/documents/{id}` | Delete document (soft/hard) |
| GET | `/documents/{id}` | Get document status |
| GET | `/documents` | List documents |
| GET | `/health` | Health check |

## Testing the API

### Upload a document:
```powershell
curl -X POST "http://localhost:8000/documents" `
  -H "Content-Type: multipart/form-data" `
  -F "file=@sample.txt" `
  -F "file_type=text"
```

### Query documents:
```powershell
curl -X POST "http://localhost:8000/query" `
  -H "Content-Type: application/json" `
  -d '{"query": "What is this about?", "top_k": 5}'
```

## Environment Variables

Create a `.env` file:

```env
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/ragdb
QDRANT_URL=http://localhost:6333
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
LLM_PROVIDER=mock
```

## Troubleshooting

### Model loading is slow
- The first query will load the sentence-transformers model (~30 seconds)
- Subsequent queries are fast
- Model is cached in `~/.cache/huggingface`

### Database connection errors
- Ensure PostgreSQL container is running: `docker ps`
- Check logs: `docker logs task-project-db-1`

### Qdrant connection errors
- Ensure Qdrant container is running
- Check Qdrant is accessible: `curl http://localhost:6333`

 
## License

MIT
