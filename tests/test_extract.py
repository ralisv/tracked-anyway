import json
import zipfile

import pyarrow.parquet as pq

from tracked_anyway.extract import extract
from tracked_anyway.walkthrough import save

DIALOG = {
    "score": 2,
    "kinds": ["accept", "reject"],
    "tag": "div",
    "text": "Cookies",
    "box": {"x": 0, "y": 900, "width": 1920, "height": 180},
    "zIndex": "1000",
    "shadow": False,
    "clickable": False,
    "frame": "https://a.test/",
    "index": 0,
    "buttons": [
        {
            "text": "Odmítnout vše",
            "kind": "reject",
            "tag": "button",
            "box": {"x": 10, "y": 1000, "width": 120, "height": 40},
            "color": "rgb(0, 0, 0)",
            "background": "rgb(255, 255, 255)",
            "fontSize": "14px",
            "fontWeight": "400",
        }
    ],
    "switches": [{"label": "Reklama", "on": True, "disabled": False}],
}


def visit(start, end, dialogs, cookies):
    return {
        "url": "https://a.test/",
        "start": f"2026-12-09T10:00:{start:02}+00:00",
        "end": f"2026-12-09T10:00:{end:02}+00:00",
        "error": None,
        "status": 200,
        "server_html": "<p>A</p>",
        "posts": [{"url": "https://t.test/collect", "body": "id=42"}],
        "final_url": "https://a.test/",
        "html": "<p>A</p>",
        "text": "A",
        "frames": [
            {
                "url": "https://a.test/",
                "parent": None,
                "origin": "https://a.test",
                "local": {"id": "42"},
                "session": {},
            },
            {  # Shopify's sandbox frame swaps in an object for localStorage, whose methods and length come along
                "url": "https://a.test/web-pixels",
                "parent": "https://a.test/",
                "origin": "https://a.test",
                "local": {"getItem": None, "length": 0},
                "session": {},
            },
        ],
        "consent": {"tcf": {"cmpId": 7}, "dialogs": dialogs},
        "cookies": cookies,
        "fingerprinting": [
            {
                "api": "canvas.read",
                "script": "https://t.test/fp.js",
                "frame": "https://a.test/",
                "n": 2,
                "extra": ["300x150"],
            }
        ],
    }


def request(second, url):
    return {
        "startedDateTime": f"2026-12-09T10:00:{second:02}.000Z",
        "request": {"method": "GET", "url": url, "cookies": [{"name": "id", "value": "42"}]},
        "response": {"status": 200, "cookies": [], "content": {"mimeType": "text/html"}},
        "_resourceType": "document",
        "serverIPAddress": "192.0.2.1",
    }


def test_extracts_one_row_per_thing_with_its_phase_or_screen(tmp_path):
    folder = tmp_path / "raw" / "a.test" / "reject"
    folder.mkdir(parents=True)
    record = {
        "url": "https://a.test/",
        "choice": "reject",
        "versions": {"browser": "155", "playwright": "1.63.0", "code": "abc"},
        "before": visit(0, 15, [DIALOG], [{"name": "id", "value": "42", "domain": "t.test", "expires": -1}]),
        "clicks": {
            "choice": "reject",
            "result": "done",
            "steps": [
                {
                    "url": "https://a.test/",
                    "consent": {"tcf": None, "dialogs": [DIALOG]},
                    "clicked": {
                        "frame": "https://a.test/",
                        "dialog": 0,
                        "text": "Odmítnout vše",
                        "kind": "reject",
                        "error": None,
                    },
                },
                {"url": "https://a.test/", "consent": {"tcf": None, "dialogs": []}, "clicked": None},
            ],
            "fingerprinting": [],
        },
        "after": visit(30, 45, [], []),
    }
    har = {
        "log": {
            "entries": [request(5, "https://a.test/"), request(20, "https://t.test/c"), request(40, "https://a.test/")]
        }
    }
    with zipfile.ZipFile(folder / "network.har.zip", "w") as z:
        z.writestr("har.har", json.dumps(har))
    save(folder, record, {})
    (tmp_path / "sites.csv").write_text("rank,tranco_rank,domain\n1,855,a.test\n")
    (tmp_path / "crawl.jsonl").write_text(
        json.dumps({"site": "a.test", "seconds": 90, "exit": 0, "done": False}) + "\n"
    )

    counts = extract(tmp_path / "raw", tmp_path / "tables", tmp_path / "sites.csv", tmp_path / "crawl.jsonl", workers=1)
    tables = {name: pq.read_table(tmp_path / "tables" / f"{name}.parquet").to_pylist() for name in counts}

    assert [r["phase"] for r in tables["requests"]] == ["before", "clicking", "after"]
    assert tables["requests"][0]["cookies"] == ["id"]
    assert [(r["phase"], r["status"]) for r in tables["visits"]] == [("before", 200), ("after", 200)]
    assert [(r["screen"], r["order"], r["kinds"]) for r in tables["dialogs"]] == [
        ("before", 0, ["accept", "reject"]),
        ("step-0", 0, ["accept", "reject"]),
    ]
    assert [(r["screen"], r["text"], r["width"]) for r in tables["buttons"]] == [
        ("before", "Odmítnout vše", 120),
        ("step-0", "Odmítnout vše", 120),
    ]
    assert [(r["screen"], r["label"], r["on"]) for r in tables["switches"]] == [
        ("before", "Reklama", True),
        ("step-0", "Reklama", True),
    ]
    assert [(r["step"], r["text"], r["dialog"]) for r in tables["clicks"]] == [(0, "Odmítnout vše", 0)]
    assert tables["branches"] == [
        {
            "site": "a.test",
            "choice": "reject",
            "result": "done",
            "clicks": 1,
            "browser": "155",
            "playwright": "1.63.0",
            "code": "abc",
        }
    ]
    assert [(r["phase"], r["name"]) for r in tables["cookies"]] == [("before", "id")]
    assert [(r["phase"], r["key"], r["value"]) for r in tables["storage"]] == [
        ("before", "id", "42"),
        ("after", "id", "42"),
    ]
    assert [r["phase"] for r in tables["fingerprinting"]] == ["before", "after"]
    assert tables["sites"] == [
        {"site": "a.test", "rank": 1, "tranco_rank": 855, "tries": 1, "seconds": 90, "done": False}
    ]
