"""
Database engine and session management.
Compatible with SQLAlchemy 1.4+ and 2.0+.
"""
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

try:
    from sqlalchemy.orm import DeclarativeBase
    class Base(DeclarativeBase):
        pass
except ImportError:
    from sqlalchemy.orm import declarative_base
    Base = declarative_base()

from src.config import get_settings


def get_engine():
    settings = get_settings()
    url = settings.database_url
    is_sqlite = url.startswith("sqlite")
    kwargs = dict(echo=settings.app_env == "development")
    if is_sqlite:
        kwargs.update(connect_args={"check_same_thread": False})
    else:
        kwargs.update(pool_pre_ping=True, pool_size=10, max_overflow=20)
    return create_async_engine(url, **kwargs)


def get_session_factory(engine=None):
    if engine is None:
        engine = get_engine()
    try:
        from sqlalchemy.ext.asyncio import async_sessionmaker
        return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    except ImportError:
        return sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db():
    """Create all tables."""
    from src.models import application, audit, decision, review  # noqa: F401
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    """FastAPI dependency for database sessions."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
