"""Bounded server verification and production fail-closed configuration."""

import asyncio
import hashlib
import json

import httpx
import pytest
from pydantic import SecretStr


def settings():
    from app.demo_config import DemoSettings

    return DemoSettings(
        site_key="synthetic-site-key",
        secret_key=SecretStr("private-synthetic-secret"),
        expected_hostname="testserver",
        disabled=False,
    )


@pytest.mark.parametrize("token", [None, "", "x" * 2049])
def test_missing_or_oversized_token_never_contacts_siteverify(token):
    from app.turnstile import DemoChallengeInvalid, verify_turnstile

    def forbidden(request):
        raise AssertionError("Invalid tokens cannot contact Siteverify")

    with pytest.raises(DemoChallengeInvalid):
        asyncio.run(
            verify_turnstile(
                SecretStr(token) if token is not None else None,
                settings(),
                transport=httpx.MockTransport(forbidden),
            )
        )


def test_valid_result_returns_only_digest_and_omits_visitor_ip():
    from app.turnstile import verify_turnstile

    seen = []
    token = "x" * 2048

    def handle(request):
        seen.append(request)
        assert "remoteip" not in request.content.decode()
        return httpx.Response(
            200,
            json={"success": True, "hostname": "testserver", "action": "demo_login"},
        )

    result = asyncio.run(
        verify_turnstile(
            SecretStr(token), settings(), transport=httpx.MockTransport(handle)
        )
    )
    assert result.model_dump() == {
        "token_digest": hashlib.sha256(token.encode()).digest()
    }
    assert len(seen) == 1


@pytest.mark.parametrize(
    "body,status",
    [
        (b"not json", 200),
        (b'{"success":"true","hostname":"testserver","action":"demo_login"}', 200),
        (b"{}", 503),
        (b"[]", 200),
        (b"x" * 8193, 200),
    ],
)
def test_malformed_or_unavailable_dependency_is_generic(body, status, caplog):
    from app.turnstile import DemoChallengeUnavailable, verify_turnstile

    def handle(request):
        return httpx.Response(status, content=body)

    with pytest.raises(DemoChallengeUnavailable) as error:
        asyncio.run(
            verify_turnstile(
                SecretStr("private-synthetic-token"),
                settings(),
                transport=httpx.MockTransport(handle),
            )
        )
    assert "private-synthetic" not in str(error.value) + caplog.text


def test_chunked_response_enforces_exact_8192_byte_bound():
    from app.turnstile import DemoChallengeUnavailable, verify_turnstile

    class Chunks(httpx.AsyncByteStream):
        def __init__(self, body):
            self.body = body

        async def __aiter__(self):
            for start in range(0, len(self.body), 137):
                yield self.body[start : start + 137]

    base = {
        "success": True,
        "hostname": "testserver",
        "action": "demo_login",
        "padding": "",
    }
    encoded = json.dumps(base).encode()
    for size in (8192, 8193):
        body = json.dumps({**base, "padding": "x" * (size - len(encoded))}).encode()
        assert len(body) == size
        transport = httpx.MockTransport(
            lambda request, body=body: httpx.Response(200, stream=Chunks(body))
        )
        if size == 8192:
            assert (
                asyncio.run(
                    verify_turnstile(
                        SecretStr("synthetic-token"), settings(), transport=transport
                    )
                )
                is not None
            )
        else:
            with pytest.raises(DemoChallengeUnavailable):
                asyncio.run(
                    verify_turnstile(
                        SecretStr("synthetic-token"), settings(), transport=transport
                    )
                )


def test_total_timeout_has_no_automatic_retry(monkeypatch):
    from app import turnstile

    calls = []

    async def handle(request):
        calls.append(1)
        await asyncio.sleep(1)
        return httpx.Response(
            200,
            json={"success": True, "hostname": "testserver", "action": "demo_login"},
        )

    assert turnstile.VERIFY_SECONDS == 5
    monkeypatch.setattr(turnstile, "VERIFY_SECONDS", 0.01)
    with pytest.raises(turnstile.DemoChallengeUnavailable):
        asyncio.run(
            turnstile.verify_turnstile(
                SecretStr("synthetic-token"),
                settings(),
                transport=httpx.MockTransport(handle),
            )
        )
    assert len(calls) == 1


@pytest.mark.parametrize(
    "environment", ["production", " PRODUCTION ", "staging", "", "typo"]
)
def test_local_bypass_cannot_disable_challenge_outside_development(
    monkeypatch, environment
):
    from app.auth_config import AuthConfigurationError
    from app.demo_config import load_demo_settings

    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("APP_ORIGIN", "https://testserver")
    monkeypatch.setenv("TURNSTILE_DISABLED", "true")
    with pytest.raises(AuthConfigurationError):
        load_demo_settings()


def test_explicit_development_bypass_needs_no_keys(monkeypatch):
    from app.demo_config import load_demo_settings

    monkeypatch.setenv("APP_ENV", " DEVELOPMENT ")
    monkeypatch.setenv("TURNSTILE_DISABLED", "true")
    assert load_demo_settings().disabled


@pytest.mark.parametrize(
    "name,value",
    [
        ("TURNSTILE_SITE_KEY", ""),
        ("TURNSTILE_SECRET_KEY", ""),
        ("TURNSTILE_EXPECTED_HOSTNAME", "wrong.invalid"),
        ("TURNSTILE_EXPECTED_HOSTNAME", "https://testserver/path"),
        ("TURNSTILE_SITE_KEY", "<script>bad</script>"),
    ],
)
def test_invalid_configuration_fails_closed(monkeypatch, name, value):
    from app.auth_config import AuthConfigurationError
    from app.demo_config import load_demo_settings

    monkeypatch.setenv("TURNSTILE_DISABLED", "false")
    monkeypatch.setenv("APP_ORIGIN", "https://testserver")
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "synthetic-site-key")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "private-synthetic-secret")
    monkeypatch.setenv("TURNSTILE_EXPECTED_HOSTNAME", "testserver")
    monkeypatch.setenv(name, value)
    with pytest.raises(AuthConfigurationError):
        load_demo_settings()


def test_login_markup_escapes_only_public_configuration():
    from app.login_page import render_login_page

    markup = render_login_page('"><script>synthetic</script>')
    assert "&quot;&gt;&lt;script&gt;synthetic&lt;/script&gt;" in markup
    assert "<script>synthetic</script>" not in markup
