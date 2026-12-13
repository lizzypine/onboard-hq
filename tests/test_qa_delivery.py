"""Licensing stream validation never publishes incomplete or qualified fragments."""

import asyncio
import json
from datetime import date
from uuid import uuid4

import pytest
from pydantic_ai.models.test import TestModel
from pydantic_ai.models.test import TestStreamedResponse as SyntheticStreamedResponse

from app.database import create_pool
from app.qa import ask_question
from app.qa_agent import build_qa_agent
from app.qa_models import AskRequest
from app.repository.qa import QARepository
from tests.auth_fixtures import operator_access
from tests.knowledge_fixtures import SyntheticEmbeddings
from tests.test_qa import evidence, publish_text


def fragmented_response(snapshots, outcome):
    class FragmentedResponse(SyntheticStreamedResponse):
        async def _get_event_iterator(self):
            part = self._structured_response.parts[0]
            encoded = json.dumps(part.args)
            split = encoded.index('"Checked licensing statement 2"') + 10
            for index, chunk in enumerate([encoded[:split], encoded[split:]]):
                if index:
                    assert not snapshots, (
                        "A later supported claim may qualify an earlier rule."
                    )
                event = self._parts_manager.handle_tool_call_delta(
                    vendor_part_id=0,
                    tool_name=part.tool_name if index == 0 else None,
                    args=chunk,
                    tool_call_id=part.tool_call_id if index == 0 else None,
                )
                if event:
                    yield event

    return FragmentedResponse


@pytest.mark.parametrize(
    "outcome", ["supported", "more_information_needed", "conflicting_guidance"]
)
def test_licensing_partial_claims_wait_for_exact_evidence_and_qualifications(
    client, seeded_provider, db_url, monkeypatch, outcome
):
    policy = "Synthetic only: Applicants must complete the course. Renewals are exempt."
    version = publish_text(client, text=policy)
    ref = evidence(version["chunks"][0]["id"])
    claims = [
        {"text": f"Checked licensing statement {i}", "citations": [ref]}
        for i in range(3)
    ]
    claims[0]["text"] = "Applicants must complete the course."
    claims[1]["text"] = "Renewals are exempt."
    output = {"outcome": outcome, "claims": claims}
    if outcome == "more_information_needed":
        output["missing_facts"] = "The initial licensure date."
    if outcome == "conflicting_guidance":
        # Final validation requires two distinct spans; the deliberately missing
        # second position must fail without publishing one side as guidance.
        output["conflict_explanation"] = "Ask a Manager to resolve this."
    snapshots = []

    monkeypatch.setattr(
        "pydantic_ai.models.test.TestStreamedResponse",
        fragmented_response(snapshots, outcome),
    )

    async def scenario():
        async with create_pool(db_url) as pool:
            await pool.resize(0, 1)

            async def publish(answer):
                async with pool.connection(timeout=1) as conn:
                    assert await (await conn.execute("SELECT 1")).fetchone()
                snapshots.append(answer)

            request = AskRequest(
                request_id=uuid4(),
                provider_id=seeded_provider.id,
                question="When is ADEX required?",
            )
            answer = await ask_question(
                QARepository(pool, operator_access(pool)),
                request,
                SyntheticEmbeddings(),
                lambda: build_qa_agent(TestModel(custom_output_args=output)),
                lambda: date(2026, 11, 11),
                publish=publish,
            )
            if outcome == "conflicting_guidance":
                assert answer.outcome == "service_unavailable"
            else:
                assert answer.outcome == outcome
                assert len(answer.claims) == 3
                assert len(snapshots) == 1 and len(snapshots[0].claims) == 3

    asyncio.run(scenario())


def test_invalid_complete_citation_never_becomes_a_streamed_claim(
    client, seeded_provider, db_url
):
    publish_text(client)
    ref = evidence(999999)
    output = {
        "outcome": "supported",
        "claims": [{"text": "Invented", "citations": [ref]}] * 2,
    }

    async def scenario():
        async with create_pool(db_url) as pool:

            async def publish(answer):
                pytest.fail("An invalid span was published")

            result = await ask_question(
                QARepository(pool, operator_access(pool)),
                AskRequest(
                    request_id=uuid4(), provider_id=seeded_provider.id, question="ADEX?"
                ),
                SyntheticEmbeddings(),
                lambda: build_qa_agent(TestModel(custom_output_args=output)),
                lambda: date(2026, 11, 11),
                publish=publish,
            )
            assert result.outcome == "service_unavailable"

    asyncio.run(scenario())


def test_question_diagnostics_include_only_stage_and_category(caplog):
    from pydantic_ai.exceptions import ModelTimeoutError

    from app.qa_diagnostics import log_failure

    log_failure(
        "planning",
        ModelTimeoutError(
            "synthetic-model",
            "Synthetic question, credential and evidence must not be logged",
        ),
    )
    assert "planning failed (timeout)" in caplog.text
    assert "Synthetic question" not in caplog.text


@pytest.mark.parametrize("category", ["connection", "timeout", "invalid"])
def test_production_generation_errors_have_distinct_payload_free_categories(
    caplog, category
):
    from pydantic_ai.exceptions import ModelConnectionError, ModelTimeoutError

    from app.qa_diagnostics import log_failure
    from app.rules.qa import InvalidAnswer

    error = {
        "connection": ModelConnectionError("synthetic-model", "secret payload"),
        "timeout": ModelTimeoutError("synthetic-model", "secret payload"),
        "invalid": InvalidAnswer("secret payload"),
    }[category]
    log_failure("generation", error)
    assert f"({category})" in caplog.text
    assert "secret payload" not in caplog.text


@pytest.mark.parametrize("category", ["connection", "timeout"])
def test_embedding_transport_category_is_preserved_without_original_payload(
    monkeypatch, caplog, category
):
    import httpx

    from app.embeddings import EmbeddingUnavailable, GatewayEmbeddings
    from app.qa_diagnostics import log_failure

    monkeypatch.delenv("DISABLE_EMBEDDING_REQUESTS")
    monkeypatch.setenv("LLM_API_GATEWAY", "https://synthetic.invalid/v1")
    monkeypatch.setenv("LLM_API_TOKEN", "synthetic-token")
    client_type = httpx.AsyncClient

    def fail(request):
        error = httpx.ConnectError if category == "connection" else httpx.ReadTimeout
        raise error("secret embedding input and credential", request=request)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **options: client_type(transport=httpx.MockTransport(fail), **options),
    )
    with pytest.raises(EmbeddingUnavailable) as caught:
        asyncio.run(GatewayEmbeddings().embed(["synthetic input"]))
    log_failure("retrieval", caught.value)
    assert f"({category})" in caplog.text
    assert "secret embedding" not in caplog.text
    assert "secret embedding" not in str(caught.value)
