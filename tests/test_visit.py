import io
import json
import time
import zipfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import Error as PlaywrightError

from tracked_anyway.visit import TALLEST, full_screenshot, screenshot, settled, visit


def test_visit_records_page_state_and_network(fake_web, tmp_path):
    context, fingerprinting = fake_web
    state, screenshot = visit(context.new_page(), "http://site.test/", fingerprinting, dwell=1)
    context.close()

    assert state["status"] == 200 and state["error"] is None
    assert state["server_html"] == Path(__file__).with_name("pages").joinpath("site.test/index.html").read_text()
    assert "Ahoj světe" in state["text"]
    assert state["posts"] == [{"url": "http://tracker.test/collect", "body": "hello"}]
    assert {c["name"] for c in state["cookies"]} == {"server", "js"}
    frames = {f["origin"]: f for f in state["frames"]}
    assert frames["http://site.test"]["local"] == {"a": "1"}
    assert frames["http://site.test"]["session"] == {"b": "2"}
    assert frames["http://tracker.test"]["local"] == {"tp": "1"}
    assert state["consent"] == {"tcf": None, "dialogs": []}
    assert screenshot[4:12] == b"ftypavif"

    har = json.loads(zipfile.ZipFile(tmp_path / "v.har.zip").read("har.har"))
    requests = {e["request"]["url"]: e for e in har["log"]["entries"]}
    assert "http://tracker.test/pixel?id=42" in requests


def test_visit_survives_a_failed_load_without_the_pause(fake_web):
    context, fingerprinting = fake_web
    context.route("**/*", lambda route: route.abort())
    began = time.monotonic()
    state, _ = visit(context.new_page(), "http://down.test/", fingerprinting, dwell=5)
    assert state["error"].startswith("Page.goto: net::ERR_FAILED") and time.monotonic() - began < 2


def test_visit_survives_a_frame_whose_page_never_arrives(fake_web):
    context, fingerprinting = fake_web
    context.route("http://never.test/**", lambda route: None)  # never answered
    state, _ = visit(context.new_page(), "http://stall.test/", fingerprinting, dwell=0)
    stalled = [f for f in state["frames"] if f["url"] == ""]
    assert len(stalled) == 1 and "Timeout 5000ms exceeded" in stalled[0]["error"]
    assert state["text"] == "Ahoj"


def test_screenshot_does_not_wait_for_fonts_that_never_arrive(fake_web):
    context, _ = fake_web
    context.route("**/*.woff2", lambda route: None)  # never answered
    page = context.new_page()
    page.set_content(
        "<style>@font-face {font-family: f; src: url(http://site.test/f.woff2)}</style>"
        "<p style='font-family: f'>Ahoj</p>",
        wait_until="domcontentloaded",
    )
    assert screenshot(page)[4:12] == b"ftypavif"


def test_full_screenshot_takes_the_whole_page_without_scrolling(fake_web):
    context, _ = fake_web
    page = context.new_page()
    for height, expected in ((3000, 3000), (40_000, TALLEST)):
        page.set_content(f"<body style='margin: 0'><div style='height: {height}px; width: 5000px'></div>")
        shot = full_screenshot(page)
        assert shot and Image.open(io.BytesIO(shot)).size == (1920, expected)
        assert page.evaluate("scrollY") == 0


def test_visit_reads_a_page_in_its_own_charset(fake_web):
    context, fingerprinting = fake_web
    html = "<p>Příliš žluťoučký kůň</p>"
    context.route(
        "http://old.test/",
        lambda r: r.fulfill(body=html.encode("cp1250"), content_type="text/html; charset=windows-1250"),
    )
    state, _ = visit(context.new_page(), "http://old.test/", fingerprinting, dwell=0)
    assert state["server_html"] == html


