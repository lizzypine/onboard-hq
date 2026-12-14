"""Demo generation is bounded and request-local, including injected models."""

import asyncio

import pytest
from pydantic_ai.models.test import TestModel

from app.agent import build_agent
from app.assistant_agent import build_progress_agent, build_question_planner
from app.database import create_pool
from app.demo_models import DemoOutputInvalid
from app.qa_agent import build_qa_agent
from app.updates import process_update


@pytest.mark.parametrize(
    "builder",
    [build_agent, build_qa_agent, build_question_planner, build_progress_agent],
)
def test_all_builders_apply_only_request_local_token_ceiling(
    db_url, seeded_provider, builder
):
    from app.demo_ai import demo_ai_scope
    from app.generation_limits import apply_demo_generation_limits
    from tests.test_demo_ai_races import new_access, reserve

    async def scenario():
        async with create_pool(db_url) as pool:
            access = await new_access(pool)
            lease = await reserve(pool, access)
            settings = {"openai_reasoning_effort": "none"}
            assert apply_demo_generation_limits(settings) is settings
            async with demo_ai_scope(pool, lease):
                assert builder(TestModel()).model_settings["max_tokens"] == 8192
                merged = apply_demo_generation_limits(settings)
                assert merged == {"openai_reasoning_effort": "none", "max_tokens": 8192}

                async def owner():
                    async with demo_ai_scope(pool, None):
                        assert builder(TestModel()).model_settings is None

                await asyncio.create_task(owner())
                assert builder(TestModel()).model_settings["max_tokens"] == 8192
            assert builder(TestModel()).model_settings is None
            assert settings == {"openai_reasoning_effort": "none"}

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "output",
    [
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Completed",
                    "supporting_text": "Synthetic",
                }
            ]
            * 51
        },
        {"ambiguities": ["Synthetic"] * 51},
        {"ambiguities": ["x" * 501]},
        {
            "suggestions": [
                {
                    "requirement": "x" * 151,
                    "proposed_status": "Completed",
                    "supporting_text": "Synthetic",
                }
            ]
        },
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "x" * 101,
                    "supporting_text": "Synthetic",
                }
            ]
        },
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Completed",
                    "supporting_text": "x" * 4001,
                }
            ]
        },
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Scheduled",
                    "supporting_text": "Synthetic",
                    "date": {"text": "x" * 4001},
                }
            ]
        },
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Completed",
                    "supporting_text": "Synthetic",
                }
            ]
            * 2
        },
    ],
)
def test_invalid_demo_output_fails_instead_of_partial_suggestions(
    db_url, seeded_provider, update_request, output
):
    from app.demo_ai import demo_ai_scope
    from tests.test_demo_ai_races import new_access, reserve

    async def scenario():
        async with create_pool(db_url) as pool:
            lease = await reserve(pool, await new_access(pool))
            async with demo_ai_scope(pool, lease):
                with pytest.raises(DemoOutputInvalid):
                    await process_update(
                        update_request,
                        build_agent(TestModel(custom_output_args=output)),
                    )

    asyncio.run(scenario())


def test_unknown_requirement_still_warns_and_owner_output_contract_is_unchanged(
    db_url, seeded_provider, update_request
):
    from app.demo_ai import demo_ai_scope
    from tests.test_demo_ai_races import new_access, reserve

    output = {
        "suggestions": [
            {
                "requirement": "Synthetic unmatched requirement",
                "proposed_status": "Completed",
                "supporting_text": "Synthetic",
            }
        ]
    }

    async def scenario():
        async with create_pool(db_url) as pool:
            lease = await reserve(pool, await new_access(pool))
            async with demo_ai_scope(pool, lease):
                result = await process_update(
                    update_request, build_agent(TestModel(custom_output_args=output))
                )
                assert result.suggestions == []
                assert result.ambiguities
            large = {"ambiguities": ["x" * 501]}
            result = await process_update(
                update_request, build_agent(TestModel(custom_output_args=large))
            )
            assert result.ambiguities == ["x" * 501]

    asyncio.run(scenario())


def test_clock_skew_cannot_extend_ninety_second_operation():
    from datetime import UTC, datetime, timedelta

    from app.demo_ai import remaining_demo_seconds
    from app.demo_models import DemoAiLease

    lease = DemoAiLease(
        workspace_id=1,
        slot_id=1,
        generation=1,
        operation_deadline=datetime.now(UTC) + timedelta(minutes=10),
    )
    assert remaining_demo_seconds(lease) == 90
