"""Whole-branch review regressions at actual model and HTTP boundaries."""

from contextlib import nullcontext
from uuid import uuid4

import pytest
from pydantic_ai.models.test import TestModel
from pydantic_ai.models.test import TestStreamedResponse as SyntheticStreamedResponse

from app.agent import build_agent
from app.assistant_agent import (
    build_progress_agent,
    build_question_planner,
    get_progress_agent_factory,
    get_question_planner_factory,
)
from app.database import create_pool
from app.embeddings import get_embedding_client
from app.main import get_agent_factory
from app.qa_agent import build_qa_agent, get_qa_agent_factory
from app.repository.demo_control import set_demo_enabled
from tests.assistant_fixtures import PlanningTestModel, ProgressTestModel
from tests.demo_fixtures import demo_client, selected_demo_provider
from tests.knowledge_fixtures import SyntheticEmbeddings
from tests.test_demo_protection_integration import install_progress_models
from tests.test_qa import evidence, publish_text, supported


class LengthModel(TestModel):
    def _request(self, messages, model_settings, model_request_parameters):
        result = super()._request(messages, model_settings, model_request_parameters)
        result.finish_reason = "length"
        return result


class LengthStream(SyntheticStreamedResponse):
    async def _get_event_iterator(self):
        async for event in super()._get_event_iterator():
            yield event
        self.finish_reason = "length"


@pytest.mark.parametrize("kind", ["demo", "permanent"])
def test_schema_valid_truncated_extraction_is_not_a_demo_suggestion(
    monkeypatch, db_url, seeded_provider, client, kind
):
    output = {
        "suggestions": [
            {
                "requirement": "Drug screening",
                "proposed_status": "Completed",
                "supporting_text": "Drug screening completed.",
            }
        ]
    }
    context = (
        demo_client(monkeypatch, db_url) if kind == "demo" else nullcontext(client)
    )
    with context as target:
        target.app.dependency_overrides[get_agent_factory] = lambda: (
            lambda: build_agent(LengthModel(custom_output_args=output))
        )
        provider = selected_demo_provider(target)
        response = target.post(
            "/updates/analyze",
            json={
                "request_id": str(uuid4()),
                "provider_id": provider["id"],
                "update_text": "Drug screening completed.",
            },
        )
        if kind == "demo":
            assert response.status_code == 502, response.text
            saved = target.get(f"/providers/{provider['id']}/updates").json()[0]
            assert saved["processing_state"] == "failed"
            assert saved["failure_category"] == "model"
            assert saved["suggestions"] == []
        else:
            assert response.status_code == 200, response.text
            saved = response.json()
            assert saved["processing_state"] == "completed"
            assert len(saved["suggestions"]) == 1


@pytest.mark.parametrize("stage", ["planning", "progress", "licensing"])
@pytest.mark.parametrize("stream", [False, True])
def test_schema_valid_truncated_question_stage_never_publishes_generated_claims(
    monkeypatch, db_url, seeded_provider, client, stage, stream
):
    source = publish_text(client)
    monkeypatch.setattr("pydantic_ai.models.test.TestStreamedResponse", LengthStream)
    with demo_client(monkeypatch, db_url) as demo:
        install_progress_models(demo)
        demo.app.dependency_overrides[get_embedding_client] = SyntheticEmbeddings
        if stage == "planning":
            demo.app.dependency_overrides[get_question_planner_factory] = lambda: (
                lambda: build_question_planner(
                    LengthModel(custom_output_args={"scope": "onboarding"})
                )
            )
        elif stage == "progress":
            demo.app.dependency_overrides[get_progress_agent_factory] = lambda: (
                lambda: build_progress_agent(
                    LengthModel(custom_output_args={"requirement_ids": []})
                )
            )
        else:
            demo.app.dependency_overrides[get_qa_agent_factory] = lambda: (
                lambda: build_qa_agent(
                    LengthModel(
                        custom_output_args=supported(
                            evidence(source["chunks"][0]["id"])
                        )
                    )
                )
            )
        provider = selected_demo_provider(demo)
        headers = {"Accept": "application/x-ndjson"} if stream else {}
        response = demo.post(
            "/qa/ask",
            headers=headers,
            json={
                "request_id": str(uuid4()),
                "provider_id": provider["id"],
                "question": "When is ADEX required?"
                if stage == "licensing"
                else "What remains in onboarding?",
                "mode": "licensing" if stage == "licensing" else "unified",
            },
        )
        assert response.status_code == 200, response.text
        if stream:
            import json

            frames = [json.loads(line) for line in response.text.splitlines()]
            answer = frames[-1]["answer"]
            assert not any("ADEX is required." in str(frame) for frame in frames)
        else:
            answer = response.json()
        assert answer["outcome"] == "service_unavailable"
        assert answer["claims"] == []


@pytest.mark.parametrize("scope", ["onboarding", "mixed", "licensing"])
@pytest.mark.parametrize("revoke_after", ["planning", "embedding"])
def test_revoked_json_question_cannot_start_a_later_billable_stage(
    monkeypatch, db_url, seeded_provider, client, scope, revoke_after
):
    publish_text(client)
    calls = []

    async def revoke():
        async with create_pool(db_url) as pool:
            await set_demo_enabled(pool, enabled=False)

    class Planner(PlanningTestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            result = await super().request(
                messages, model_settings, model_request_parameters
            )
            if revoke_after == "planning":
                await revoke()
            return result

    class Progress(ProgressTestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            calls.append("generation")
            return await super().request(
                messages, model_settings, model_request_parameters
            )

    class Licensing(TestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            calls.append("generation")
            return await super().request(
                messages, model_settings, model_request_parameters
            )

    class Embeddings(SyntheticEmbeddings):
        async def embed(self, texts):
            calls.append("embedding")
            vectors = await super().embed(texts)
            if revoke_after == "embedding":
                await revoke()
            return vectors

    with demo_client(monkeypatch, db_url) as demo:
        demo.app.dependency_overrides[get_question_planner_factory] = lambda: (
            lambda: build_question_planner(Planner())
        )
        demo.app.dependency_overrides[get_progress_agent_factory] = lambda: (
            lambda: build_progress_agent(Progress())
        )
        demo.app.dependency_overrides[get_qa_agent_factory] = lambda: (
            lambda: build_qa_agent(
                Licensing(custom_output_args={"outcome": "cannot_answer"})
            )
        )
        demo.app.dependency_overrides[get_embedding_client] = Embeddings
        question = {
            "onboarding": "What remains in onboarding?",
            "mixed": "What is outstanding and what are the licensing steps?",
            "licensing": "When is ADEX required?",
        }[scope]
        response = demo.post(
            "/qa/ask",
            json={
                "request_id": str(uuid4()),
                "provider_id": selected_demo_provider(demo)["id"],
                "question": question,
                "mode": "unified",
            },
        )
        if scope == "onboarding" and revoke_after == "embedding":
            # Pure progress never embeds, so there was no revocation trigger.
            assert response.status_code == 200
            assert calls == ["generation"]
        else:
            assert response.status_code == 401, response.text
            assert calls == ([] if revoke_after == "planning" else ["embedding"])


def test_capacity_denial_has_only_an_allowlisted_operational_event(caplog):
    from app.auth_errors import auth_error
    from app.demo_models import DemoCapacityUnavailable

    with caplog.at_level("INFO"):
        response = auth_error(DemoCapacityUnavailable())
    assert response.status_code == 503
    assert any(
        record.getMessage() == "Demo request denied code=demo_capacity"
        for record in caplog.records
    )
