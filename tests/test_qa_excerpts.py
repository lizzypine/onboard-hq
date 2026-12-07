"""Server-owned licensing selections retain exact text and reject foreign evidence."""

import pytest
from pydantic import ValidationError

from app.knowledge_models import KnowledgeChunk
from app.qa_models import RankedPassage
from app.rules.qa import InvalidAnswer, validate_answer


def passage(text, *, chunk_id=7, selected=True, order=1):
    return RankedPassage(
        chunk=KnowledgeChunk(
            id=chunk_id,
            version_id=1,
            text=text,
            section="Synthetic",
            page=1,
            char_start=20,
            char_end=20 + len(text),
        ),
        context_order=order if selected else None,
    )


def test_catalog_partitions_unicode_and_repeated_text_without_normalizing():
    from app.rules.qa_excerpts import build_excerpt_catalog, passage_excerpt_prompt

    text = "Résumé 🦷.\n  Repeat rule; Repeat rule.\nException applies. "
    entries = build_excerpt_catalog([passage(text)])
    assert [(e.id, e.start, e.end, e.quote) for e in entries] == [
        ("p7-whole", 0, len(text), text),
        ("p7-s1", 0, 12, "Résumé 🦷.\n  "),
        ("p7-s2", 12, 25, "Repeat rule; "),
        ("p7-s3", 25, 38, "Repeat rule.\n"),
        ("p7-s4", 38, len(text), "Exception applies. "),
    ]
    prompt = passage_excerpt_prompt(entries, 7)
    assert prompt["whole_excerpt_id"] == "p7-whole"
    assert "".join(item["text"] for item in prompt["excerpts"]) == text
    assert all(text[e.start : e.end] == e.quote for e in entries)
    with pytest.raises(ValidationError):
        entries[0].quote = "Changed"


def test_catalog_bounds_keep_the_exception_tail_and_no_duplicate_whole_span():
    from app.rules.qa_excerpts import build_excerpt_catalog, passage_excerpt_prompt

    text = "Rule. " * 30 + "Final exception."
    entries = build_excerpt_catalog([passage(text)])
    assert len(entries) == 16
    parts = passage_excerpt_prompt(entries, 7)["excerpts"]
    assert len(parts) == 15
    assert "".join(item["text"] for item in parts) == text
    assert parts[-1]["text"].endswith("Final exception.")
    single = build_excerpt_catalog([passage("One rule.")])
    assert len(single) == 1
    assert passage_excerpt_prompt(single, 7)["excerpts"] == [
        {"excerpt_id": "p7-whole", "text": "One rule."}
    ]


@pytest.mark.parametrize("case", ["blank", "oversized", "duplicate", "too_many"])
def test_invalid_catalog_context_fails_closed(case):
    from app.rules.qa_excerpts import build_excerpt_catalog

    context = {
        "blank": [passage(" ")],
        "oversized": [passage("x" * 1401)],
        "duplicate": [passage("Rule."), passage("Different.")],
        "too_many": [passage("Rule.", chunk_id=i + 1, order=i + 1) for i in range(13)],
    }[case]
    with pytest.raises(InvalidAnswer):
        build_excerpt_catalog(context)


def test_excluded_passages_supply_no_excerpts_and_repeated_text_has_exact_position():
    from app.qa_selection_models import ExcerptRef, LicensingAnswerSelection
    from app.rules.qa_excerpts import build_excerpt_catalog, resolve_licensing_selection

    context = [
        passage("Repeat. Repeat."),
        passage("Foreign.", chunk_id=8, selected=False),
    ]
    catalog = build_excerpt_catalog(context)
    selection = LicensingAnswerSelection(
        outcome="supported",
        claims=[{"text": "Synthetic claim.", "citations": [{"excerpt_id": "p7-s2"}]}],
    )
    answer = resolve_licensing_selection(selection, catalog, context)
    citation = answer.claims[0].citations[0]
    assert (citation.chunk_id, citation.start, citation.end, citation.quote) == (
        7,
        8,
        15,
        "Repeat.",
    )
    validate_answer(answer, context)
    with pytest.raises(InvalidAnswer):
        resolve_licensing_selection(
            selection.model_copy(
                update={
                    "claims": [
                        selection.claims[0].model_copy(
                            update={"citations": [ExcerptRef(excerpt_id="p8-whole")]}
                        )
                    ]
                }
            ),
            catalog,
            context,
        )


@pytest.mark.parametrize("references", [[], ["p99-whole"], ["p7-whole", "p7-whole"]])
def test_selections_require_supplied_distinct_evidence(references):
    from app.qa_selection_models import LicensingAnswerSelection
    from app.rules.qa_excerpts import build_excerpt_catalog, resolve_licensing_selection

    context = [passage("Rule.")]
    with pytest.raises((InvalidAnswer, ValidationError)):
        selection = LicensingAnswerSelection(
            outcome="supported",
            claims=[
                {
                    "text": "Claim.",
                    "citations": [{"excerpt_id": key} for key in references],
                }
            ],
        )
        resolve_licensing_selection(selection, build_excerpt_catalog(context), context)


@pytest.mark.parametrize(
    "extra", [{"quote": "Invented"}, {"start": 0}, {"end": 10}, {"chunk_id": 7}]
)
def test_generated_reference_cannot_supply_quote_positions_or_passage_ids(extra):
    from app.qa_selection_models import ExcerptRef

    with pytest.raises(ValidationError):
        ExcerptRef.model_validate({"excerpt_id": "p7-whole", **extra})


def test_resolver_still_checks_outcomes_and_the_actual_selected_text():
    from app.qa_selection_models import LicensingAnswerSelection
    from app.rules.qa_excerpts import build_excerpt_catalog, resolve_licensing_selection

    context = [passage("Rule.")]
    catalog = build_excerpt_catalog(context)
    selection = LicensingAnswerSelection(
        outcome="supported",
        claims=[{"text": "Claim.", "citations": [{"excerpt_id": "p7-whole"}]}],
    )
    with pytest.raises(InvalidAnswer):
        resolve_licensing_selection(
            selection.model_copy(update={"outcome": "cannot_answer"}), catalog, context
        )
    with pytest.raises(InvalidAnswer):
        resolve_licensing_selection(selection, catalog, [passage("Other")])


def test_mixed_policy_rejects_duplicate_excerpt_selections():
    from app.assistant import _policy_answer
    from app.assistant_models import PolicySelection
    from app.rules.qa_excerpts import build_excerpt_catalog

    context = [passage("Rule.")]
    selection = PolicySelection(
        outcome="supported",
        citations=[{"excerpt_id": "p7-whole"}, {"excerpt_id": "p7-whole"}],
    )
    with pytest.raises(InvalidAnswer):
        _policy_answer(selection, context, build_excerpt_catalog(context))
