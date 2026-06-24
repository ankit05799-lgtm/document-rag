from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, BackgroundTasks, Query
from fastapi.responses import JSONResponse
from typing import Optional, List
from uuid import UUID
import json
import structlog
import time
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_db
from app.db.repositories import DocumentRepository
from app.db.models import Document
from app.processing.storage import FileStorage
from app.schemas import (
    DocumentUploadResponse,
    DocumentStatusResponse,
    DocumentListResponse,
    DocumentListItem,
    DocumentDeleteResponse,
    DocumentStatus,
    FileType,
    DocumentMetadata,
)
from app.tasks.documents import process_document_task
from app.config import get_settings

logger = structlog.get_logger()
router = APIRouter(prefix="/documents", tags=["documents"])
settings = get_settings()


@router.post("", response_model=DocumentUploadResponse, status_code=202)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="Document file to upload (PDF, markdown, text, code, or DOCX)"),
    file_type: Optional[str] = Form(
        None,
        description="Explicit file type override (pdf, markdown, text, code, docx). Auto-detected from filename if not provided."
    ),
    metadata: Optional[str] = Form(
        None,
        description="JSON metadata string. Supports: uploaded_by, department, project, tags, description, language, visibility, repo_url, branch, doc_version, last_reviewed, custom"
    ),
    db: AsyncSession = Depends(get_db),
):
    """Upload a document for processing.

    **Metadata Fields (all optional):**
    - `uploaded_by`: User ID or email
    - `department`: Team/department (e.g., engineering, product)
    - `project`: Project name
    - `tags`: List of tags for filtering
    - `description`: Document description
    - `language`: Content language
    - `visibility`: private/team/public
    - `repo_url`: Source repo (for code files)
    - `branch`: Git branch (for code files)
    - `doc_version`: Document version
    - `last_reviewed`: Last review date
    - `custom`: Any additional custom fields

    **Example metadata JSON:**
    ```json
    {
        "uploaded_by": "john.doe@company.com",
        "department": "engineering",
        "project": "Internal AI Platform",
        "tags": ["api", "docs", "v2"],
        "description": "API documentation for the RAG system",
        "language": "en",
        "visibility": "team"
    }
    ```

    Processing happens asynchronously via Celery workers.
    """
    start_time = time.time()

    # Validate file type (use explicit override or auto-detect from filename)
    detected_file_type = FileStorage.get_file_type(file.filename)
    # Ignore empty or placeholder values from Swagger UI
    if file_type and file_type.strip() in settings.ALLOWED_FILE_TYPES:
        effective_file_type = file_type.strip()
    else:
        effective_file_type = detected_file_type

    if effective_file_type not in settings.ALLOWED_FILE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {effective_file_type}. Allowed: {settings.ALLOWED_FILE_TYPES}"
        )

    # Read file content
    content = await file.read()
    file_size = len(content)

    # Check file size
    max_size = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    if file_size > max_size:
        raise HTTPException(
            status_code=400,
            detail=f"File too large: {file_size} bytes. Max: {max_size} bytes"
        )

    # Compute hash for deduplication
    content_hash = FileStorage.compute_hash(content)

    # Check for duplicate
    doc_repo = DocumentRepository(db)
    existing = await doc_repo.exists_by_hash(content_hash)
    if existing:
        logger.info("duplicate_document_detected",
                   filename=file.filename,
                   existing_id=str(existing.id))
        return DocumentUploadResponse(
            id=existing.id,
            filename=existing.filename,
            file_type=FileType(existing.file_type),
            status=DocumentStatus(existing.status),
            message="Document already exists. Returning existing record."
        )

    # Save file to storage
    storage_path = await FileStorage.save_file(file.filename, content)

    # Parse and validate metadata (ignore Swagger UI placeholder values)
    meta = {}
    if metadata and metadata.strip().startswith("{"):
        try:
            raw_meta = json.loads(metadata)
            # Validate against schema (extra fields are allowed via custom)
            validated = DocumentMetadata(**raw_meta)
            meta = validated.model_dump(exclude_none=False)
            # Remove None values but keep empty strings and lists
            meta = {k: v for k, v in meta.items() if v is not None}
            # Merge custom fields into top level
            if meta.get("custom"):
                meta.update(meta.pop("custom"))
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid metadata JSON format")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid metadata: {str(e)}")

    # Create document record
    document = await doc_repo.create(
        filename=file.filename,
        file_type=effective_file_type,
        file_size_bytes=file_size,
        content_hash=content_hash,
        storage_path=storage_path,
        status="pending",
        doc_metadata=meta,
    )

    # IMPORTANT: Commit now so the background task's separate DB session can find the document.
    # Without this, the get_db dependency only commits after the response is sent,
    # but BackgroundTasks also run after the response — causing a race condition.
    await db.commit()

    # Queue async processing via FastAPI BackgroundTasks instead of Celery
    from app.tasks.documents import _process_document
    background_tasks.add_task(_process_document, document.id)

    elapsed = int((time.time() - start_time) * 1000)
    logger.info("document_uploaded",
               document_id=str(document.id),
               filename=file.filename,
               file_type=effective_file_type,
               size=file_size,
               elapsed_ms=elapsed)

    return DocumentUploadResponse(
        id=document.id,
        filename=document.filename,
        file_type=FileType(document.file_type),
        status=DocumentStatus.PENDING,
        message="Document uploaded successfully. Processing in background."
    )



