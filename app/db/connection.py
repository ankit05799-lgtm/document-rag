from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool
from app.config import get_settings

settings = get_settings()

# Convert sync URL to async URL (postgresql:// -> postgresql+asyncpg://)
DATABASE_URL = settings.DATABASE_URL.replace(
    "postgresql://", "postgresql+asyncpg://"
)

# Base class for SQLAlchemy models
Base = declarative_base()

# Engine and session factory (lazy-initialized)
_engine = None
_AsyncSessionLocal = None


def _get_engine():
    """Get or create the async engine (lazy initialization)."""
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            DATABASE_URL,
            pool_size=settings.DATABASE_POOL_SIZE,
            max_overflow=settings.DATABASE_MAX_OVERFLOW,
            pool_pre_ping=True,
            echo=settings.DEBUG,
        )
    return _engine


def _get_session_factory():
    """Get or create the async session factory (lazy initialization)."""
    global _AsyncSessionLocal
    if _AsyncSessionLocal is None:
        _AsyncSessionLocal = async_sessionmaker(
            _get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
            autocommit=False,
        )
    return _AsyncSessionLocal


# Expose engine for Alembic and other tools that need it at module level
# This is a property-like access pattern
class _EngineProxy:
    """Proxy that returns the actual engine on attribute access."""

    def __getattr__(self, name):
        return getattr(_get_engine(), name)

    def connect(self, *args, **kwargs):
        return _get_engine().connect(*args, **kwargs)

    def begin(self, *args, **kwargs):
        return _get_engine().begin(*args, **kwargs)

    def execute(self, *args, **kwargs):
        return _get_engine().execute(*args, **kwargs)


engine = _EngineProxy()


async def get_db() -> AsyncSession:
    """Dependency to get async database session."""
    factory = _get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# Expose the session factory for use outside of FastAPI dependencies
AsyncSessionLocal = _get_session_factory
