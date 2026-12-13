import json

import pandas as pd
import pytest

from tracked_anyway.cookies import COOKIES_JSON, different_ids, json_entries, json_purposes, label, purposes

START = "2026-12-09T20:00:00+00:00"
AFTER = "2026-12-09T20:01:00+00:00"
YEAR = 1796846400 + 400 * 86400  # 400 days after START
THIRTY = 1796846400 + 30 * 86400 + 30  # 30 days from the click, 30 s after START
LISTS = {"owners": {}, "trackers": {"ads.test": {"categories": ["Ad Motivated Tracking", "Advertising"]}}}
COLUMNS = ["site", "choice", "phase", "domain", "name", "value", "expires"]


def visits_of(*sites: str) -> pd.DataFrame:
    """Each site's four visits: both branches, before and after the click, all ending on the site."""
    rows = [
        (site, choice, phase, AFTER if phase == "after" else START, f"https://www.{site}/")
        for site in sites
        for choice in ("reject", "accept")
        for phase in ("before", "after")
    ]
    return pd.DataFrame(rows, columns=["site", "choice", "phase", "start", "final_url"])


@pytest.fixture
def cookie_db(tmp_path):
    path = tmp_path / "db.csv"
    rows = [
        ("_ga", "Analytics", 0),
        ("_ga_", "Analytics", 1),
        ("cf_clearance", "Functional", 0),
        ("_s", "Analytics", 1),
        ("_pk_", "Functional", 1),
        ("_pk_id", "Analytics", 1),
        ("_pk_ref", "Marketing", 0),
        ("_fbp", "Marketing", 0),
        ("_fbp", "Functional", 0),
    ]
    pd.DataFrame(rows, columns=["Cookie / Data Key name", "Category", "Wildcard match"]).to_csv(path, index=False)
    return path


@pytest.fixture
def cookies_json(tmp_path):
    path = tmp_path / "cookies.json"
    entries = [
        {"name": "cf_clearance", "purpose": "Security"},
        {"name": "cmpid", "purpose": "Consent"},
        {"name": "uid", "domain": "criteo.com", "purpose": "Marketing"},
        {"name": "_hjSessionUser_*", "purpose": "Analytics"},
    ]
    path.write_text(json.dumps({"cookies": entries}))
    return path


def test_tells_ids_from_time_stamps():
    assert different_ids("GA1.1.1758716732.1796842067", "GA1.1.1285492394.1796842105")
    assert different_ids("c6b605a3-bc55-4fc5-9838-f3a92a96a8f4", "78e823ae-75b3-4144-b50a-0c8ef73fdcb9")
    assert not different_ids("GS2.1.s1796842065$o1$g0$t1796842065", "GS2.1.s1796842023$o1$g0$t1796842023")
    assert not different_ids("lang=cs", "lang=en")
    assert different_ids("1k3x9qa%5E2%5Egbw%5E1%5E2536", "q7d2mz%5E2%5Egbw%5E1%5E2536")  # Clarity's short IDs
    assert not different_ids("1796842067", "1796889999")  # 13 hours apart, as two sites' browsers can be
    assert not different_ids("s1796842065", "s1796889999")
    assert not different_ids("1796842067123", "1796889999456")  # in milliseconds
    assert not different_ids("abcdefghij" * 30, "abcdefghij" * 29 + "abcdefghik")  # long pieces compare fully


