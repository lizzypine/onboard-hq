"""Unified QA uses request-local progress evidence without question or checklist writes."""

import asyncio
from datetime import date
from uuid import uuid4

import psycopg
from pydantic_ai.models.test import TestModel

from app.assistant_agent import (
    build_progress_agent,
    build_question_planner,
    get_progress_agent_factory,
    get_question_planner_factory,
)
from app.embeddings import get_embedding_client
from app.main import app
from tests.knowledge_fixtures import BrokenEmbeddings
from tests.test_qa import ask, ask_body


def test_progress_without_guidance_or_embeddings_is_temporary(
    client, seeded_provider, db_url
):
    app.dependency_overrides[get_embedding_client] = BrokenEmbeddings
    body = ask_body(
        seeded_provider, "Where are we with this person's onboarding?", mode="unified"
    )
    before = client.get(f"/providers/{seeded_provider.id}").json()
    answer = ask(client, body)
    assert answer["outcome"] == "supported"
    assert answer["mode"] == "unified" and answer["evidence_scope"] == "onboarding"
    assert answer["progress_captured_at"] and not answer["progress_outdated"]
    text = " ".join(item["text"] for item in answer["claims"])
    assert "2 of 5" in text and "3 remaining" in text
    assert all(item["progress_citations"] for item in answer["claims"])
    assert ask(client, body)["claims"] == answer["claims"]
    assert client.get(f"/providers/{seeded_provider.id}").json() == before
    assert ask(client, body | {"mode": "licensing"})["mode"] == "licensing"
    from tests.test_question_retention import assert_no_question_records

    assert_no_question_records(db_url)


def test_responsibility_is_unknown_without_explicit_role_evidence(
    client, seeded_provider
):
    answer = ask(
        client,
        ask_body(seeded_provider, "Is anyone holding up onboarding?", mode="unified"),
    )
    assert answer["outcome"] == "supported"
    assert "This answer does not establish a responsible person" in " ".join(
        c["text"] for c in answer["claims"]
    )


def test_mixed_question_keeps_progress_when_guidance_is_missing(
    client, seeded_provider
):
    answer = ask(
        client,
        ask_body(
            seeded_provider,
            "What is outstanding and what are the licensing steps?",
            mode="unified",
        ),
    )
    assert answer["outcome"] == "supported"
    assert answer["evidence_scope"] == "mixed" and answer["guidance_unavailable"]
    assert any(c["progress_citations"] for c in answer["claims"])


def test_new_question_uses_current_progress_instead_of_old_uuid_receipt(
    client, seeded_provider, db_url
):
    body = ask_body(seeded_provider, "What remains in onboarding?", mode="unified")
    answer = ask(client, body)
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "UPDATE requirements SET status='Completed',version=version+1 WHERE provider_id=%s AND id=%s",
            (seeded_provider.id, seeded_provider.requirements[0].id),
        )
    later = ask(client, body)
    assert later["claims"] != answer["claims"] and not later["progress_outdated"]
    assert later["progress_captured_at"] != answer["progress_captured_at"]


def test_in_flight_date_rollover_marks_only_progress_freshness(client, seeded_provider):
    from app.qa_routes import get_qa_clock

    days = iter([date(2026, 11, 11), date(2026, 11, 12)])
    app.dependency_overrides[get_qa_clock] = lambda: lambda: next(days)
    answer = ask(
        client, ask_body(seeded_provider, "What remains in onboarding?", mode="unified")
    )
    assert answer["as_of"] == "2026-11-11"
    assert answer["progress_outdated"] and not answer["outdated"]


