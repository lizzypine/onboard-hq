"""Regression cases reproduced during the unified Ask AI code review."""

import pytest
from pydantic import ValidationError

from app.assistant_models import HandoffDraft, ProgressAnswerDraft, QuestionPlan
from app.rules.assistant import build_progress_claims
from app.rules.qa import InvalidAnswer
from tests.test_assistant_rules import captured


def test_author_only_and_explicit_non_responsibility_are_not_handoffs():
    capture = captured()
    quote = "Sam in HR only submitted this update; Sam has no role in drug screening."
    capture.evidence[-1].text = quote
    capture.evidence[-1].attribution_text = quote
    handoff = HandoffDraft(
        evidence_id=5,
        requirement_id=3,
        actor="Sam",
        role="HR",
        quote=quote,
        start=0,
        end=len(quote),
    )
    with pytest.raises(InvalidAnswer):
        build_progress_claims(
            capture,
            QuestionPlan(scope="onboarding"),
            ProgressAnswerDraft(handoffs=[handoff]),
        )


def test_same_first_name_providers_require_clarification_without_losing_progress():
    capture = captured()
    quote = "Dr. Kekoa Ejemplo: Sam in HR is waiting for drug screening. Dr. Kekoa Other is waiting for Lee."
    capture.evidence[-1].text = quote
    capture.evidence[-1].attribution_text = quote
    handoff = HandoffDraft(
        evidence_id=5,
        requirement_id=3,
        actor="Sam",
        role="HR",
        quote=quote,
        start=0,
        end=len(quote),
    )
    claims = build_progress_claims(
        capture,
        QuestionPlan(scope="onboarding", responsibility_requested=True),
        ProgressAnswerDraft(handoffs=[handoff]),
    )
    text = " ".join(c.text for c in claims)
    assert "1 of 3" in text and "provider-specific" in text
    assert "Sam" not in text


def test_conflicting_reports_have_a_cited_clarification_path():
    draft = ProgressAnswerDraft(handoff_issue="conflicting", issue_evidence_ids=[5])
    claims = build_progress_claims(
        captured(),
        QuestionPlan(scope="onboarding", responsibility_requested=True),
        draft,
    )
    text = " ".join(c.text for c in claims)
    assert "1 of 3" in text and "conflict" in text.lower() and "clarif" in text.lower()
    assert claims[-1].progress_citations[0].evidence_id == 5


def test_recorded_next_action_does_not_require_inventing_an_actor():
    capture = captured()
    quote = "Drug screening must be repeated at the collection site."
    capture.evidence[-1].text = quote
    capture.evidence[-1].attribution_text = quote
    draft = ProgressAnswerDraft(
        next_actions=[
            {
                "evidence_id": 5,
                "requirement_id": 3,
                "quote": quote,
                "start": 0,
                "end": len(quote),
            }
        ]
    )
    claims = build_progress_claims(capture, QuestionPlan(scope="onboarding"), draft)
    assert quote in " ".join(c.text for c in claims)
    assert "next action" in claims[-1].text.lower()


def test_planner_reason_cannot_be_whitespace_or_uncited_personal_prose():
    for reason in (" ", "Sam is responsible and all requirements are finished."):
        with pytest.raises(ValidationError):
            QuestionPlan(scope="clarification", reason=reason)


def test_mixed_policy_cannot_contain_free_generated_personal_progress_claims():
    with pytest.raises(ValidationError):
        ProgressAnswerDraft(
            licensing={
                "outcome": "supported",
                "claims": [
                    {
                        "text": "Sam is holding this provider up; all requirements are complete.",
                        "citations": [
                            {
                                "chunk_id": 1,
                                "quote": "Submit the application.",
                                "start": 0,
                                "end": 23,
                            }
                        ],
                    }
                ],
            }
        )