def test_labels_id_cookies(cookie_db, cookies_json):
    rows = [  # site, choice, phase, domain, name, value, expires
        ("a.cz", "reject", "before", ".a.cz", "_ga", "GA1.1.1758716732.1796842067", YEAR),
        ("a.cz", "accept", "before", ".a.cz", "_ga", "GA1.1.1285492394.1796842105", YEAR),
        ("a.cz", "reject", "before", "a.cz", "session", "j3k9ksns6sjscs3bj0c9fstvdq", -1),
        ("a.cz", "accept", "before", "a.cz", "session", "pste6om1v0h2omqd6mts0t0bdm", -1),
        ("a.cz", "reject", "before", "a.cz", "visit", "t1796842065.1796842065", YEAR),
        ("a.cz", "accept", "before", "a.cz", "visit", "t1796842023.1796842023", YEAR),
        ("a.cz", "reject", "before", "a.cz", "cmpid", "4b1e9c7a2f6d8e3b", YEAR),
        ("a.cz", "accept", "before", "a.cz", "cmpid", "9d2a7f4c1e8b6a5d", YEAR),
        ("a.cz", "reject", "after", "a.cz", "consent", "CQbX2kAQbX2kAAHABBENCKFgAAAAAAAAAAAA", YEAR),
        ("a.cz", "accept", "after", "a.cz", "consent", "CQbX2kAQbX2kAAHABBENCKFsAP_gAEPgAAAA", YEAR),
        ("a.cz", "accept", "after", ".tracker.test", "uid", "8f2b1c9e7d6a5b4c", YEAR),
        ("b.cz", "accept", "after", ".tracker.test", "uid", "1a9c3e5f7b2d4e6a", YEAR),
        ("c.cz", "reject", "after", ".tracker.test", "uid", "OPTED_OUT", YEAR),
        ("c.cz", "accept", "after", ".tracker.test", "uid", "OPTED_OUT", YEAR),
        ("b.cz", "accept", "after", ".b.cz", "_ga", "GA1.1.987654321.1796842200", YEAR),
        ("b.cz", "accept", "after", "b.cz", "mystery", "Zk3mQ9pL2xVb7nR4", YEAR),
        ("a.cz", "accept", "after", ".ads.test", "id", "4f9a2c7e1b", THIRTY),
        ("b.cz", "accept", "after", ".ads.test", "id", "8d3b6e0f5a", THIRTY),
    ]
    cookies = pd.DataFrame(rows, columns=COLUMNS)

    found = label(cookies, visits_of("a.cz", "b.cz", "c.cz"), LISTS, cookies_json, cookie_db)
    assert list(found["domain"]) == list(cookies["domain"])
    by_cookie = found.set_index(["site", "choice", "name"])
    ids, tracking = by_cookie["id"].to_dict(), by_cookie["tracking"].to_dict()
    assert ids[("a.cz", "reject", "_ga")] and ids[("a.cz", "accept", "_ga")]  # the two browsers
    assert not ids[("a.cz", "reject", "session")]  # gone when the browser closes
    assert not ids[("a.cz", "reject", "visit")]  # only times
    assert not ids[("a.cz", "accept", "consent")]  # reject and accept differ on purpose
    assert ids[("a.cz", "accept", "uid")] and ids[("b.cz", "accept", "uid")]  # a third party on two sites
    assert not ids[("c.cz", "accept", "uid")]  # a value two browsers share
    assert ids[("b.cz", "accept", "_ga")]  # by its name
    assert not ids[("b.cz", "accept", "mystery")]  # nothing to compare with
    assert ids[("a.cz", "accept", "id")]  # set by the click, seen a minute later: still 30 days
    assert tracking[("a.cz", "reject", "_ga")] and tracking[("a.cz", "accept", "id")]
    assert ids[("a.cz", "reject", "cmpid")] and not tracking[("a.cz", "reject", "cmpid")]  # for consent


def test_handles_odd_cookies(cookie_db, cookies_json):
    rows = [  # site, choice, phase, domain, name, value, expires
        ("a.cz", "reject", "before", ".a.cz", "_ga", "GA1.1.1758716732.1796842067", YEAR),
        ("a.cz", "reject", "before", ".a.cz", "_ga", "GA1.1.1758716732.1796842067", YEAR),  # again, on another path
        ("a.cz", "accept", "before", "a.cz", "_ga", "GA1.1.1285492394.1796842105", YEAR),  # the same domain
        ("a.cz", "reject", "before", "a.cz", "cmpid", None, YEAR),
        ("a.cz", "accept", "before", "a.cz", "cmpid", "9d2a7f4c1e8b6a5d", float("nan")),
        ("z.cz", "accept", "after", ".tracker.test", "uid", "8f2b1c9e7d6a5b4c", YEAR),  # z.cz has no first load
        ("b.cz", "accept", "after", ".tracker.test", "uid", "1a9c3e5f7b2d4e6a", YEAR),  # so this has no pair
    ]
    cookies = pd.DataFrame(rows, columns=COLUMNS)
    found = label(cookies, visits_of("a.cz", "b.cz"), LISTS, cookies_json, cookie_db)
    assert found["id"].tolist() == [True, True, True, False, False, False, False]
    assert label(cookies.iloc[:0], visits_of("a.cz"), LISTS, cookies_json, cookie_db).empty


