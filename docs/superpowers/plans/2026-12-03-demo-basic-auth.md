# Classroom demo Basic authentication implementation plan

> **For agentic workers:** Use superpowers:executing-plans for this single task.

**Goal:** Protect the classroom demo with a shared Basic credential.
**Architecture:** One ASGI middleware, wired in `create_app`, before all routing.
**Tech stack:** FastAPI/Starlette, Python standard library, pytest, Playwright.
**Spec:** `docs/superpowers/specs/2026-12-03-demo-basic-auth-design.md`.

## Global constraints

Use `demo` and environment-only `DEMO_PASSWORD`; no secret logging/frontend values.
Only GET/HEAD `/healthz` is public. Default enabled; production cannot opt out.
No database changes, real model calls, application database tests, or deployment.

## Review focus

Malformed/Unicode credentials; opt-out in unknown environments; protected static
mounts and model POSTs; health prefix/method bypasses; streaming response delivery.

### Task 1: Add the application-wide guard

Files: add `app/demo_auth.py`, `tests/test_demo_auth.py`, browser auth test;
wire `app/main.py`; update test-only dev opt-outs, API docs tests, README,
`.env.example`, and AGENTS layout. Middleware has the standard ASGI interface.

- [x] Write HTTP credential/configuration/health/streaming regression tests.
- [x] Run tests and observe failures for unprotected paths/missing health route.
- [x] Implement strict Basic parsing and two constant-time comparisons; generic
  401 challenge or unconfigured 503; narrowly scoped development bypass.
- [x] Add exact liveness route and wire guard outside all app routes/mounts.
- [x] Update test harness for explicit dev opt-out; exercise real authenticated
  browser navigation, assets, and a model request using TestModel.
- [x] Document runtime deployment settings and local opt-out, without secrets.
- [x] Run Ruff, mypy, full pytest, Docker smoke, and independent security review.
- [ ] Commit on feature branch, open PR with verified diagram, watch CI.
