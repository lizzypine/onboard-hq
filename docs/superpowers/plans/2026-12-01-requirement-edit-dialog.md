# Requirement Editing Dialog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan inline, with one fresh whole-branch review.

**Goal:** Deliver the requested form-first requirement modal with clear change evidence and protected unsaved drafts.

**Architecture:** Extract shared editor DOM into a focused component. Keep draft identity and saves in checklist/comments controllers, mount existing nodes in the dialog, and coordinate discard guards through callbacks. Reuse saved history projection and safe rendering.

**Tech Stack:** Native JavaScript/CSS/dialog, FastAPI page markup, pytest/Playwright.

**Spec:** `docs/superpowers/specs/2026-12-01-requirement-edit-dialog-design.md`.

## Global Constraints

- Preserve APIs, models, authorization, captured versions and frozen operation identities.
- Preserve comment-only saves, role/archive guards and same-version draft refresh.
- Leave `docs/proposal.md` unchanged; no schema changes or migration.
- Form `#F8FAFC`; dividers `#DCE3E8`; accent `#205B73`; modified fields `#EFF6FF` / `#93B4D0`.
- Partial invalid dates and nonblank comments count as unsaved; frozen submissions cannot be discarded.
- Keep the local app serving the feature branch; do not merge PRs.

## Review Focus

- Recursive editor mounting/auto-open must not restart discarded drafts or loop after save.
- A partial invalid date whose DOM value is empty must still trigger the discard guard.
- Comment-only recovery and frozen requests must survive closing and refresh without replay.
- Read-only roles/archive and all-requirement views must retain saved values and exact scope.
- New focusable form/actions and narrow layout must preserve native dialog accessibility.

---

### Task 1: Refactor the requirement editing experience

**Files:** Create `app/static/checklist-editor.js`, `app/static/checklist-editor.css`, and `tests/e2e/test_requirement_edit_dialog.py`. Modify `app/static/checklist.js`, `app/static/comments.js`, `app/static/requirement-history.js`, `app/static/history.css`, `app/static/history-render.js`, `app/static/onboarding.js`, `app/page.py`, affected browser helpers/assertions, `AGENTS.md`, and `README.md`.

**Interfaces:**
- `createChecklistEditor({requirement, choices, draft, onChange, onSave, onCancel, onNewStatusChoice})` returns `{element, sync({busy,pending,archived,blocked}), isDirty(), focus(), setChoices(choices,aliases)}` with no persistence.
- Checklist/comments expose `draftState()` → `{requirementId, dirty, pending}` and safe `discardDraft()`; checklist view adds `mounted` and `dirty`.
- Dialog consumes `canSelect(providerId, requirementId)` and `onBeforeClose()` callbacks, and exposes `cancelEdit()` for checklist-owned Cancel.
- `renderHistoryEntry(parent, entry, {showRequirement = true})` retains exact accessible labels while avoiding repeated visible requirement names.

- [ ] Add browser tests first for the requested form, original-value hints, valid/reverted/comment-only changes, close/switch accept/decline, invalid partial dates, read-only views, history and responsive keyboard access. Run the hierarchy case and observe the existing modal fails.
- [ ] Extract and restyle the existing field component, preserving its validation, status-choice callbacks, comment-only save callback and live nodes. Add controller draft-state/discard methods without altering frozen request paths.
- [ ] Refactor dialog layout, immediate Manager editor mounting, read-only field grid and close/filter guards. Wire controller navigation coordination. Preserve recovery feedback and focus return.
- [ ] Simplify selected-item history cards while retaining exact saved evidence, ordering, authors and comments. Update labels/helpers and scoped docs; bump affected static versions.
- [ ] Run focused browser suites covering dialog, comments, edits, statuses, history, date help and navigation; diagnose failures, retaining equivalent authorization/recovery assertions while updating changed UX expectations. Expect all passing.
- [ ] Obtain a fresh read-only code review, address important findings with red-to-green regressions, then run `uv run ruff check`, `uv run mypy`, and `bash scripts/test.sh uv run pytest`; expect all passing. Check proposal unchanged and diff whitespace.
- [ ] Commit the feature branch, push, open its scoped PR with one code-verified Mermaid diagram, and run `gh pr checks --watch`; expect success. Verify local served assets and report results. Do not merge.
