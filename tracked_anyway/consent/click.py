"""Clicks through a consent dialog to "reject all" or "accept all" the way a visitor would: the choice
itself if a dialog offers it, otherwise its settings or a teaser box, a few clicks at most. Without a
reject button, saving with every switch turned off rejects too."""

import re
from contextlib import suppress
from typing import Any, Literal

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from tracked_anyway.consent.dialog import RULES, element, find_dialogs, switch_off
from tracked_anyway.visit import screenshot

Choice = Literal["reject", "accept"]
Dialog = dict[str, Any]
Button = dict[str, Any]
ALL = re.compile("|".join(RULES["all"]), re.IGNORECASE)
STEPS = {"reject": ("reject", "save", "settings"), "accept": ("accept", "settings")}  # what to click, best first
FINAL = {"reject": ("reject", "save"), "accept": ("accept",)}  # clicks that make the choice


def usable(dialog: Dialog, button: Button) -> bool:
    """False for a save button in a dialog without switches, e.g. "Potvrdit a pokračovat": with nothing
    to turn off, saving accepts."""
    return button["kind"] != "save" or bool(dialog["switches"])


def z_index(dialog: Dialog) -> int:
    return int(dialog["zIndex"]) if dialog["zIndex"].lstrip("-").isdigit() else 0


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
    """The dialog and button to click next: a button of the chosen kind; for reject, else a save button
    in a dialog with switches; else a settings button; else a teaser without buttons (button None).
    Prefers buttons that say "all" over ones for a single purpose, then the dialog on top. Skips what
    was clicked before, unless the click failed and a later one worked: e.g. a button under another
    dialog, closed since."""
    last_worked = max((i for i, c in enumerate(clicks) if not c["error"]), default=-1)
    tried = {(c["frame"], c["dialog"], c["text"]) for i, c in enumerate(clicks) if not c["error"] or i > last_worked}
    for kind in STEPS[choice]:
        options = [
            (dialog, button)
            for dialog in dialogs
            for button in dialog["buttons"]
            if button["kind"] == kind
            and usable(dialog, button)
            and (dialog["frame"], dialog["index"], button["text"]) not in tried
        ]
        if options:
            return min(options, key=lambda option: (not ALL.search(option[1]["text"]), -z_index(option[0])))
    for dialog in dialogs:
        if dialog["clickable"] and not dialog["kinds"] and (dialog["frame"], dialog["index"], None) not in tried:
            return dialog, None
    return None


def click(page: Page, dialog: Dialog, button: Button | None) -> dict[str, Any]:
    """Clicks the button (the dialog itself if None) with the real mouse, after scrolling it into view,
    then lets the page settle. If something covers it, e.g. a newsletter popup a visitor would close
    first, clicks it from a script instead. Before a save button, turns off the dialog's switches.
    Returns what was clicked, how and how many switches it turned off, with the error if it failed."""
    text = button["text"] if button else None
    kind = button["kind"] if button else None
    error, switched, by_script = "not found", 0, False
    for frame in (f for f in page.frames if f.url == dialog["frame"]):
        try:
            if kind == "save":
                switched = switch_off(frame, dialog["index"])
            if not (target := element(frame, dialog["index"], text)):
                continue
            try:
                target.click(timeout=5000)
            except PlaywrightError:
                target.dispatch_event("click")
                by_script = True
            error = None
            break
        except PlaywrightError as e:
            error = str(e).splitlines()[0]
    page.wait_for_timeout(2000)
    with suppress(PlaywrightError):  # a page still loading after 30 s is looked at as it is
        page.wait_for_load_state("domcontentloaded")
    return {
        "frame": dialog["frame"],
        "dialog": dialog["index"],
        "text": text,
        "kind": kind,
        "switched_off": switched,
        "by_script": by_script,
        "error": error,
    }


def click_through(page: Page, choice: Choice, max_clicks: int = 5) -> tuple[dict[str, Any], list[bytes]]:
    """Clicks toward choice. Returns the log, one step per screen (its URL, the dialogs found and what
    was clicked there), and a screenshot of every screen. result is "done" once a click made the choice
    (see FINAL) and no dialog offers to make it any more, "no dialog" if there was none to begin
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
        chosen = bool(clicks) and clicks[-1]["kind"] in FINAL[choice] and not clicks[-1]["error"]
        offered = any(
            button["kind"] in FINAL[choice] and usable(dialog, button)
            for dialog in found["dialogs"]
            for button in dialog["buttons"]
        )
        if chosen and not offered:
            result = "done"
        elif len(clicks) >= max_clicks:
            result = "too many clicks"
        elif not (target := next_click(found["dialogs"], choice, clicks)):
            result = "stuck" if clicks or found["dialogs"] else "no dialog"
        else:
            steps[-1]["clicked"] = click(page, *target)
    return {"choice": choice, "result": result, "steps": steps}, shots
