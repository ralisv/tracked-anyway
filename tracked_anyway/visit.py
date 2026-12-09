"""One visit: load a page, wait, and return its state. The network log comes from Playwright's HAR recording."""

import io
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import Browser, BrowserContext, Frame, Page, Playwright, Request, Response
from playwright.sync_api import Error as PlaywrightError

from tracked_anyway.consent.dialog import OPEN_SHADOW, find_dialogs

HOOKS = Path(__file__).with_name("hooks.js")
STORAGE_JS = "() => ({origin: location.origin, local: {...localStorage}, session: {...sessionStorage}})"


def launch(p: Playwright, headless: bool = True) -> Browser:
    return p.chromium.launch(
        executable_path=os.environ["CHROMIUM_BIN"],
        headless=headless,
        args=[
            "--use-angle=vulkan",
            "--enable-features=Vulkan",
            "--ignore-gpu-blocklist",
            "--disable-blink-features=AutomationControlled",
        ],
    )


def new_context(browser: Browser, har_path: Path) -> tuple[BrowserContext, list[dict[str, Any]]]:
    """A Czech-looking browser profile that logs all traffic to har_path when closed,
    and the list where hooks.js reports calls to fingerprinting APIs."""
    major = browser.version.split(".")[0]
    context = browser.new_context(
        user_agent=f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36",
        locale="cs-CZ",
        timezone_id="Europe/Prague",
        viewport={"width": 1920, "height": 1080},
        record_har_path=har_path,
        record_har_content="omit",
    )
    fingerprinting: list[dict[str, Any]] = []
    context.expose_function("__fpReport", lambda batch: fingerprinting.extend(batch))
    context.add_init_script(path=HOOKS)
    context.add_init_script(path=OPEN_SHADOW)
    return context, fingerprinting


def frame_storage(frame: Frame) -> dict[str, Any]:
    try:
        storage = frame.evaluate(STORAGE_JS)
    except PlaywrightError as e:
        storage = {"error": str(e).splitlines()[0]}
    return {"url": frame.url, "parent": frame.parent_frame and frame.parent_frame.url, **storage}


def screenshot(page: Page) -> bytes:
    """The visible part of the page as AVIF: about a third of a JPEG's size, with small text still sharp."""
    out = io.BytesIO()
    Image.open(io.BytesIO(page.screenshot())).convert("RGB").save(out, "AVIF", quality=50, speed=6)
    return out.getvalue()


def server_html(response: Response | None) -> str | None:
    """The page as the server sent it, before scripts changed it; None if there is no body."""
    try:
        return response and response.text()
    except PlaywrightError:
        return None


def visit(page: Page, url: str, fingerprinting: list, dwell: float = 15) -> tuple[dict[str, Any], bytes]:
    """Loads url, waits dwell seconds, and returns the page's state and a screenshot. The state
    takes the fingerprinting reports so far. Request bodies are kept here, because the HAR log
    without contents drops them."""
    posts = []

    def on_request(request: Request) -> None:
        if body := request.post_data_buffer:
            posts.append({"url": request.url, "body": body[:100_000].decode(errors="replace")})

    page.on("request", on_request)
    state: dict[str, Any] = {"url": url, "start": datetime.now(UTC).isoformat(), "error": None}
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        state |= {"status": response and response.status, "server_html": server_html(response)}
    except PlaywrightError as e:
        state["error"] = str(e).splitlines()[0]
    page.wait_for_timeout(dwell * 1000)
    page.wait_for_load_state("domcontentloaded")  # a navigation still under way, e.g. to an error page
    page.remove_listener("request", on_request)
    state |= {
        "posts": posts,
        "end": datetime.now(UTC).isoformat(),
        "final_url": page.url,
        "html": page.content(),
        "text": page.evaluate("document.body?.innerText"),
        "frames": [frame_storage(f) for f in page.frames],
        "consent": find_dialogs(page),
        "cookies": page.context.cookies(),
        "fingerprinting": fingerprinting.copy(),
    }
    fingerprinting.clear()
    return state, screenshot(page)
