import json
from compression import zstd
from datetime import UTC, datetime

from tracked_anyway.walkthrough import branch, save


def apis(calls):
    return {c["api"] for c in calls}


def test_records_before_the_choice_and_after_loading_again(fake_web):
    context, fingerprinting = fake_web
    record, shots = branch(context.new_page(), "http://layers.test/", "reject", fingerprinting, dwell=0)
    assert record["before"]["consent"]["dialogs"] and record["clicks"]["result"] == "done"
    assert record["after"]["consent"]["dialogs"] == []
    assert {c["name"]: c["value"] for c in record["after"]["cookies"]}["consent"] == "reject"
    assert "navigator.hardwareConcurrency" in apis(record["clicks"]["fingerprinting"])
    assert "navigator.hardwareConcurrency" not in apis(record["after"]["fingerprinting"])
    assert list(shots) == ["before", "before-full", "step-1", "step-2", "after", "after-full"]


def test_saves_screenshots_and_then_the_record_replacing_an_earlier_try(tmp_path):
    (tmp_path / "step-3.avif").write_bytes(b"old")
    save(tmp_path, {"url": "http://á.test/"}, {"before": b"1", "after": b"2"})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["after.avif", "before.avif", "record.json.zst"]
    assert json.loads(zstd.decompress((tmp_path / "record.json.zst").read_bytes())) == {"url": "http://á.test/"}


def test_saves_dates_from_the_page_as_text(tmp_path):
    save(tmp_path, {"tcf": {"lastUpdated": datetime(2026, 12, 10, tzinfo=UTC)}}, {})
    record = json.loads(zstd.decompress((tmp_path / "record.json.zst").read_bytes()))
    assert record == {"tcf": {"lastUpdated": "2026-12-10 00:00:00+00:00"}}