def test_unsupported_or_ambiguous_plan_abstains_without_progress_generation(
    client, seeded_provider
):
    def fail_if_called():
        raise AssertionError("No answer generation for unsupported/unclear requests")

    app.dependency_overrides[get_progress_agent_factory] = lambda: fail_if_called
    for scope in ("unsupported", "clarification"):
        app.dependency_overrides[get_question_planner_factory] = lambda scope=scope: (
            lambda: build_question_planner(
                TestModel(
                    custom_output_args={
                        "scope": scope,
                        "reason": "clarify_question",
                    }
                )
            )
        )
        answer = ask(
            client, ask_body(seeded_provider, "Do something unrelated.", mode="unified")
        )
        assert answer["outcome"] == "cannot_answer" and not answer["claims"]


def test_invalid_invented_handoff_fails_without_writes_or_replay(
    client, seeded_provider
):
    model = TestModel(
        custom_output_args={
            "handoffs": [
                {
                    "evidence_id": 9999,
                    "requirement_id": seeded_provider.requirements[0].id,
                    "actor": "Invented",
                    "role": "HR",
                    "quote": "Invented HR",
                    "start": 0,
                    "end": 11,
                }
            ]
        }
    )
    app.dependency_overrides[get_progress_agent_factory] = lambda: (
        lambda: build_progress_agent(model)
    )
    body = ask_body(
        seeded_provider, "Who is responsible for onboarding?", mode="unified"
    )
    answer = ask(client, body)
    assert answer["outcome"] == "service_unavailable" and not answer["claims"]
    assert ask(client, body)["claims"] == answer["claims"]


def test_unified_outbound_stages_release_the_only_database_connection(
    db_url, seeded_provider
):
    from app.assistant import ask_unified
    from app.database import create_pool
    from app.qa_agent import build_qa_agent
    from app.qa_models import AskRequest
    from app.repository.qa import QARepository

    async def scenario():
        pool = create_pool(db_url)
        calls = []

        class CheckedModel(TestModel):
            async def request(self, messages, model_settings, model_request_parameters):
                async with pool.connection(timeout=1) as conn:
                    assert await (await conn.execute("SELECT 1")).fetchone()
                calls.append(True)
                return await super().request(
                    messages, model_settings, model_request_parameters
                )

        planner = CheckedModel(custom_output_args={"scope": "onboarding"})
        progress = CheckedModel(custom_output_args={})
        async with pool:
            await pool.resize(0, 1)
            request = AskRequest(
                request_id=uuid4(),
                provider_id=seeded_provider.id,
                question="What remains?",
                mode="unified",
            )
            arguments = (
                QARepository(pool),
                request,
                BrokenEmbeddings(),
                lambda: build_qa_agent(
                    TestModel(custom_output_args={"outcome": "cannot_answer"})
                ),
                lambda: build_question_planner(planner),
                lambda: build_progress_agent(progress),
                lambda: date(2026, 11, 11),
            )
            answer = await ask_unified(*arguments)
            assert answer.outcome == "supported" and len(calls) == 2
            assert (await ask_unified(*arguments)).claims == answer.claims
            assert len(calls) == 4

    asyncio.run(scenario())


def test_named_handoff_is_retained_as_reported_with_exact_update_evidence(
    client, seeded_provider
):
    quote = "Sam in HR is waiting for the drug screening result."
    response = client.post(
        "/updates/analyze",
        json={
            "request_id": str(uuid4()),
            "provider_id": seeded_provider.id,
            "update_text": quote,
        },
    )
    assert response.status_code == 200
    answer = ask(
        client,
        ask_body(seeded_provider, "Who is responsible for onboarding?", mode="unified"),
    )
    assert answer["outcome"] == "supported"
    report = next(c for c in answer["claims"] if "Sam" in c["text"])
    assert "Unreviewed" in report["text"] and quote in report["text"]
    citation = report["progress_citations"][0]
    assert citation["update_id"] == response.json()["id"]
    assert quote in citation["quote"] and citation["review_state"] == "unreviewed"


