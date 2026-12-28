from collections.abc import AsyncIterator
from typing import Annotated
from uuid import uuid4

from fastapi import Depends
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from redis.asyncio import Redis, from_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

# All clients connect lazily: the app boots even if Mongo/Redis are down.
# Connections idle past POOL_RECYCLE are replaced on checkout, and when one still dies SQLAlchemy
# invalidates the pool so only that request fails. Serverless (Vercel): instances are reused but can
# be frozen between requests, so pre-ping each checkout, and DATABASE_URL points at Supabase's
# transaction pooler (:6543), which cannot hold asyncpg's prepared statements.
POOL_RECYCLE = 300
POOLER_CONNECT_ARGS = {
    "statement_cache_size": 0,
    "prepared_statement_cache_size": 0,
    # The pooler hands one server connection to many clients: asyncpg's per-connection counter
    # names (__asyncpg_stmt_1__) collide there (DuplicatePreparedStatementError), so name each one.
    "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4().hex}__",
}
engine = (
    create_async_engine(
        settings.database_url,
        pool_size=3,
        max_overflow=2,
        pool_recycle=POOL_RECYCLE,
        pool_pre_ping=True,
        connect_args=POOLER_CONNECT_ARGS,
    )
    if settings.serverless
    else create_async_engine(
        settings.database_url, pool_size=10, max_overflow=5, pool_recycle=POOL_RECYCLE
    )
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
mongo_client: AsyncMongoClient = AsyncMongoClient(settings.mongo_uri, serverSelectionTimeoutMS=2000)
# Every caller falls back when Redis fails, so a Redis that stops answering must fail too, not hang.
REDIS_TIMEOUT = 2
redis_client: Redis = from_url(
    settings.redis_url,
    decode_responses=True,
    socket_connect_timeout=REDIS_TIMEOUT,
    socket_timeout=REDIS_TIMEOUT,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(get_session)]


def get_mongo() -> AsyncDatabase:
    return mongo_client[settings.mongo_db_name]


def get_redis() -> Redis:
    return redis_client


async def close_all() -> None:
    await engine.dispose()
    await mongo_client.close()
    await redis_client.aclose()
