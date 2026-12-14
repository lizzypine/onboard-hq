"""Run the real app with deterministic model output, never application credentials."""

import argparse
import json
import os
from datetime import date

import httpx
import uvicorn
from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.test import TestModel

from app.agent import build_agent
from app.assistant_agent import (
    build_progress_agent,
    build_question_planner,
    get_progress_agent_factory,
    get_question_planner_factory,
)
from app.embeddings import get_embedding_client
from app.main import create_app, get_agent_factory
from app.monitoring import get_monitoring_date
from app.qa_agent import build_qa_agent, get_qa_agent_factory
from app.qa_routes import get_qa_clock
from tests.assistant_fixtures import PlanningTestModel, ProgressTestModel
from tests.database import require_disposable_database
from tests.e2e.knowledge_data import CONFLICT_QUOTE, QUOTE
from tests.knowledge_fixtures import BrokenEmbeddings, SyntheticEmbeddings


class BrowserAnswerModel(TestModel):
    def _request(self, messages, model_settings, model_request_parameters):
        prompt = json.loads(
            next(
                part.content
                for message in messages
                for part in message.parts
                if isinstance(part, UserPromptPart)
            )
        )
        self.custom_output_args = answer_for(prompt)
        return super()._request(messages, model_settings, model_request_parameters)


class BrowserEmbeddings(SyntheticEmbeddings):
    async def embed(self, texts):
        if any("Synthetic guide with an unavailable index." in text for text in texts):
            return await BrokenEmbeddings().embed(texts)
        return await super().embed(texts)


def answer_for(prompt):
    question = prompt["question"]
    if question == "Which DEA forms are used?" and any(
        "Synthetic DEA excerpt fixture." in excerpt["text"]
        for passage in prompt["passages"]
        for excerpt in passage["excerpts"]
    ):
        matches = [
            excerpt
            for passage in prompt["passages"]
            for excerpt in passage["excerpts"]
            if "Form TEST-A is used for new requests." in excerpt["text"]
        ]
        return {
            "outcome": "supported",
            "claims": [
                {
                    "text": "Fictional new requests use Form TEST-A.",
                    "citations": [{"excerpt_id": matches[1]["excerpt_id"]}],
                },
                cited_fixture(
                    prompt["passages"],
                    "The fictional exception still applies.",
                    "Exception: prior approvals retain their original conditions.",
                ),
            ],
        }
    if question == "How much CE do I personally have left?":
        return {
            "outcome": "more_information_needed",
            "missing_facts": "Initial licensure date and completed eligible courses.",
        }
    if question == "Is renewal temporarily unavailable?":
        return {"outcome": "supported", "claims": []}
    if question not in (
        "When does renewal apply?",
        "Are these renewal instructions in conflict?",
    ):
        return {
            "outcome": "cannot_answer",
            "explanation": "Individual approval is unavailable from documentation.",
        }
    claims = [
        cited_fixture(prompt["passages"], "Read the synthetic renewal note.", QUOTE)
    ]
    if "conflict" in question:
        claims.append(
            cited_fixture(
                prompt["passages"], "Two periods are described.", CONFLICT_QUOTE
            )
        )
        return {
            "outcome": "conflicting_guidance",
            "claims": claims,
            "conflict_explanation": "Ask a Manager which instruction applies.",
        }
    return {"outcome": "supported", "claims": claims}


def cited_fixture(passages, statement, quote):
    excerpt = next(e for p in passages for e in p["excerpts"] if quote in e["text"])
    return {"text": statement, "citations": [{"excerpt_id": excerpt["excerpt_id"]}]}


def output_for(scenario):
    drug = {
        "requirement": "Drug screening",
        "proposed_status": "Completed",
        "supporting_text": "Drug screening completed.",
    }
    warnings = []
    if scenario == "inferred":
        drug.update(
            proposed_status="Scheduled",
            date={"text": "on the 18th", "day": 18},
            supporting_text="Drug screening on the 18th.",
        )
    if scenario == "additional":
        drug.update(requirement="Orientation", supporting_text="Orientation completed.")
    if scenario == "failure":
        drug["proposed_status"] = " "
    if scenario == "html":
        drug["supporting_text"] = "<script>window.injected = true</script>"
    if scenario == "empty":
        return {"suggestions": [], "ambiguities": ["Insufficient information."]}
    if scenario == "warning":
        drug["proposed_status"] = "Scheduled"
        warnings = ["Scheduled date is missing."]
    suggestions = [drug]
    if scenario == "multiple":
        suggestions.append(
            {
                "requirement": "Insurance credentialing",
                "proposed_status": "Incomplete",
                "supporting_text": "Credentialing returned for missing info.",
            }
        )
    return {"suggestions": suggestions, "ambiguities": warnings}


def create_test_app(
    test_database_url: str, scenario: str, as_of: date = date(2026, 11, 11)
):
    require_disposable_database(test_database_url, None)
    os.environ["DATABASE_URL"] = test_database_url
    if os.environ.get("TEST_CHALLENGE") == "1":
        from urllib.parse import parse_qs

        from app import auth
        from app.turnstile import verify_turnstile

        def synthetic_siteverify(request):
            fields = parse_qs(request.content.decode())
            valid = fields.get("response", [""])[0].startswith("synthetic-browser-")
            return httpx.Response(200, json={"success": valid, "hostname": "127.0.0.1", "action": "demo_login"})

        async def synthetic_verifier(token, settings):
            return await verify_turnstile(token, settings, transport=httpx.MockTransport(synthetic_siteverify))

        auth.verify_turnstile = synthetic_verifier
    application = create_app()
    application.dependency_overrides[get_monitoring_date] = lambda: as_of
    output = output_for(scenario)
    application.dependency_overrides[get_agent_factory] = lambda: (
        lambda: build_agent(TestModel(custom_output_args=output))
    )
    application.dependency_overrides[get_embedding_client] = BrowserEmbeddings
    application.dependency_overrides[get_qa_clock] = lambda: lambda: as_of
    application.dependency_overrides[get_qa_agent_factory] = lambda: (
        lambda: build_qa_agent(BrowserAnswerModel())
    )
    application.dependency_overrides[get_question_planner_factory] = lambda: (
        lambda: build_question_planner(PlanningTestModel())
    )
    application.dependency_overrides[get_progress_agent_factory] = lambda: (
        lambda: build_progress_agent(ProgressTestModel())
    )
    return application


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 11, 11))
    parser.add_argument(
        "--scenario",
        default="completed",
        choices=[
            "completed",
            "inferred",
            "failure",
            "html",
            "empty",
            "warning",
            "multiple",
            "additional",
        ],
    )
    args = parser.parse_args()
    with override_allow_model_requests(False):
        uvicorn.run(
            create_test_app(os.environ["DATABASE_URL"], args.scenario, args.as_of),
            host="127.0.0.1",
            port=args.port,
            log_level="warning",
        )


if __name__ == "__main__":
    main()
