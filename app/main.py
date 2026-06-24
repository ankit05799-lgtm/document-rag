from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog
import traceback

from app.config import get_settings
from app.api import documents, query, health
from app.processing.vector_store import VectorStore
from app.middleware.logging import LoggingMiddleware, RateLimitMiddleware

logger = structlog.get_logger()
settings = get_settings()


def create_app() -> FastAPI:
    """Application factory - creates and configures FastAPI app."""
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Internal AI Knowledge Platform - RAG System",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # Logging middleware (must be first to capture all requests)
    app.add_middleware(LoggingMiddleware)

    # Rate limiting middleware
    app.add_middleware(
        RateLimitMiddleware,
        max_requests=settings.RATE_LIMIT_PER_MINUTE,
        window_seconds=60,
    )

    # CORS middleware (must be last to execute first on response)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # In production, restrict to internal domains
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    app.include_router(documents.router)
    app.include_router(query.router)
    app.include_router(health.router)

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        """Catch unhandled exceptions and return structured JSON error."""
        tb = traceback.format_exc()
        logger.error(
            "unhandled_exception",
            path=request.url.path,
            method=request.method,
            error=str(exc),
            traceback=tb,
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Internal server error",
                "error": str(exc),
                "path": request.url.path,
            },
        )

    @app.on_event("startup")
    async def startup_event():
        """Initialize services on startup."""
        logger.info("application_startup", version=settings.APP_VERSION)
        # Ensure Qdrant collection exists
        await VectorStore.create_collection()
        logger.info("qdrant_collection_ready")

    @app.on_event("shutdown")
    async def shutdown_event():
        """Cleanup on shutdown."""
        logger.info("application_shutdown")

    return app


app = create_app()
