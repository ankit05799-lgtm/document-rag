from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
import structlog

logger = structlog.get_logger()


class APIKeyAuthMiddleware(BaseHTTPMiddleware):
    """
    Middleware to enforce API key authentication on protected routes.

    Skips authentication for:
    - Health check endpoint (/health)
    - OpenAPI docs (/docs, /redoc)
    - OpenAPI schema (/openapi.json)
    """

    def __init__(self, app, api_key_header: str = "X-API-Key", valid_keys: list = None):
        super().__init__(app)
        self.api_key_header = api_key_header
        self.valid_keys = set(valid_keys or [])

    async def dispatch(self, request: Request, call_next) -> Response:
        # Skip auth for public endpoints
        path = request.url.path
        public_paths = {"/health", "/docs", "/redoc", "/openapi.json"}
        if request.method == "OPTIONS" or path in public_paths or path.startswith("/openapi") or path.startswith("/docs") or path.startswith("/redoc"):
            return await call_next(request)

        # If no valid keys are configured, skip auth (development mode)
        if not self.valid_keys:
            request.state.api_key = request.headers.get(self.api_key_header, "dev")
            return await call_next(request)

        # Check API key
        api_key = request.headers.get(self.api_key_header)

        if not api_key:
            logger.warning("api_key_missing", path=path, client=request.client.host if request.client else None)
            return Response(
                content='{"detail": "API key required. Provide it in the X-API-Key header."}',
                status_code=403,
                media_type="application/json",
            )

        if api_key not in self.valid_keys:
            logger.warning("api_key_invalid", path=path, client=request.client.host if request.client else None)
            return Response(
                content='{"detail": "Invalid API key."}',
                status_code=403,
                media_type="application/json",
            )

        # Add API key to request state for downstream use
        request.state.api_key = api_key

        return await call_next(request)
