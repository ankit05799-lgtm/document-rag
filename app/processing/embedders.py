from typing import List, Optional
import numpy as np
from sentence_transformers import SentenceTransformer
from app.config import get_settings
import structlog

logger = structlog.get_logger()
settings = get_settings()

# Lazy-loaded model singleton
_model: Optional[SentenceTransformer] = None


def get_model() -> SentenceTransformer:
    """Get or initialize the embedding model (singleton)."""
    global _model
    if _model is None:
        logger.info("loading_embedding_model", model=settings.EMBEDDING_MODEL)
        _model = SentenceTransformer(
            settings.EMBEDDING_MODEL,
            device=settings.EMBEDDING_DEVICE,
        )
        logger.info("embedding_model_loaded", model=settings.EMBEDDING_MODEL)
    return _model


class Embedder:
    """Generates embeddings for text chunks and queries."""

    @staticmethod
    def embed_text(text: str) -> List[float]:
        """Generate embedding for a single text string."""
        model = get_model()
        embedding = model.encode(text, convert_to_numpy=True, normalize_embeddings=True)
        return embedding.tolist()

    @staticmethod
    def embed_batch(texts: List[str]) -> List[List[float]]:
        """Generate embeddings for multiple texts (batch processing)."""
        if not texts:
            return []

        model = get_model()
        embeddings = model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            batch_size=32,
            show_progress_bar=False,
        )
        return embeddings.tolist()

    @staticmethod
    def embed_query(query: str) -> List[float]:
        """Generate embedding for a search query."""
        # Add query prefix for better retrieval (asymmetric search)
        # query_text = f"query: {query}"
        return Embedder.embed_text(query)

    @staticmethod
    def embed_chunks(chunk_texts: List[str]) -> List[List[float]]:
        """Generate embeddings for document chunks."""
        # Add passage prefix for better retrieval
        # passage_texts = [f"passage: {text}" for text in chunk_texts]
        return Embedder.embed_batch(chunk_texts)

    @staticmethod
    def get_vector_size() -> int:
        """Return the dimension of the embedding vectors."""
        return settings.QDRANT_VECTOR_SIZE
