"""POST /batch: several GETs as the caller, in one request."""

import httpx
import pytest


async def test_batch_answers_like_separate_requests(client, auth):
    paths = ["/services", "/stats/overview", "/services/999/graph", "/vulnerabilities?page=0"]
    r = await client.post("/batch", json={"paths": paths}, headers=auth)
    assert r.status_code == 200
    items = r.json()["data"]
    assert [i["status"] for i in items] == [200, 200, 404, 422]
    for path, item in zip(paths, items):
        alone = await client.get(path, headers=auth)
        assert (item["status"], item["body"]) == (alone.status_code, alone.json())


async def test_batch_does_not_bypass_authentication(client):
    r = await client.post("/batch", json={"paths": ["/services", "/me"]})
    assert [i["status"] for i in r.json()["data"]] == [401, 401]


async def test_batch_cannot_nest_and_does_not_forward_other_headers(client, auth, monkeypatch):
    captured, get = [], httpx.AsyncClient.get

    async def spy(self, *args, **kwargs):
        captured.append(kwargs["headers"])
        return await get(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "get", spy)
    sent = {**auth, "X-Cron-Secret": "x"}
    r = await client.post("/batch", json={"paths": ["/batch"]}, headers=sent)
    assert r.json()["data"][0]["status"] == 405
    await client.post("/batch", json={"paths": ["/me"]}, headers=sent)
    names = {k.lower() for k in captured[-1]}
    assert "x-cron-secret" not in names and "authorization" in names


@pytest.mark.parametrize("paths", [["/services/"]])
async def test_batch_body_that_is_not_json(client, auth, paths):
    r = await client.post("/batch", json={"paths": paths}, headers=auth)
    assert r.json()["data"][0]["status"] == 307


@pytest.mark.parametrize("paths", [[], ["services"], ["/a b"], ["/services"] * 11])
async def test_batch_422(client, auth, paths):
    assert (await client.post("/batch", json={"paths": paths}, headers=auth)).status_code == 422
