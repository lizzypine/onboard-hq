# Login and dashboard visual refresh

## Intent

Apply the supplied cream-and-green Onboard HQ references to the existing login and dashboard. Keep the app’s current onboarding elements and saved workflows, make demo identity and logout easy to find, and preserve the visible distinction between simulated Manager and Non-manager.

## Approach

The proposed approach is to restyle the existing pages and reuse their current controls, controller wiring and dialogs. This follows the user’s request to keep the elements already present.

A replacement provider-overview/table homepage would resemble the second reference more literally but would replace the selected-provider workflow; it is outside this change. A colors-only update would leave the requested account placement, banner hierarchy and illustrated login incomplete.

## Login

- Use the reference’s two-column composition: a cream brand/illustration panel and a light sign-in panel. Stack them on narrow screens without horizontal scrolling.
- Use the existing checkmark identity as a native vector mark, dark green typography, a serif “From hire to first day.” headline and the reference’s onboarding description.
- Add a project-local Hawaiian hills-and-path illustration derived from the latest supplied reference: layered green hills, a winding trail, white plumeria with yellow centers, and a soft peach-and-gold sunrise sky with delicate cloud wisps, without a clinic building or palms. Keep all labels and marketing copy as real HTML, rather than text inside the image. Reuse the artwork in the dashboard hero.
- Keep the same username/password form, private account support, exact demo credentials, autocomplete, session checks and generic errors. Use consistent “Sign in” presentation.
- Add an accessible show/hide password control. It changes the current input’s visibility only and never saves its value.
- The “Use demo credentials” helper fills only the username `demo` and focuses the password input; it does not reveal, embed or bypass the existing shared password. Explain that the shared password is still required.

## Dashboard

- Put the existing demo warning first, above the application header, at full width. Keep its exact sentence: “You are in demo mode. Logging out will remove any changes made during this session.”
- Give this warning a high-contrast dark amber background with light text, visibly distinct from the cream Manager background and green controls.
- Use a white application header with the checkmark/Onboard HQ identity at the left and the existing account-kind label and Log out button aligned at the top right. Keep both controls explicit rather than hiding logout in a new account menu.
- Add a restrained cream “Provider onboarding” hero with the matching hills-and-path artwork. Keep the current explanatory/startup notices, clearly labeled simulated role switch, provider selection and creation/lifecycle controls, checklist, updates/review controls, saved history dialogs and bottom-right Ask AI launcher.
- Use the reference’s green accents, cream, generous spacing and clear typography across the existing controls. Do not add mock review-queue counts, a new provider-search feature, or new navigation destinations from the example.
- Keep Manager’s warm cream body/background and badge visibly different from Non-manager’s cool neutral background. Continue driving appearance from the accepted simulated role, including guarded switches and the Manager default after reload.
- Let the account controls wrap cleanly on phones while retaining their place in the header. Preserve the current mobile checklist and native date-input behavior.

## Licensing source section and permissions

The fourth licensing-documents section remains visible in demo and personal sessions. Demo sessions display published documents and their retained originals read-only, in either simulated role. Personal Non-manager views also stay read-only. Draft access, editing, review/publication, withdrawal and reindexing controls remain restricted to the authenticated personal owner in simulated Manager mode.

Keep the source catalog and retained-source links visible. Label demo views “Read-only in demo mode.” Show the source-review dialog, draft content, publication controls and existing recovery behavior only for personal Manager views. Separate catalog visibility from management capability; never request owner-only draft/review options or operation receipts in a read-only view. Reuse existing published-source read permissions without granting new write privileges.

## Boundaries

No database migration, data reset, new account-creation page, auth bypass, change to credentials, new staff permissions, model call behavior or question retention. Keep `docs/proposal.md` unchanged. Account provisioning continues through the existing private terminal command.

The artwork, theme/layout styling and any login-only visibility/helper logic belong in focused static files. Preserve existing DOM IDs and controller responsibilities; update presentation tests to the actual labels without weakening their behavioral assertions.

## Verification

Verify desktop and phone layouts, keyboard use, password visibility/helper behavior, exact banner copy and prominence, account alignment, coherent session bootstrap, two distinct role backgrounds, personal Manager source management, and read-only document visibility in both demo roles and personal Non-manager. Ensure read-only views cannot expose drafts or write controls. Reuse the protected browser fixtures and blocked-model guards. Run Ruff, mypy, the full disposable PostgreSQL/browser suite and GitHub checks before handing over the implementation PR. No live rollout is included in this UI change.
