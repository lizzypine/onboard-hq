# Dedicated PostgreSQL Role Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supply tested, explicit runtime grants and credential-free verification for the SQL-created `onboard_hq_app` login.

**Architecture:** Keep environment-specific role/password provisioning outside schema migrations. A transactional SQL grant file refuses administrator roles and grants only current runtime object access; read-only queries and local tests establish its boundaries before a separate production rollout.

**Tech Stack:** PostgreSQL 18, psycopg, pytest, FastAPI TestClient, TestModel.

**Spec:** `docs/superpowers/specs/2026-12-17-dedicated-postgres-role-design.md`

## Global Constraints

- No production writes, secret/revision/IAM changes, commits, pushes, or PRs without the user's applicable authorization.
- Automated tests use disposable loopback PostgreSQL and disable real model requests.
- Do not change the schema, business rules, locks, source publication, or question retention.
- Keep passwords and connection strings out of files, output, screenshots, and git.
- The user has created a SQL role with non-administrative attributes; inspect again before rollout.

## Review Focus

- Existing administrator membership must cause refusal before any grant is committed.
- Grants inherited from PUBLIC or another role must not silently defeat restrictions.
- Catalog and immutable-row lock queries need limited UPDATE column privileges.
- Cleanup cascades and deferred session constraints must work without broad DELETE grants.
- The SQL Editor may be connected as owner: verification must explicitly name the app role.

### Task 1: Grants and privilege boundaries

**Files:** `db/operations/grant_app_role.sql`, `db/operations/inspect_app_role.sql`, `tests/test_database_app_role.py`, `tests/app_role_fixtures.py`.

**Interfaces:** SQL files target fixed role `onboard_hq_app` and the connected database. Test fixture returns its guarded loopback connection URL.

- [x] Write and run failing tests for allowed runtime operations and denied administration, catalog mutation, legacy question storage, migration metadata, and sequence reset.
- [x] Implement transactional explicit grants; preflight role flags, memberships, ownership and unwanted existing effective permissions. Fail rather than revoke shared privileges.
- [x] Add read-only role, database/schema, table/column and sequence inspection queries naming the role explicitly.
- [x] Verify idempotence and refusal of a privileged or absent role.

### Task 2: Real runtime workflows

**Files:** `tests/test_database_app_role.py`, `tests/app_role_fixtures.py`.

**Interfaces:** Reuse the existing TestModel HTTP client, replace only its database pool with the restricted-role pool after administrative fixture setup.

- [x] Exercise provider creation, extraction, approval, checklist edits/comments/status choices, archive/restore and licensing draft/publication/retrieval under the restricted role.
- [x] Exercise permanent and demo session creation, resolution, revocation, admission, and cleanup under the restricted role, with owner-account setup performed by the administrative fixture connection.
- [x] Run focused tests, then Ruff, mypy and the full required suite; resolve failures without weakening checks.

### Task 3: Runbook, evidence and review

**Files:** `docs/postgres-role.md`, `docs/database-design.md`, `README.md`.

**Interfaces:** Document exact grant file, verifier, local results, manual secret/revision cutover, cleanup-job dependencies and rollback.

- [x] Explain administrative CLI connection selection and owner-secret separation.
- [ ] Link screenshot `docs/postgres-role.png` only after the original image exists and its results are verified.
- [ ] Present exact production grant SQL and target database for concrete approval; Cloud Run credential changes receive their own concrete review.
- [x] Obtain one independent final review and fix material findings; do not commit or open a PR.
