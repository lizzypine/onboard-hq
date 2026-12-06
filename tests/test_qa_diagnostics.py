"""Question failures retain actionable codes without retaining sensitive payloads."""

import asyncio

import httpx
import psycopg
import pytest

from app.database import DatabaseUnavailable
from app.embeddings import EmbeddingUnavailable, GatewayEmbeddings
from app.qa_diagnostics import log_failure
from app.rules.knowledge import KnowledgeConflict
from app.rules.qa import InvalidAnswer, resolve_licensing_citations, validate_answer
from tests.test_licensing_citation_resolution import draft_and_passages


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


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"claims": []}, "supported_without_claims"),
        ({"outcome": "cannot_answer"}, "abstention_with_claims"),
        ({"explanation": "private-generated-explanation"}, "uncited_explanation"),
        ({"missing_facts": "private-facts"}, "missing_facts_outcome"),
        ({"conflict_explanation": "private-conflict"}, "conflict_explanation_outcome"),
        (
            {"outcome": "conflicting_guidance", "conflict_explanation": "private-conflict"},
            "conflict_evidence",
        ),
    ],
)
def test_real_outcome_rejections_log_distinct_payload_free_reasons(caplog, changes, reason):
    draft, passages = draft_and_passages("ADEX is required.", start=0, end=17)
    with pytest.raises(InvalidAnswer) as caught:
        validate_answer(draft.model_copy(update=changes), passages)
    log_failure("generation", caught.value)
    assert f"reason={reason}" in caplog.text
    assert "private-" not in caplog.text
    assert "ADEX" not in caplog.text
    assert "Synthetic supported statement" not in caplog.text


@pytest.mark.parametrize(
    "text,quote,chunk_id,reason",
    [
        ("private-evidence", "private-evidence", 99, "citation_selection"),
        ("private-evidence", "private-invented", 7, "citation_quote"),
        ("private-evidence private-evidence", "private-evidence", 7, "citation_quote"),
        ("private-evidence", " ", 7, "citation_selection"),
    ],
)
def test_real_citation_rejections_log_only_fixed_check_labels(
    caplog, text, quote, chunk_id, reason
):
    draft, passages = draft_and_passages(text, quote, chunk_id=chunk_id)
    with pytest.raises(InvalidAnswer) as caught:
        resolve_licensing_citations(draft, passages)
    log_failure("generation", caught.value)
    assert f"reason={reason}" in caplog.text
    assert "private-" not in caplog.text


def test_progress_selection_rejection_is_distinct_from_licensing_failure(caplog):
    from app.assistant_models import ProgressAnswerDraft, QuestionPlan
    from app.rules.assistant import build_progress_claims
    from tests.test_assistant_rules import captured

    with pytest.raises(InvalidAnswer) as caught:
        build_progress_claims(
            captured(),
            QuestionPlan(scope="onboarding"),
            ProgressAnswerDraft(requirement_ids=[999]),
        )
    log_failure("generation", caught.value)
    assert "reason=progress_requirement_selection" in caplog.text
    assert "999" not in caplog.text
    assert "Kekoa" not in caplog.text


@pytest.mark.parametrize(
    "error",
    [
        InvalidAnswer("private-question-and-credentials"),
        InvalidAnswer(),
        InvalidAnswer({"private-token": "private-value"}),
        InvalidAnswer(["private-evidence"]),
        ValueError("A supported answer needs at least one cited claim."),
        EmbeddingUnavailable("A supported answer needs at least one cited claim."),
        InvalidAnswer("Embedding gateway is not configured."),
    ],
)
def test_unknown_or_wrong_exception_type_reasons_stay_unspecified(caplog, error):
    log_failure("generation", error)
    assert "reason=unspecified" in caplog.text
    assert "private-" not in caplog.text
    assert "A supported answer" not in caplog.text
    assert "Embedding gateway" not in caplog.text
