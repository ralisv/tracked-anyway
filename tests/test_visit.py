import json
import zipfile
from compression import zstd

from tracked_anyway.visit import save, visit


def test_visit_saves_page_state_and_network(fake_web, tmp_path):
    context, fingerprinting = fake_web
    state, screenshot = visit(context.new_page(), "http://site.test/", fingerprinting, dwell=1)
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
    assert saved["consent"] == {"tcf": None, "dialogs": []}
    assert (tmp_path / "v.jpg").read_bytes().startswith(b"\xff\xd8")

    har = json.loads(zipfile.ZipFile(tmp_path / "v.har.zip").read("har.har"))
    requests = {e["request"]["url"]: e for e in har["log"]["entries"]}
    assert "http://tracker.test/pixel?id=42" in requests


def test_visit_survives_a_failed_load(fake_web):
    context, fingerprinting = fake_web
    context.route("**/*", lambda route: route.abort())
    state, _ = visit(context.new_page(), "http://down.test/", fingerprinting, dwell=0)
    assert "ERR_FAILED" in state["error"]


def test_visit_records_fingerprinting_by_script(fake_web):
    context, fingerprinting = fake_web
    state, _ = visit(context.new_page(), "http://fp.test/", fingerprinting, dwell=1)
    calls = {c["api"]: c for c in state["fingerprinting"] if c["script"] == "http://fp.test/fp.js"}
    assert calls.keys() == {
        "canvas.text",
        "canvas.read",
        "webgl.unmasked",
        "audio.offlineContext",
        "fonts.check",
        "navigator.hardwareConcurrency",
    }
    assert calls["canvas.text"]["extra"] == ["Cwm fjordbank glyphs vext quiz"]
    assert calls["webgl.unmasked"]["extra"] == ["renderer"]
    assert fingerprinting == []
