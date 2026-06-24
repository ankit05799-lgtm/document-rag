import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock, AsyncMock
import numpy as np
from uuid import uuid4, UUID
from datetime import datetime

from app.main import create_app
from app.config import get_settings
from app.db.connection import get_db

settings = get_settings()

# ──────────────────────────────────────────────────────────────────────────────
# GLOBAL MOCKS (applied to ALL tests — these are the heavy hitters)
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session", autouse=True)
def mock_embedding_model():
    """
    Mock the sentence-transformers model for the entire test session.
    This prevents downloading/loading the ~100MB model on every test run.
    """
    mock_model = MagicMock()

    def mock_encode(texts, **kwargs):
        """Return deterministic fake embeddings (384-dim vectors)."""
        if isinstance(texts, str):
            return np.array([0.1] * 384, dtype=np.float32)
        batch_size = len(texts) if isinstance(texts, list) else 1
        return np.array([[0.1] * 384 for _ in range(batch_size)], dtype=np.float32)

    mock_model.encode = mock_encode

    with patch("app.processing.embedders.SentenceTransformer", return_value=mock_model):
        with patch("app.processing.embedders._model", mock_model):
            yield mock_model


@pytest.fixture(scope="session", autouse=True)
def mock_qdrant_client():
    """
    Mock Qdrant client for the entire test session.
    Prevents network calls to Qdrant on every startup event.
    """
    mock_client = MagicMock()
    mock_client.get_collections.return_value = MagicMock(collections=[])
    mock_client.create_collection.return_value = None
    mock_client.upsert.return_value = None
    mock_client.query_points.return_value = MagicMock(points=[])
    mock_client.delete.return_value = MagicMock(operation_id=1)
    mock_client.get_collection.return_value = MagicMock(
        config=MagicMock(params=MagicMock(vectors=MagicMock(vectors_config={"size": 384}))),
        points_count=0,
    )
    mock_client.scan_iter.return_value = []

    with patch("app.processing.vector_store.QdrantClient", return_value=mock_client):
        with patch("app.processing.vector_store._qdrant_client", mock_client):
            yield mock_client


@pytest.fixture(scope="session", autouse=True)
def mock_redis_client():
    """
    Mock Redis client for the entire test session.
    Prevents connection attempts to Redis.
    """
    mock_client = MagicMock()
    mock_client.get.return_value = None
    mock_client.setex.return_value = True
    mock_client.delete.return_value = 1
    mock_client.scan_iter.return_value = []
    mock_client.from_url.return_value = mock_client

    with patch("app.cache.redis_cache.redis.from_url", return_value=mock_client):
        with patch("app.cache.redis_cache._redis_client", mock_client):
            yield mock_client


@pytest.fixture(scope="session", autouse=True)
def mock_llm_gateway():
    """
    Mock LLM Gateway for the entire test session.
    Prevents real API calls to Groq/LiteLLM.
    """
    with patch("app.llm.gateway.litellm.acompletion", new_callable=AsyncMock) as mock:
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Test answer"))]
        mock_response.usage = MagicMock(total_tokens=10)
        mock.return_value = mock_response
        yield mock


