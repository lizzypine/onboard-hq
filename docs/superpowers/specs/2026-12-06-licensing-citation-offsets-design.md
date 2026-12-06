# Server-measured licensing citation positions

Licensing generation can return a verbatim supporting quote while miscounting its
Unicode character offsets. Resolve those positions from the exact request-local
selected passage before applying the existing strict citation and outcome checks.
This applies to complete licensing answers and the licensing part of mixed answers.
Progress, handoff, next-action evidence, and the selected corpus remain unchanged.

Treat model-provided positions as hints. Preserve an already exact, in-range span,
including a valid position disambiguating repeated text. Otherwise recover only
when the unchanged nonempty quote occurs exactly once in its referenced selected
chunk. Match Python Unicode characters exactly; never trim, normalize, fuzzy-match,
change the quote, search other chunks, or use unselected candidates. Reject unknown
chunks, absent or ambiguous quotes, and duplicate canonical spans within one claim.

Create a new draft with measured positions, leaving the supplied draft unchanged.
Keep the existing strict `validate_answer` checks and response/API citation models.
Existing incorrect-position cases with a uniquely exact quote become supported
only with server-verified positions; malformed, invented, ambiguous and unsupported
citations remain failures. A negative/malformed model field still fails validation.

Publish only the complete checked policy section, keeping exceptions and conflict
qualifications together. Add no model retries, gateway/embedding changes, database
changes, new stored questions, or altered provider progress. Original document
locators are still derived from retained chunk positions plus the measured span.
