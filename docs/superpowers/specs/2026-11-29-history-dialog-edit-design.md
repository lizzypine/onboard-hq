# Edit a requirement from its history dialog

## Intent and scope

Let a Manager edit the selected requirement's status, expected completion date,
and deadline while viewing its history. This supports the centralized checklist
in `docs/proposal.md`, which stays unchanged. The user selected an **Edit** button
instead of always-visible editable fields.

This design supersedes the display-only constraint for current values in
`2026-11-25-requirement-history-design.md`. Historical evidence and pending
suggestions in the dialog remain read-only. Existing checklist editing stays
available. There are no database, extraction, review, or model changes.

## Approaches

- **Chosen: Edit inside the dialog.** Keep the current saved-value summary, then
  reveal the three fields with **Save changes** and **Cancel** after **Edit**.
  Users can consult the requirement's history while making changes. Share the
  existing checklist editor and save lifecycle to preserve validation, retry
  identities, and immutable history.
- **Alternative: always-visible fields.** Fewer clicks, but blurs the distinction
  between saved values and an unsaved draft. The user chose an Edit button.
- **Alternative: close history and open the checklist editor.** Reuses the current
  interaction, but moves editing away from the history the user wants to consult.

## Behavior

- Show **Edit** for an exact selected requirement on an active provider while in
  simulated Manager mode. Non-managers, archived providers, and **All
  requirements** retain their current saved-value/history view.
- Editing presents the configured status dropdown and labeled date inputs.
  Preserve the expected-completion-date explanation, nullable dates, validation,
  changed-field indicators, and disabled save for unchanged or invalid values.
- **Save changes** uses the existing manual-edit endpoint, captured requirement
  version, and UUID operation identity. Refresh the checklist, dashboard, current
  saved values, and history coherently; keep the dialog on the same requirement.
  The saved change appears as the existing immutable before/after history entry.
- Keep one shared checklist draft. Opening or closing history must preserve an
  existing checklist draft. Editing the same requirement uses that draft;
  attempting to edit another requirement explains that the first edit must be
  saved or canceled. Closing or filtering the dialog returns an unfinished draft
  to its checklist editor. **Cancel** discards it without a request.
- A same-version refresh preserves the draft. A changed saved version invalidates
  it visibly and requires reopening Edit against the new saved values. Provider
  and role changes follow the existing draft-reset behavior.
- Pending saves freeze the original request. Display saving, conflict, uncertain
  outcome, and retry/reconciliation feedback inside the dialog; retain the same
  identity when recovering. No automatic write retries or duplicate save paths.
- Keep keyboard focus inside the native dialog, including its new inputs and date
  help. Return focus appropriately after Cancel, save, and dialog closure. Keep
  all fields and actions usable on narrow screens.

## Implementation boundaries and verification

The checklist controller continues owning draft state, HTTP calls, storage, and
save recovery. The history dialog receives editor nodes and callbacks; it does
not acquire HTTP or storage responsibilities. Update the affected AGENTS layout
guidance and user instructions when implemented. No database-design change or
migration is needed because persistence and authorization are unchanged.

Add real-browser coverage for editing and saving all three fields, persistent
history after reload, cancel, configured statuses, empty dates, role/archive
visibility, shared drafts, filter/close behavior, stale versions, uncertain-save
recovery, keyboard use, and narrow layouts. Reuse existing backend authorization
and audit tests. Run Ruff, mypy, and the full suite with disposable PostgreSQL and
real model requests disabled, then review and check pull-request CI.
