from pathlib import Path
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Route, sync_playwright

from tracked_anyway.visit import launch, new_context

PAGES = Path(__file__).with_name("pages")
HEADERS = {"http://site.test/": {"set-cookie": "server=1; Max-Age=3600"}}


def serve(route: Route) -> None:
    """Answers http://<host>/<path> with tests/pages/<host>/<path> (index.html for /), or else empty."""
    url = urlparse(route.request.url)
    file = PAGES / url.netloc / (url.path[1:] or "index.html")
    if file.is_file():
        route.fulfill(path=file, headers=HEADERS.get(route.request.url))
    else:
        route.fulfill(status=204)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        browser = launch(p)
        yield browser
        browser.close()


@pytest.fixture
def fake_web(browser, tmp_path):
    """A browser profile, logging to tmp_path/v.har.zip, whose requests tests/pages answers instead of
    the network; and its fingerprinting list."""
    context, fingerprinting = new_context(browser, tmp_path / "v.har.zip")
    context.route("**/*", serve)
    yield context, fingerprinting
    context.close()
