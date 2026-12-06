"""Question failures retain actionable codes without retaining sensitive payloads."""

import asyncio

import httpx
import psycopg
import pytest

from app.database import DatabaseUnavailable
from app.embeddings import EmbeddingUnavailable, GatewayEmbeddings
from app.qa_diagnostics import log_failure
from app.rules.knowledge import KnowledgeConflict


@pytest.mark.parametrize("status", [401, 403, 404, 429, 503])
def test_embedding_http_status_survives_sanitized_wrapper(monkeypatch, caplog, status):
    monkeypatch.delenv("DISABLE_EMBEDDING_REQUESTS")
    monkeypatch.setenv("LLM_API_GATEWAY", "https://synthetic.invalid/v1")
    monkeypatch.setenv("LLM_API_TOKEN", "private-synthetic-token")
    client_type = httpx.AsyncClient

    def respond(request):
        return httpx.Response(status, json={"error": "private-provider-payload"})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **options: client_type(transport=httpx.MockTransport(respond), **options),
    )
    with pytest.raises(EmbeddingUnavailable) as caught:
        asyncio.run(GatewayEmbeddings().embed(["private-question-text"]))
    log_failure("retrieval", caught.value)
    assert "error=EmbeddingUnavailable" in caplog.text
    assert "cause=HTTPStatusError" in caplog.text
    assert f"http_status={status}" in caplog.text
    assert "private-" not in caplog.text
    assert "synthetic.invalid" not in caplog.text


def test_database_sqlstate_survives_sanitized_wrapper(caplog):
    try:
        try:
            raise psycopg.errors.UndefinedColumn("private-evidence-and-connection")
        except psycopg.Error:
            raise DatabaseUnavailable("private-wrapper-message") from None
    except DatabaseUnavailable as error:
        log_failure("retrieval", error)
    assert "error=DatabaseUnavailable" in caplog.text
    assert "cause=UndefinedColumn" in caplog.text
    assert "sqlstate=42703" in caplog.text
    assert "private-" not in caplog.text


def test_embedding_space_mismatch_is_distinct_from_gateway_failure(caplog):
    log_failure("retrieval", KnowledgeConflict("private-configuration-details"))
    assert "error=KnowledgeConflict" in caplog.text
    assert "http_status=None" in caplog.text
    assert "private-" not in caplog.text


@pytest.mark.parametrize(
    "message,reason",
    [
        ("Embedding gateway is not configured.", "gateway_configuration"),
        ("Invalid embedding configuration.", "embedding_configuration"),
        ("Embedding requests are disabled.", "embedding_disabled"),
        ("Invalid embedding batch from embedding service.", "embedding_shape"),
        ("Published guidance has no index evidence.", "empty_index"),
        ("private-question-token-provider-message", "unspecified"),
    ],
)
def test_only_known_embedding_reasons_are_logged(caplog, message, reason):
    log_failure("retrieval", EmbeddingUnavailable(message))
    assert f"reason={reason}" in caplog.text
    assert "private-" not in caplog.text


def test_fifth_exception_is_outside_diagnostic_bound(caplog):
    outer = RuntimeError("private-outer")
    second = ValueError("private-second")
    third = KeyError("private-third")
    fourth = TypeError("private-fourth")
    request = httpx.Request("POST", "https://synthetic.invalid/embeddings")
    fifth = httpx.HTTPStatusError(
        "private-fifth", request=request, response=httpx.Response(401)
    )
    outer.__cause__ = second
    second.__cause__ = third
    third.__cause__ = fourth
    fourth.__cause__ = fifth
    log_failure("retrieval", outer)
    assert "cause=TypeError" in caplog.text
    assert "HTTPStatusError" not in caplog.text
    assert "http_status=None" in caplog.text
    assert "private-" not in caplog.text


def test_exception_chain_is_bounded_and_invalid_sqlstate_is_not_logged(caplog):
    class InvalidState(psycopg.Error):
        sqlstate = "private-credential"

    outer = DatabaseUnavailable("private-outer-message")
    inner = InvalidState("private-inner-message")
    outer.__cause__ = inner
    inner.__cause__ = outer
    log_failure("retrieval", outer)
    assert "sqlstate=None" in caplog.text
    assert "private-" not in caplog.text
