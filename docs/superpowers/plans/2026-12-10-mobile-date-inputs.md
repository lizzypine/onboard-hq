# Mobile Requirement Date Inputs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the two native requirement date inputs inside the form with balanced side margins on iPhone-sized screens.

**Architecture:** Use automatic width and flex stretch on existing date-field DOM, avoiding padded percentage sizing. No event/state/save changes.

**Tech Stack:** CSS, FastAPI page stylesheet reference, pytest/Playwright, isolated PostgreSQL.

**Spec:** docs/superpowers/specs/2026-12-10-mobile-date-inputs-design.md

## Global Constraints

- Keep native date input nodes, labels, validation, drafts and explicit Manager saves.
- No clipping, guessed viewport-based widths, custom picker or database/model changes.
- Keep proposal unchanged; distinguish modeled iOS padding from actual device testing.

## Review Focus

- Blank and populated native dates both retain side margins and usable touch height.
- Larger padding accounting cannot expand controls beyond their field containers.
- Resizing preserves input values, comment and draft identity.
- Saving persists each date in its distinct field with the existing audit history.
- Styles and cache changes remain scoped to the existing requirement date editor.

### Task 1: Fix date-field sizing

**Files:** Modify `app/static/checklist-editor.css`, `app/page.py`, `AGENTS.md`; create `tests/e2e/test_mobile_date_inputs.py`.

**Interfaces:** Existing native inputs and wrappers retain their selectors/events; the page references the new stylesheet version.

- [x] Add geometry regressions at 320/402/600px, including explicit test-only iOS padding-accounting simulation; observe failure before CSS changes.
- [x] Apply scoped automatic-width/flex-stretch rules and bump stylesheet cache version.
- [x] Verify native date semantics, resize retention and real save of both dates.
- [x] Inspect phone screenshots and run local desktop WebKit smoke checks; record device limitation.
- [ ] Run focused existing editor/date-help/mobile tests, Ruff, mypy and complete pytest.
- [x] Request one fresh whole-change review and address substantive findings.
- [ ] Commit on this branch, open PR with code-verified diagram, watch CI; never merge.
