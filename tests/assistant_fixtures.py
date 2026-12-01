"""Deterministic tool-free model outputs for the unified real HTTP/browser server."""

import json

from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models.test import TestModel


def user_prompt(messages):
    return json.loads(
        next(
            part.content
            for message in messages
            for part in message.parts
            if isinstance(part, UserPromptPart)
        )
    )


class PlanningTestModel(TestModel):
    async def request(self, messages, model_settings, model_request_parameters):
        question = user_prompt(messages)["question"].casefold()
        scope = "licensing"
        responsibility = "holding up" in question or "responsib" in question
        if "outstanding and" in question:
            scope = "mixed"
        elif responsibility or "onboarding" in question or "what remains" in question:
            scope = "onboarding"
        self.custom_output_args = {
            "scope": scope,
            "responsibility_requested": responsibility,
        }
        return await super().request(messages, model_settings, model_request_parameters)


class ProgressTestModel(TestModel):
    async def request(self, messages, model_settings, model_request_parameters):
        prompt = user_prompt(messages)
        progress = prompt["progress"]
        unfinished = [
            r["requirement_id"]
            for r in prompt["monitoring"]["requirements"]
            if r["completion"] != "finished"
        ]
        handoffs = []
        for item in progress["evidence"]:
            if (
                item["kind"] not in {"update", "review"}
                or not item["attribution_text"]
                or "Sam in HR" not in item["attribution_text"]
            ):
                continue
            quote = item["attribution_text"]
            start = item["text"].index(quote)
            drug = next(
                (
                    r["id"]
                    for r in progress["provider"]["requirements"]
                    if r["name"] == "Drug screening"
                ),
                None,
            )
            if drug in unfinished:
                handoffs.append(
                    {
                        "evidence_id": item["id"],
                        "requirement_id": drug,
                        "actor": "Sam",
                        "role": "HR",
                        "action": "is waiting for the drug screening result",
                        "quote": quote,
                        "start": start,
                        "end": start + len(quote),
                    }
                )
                break
        self.custom_output_args = {"requirement_ids": unfinished, "handoffs": handoffs}
        return await super().request(messages, model_settings, model_request_parameters)
