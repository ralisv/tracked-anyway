"""Finds consent dialogs on a page, in every frame and shadow root, and asks the TCF API which consent
tool runs them. Shadow roots are all open because new_context adds OPEN_SHADOW to every page."""

import json
from pathlib import Path
from typing import Any

from playwright.sync_api import ElementHandle, Frame, Page
from playwright.sync_api import Error as PlaywrightError

HERE = Path(__file__).parent
OPEN_SHADOW = HERE / "open_shadow.js"
RULES = json.loads((HERE / "rules.json").read_bytes())
DIALOG_JS = (HERE / "dialog.js").read_text()
TCF_PING_JS = """() => new Promise((resolve) => {
  if (typeof window.__tcfapi !== "function") return resolve(null);
  setTimeout(() => resolve({ error: "no answer in 2 s" }), 2000);
  window.__tcfapi("ping", 2, resolve);
})"""


def read(frame: Frame, js: str, arg: Any = None) -> Any:
    """What js returns in frame, like frame.evaluate, but given up after 5 s: evaluate waits forever on a
    frame whose page never arrives. js must return something truthy, which wait_for_function waits for."""
    return frame.wait_for_function(js, arg=arg, timeout=5_000, polling=100).json_value()


def frame_dialogs(frame: Frame) -> list[dict[str, Any]]:
    """The dialogs in one frame, numbered in the frame's order, with boxes in page coordinates; none if
    the frame is hidden."""
    try:
        dialogs = read(frame, DIALOG_JS, {"rules": RULES, "pick": None})
        offset = frame.frame_element().bounding_box() if frame.parent_frame else {"x": 0, "y": 0}
    except PlaywrightError:
        return []
    if not offset:
        return []
    for item in [*dialogs, *(b for d in dialogs for b in d["buttons"])]:
        item["box"]["x"] += round(offset["x"])
        item["box"]["y"] += round(offset["y"])
    return [d | {"frame": frame.url, "index": i} for i, d in enumerate(dialogs)]


def element(frame: Frame, index: int, text: str | None) -> ElementHandle | None:
    """The button labelled text in the frame's dialog number index, or the dialog itself if text is None."""
    return frame.evaluate_handle(DIALOG_JS, {"rules": RULES, "pick": {"index": index, "text": text}}).as_element()


def switch_off(frame: Frame, index: int) -> int:
    """Turns off the switches of the frame's dialog number index that are on and not locked; returns how many."""
    return frame.evaluate(DIALOG_JS, {"rules": RULES, "pick": {"index": index, "switchOff": True}}) or 0


def find_dialogs(page: Page) -> dict[str, Any]:
    """Every likely consent dialog on the page, the one with the most kinds of buttons first, and the
    TCF API's answer to ping (None if the page has no TCF API)."""
    dialogs = sorted((d for f in page.frames for d in frame_dialogs(f)), key=lambda d: -d["score"])
    try:
        tcf = page.evaluate(TCF_PING_JS)
    except PlaywrightError as e:
        tcf = {"error": str(e).splitlines()[0]}
    return {"tcf": tcf, "dialogs": dialogs}
