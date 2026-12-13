"""Native shared personal/demo login page with no embedded credentials."""

LOGIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Log in · Onboard HQ</title><link rel="stylesheet" href="/static/auth.css"></head>
<body class="login-page"><main class="login-card"><h1>Onboard HQ</h1>
<p>Log in with your personal account or the shared demo credentials.</p>
<form id="login-form" method="post" action="/auth/login"><label for="username">Username</label>
<input id="username" name="username" autocomplete="username" required>
<label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required>
<p id="login-context" hidden>Logging in again will replace this browser's current session. Demo changes will be removed.</p>
<button id="login-submit" type="submit" disabled>Log in</button>
<p id="login-status" role="status" aria-live="polite">Checking session…</p>
</form></main><script type="module" src="/static/login.js"></script></body></html>"""
