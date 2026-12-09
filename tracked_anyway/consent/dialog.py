"""Finds consent dialogs on a page, in every frame and shadow root, and asks the TCF API which consent
tool runs them. Shadow roots are all open because new_context adds OPEN_SHADOW to every page."""

import json
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page

HERE = Path(__file__).parent
OPEN_SHADOW = HERE / "open_shadow.js"
RULES = json.loads((HERE / "rules.json").read_bytes())
DIALOG_JS = (HERE / "dialog.js").read_text()
TCF_PING_JS = """() => new Promise((resolve) => {
  if (typeof window.__tcfapi !== "function") return resolve(null);
  setTimeout(() => resolve({ error: "no answer in 2 s" }), 2000);
  window.__tcfapi("ping", 2, resolve);
})"""


def frame_dialogs(frame: Frame) -> list[dict[str, Any]]:
    """The dialogs in one frame, with boxes in page coordinates; none if the frame is hidden."""
    try:
        dialogs = frame.evaluate(DIALOG_JS, RULES)
        offset = frame.frame_element().bounding_box() if frame.parent_frame else {"x": 0, "y": 0}
    except PlaywrightError:
        return []
    if not offset:
        return []
    for item in [*dialogs, *(b for d in dialogs for b in d["buttons"])]:
        item["box"]["x"] += round(offset["x"])
        item["box"]["y"] += round(offset["y"])
    return [d | {"frame": frame.url} for d in dialogs]


def find_dialogs(page: Page) -> dict[str, Any]:
    """Every likely consent dialog on the page, the one with the most kinds of buttons first, and the
    TCF API's answer to ping (None if the page has no TCF API)."""
    dialogs = sorted((d for f in page.frames for d in frame_dialogs(f)), key=lambda d: -d["score"])
    try:
        tcf = page.evaluate(TCF_PING_JS)
    except PlaywrightError as e:
        tcf = {"error": str(e).splitlines()[0]}
    return {"tcf": tcf, "dialogs": dialogs}
