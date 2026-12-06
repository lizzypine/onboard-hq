"""Question scope and exact supporting-citation validation."""

import re
from collections.abc import Iterable

from app.qa_models import AnswerDraft, CitationRef, RankedPassage
from app.rules.knowledge import (
    CONTROLLED_SUBSTANCE_TOPICS,
    DENTAL_TOPICS,
    SHARED_TOPICS,
    SUPPORTED_TOPICS,
)

DENTAL_TERMS = frozenset({"adex", "periodontal"})
DENTAL_FIELD = r"(?:dental hygien(?:e|ists?)|hygienists?|dentists?|dentistry|dental)"
LICENSE_TERM = r"licen[cs](?:es?|ing|ure)"
DENTAL_CONTEXT = re.compile(
    rf"\b(?:{DENTAL_FIELD}(?: s)? (?:{LICENSE_TERM}|renewals?)"
    rf"|{LICENSE_TERM} (?:as (?:a |an )?|to practice ){DENTAL_FIELD}"
    r"|board of dentistry|dental (?:board|ce|continuing ed(?:ucation)?))\b"
)
CONTROLLED_SUBSTANCE_TERMS = frozenset({"csr", "dea", "ned", "pdmp"})
PRESCRIBING_TERMS = frozenset(
    {"mate", "opioid", "opioids", "prescribing", "prescriber", "prescribers"}
)


def question_topics(question: str) -> list[str]:
    """Narrow on clear question signals and search all topics when intent is broad."""
    words = re.findall(r"\w+", question.casefold())
    normalized = " ".join(words)
    dental = not DENTAL_TERMS.isdisjoint(words) or bool(
        DENTAL_CONTEXT.search(normalized)
    )
    controlled = not CONTROLLED_SUBSTANCE_TERMS.isdisjoint(words) or any(
        phrase in normalized
        for phrase in (
            "controlled substance",
            "drug enforcement administration",
            "mate act",
            "mate training",
            "medication access and training expansion",
            "narcotics enforcement division",
            "prescriber education",
            "prescription drug monitoring program",
        )
    )
    # Prescribing can overlap dental licensure without naming an agency.
    prescribing = (
        not PRESCRIBING_TERMS.isdisjoint(words) or "controlled medication" in normalized
    )
    if dental == controlled or (dental and prescribing):
        return sorted(SUPPORTED_TOPICS)
    selected = DENTAL_TOPICS if dental else CONTROLLED_SUBSTANCE_TOPICS
    return sorted(selected | SHARED_TOPICS)


class QuestionConflict(ValueError):
    """A request UUID was already used for different input."""


class QuestionScopeError(ValueError):
    """The requested requirement does not belong to the selected provider."""


class InvalidAnswer(ValueError):
    """A generated answer could not be supported by its supplied citations."""


def _resolve_citation(citation: CitationRef, passages: dict[int, str]) -> CitationRef:
    text = passages.get(citation.chunk_id)
    if text is None or not citation.quote.strip():
        raise InvalidAnswer("A citation requires an exact selected passage quote.")
    if (
        0 <= citation.start < citation.end <= len(text)
        and text[citation.start : citation.end] == citation.quote
    ):
        return citation.model_copy()
    start = text.find(citation.quote)
    if start < 0 or text.find(citation.quote, start + 1) >= 0:
        raise InvalidAnswer("A citation quote is absent or its position is ambiguous.")
    return citation.model_copy(
        update={"start": start, "end": start + len(citation.quote)}
    )


def resolve_licensing_citations(
    draft: AnswerDraft, retrieved: list[RankedPassage]
) -> AnswerDraft:
    """Measure exact unique quotes, then enforce the existing strict answer rules."""
    passages = {
        passage.chunk.id: passage.chunk.text
        for passage in retrieved
        if passage.context_order is not None
    }
    claims = [
        claim.model_copy(
            update={
                "citations": [
                    _resolve_citation(citation, passages)
                    for citation in claim.citations
                ]
            }
        )
        for claim in draft.claims
    ]
    resolved = draft.model_copy(update={"claims": claims})
    validate_answer(resolved, retrieved)
    return resolved


def mismatched_type(question: str, selected: str, types: Iterable[str]) -> str | None:
    for provider_type in types:
        # Dental hygienist is commonly shortened to hygienist. A token boundary
        # avoids interpreting "dentistry" as an explicit request about a dentist.
        label = (
            "hygienist"
            if provider_type.casefold() == "dental hygienist"
            else provider_type
        )
        if provider_type.casefold() != selected.casefold() and re.search(
            rf"(?<!\w){re.escape(label)}s?(?!\w)", question, re.IGNORECASE
        ):
            return provider_type
    return None


def _validate_outcome(draft: AnswerDraft) -> None:
    if any(claim.progress_citations for claim in draft.claims):
        raise InvalidAnswer("Licensing claims require reviewed licensing passages.")
    if draft.outcome == "supported" and not draft.claims:
        raise InvalidAnswer("A supported answer needs at least one cited claim.")
    if draft.outcome == "cannot_answer" and draft.claims:
        raise InvalidAnswer("An abstention cannot contain affirmative claims.")
    if draft.outcome != "cannot_answer" and draft.explanation:
        raise InvalidAnswer("Affirmative guidance belongs in cited claims.")
    if (draft.outcome == "more_information_needed") != bool(draft.missing_facts):
        raise InvalidAnswer("Missing facts must accompany a request for information.")
    if (draft.outcome == "conflicting_guidance") != bool(draft.conflict_explanation):
        raise InvalidAnswer("Conflicting guidance needs an explanation.")


def validate_answer(draft: AnswerDraft, retrieved: list[RankedPassage]) -> None:
    _validate_outcome(draft)
    passages = {
        p.chunk.id: p.chunk.text for p in retrieved if p.context_order is not None
    }
    all_spans: set[tuple[int, int, int]] = set()
    for claim in draft.claims:
        spans: set[tuple[int, int, int]] = set()
        for cite in claim.citations:
            span = (cite.chunk_id, cite.start, cite.end)
            text = passages.get(cite.chunk_id, "")
            if (
                not cite.quote.strip()
                or not 0 <= cite.start < cite.end <= len(text)
                or text[cite.start : cite.end] != cite.quote
                or span in spans
            ):
                raise InvalidAnswer(
                    "Citation must quote a distinct exact span of a supplied passage."
                )
            spans.add(span)
        all_spans.update(spans)
    if draft.outcome == "conflicting_guidance" and len(all_spans) < 2:
        raise InvalidAnswer("Conflicting guidance needs evidence for each position.")
