# Plumeria favicon and sign-in cleanup

Use a compact, project-native SVG plumeria with five white petals, a yellow center
and a green circular background for legibility on light and dark browser tabs.
Both login and dashboard link to the same versioned icon. Permit unauthenticated
GET/HEAD access to that exact favicon path alongside the existing login assets.

Remove the sign-in page's “Use demo credentials” helper, its supporting hint,
click handler and unused styles. Both account kinds continue using the existing
username/password form. The password visibility control and session checks remain.
This supersedes the helper requirement in the prior visual-refresh design.

Version the changed login script and stylesheet URLs so existing browser caches
cannot run the removed helper handler against the new markup. Keep authentication,
private asset access, saved data and the rest of the approved layout unchanged.
No schema, model, production deployment or account-provisioning changes.
