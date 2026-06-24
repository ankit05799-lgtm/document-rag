from sqlalchemy import select, update, delete, and_, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional, Dict, Any
from uuid import UUID
from app.db.models import Document, Chunk, QueryLog


class DocumentRepository:
    """Data access layer for Document operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, **kwargs) -> Document:
        """Create a new document record."""
        document = Document(**kwargs)
        self.session.add(document)
        await self.session.flush()
        await self.session.refresh(document)
        return document

    async def get_by_id(self, doc_id: UUID) -> Optional[Document]:
        """Get document by ID (including soft-deleted)."""
        result = await self.session.execute(
            select(Document).where(Document.id == doc_id)
        )
        return result.scalar_one_or_none()

    async def get_active_by_id(self, doc_id: UUID) -> Optional[Document]:
        """Get active (non-deleted) document by ID."""
        result = await self.session.execute(
            select(Document).where(
                and_(Document.id == doc_id, Document.deleted_at.is_(None))
            )
        )
        return result.scalar_one_or_none()

    async def list_active(
        self,
        limit: int = 100,
        offset: int = 0,
        file_type: Optional[str] = None,
        status: Optional[str] = None,
        metadata_filters: Optional[Dict[str, Any]] = None,
    ) -> List[Document]:
        """List active documents with optional filtering including metadata."""
        query = select(Document).where(Document.deleted_at.is_(None))

        if file_type:
            query = query.where(Document.file_type == file_type)
        if status:
            query = query.where(Document.status == status)
        if metadata_filters:
            # Use PostgreSQL JSONB containment for metadata filtering
            # Convert filter dict to JSONB for containment check
            filter_json = func.jsonb_build_object(
                *[item for k, v in metadata_filters.items() for item in (k, v)]
            )
            query = query.where(Document.doc_metadata.op('@>')(filter_json))

        query = query.order_by(Document.created_at.desc()).limit(limit).offset(offset)
        result = await self.session.execute(query)
        return result.scalars().all()

    async def update_status(
        self,
        doc_id: UUID,
        status: str,
        error_message: Optional[str] = None,
        total_chunks: Optional[int] = None,
    ) -> None:
        """Update document processing status."""
        values = {"status": status}
        if error_message is not None:
            values["error_message"] = error_message
        if total_chunks is not None:
            values["total_chunks"] = total_chunks

        await self.session.execute(
            update(Document).where(Document.id == doc_id).values(**values)
        )

    async def soft_delete(self, doc_id: UUID) -> bool:
        """Soft delete a document (mark as deleted, keep data)."""
        result = await self.session.execute(
            update(Document)
            .where(
                and_(Document.id == doc_id, Document.deleted_at.is_(None))
            )
            .values(deleted_at=func.now(), status="soft_deleted")
        )
        return result.rowcount > 0

    async def hard_delete(self, doc_id: UUID) -> bool:
        """Hard delete a document (permanently remove)."""
        result = await self.session.execute(
            delete(Document).where(Document.id == doc_id)
        )
        return result.rowcount > 0

    async def exists_by_hash(self, content_hash: str) -> Optional[Document]:
        """Check if a document with this hash already exists."""
        result = await self.session.execute(
            select(Document)
            .where(
                and_(
                    Document.content_hash == content_hash,
                    Document.deleted_at.is_(None),
                )
            )
        )
        return result.scalar_one_or_none()


class ChunkRepository:
    """Data access layer for Chunk operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, **kwargs) -> Chunk:
        """Create a new chunk record."""
        chunk = Chunk(**kwargs)
        self.session.add(chunk)
        await self.session.flush()
        await self.session.refresh(chunk)
        return chunk

    async def create_many(self, chunks_data: List[Dict[str, Any]]) -> List[Chunk]:
        """Bulk create chunks."""
        chunks = [Chunk(**data) for data in chunks_data]
        self.session.add_all(chunks)
        await self.session.flush()
        return chunks

    async def get_by_document(self, doc_id: UUID) -> List[Chunk]:
        """Get all chunks for a document."""
        result = await self.session.execute(
            select(Chunk)
            .where(Chunk.document_id == doc_id)
            .order_by(Chunk.chunk_index)
        )
        return result.scalars().all()

    async def delete_by_document(self, doc_id: UUID) -> int:
        """Delete all chunks for a document."""
        result = await self.session.execute(
            delete(Chunk).where(Chunk.document_id == doc_id)
        )
        return result.rowcount


class QueryLogRepository:
    """Data access layer for QueryLog operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, **kwargs) -> QueryLog:
        """Log a query."""
        log = QueryLog(**kwargs)
        self.session.add(log)
        await self.session.flush()
        return log

    async def get_recent_by_user(
        self, user_id: str, limit: int = 50
    ) -> List[QueryLog]:
        """Get recent queries for a user."""
        result = await self.session.execute(
            select(QueryLog)
            .where(QueryLog.user_id == user_id)
            .order_by(QueryLog.created_at.desc())
            .limit(limit)
        )
        return result.scalars().all()


from sqlalchemy import func
