"""New Ask AI requests must never leave question-owned database records."""

import psycopg
import pytest
from pydantic_ai.models.test import TestModel

from tests.test_qa import (
    ask,
    ask_body,
    evidence,
    install_model,
    publish_text,
    supported,
)

QUESTION_TABLES = (
    "qa_runs",
    "qa_run_topics",
    "qa_corpus_versions",
    "qa_retrieved_chunks",
    "qa_claims",
    "qa_citations",
    "qa_progress_snapshots",
    "qa_progress_requirements",
    "qa_progress_evidence",
    "qa_question_plans",
    "qa_progress_citations",
)


def assert_no_question_records(db_url):
    with psycopg.connect(db_url) as conn:
        for table in QUESTION_TABLES:
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), (
                table
            )


@pytest.mark.parametrize(
    "mode,question",
    [
        ("licensing", "When is ADEX required?"),
        ("unified", "What remains in onboarding?"),
        ("unified", "What is outstanding and what are the licensing steps?"),
    ],
)
def test_answers_are_temporary_and_leave_no_question_records(
    client, seeded_provider, db_url, mode, question
):
    version = publish_text(client)
    install_model(
        TestModel(custom_output_args=supported(evidence(version["chunks"][0]["id"])))
    )
    body = ask_body(seeded_provider, question, mode=mode)
    answer = ask(client, body)
    assert answer["outcome"] == "supported"
    assert_no_question_records(db_url)
    assert answer["request_id"] == body["request_id"]
    assert "id" not in answer
    for path in (
        f"/qa/requests/{body['request_id']}",
        "/qa/1",
        f"/providers/{seeded_provider.id}/answers",
    ):
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("mode", ["licensing", "unified"])
def test_abstentions_leave_no_question_records(client, seeded_provider, db_url, mode):
    # A type mismatch abstains before outbound generation in either mode.
    answer = ask(
        client,
        ask_body(seeded_provider, "What does a Dental Hygienist need?", mode=mode),
    )
    assert answer["outcome"] == "cannot_answer"
    assert_no_question_records(db_url)


@pytest.mark.parametrize("mode", ["licensing", "unified"])
def test_outbound_failure_leaves_no_question_records(
    client, seeded_provider, db_url, mode
):
    from app.embeddings import get_embedding_client
    from app.main import app
    from tests.knowledge_fixtures import BrokenEmbeddings

    publish_text(client)
    app.dependency_overrides[get_embedding_client] = BrokenEmbeddings
    answer = ask(client, ask_body(seeded_provider, mode=mode))
    assert answer["outcome"] == "service_unavailable"
    assert_no_question_records(db_url)


def test_progress_change_during_generation_warns_using_exact_temporary_snapshot(
    client, seeded_provider, db_url
):
    from app.assistant_agent import build_progress_agent, get_progress_agent_factory
    from app.main import app

    drug = next(r for r in seeded_provider.requirements if r.name == "Drug screening")

    class ConcurrentEditModel(TestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            with psycopg.connect(db_url) as conn:
                conn.execute(
                    "UPDATE requirements SET status='Completed',version=version+1 WHERE id=%s",
                    (drug.id,),
                )
            return await super().request(
                messages, model_settings, model_request_parameters
            )

    app.dependency_overrides[get_progress_agent_factory] = lambda: (
        lambda: build_progress_agent(ConcurrentEditModel(custom_output_args={}))
    )
    answer = ask(
        client, ask_body(seeded_provider, "What remains in onboarding?", mode="unified")
    )
    assert answer["progress_outdated"] and not answer["outdated"]
    assert "2 of 5" in " ".join(claim["text"] for claim in answer["claims"])
    quotes = [
        ref["quote"]
        for claim in answer["claims"]
        for ref in claim["progress_citations"]
    ]
    assert any("Saved status: Scheduled" in quote for quote in quotes)
    assert_no_question_records(db_url)


@pytest.mark.parametrize(
    "question,unavailable",
    [
        ("What remains in onboarding?", False),
        ("What is outstanding and what are the licensing steps?", True),
    ],
)
def test_progress_available_during_licensing_content_outage(
    client, seeded_provider, db_url, monkeypatch, question, unavailable
):
    from app.database import DatabaseUnavailable

    publish_text(client)
    content_reads = []

    async def unavailable_content(*args):
        content_reads.append(True)
        raise DatabaseUnavailable("Source content cannot be read.")

    monkeypatch.setattr("app.repository.qa.snapshot_of", unavailable_content)
    answer = ask(client, ask_body(seeded_provider, question, mode="unified"))
    assert answer["outcome"] == "supported"
    assert answer["guidance_unavailable"] is unavailable
    assert "2 of 5" in " ".join(claim["text"] for claim in answer["claims"])
    assert len(content_reads) == (1 if unavailable else 0)
    assert_no_question_records(db_url)
