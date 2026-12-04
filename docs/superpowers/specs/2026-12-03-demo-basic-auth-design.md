# Classroom demo HTTP Basic authentication

Protect the entire synthetic demo with one shared `demo` username and the exact
`DEMO_PASSWORD` environment value. An application-wide ASGI middleware covers the
HTML, static mounts, all API/model routes, docs when enabled, and unknown paths
before routing or request-body processing. It preserves streaming responses.
Route dependencies would omit static files; an external gateway adds infrastructure.

Authentication is enabled by default in every environment. Only normalized
`APP_ENV=development` (also the local unset default) together with
`DEMO_AUTH_DISABLED=true` explicitly bypasses it. Production and unknown
environments ignore that opt-out. A missing, empty, or whitespace-only password
returns a generic 503 for protected requests, without configuration details.
Missing, malformed, or incorrect credentials return 401 with a Basic realm and
UTF-8 challenge. Compare both username and password using `secrets.compare_digest`
without short-circuiting either comparison. Never log or return credentials.

No HTTP health endpoint exists currently. Preserve TCP probes and provide exact
GET/HEAD `/healthz` liveness with only `{"status":"ok"}` and no database, model,
configuration, or authentication details. No other path or method is exempt.
Configure any HTTP Cloud Run probe to use `/healthz`, never the dashboard.

Use HTTPS on Cloud Run. Inject the password at runtime; never put it in image
build inputs, frontend assets, URLs, or committed configuration. Explicit local
opt-out and restart/redeployment instructions belong in README and `.env.example`.
The existing simulated Manager switch is unchanged and remains a prototype role.
No accounts, login UI, database change, model call, or infrastructure is added.

Verify credential/configuration matrices, denied API/model requests before work,
health exception boundaries, streaming, real browser navigation with credentials,
Ruff, mypy, full disposable-database tests, and credential-free container smoke.
