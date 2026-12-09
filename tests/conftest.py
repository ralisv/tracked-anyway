import pytest
from playwright.sync_api import sync_playwright

from tracked_anyway.visit import launch


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        browser = launch(p)
        yield browser
        browser.close()
