# Separate Answer Evaluation Set Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a complete, traceable offline set for separately authorized live answer-quality evaluation.

**Architecture:** Independent JSON datasets, a coverage map, a human scoring guide and a blank CSV results template. No product code, live runner, automatic judge or dependency changes.

**Tech Stack:** JSON, Markdown, CSV; existing Python/Pydantic/date rules for offline validation.

**Spec:** docs/superpowers/specs/2026-12-08-answer-evaluation-set-design.md

## Global Constraints

- Keep `docs/proposal.md` unchanged and production model/test guards unchanged.
- Synthetic records and sanitized offline evidence only; no live calls or database changes.
- Apply current proposed-start date policy; label two-provider behavior blocked.
- Source snapshots are draft evaluation material, never production publications.
- Unrun score rows remain blank; structural checks are not model-quality results.

## Review Focus

- Every original PDF example and acceptance input has an explicit case reference.
- No source-snapshot facts are represented as current or Manager-published policy.
- Raw extraction and normalized date expectations are distinguished.
- Unknown responsibility and unsupported requests cannot pass through fabricated facts.
- Unavailable/error/blocked/not-run outcomes cannot count as correct abstentions.

### Task 1: Create the evaluation package

**Files:** Create `evals/README.md`, `evals/extraction.json`, `evals/licensing.json`, `evals/onboarding.json`, `evals/coverage.json`, `evals/results-template.csv`; modify `README.md`, `AGENTS.md` only for discoverability and execution boundaries.

**Interfaces:** Consumes proposal PDF/Markdown and existing licensing fixture/design; produces self-contained contexts, rubrics, source origins and explicit run statuses.

- [x] Write all cases and the coverage map with separate raw/normalized expectations.
- [x] Copy the frozen licensing snapshot with provenance and add the annual-CE variant.
- [x] Write synthetic progress contexts, scoring anchors and blank results rows.
- [x] Validate syntax, scope, dates, counts, exact quote references and full case coverage offline.
- [x] Run independent whole-change review and address substantive findings.
- [x] Run Ruff, mypy and full pytest; inspect outputs.
- [ ] Commit on feature branch, open PR with accurate validation, watch CI; never merge.
