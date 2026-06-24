from fastapi import APIRouter, Depends
from app.config import get_settings
from app.schemas import HealthResponse
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.connection import get_db, engine
from app.processing.vector_store import get_qdrant_client
from app.llm.gateway import LLMGateway
import redis

logger = structlog.get_logger()
router = APIRouter(tags=["health"])
settings = get_settings()


@router.get("/health", response_model=HealthResponse)
async def health_check(db: AsyncSession = Depends(get_db)):
    """Check health of all system components."""
    components = {}

    # Check PostgreSQL
    try:
        from sqlalchemy import text
        await db.execute(text("SELECT 1"))
        components["postgresql"] = "healthy"
    except Exception as e:
        components["postgresql"] = f"unhealthy: {str(e)}"
        logger.error("postgresql_health_check_failed", error=str(e))

    # Check Qdrant
    try:
        client = get_qdrant_client()
        collections = client.get_collections()
        components["qdrant"] = "healthy"
    except Exception as e:
        components["qdrant"] = f"unhealthy: {str(e)}"
        logger.error("qdrant_health_check_failed", error=str(e))

    # Check Redis
    try:
        r = redis.from_url(settings.REDIS_URL)
        r.ping()
        components["redis"] = "healthy"
    except Exception as e:
        components["redis"] = f"unhealthy: {str(e)}"
        logger.error("redis_health_check_failed", error=str(e))

    # Check LLM (Groq via LiteLLM)
    try:
        gateway = LLMGateway()
        llm_health = await gateway.health_check()
        if llm_health["status"] == "healthy":
            components["llm"] = f"healthy ({llm_health['model']}, {llm_health['latency_ms']}ms)"
        else:
            components["llm"] = f"unhealthy: {llm_health.get('error', 'unknown')}"
    except Exception as e:
        components["llm"] = f"unhealthy: {str(e)}"
        logger.error("llm_health_check_failed", error=str(e))

    # Overall status
    overall = "healthy" if all(not v.startswith("unhealthy") for v in components.values()) else "degraded"

    return HealthResponse(
        status=overall,
        version=settings.APP_VERSION,
        components=components,
    )
