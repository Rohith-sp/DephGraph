import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import httpx
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException

from app.config import settings
from app.database import close_all
from app.limiter import RateLimitMiddleware
from app.models.mongo import ensure_indexes
from app.observability import (
    RequestContextMiddleware,
    configure_logging,
    configure_sentry,
)
from app.routers import (
    alerts,
    batch,
    clusters,
    health,
    ingest,
    internal,
    me,
    pr_gate,
    remediation,
    runtime,
    services,
    stats,
    teams,
    vulnerabilities,
)
from app.services import pr_gate_engine

configure_logging()
configure_sentry()
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    log.info("startup", environment=settings.environment)
    # Not awaited: the indexes nearly always exist, and the first visitor is waiting for this start.
    indexes = asyncio.create_task(ensure_indexes())
    yield
    indexes.cancel()
    with suppress(asyncio.CancelledError):
        await indexes
    await pr_gate_engine.close_groq()
    await close_all()


app = FastAPI(title="DephGraph API", lifespan=lifespan, openapi_url=settings.openapi_url)
# add_middleware: last added is outermost, so CORS headers also land on 429/500 responses
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _err(status: int, msg: str) -> JSONResponse:
    return JSONResponse({"data": None, "error": msg}, status_code=status)


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    return _err(exc.status_code, str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
    return _err(422, msg)


# Postgres text cannot hold NUL (jsonb: 22P05): whichever endpoint sent it, the input is at fault
_NUL_SQLSTATES = {"22021", "22P05"}


@app.exception_handler(DBAPIError)
async def database_error(_: Request, exc: DBAPIError) -> JSONResponse:
    if getattr(exc.orig, "sqlstate", None) in _NUL_SQLSTATES:
        return _err(422, "Text must not contain NUL or other unstorable characters")
    raise exc  # RequestContextMiddleware logs it and answers 500


@app.exception_handler(httpx.HTTPError)
async def upstream_error(_: Request, exc: httpx.HTTPError) -> JSONResponse:
    log.warning("upstream_failed", error=str(exc))
    return _err(502, "Upstream service unavailable")


for r in (
    health,
    ingest,
    services,
    vulnerabilities,
    remediation,
    stats,
    internal,
    me,
    clusters,
    pr_gate,
    runtime,
    alerts,
    teams,
    batch,
):
    app.include_router(r.router)
