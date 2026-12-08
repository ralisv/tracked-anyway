import os

from playwright.sync_api import sync_playwright


def test_chromium_starts_with_webgl():
    """The pinned Chromium starts under Playwright and has WebGL, which fingerprinting checks need."""
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ["CHROMIUM_BIN"],
                                    args=["--enable-unsafe-swiftshader"])
        page = browser.new_page()
        assert page.evaluate("!!document.createElement('canvas').getContext('webgl')")
        browser.close()
