"""Unified agents use bounded structured contracts and expose no tools."""

import asyncio

from pydantic_ai.models.test import TestModel


def test_question_planner_has_no_tools_and_returns_structured_scope():
    from app.assistant_agent import build_question_planner

    async def check():
        model = TestModel(
            custom_output_args={"scope": "onboarding", "responsibility_requested": True}
        )
        result = await build_question_planner(model).run(
            "Who is holding up onboarding?"
        )
        assert result.output.scope == "onboarding"
        assert result.output.responsibility_requested
        assert model.last_model_request_parameters.function_tools == []

    asyncio.run(check())


def test_progress_agent_selects_facts_instead_of_inventing_numeric_prose():
    from app.assistant_agent import build_progress_agent

    async def check():
        model = TestModel(custom_output_args={"requirement_ids": [2], "handoffs": []})
        result = await build_progress_agent(model).run("Describe captured evidence.")
        assert result.output.requirement_ids == [2]
        assert model.last_model_request_parameters.function_tools == []

    asyncio.run(check())