# ──────────────────────────────────────────────────────────────────────────────
# MOCK DB REPOSITORY FIXTURE
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def mock_db_repositories():
    """
    Mock all DB repositories to avoid any real database connections.
    Uses an in-memory document store that resets between tests for isolation.
    """
    _documents = {}
    _chunks = {}

    def _reset_store():
        """Clear the in-memory store for test isolation."""
        _documents.clear()
        _chunks.clear()

    def _make_document(**kwargs):
        """Create a mock Document object."""
        doc = MagicMock()
        doc.id = kwargs.get("id", uuid4())
        doc.filename = kwargs.get("filename", "test.txt")
        doc.file_type = kwargs.get("file_type", "text")
        doc.file_size_bytes = kwargs.get("file_size_bytes", 100)
        doc.content_hash = kwargs.get("content_hash", "abc123")
        doc.storage_path = kwargs.get("storage_path", "/tmp/test.txt")
        doc.status = kwargs.get("status", "pending")
        doc.total_chunks = kwargs.get("total_chunks", None)
        doc.error_message = kwargs.get("error_message", None)
        doc.doc_metadata = kwargs.get("doc_metadata", {})
        doc.deleted_at = kwargs.get("deleted_at", None)
        doc.created_at = kwargs.get("created_at", datetime.utcnow())
        doc.updated_at = kwargs.get("updated_at", datetime.utcnow())
        return doc

    # Mock DocumentRepository
    async def mock_create(self, **kwargs):
        doc = _make_document(**kwargs)
        _documents[doc.id] = doc
        return doc

    async def mock_get_by_id(self, doc_id):
        return _documents.get(doc_id)

    async def mock_get_active_by_id(self, doc_id):
        doc = _documents.get(doc_id)
        if doc and doc.deleted_at is None:
            return doc
        return None

    async def mock_list_active(self, limit=100, offset=0, file_type=None, status=None, metadata_filters=None):
        docs = [d for d in _documents.values() if d.deleted_at is None]
        if file_type:
            docs = [d for d in docs if d.file_type == file_type]
        if status:
            docs = [d for d in docs if d.status == status]
        return docs[offset:offset + limit]

    async def mock_update_status(self, doc_id, status, error_message=None, total_chunks=None):
        doc = _documents.get(doc_id)
        if doc:
            doc.status = status
            if error_message is not None:
                doc.error_message = error_message
            if total_chunks is not None:
                doc.total_chunks = total_chunks

    async def mock_soft_delete(self, doc_id):
        doc = _documents.get(doc_id)
        if doc and doc.deleted_at is None:
            doc.deleted_at = datetime.utcnow()
            doc.status = "soft_deleted"
            return True
        return False

    async def mock_hard_delete(self, doc_id):
        if doc_id in _documents:
            del _documents[doc_id]
            return True
        return False

    async def mock_exists_by_hash(self, content_hash):
        for doc in _documents.values():
            if doc.content_hash == content_hash and doc.deleted_at is None:
                return doc
        return None

    # Mock ChunkRepository
    async def mock_chunk_create(self, **kwargs):
        chunk = MagicMock()
        chunk.id = kwargs.get("id", uuid4())
        chunk.document_id = kwargs.get("document_id")
        chunk.chunk_index = kwargs.get("chunk_index", 0)
        chunk.content = kwargs.get("content", "")
        chunk.char_count = kwargs.get("char_count", 0)
        chunk.token_count = kwargs.get("token_count", 0)
        chunk.metadata = kwargs.get("metadata", {})
        _chunks[chunk.id] = chunk
        return chunk

    async def mock_create_many(self, chunks_data):
        chunks = []
        for data in chunks_data:
            chunk = await mock_chunk_create(self, **data)
            chunks.append(chunk)
        return chunks

    async def mock_get_by_document(self, doc_id):
        return [c for c in _chunks.values() if c.document_id == doc_id]

    async def mock_delete_by_document(self, doc_id):
        to_delete = [k for k, c in _chunks.items() if c.document_id == doc_id]
        for k in to_delete:
            del _chunks[k]
        return len(to_delete)

    with patch("app.db.repositories.DocumentRepository.create", mock_create):
        with patch("app.db.repositories.DocumentRepository.get_by_id", mock_get_by_id):
            with patch("app.db.repositories.DocumentRepository.get_active_by_id", mock_get_active_by_id):
                with patch("app.db.repositories.DocumentRepository.list_active", mock_list_active):
                    with patch("app.db.repositories.DocumentRepository.update_status", mock_update_status):
                        with patch("app.db.repositories.DocumentRepository.soft_delete", mock_soft_delete):
                            with patch("app.db.repositories.DocumentRepository.hard_delete", mock_hard_delete):
                                with patch("app.db.repositories.DocumentRepository.exists_by_hash", mock_exists_by_hash):
                                    with patch("app.db.repositories.ChunkRepository.create", mock_chunk_create):
                                        with patch("app.db.repositories.ChunkRepository.create_many", mock_create_many):
                                            with patch("app.db.repositories.ChunkRepository.get_by_document", mock_get_by_document):
                                                with patch("app.db.repositories.ChunkRepository.delete_by_document", mock_delete_by_document):
                                                    yield


# ──────────────────────────────────────────────────────────────────────────────
# MOCK DB SESSION FIXTURE
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session", autouse=True)
def mock_db_session():
    """
    Mock the get_db dependency to return a fake async session.
    This avoids any real database connections.
    """
    mock_session = AsyncMock()
    mock_session.commit = AsyncMock()
    mock_session.rollback = AsyncMock()
    mock_session.close = AsyncMock()
    mock_session.flush = AsyncMock()
    mock_session.refresh = AsyncMock()

    async def mock_get_db():
        yield mock_session

    with patch("app.db.connection.get_db", mock_get_db):
        with patch("app.api.documents.get_db", mock_get_db):
            with patch("app.api.query.get_db", mock_get_db):
                yield mock_session


# ──────────────────────────────────────────────────────────────────────────────
# APP FIXTURE (session-scoped to avoid re-creating the app every test)
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def app():
    """
    Create the FastAPI app once per test session.
    All external services are mocked via autouse fixtures above.
    """
    app = create_app()

    # Override health check to avoid real service calls
    async def mock_health_check():
        return {
            "status": "healthy",
            "version": settings.APP_VERSION,
            "components": {
                "postgresql": {"status": "healthy", "latency_ms": 1},
                "qdrant": {"status": "healthy", "latency_ms": 1},
                "redis": {"status": "healthy", "latency_ms": 1},
                "llm": {"status": "healthy", "latency_ms": 1},
            },
        }

    # Replace the health endpoint handler
    for route in app.routes:
        if hasattr(route, "path") and route.path == "/health":
            route.endpoint = mock_health_check

    return app


@pytest.fixture(scope="session")
def client(app):
    """Create a test client once per test session."""
    with TestClient(app) as test_client:
        yield test_client


# ──────────────────────────────────────────────────────────────────────────────
# HELPER FIXTURES
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def api_headers():
    """Headers with valid API key for authenticated endpoints."""
    return {
        settings.API_KEY_HEADER: "test-api-key-12345",
    }


@pytest.fixture
def invalid_api_headers():
    """Headers with invalid API key."""
    return {
        settings.API_KEY_HEADER: "invalid-key",
    }


@pytest.fixture
def sample_document_metadata():
    """Sample metadata for document upload tests."""
    return {
        "uploaded_by": "test@example.com",
        "department": "engineering",
        "project": "Test Project",
        "tags": ["test", "api"],
        "description": "Test document for unit tests",
        "language": "en",
        "visibility": "private",
    }


@pytest.fixture
def sample_query_request():
    """Sample query request for testing."""
    return {
        "query": "How does authentication work?",
        "top_k": 5,
        "filters": None,
        "document_id": None,
        "generate_answer": False,
        "user_id": "test-user-123",
    }
