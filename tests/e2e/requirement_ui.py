"""Explicit interactions shared by requirement-dialog browser scenarios."""


def expand_history(dialog):
    section = dialog.locator("#history-disclosure")
    if not section.evaluate("node => node.open"):
        section.locator("summary").click()


def close_requirement(page, *, discard=False):
    dialog = page.locator("#history-dialog")
    if dialog.evaluate("node => node.open"):
        if discard:
            page.once("dialog", lambda prompt: prompt.accept())
        page.keyboard.press("Escape")
