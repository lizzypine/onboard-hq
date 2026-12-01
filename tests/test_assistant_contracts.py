"""Unified questions and progress evidence have explicit validated contracts."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.qa_models import AskRequest, ClaimDraft


def test_unified_mode_is_explicit_and_legacy_questions_remain_licensing():
    body = {"request_id": uuid4(), "provider_id": 1, "question": "What remains?"}
    assert AskRequest(**body, mode="unified").mode == "unified"
    assert AskRequest(**body).mode == "licensing"


def test_claim_cannot_be_supported_without_either_kind_of_evidence():
    with pytest.raises(ValidationError):
        ClaimDraft(text="Everything is done.", citations=[])


def test_progress_claim_requires_an_exact_positive_evidence_reference():
    claim = ClaimDraft(
        text="Drug screening: Scheduled.",
        progress_citations=[
            {"evidence_id": 1, "quote": "Scheduled", "start": 0, "end": 9}
        ],
    )
    assert claim.progress_citations[0].evidence_id == 1
    with pytest.raises(ValidationError):
        ClaimDraft(
            text="Invented",
            progress_citations=[{"evidence_id": 0, "quote": "x", "start": 0, "end": 1}],
        )
