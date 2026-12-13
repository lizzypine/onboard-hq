"""Delivery and response-ordering regressions found in the final review."""

import asyncio
from html.parser import HTMLParser
from uuid import uuid4

from starlette.responses import StreamingResponse

from app.auth_models import SessionAccess
from app.auth_routes import logout
from app.auth_stream import SessionStreamingResponse
from app.login_page import LOGIN_PAGE
from app.rules.auth import AuthenticationRequired


def test_native_login_fallback_never_submits_credentials_in_a_url():
    class Forms(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag == "form":
                self.form = dict(attrs)
    parsed = Forms()
    parsed.feed(LOGIN_PAGE)
    assert parsed.form.get("method", "get").lower() == "post"
    assert parsed.form.get("action") == "/auth/login"


def test_delayed_logout_response_cannot_expire_a_newer_cookie(monkeypatch):
    calls = []
    class Sessions:
        def __init__(self, pool):
            pass
        async def logout(self, access):
            calls.append(access.context_id)
    monkeypatch.setattr("app.auth_routes.SessionRepository", Sessions)
    access = SessionAccess(session_id=1, context_id=uuid4(), workspace_id=1, kind="demo", demo_generation=1)
    response = asyncio.run(logout(access, None))
    assert calls == [access.context_id]
    assert "set-cookie" not in response.headers
    assert b'"demo_data_removed":true' in response.body


def test_queued_private_stream_data_is_checked_at_actual_delivery():
    async def scenario():
        revoked = False
        sent = []
        async def events():
            nonlocal revoked
            revoked = True
            yield b"private queued frame\n"
        async def validate():
            if revoked:
                raise AuthenticationRequired("Revoked")
        async def send(message):
            sent.append(message)
        async def receive():
            await asyncio.Future()
        response = SessionStreamingResponse(StreamingResponse(events()), validate, interval_seconds=60)
        await response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)
        assert not any(m.get("body") for m in sent)
    asyncio.run(scenario())
