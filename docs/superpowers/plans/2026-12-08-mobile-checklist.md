# Mobile checklist implementation plan

> **For agentic workers:** Use superpowers:executing-plans for inline implementation and a fresh whole-change review.

**Goal:** Make saved checklist values and pending reviews readable on phones.

**Architecture:** One table DOM reflows through scoped phone CSS. A shared label
helper adds phone headings and optional native date help; existing controllers
retain all selection, draft, request and review behavior.

**Tech Stack:** Native HTML/CSS/DOM, FastAPI page shell, pytest/Playwright.

**Spec:** docs/superpowers/specs/2026-12-08-mobile-checklist-design.md.

## Global constraints

- Phone/narrow layout applies at <=850px; desktop table remains above that width.
- Preserve native table semantics, saved-row keyboard/touch guards and real data.
- No duplicate checklist state, new API/model/storage behavior or proposal edits.
- Keep exact saved/review values, provider scoping and approval rules.

## Review focus

- At 320/390px all five saved fields fit inside the checklist viewport.
- Long statuses wrap without hiding monitoring or dates.
- Phone date-help and keyboard order remain visible and usable; resize dismisses explanations whose triggers disappear.
- Pending review fields/decisions fit and persist an explicit correction normally.
- Resizing preserves partial dates/comments; desktop rows remain horizontal.

## Task 1: Phone checklist and inline review reflow

**Files:** app/page.py; app/static/checklist.js, review.js, onboarding.js;
new app/static/checklist-mobile.css and checklist-labels.js; date-help.js;
checklist-editor.js, provider-wizard.js and providers.js cache references; AGENTS.md;
new tests/e2e/test_mobile_checklist.py; affected existing value helpers/assertions.

**Interfaces:** addMobileCellLabel(cell, label, {dateHelp=false}) adds a visual-only
field label, with optional separately accessible shared date-help control. Existing
setupChecklist/renderReviewControls public callbacks remain unchanged. Saved value
spans use .checklist-value; comparison deadline uses .review-deadline-value.

- [x] Add browser regressions for all saved-cell bounds at 320/390/600/768/850px in both roles, native item entry, long status wrapping, phone review correction/date help, resize draft retention and desktop row layout. Observe phone overflow tests fail on the 760/620px tables.
- [x] Add shared labels, explicit table/header roles and associations, phone date-help and scoped responsive CSS. Preserve cell order and handlers; bump changed module versions and update agent layout guidance.
- [x] Adapt existing exact value assertions to value spans while retaining their original expected values; run focused checklist/review/date-help/monitoring tests.
- [x] Inspect phone/desktop layouts including long values and pending reviews; get fresh read-only whole-change review.
- [ ] Run Ruff, mypy and full disposable-PostgreSQL pytest with real models disabled. Commit/push, open the diagrammed PR and watch required CI. Leave merge to the user.
