# Dashboard overview and AI answer label

Replace the generic dashboard subtitle directly below Onboard HQ with a short
overview of provider requirements, progress, deadlines and proposed start dates,
reviewed AI-suggested checklist changes, and questions about saved progress and
approved licensing guidance. Keep the synthetic-data prototype notice beneath it.
Use a readable paragraph that wraps naturally on desktop and phones.

Give the existing AI-generated answer badge a violet background (`#6d28d9`) and
white text. Scope this styling to answer attribution so the existing source and
review-state badges keep their own visual meanings. The text label remains the
accessible attribution; color adds emphasis. Update the stylesheet version in
the page shell so returning browsers request the new CSS.

This is a presentation change supporting the dashboard in `docs/proposal.md`,
which stays unchanged. No data, database decisions, AI behavior or workflow changes.
Inspect desktop/phone layouts, attribution contrast and source-label separation
using the synthetic browser test server. Run existing Ruff, mypy, full disposable
PostgreSQL/browser tests and PR CI; no new tests are needed for copy/color changes.
