# History Dialog Editing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Edit a requirement's status and dates inside its history dialog using an Edit button.

**Architecture:** Move the existing checklist editor's fieldset between its row and a dialog host. The checklist controller retains the single draft, save, validation, version, and recovery lifecycle. History owns presentation and calls controller callbacks.

**Tech Stack:** Vanilla JavaScript, native HTML dialog, FastAPI, PostgreSQL, pytest/Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-history-dialog-edit-design.md`

## Global Constraints

- `docs/proposal.md` stays unchanged; no schema or backend changes.
- Only simulated Managers edit active providers; history evidence remains read-only.
- One shared checklist draft and frozen UUID save identity; no automatic write retries.
- Automated tests use disposable PostgreSQL and disabled real model requests.

## Review Focus

- Closing/filtering history returns a partially entered date to the checklist intact.
- Another requirement's draft cannot be replaced silently from the dialog.
- Lost save responses and failed coherent refreshes retain one retry identity.
- A remote version change invalidates the draft visibly rather than overwriting progress.
- Date-help popovers and all editor fields stay accessible within the modal on mobile.

### Task 1: Share checklist editing with the history dialog

**Files:** Modify `app/static/checklist.js`, `app/static/requirement-history.js`, `app/static/onboarding.js`, `app/page.py`, `app/static/history.css`; create `tests/e2e/test_history_edits.py`.

**Interfaces:**
- Extend `setupChecklist` with `onEditorChange()` notification.
- Expose `startEdit(requirementId)` and `setEditorHost(requirementId, host)`; the latter returns `{canEdit, editing, blocked, message, canRetry}`. `retrySave()` invokes the existing save recovery path.
- Extend `setupRequirementHistory` with `onEdit`, `onEditorView`, and `onRetry`; expose `syncEditor()` for controller notifications. History performs no HTTP/storage calls.

- [ ] Add browser tests proving Edit reveals the configured fields, saves all three values, keeps history open, and retains the immutable event after reload. Verify Cancel makes no write and empty dates can be saved.
- [ ] Add coverage for non-manager/archive/all-requirements views, a shared existing partial-date draft, filtering/closing, a competing requirement draft, unchanged-version refresh, remote version conflict, lost response retry, failed refresh recovery, keyboard/date help, and narrow-screen layout.
- [ ] Run `bash scripts/test.sh uv run pytest tests/e2e/test_history_edits.py -x`; expect failure because the dialog has no Edit button.
- [ ] Implement the interfaces above by retaining the existing fieldset and its editor row independently of its current parent. Synchronize both surfaces after saves, draft changes, role/provider changes, and snapshot refreshes. Return moved fields before clearing a draft; guard both edit entry points against replacing another draft. Show conflict/recovery feedback and an explicit retry inside history.
- [ ] Run the new tests and existing checklist/history/date-help browser tests; expect all to pass.
- [ ] Update `AGENTS.md`, README usage, and cache versions for changed browser modules. Run Ruff, mypy, and the complete disposable-PostgreSQL suite; expect no errors or failures.
- [ ] Commit the feature and tests on `feat/history-dialog-edit`.

### Task 2: Review and open the pull request

**Files:** Review Task 1 files and maintain the PR description using `.agents/skills/pr-diagram/SKILL.md`.

**Interfaces:** Consume the Task 1 UI/controller contracts and approved spec.

- [ ] Obtain a fresh whole-branch review covering the Review Focus conditions; fix material findings with regression verification.
- [ ] Verify the full suite after any fixes, check `git diff --check`, and confirm `docs/proposal.md` is unchanged.
- [ ] Push the feature branch, open a PR with Summary citing `docs/proposal.md` and a checked Test plan, and include one code-verified Mermaid change diagram. No database-design section changes are needed.
- [ ] Run `gh pr checks --watch` and report the actual outcome; never merge.
