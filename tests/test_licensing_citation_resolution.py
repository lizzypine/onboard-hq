"""Exact quoted evidence has server-measured Unicode citation positions."""

import asyncio
from datetime import date
from uuid import uuid4

import pytest
from pydantic_ai.models.test import TestModel

from app.assistant import _policy_answer
from app.assistant_models import PolicySelection
from app.database import create_pool
from app.knowledge_models import KnowledgeChunk
from app.qa import ask_question
from app.qa_agent import build_qa_agent
from app.qa_models import (
    AnswerDraft,
    AskRequest,
    CitationRef,
    ClaimDraft,
    RankedPassage,
)
from app.repository.qa import QARepository
from app.rules.qa import InvalidAnswer, resolve_licensing_citations, validate_answer
from tests.auth_fixtures import operator_access
from tests.knowledge_fixtures import SyntheticEmbeddings
from tests.test_qa import QUOTE, evidence, publish_text, supported


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "prefix,part,expected_start,expected_end",
    [("Résumé. ", 2, 8, 25), ("🦷. ", 2, 3, 20)],
)
def test_excerpt_selection_has_server_measured_unicode_offsets(
    client,
    seeded_provider,
    db_url,
    stream,
    prefix,
    part,
    expected_start,
    expected_end,
):
    version = publish_text(client, prefix + QUOTE)
    reference = evidence(version["chunks"][0]["id"], part=part)
    snapshots = []

    async def scenario():
        async with create_pool(db_url) as pool:

            async def publish(answer):
                snapshots.append(answer)

            answer = await ask_question(
                QARepository(pool, operator_access(pool)),
                AskRequest(
                    request_id=uuid4(),
                    provider_id=seeded_provider.id,
                    question="When is ADEX required?",
                ),
                SyntheticEmbeddings(),
                lambda: build_qa_agent(
                    TestModel(custom_output_args=supported(reference))
                ),
                lambda: date(2026, 11, 11),
                publish=publish if stream else None,
            )
            assert answer.outcome == "supported"
            for result in [answer, *snapshots]:
                citation = result.claims[0].citations[0]
                assert (citation.char_start, citation.char_end, citation.quote) == (
                    expected_start,
                    expected_end,
                    QUOTE,
                )
            assert len(snapshots) == (1 if stream else 0)

    asyncio.run(scenario())
    assert set(reference) == {"excerpt_id"}


def test_mixed_policy_uses_measured_quote_positions():
    chunk = KnowledgeChunk(
        id=7,
        version_id=1,
        text="Résumé. " + QUOTE,
        section="Synthetic policy",
        page=1,
        char_start=0,
        char_end=25,
    )
    selection = PolicySelection(
        outcome="supported",
        citations=[{"excerpt_id": "p7-s2"}],
    )
    from app.rules.qa_excerpts import build_excerpt_catalog

    passages = [RankedPassage(chunk=chunk, context_order=1)]
    answer = _policy_answer(selection, passages, build_excerpt_catalog(passages))
    citation = answer.claims[0].citations[0]
    assert (citation.start, citation.end, citation.quote) == (8, 25, QUOTE)
    assert selection.citations[0].excerpt_id == "p7-s2"


def draft_and_passages(text, quote=QUOTE, start=1, end=2, *, selected=True, chunk_id=7):
    chunk = KnowledgeChunk(
        id=7,
        version_id=1,
        text=text,
        section="Synthetic policy",
        page=1,
        char_start=0,
        char_end=len(text),
    )
    draft = AnswerDraft(
        outcome="supported",
        claims=[
            ClaimDraft(
                text="Synthetic supported statement.",
                citations=[
                    CitationRef(chunk_id=chunk_id, quote=quote, start=start, end=end)
                ],
            )
        ],
    )
    return draft, [RankedPassage(chunk=chunk, context_order=1 if selected else None)]


@pytest.mark.parametrize("start,end", [(1, 17), (0, 9999)])
def test_strict_validator_still_rejects_uncorrected_offsets(start, end):
    draft, passages = draft_and_passages(QUOTE, start=start, end=end)
    with pytest.raises(InvalidAnswer):
        validate_answer(draft, passages)
    resolved = resolve_licensing_citations(draft, passages)
    validate_answer(resolved, passages)
    assert (
        resolved.claims[0].citations[0].start,
        resolved.claims[0].citations[0].end,
    ) == (0, 17)
    assert (draft.claims[0].citations[0].start, draft.claims[0].citations[0].end) == (
        start,
        end,
    )


@pytest.mark.parametrize(
    "text,quote,start,end,selected,chunk_id",
    [
        (QUOTE, "Invented citation", 0, 1, True, 7),
        (QUOTE, "ADEX is required!", 0, 1, True, 7),
        (QUOTE, "ADEX  is required.", 0, 1, True, 7),
        (QUOTE, QUOTE, 0, 17, False, 7),
        (QUOTE, QUOTE, 0, 17, True, 99),
        (QUOTE + " " + QUOTE, QUOTE, 1, 2, True, 7),
        ("aaaa", "aaa", 2, 5, True, 7),
        (" ", " ", 0, 1, True, 7),
        ("Résumé.", "Re\u0301sume\u0301.", 0, 1, True, 7),
    ],
)
def test_unsupported_or_ambiguous_quotes_remain_rejected(
    text, quote, start, end, selected, chunk_id
):
    draft, passages = draft_and_passages(
        text, quote, start, end, selected=selected, chunk_id=chunk_id
    )
    with pytest.raises(InvalidAnswer):
        resolve_licensing_citations(draft, passages)


def test_valid_hint_preserves_a_specific_repeated_occurrence():
    draft, passages = draft_and_passages("Rule. Rule.", "Rule.", 6, 11)
    resolved = resolve_licensing_citations(draft, passages)
    assert (
        resolved.claims[0].citations[0].start,
        resolved.claims[0].citations[0].end,
    ) == (6, 11)


def test_duplicate_citations_cannot_be_hidden_by_different_wrong_hints():
    draft, passages = draft_and_passages("Résumé. " + QUOTE)
    draft.claims[0].citations.append(
        CitationRef(chunk_id=7, quote=QUOTE, start=2, end=3)
    )
    with pytest.raises(InvalidAnswer):
        resolve_licensing_citations(draft, passages)
