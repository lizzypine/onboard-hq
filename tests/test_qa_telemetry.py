"""Full Ask AI traces through real request paths, with offline model/export guards."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import logfire
import pytest
from pydantic_ai.models.test import TestModel

from app.qa_models import AskRequest
from tests.telemetry_fixtures import ReportedUsageModel
from tests.test_qa import ask_body, evidence, install_model, publish_text, supported
from tests.test_qa_stream import frames
from tests.test_question_retention import assert_no_question_records


@pytest.fixture
def traced_client(offline_telemetry, client):
    return client, offline_telemetry


def roots(exporter):
    return [s for s in finished(exporter) if s.name == "Ask AI request"]


def finished(exporter):
    # Logfire's raw test exporter also sees provisional live-view notifications.
    return [
        s
        for s in exporter.exported_spans
        if s.attributes.get("logfire.span_type") != "pending_span"
    ]


def attributes(span, name):
    value = span.attributes[name]
    return json.loads(value) if isinstance(value, str) else value


def test_login_and_unrelated_routes_emit_no_telemetry(traced_client):
    client, exporter = traced_client
    assert client.get("/login").status_code == 200
    assert client.get("/providers").status_code == 200
    assert (
        client.post(
            "/auth/login", json={"username": "synthetic-login-name"}
        ).status_code
        == 422
    )
    assert finished(exporter) == []


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("mode", ["licensing", "unified"])
def test_full_policy_trace_links_model_evidence_and_checked_answer(
    traced_client, seeded_provider, db_url, caplog, stream, mode
):
    client, exporter = traced_client
    policy = "ADEX is required. Synthetic retained evidence."
    source = publish_text(client, policy)
    install_model(
        ReportedUsageModel(
            custom_output_args=supported(evidence(source["chunks"][0]["id"]))
        )
    )
    body = ask_body(seeded_provider, mode=mode)
    response = client.post(
        "/qa/ask",
        json=body,
        headers={"Accept": "application/x-ndjson" if stream else "application/json"},
    )
    assert response.status_code == 200
    answer = frames(response)[-1]["answer"] if stream else response.json()
    assert answer["outcome"] == "supported"
    [root] = roots(exporter)
    assert attributes(root, "ask_ai.request")["question"] == body["question"]
    assert attributes(root, "ask_ai.answer") == answer
    assert root.attributes["ask_ai.state"] == "completed"
    spans = finished(exporter)
    assert all(s.context.trace_id == root.context.trace_id for s in spans), [
        (s.name, s.context.trace_id, s.parent.span_id if s.parent else None)
        for s in spans
    ]
    names = {s.name for s in spans}
    assert {
        "Ask AI retrieval",
        "Ask AI embedding",
        "Ask AI validation",
        "Ask AI finalization",
    } <= names
    model_spans = [
        s for s in spans if s.attributes.get("gen_ai.operation.name") == "chat"
    ]
    assert len(model_spans) == (2 if mode == "unified" else 1)
    assert all(s.parent is not None for s in model_spans)
    assert any(
        s.attributes.get("gen_ai.usage.output_tokens", 0) > 0 for s in model_spans
    )
    if stream:
        assert any(
            s.attributes.get("gen_ai.usage.output_tokens") == 17 for s in model_spans
        )
    serialized = json.dumps(exporter.exported_spans_as_dict())
    assert "ask_ai_licensing" in serialized
    assert policy in serialized
    assert "Answer licensing documentation questions" in serialized
    assert "ADEX is required." in serialized
    assert body["question"] not in caplog.text
    assert policy not in caplog.text
    assert_no_question_records(db_url)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("invalid", ["schema", "citation"])
def test_rejected_output_is_inspectable_without_changing_public_failure(
    traced_client, seeded_provider, db_url, stream, invalid
):
    client, exporter = traced_client
    publish_text(client)
    generated = (
        {"outcome": "invented_outcome", "explanation": "Synthetic rejected response"}
        if invalid == "schema"
        else supported({"excerpt_id": "synthetic-foreign-excerpt"})
    )
    install_model(TestModel(custom_output_args=generated))
    response = client.post(
        "/qa/ask",
        json=ask_body(seeded_provider, mode="unified"),
        headers={"Accept": "application/x-ndjson" if stream else "application/json"},
    )
    answer = frames(response)[-1]["answer"] if stream else response.json()
    assert answer["outcome"] == "service_unavailable"
    assert (
        answer["failure_message"]
        == "Ask AI is temporarily unavailable. Please try again in a minute."
    )
    [root] = roots(exporter)
    assert root.attributes["ask_ai.state"] == "failed"
    serialized = json.dumps(exporter.exported_spans_as_dict())
    assert (
        "invented_outcome" if invalid == "schema" else "synthetic-foreign-excerpt"
    ) in serialized
    assert (
        "literal_error" if invalid == "schema" else "excerpt_selection"
    ) in serialized
    assert "Traceback" not in serialized
    assert_no_question_records(db_url)


def test_progress_trace_contains_saved_snapshot_without_licensing_calls(
    traced_client, seeded_provider, db_url
):
    client, exporter = traced_client
    response = client.post(
        "/qa/ask",
        json=ask_body(seeded_provider, "What remains in onboarding?", mode="unified"),
    )
    assert response.json()["outcome"] == "supported"
    serialized = json.dumps(exporter.exported_spans_as_dict())
    assert "ask_ai_planner" in serialized
    assert "ask_ai_progress" in serialized
    assert "ask_ai_licensing" not in serialized
    assert "Ask AI embedding" not in serialized
    assert seeded_provider.name in serialized
    assert "monitoring" in serialized
    progress_inputs = [
        str(s.attributes.get("gen_ai.input.messages", ""))
        for s in finished(exporter)
        if s.attributes.get("gen_ai.operation.name") == "chat"
    ]
    assert any(
        "Insurance credentialing" in value and "Drug screening" in value
        for value in progress_inputs
    )
    assert_no_question_records(db_url)


@pytest.mark.parametrize("clarification", [False, True])
def test_non_answer_outcomes_do_not_invent_model_or_embedding_work(
    traced_client, seeded_provider, db_url, clarification
):
    from app.assistant_agent import build_question_planner, get_question_planner_factory
    from app.main import app

    client, exporter = traced_client
    if clarification:
        app.dependency_overrides[get_question_planner_factory] = lambda: (
            lambda: build_question_planner(
                TestModel(
                    custom_output_args={
                        "scope": "clarification",
                        "responsibility_requested": False,
                        "reason": "clarify_question",
                    }
                )
            )
        )
    response = client.post(
        "/qa/ask",
        json=ask_body(
            seeded_provider,
            "Synthetic request needing context?",
            mode="unified" if clarification else "licensing",
        ),
    )
    assert response.json()["outcome"] == "cannot_answer"
    [root] = roots(exporter)
    assert root.attributes["ask_ai.state"] == "completed"
    spans = finished(exporter)
    assert len(
        [s for s in spans if s.attributes.get("gen_ai.operation.name") == "chat"]
    ) == int(clarification)
    assert "Ask AI embedding" not in {s.name for s in spans}
    assert attributes(root, "ask_ai.answer")["explanation"]
    assert_no_question_records(db_url)


def test_extraction_agent_remains_outside_content_capture(
    offline_telemetry, update_request
):
    from app.agent import build_agent, extract_update
    from app.telemetry import configure_telemetry

    assert configure_telemetry()
    agent = build_agent(TestModel(custom_output_args={"suggestions": []}))
    asyncio.run(extract_update(update_request, agent))
    assert finished(offline_telemetry) == []


def test_concurrent_question_content_has_distinct_trace_contexts(
    traced_client, seeded_provider
):
    client, exporter = traced_client
    source = publish_text(client)
    install_model(
        TestModel(custom_output_args=supported(evidence(source["chunks"][0]["id"])))
    )

    def ask(question):
        response = client.post(
            "/qa/ask", json=ask_body(seeded_provider, question, mode="unified")
        )
        assert response.status_code == 200

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(
            executor.map(
                ask, ["When is ADEX required? alpha", "When is ADEX required? beta"]
            )
        )
    traces = roots(exporter)
    assert len(traces) == 2
    assert len({s.context.trace_id for s in traces}) == 2
    assert {attributes(s, "ask_ai.request")["question"] for s in traces} == {
        "When is ADEX required? alpha",
        "When is ADEX required? beta",
    }
    assert all(s.attributes["ask_ai.state"] == "completed" for s in traces)
    for root in traces:
        related = [
            s for s in finished(exporter) if s.context.trace_id == root.context.trace_id
        ]
        assert (
            len(
                [
                    s
                    for s in related
                    if s.attributes.get("gen_ai.operation.name") == "chat"
                ]
            )
            == 2
        )
        text = json.dumps([dict(s.attributes) for s in related])
        own = attributes(root, "ask_ai.request")["question"]
        other = (
            "When is ADEX required? beta"
            if own.endswith("alpha")
            else "When is ADEX required? alpha"
        )
        assert own in text
        assert other not in text


def test_native_agent_messages_scrub_configured_credentials(
    offline_telemetry, monkeypatch
):
    from app.assistant_agent import build_question_planner
    from app.telemetry import configure_telemetry

    credential = "opaque-native-request-credential-6789"
    monkeypatch.setenv("LLM_API_TOKEN", credential)
    assert configure_telemetry()
    model = TestModel(
        custom_output_args={"scope": "licensing", "responsibility_requested": False}
    )
    asyncio.run(build_question_planner(model).run(f"Synthetic question {credential}"))
    spans = offline_telemetry.exported_spans_as_dict()
    assert spans
    serialized = json.dumps(spans)
    assert "Synthetic question" in serialized
    assert credential not in serialized


def test_cancelled_producer_closes_root_without_completed_answer(offline_telemetry):
    from app.qa_stream import stream_answer
    from app.qa_telemetry import question_trace
    from app.telemetry import configure_telemetry

    assert configure_telemetry()
    request = AskRequest(
        request_id=uuid4(), provider_id=1, question="Synthetic cancellation"
    )

    async def exercise():
        started = asyncio.Event()

        async def operation(publish):
            with question_trace(request):
                started.set()
                await asyncio.Event().wait()

        response = stream_answer(operation, request)
        pending = asyncio.create_task(anext(response.body_iterator))
        await asyncio.wait_for(started.wait(), timeout=2)
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        await response.body_iterator.aclose()

    asyncio.run(exercise())
    [root] = roots(offline_telemetry)
    assert root.end_time is not None
    assert root.attributes["ask_ai.state"] == "cancelled"
    assert "ask_ai.answer" not in root.attributes


def test_exporter_failure_does_not_break_actual_answer(
    traced_client, seeded_provider, monkeypatch
):
    client, _ = traced_client

    def broken(*args, **kwargs):
        raise RuntimeError("synthetic telemetry unavailable")

    monkeypatch.setattr(logfire, "span", broken)
    response = client.post("/qa/ask", json=ask_body(seeded_provider))
    assert response.status_code == 200
    assert response.json()["outcome"] == "cannot_answer"
