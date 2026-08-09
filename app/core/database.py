from collections.abc import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings


def _normalize_database_url(url: str) -> tuple[str, dict]:
    """Render (and most PaaS providers) hand out postgres:// URLs meant for psycopg2-style
    drivers. SQLAlchemy's asyncpg dialect needs postgresql+asyncpg://, and asyncpg doesn't
    understand a `sslmode` query param the way psycopg2 does -- translate it to a connect arg.
    """
    connect_args: dict = {}

    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    sslmode = query.pop("sslmode", None)
    if sslmode and sslmode != "disable":
        connect_args["ssl"] = "require"
    # libpq-only params (e.g. Neon's channel_binding=require) that asyncpg's URL parser
    # doesn't recognize and would otherwise error on.
    query.pop("channel_binding", None)

    url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return url, connect_args


settings = get_settings()
_database_url, _connect_args = _normalize_database_url(settings.database_url)

postgres_engine = create_async_engine(_database_url, pool_pre_ping=True, connect_args=_connect_args)
PostgresSession = async_sessionmaker(postgres_engine, expire_on_commit=False)

sqlite_engine = create_async_engine(f"sqlite+aiosqlite:///{settings.sqlite_fallback_path}")
SQLiteSession = async_sessionmaker(sqlite_engine, expire_on_commit=False)


async def get_postgres_session() -> AsyncGenerator[AsyncSession, None]:
    async with PostgresSession() as session:
        yield session


async def get_sqlite_session() -> AsyncGenerator[AsyncSession, None]:
    async with SQLiteSession() as session:
        yield session
