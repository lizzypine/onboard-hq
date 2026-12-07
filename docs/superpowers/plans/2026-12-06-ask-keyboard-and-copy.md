# Ask AI keyboard and copy implementation plan

> **For agentic workers:** Use superpowers:executing-plans for inline execution and a fresh final review.

**Goal:** Let users submit Ask AI with Return, offer more sample questions, and clarify the app introduction.

**Architecture:** A textarea key handler calls the existing form's requestSubmit
method. Native form submission remains the only request path. Static page copy,
examples and accessible shortcut help remain in app/page.py.

**Tech Stack:** Native browser DOM, Python/FastAPI page shell, pytest/Playwright.

**Spec:** docs/superpowers/specs/2026-12-06-ask-keyboard-and-copy-design.md.

## Global constraints

- Return submits; Shift+Return inserts a newline; composition, modified keys and held repeats do not send.
- Keep blank/in-flight/provider guards and the existing form request lifecycle.
- Examples fill/focus only; no model, storage, API or database changes.
- Use the exact supplied introduction/notice copy and 1.2rem overview text.

## Review focus

- Multiline wording must reach the request unchanged except existing outer trimming.
- IME confirmation must not send a half-composed question.
- Blank, repeated and busy keypresses must not issue extra POSTs.
- Additional samples must remain keyboard/touch accessible without auto-submission.
- Returning browsers must load the updated module through versioned imports.

## Task 1: Keyboard submission and static copy

**Files:** app/static/ask-ai.js, app/static/onboarding.js, app/page.py,
tests/e2e/test_ask_ai_keyboard.py, tests/e2e/test_ask_ai.py.

**Interface:** The existing setupAskAI controller retains its public callbacks;
Return calls ask-form.requestSubmit(ask-submit), sharing its current submit guard.

- [x] Write real-browser tests for Return/multiline submission, ignored keys and duplicate in-flight requests; observe the missing keyboard behavior fail.
- [x] Add the guarded textarea handler, shortcut help and versioned module references.
- [x] Add the three sample buttons and exact overview/prototype copy; verify sample selection only fills/focuses.
- [x] Run focused browser tests and inspect desktop/phone views.
- [ ] Run Ruff, mypy and full disposable-PostgreSQL pytest; get fresh review.
- [ ] Commit on the feature branch, open the PR with its verified diagram and watch CI. Leave merge/deployment to the user.