def test_does_not_depend_on_row_order(cookie_db, cookies_json):
    rows = [  # site, choice, phase, domain, name, value, expires
        ("a.cz", "accept", "after", ".tracker.test", "uid", "8f2b1c9e7d6a5b4c", YEAR),
        ("b.cz", "accept", "after", ".tracker.test", "uid", "8f2b1c9e7d6a5b4d", YEAR),  # alike a.cz's
        ("c.cz", "accept", "after", ".tracker.test", "uid", "1a9c3e5f7b2d4e6a", YEAR),
        ("a.cz", "reject", "before", "a.cz", "half", "4b1e9c7a2f6d8e3b", YEAR),  # an ID on a.cz
        ("a.cz", "accept", "before", "a.cz", "half", "9d2a7f4c1e8b6a5d", YEAR),
        ("b.cz", "reject", "before", "b.cz", "half", "5c2f8d3e1a7b9c4d", YEAR),  # no ID on b.cz
        ("b.cz", "accept", "before", "b.cz", "half", "5c2f8d3e1a7b9c4e", YEAR),
        ("c.cz", "accept", "after", "c.cz", "half", "7e3a9b1c5d2f8a6b", YEAR),  # no pair: an ID on half isn't most
    ]
    cookies = pd.DataFrame(rows, columns=COLUMNS)
    visits = visits_of("a.cz", "b.cz", "c.cz")
    found = label(cookies, visits, LISTS, cookies_json, cookie_db)["id"]
    assert found.tolist() == [False, False, False, True, True, False, False, False]  # one of two pairs differs
    for seed in range(5):
        shuffled = cookies.sample(frac=1, random_state=seed)
        assert label(shuffled, visits, LISTS, cookies_json, cookie_db)["id"].sort_index().equals(found)


def test_keeps_the_index(cookie_db, cookies_json):
    rows = [  # site, choice, phase, domain, name, value, expires
        ("a.cz", "reject", "before", ".a.cz", "_ga", "GA1.1.1758716732.1796842067", YEAR),
        ("a.cz", "accept", "before", ".a.cz", "_ga", "GA1.1.1285492394.1796842105", YEAR),
        ("a.cz", "accept", "after", "a.cz", "mystery", "Zk3mQ9pL2xVb7nR4", YEAR),
        ("a.cz", "accept", "after", ".criteo.com", "uid", "8f2b1c9e7d6a5b4c", YEAR),
    ]
    cookies = pd.DataFrame(rows, columns=COLUMNS)
    expected = label(cookies, visits_of("a.cz"), LISTS, cookies_json, cookie_db)
    assert expected["id"].tolist() == [True, True, False, False]
    assert expected["purpose"].fillna("?").tolist() == ["Analytics", "Analytics", "?", "Marketing"]
    for index in ([30, 10, 20, 0], ["d", "c", "b", "a"], [5, 5, 6, 6]):
        found = label(cookies.set_axis(index), visits_of("a.cz"), LISTS, cookies_json, cookie_db)
        assert list(found.index) == index
        pd.testing.assert_frame_equal(found.reset_index(drop=True), expected)


