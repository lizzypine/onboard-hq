# Update controls and history implementation plan

> **For agentic workers:** Use superpowers:executing-plans for inline implementation and one fresh whole-branch review.

**Goal:** Make updates keyboard-submittable and simplify review/history controls.

**Architecture:** Existing form submission remains the only analysis path. One
history dialog shares guarded navigation between requirement and all-requirement
views; the global entry moves inside it. Page/review rendering owns copy/colors.

**Tech Stack:** FastAPI page markup, native DOM, pytest/Playwright, PostgreSQL.

**Spec:** docs/superpowers/specs/2026-12-06-update-controls-and-history-design.md.

## Global constraints

- Preserve synthetic data, Manager decisions, request identities and draft guards.
- No proposal/database/model changes; internal guidance remains reviewed/published.
- Return submits, Shift+Return adds a newline; ignored/busy keys cause no duplicate POST.
- Hide only zero pending counts; remove the monitoring timestamp presentation.

## Review focus

- Multiline original update reaches the saved record unchanged.
- IME/repeat/modifier/blank/busy/archived Return sends no extra requests.
- Global history navigation cannot discard dirty comments or frozen saves silently.
- Closing from all-requirement history returns focus to the original row.
- History stays provider-scoped; sample/review/comment flows retain their guards.

## Task 1: Update and history UI

**Files:** app/page.py; app/static/onboarding.js, review.js,
requirement-history.js; AGENTS.md; affected browser history helpers/scenarios;
new tests/e2e/test_update_keyboard.py and test_history_navigation.py.

**Interfaces:** setupRequirementHistory keeps its public methods and gains an
outside-dialog fallback focus element. Internal all-history and filter changes
share guarded requirement selection; no new API.

- [x] Write real-browser Return/multiline, ignored-key/busy/archived tests; verify missing keyboard behavior fails.
- [x] Write history navigation tests for scoped/all events, canceled/accepted draft discard and row focus; verify current UI lacks the internal entry.
- [x] Add guarded native submission and help; style decision buttons and apply requested copy/dashboard simplification.
- [x] Move the history button, share guarded selection, preserve focus and update affected tests/helpers without dropping existing assertions.
- [x] Run focused tests, inspect desktop/phone layouts and get fresh whole-branch review.
- [ ] Run Ruff, mypy and full disposable-PostgreSQL pytest; commit/push on this feature branch and open a diagrammed PR, watch CI, leave merge to the user.