@router.delete("/{doc_id}", response_model=DocumentDeleteResponse)
async def delete_document(
    doc_id: UUID,
    hard: bool = Query(False, description="Perform hard delete (permanent)"),
    db: AsyncSession = Depends(get_db),
):
    """Delete a document.

    **Soft delete** (default): Marks document as deleted but keeps data.
    - Document metadata is preserved
    - Embeddings are removed from Qdrant (can't search)
    - Can be restored later
    - Safe, recoverable

    **Hard delete**: Permanently removes all data.
    - Document metadata deleted from PostgreSQL
    - Chunks deleted from PostgreSQL (CASCADE)
    - Embeddings deleted from Qdrant
    - File deleted from storage
    - Irreversible
    """
    doc_repo = DocumentRepository(db)
    document = await doc_repo.get_by_id(doc_id)

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if document.deleted_at and not hard:
        raise HTTPException(status_code=400, detail="Document already soft-deleted. Use hard=true to permanently delete.")

    if hard:
        # Hard delete: remove everything
        from app.processing.vector_store import VectorStore
        from app.processing.storage import FileStorage

        # Delete from Qdrant (async fire-and-forget, will be handled by task)
        # For now, sync deletion
        try:
            await VectorStore.delete_by_document(doc_id)
        except Exception as e:
            logger.warning("qdrant_delete_failed", document_id=str(doc_id), error=str(e))

        # Delete file from storage
        FileStorage.delete_file(document.storage_path)

        # Delete from PostgreSQL (cascades to chunks)
        await doc_repo.hard_delete(doc_id)

        logger.info("document_hard_deleted", document_id=str(doc_id))
        return DocumentDeleteResponse(
            id=doc_id,
            deleted=True,
            deletion_type="hard",
            message="Document permanently deleted. All data removed."
        )
    else:
        # Soft delete: mark as deleted, remove from search
        from app.processing.vector_store import VectorStore

        # Remove from Qdrant so it won't appear in search
        try:
            await VectorStore.delete_by_document(doc_id)
        except Exception as e:
            logger.warning("qdrant_delete_failed", document_id=str(doc_id), error=str(e))

        # Mark as soft deleted in PostgreSQL
        await doc_repo.soft_delete(doc_id)

        logger.info("document_soft_deleted", document_id=str(doc_id))
        return DocumentDeleteResponse(
            id=doc_id,
            deleted=True,
            deletion_type="soft",
            message="Document soft deleted. Removed from search but data preserved. Use hard=true to permanently delete."
        )
