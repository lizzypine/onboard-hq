# Update submission and requirement history controls

The Updates textarea submits with plain Return through the existing Analyze update
form. Shift+Return retains multiline input. Composition/IME confirmation, modifier
shortcuts, held-key repeats, blank text, busy requests and archived/no-provider
views must not send another request. Preserve exact original update text, request
identity, confirmed-input clearing and newer drafts entered during analysis. Add
visible shortcut help and a mobile send-key hint. The button remains available.

Suggestion decisions keep their labels and existing authorization/validation:
Approve uses dark green with white text, Approve with corrections uses light green
with dark text, Reject uses red with white text. Disabled controls remain visibly
disabled; color does not replace wording or keyboard focus.

Use the exact Manage licensing guidance explanation: “Review and publish sources
used for licensing questions. This text is used to inform the Ask AI responses”.
Managers already add internal instructions with Create internal draft, then review
and publish. Retain this reviewed source workflow and read-only official source
text; this request adds no unreviewed Ask AI content or new source-creation path.

Remove the dashboard monitoring as-of/time-zone line, keeping monitoring dates and
rules unchanged. Hide the pending-suggestion summary when the count is zero;
retain nonzero counts and the per-requirement pending suggestions.

Move the dashboard All update history entry into the existing Edit requirement
dialog as a separate “Update history for all requirements” button, outside the
collapsed disclosure. Rename that disclosure “Update history for this requirement”.
The button selects the existing All requirements filter in the same dialog and
shows saved activity directly. It must share the filter's unsaved-draft/comment and
frozen-save guards. Canceling a discard prompt keeps the selected requirement and
its draft; accepting changes only the history view, without submitting a write.
Keep the filter for returning to a requirement. Preserve focus on the original
saved-row entry when closing, including after switching to all requirements.
Update empty-result guidance to describe this location. No nested dialog.

The direct requested presentation is the selected approach. Reusing the existing
history filter avoids another modal, duplicate history state and separate close
handling. These controls supersede the affected dashboard/history presentation in
the December 1 simplification design only. `docs/proposal.md` stays unchanged;
there are no database, persistence, role or model-gateway changes.
