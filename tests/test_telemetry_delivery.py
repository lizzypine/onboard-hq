"""Telemetry cannot consume demo delivery time or keep cancelled model work alive."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import sleep
from uuid import uuid4

import logfire
import pytest
from pydantic_ai.models.test import TestModel
from starlette.responses import Response

from app.assistant_agent import build_question_planner, get_question_planner_factory
from app.demo_ai_stream import DemoAiStreamingResponse
from app.qa_stream import AnswerStreamingResponse
from tests.demo_fixtures import demo_client, selected_demo_provider
from tests.test_qa_telemetry import roots
from tests.test_question_retention import assert_no_question_records


@pytest.mark.parametrize("stream", [False, True])
def test_slow_flush_runs_after_terminal_delivery_and_demo_deadline(
    offline_telemetry, db_url, seeded_provider, monkeypatch, stream
):
    terminal = Event()
    observed = []
    response_type = DemoAiStreamingResponse if stream else Response
    original = response_type.__call__

    async def track(self, scope, receive, send):
        async def observe(message):
            await send(message)
            if message["type"] == "http.response.body" and not message.get(
                "more_body", False
            ):
                terminal.set()

        await original(self, scope, receive, observe)

    def slow_flush(timeout_millis):
        observed.append(terminal.is_set())
        sleep(0.4)
        return True

    monkeypatch.setattr(response_type, "__call__", track)
    monkeypatch.setattr("app.demo_ai.remaining_demo_seconds", lambda lease: 0.25)
    monkeypatch.setattr(logfire, "force_flush", slow_flush)
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        terminal.clear()
        response = client.post(
            "/qa/ask",
            json={
                "request_id": str(uuid4()),
                "provider_id": provider["id"],
                "question": "Synthetic licensing question without guidance.",
            },
            headers={
                "Accept": "application/x-ndjson" if stream else "application/json"
            },
        )
        assert response.status_code == 200
        if stream:
            events = [json.loads(line) for line in response.text.splitlines()]
            assert events[-1]["type"] == "complete"
            answer = events[-1]["answer"]
        else:
            answer = response.json()
        assert answer["state"] == "completed"
        assert answer["outcome"] == "cannot_answer"
        assert observed == [True]
    [root] = roots(offline_telemetry)
    assert root.attributes["ask_ai.state"] == "completed"
    assert_no_question_records(db_url)


@pytest.mark.parametrize("stop", ["disconnect", "revocation"])
def test_actual_route_cancels_model_and_trace_before_flushing(
    offline_telemetry, db_url, seeded_provider, monkeypatch, stop
):
    started, stopped, disconnected = Event(), Event(), Event()
    flushed_after_stop = []

    class BlockingPlanner(TestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

    if stop == "disconnect":
        original = AnswerStreamingResponse.listen_for_disconnect

        async def listen(self, receive):
            async def wire():
                await asyncio.to_thread(disconnected.wait)
                return {"type": "http.disconnect"}

            await original(self, wire)

        monkeypatch.setattr(AnswerStreamingResponse, "listen_for_disconnect", listen)

    def flush(timeout_millis):
        flushed_after_stop.append(stopped.is_set())
        return True

    monkeypatch.setattr(logfire, "force_flush", flush)
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        client.app.dependency_overrides[get_question_planner_factory] = lambda: (
            lambda: build_question_planner(BlockingPlanner())
        )
        body = {
            "request_id": str(uuid4()),
            "provider_id": provider["id"],
            "question": "What remains in onboarding?",
            "mode": "unified",
        }
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(
                client.post,
                "/qa/ask",
                json=body,
                headers={"Accept": "application/x-ndjson"},
            )
            assert started.wait(3)
            if stop == "revocation":
                assert client.post("/auth/logout", json={}).status_code == 200
            else:
                disconnected.set()
            response = pending.result(timeout=5)
        events = [json.loads(line) for line in response.text.splitlines()]
        assert all(event["type"] != "complete" for event in events)
        assert stopped.is_set()
        assert flushed_after_stop == [True]
    [root] = roots(offline_telemetry)
    assert root.attributes["ask_ai.state"] == "cancelled"
    assert "ask_ai.answer" not in root.attributes
    assert_no_question_records(db_url)