def test_tells_third_party_cookies(cookie_db, cookies_json):
    rows = [  # site, choice, phase, domain, name, value, expires
        ("a.cz", "reject", "before", ".www.a.cz", "_ga", "GA1.1.1758716732.1796842067", YEAR),  # the site's own
        ("a.cz", "reject", "before", ".tracker.cz", "uid", "8f2b1c9e7d6a5b4c", YEAR),
        ("a.cz", "reject", "after", "a-moved.cz", "session", "j3k9ksns6sjscs3bj0c9fstvdq", -1),  # where it moved
        ("b.cz", "accept", "after", "a-moved.cz", "uid", "1a9c3e5f7b2d4e6a", YEAR),  # but b.cz didn't move there
    ]
    visits = pd.concat([visits_of("a.cz").assign(final_url="https://a-moved.cz/"), visits_of("b.cz")])
    lists = LISTS | {"owners": {"tracker.cz": "Tracker"}}
    found = label(pd.DataFrame(rows, columns=COLUMNS), visits, lists, cookies_json, cookie_db)
    assert found["owner"].tolist() == ["a.cz", "Tracker", "a-moved.cz", "a-moved.cz"]
    assert found["third_party"].tolist() == [False, True, False, True]


def test_tells_what_a_cookie_is_for(cookie_db, cookies_json):
    rows = [  # name, domain, purpose
        ("_ga", "a.cz", "Analytics"),  # the database, by name
        ("_ga_2QX4Y", ".a.cz", "Analytics"),  # the database, by prefix
        ("_pk_id.1.abc", "a.cz", "Analytics"),  # the database, by its longest prefix
        ("_pk_ses.1.abc", "a.cz", "Functional"),
        ("_pk_ref", "a.cz", "Marketing"),  # the database, by name before prefix
        ("_fbp", "a.cz", "Marketing"),  # a name the database lists twice: the first
        ("cf_clearance", "a.cz", "Security"),  # our list before the database
        ("uid", ".criteo.com", "Marketing"),  # our list, for that domain only
        ("uid", "turn.com", "?"),
        ("_hjSessionUser_123", "a.cz", "Analytics"),  # our list, by prefix
        ("_session", "a.cz", "?"),  # the database's _s is too short a prefix
        ("xyz", "px.ads.test", "Marketing"),  # the tracker list, by domain
        ("mystery", "a.cz", "?"),
    ]
    cookies = pd.DataFrame(rows, columns=["name", "domain", "purpose"])
    assert purposes(cookies, LISTS, cookies_json, cookie_db).fillna("?").tolist() == cookies["purpose"].tolist()


def test_reads_cookies_json(tmp_path):
    path = tmp_path / "cookies.json"
    entries = [
        {"name": "uid*", "purpose": "Personalization"},
        {"name": "uid", "purpose": "Functional"},
        {"name": "uid", "domain": "criteo.com", "purpose": "Marketing"},
        {"name": "tuuid", "domain": ".bidswitch.net", "purpose": "Marketing"},
        {"name": "_hj*", "purpose": "Functional"},
        {"name": "_hjSessionUser_*", "purpose": "Analytics"},
    ]
    path.write_text(json.dumps({"cookies": entries}))
    rows = [  # name, domain, purpose
        ("uid", ".criteo.com", "Marketing"),  # an entry with a domain comes first
        ("uid", "gum.criteo.com", "Marketing"),  # and covers its subdomains
        ("uid", "notcriteo.com", "Functional"),  # but not a domain that only ends the same; exact before prefix
        ("uids", "a.cz", "Personalization"),
        ("tuuid", "bidswitch.net", "Marketing"),  # a leading dot in the entry doesn't matter
        ("_hjSessionUser_", "a.cz", "Analytics"),  # the longest prefix
        ("_hjSession", "a.cz", "Functional"),
        ("_ga", "a.cz", "?"),
    ]
    cookies = pd.DataFrame(rows, columns=["name", "domain", "purpose"])
    assert json_purposes(cookies, path).fillna("?").tolist() == cookies["purpose"].tolist()
    assert json_entries(cookies, path)[0] == {"name": "uid", "domain": "criteo.com", "purpose": "Marketing"}


def test_every_listed_cookie_has_a_source():
    kinds = {"Consent", "Security", "Functional", "Analytics", "Marketing", "Personalization"}
    for entry in json.loads(COOKIES_JSON.read_text())["cookies"]:
        assert entry["purpose"] in kinds and entry["vendor"] and entry["source"].startswith("https://"), entry
