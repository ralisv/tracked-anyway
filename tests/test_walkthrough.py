import json
from compression import zstd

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
    assert list(shots) == ["before", "step-0", "step-1", "step-2", "after"]


def test_saves_screenshots_and_then_the_record(tmp_path):
    save(tmp_path, "reject", {"url": "http://á.test/"}, {"before": b"\xff\xd8 1", "after": b"\xff\xd8 2"})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["reject-after.jpg", "reject-before.jpg", "reject.json.zst"]
    assert json.loads(zstd.decompress((tmp_path / "reject.json.zst").read_bytes())) == {"url": "http://á.test/"}
