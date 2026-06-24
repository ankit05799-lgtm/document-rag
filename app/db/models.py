from sqlalchemy import Column, String, Integer, DateTime, Text, JSON, func, ForeignKey, Boolean
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from app.db.connection import Base
import uuid


class Document(Base):
    """Represents an uploaded document."""
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename = Column(Text, nullable=False)
    file_type = Column(Text, nullable=False)
    file_size_bytes = Column(Integer)
    content_hash = Column(Text, unique=True)
    storage_path = Column(Text, nullable=False)
    status = Column(Text, nullable=False, default="pending")
    error_message = Column(Text)
    doc_metadata = Column('metadata', JSONB, default={})
    total_chunks = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))

    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")


class Chunk(Base):
    """Represents a text chunk extracted from a document."""
    __tablename__ = "chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    char_count = Column(Integer)
    token_count = Column(Integer)
    chunk_metadata = Column('metadata', JSONB, default={})
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    document = relationship("Document", back_populates="chunks")


class QueryLog(Base):
    """Logs search queries for analytics and debugging."""
    __tablename__ = "query_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    query_text = Column(Text, nullable=False)
    filters = Column(JSONB, default={})
    top_k = Column(Integer, default=10)
    results_count = Column(Integer)
    response_time_ms = Column(Integer)
    user_id = Column(Text)
    session_id = Column(Text)
    llm_model = Column(Text)
    llm_response_time_ms = Column(Integer)
    total_tokens_used = Column(Integer)
    was_successful = Column(Boolean, default=True)
    error_message = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
