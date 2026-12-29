"""Several reads in one request.

A dashboard page needs two or three endpoints. Sent separately they can each land on a different,
still starting serverless instance; sent together they share one instance, one connection and one
start-up wait.
"""

import asyncio
import json
from typing import Annotated

import httpx
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.schemas.common import Envelope

router = APIRouter(tags=["batch"])

Path = Annotated[str, Field(pattern=r"^/[^\s#]*$", max_length=2000)]
# The only headers a read depends on: who is asking, from where, and the id that ties the logs together.
FORWARDED = ("authorization", "x-forwarded-for", "x-request-id")


class BatchIn(BaseModel):
    paths: list[Path] = Field(min_length=1, max_length=10)


class BatchItem(BaseModel):
    status: int
    body: dict[str, object]


@router.post("/batch", response_model=Envelope[list[BatchItem]])
async def batch(body: BatchIn, request: Request) -> Response:
    """GET every path as the caller. Each one goes through the whole app, so authentication, rate
    limits and caching are exactly those of a separate request."""
    headers = {k: v for k in FORWARDED if (v := request.headers.get(k))}
    peer = (request.client.host, request.client.port) if request.client else ("127.0.0.1", 0)
    transport = httpx.ASGITransport(app=request.app, client=peer)
    async with httpx.AsyncClient(transport=transport, base_url="http://batch", timeout=None) as c:
        found = await asyncio.gather(*(c.get(p, headers=headers) for p in body.paths))
    # Routes answer with a JSON envelope: pass it on without decoding it again. Anything else
    # (an empty redirect, say) is replaced, or it would break the JSON of the whole batch.
    items = ",".join(
        f'{{"status":{r.status_code},"body":{r.text if r.text and r.headers.get("content-type", "").startswith("application/json") else json.dumps({"data": None, "error": f"HTTP {r.status_code}"})}}}'
        for r in found
    )
    return Response(f'{{"data":[{items}],"error":null}}', media_type="application/json")
