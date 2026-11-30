"""Progress statements derive facts locally and cite exact retained reports."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.assistant_models import (
    HandoffDraft,
    ProgressAnswerDraft,
    ProgressCapture,
    ProgressEvidence,
    QuestionPlan,
)
from app.models import StoredProvider


def captured():
    provider = StoredProvider(
        id=1,
        creation_request_id=uuid4(),
        checklist_template_id=1,
        template_version=1,
        name="Dr. Kekoa Ejemplo",
        provider_type="Dentist",
        proposed_start_date=date(2026, 12, 1),
        requirements=[
            {
                "id": 1,
                "provider_id": 1,
                "checklist_template_id": 1,
                "requirement_definition_id": 1,
                "name": "Offer letter",
                "status": "Signed",
                "version": 0,
            },
            {
                "id": 2,
                "provider_id": 1,
                "checklist_template_id": 1,
                "requirement_definition_id": 2,
                "name": "Hawaii dental license",
                "status": "Outstanding",
                "deadline": "2026-11-10",
                "version": 0,
            },
            {
                "id": 3,
                "provider_id": 1,
                "checklist_template_id": 1,
                "requirement_definition_id": 3,
                "name": "Drug screening",
                "status": "Scheduled",
                "scheduled_date": "2026-11-12",
                "version": 0,
            },
        ],
    )
    evidence = [
        ProgressEvidence(
            id=1, kind="provider", text="Proposed start: 2026-12-01", label="Provider"
        )
    ]
    for item in provider.requirements:
        evidence.append(
            ProgressEvidence(
                id=item.id + 1,
                kind="requirement",
                requirement_id=item.id,
                text=item.name + ": " + item.status,
                label=item.name,
            )
        )
    evidence.append(
        ProgressEvidence(
            id=5,
            kind="update",
            requirement_id=3,
            update_id=1,
            text="Sam in HR is waiting for the drug screening result.",
            attribution_text="Sam in HR is waiting for the drug screening result.",
            label="Saved update",
            review_state="unreviewed",
        )
    )
    return ProgressCapture(
        provider=provider,
        evidence=evidence,
        captured_at=datetime(2026, 11, 11, tzinfo=UTC),
        as_of=date(2026, 11, 11),
        history_truncated=False,
        fingerprint="test",
    )


def test_progress_summary_uses_saved_statuses_dates_and_monitoring_rules():
    from app.rules.assistant import build_progress_claims

    claims = build_progress_claims(
        captured(),
        QuestionPlan(scope="onboarding"),
        ProgressAnswerDraft(requirement_ids=[2, 3]),
    )
    text = " ".join(item.text for item in claims)
    assert "1 of 3" in text and "2 remaining" in text and "1 overdue" in text
    assert "2026-12-01" in text and "2026-11-12" in text
    assert "Hawaii dental license: Outstanding" in text
    assert all(item.progress_citations for item in claims)


def test_unreviewed_handoff_is_quoted_as_reported_not_confirmed_responsibility():
    from app.rules.assistant import build_progress_claims

    capture = captured()
    quote = capture.evidence[-1].text
    draft = ProgressAnswerDraft(
        handoffs=[
            HandoffDraft(
                evidence_id=5,
                requirement_id=3,
                actor="Sam",
                role="HR",
                action="is waiting for the drug screening result",
                quote=quote,
                start=0,
                end=len(quote),
            )
        ]
    )
    claims = build_progress_claims(
        capture, QuestionPlan(scope="onboarding", responsibility_requested=True), draft
    )
    text = " ".join(item.text for item in claims)
    assert "Sam" in text and "HR" in text and "Unreviewed" in text
    assert quote in text


@pytest.mark.parametrize(
    "change", ["invented", "span", "finished", "rejected", "other_provider"]
)
def test_invalid_handoff_never_names_an_unsubstantiated_person(change):
    from app.rules.assistant import build_progress_claims
    from app.rules.qa import InvalidAnswer

    capture = captured()
    if change == "rejected":
        capture.evidence[-1].review_state = "rejected"
    if change == "other_provider":
        capture.evidence[-1].text += " Dr. Poppy Kosh is waiting for Lee."
    quote = capture.evidence[-1].text
    draft = ProgressAnswerDraft(
        handoffs=[
            HandoffDraft(
                evidence_id=5,
                requirement_id=1 if change == "finished" else 3,
                actor="Invented" if change == "invented" else "Sam",
                role="HR",
                action="is waiting for the drug screening result",
                quote=quote,
                start=1 if change == "span" else 0,
                end=len(quote),
            )
        ]
    )
    if change == "other_provider":
        claims = build_progress_claims(capture, QuestionPlan(scope="onboarding"), draft)
        assert "provider-specific" in " ".join(claim.text for claim in claims)
        assert "Sam" not in " ".join(claim.text for claim in claims)
    else:
        with pytest.raises(InvalidAnswer):
            build_progress_claims(capture, QuestionPlan(scope="onboarding"), draft)


def test_unknown_responsibility_does_not_assume_update_author_is_responsible():
    from app.rules.assistant import build_progress_claims

    capture = captured()
    capture.history_truncated = True
    claims = build_progress_claims(
        capture,
        QuestionPlan(scope="onboarding", responsibility_requested=True),
        ProgressAnswerDraft(),
    )
    text = " ".join(item.text for item in claims)
    assert "does not establish" in text.lower()
    assert "older" in text.lower()
    assert "Sam" not in text
