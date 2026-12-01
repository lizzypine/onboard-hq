# Clearer input and AI feedback

## Intent and behavior

Make the Updates purpose explicit, remove submitted text when it has been saved,
and identify AI output and waiting states clearly. Keep `docs/proposal.md` unchanged.

- Use the explanation: **Enter free text about any part of this candidate's
  onboarding status. Items will be reviewed for updates.** Keep the Original
  update field and the explicit review-before-save behavior.
- Clear only the submitted original update after the server confirms it was
  saved, including confirmed saves whose view refresh fails. Compare the current
  field with the submitted text before clearing: typing a new draft during a
  request must not lose that new draft.
- Track the exact last confirmed submitted value. If retained older submitted
  text remains in the original box when another comment/update input begins,
  clear that confirmed old value. Never erase an unsaved original update because
  the user types a comment or Ask AI question. Keep failed or unconfirmed input
  and retry identity until the outcome is confirmed.
- Add **AI-generated answer** to current and historical Ask AI results, alongside
  existing outcomes and citations. Errors/clarification outcomes remain accurate;
  do not imply an unavailable service generated a substantive answer.
- While an actual Ask AI request is active, show animated dots/spinner and
  **Preparing an AI-generated answer…**. After a longer wait, use **Still working
  on your answer…**; show elapsed seconds without invented percentages or stages.
  Use a polite status announcement, `aria-busy`, and reduced-motion support.
- Scope timers to the exact visible question/context. Stop/clear them on answer,
  errors, dialog close, provider switch, or selection of historical answers.
  A recovered processing question says it is processing and retains the explicit
  Check for answer action. Do not add polling, outbound model calls, or write
  retries. Preserve existing UUID recovery and historical-answer selection.

## Approach and constraints

Use the existing frontend controllers and a focused presentation-only waiting
helper. Clearing confirmed saved text avoids duplicate submissions; clearing on
every keystroke in another field would destroy unsaved work. An indeterminate
indicator fits the existing single HTTP request; simulated completion percentages
would claim progress the client cannot observe. This slice needs no migration.

Cover confirmed/failed/uncertain saves, text entered during a request, comments
with an unsaved original, current/history AI labels, slow requests, reduced
motion, close/reopen, provider switching, and no extra network/model requests in
real-browser tests. Use TestModel with requests disabled, and run Ruff, mypy and
the disposable PostgreSQL full suite.
