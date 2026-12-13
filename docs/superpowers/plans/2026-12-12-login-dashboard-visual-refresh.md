# Login and dashboard visual refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Implement the approved sunrise/plumeria login and dashboard preview while retaining onboarding workflows and exposing read-only published documents in demo sessions.

**Architecture:** Keep current FastAPI routes, scoped repositories and JavaScript controllers. Add shared brand/layout styles and the approved local artwork; separate the published-document viewer from Manager source editing. Catalog visibility is independent of write capability.

**Tech Stack:** Existing FastAPI/Python, native HTML/CSS/ES modules, Playwright and disposable PostgreSQL. No new runtime dependency or migration.

**Spec:** `docs/superpowers/specs/2026-12-12-login-dashboard-visual-refresh-design.md`

## Global Constraints

- Preserve the exact demo warning and exact existing demo credentials. Never expose the shared password in HTML, assets or helper behavior.
- Preserve current element IDs, native dialogs, accepted-role switching/recovery, Manager default and clearly different backgrounds.
- Demo and personal Non-manager see published documents read-only; personal Manager alone sees drafts, source mutation/recovery controls and review options.
- No changes to saved onboarding rules, question retention, model gateway, database schema, live records or `docs/proposal.md`. No live rollout.
- Automated checks use disposable databases and disabled real model requests. Keep all existing behavioral assertions; update presentation labels deliberately.

## Review Focus

1. A logged-out browser must load new artwork/styles without expanding access to private assets or APIs.
2. An unconfirmed session bootstrap or restored stale tab must not expose account identity or a demo banner before validation.
3. A Manager-to-Non-manager switch while a draft or delayed source request is open must close editing and ignore the old response.
4. Demo must see published guidance without draft metadata, operation recovery or review-option requests, including after reload and role changes.
5. Phone layout, focus/keyboard use, password visibility and account/header alignment must retain all existing workflows and accessible labels.

## File boundaries

- `app/static/brand.css`: shared identity, colors and landscape hero; `auth.css`: login and session-message presentation; `dashboard.css`: dashboard skin/header/role layouts.
- `app/login_page.py`, `app/static/login.js`: existing login plus visibility and username-only demo helper. `auth_middleware.py` explicitly permits only the required new public assets.
- `app/page.py`: retained dashboard elements with top warning/header/hero and source-view notice. `session.js` retains captured identity and bootstrap fail-closed behavior.
- `app/static/knowledge-reader.js`: read-only published version content/provenance and retained-original links, without persistence or edit controls.
- `knowledge-manager.js`: catalog visibility, captured-view lifetime and existing Manager mutation/recovery; invokes the reader for restricted views.
- `tests/e2e/test_visual_refresh.py`: protected desktop/mobile/role/source regressions; existing knowledge and auth suites retain their functionality assertions.

### Task 1: Branded sign-in and safe public assets

**Interfaces:** Keep login form IDs and native POST fallback. Add `#toggle-password` and `#use-demo-credentials`; helper only fills username and focuses password. Public asset allowlist names are exact.

- [x] Write failing protected browser tests for sunrise asset loading before login, Sign in layout, helper/focus, password toggle and no credential leakage.
- [x] Run red: `bash scripts/test.sh uv run pytest tests/e2e/test_visual_refresh.py -k login -x`; expect missing new UI.
- [x] Add approved PNG, shared brand/login CSS, markup and login-only handlers. Update existing login-button selectors to Sign in without altering auth assertions.
- [x] Run green with auth/login/recovery checks plus Ruff and mypy; commit the deliverable.

### Task 2: Dashboard skin, top banner/header and role distinction

**Interfaces:** Reuse `#demo-session-banner`, `#account-kind`, `#log-out` and `body[data-demo-role]`; shared body pending state hides the new identity header until bootstrap resolves.

- [x] Write failing tests for full-width warning preceding header, top-right logout, artwork, visible existing controls, two role backgrounds and phone overflow.
- [x] Run red with the dashboard visual tests; expect current placement/style mismatch.
- [x] Restructure only page chrome and add scoped dashboard styling, preserving notices, tables, IDs, dialogs and Ask AI. Keep failed bootstrap usable and restricted.
- [x] Run green with Manager/default/mobile/dialog/recovery regressions and static checks; commit.

### Task 3: Visible read-only Part 4 documents

**Interfaces:** `renderPublishedSource(parent, version)` renders checked server-owned non-draft data and retained-original access without owner-only reads. Catalog GETs use the current role, and read-only catalog shows only status `published`. Manager paths and mutation receipts retain existing rules.

- [x] Write failing protected tests with a published source and hidden draft: demo in both roles can open/read/download published guidance; no edit/publish/draft/options/operation exposure. Personal Non-manager is read-only; Manager editing and reload remain intact.
- [x] Run red with new source visibility tests and observe the hidden current catalog.
- [x] Add focused read-only renderer and branch catalog/editor loading by captured capability. Invalidate old views/loads on accepted role changes, keep published catalog visible, and retain Manager-only recovery.
- [x] Update existing Manager-section helper to assert read-only Non-manager access instead of section absence; preserve all publication/retry/error assertions.
- [x] Run knowledge/auth/source/recovery tests and static checks; commit.

### Task 4: Whole-change verification and PR

- [x] Update focused AGENTS/README guidance for branding, helper behavior and read-only source visibility.
- [x] Run Ruff, mypy and `bash scripts/test.sh uv run pytest`; inspect desktop/phone screenshots with both roles and protected accounts. No live database or production publication.
- [ ] Obtain one fresh whole-branch review under native execution, fix Important/Critical findings with red-to-green tests and a green suite; record deferred minors.
- [ ] Push the feature branch, create a PR against actual main with Summary/Test plan and a code-verified Mermaid change diagram, then watch GitHub checks. Never merge or deploy.

## Plan self-review

- [x] All approved visual, login, role-background and read-only document requirements map to tasks.
- [x] Interfaces preserve existing session ownership, controller boundaries and source write authorization.
- [x] Each review focus has a concrete protected browser check in its owning task.
- [x] No new runtime dependencies, database writes, auth bypasses or fake navigation are required.
