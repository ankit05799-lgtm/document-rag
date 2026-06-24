import asyncio
import structlog
from uuid import UUID
from typing import List, Dict, Any

from app.celery_app import celery_app
from app.config import get_settings
from app.db.connection import AsyncSessionLocal
from app.db.repositories import DocumentRepository, ChunkRepository
from app.db.models import Document
from app.processing.extractors import TextExtractor
from app.processing.chunkers import TextChunker
from app.processing.embedders import Embedder
from app.processing.vector_store import VectorStore
from app.processing.storage import FileStorage

logger = structlog.get_logger()
settings = get_settings()

def _run_async(coro):
    """Run an async coroutine from a sync Celery task."""
    return asyncio.run(coro)

@celery_app.task(bind=True, max_retries=3, default_retry_delay=10)
def process_document_task(self, document_id: str):
    """Celery task: extract, chunk, embed, and store a document.

    This is the core async pipeline that processes uploaded documents.

    Pipeline stages:
    1. Extract text from file
    2. Chunk text using appropriate strategy
    3. Generate embeddings for chunks
    4. Store chunks in PostgreSQL
    5. Store embeddings in Qdrant
    6. Update document status

    Failure handling:
    - Each stage is logged
    - Failures are caught and retried up to 3 times
    - Document status is updated to 'failed' with error message
    """
    doc_id = UUID(document_id)

    logger.info("document_processing_started", document_id=document_id, task_id=self.request.id)

    try:
        _run_async(_process_document(doc_id))
        logger.info("document_processing_completed", document_id=document_id)
        return {"status": "completed", "document_id": document_id}

    except Exception as exc:
        logger.error("document_processing_failed",
                    document_id=document_id,
                    error=str(exc),
                    retry_count=self.request.retries)

        # Update document status to failed
        try:
            _run_async(_mark_failed(doc_id, str(exc)))
        except Exception:
            pass

        # Retry if we haven't exceeded max retries
        if self.request.retries < 3:
            raise self.retry(exc=exc)

        return {"status": "failed", "document_id": document_id, "error": str(exc)}


async def _process_document(doc_id: UUID):
    """Main async processing pipeline."""
    factory = AsyncSessionLocal()
    async with factory() as db:
        doc_repo = DocumentRepository(db)
        chunk_repo = ChunkRepository(db)

        # Get document
        document = await doc_repo.get_by_id(doc_id)
        if not document:
            raise ValueError(f"Document {doc_id} not found")

        # Update status to processing
        await doc_repo.update_status(doc_id, "processing")
        await db.commit()

        try:
            # Stage 1: Extract text
            logger.info("extracting_text", document_id=str(doc_id), file_type=document.file_type)
            text = await TextExtractor.extract(document.storage_path, document.file_type)

            if not text or not text.strip():
                raise ValueError("No text content extracted from document")

            logger.info("text_extracted",
                      document_id=str(doc_id),
                      char_count=len(text),
                      preview=text[:200])

            # Stage 2: Chunk text
            logger.info("chunking_text", document_id=str(doc_id))
            chunks = TextChunker.chunk(
                text=text,
                file_type=document.file_type,
                metadata={
                    "document_id": str(doc_id),
                    "filename": document.filename,
                    "file_type": document.file_type,
                }
            )

            if not chunks:
                raise ValueError("No chunks generated from document")

            logger.info("chunks_generated",
                      document_id=str(doc_id),
                      chunk_count=len(chunks))

            # Stage 3: Generate embeddings
            logger.info("generating_embeddings", document_id=str(doc_id))
            chunk_texts = [chunk.content for chunk in chunks]
            embeddings = Embedder.embed_chunks(chunk_texts)

            logger.info("embeddings_generated",
                      document_id=str(doc_id),
                      embedding_count=len(embeddings),
                      vector_size=len(embeddings[0]) if embeddings else 0)

            # Stage 4: Store chunks in PostgreSQL
            logger.info("storing_chunks", document_id=str(doc_id))
            chunk_data = []
            for chunk in chunks:
                chunk_data.append({
                    "document_id": doc_id,
                    "chunk_index": chunk.index,
                    "content": chunk.content,
                    "char_count": chunk.char_count,
                    "token_count": chunk.token_count,
                    "metadata": chunk.metadata,
                })

            stored_chunks = await chunk_repo.create_many(chunk_data)
            chunk_ids = [chunk.id for chunk in stored_chunks]

            logger.info("chunks_stored",
                      document_id=str(doc_id),
                      stored_count=len(stored_chunks))

            # Stage 5: Store embeddings in Qdrant
            logger.info("storing_embeddings_qdrant", document_id=str(doc_id))
            metadata_list = [
                {
                    "content": chunk.content[:1000],  # Store preview in payload
                    "chunk_index": chunk.index,
                    **chunk.metadata,
                }
                for chunk in chunks
            ]

            await VectorStore.upsert_chunks(
                chunk_ids=chunk_ids,
                embeddings=embeddings,
                document_id=doc_id,
                metadata_list=metadata_list,
            )

            logger.info("embeddings_stored_qdrant", document_id=str(doc_id))

            # Stage 6: Update document status
            await doc_repo.update_status(doc_id, "completed", total_chunks=len(chunks))
            await db.commit()

            logger.info("document_processing_complete",
                      document_id=str(doc_id),
                      total_chunks=len(chunks))

        except Exception as e:
            await db.rollback()
            logger.error("processing_error", document_id=str(doc_id), error=str(e))
            raise


async def _mark_failed(doc_id: UUID, error_message: str):
    """Mark document as failed."""
    factory = AsyncSessionLocal()
    async with factory() as db:
        doc_repo = DocumentRepository(db)
        await doc_repo.update_status(doc_id, "failed", error_message=error_message)
        await db.commit()