def test_settled_reads_again_while_the_page_moves(fake_web):
    context, _ = fake_web
    page = context.new_page()
    tries = []

    def read(page):
        tries.append(page)
        if len(tries) < 3:
            raise PlaywrightError("Unable to retrieve content because the page is navigating")
        return "html"

    assert settled(page, read) == "html" and len(tries) == 3
    tries.clear()
    assert settled(page, read, tries=2) is None


def test_visit_leaves_our_own_reading_of_the_page_out(fake_web):
    context, fingerprinting = fake_web
    page = context.new_page()
    state, _ = visit(page, "http://banner.test/", fingerprinting, dwell=0)
    assert state["consent"]["dialogs"]  # found by measuring the page, with hooked APIs
    page.wait_for_timeout(1000)  # the hooks report twice a second
    assert fingerprinting == []


def test_visit_records_fingerprinting_by_script(fake_web):
    context, fingerprinting = fake_web
    state, _ = visit(context.new_page(), "https://fp.test/", fingerprinting, dwell=1)  # some APIs need https
    calls = {c["api"]: c for c in state["fingerprinting"] if c["script"] == "https://fp.test/fp.js"}
    assert calls.keys() == {
        "canvas.text",
        "canvas.read",
        "webgl.unmasked",
        "audio.offlineContext",
        "fonts.check",
        "navigator.hardwareConcurrency",
        "media.canPlayType",
        "media.isTypeSupported",
        "permissions.query",
        "storage.estimate",
        "css.matchMedia",
        "screen.availLeft",
        "navigator.vendor",
        "audio.baseLatency",
        "audio.sampleRate",
        "navigator.userAgent",
        "navigator.javaEnabled",
        "navigator.uaData.brands",
        "window.devicePixelRatio",
        "screen.orientation",
        "history.length",
        "performance.memory",
        "date.timezoneOffset",
        "intl.resolvedOptions",
        "media.decodingInfo",
        "permissions.notification",
        "storage.persisted",
        "devices.usb",
        "webrtc.capabilities",
        "css.supports",
        "math.sinh",
        "canvas.isPointInPath",
        "webgl.parameter",
        "webgl.getExtension",
        "element.offsetWidth",
        "audio.read",
        "fonts.fontFace",
        "range.getClientRects",
        "svg.getComputedTextLength",
        "navigator.connection",
        "navigator.connection.rtt",
        "navigator.uaData.toJSON",
        "visualViewport.scale",
        "storage.localStorage",
        "worker.start",
        "document.createEvent",
        "document.attributeNames",
        "function.toString",
        "element.getClientRects",  # in the new frame, still credited to the script
        "media.codecSupported",
        "webauthn.isUserVerifyingPlatformAuthenticatorAvailable",
        "navigator.requestMediaKeySystemAccess",
        # every getter on navigator, also those that lead to other APIs
        "navigator.permissions",
        "navigator.storage",
        "navigator.userAgentData",
        "navigator.mediaCapabilities",
        "navigator.usb",
    }
    assert calls["canvas.text"]["extra"] == ["Cwm fjordbank glyphs vext quiz"]
    assert calls["webgl.unmasked"]["extra"] == ["renderer"]
    assert calls["webgl.parameter"]["extra"] == ["7938"]
    assert calls["webgl.getExtension"]["extra"] == ["WEBGL_debug_renderer_info"]
    assert calls["permissions.query"]["extra"] == ["notifications"]
    assert calls["css.matchMedia"]["extra"] == ["(color-gamut: p3)"]
    assert calls["intl.resolvedOptions"]["extra"] == ["NumberFormat"]
    assert calls["element.offsetWidth"]["extra"] == ["Arial"]
    assert calls["fonts.fontFace"]["extra"] == ["Arial"]
    assert calls["document.createEvent"]["extra"] == ["TouchEvent"]
    assert calls["function.toString"]["extra"] == ["toDataURL"]
    assert calls["media.codecSupported"]["extra"] == ["vp8"]
    assert fingerprinting == []
