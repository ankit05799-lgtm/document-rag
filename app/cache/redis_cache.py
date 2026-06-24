import json
import hashlib
from typing import Optional, Any, Dict
import redis
from app.config import get_settings
import structlog

logger = structlog.get_logger()
settings = get_settings()

# Lazy-loaded Redis client singleton
_redis_client: Optional[redis.Redis] = None


def get_redis_client() -> redis.Redis:
    """Get or initialize Redis client (singleton)."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
        )
        logger.info("redis_client_connected", url=settings.REDIS_URL)
    return _redis_client


class QueryCache:
    """
    Redis-based cache for query results.

    Caches query responses to reduce:
    - Embedding computation time
    - Vector search latency
    - LLM generation cost

    Cache key: hash of (query_text + filters + top_k + document_id)
    TTL: 5 minutes (configurable)
    """

    PREFIX = "rag:query"
    TTL = settings.REDIS_CACHE_TTL

    @staticmethod
    def _build_key(query: str, filters: Optional[Dict], top_k: int, document_id: Optional[str] = None) -> str:
        """Build deterministic cache key from query parameters."""
        key_data = f"{query}:{json.dumps(filters, sort_keys=True) if filters else ''}:{top_k}:{document_id or ''}"
        hash_value = hashlib.sha256(key_data.encode()).hexdigest()[:16]
        return f"{QueryCache.PREFIX}:{hash_value}"

    @classmethod
    def get(cls, query: str, filters: Optional[Dict], top_k: int, document_id: Optional[str] = None) -> Optional[Dict]:
        """Get cached query result if available."""
        try:
            client = get_redis_client()
            key = cls._build_key(query, filters, top_k, document_id)
            cached = client.get(key)

            if cached:
                logger.info("query_cache_hit", key=key[:20])
                return json.loads(cached)

            return None

        except redis.RedisError as e:
            logger.warning("query_cache_error", error=str(e))
            return None

    @classmethod
    def set(cls, query: str, filters: Optional[Dict], top_k: int, result: Dict, document_id: Optional[str] = None) -> bool:
        """Cache query result."""
        try:
            client = get_redis_client()
            key = cls._build_key(query, filters, top_k, document_id)
            client.setex(key, cls.TTL, json.dumps(result))
            logger.info("query_cache_set", key=key[:20], ttl=cls.TTL)
            return True

        except redis.RedisError as e:
            logger.warning("query_cache_set_error", error=str(e))
            return False

    @classmethod
    def invalidate_document(cls, document_id: str) -> int:
        """Invalidate all cached queries related to a document."""
        try:
            client = get_redis_client()
            # Find keys matching document
            pattern = f"{cls.PREFIX}:*"
            keys = client.scan_iter(match=pattern, count=100)
            deleted = 0
            for key in keys:
                cached = client.get(key)
                if cached:
                    data = json.loads(cached)
                    sources = data.get("sources", [])
                    for source in sources:
                        if source.get("document_id") == document_id:
                            client.delete(key)
                            deleted += 1
                            break
            logger.info("query_cache_invalidated", document_id=document_id, count=deleted)
            return deleted

        except redis.RedisError as e:
            logger.warning("query_cache_invalidate_error", error=str(e))
            return 0

    @classmethod
    def get_stats(cls) -> Dict[str, Any]:
        """Get cache statistics."""
        try:
            client = get_redis_client()
            pattern = f"{cls.PREFIX}:*"
            keys = list(client.scan_iter(match=pattern, count=1000))
            return {
                "cached_queries": len(keys),
                "ttl_seconds": cls.TTL,
            }
        except redis.RedisError as e:
            logger.warning("query_cache_stats_error", error=str(e))
            return {"error": str(e)}
