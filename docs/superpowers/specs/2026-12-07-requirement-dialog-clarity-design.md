# Requirement dialog clarity

Make activity controls visually consistent and clarify the relationship between
editing a requirement and reading its saved activity. Keep `docs/proposal.md`
unchanged and retain all current data, authorization, review and recovery rules.

Use two real native buttons in one Activity group beneath the edit form. “View
requirement activity” is blue with white text; “View all activity” is pale gray
with dark text. They have equal height and padding, appear side by side where
space permits, and stack at phone width. Include the short explanation “Review
saved changes, comments and update decisions.” Color supplements the labels.

The requirement button toggles its activity panel inline with aria-expanded and
aria-controls. When expanded its label is “Hide requirement activity”. It starts
collapsed on every dialog opening and requirement selection; same-provider refresh
keeps its current visibility. Hide the panel's keyboard controls when collapsed.
The all-activity button retains the existing same-dialog All requirements
navigation and dirty/frozen draft guards. In the all-requirements view show saved
activity directly and hide both redundant action buttons. Preserve the requirement
filter and original-row focus restoration. Do not introduce tabs or a new dialog.

Use a restrained blue information banner for nonempty edit/comment feedback,
including saved, pending and error wording; do not infer success from arbitrary
message text. Keep live-region roles, exact messages, retry controls and requirement
scoping. Give the date field more horizontal room within the dialog's three-column
form and retain one-column phone layout. Scope these style changes to this dialog.

Selected approach: matching native buttons with an explicit controlled panel,
following the user's requested direction. Styling the existing disclosure would
retain different control types; converting activity to persistent tabs would
change the edit/navigation behavior. The selected approach keeps the current
collapsed-on-open behavior while making the visible controls consistent.

This supersedes only the affected native-disclosure presentation in the December 1
dashboard simplification design and activity presentation in the December 6 update
controls design. It does not change licensing guidance, persistence, model calls,
form submission, save feedback content or review workflows.
