# Ask AI failure diagnostics

A generic retrieval failure must distinguish gateway, configuration, embedding
space, and PostgreSQL failures without recording question or evidence payloads.
Extend the existing server-only diagnostic; do not change the user-facing answer,
request flow, model gateway, retries, citation rules, or question retention.

Keep the existing stage/category prefix. Add the outer exception class, terminal
cause class from at most four inspected exceptions, HTTP status (100–599 only),
and PostgreSQL SQLSTATE (exactly five uppercase ASCII letters/digits only).
Inspect both explicit causes and contexts retained behind sanitized `from None`
wrappers. Cyclic exception chains must terminate within the same bound.

Map only known internal embedding failure messages to fixed reason labels:
gateway configuration, embedding configuration, disabled requests, invalid vector
shape, and empty index. Unknown messages produce `unspecified`; never include
exception messages or format the exception/traceback in logs.

Do not log credentials, headers, URLs, provider/request IDs, questions, prompts,
answer/evidence text, or upstream response bodies. Do not add database writes,
new endpoints, telemetry infrastructure, or migrations. Existing public error
responses remain unchanged. Tests use synthetic exceptions and MockTransport;
all automated model requests remain disabled.
