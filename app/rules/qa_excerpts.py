"""Build exact bounded excerpt choices and validate server-assembled citations."""

import re
from typing import Any

from app.qa_models import AnswerDraft, CitationRef, ClaimDraft, RankedPassage
from app.qa_selection_models import (
    ExcerptRef,
    LicensingAnswerSelection,
    LicensingExcerpt,
)
from app.retrieval import CONTEXT_CHARACTERS, CONTEXT_LIMIT
from app.rules.qa import InvalidAnswer, validate_answer
from app.source_extraction import CHUNK_SIZE

PART_BOUNDARY = re.compile(r"(?<=[.!?;])\s+|\n+")


def _parts(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for boundary in PART_BOUNDARY.finditer(text):
        end = boundary.end()
        if len(spans) == 14 or not text[end:].strip():
            break
        if text[start:end].strip():
            spans.append((start, end))
            start = end
    spans.append((start, len(text)))
    return spans


def build_excerpt_catalog(
    retrieved: list[RankedPassage],
) -> tuple[LicensingExcerpt, ...]:
    selected = sorted(
        (entry for entry in retrieved if entry.context_order is not None),
        key=lambda entry: entry.context_order or 0,
    )
    chunks = [entry.chunk for entry in selected]
    if (
        len(chunks) > CONTEXT_LIMIT
        or len({chunk.id for chunk in chunks}) != len(chunks)
        or sum(len(chunk.text) for chunk in chunks) > CONTEXT_CHARACTERS
        or any(
            not chunk.text.strip() or len(chunk.text) > CHUNK_SIZE for chunk in chunks
        )
    ):
        raise InvalidAnswer("Licensing excerpts require bounded selected passages.")
    excerpts: list[LicensingExcerpt] = []
    for chunk in chunks:
        spans = _parts(chunk.text)
        choices = [(f"p{chunk.id}-whole", 0, len(chunk.text))]
        if len(spans) > 1:
            choices.extend(
                (f"p{chunk.id}-s{index}", start, end)
                for index, (start, end) in enumerate(spans, 1)
            )
        excerpts.extend(
            LicensingExcerpt(
                id=key,
                chunk_id=chunk.id,
                quote=chunk.text[start:end],
                start=start,
                end=end,
            )
            for key, start, end in choices
        )
    return tuple(excerpts)


def passage_excerpt_prompt(
    excerpts: tuple[LicensingExcerpt, ...], chunk_id: int
) -> dict[str, Any]:
    choices = [entry for entry in excerpts if entry.chunk_id == chunk_id]
    whole = next((entry for entry in choices if entry.id.endswith("-whole")), None)
    if whole is None:
        raise InvalidAnswer("A citation must select a supplied licensing excerpt.")
    parts = [entry for entry in choices if entry.id != whole.id] or [whole]
    return {
        "whole_excerpt_id": whole.id,
        "excerpts": [{"excerpt_id": entry.id, "text": entry.quote} for entry in parts],
    }


def resolve_excerpt_refs(
    references: list[ExcerptRef], excerpts: tuple[LicensingExcerpt, ...]
) -> list[CitationRef]:
    if len({reference.excerpt_id for reference in references}) != len(references):
        raise InvalidAnswer("Licensing excerpt selections must be distinct.")
    supplied = {entry.id: entry for entry in excerpts}
    citations = []
    for reference in references:
        entry = supplied.get(reference.excerpt_id)
        if entry is None:
            raise InvalidAnswer("A citation must select a supplied licensing excerpt.")
        citations.append(CitationRef(**entry.model_dump(exclude={"id"})))
    return citations


def resolve_licensing_selection(
    selection: LicensingAnswerSelection,
    excerpts: tuple[LicensingExcerpt, ...],
    retrieved: list[RankedPassage],
) -> AnswerDraft:
    claims = [
        ClaimDraft(
            text=claim.text, citations=resolve_excerpt_refs(claim.citations, excerpts)
        )
        for claim in selection.claims
    ]
    draft = AnswerDraft(**selection.model_dump(exclude={"claims"}), claims=claims)
    validate_answer(draft, retrieved)
    return draft
