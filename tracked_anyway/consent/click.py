"""Clicks through a consent dialog to "reject all" or "accept all" the way a visitor would: the choice
itself if a dialog offers it, otherwise its settings or a teaser box, a few clicks at most."""

import re
from typing import Any, Literal

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from tracked_anyway.consent.dialog import RULES, element, find_dialogs
from tracked_anyway.visit import screenshot

Choice = Literal["reject", "accept"]
Dialog = dict[str, Any]
Button = dict[str, Any]
ALL = re.compile("|".join(RULES["all"]), re.IGNORECASE)


def look(page: Page) -> dict[str, Any]:
    """find_dialogs, but if there are none, looks once more after 3 s: a dialog may still be loading,
    e.g. on a page the last click opened. None after that means none: the choice worked, or there is
    nothing to click."""
    found = find_dialogs(page)
    if not found["dialogs"]:
        page.wait_for_timeout(3000)
        found = find_dialogs(page)
    return found


def next_click(
    dialogs: list[Dialog], choice: Choice, clicks: list[dict[str, Any]]
) -> tuple[Dialog, Button | None] | None:
    """The dialog and button to click next: a button of the chosen kind, else a settings button, else a
    teaser without buttons (button None). Prefers buttons that say "all" over ones for a single purpose,
    then the best dialog. Skips what was clicked before."""
    tried = {(c["frame"], c["text"]) for c in clicks}
    for kind in (choice, "settings"):
        options = [
            (dialog, button)
            for dialog in dialogs
            for button in dialog["buttons"]
            if button["kind"] == kind and (dialog["frame"], button["text"]) not in tried
        ]
        if options:
            return min(options, key=lambda option: not ALL.search(option[1]["text"]))
    for dialog in dialogs:
        if dialog["clickable"] and not dialog["kinds"] and (dialog["frame"], None) not in tried:
            return dialog, None
    return None


def click(page: Page, dialog: Dialog, button: Button | None) -> dict[str, Any]:
    """Clicks the button (the dialog itself if None) with the real mouse, after scrolling it into view,
    then lets the page settle. Returns what was clicked, with the error if the click failed."""
    text = button["text"] if button else None
    error = "not found"
    for frame in (f for f in page.frames if f.url == dialog["frame"]):
        try:
            if target := element(frame, dialog["index"], text):
                target.click(timeout=5000)
                error = None
                break
        except PlaywrightError as e:
            error = str(e).splitlines()[0]
    page.wait_for_timeout(2000)
    page.wait_for_load_state("domcontentloaded")
    kind = button["kind"] if button else None
    return {"frame": dialog["frame"], "dialog": dialog["index"], "text": text, "kind": kind, "error": error}


def click_through(page: Page, choice: Choice, max_clicks: int = 4) -> tuple[dict[str, Any], list[bytes]]:
    """Clicks toward choice. Returns the log, one step per screen (its URL, the dialogs found and what
    was clicked there), and a screenshot of every screen. result is "done" once a button of the chosen
    kind was clicked and no dialog offers that choice any more, "no dialog" if there was none to begin
    with, "stuck" if nothing is left to try, and "too many clicks" after max_clicks."""
    steps: list[dict[str, Any]] = []
    shots: list[bytes] = []
    result = None
    while not result:
        # Record the screen as it is now.
        found = look(page)
        steps.append({"url": page.url, "consent": found, "clicked": None})
        shots.append(screenshot(page))

        # Stop, or click the next thing.
        clicks = [step["clicked"] for step in steps if step["clicked"]]
        chosen = bool(clicks) and clicks[-1]["kind"] == choice and not clicks[-1]["error"]
        offered = any(button["kind"] == choice for dialog in found["dialogs"] for button in dialog["buttons"])
        if chosen and not offered:
            result = "done"
        elif len(clicks) >= max_clicks:
            result = "too many clicks"
        elif not (target := next_click(found["dialogs"], choice, clicks)):
            result = "stuck" if clicks or found["dialogs"] else "no dialog"
        else:
            steps[-1]["clicked"] = click(page, *target)
    return {"choice": choice, "result": result, "steps": steps}, shots
