"""Bound actual demo mutation bytes before JSON decoding without buffering streams."""

import asyncio
import json

import pytest
from starlette.requests import ClientDisconnect

from app.demo_http import buffer_demo_body
from tests.demo_fixtures import (
    demo_client,
    demo_counts,
    provider_payload,
    selected_demo_provider,
)


@pytest.mark.parametrize("length,status", [(65536, 201), (65537, 413)])
def test_chunked_demo_body_limit_before_decode(
    monkeypatch, db_url, seeded_provider, length, status
):
    with demo_client(monkeypatch, db_url) as client:
        selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        data = json.dumps(provider_payload(client)).encode()
        data += b" " * (length - len(data))
        response = client.post(
            "/providers",
            content=iter([data[:100], data[100:]]),
            headers={"Content-Type": "application/json"},
        )
        assert "content-length" not in response.request.headers
        assert response.status_code == status, response.text
        if status == 413:
            assert demo_counts(db_url, workspace) == before


def test_oversized_invalid_json_is_rejected_before_decoder(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        response = client.post(
            "/providers",
            content=iter([b"!" * 65537]),
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 413
        assert response.json()["code"] == "demo_body_limit"


def test_permanent_body_retains_existing_behavior(client, seeded_provider):
    data = json.dumps(provider_payload(client)).encode()
    data += b" " * (65537 - len(data))
    response = client.post(
        "/providers",
        content=iter([data]),
        headers={"Content-Type": "application/json", "X-Demo-Role": "manager"},
    )
    assert response.status_code == 201, response.text


def test_buffer_delivers_exact_body_then_original_disconnect():
    async def scenario():
        messages = [
            {"type": "http.request", "body": b'{"n":', "more_body": True},
            {"type": "http.request", "body": b"1}", "more_body": False},
            {"type": "http.disconnect"},
        ]

        async def receive():
            return messages.pop(0)

        replay = await buffer_demo_body({"type": "http"}, receive)
        assert await replay() == {
            "type": "http.request",
            "body": b'{"n":1}',
            "more_body": False,
        }
        assert await replay() == {"type": "http.disconnect"}

    asyncio.run(scenario())


def test_disconnected_body_cannot_reach_json_decoding():
    async def scenario():
        async def receive():
            return {"type": "http.disconnect"}

        with pytest.raises(ClientDisconnect):
            await buffer_demo_body({"type": "http"}, receive)

    asyncio.run(scenario())
