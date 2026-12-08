# Startup loading note

Place a visible static information notice directly below How it works and before
Prototype mode. Use dark blue text on a pale blue surface, a blue left accent,
readable body text and the bold title “The first load may take a moment”. The note
is present in the initial HTML so users can read it before database-backed content
loads; label its aside with the visible title. Keep the notice readable at phone
width and in either simulated role.

Use the approved text: “This prototype uses a free database that pauses when it’s
not in use. After a break, loading may take a little longer while it wakes up.
Please wait while the app loads. If you see ‘Saved data is unavailable,’ select
Refresh data to try again.” Emphasize the error wording and existing Refresh data
control name. Do not promise a fixed duration or imply that every failure is a
cold start. The notice explains initial loading, not save recovery.

This is a copy/style change supporting `docs/proposal.md`, which remains unchanged.
There is no new retry control, automatic replay, database setting, model behavior
or persistence change. Reuse existing tests and inspect desktop/phone rendering;
run Ruff, mypy and the full disposable-PostgreSQL suite with real models disabled.
