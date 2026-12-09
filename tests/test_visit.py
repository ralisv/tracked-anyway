import json
import zipfile
from compression import zstd

from tracked_anyway.visit import new_context, save, visit

SITE = """<p>Ahoj světe</p>
<img src="http://tracker.test/pixel?id=42">
<iframe src="http://tracker.test/frame"></iframe>
<script>
  localStorage.a = "1"; sessionStorage.b = "2"; document.cookie = "js=1";
  fetch("http://tracker.test/collect", {method: "POST", body: "hello", mode: "no-cors"});
</script>"""
PAGES = {
    "http://site.test/": {"body": SITE, "headers": {"set-cookie": "server=1; Max-Age=3600"}},
    "http://tracker.test/frame": {"body": "<script>localStorage.tp = '1'</script>"},
}


def serve(route):
    page = PAGES.get(route.request.url)
    route.fulfill(content_type="text/html; charset=utf-8", **page) if page else route.fulfill(status=204)


def test_visit_saves_page_state_and_network(browser, tmp_path):
    context = new_context(browser, tmp_path / "v.har.zip")
    context.route("**/*", serve)
    state, screenshot = visit(context.new_page(), "http://site.test/", dwell=1)
    context.close()
    save(tmp_path, "v", state, screenshot)

    saved = json.loads(zstd.decompress((tmp_path / "v.json.zst").read_bytes()))
    assert saved["status"] == 200 and saved["error"] is None
    assert "Ahoj světe" in saved["text"]
    assert saved["posts"] == [{"url": "http://tracker.test/collect", "body": "hello"}]
    assert {c["name"] for c in saved["cookies"]} == {"server", "js"}
    frames = {f["origin"]: f for f in saved["frames"]}
    assert frames["http://site.test"]["local"] == {"a": "1"}
    assert frames["http://site.test"]["session"] == {"b": "2"}
    assert frames["http://tracker.test"]["local"] == {"tp": "1"}
    assert (tmp_path / "v.jpg").read_bytes().startswith(b"\xff\xd8")

    har = json.loads(zipfile.ZipFile(tmp_path / "v.har.zip").read("har.har"))
    requests = {e["request"]["url"]: e for e in har["log"]["entries"]}
    assert "http://tracker.test/pixel?id=42" in requests


def test_visit_survives_a_failed_load(browser, tmp_path):
    context = new_context(browser, tmp_path / "v.har.zip")
    context.route("**/*", lambda route: route.abort())
    state, _ = visit(context.new_page(), "http://down.test/", dwell=0)
    context.close()
    assert "ERR_FAILED" in state["error"]
