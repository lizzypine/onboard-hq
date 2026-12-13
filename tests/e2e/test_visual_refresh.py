"""Protected sign-in and page chrome retain safe controls on phones and desktops."""

import pytest
from playwright.sync_api import expect

PASSWORD = "synthetic-browser-demo-password"


@pytest.mark.parametrize("width", [1440, 390])
def test_login_password_visibility_and_public_artwork(protected_page, width):
    page, server = protected_page
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(server.url + "/login")
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    expect(page.locator(".login-art")).to_be_visible()
    assert page.locator(".login-art").evaluate("img => img.complete && img.naturalWidth > 0")
    expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
    expect(page.get_by_role("button", name="Use demo credentials", exact=True)).to_have_count(0)
    page.get_by_label("Username", exact=True).fill("demo")
    password = page.get_by_label("Password", exact=True)
    expect(password).to_have_value("")
    password.fill("private typing stays here")
    page.get_by_role("button", name="Show password", exact=True).click()
    expect(password).to_have_attribute("type", "text")
    page.get_by_role("button", name="Hide password", exact=True).click()
    expect(password).to_have_attribute("type", "password")
    assert PASSWORD not in page.content()
    assert page.request.get(server.url + "/static/onboarding.js").status == 401
    assert page.request.get(server.url + "/knowledge/documents").status == 401
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    password.fill(PASSWORD)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()


def test_favicon_loads_on_login_and_dashboard(protected_page):
    from tests.e2e.test_login_sessions import sign_in

    page, server = protected_page
    page.goto(server.url + "/login")
    icon = page.locator('link[rel="icon"]')
    expect(icon).to_have_count(1)
    href = icon.get_attribute("href")
    response = page.request.get(server.url + href)
    assert response.status == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    sign_in(page, server.url)
    expect(page.locator('link[rel="icon"]')).to_have_attribute("href", href)


@pytest.mark.parametrize("width", [1440, 390])
def test_dashboard_banner_header_and_role_colors(protected_page, width):
    from tests.e2e.test_login_sessions import sign_in

    page, server = protected_page
    page.set_viewport_size({"width": width, "height": 900})
    sign_in(page, server.url)
    banner = page.locator("#demo-session-banner")
    header = page.get_by_role("banner")
    expect(banner).to_be_visible()
    expect(header.get_by_role("button", name="Log out", exact=True)).to_be_visible()
    expect(header.locator("#account-kind")).to_have_text("Demo session")
    expect(page.get_by_role("heading", name="Provider onboarding", exact=True)).to_be_visible()
    assert page.locator(".hero-art").evaluate("img => img.complete && img.naturalWidth > 0")
    bounds, header_bounds = banner.bounding_box(), header.bounding_box()
    assert bounds["y"] == 0 and bounds["width"] == width
    assert bounds["y"] + bounds["height"] <= header_bounds["y"]
    assert banner.evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(133, 66, 0)"
    expect(page.locator("body")).to_have_css("background-color", "rgb(255, 246, 229)")
    page.get_by_label("Simulated role", exact=True).select_option("proposer")
    expect(page.locator("body")).not_to_have_css("background-color", "rgb(255, 246, 229)")
    expect(page.get_by_label("Provider", exact=True)).to_be_enabled()
    expect(page.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_dashboard_identity_waits_for_session_confirmation(protected_page):
    from tests.e2e.test_login_sessions import sign_in

    page, server = protected_page
    sign_in(page, server.url)
    page = page.context.new_page()
    held = []
    page.route("**/auth/session", lambda route: held.append(route))
    page.goto(server.url, wait_until="domcontentloaded")
    expect(page.locator("body")).to_have_attribute("data-session-pending", "")
    expect(page.get_by_role("banner")).to_be_hidden()
    expect(page.locator("#demo-session-banner")).to_be_hidden()
    for route in held:
        route.continue_()
    page.unroute("**/auth/session")
    expect(page.get_by_role("banner")).to_be_visible()
    expect(page.locator("#account-kind")).to_have_text("Demo session")
