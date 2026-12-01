# Requirement Item Entry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove separate checklist comment/link presentation and open requirement details by clicking each item.

**Architecture:** Keep one native name button for accessible keyboard access and add guarded pointer activation to its saved table row. Reuse the existing history/comment/editor controllers.

**Tech Stack:** Native JavaScript/CSS, pytest/Playwright, FastAPI.

**Spec:** `docs/superpowers/specs/2026-12-01-requirement-item-entry-design.md`.

## Global Constraints

- Keep table semantics, existing simulated roles, comment persistence and exact requirement scope.
- No database/model changes or migration; leave proposal unchanged.
- Never open details from Edit/review/editor controls, text copying, or busy rows.
- Work on a dedicated branch; keep the local app serving it for the requested preview.

## Review Focus

- Row clicks must not bubble from Manager Edit into the dialog.
- Native keyboard activation should open exactly one dialog and return focus.
- Archived items remain viewable while new comment controls stay unavailable.
- Selecting text must not accidentally open a dialog.
- Removing row buttons changes Tab order without removing comment functionality.

---

### Task 1: Simplify saved requirement entry

**Files:** Modify `app/static/checklist.js`, `app/static/history.css`, `app/static/requirement-history.js`, `app/static/onboarding.js`, `app/page.py`, `README.md`, `AGENTS.md`. Create `tests/e2e/test_requirement_item_entry.py`; update comment-entry helper and keyboard expectations in `tests/e2e/test_comments.py` and `tests/e2e/test_monitoring.py`.

**Interfaces:** Keep `onHistory(requirement, opener)` and `requirementHistory.open(requirementId, source)`; remove obsolete direct-compose entry. Existing dialog `onComment(selectedId)` continues owning comment entry.

- [ ] Add browser assertions for no separate row comment/link styling, opening via a row cell and keyboard, exact context, focus return, busy and selection guards, Manager Edit independence, and mobile/archive behavior. Run focused test and observe missing behavior.
- [ ] Remove separate row comment controls and link styling; add guarded row click activation through the existing opener. Bump static versions and update usage guidance.
- [ ] Update comment helpers to open the item then Add comment, and pin the new keyboard order. Run focused browser checks, Ruff, mypy and full disposable PostgreSQL suite.
- [ ] Obtain a fresh code review, fix important findings with regression tests first, commit/push and open a PR with the verified diagram. Watch CI, verify served local assets, and report the local URL and PR. Never merge.
