"""The walkthrough of one site. Two fresh browser profiles each record the site before any choice; then
one clicks "reject all", the other "accept all", and each loads the site again and records it after.

python -m tracked_anyway.walkthrough https://www.idnes.cz/ --show
"""

import argparse
import json
import subprocess
from compression import zstd
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Browser, Page, sync_playwright

from tracked_anyway.consent.click import Choice, click_through
from tracked_anyway.visit import full_screenshot, launch, new_context, visit

ROOT = Path(__file__).resolve().parent.parent
CHOICES: tuple[Choice, ...] = ("reject", "accept")


def versions(browser: Browser) -> dict[str, str]:
    """What made the data: the browser, Playwright, and the code's git commit ("-dirty" if changed since)."""
    code = subprocess.run(
        ["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return {"browser": browser.version, "playwright": version("playwright"), "code": code.stdout.strip()}


def branch(
    page: Page, url: str, choice: Choice, fingerprinting: list, dwell: float = 15
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Records url before any choice, clicks toward choice, then loads url again and records it after.
    Fingerprinting while clicking goes to the click log. Returns the record and the screenshots: before,
    before-full (the whole page), one after each click (step-<n> for click step n), after, after-full.
    Step 0 is the screen before. A full page Chrome couldn't take is left out."""
    before, before_shot = visit(page, url, fingerprinting, dwell)
    before_full = full_screenshot(page)
    clicks, step_shots = click_through(page, choice)
    clicks["fingerprinting"] = fingerprinting.copy()
    fingerprinting.clear()
    after, after_shot = visit(page, url, fingerprinting, dwell)
    after_full = full_screenshot(page)
    steps = {f"step-{i}": shot for i, shot in enumerate(step_shots) if i > 0}
    shots = {"before": before_shot, "before-full": before_full, **steps, "after": after_shot, "after-full": after_full}
    record = {"url": url, "choice": choice, "before": before, "clicks": clicks, "after": after}
    return record, {key: shot for key, shot in shots.items() if shot is not None}


def save(folder: Path, record: dict[str, Any], shots: dict[str, bytes]) -> None:
    """Writes each screenshot to <key>.avif, replacing those of an earlier try, then record to
    record.json.zst. The record comes last and whole (written under another name, then renamed), so it
    exists only if the branch finished. Dates from the page (Playwright makes JS dates datetimes, e.g. in
    a TCF answer) are saved as text."""
    for old in folder.glob("*.avif"):
        old.unlink()
    for key, shot in shots.items():
        (folder / f"{key}.avif").write_bytes(shot)
    part = folder / "record.json.zst.part"
    part.write_bytes(zstd.compress(json.dumps(record, ensure_ascii=False, default=str).encode()))
    part.replace(folder / "record.json.zst")


def finished(folder: Path) -> bool:
    return (folder / "record.json.zst").exists()


def walk_through(browser: Browser, url: str, folder: Path, dwell: float = 15) -> dict[str, str]:
    """Runs both branches, one after the other, each in a fresh profile, and saves each to
    folder/<choice>/, with the profile's network log as network.har.zip. Skips branches that finished
    before. Returns each branch's click result."""
    results = {}
    for choice in CHOICES:
        out = folder / choice
        if finished(out):
            continue
        out.mkdir(parents=True, exist_ok=True)
        context, fingerprinting = new_context(browser, out / "network.har.zip")
        record, shots = branch(context.new_page(), url, choice, fingerprinting, dwell)
        context.close()
        save(out, record | {"versions": versions(browser)}, shots)
        results[choice] = record["clicks"]["result"]
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--show", action="store_true", help="open real windows instead of hidden browsers")
    ap.add_argument("--folder", type=Path, help="where to save (default data/raw/<host>)")
    args = ap.parse_args()
    folder = args.folder or ROOT / "data" / "raw" / urlparse(args.url).hostname

    with sync_playwright() as p:
        browser = launch(p, headless=not args.show)
        results = walk_through(browser, args.url, folder)
        browser.close()
    print(f"{args.url}: {results} → {folder}")


if __name__ == "__main__":
    main()