def test_invalid_planner_reason_reaches_terminal_failure_instead_of_processing(
    client, seeded_provider
):
    model = TestModel(custom_output_args={"scope": "clarification", "reason": " "})
    app.dependency_overrides[get_question_planner_factory] = lambda: (
        lambda: build_question_planner(model)
    )
    body = ask_body(seeded_provider, "Please clarify this.", mode="unified")
    answer = ask(client, body)
    assert answer["state"] == "failed" and answer["outcome"] == "service_unavailable"
    assert ask(client, body)["claims"] == answer["claims"]


def test_mixed_policy_quotes_cannot_rewrite_progress_or_attribute_a_person(
    client, seeded_provider
):
    import json

    from pydantic_ai.messages import UserPromptPart

    from tests.test_qa import publish_text

    quote = "Submit the application."
    publish_text(client, text=quote)

    class PolicyModel(TestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            prompt = json.loads(
                next(
                    part.content
                    for message in messages
                    for part in message.parts
                    if isinstance(part, UserPromptPart)
                )
            )
            passage = next(p for p in prompt["passages"] if quote in p["text"])
            start = passage["text"].index(quote)
            self.custom_output_args = {
                "licensing": {
                    "outcome": "supported",
                    "citations": [
                        {
                            "chunk_id": passage["chunk_id"],
                            "quote": quote,
                            "start": start,
                            "end": start + len(quote),
                        }
                    ],
                }
            }
            return await super().request(
                messages, model_settings, model_request_parameters
            )

    app.dependency_overrides[get_progress_agent_factory] = lambda: (
        lambda: build_progress_agent(PolicyModel())
    )
    answer = ask(
        client,
        ask_body(
            seeded_provider,
            "What is outstanding and what are the licensing steps?",
            mode="unified",
        ),
    )
    assert answer["outcome"] == "supported" and not answer["guidance_unavailable"]
    text = " ".join(c["text"] for c in answer["claims"])
    assert "2 of 5" in text and "Quoted licensing guidance" in text and quote in text
    assert "Sam" not in text
    assert any(c["citations"] for c in answer["claims"])


def test_rejected_clause_is_not_endorsed_by_another_requirements_approved_review(
    client, seeded_provider, extraction_model, db_url
):
    drug_text = "Sam in HR is waiting for the drug screening result."
    insurance_text = "Insurance credentialing is pending."
    extraction_model.custom_output_args = {
        "suggestions": [
            {
                "requirement": "Drug screening",
                "proposed_status": "Pending",
                "supporting_text": drug_text,
            },
            {
                "requirement": "Insurance credentialing",
                "proposed_status": "Pending",
                "supporting_text": insurance_text,
            },
        ],
        "ambiguities": [],
    }
    response = client.post(
        "/updates/analyze",
        json={
            "request_id": str(uuid4()),
            "provider_id": seeded_provider.id,
            "update_text": drug_text + " " + insurance_text,
        },
    )
    assert response.status_code == 200
    for suggestion in response.json()["suggestions"]:
        action = (
            "reject" if suggestion["requirement"] == "Drug screening" else "approve"
        )
        reviewed = client.post(
            f"/suggestions/{suggestion['id']}/review",
            headers={"X-Demo-Role": "manager"},
            json={"action": action},
        )
        assert reviewed.status_code == 200
    answer = ask(
        client,
        ask_body(seeded_provider, "Who is responsible for onboarding?", mode="unified"),
    )
    assert answer["outcome"] == "supported"
    assert "Sam" not in " ".join(c["text"] for c in answer["claims"])
    from app.database import create_pool
    from app.qa_models import AskRequest
    from app.repository.qa import QARepository

    async def read_events():
        async with create_pool(db_url) as pool:
            context = await QARepository(pool).capture(
                AskRequest(**ask_body(seeded_provider, mode="unified")),
                date(2026, 11, 11),
            )
            return [
                (e.kind, e.review_state, e.attribution_text)
                for e in context.progress.evidence
            ]

    events = asyncio.run(read_events())
    assert ("update", "unreviewed", None) in events
    assert ("review", "rejected", None) in events
    assert ("review", "approved", insurance_text) in events
