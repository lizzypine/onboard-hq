# Production API documentation

Hide FastAPI's built-in documentation in production while retaining it for local
development. `create_app()` reads `APP_ENV` once when constructing each app.
Only a trimmed, case-insensitive `development` value enables `/docs`, `/redoc`,
`/openapi.json`, and the Swagger OAuth redirect helper. An unset variable defaults
to development for local commands; blank, production, staging, and unrecognized
values leave those HTTP routes absent and returning 404.

The Docker image sets `APP_ENV=production` by default. Keep the optional
`APP_ENV=development` override commented in `.env.example`, so using the example
as a Docker env file does not accidentally enable documentation. Non-Docker
production commands explicitly set `APP_ENV=production`. A development container
can deliberately override the image environment. Existing containers need the
new image and recreation to pick up its environment default.

Use FastAPI's constructor URL options, rather than hiding UI links or relying on
a reverse-proxy rule. Disable the schema URL and both documentation UIs together;
the OAuth helper is then unregistered too. This changes documentation routing,
not application endpoints, request validation, simulated roles, authentication,
model configuration, database design, schema, or the original proposal.

Verify real HTTP 404s for every documentation path outside development; preserve
local docs/schema, dashboard/static serving, and application route definitions.
Smoke-test the built Docker image's production default without application
credentials, alongside Ruff, mypy, and the full TestModel/disposable PostgreSQL
suite. No Neon migration, production deployment, or credential change is needed.
