# Requirement editing dialog

## Intent and implementation choice

Prioritize editing one requirement while keeping its saved history available
beneath the form. This implements the user's detailed dialog brief, using the
existing shared checklist draft and controllers. Keep `docs/proposal.md`
unchanged and preserve the existing APIs, validation, data, and retry identities.

Reuse and extract the shared editor presentation rather than creating a second
modal draft. A separate form would duplicate version/recovery rules; retaining
the extra Edit step and summary would retain the redundancy being removed.

This supersedes the Edit-button, current-summary, and unconfirmed draft-navigation
presentation in `2026-11-29-history-dialog-edit-design.md`. It updates the modal
comment presentation/navigation in the requirement-comments design, without
changing comment persistence or authorization. There are no database decisions
or migrations in this change.

## Layout and access

- A selected requirement uses **Edit requirement** as the title. Display the
  provider name beneath it, then the labeled Requirement dropdown. Do not repeat
  the selected requirement name in visible form legends or history headings.
- Active Managers immediately receive the existing shared editor. The fields
  remain available with a fresh unchanged draft after a successful save.
  Non-managers, archived providers, and temporarily blocked editors show the
  saved values as a plain read-only field grid, without a duplicate summary box.
- **All requirements** retains the global **Update history** title and no editor.
  Preserve exact provider/requirement scope, existing inline Manager Edit, role
  restrictions, archived guards, and explicit uncertain-save recovery controls.
- Put a labeled **Update history** section below the form, with a divider and
  **Refresh history** in its heading. Keep newest-first projection by actual
  submission/review/edit/comment time. Keep pending-review directions inside
  pending records rather than as a general dialog notice.
- Use `#F8FAFC` for the form, `#DCE3E8` for subtle dividers, existing teal
  `#205B73` for primary actions, and `#EFF6FF` / `#93B4D0` for modified fields.
  Retain the checklist row palette. Stack the three fields on narrow screens.

## Form and navigation

- Keep configured status choices, nullable date validation, date help, shared
  drafts, captured versions, frozen UUID operations, and comment-only routing.
- Revalidate live native date segments on keyboard/focus changes and immediately
  before saving, including browser edits that emit no input/change event.
- Remove Unchanged labels. Modified fields display **Previously: <saved value>**
  (or Not set), alongside the subtle field styling. Invalid partial dates remain
  visibly invalid and count as unsaved even if their DOM value is empty.
- Use **Add a comment (optional)**, **Add context about this update…**, and helper
  text explaining inclusion in update history. Retain the 2,000-character limit.
- Align labels/inputs. Right-align **Cancel**, then **Save changes**. A standalone
  comment still uses **Save comment**. Enable saving only for a valid real change
  or valid nonblank comment. Show a textual **Unsaved changes** indicator.
- Closing with Escape, the close control, or modal Cancel, and switching to
  another requirement/All requirements, asks before discarding an editable dirty
  draft. Declining preserves exact inputs, including partial dates. Accepting
  discards the draft without a write. Clean drafts need no confirmation.
- Opening the same requirement reuses its inline draft. A different selection
  applies the same warning. Cancel in the inline editor keeps its existing
  editor-dismiss behavior. Modal Cancel closes the dialog after the guard.
- Submitted, frozen operations are never discarded by these controls. Closing
  preserves them for explicit reconciliation. Existing pending-comment context
  restrictions and pending-save blocking remain in force. Same-version refresh
  preserves inputs; stale/archived refreshes retain existing safe reconciliation
  and comment-retention behavior, with visible feedback.
- Clear a matching committed manual draft only when its confirmed UUID appears
  in coherent saved history. Preserve unsent comments on conflict, including a
  failed refresh; archived comments remain copyable beside saved read-only values.
- Scope operation feedback to its provider/requirement. Refresh status choices
  in place without replacing a same-version date/comment draft. Keep inline
  actions within the mobile viewport as well as the modal form.
- Preserve native dialog semantics, focus trapping/return, visible focus, and
  labels/descriptions. Modified-field and draft meaning must remain textual.

## History evidence

Keep immutable original evidence, supporting text, review outcomes, timestamp,
simulated author role where retained, and attached comments. Show actual changed
values as previous → new; omit identical-value lines for manual edits and redundant
applied-value summaries. Suggestion reviews retain a single applied-value line for
unchanged fields so a correction back to the saved value remains explicit.
Rejected suggestions clearly state that no change was applied and
retain their captured saved-at-review values in a compact line.
Keep requirement names on all-requirement cards and exact accessible card labels.
Do not invent person identities or missing author metadata.

## Boundaries and verification

The checklist controller retains requests/recovery and draft identity. A focused
editor component owns field DOM/presentation/validation; the dialog mounts it via
callbacks. Navigation coordination uses controller-owned draft state. Neither
the dialog nor editor component performs HTTP, storage, or model calls.

Browser tests cover hierarchy, immediate Manager editing, read-only roles/archive,
reverted/invalid/comment-only changes, guard accept/decline through every close
route and dropdown changes, exact scope, refreshing, saved history, recovery,
keyboard focus, and narrow layouts. Retain existing backend/integration checks.
Run Ruff, mypy, full isolated PostgreSQL suite, fresh review, and PR CI.
