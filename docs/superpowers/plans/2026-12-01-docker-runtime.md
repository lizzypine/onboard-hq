# Docker Runtime Implementation Plan

> **For agentic workers:** Use native execution for this single configuration task.

**Goal:** Package the existing FastAPI application with locked dependencies and
runtime-only secrets.

**Architecture:** One Python slim image installs dependencies before copying code.
A restricted Docker build context excludes local configuration and credentials.

**Tech Stack:** Python 3.13, uv 0.12.6, Docker, Uvicorn.

**Spec:** `docs/superpowers/specs/2026-12-01-docker-runtime-design.md`.

## Global Constraints

Use the exact Dockerfile and `.dockerignore` contents reviewed in the conversation.
Keep `docs/proposal.md`, application code, dependency metadata, and Neon unchanged.

## Review Focus

Check missing/empty/custom `PORT`, static asset availability, nested excluded
files, non-root startup, and cached dependency installation after code edits.

## Task 1: Add and verify container configuration

- Create `Dockerfile` and `.dockerignore` with the approved contents.
- Build the image and inspect its files and runtime identity.
- Start containers without database/model credentials; verify the HTML shell and
  static files on default and overridden ports, plus graceful shutdown.
- Rebuild with a temporary application edit and confirm dependency-layer reuse.
- Run `uv run ruff check`, `uv run mypy`, and `uv run pytest`.
- Review the complete diff, commit on a dedicated branch, open a pull request,
  and run `gh pr checks --watch`. Never merge.
