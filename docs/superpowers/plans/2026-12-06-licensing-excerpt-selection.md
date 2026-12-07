# Licensing excerpt selection implementation plan

> **For agentic workers:** Use superpowers:executing-plans for inline implementation with a fresh whole-branch review.

**Goal:** Remove generated licensing quote/offset copying while preserving strict evidence validation.

**Architecture:** Build an immutable request-local excerpt catalog after retrieval.
Separate generated selection contracts from the existing assembled answer/citation
contracts. Licensing and mixed generation resolve IDs through the same pure rules.

**Tech Stack:** Python, Pydantic AI, pytest/TestModel, PostgreSQL, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-06-licensing-excerpt-selection-design.md`.

## Global constraints

- Only currently selected licensing passages may supply excerpts.
- Twelve passages, 24,000 source characters, 1,400 characters per passage;
  at most sixteen excerpts per passage, 192 total.
- Preserve exact text and public citation locators; no fuzzy matching or invented quotes.
- Keep strict outcome/span validation, complete-policy publication, request limits,
  provider scope, freshness checks and all progress/handoff rules.
- No new database writes/migrations, model calls/retries, real-model tests or Neon operations.

## Review focus

- Repeated text must select an exact occurrence without model-provided positions.
- Unknown, unselected or duplicate references must never reach a public answer.
- Segmentation must retain whitespace, Unicode and exception tails under its bounds.
- Mixed policy and streamed licensing must use the exact same supplied catalog.
- Generated quotes/offsets must be rejected, rather than accepted as a fallback.

## Task 1: Build and wire excerpt selections

**Files:** create `app/qa_selection_models.py`, `app/rules/qa_excerpts.py`;
modify `app/qa_context.py`, `app/qa.py`, `app/qa_agent.py`,
`app/qa_generation.py`, `app/assistant_models.py`, `app/assistant_agent.py`,
`app/assistant.py`, `app/qa_diagnostics.py`, tests and usage/agent guidance.

**Interfaces:** `LicensingExcerpt` is frozen and carries ID, chunk ID, quote and
measured start/end; `ExcerptRef` carries only `excerpt_id`.
`LicensingAnswerSelection` carries existing outcome metadata and claim selections.
`build_excerpt_catalog(retrieved) -> tuple[LicensingExcerpt, ...]`,
`passage_excerpt_prompt(excerpts, chunk_id) -> dict`,
`resolve_excerpt_refs(refs, excerpts) -> list[CitationRef]`, and
`resolve_licensing_selection(selection, excerpts, retrieved) -> AnswerDraft` are pure.
`QuestionCapture.licensing_excerpts` owns the tuple only for the active request.

- [x] Add failing pure tests for exact partitions/Unicode/repeats/bounds and strict
  generated schemas, plus JSON/NDJSON DEA tests selecting IDs without quote fields.
- [x] Run these tests and confirm the missing catalog/selection contract fails.
- [x] Implement the pure catalog, prompt representation and selection resolver;
  preserve strict `validate_answer` and distinct fixed diagnostic labels.
- [x] Wire one captured catalog through licensing and mixed generation; keep
  progress/handoff contracts and the public API unchanged.
- [x] Adapt test-only model outputs to the new private contract. Retain the direct
  exact-span rejection tests and add foreign/duplicate-ID rejection coverage.
- [ ] Run focused tests, Ruff/mypy and the complete disposable-PostgreSQL pytest
  suite, including the existing source-policy acceptance cases and browser tests.
- [ ] Get fresh whole-branch review; commit, push, open a PR with the code-verified
  diagram and watch CI. The user handles merge and deployment.
