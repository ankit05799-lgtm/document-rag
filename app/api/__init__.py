# API routers package
from app.api.documents import router as documents_router
from app.api.query import router as query_router
from app.api.health import router as health_router

__all__ = ["documents_router", "query_router", "health_router"]
