from typing import Optional, List, Dict, Any
from uuid import UUID
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum


# ─── Enums ───

class DocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    SOFT_DELETED = "soft_deleted"


class FileType(str, Enum):
    PDF = "pdf"
    MARKDOWN = "markdown"
    TEXT = "text"
    CODE = "code"
    DOCX = "docx"
    OTHER = "other"


# ─── Document Metadata Schema ───

class DocumentMetadata(BaseModel):
    """Standard metadata schema for document uploads.

    As per requirements: Store metadata, support metadata filtering.
    """
    uploaded_by: Optional[str] = Field(
        default=None,
        description="User ID or email of the uploader",
        examples=["john.doe@company.com"]
    )
    department: Optional[str] = Field(
        default=None,
        description="Department/team that owns the document",
        examples=["engineering", "product", "devops"]
    )
    project: Optional[str] = Field(
        default=None,
        description="Project or product name this document belongs to",
        examples=["Internal AI Platform", "API Gateway v2"]
    )
    tags: Optional[List[str]] = Field(
        default=None,
        description="Tags for categorization and filtering",
        examples=[["api", "documentation", "v2"]]
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable description of the document content",
        examples=["API reference for the RAG query endpoints"]
    )
    language: Optional[str] = Field(
        default=None,
        description="Language of the document content",
        examples=["en", "python", "javascript"]
    )
    visibility: Optional[str] = Field(
        default="private",
        description="Access level: private, team, or public",
        examples=["private", "team", "public"]
    )

    # For code files
    repo_url: Optional[str] = Field(
        default=None,
        description="Source repository URL (for code files)",
        examples=["https://github.com/company/repo"]
    )
    branch: Optional[str] = Field(
        default=None,
        description="Git branch (for code files)",
        examples=["main", "feature/rag-improvements"]
    )

    # For documentation
    doc_version: Optional[str] = Field(
        default=None,
        description="Document version",
        examples=["2.1.0", "v1"]
    )
    last_reviewed: Optional[str] = Field(
        default=None,
        description="Last review date (ISO format)",
        examples=["2024-01-15"]
    )

    # Custom fields (anything else)
    custom: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Any additional custom metadata fields"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "uploaded_by": "john.doe@company.com",
                "department": "engineering",
                "project": "Internal AI Platform",
                "tags": ["api", "docs", "v2"],
                "description": "API documentation for the RAG system",
                "language": "en",
                "visibility": "team"
            }
        }

class DocumentUploadResponse(BaseModel):
    """Response after uploading a document."""
    id: UUID
    filename: str
    file_type: FileType
    status: DocumentStatus = DocumentStatus.PENDING
    message: str = "Document uploaded successfully. Processing in background."


class DocumentStatusResponse(BaseModel):
    """Current status of a document."""
    id: UUID
    filename: str
    file_type: FileType
    status: DocumentStatus
    total_chunks: int = 0
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DocumentListItem(BaseModel):
    """Item in document list."""
    id: UUID
    filename: str
    file_type: FileType
    status: DocumentStatus
    file_size_bytes: Optional[int] = None
    total_chunks: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DocumentListResponse(BaseModel):
    """Paginated list of documents."""
    items: List[DocumentListItem]
    total: int
    limit: int
    offset: int


class DocumentDeleteResponse(BaseModel):
    """Response after deleting a document."""
    id: UUID
    deleted: bool
    deletion_type: str  # "soft" or "hard"
    message: str


# ─── Query Schemas ───

class QueryRequest(BaseModel):
    """Request body for natural language query."""
    query: str = Field(..., min_length=1, max_length=2000, description="Natural language query")
    top_k: int = Field(default=5, ge=1, le=50, description="Number of chunks to retrieve")
    score_threshold: Optional[float] = Field(
        default=0.15,
        ge=0.0,
        le=1.0,
        description="Minimum similarity score for retrieved chunks (0=return all, 1=exact match only)"
    )
    filters: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Metadata filters (e.g., {'file_type': 'code', 'language': 'python'})"
    )
    document_id: Optional[UUID] = Field(
        default=None,
        description="Restrict search to a specific document"
    )
    generate_answer: bool = Field(
        default=True,
        description="Whether to generate an LLM answer from retrieved chunks"
    )
    user_id: Optional[str] = Field(default=None, description="User identifier for logging")


class SourceHighlight(BaseModel):
    """Highlighted text within a source chunk."""
    start: int = Field(description="Start position of highlight in content")
    end: int = Field(description="End position of highlight in content")
    text: str = Field(description="The highlighted text")


class RetrievedChunk(BaseModel):
    """A retrieved chunk with its relevance score and highlights."""
    chunk_id: UUID
    document_id: UUID
    content: str
    score: float
    metadata: Dict[str, Any] = Field(default_factory=dict)
    document_name: Optional[str] = None
    highlights: List[SourceHighlight] = Field(default_factory=list, description="Relevant text highlights within the chunk")
    rank: int = Field(default=0, description="Rank position of this chunk (1-based)")


class QueryResponse(BaseModel):
    """Response to a natural language query."""
    query: str
    answer: Optional[str] = None
    sources: List[RetrievedChunk]
    total_results: int
    response_time_ms: int
    user_id: Optional[str] = None
    confidence: str = Field(
        default="unknown",
        description="Confidence level based on similarity scores: high (avg > 0.5), medium (avg > 0.3), low (avg > 0.15), none (no relevant chunks found)"
    )
    search_metrics: Dict[str, Any] = Field(
        default_factory=dict,
        description="Search performance metrics: embed_time_ms, search_time_ms, llm_time_ms"
    )


# ─── Health ───

class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str
    components: Dict[str, str]
