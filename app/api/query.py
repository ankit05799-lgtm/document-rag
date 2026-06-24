from click import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
import time
import asyncio
from typing import Optional, List
import re

from app.db.connection import get_db
from app.db.repositories import DocumentRepository, QueryLogRepository
from app.processing.embedders import Embedder
from app.processing.vector_store import VectorStore
from app.llm.gateway import LLMGateway
from app.cache.redis_cache import QueryCache
from app.schemas import QueryRequest, QueryResponse, RetrievedChunk, SourceHighlight
from app.config import get_settings

logger = structlog.get_logger()
router = APIRouter(prefix="/query", tags=["query"])
settings = get_settings()


@router.post("", response_model=QueryResponse)
async def query_documents(
    request: QueryRequest,
    db: AsyncSession = Depends(get_db),
):
    """Query documents using natural language.

    Performs semantic search to retrieve relevant chunks, then optionally
    generates an answer using an LLM with the retrieved context.
    """
    start_time = time.time()
    embed_time = 0
    search_time = 0
    llm_time = 0

    # 1. Check query cache (skip if answer generation is disabled)
    cached_result = None
    if request.generate_answer:
        try:
            cached_result = await asyncio.to_thread(
                QueryCache.get,
                query=request.query,
                filters=request.filters,
                top_k=request.top_k,
                document_id=str(request.document_id) if request.document_id else None,
            )
        except Exception as e:
            logger.warning("query_cache_get_failed", error=str(e))

        if cached_result:
            logger.info("query_cache_hit_served", query=request.query[:100])
            # Convert cached sources back to RetrievedChunk objects
            cached_sources = [RetrievedChunk(**s) for s in cached_result.get("sources", [])]
            return QueryResponse(
                query=request.query,
                answer=cached_result.get("answer"),
                sources=cached_sources,
                total_results=len(cached_sources),
                response_time_ms=int((time.time() - start_time) * 1000),
                user_id=request.user_id,
                confidence=cached_result.get("confidence", "unknown"),
                search_metrics={"cached": True},
            )

    # Sanitize filters: strip out Swagger UI placeholder values like {"additionalProp1": "string"}
    sanitized_filters = None
    if request.filters:
        sanitized_filters = {
            k: v for k, v in request.filters.items()
            if not k.startswith("additionalProp") and v != "string"
        }
        if not sanitized_filters:
            sanitized_filters = None

    # Also sanitize user_id (Swagger sends "string" as default)
    user_id = request.user_id if request.user_id and request.user_id != "string" else None

    # Sanitize document_id (Swagger UI sends a default dummy UUID)
    SWAGGER_DUMMY_UUID = UUID("3fa85f64-5717-4562-b3fc-2c963f66afa6")
    document_id = request.document_id if request.document_id and request.document_id != SWAGGER_DUMMY_UUID else None

    # 2. Generate query embedding
    embed_start = time.time()
    query_embedding = Embedder.embed_query(request.query)
    embed_time = int((time.time() - embed_start) * 1000)

    # 3. Perform vector similarity search in Qdrant with score threshold
    search_start = time.time()
    score_threshold = request.score_threshold if request.score_threshold is not None else 0.15

    # Run search with threshold and without threshold in parallel for better results
    search_tasks = [
        VectorStore.search(
            query_embedding=query_embedding,
            top_k=request.top_k,
            filters=sanitized_filters,
            document_id=document_id,
            score_threshold=score_threshold,
        ),
    ]

    # If threshold is high, also run a broader search for fallback
    # Always run a broader search with NO threshold for fallback.
    # This is critical for document-level questions like "what is this document" 
    # where the semantic match to chunks is very low, but the LLM still needs context.
    search_tasks.append(
        VectorStore.search(
            query_embedding=query_embedding,
            top_k=max(request.top_k, 10),
            filters=sanitized_filters,
            document_id=document_id,
            score_threshold=None,
        )
    )

    search_results_list = await asyncio.gather(*search_tasks)
    search_results = search_results_list[0]

    # If first search returned too few results, use broader search
    if len(search_results) < 2 and len(search_results_list) > 1:
        search_results = search_results_list[1]
        used_fallback = True
    else:
        used_fallback = False

    search_time = int((time.time() - search_start) * 1000)

    # 4. Retrieve chunk content from PostgreSQL and build sources
    doc_repo = DocumentRepository(db)
    sources = []

    for rank, scored_point in enumerate(search_results, 1):
        payload = scored_point.payload
        chunk_id = payload.get("chunk_id")
        document_id = payload.get("document_id")
        content = payload.get("content", "")

        # Add [truncated] indicator if content exceeds 2000 chars
        if len(content) > 2000:
            content = content[:2000] + "\n... [truncated]"

        # Get document name for context
        document = await doc_repo.get_active_by_id(document_id)
        doc_name = document.filename if document else "Unknown"

        # Extract highlights - find query keywords in content
        highlights = _extract_highlights(content, request.query)

        sources.append(RetrievedChunk(
            chunk_id=chunk_id,
            document_id=document_id,
            content=content,
            score=scored_point.score,
            metadata={k: v for k, v in payload.items() if k not in ["chunk_id", "document_id", "content"]},
            document_name=doc_name,
            highlights=highlights,
            rank=rank,
        ))

    # 5. Compute confidence based on top scores
    confidence = _compute_confidence(sources)

    # 6. Generate LLM answer if requested
    answer = None
    tokens_used = 0

    if request.generate_answer:
        llm_start = time.time()
        try:
            gateway = LLMGateway()

            if sources:
                context = _build_context(sources)
                # Use weak context prompt when confidence is low
                if confidence in ("low", "none"):
                    answer, tokens_used = await gateway.generate_answer_weak_context(
                        query=request.query,
                        context=context,
                    )
                else:
                    answer, tokens_used = await gateway.generate_answer(
                        query=request.query,
                        context=context,
                    )
            else:
                # No sources found - use dedicated no-context handler
                answer, tokens_used = await gateway.generate_no_context_answer(
                    query=request.query,
                )
                confidence = "none"

            llm_time = int((time.time() - llm_start) * 1000)
        except Exception as e:
            logger.error("llm_generation_failed", error=str(e))
            raise HTTPException(
                status_code=503,
                detail=f"LLM generation failed: {str(e)}"
            )

    total_time = int((time.time() - start_time) * 1000)

    # 7. Log query for analytics
    try:
        log_repo = QueryLogRepository(db)
        await log_repo.create(
            query_text=request.query,
            filters=sanitized_filters or {},
            top_k=request.top_k,
            results_count=len(sources),
            response_time_ms=total_time,
            user_id=user_id or "anonymous",
            llm_model=settings.LLM_MODEL if request.generate_answer else None,
            llm_response_time_ms=llm_time if llm_time > 0 else None,
            total_tokens_used=tokens_used if tokens_used > 0 else None,
            was_successful=True,
        )
    except Exception as e:
        logger.warning("query_log_failed", error=str(e))

    # 8. Cache the result (only if answer was generated successfully AND we have sources)
    # Skip caching when no sources found to avoid stale empty responses
    if request.generate_answer and answer and sources and not answer.startswith("[Error"):
        try:
            cache_data = {
                "answer": answer,
                "sources": [s.model_dump(mode="json") for s in sources],
                "confidence": confidence,
            }
            await asyncio.to_thread(
                QueryCache.set,
                query=request.query,
                filters=sanitized_filters,
                top_k=request.top_k,
                result=cache_data,
                document_id=str(document_id) if document_id else None,
            )
        except Exception as e:
            logger.warning("query_cache_set_failed", error=str(e))

    logger.info("query_completed",
                query=request.query[:100],
                results=len(sources),
                total_time_ms=total_time,
                embed_time_ms=embed_time,
                search_time_ms=search_time,
                llm_time_ms=llm_time,
                confidence=confidence,
                fallback_used=used_fallback)

    return QueryResponse(
        query=request.query,
        answer=answer,
        sources=sources,
        total_results=len(sources),
        response_time_ms=total_time,
        user_id=user_id,
        confidence=confidence,
        search_metrics={
            "embed_time_ms": embed_time,
            "search_time_ms": search_time,
            "llm_time_ms": llm_time,
            "fallback_used": used_fallback,
        },
    )


