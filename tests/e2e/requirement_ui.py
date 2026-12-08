"""Explicit interactions shared by requirement-dialog browser scenarios."""


def expand_history(dialog):
    section = dialog.locator("#history-disclosure")
    if not section.is_visible():
        dialog.get_by_role("button", name="View requirement activity", exact=True).click()


def close_requirement(page, *, discard=False):
    dialog = page.locator("#history-dialog")
    if dialog.evaluate("node => node.open"):
        if discard:
            page.once("dialog", lambda prompt: prompt.accept())
        page.keyboard.press("Escape")


def open_all_history(page):
    dialog = page.locator("#history-dialog")
    if not dialog.evaluate("node => node.open"):
        page.locator(".requirement-history-trigger").first.click()
    if dialog.get_by_label("Requirement", exact=True).input_value():
        dialog.get_by_role("button", name="View all activity", exact=True).click()
    return dialog
