from typing import List, Dict, Any, Optional
from uuid import UUID
import structlog
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    MatchAny,
    Range,
    ScoredPoint,
    QueryRequest as QdrantQueryRequest,
)
from app.config import get_settings

logger = structlog.get_logger()
settings = get_settings()

# Lazy-loaded Qdrant client singleton
_qdrant_client: Optional[QdrantClient] = None


def get_qdrant_client() -> QdrantClient:
    """Get or initialize Qdrant client (singleton)."""
    global _qdrant_client
    if _qdrant_client is None:
        logger.info("connecting_to_qdrant", url=settings.QDRANT_URL)
        _qdrant_client = QdrantClient(url=settings.QDRANT_URL)
        logger.info("qdrant_connected")
    return _qdrant_client


class VectorStore:
    """Manages vector storage and similarity search in Qdrant."""

    COLLECTION_NAME = settings.QDRANT_COLLECTION_NAME
    VECTOR_SIZE = settings.QDRANT_VECTOR_SIZE

    @staticmethod
    def _get_distance() -> Distance:
        """Map string distance to Qdrant Distance enum."""
        distance_map = {
            "Cosine": Distance.COSINE,
            "Euclid": Distance.EUCLID,
            "Dot": Distance.DOT,
        }
        return distance_map.get(settings.QDRANT_DISTANCE, Distance.COSINE)

    @classmethod
    async def create_collection(cls) -> None:
        """Create Qdrant collection if it doesn't exist."""
        client = get_qdrant_client()

        # Check if collection exists
        collections = client.get_collections()
        collection_names = [c.name for c in collections.collections]

        if cls.COLLECTION_NAME not in collection_names:
            logger.info(
                "creating_qdrant_collection",
                name=cls.COLLECTION_NAME,
                vector_size=cls.VECTOR_SIZE,
                distance=settings.QDRANT_DISTANCE,
            )
            client.create_collection(
                collection_name=cls.COLLECTION_NAME,
                vectors_config=VectorParams(
                    size=cls.VECTOR_SIZE,
                    distance=cls._get_distance(),
                ),
            )
            logger.info("qdrant_collection_created", name=cls.COLLECTION_NAME)
        else:
            logger.info("qdrant_collection_exists", name=cls.COLLECTION_NAME)

    @classmethod
    async def upsert_chunks(
        cls,
        chunk_ids: List[UUID],
        embeddings: List[List[float]],
        document_id: UUID,
        metadata_list: List[Dict[str, Any]],
    ) -> None:
        """Store chunk embeddings in Qdrant."""
        client = get_qdrant_client()

        points = []
        for i, (chunk_id, embedding, meta) in enumerate(
            zip(chunk_ids, embeddings, metadata_list)
        ):
            payload = {
                "chunk_id": str(chunk_id),
                "document_id": str(document_id),
                **meta,
            }
            points.append(
                PointStruct(
                    id=str(chunk_id),
                    vector=embedding,
                    payload=payload,
                )
            )

        client.upsert(
            collection_name=cls.COLLECTION_NAME,
            points=points,
        )
        logger.info(
            "chunks_upserted_to_qdrant",
            count=len(points),
            document_id=str(document_id),
        )

    @classmethod
    async def search(
        cls,
        query_embedding: List[float],
        top_k: int = 10,
        filters: Optional[Dict[str, Any]] = None,
        document_id: Optional[UUID] = None,
        score_threshold: Optional[float] = None,
    ) -> List[ScoredPoint]:
        """Perform vector similarity search with optional metadata filtering."""
        client = get_qdrant_client()

        # Build Qdrant filter from metadata filters
        qdrant_filter = cls._build_filter(filters, document_id)

        # Use query_points for newer qdrant-client versions (1.7+)
        results = client.query_points(
            collection_name=cls.COLLECTION_NAME,
            query=query_embedding,
            limit=top_k,
            query_filter=qdrant_filter,
            score_threshold=score_threshold,
            with_payload=True,
            with_vectors=False,
        ).points

        logger.info(
            "vector_search_completed",
            top_k=top_k,
            results_found=len(results),
            filters=filters,
        )
        return results

    @classmethod
    def _build_filter(
        cls,
        filters: Optional[Dict[str, Any]] = None,
        document_id: Optional[UUID] = None,
    ) -> Optional[Filter]:
        """Build Qdrant Filter from metadata filters."""
        conditions = []

        # Filter by specific document
        if document_id:
            conditions.append(
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=str(document_id)),
                )
            )

        # Apply metadata filters
        if filters:
            for key, value in filters.items():
                if isinstance(value, list):
                    # Match any of the values
                    conditions.append(
                        FieldCondition(
                            key=key,
                            match=MatchAny(any=value),
                        )
                    )
                elif isinstance(value, dict):
                    # Range filter (e.g., {"gte": 10, "lte": 100})
                    conditions.append(
                        FieldCondition(
                            key=key,
                            range=Range(
                                gte=value.get("gte"),
                                lte=value.get("lte"),
                                gt=value.get("gt"),
                                lt=value.get("lt"),
                            ),
                        )
                    )
                else:
                    # Exact match
                    conditions.append(
                        FieldCondition(
                            key=key,
                            match=MatchValue(value=value),
                        )
                    )

        if conditions:
            return Filter(must=conditions)
        return None

    @classmethod
    async def delete_by_document(cls, document_id: UUID) -> int:
        """Delete all vectors for a document."""
        client = get_qdrant_client()

        filter_condition = Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=str(document_id)),
                )
            ]
        )

        result = client.delete(
            collection_name=cls.COLLECTION_NAME,
            points_selector=filter_condition,
        )

        deleted_count = result.operation_id if hasattr(result, 'operation_id') else 0
        logger.info(
            "vectors_deleted_from_qdrant",
            document_id=str(document_id),
            count=deleted_count,
        )
        return deleted_count

    @classmethod
    async def get_collection_info(cls) -> Dict[str, Any]:
        """Get information about the Qdrant collection."""
        client = get_qdrant_client()
        info = client.get_collection(cls.COLLECTION_NAME)
        return {
            "name": info.config.params.vectors.vectors_config,
            "vector_size": cls.VECTOR_SIZE,
            "distance": settings.QDRANT_DISTANCE,
            "points_count": info.points_count,
        }
