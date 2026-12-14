"""Native shared personal/demo login page with no embedded credentials."""

from html import escape

LOGIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in · Onboard HQ</title>
<link rel="icon" type="image/svg+xml" href="/static/favicon.svg?v=plumeria-1">
<link rel="stylesheet" href="/static/brand.css"><link rel="stylesheet" href="/static/auth.css?v=2"></head>
<body class="login-page"><main class="login-shell">
<div class="login-story">
<div class="brand"><svg class="brand-mark" viewBox="0 0 48 48" aria-hidden="true"><path fill="currentColor" d="M3 24l7-7 12 12L41 9l7 7-26 27z"/></svg>Onboard HQ</div>
<h1>From hire to<br>first day.</h1>
<p>Track each provider’s requirements, deadlines, and proposed start date in one place.</p>
<img class="login-art" src="/static/onboarding-landscape.png" alt="">
</div>
<div class="login-form-panel"><div class="signin-form"><h2>Sign in</h2>
<form id="login-form" method="post" action="/auth/login"><label for="username">Username</label>
<input id="username" name="username" autocomplete="username" required>
<label for="password">Password</label><div class="password-field">
<input id="password" name="password" type="password" autocomplete="current-password" required>
<button id="toggle-password" class="password-toggle" type="button" aria-label="Show password" aria-controls="password" aria-pressed="false">
<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="3" fill="none" stroke="currentColor" stroke-width="2"/></svg></button></div>
<p id="login-context" hidden>Logging in again will replace this browser's current session. Demo changes will be removed.</p>
<button id="login-submit" class="signin-submit" type="submit" disabled>Sign in</button>
<p id="login-status" role="status" aria-live="polite">Checking session…</p>
</form>
</div></div></main><script type="module" src="/static/login.js?v=2"></script></body></html>"""


def render_login_page(site_key: str | None) -> str:
    challenge = (
        '<section id="demo-challenge" data-site-key="'
        + escape(site_key or "", quote=True)
        + '" hidden aria-label="Demo verification">'
        '<p>Verify to try the public demo.</p><div id="challenge-widget"></div>'
        '<p id="challenge-status" role="status" aria-live="polite"></p>'
        '<button id="challenge-retry" type="button" hidden>Retry verification</button></section>'
    )
    return (
        LOGIN_PAGE.replace(
            '<button id="login-submit"', challenge + '<button id="login-submit"'
        )
        .replace("/static/login.js?v=2", "/static/login.js?v=3")
        .replace("/static/auth.css?v=2", "/static/auth.css?v=3")
    )
