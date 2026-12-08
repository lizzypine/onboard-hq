# Requirement dialog clarity implementation plan

> **For agentic workers:** Use superpowers:executing-plans for inline execution and one fresh whole-change review.

**Goal:** Present consistent activity buttons and a clearer requirement edit dialog.

**Architecture:** Replace the activity disclosure with a native button controlling
a hidden panel. Keep current filter navigation and editor/comment callbacks.
Dialog-scoped CSS owns button hierarchy, feedback banners and field spacing.

**Tech Stack:** FastAPI page shell, native DOM/CSS, pytest/Playwright, PostgreSQL.

**Spec:** docs/superpowers/specs/2026-12-07-requirement-dialog-clarity-design.md.

## Global constraints

- No proposal, database, model, licensing or save-rule changes.
- Preserve exact scoped feedback, original-row focus and draft/frozen-save guards.
- Requirement activity starts collapsed; global activity remains directly visible.
- Native buttons support Enter/Space and expose expanded state; mobile stacks.

## Review focus

- Toggling activity must preserve partial dates and unsaved comments without writes.
- Hidden activity controls must stay outside the dialog's tab order.
- Same-provider refresh preserves expansion; re-open/selection resets it.
- All-activity navigation retains canceled/accepted discard and frozen-save rules.
- Narrow phone widths keep buttons, date controls and actions within the dialog.

## Task 1: Consistent activity controls and scoped styling

**Files:** app/page.py; app/static/requirement-history.js, history.css,
onboarding.js; AGENTS.md; affected existing browser helpers/tests; new
browser cases in tests/e2e/test_history_navigation.py.

**Interfaces:** setupRequirementHistory public callbacks remain unchanged.
A local expansion setter synchronizes the activity button label, aria-expanded
and panel.hidden. Existing guarded selectRequirement still owns scope changes.

- [x] Write browser tests for native button toggling via Enter/Space, draft preservation/no writes and expansion reset/refresh. Adapt existing collapsed-focus assertions to the button/panel contract; observe missing behavior fail.
- [x] Add matching controls, Activity heading/help, controlled panel and busy-state wiring; update helpers and governing agent guidance. Bump changed module/style versions.
- [x] Add dialog-scoped activity, feedback and date-grid styling; inspect desktop/phone and both expanded/global views.
- [ ] Run focused browser checks, Ruff, mypy and full disposable-PostgreSQL pytest with command-scoped sleep prevention; obtain fresh read-only review.
- [ ] Commit/push this branch, open the code-verified diagrammed PR and watch CI. Leave merging/deployment to the user.
