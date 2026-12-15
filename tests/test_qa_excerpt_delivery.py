"""Licensing and mixed delivery use supplied IDs, with no generated quote arithmetic."""

import json

import pytest
from pydantic_ai.models.test import TestModel

from app.assistant_agent import build_progress_agent, get_progress_agent_factory
from app.main import app
from tests.assistant_fixtures import user_prompt
from tests.test_knowledge import SCOPE
from tests.test_qa import ask_body, evidence, install_model, publish_text
from tests.test_qa_stream import frames
from tests.test_question_retention import assert_no_question_records

POLICY = (
    "Synthetic only: Use TEST-A for new requests.\n"
    "Use TEST-A for new requests.\n"
    "Use TEST-B for renewals.\n"
    "Exception: existing approvals follow their original conditions."
)

FRAGMENTED_POLICY = (
    "Synthetic only: Initial applications require TEST-A.\n"
    "Renewals require TEST-B.\n"
    "Include the reference number.\n"
    "Use the current form.\n"
    "Keep a copy of the form.\n"
    "Check the applicable period.\n"
    "Follow the form instructions.\n"
    "Ask a Manager about unclear applicability.\n"
    "Exception: existing approvals retain their original conditions."
)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("mode", ["licensing", "unified"])
@pytest.mark.parametrize("whole_passage", [False, True])
def test_fragmented_policy_keeps_exception_in_one_bounded_citation(
    client, seeded_provider, db_url, stream, mode, whole_passage
):
    version = publish_text(client, FRAGMENTED_POLICY, scopes=[SCOPE | {"topic": "dea"}])
    chunk_id = version["chunks"][0]["id"]
    refs = (
        [evidence(chunk_id)]
        if whole_passage
        else [evidence(chunk_id, part=index) for index in range(1, 10)]
    )
    model = TestModel(
        custom_output_args={
            "outcome": "supported",
            "claims": [
                {
                    "text": "Follow the synthetic form rules; existing approvals retain their original conditions.",
                    "citations": refs,
                }
            ],
        }
    )
    install_model(model)
    before = client.get(f"/providers/{seeded_provider.id}").json()
    response = client.post(
        "/qa/ask",
        json=ask_body(seeded_provider, "Which DEA forms are used?", mode=mode),
        headers={"Accept": "application/x-ndjson" if stream else "application/json"},
    )
    assert response.status_code == 200
    if stream:
        events = frames(response)
        assert events[-1]["type"] == "complete"
        if not whole_passage:
            assert not any(event["type"] == "section" for event in events)
        answer = events[-1]["answer"]
    else:
        answer = response.json()
    if whole_passage:
        assert answer["state"] == "completed"
        assert answer["outcome"] == "supported"
        citation = answer["claims"][0]["citations"][0]
        assert len(answer["claims"][0]["citations"]) == 1
        assert citation["quote"] == FRAGMENTED_POLICY
        assert citation["quote"] == version["text"][
            citation["char_start"] : citation["char_end"]
        ]
        assert citation["version_id"] == version["id"]
        assert citation["source_checksum"] == version["checksum"]
    else:
        assert answer["state"] == "failed"
        assert answer["outcome"] == "service_unavailable"
        assert answer["claims"] == []
    assert client.get(f"/providers/{seeded_provider.id}").json() == before
    assert_no_question_records(db_url)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("scope", ["licensing", "unified", "mixed"])
def test_dea_question_selects_exact_repeated_excerpts_with_exception(
    client, seeded_provider, db_url, stream, scope
):
    version = publish_text(client, POLICY, scopes=[SCOPE | {"topic": "dea"}])
    chunk_id = version["chunks"][0]["id"]
    refs = [evidence(chunk_id, part=index) for index in (2, 3, 4)]
    claims = [
        {"text": text, "citations": [ref]}
        for text, ref in zip(
            [
                "Synthetic new request form is TEST-A.",
                "Synthetic renewal form is TEST-B.",
                "Existing approvals keep their original conditions.",
            ],
            refs,
        )
    ]
    calls = 0

    class SelectionModel(TestModel):
        def _request(self, messages, model_settings, model_request_parameters):
            nonlocal calls
            calls += 1
            prompt = user_prompt(messages)
            passage = next(p for p in prompt["passages"] if p["chunk_id"] == chunk_id)
            assert "".join(e["text"] for e in passage["excerpts"]) == POLICY
            assert passage["whole_excerpt_id"] == f"p{chunk_id}-whole"
            supplied = {e["excerpt_id"] for e in passage["excerpts"]}
            assert {ref["excerpt_id"] for ref in refs} <= supplied
            assert model_request_parameters.function_tools == []
            return super()._request(messages, model_settings, model_request_parameters)

    output = (
        {"licensing": {"outcome": "supported", "citations": refs}}
        if scope == "mixed"
        else {"outcome": "supported", "claims": claims}
    )
    model = SelectionModel(custom_output_args=output)
    if scope == "mixed":
        app.dependency_overrides[get_progress_agent_factory] = lambda: (
            lambda: build_progress_agent(model)
        )
    else:
        install_model(model)
    before = client.get(f"/providers/{seeded_provider.id}").json()
    question = (
        "What is outstanding and which DEA forms are used?"
        if scope == "mixed"
        else "Which DEA forms are used?"
    )
    body = ask_body(
        seeded_provider,
        question,
        mode="licensing" if scope == "licensing" else "unified",
    )
    response = client.post(
        "/qa/ask",
        json=body,
        headers={"Accept": "application/x-ndjson" if stream else "application/json"},
    )
    assert response.status_code == 200
    if stream:
        events = frames(response)
        assert events[-1]["type"] == "complete"
        assert any(e["type"] == "section" for e in events)
        answer = events[-1]["answer"]
    else:
        answer = response.json()
    assert answer["outcome"] == "supported"
    citations = [ref for claim in answer["claims"] for ref in claim["citations"]]
    assert [ref["quote"] for ref in citations] == [
        "Use TEST-A for new requests.\n",
        "Use TEST-B for renewals.\n",
        "Exception: existing approvals follow their original conditions.",
    ]
    assert citations[0]["char_start"] == POLICY.index(
        "Use TEST-A", POLICY.index("Use TEST-A") + 1
    )
    for ref in citations:
        assert ref["quote"] == version["text"][ref["char_start"] : ref["char_end"]]
        assert ref["version_id"] == version["id"]
        assert ref["source_checksum"] == version["checksum"]
    assert "excerpt_id" not in json.dumps(answer)
    assert calls == 1
    assert client.get(f"/providers/{seeded_provider.id}").json() == before
    assert_no_question_records(db_url)
