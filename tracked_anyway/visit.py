"""One visit: load a page, wait, and save its state. The network log comes from Playwright's HAR recording.

python -m tracked_anyway.visit https://www.idnes.cz/ --show
"""

import argparse
import json
import os
from compression import zstd
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Browser, BrowserContext, Frame, Page, Playwright, Request, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from tracked_anyway.consent.dialog import OPEN_SHADOW, find_dialogs

ROOT = Path(__file__).resolve().parent.parent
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


def visit(page: Page, url: str, fingerprinting: list, dwell: float = 15) -> tuple[dict[str, Any], bytes]:
    """Loads url, waits dwell seconds, and returns the page's state and a JPEG screenshot. The state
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
        state["status"] = response and response.status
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
    return state, page.screenshot(type="jpeg", quality=70)


def save(folder: Path, name: str, state: dict[str, Any], screenshot: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.jpg").write_bytes(screenshot)
    (folder / f"{name}.json.zst").write_bytes(zstd.compress(json.dumps(state, ensure_ascii=False).encode()))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--show", action="store_true", help="open a real window instead of a hidden browser")
    args = ap.parse_args()
    folder = ROOT / "data" / "raw" / urlparse(args.url).hostname

    with sync_playwright() as p:
        browser = launch(p, headless=not args.show)
        context, fingerprinting = new_context(browser, folder / "visit.har.zip")
        state, screenshot = visit(context.new_page(), args.url, fingerprinting)
        context.close()
    save(folder, "visit", state, screenshot)
    print(f"{state['final_url']}: status {state.get('status')}, {state['error'] or 'no error'} → {folder}")


if __name__ == "__main__":
    main()
