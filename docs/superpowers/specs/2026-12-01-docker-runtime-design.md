# Docker runtime

Package the existing FastAPI app without changing application behavior or the
project proposal. Use Python 3.13 from `.python-version` and uv 0.12.6, matching
the development tool inspected for this change.

## Approaches

A single-stage Python slim image keeps this small configuration easy to inspect.
A multi-stage image could omit uv from the runtime, but adds configuration for a
small size saving. Use the single-stage approach shown in the reviewed contents.

## Image contents and startup

Copy `.python-version`, `pyproject.toml`, `uv.lock`, and `README.md` before running
`uv sync --locked --no-dev --no-install-project --no-cache`. Copy `app/`, including
static assets, and `db/` afterward so application edits reuse dependency layers.
Run as UID/GID 10001. Start `app.main:app` with Uvicorn on `0.0.0.0`, using `PORT`
when nonempty and otherwise 8080. Forward signals through shell `exec`.

The build context allows only those explicit inputs, then excludes environment
files, virtual environments, Git metadata, credential directories, private-key
files, and Python/tool caches even within allowed directories. Supply database
and model settings through runtime environment variables; keep secrets out of the
image. Migrations, seeding, model calls, and knowledge ingestion remain outside
build and startup.

## Verification

Build the image; check default and custom ports, static files, non-root execution,
excluded files, and dependency-layer reuse. Run ruff, mypy, and the existing suite
using disposable local PostgreSQL with real model requests disabled.
