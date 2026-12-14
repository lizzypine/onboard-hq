"""A DEA question's abstention and invalid generated answer are different outcomes."""

import json

import pytest
from pydantic_ai.models.test import TestModel

from tests.test_knowledge import SCOPE
from tests.test_qa import ask_body, evidence, install_model, publish_text
from tests.test_qa_stream import frames
from tests.test_question_retention import assert_no_question_records


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "generated,expected_outcome,reason",
    [
        ("abstention", "cannot_answer", None),
        ("abstention_with_claims", "service_unavailable", "abstention_with_claims"),
        ("foreign_excerpt", "service_unavailable", "excerpt_selection"),
    ],
)
def test_dea_abstention_is_not_a_validation_failure(
    client, seeded_provider, db_url, caplog, stream, generated, expected_outcome, reason
):
    # Synthetic policy is a fixture, not a statement about real DEA forms.
    policy = "Synthetic only: Form TEST-A is used for fictional registration."
    source = publish_text(client, policy, scopes=[SCOPE | {"topic": "dea"}])
    citation = evidence(source["chunks"][0]["id"])
    output = {
        "outcome": "cannot_answer",
        "explanation": "The supplied guidance does not establish which DEA forms apply.",
    }
    if generated != "abstention":
        if generated == "foreign_excerpt":
            citation = {"excerpt_id": "private-foreign-excerpt"}
            output = {"outcome": "supported"}
        output["claims"] = [
            {"text": "private-generated-claim", "citations": [citation]}
        ]
    install_model(TestModel(custom_output_args=output))
    before = client.get(f"/providers/{seeded_provider.id}").json()
    body = ask_body(seeded_provider, "Which DEA forms are used?", mode="unified")
    response = client.post(
        "/qa/ask",
        json=body,
        headers={"Accept": "application/x-ndjson" if stream else "application/json"},
    )
    assert response.status_code == 200
    if stream:
        events = frames(response)
        assert [event["type"] for event in events] == (
            ["section", "complete"] if generated == "abstention" else ["complete"]
        )
        answer = events[-1]["answer"]
    else:
        answer = response.json()
    assert answer["outcome"] == expected_outcome
    assert answer["claims"] == []
    if generated == "abstention":
        assert answer["state"] == "completed"
        assert answer["explanation"] == output["explanation"]
        assert answer["failure_message"] is None
        assert "Ask AI generation failed" not in caplog.text
    else:
        assert answer["state"] == "failed"
        assert answer["failure_message"] == (
            "Ask AI is temporarily unavailable. Please try again in a minute."
        )
        assert "Ask AI generation failed (invalid)" in caplog.text
        assert f"reason={reason}" in caplog.text
        assert reason not in json.dumps(answer)
    assert "private-" not in caplog.text
    assert policy not in caplog.text
    assert body["question"] not in caplog.text
    assert str(body["request_id"]) not in caplog.text
    assert seeded_provider.name not in caplog.text
    assert "private-" not in response.text
    assert client.get(f"/providers/{seeded_provider.id}").json() == before
    assert_no_question_records(db_url)