def _build_context(sources: list) -> str:
    """Build context string from retrieved chunks for LLM prompt."""
    context_parts = []
    for i, source in enumerate(sources, 1):
        context_parts.append(
            f"[Source {i}] From {source.document_name} (relevance: {source.score:.3f}):\n"
            f"{source.content}\n"
        )
    return "\n---\n".join(context_parts)


def _compute_confidence(sources: list) -> str:
    """Compute confidence level based on similarity scores of retrieved chunks."""
    if not sources:
        return "none"

    # Use average of top 3 scores (or all if fewer)
    top_scores = sorted([s.score for s in sources], reverse=True)[:3]
    avg_score = sum(top_scores) / len(top_scores)

    if avg_score > 0.5:
        return "high"
    elif avg_score > 0.3:
        return "medium"
    elif avg_score > 0.15:
        return "low"
    else:
        return "none"


def _extract_highlights(content: str, query: str) -> List[SourceHighlight]:
    """Extract text highlights by finding query keywords in content."""
    highlights = []

    # Extract keywords from query (remove common stop words)
    stop_words = {"the", "a", "an", "is", "are", "was", "were", "be", "been",
                  "being", "have", "has", "had", "do", "does", "did", "will",
                  "would", "could", "should", "may", "might", "must", "shall",
                  "can", "need", "dare", "ought", "used", "to", "of", "in", "for",
                  "on", "with", "at", "by", "from", "as", "into", "through",
                  "during", "before", "after", "above", "below", "between",
                  "under", "again", "further", "then", "once", "here", "there",
                  "when", "where", "why", "how", "all", "any", "both", "each",
                  "few", "more", "most", "other", "some", "such", "no", "nor",
                  "not", "only", "own", "same", "so", "than", "too", "very", "what",
                  "which", "who", "whom", "this", "that", "these", "those", "am",
                  "it", "its", "i", "me", "my", "myself", "we", "our", "ours",
                  "ourselves", "you", "your", "yours", "yourself", "yourselves",
                  "he", "him", "his", "himself", "she", "her", "hers", "herself",
                  "they", "them", "their", "theirs", "themselves", "and", "but",
                  "if", "or", "because", "until", "while", "about", "against",
                  "up", "down", "out", "off", "over", "under", "again", "there"}

    # Split query into words and filter stop words
    query_words = [w.lower() for w in re.findall(r'\b\w+\b', query) if w.lower() not in stop_words and len(w) > 2]

    # Find occurrences of each keyword in content
    content_lower = content.lower()
    for word in query_words:
        for match in re.finditer(r'\b' + re.escape(word) + r'\b', content_lower):
            start = max(0, match.start() - 30)
            end = min(len(content), match.end() + 30)
            highlight_text = content[start:end]

            # Avoid duplicate highlights
            if not any(h.start == start and h.end == end for h in highlights):
                highlights.append(SourceHighlight(
                    start=start,
                    end=end,
                    text=highlight_text
                ))

    # Limit to top 3 highlights
    return highlights[:3]
