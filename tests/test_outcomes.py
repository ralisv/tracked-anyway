import pandas as pd

from tracked_anyway import parties
from tracked_anyway.analysis import STATES, VISIT
from tracked_anyway.cookies import DAY
from tracked_anyway.outcomes import host_within, is_consent_string, is_near_time, site_type, uses

START = "2026-12-09T20:00:00+00:00"  # 1796846400 in Unix time
LISTS = {
    "owners": {"google-analytics.com": "Google", "facebook.com": "Facebook", "tracker.test": "Tracker"},
    "trackers": {},
}
REJECTED = ("a.cz", "reject", "after")  # the visit after reject on a.cz
# a TCF consent string made on START's day, all refused: its core, then a segment of disclosed vendors
CONSENT = "CQu9gQAQu9gQAAHACBCSCCFAAAAAAAAAAATIAAAAAAAA.ICWLS2ltLaW0tpbS2ltLaW0tpbS2ltLaW0tpbS2ltLaW0tpbS2ltLQ"


def visits_of(*sites: str) -> pd.DataFrame:
    """Each site's four visits, all ok."""
    rows = [
        (site, choice, phase, START, f"https://{site}/", 200, None)
        for site in sites
        for choice in ("reject", "accept")
        for phase in ("before", "after")
    ]
    return pd.DataFrame(rows, columns=["site", "choice", "phase", "start", "final_url", "status", "error"])


def labelled(cookies: pd.DataFrame, visits: pd.DataFrame) -> pd.DataFrame:
    """cookies with the owner and third_party that cookies.label gives them."""
    requests = cookies[["site"]].assign(url="https://" + cookies["domain"].str.lstrip("."), type="")
    party = parties.label(requests, visits, LISTS)
    return cookies.assign(owner=party["owner"], third_party=party["third_party"])


COOKIES = pd.DataFrame(
    [  # site, choice, phase, domain, name, value, tracking
        (*REJECTED, ".tracker.test", "uid", "8f2b1c9e", True),  # a third party's ID, just 8 long
        (*REJECTED, ".tracker.test", "prefs", "dark", False),  # sent, but not a tracking cookie
        (*REJECTED, ".a.cz", "_ga", "GA1.1.1758716732.1796842067", True),  # the site's ID, after a time stamp
        (*REJECTED, ".a.cz", "_lhic", "lh-9a8b7c6d5e4f", True),
        (*REJECTED, ".a.cz", "sess_id", "q1w2e3r4t5y6", True),
        (*REJECTED, ".ads.test", "id", "77aa88bb99cc", True),
        (*REJECTED, ".a.cz", "visit", "s1796842065", True),  # only time stamps
        (*REJECTED, ".a.cz", "lang", "czech-language", True),  # no digit
        (*REJECTED, ".a.cz", "short", "7c6b5a4", True),  # 7 long: too short
        (*REJECTED, ".a.cz", "cart", "basket12345678", False),  # not a tracking cookie
        (*REJECTED, ".a.cz", "_fbp", "fb.1.1796842067123.555666777", True),
        ("a.cz", "accept", "after", ".a.cz", "seen", "555666777", False),  # so _fbp's piece is in another branch
    ],
    columns=["site", "choice", "phase", "domain", "name", "value", "tracking"],
).pipe(labelled, visits_of("a.cz"))
REQUESTS = pd.DataFrame(
    [  # site, choice, phase, url, cookies sent
        (*REJECTED, "https://px.tracker.test/p.gif", ["uid", "prefs"]),
        (*REJECTED, "https://sync.tracker.test/s?uid=8f2b1c9e", []),
        (*REJECTED, "https://a.cz/api?s=q1w2e3r4t5y6", ["_ga", "sess_id"]),  # the site itself
        (*REJECTED, "https://other.test/x", ["id"]),  # not ads.test
        (*REJECTED, "https://www.google-analytics.com/g/collect?cid=1758716732.1796842067&s=s1796842065", []),
        (*REJECTED, "https://www.google-analytics.com/g/collect?l=czech-language&c=basket12345678&v=7c6b5a4", []),
        (*REJECTED, "https://www.facebook.com/tr?fbp=fb.1.1796842067123.555666777", []),
        ("a.cz", "reject", "before", "https://px.tracker.test/p.gif?id=lh-9a8b7c6d5e4f", ["uid"]),  # not this visit
        ("a.cz", "reject", "clicking", "https://px.tracker.test/p.gif?id=lh-9a8b7c6d5e4f", ["uid"]),
        ("a.cz", "accept", "after", "https://px.tracker.test/p.gif?id=lh-9a8b7c6d5e4f", ["uid"]),  # another browser
        ("b.cz", "reject", "after", "https://px.tracker.test/p.gif?id=lh-9a8b7c6d5e4f", []),  # another site
    ],
    columns=["site", "choice", "phase", "url", "cookies"],
)
POSTS = pd.DataFrame(
    [(*REJECTED, "https://api.lhinsights.com/collect", '{"visitor":"lh-9a8b7c6d5e4f"}')],
    columns=["site", "choice", "phase", "url", "body"],
)


def test_finds_ids_sent_and_shared_with_third_parties():
    found = uses(COOKIES, REQUESTS, POSTS, visits_of("a.cz", "b.cz"), LISTS)
    assert found.columns.tolist() == ["site", "choice", "phase", "domain", "name", "channel", "receiver"]
    assert found[["site", "choice", "phase"]].drop_duplicates().values.tolist() == [list(REJECTED)]
    assert found.drop(columns=["site", "choice", "phase"]).values.tolist() == [
        [".a.cz", "_ga", "shared", "Google"],  # its random piece, not its time stamp
        [".a.cz", "_lhic", "shared", "lhinsights.com"],  # in a POST body
        [".tracker.test", "uid", "sent", "Tracker"],  # by the cookie's domain
        [".tracker.test", "uid", "shared", "Tracker"],
    ]


def test_only_counts_pieces_that_single_out_a_browser():
    # _fbp's piece 555666777 is in the accept branch's cookie "seen" too, so it doesn't count; alone it does
    assert "_fbp" not in uses(COOKIES, REQUESTS, POSTS, visits_of("a.cz"), LISTS)["name"].tolist()
    alone = COOKIES.loc[COOKIES["name"] != "seen"]
    assert "_fbp" in uses(alone, REQUESTS, POSTS, visits_of("a.cz"), LISTS)["name"].tolist()
    later = visits_of("a.cz").assign(start="2026-12-13T20:00:00+00:00")  # s1796842065 is now 4 days before
    assert "visit" in uses(alone, REQUESTS, POSTS, later, LISTS)["name"].tolist()


def test_a_site_the_page_moved_to_is_not_a_third_party():
    moved = visits_of("a.cz").assign(final_url="https://www.tracker.test/")
    assert "uid" not in uses(labelled(COOKIES, moved), REQUESTS, POSTS, moved, LISTS)["name"].tolist()


def test_matches_request_hosts_to_cookie_domains():
    rows = [  # url, cookie domain, whether the host is within it
        ("https://px.tracker.test/p", ".tracker.test", True),
        ("https://tracker.test/p", ".tracker.test", True),
        ("https://PX.Tracker.TEST:8443/p", ".tracker.test", True),  # any case, any port
        ("https://tracker.test/p", "tracker.test", True),  # a host-only cookie: no leading dot
        ("https://px.tracker.test/p", "tracker.test", False),  # host-only: that host alone
        ("https://xtracker.test/p", ".tracker.test", False),
        ("http://192.0.2.1/p", "192.0.2.1", True),  # an IP address
        ("http://192.0.2.10/p", "192.0.2.1", False),
        ("blob:https://tracker.test/1", ".tracker.test", False),  # no host
    ]
    for url, domain, within in rows:
        assert host_within(url, domain) == within, (url, domain)


def test_tells_time_stamps_in_seconds_milli_and_microseconds():
    start = 1796846400
    for piece in ["1796630400", "1796842067", "1796842067123", "1796842067123456", "s1796842067", "GS1796849999"]:
        assert is_near_time(piece, start), piece  # the first is 2.5 days before
    for piece in ["1796542067", "17968420671"]:  # 3.5 days before; 11 digits
        assert not is_near_time(piece, start), piece


def test_skips_consent_strings_but_not_ids_next_to_them():
    google, seedtag = "0f1e2d3c-4b5a-4978-8796-a5b4c3d2e1f0", "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"
    cookies = pd.DataFrame(
        [  # site, choice, phase, domain, name, value, tracking
            (*REJECTED, ".a.cz", "FCCDCF", f'[null,null,null,["{CONSENT}","1~"],null,"{google}"]', True),  # as Google's
            (*REJECTED, ".a.cz", "st_uid", seedtag, True),
            (*REJECTED, ".a.cz", "cid", "C3f9a8b7c6d5e4", True),  # a random ID that starts with C too
        ],
        columns=["site", "choice", "phase", "domain", "name", "value", "tracking"],
    ).pipe(labelled, visits_of("a.cz"))
    requests = pd.DataFrame(
        [  # site, choice, phase, url, cookies sent
            (*REJECTED, f"https://t.test/sync?gdpr_consent={CONSENT}{seedtag}", []),  # st_uid stuck onto it
            (*REJECTED, "https://t.test/bid?c=C3f9a8b7c6d5e4", []),
            (*REJECTED, f"https://u.test/fc?id={google}", []),
        ],
        columns=["site", "choice", "phase", "url", "cookies"],
    )
    assert uses(cookies, requests, POSTS.iloc[:0], visits_of("a.cz"), LISTS).drop(columns=VISIT).values.tolist() == [
        [".a.cz", "FCCDCF", "shared", "u.test"],  # its random ID, but not its consent string sent to t.test
        [".a.cz", "cid", "shared", "t.test"],
        [".a.cz", "st_uid", "shared", "t.test"],
    ]


def test_tells_consent_strings():
    made = 1796774400  # CONSENT's day, 2026-12-09 at 0:00 UTC
    for text in [CONSENT, CONSENT.split(".")[0], "CQu9gQAQ"]:  # with its segment, its core, its first 8 characters
        assert is_consent_string(text, made + 2.9 * DAY) and is_consent_string(text, made - 2.9 * DAY), text
        assert not is_consent_string(text, made + 3.1 * DAY), text
    for text in ["BQu9gQAQu9gQA", "C3f9a8b7c6d5e4", "CQu9g.AQu9gQA", "ČQu9gQAQu9gQA", "CQu9gQA", ""]:
        assert not is_consent_string(text, made), text  # version 1, a random ID, not base64url, too short


def test_handles_odd_values_hosts_and_bodies():
    cookies = pd.DataFrame(
        [  # site, choice, phase, domain, name, value, tracking
            (*REJECTED, ".tracker.test", "uid", None, True),  # no value: it can still be sent
            (*REJECTED, ".tracker.test", "uid", None, True),  # the same cookie again, e.g. a partitioned copy
            (*REJECTED, "192.0.2.1", "vid", "1a2b3c4d5e6f", True),  # set by an IP address
            (*REJECTED, ".a.cz", "enc", "x%7C9z8y7x6w5v", True),  # URL-encoded: its piece is 9z8y7x6w5v
            (*REJECTED, ".a.cz", "us", "1796842067123456", True),  # a time in microseconds
            (*REJECTED, ".a.cz", "one", "k3y5k3y5k3y5", True),  # one piece in two cookies: both count
            (*REJECTED, ".a.cz", "two", "a.k3y5k3y5k3y5", True),
        ],
        columns=["site", "choice", "phase", "domain", "name", "value", "tracking"],
    ).pipe(labelled, visits_of("a.cz"))
    requests = pd.DataFrame(
        [
            (*REJECTED, "https://PX.Tracker.TEST:8443/p", ["uid"]),
            (*REJECTED, "http://192.0.2.1/p", ["vid"]),
            (*REJECTED, "https://t.test/c?v=9z8y7x6w5v&t=1796842067123456&k=k3y5k3y5k3y5", []),
            (*REJECTED, "blob:https://t.test/1a2b3c4d5e6f", []),  # no host, so no third party
        ],
        columns=["site", "choice", "phase", "url", "cookies"],
    )
    posts = pd.DataFrame([(*REJECTED, "https://t.test/c", "x" * 100_000 + "1a2b3c4d5e6f")], columns=POSTS.columns)
    found = uses(cookies, requests, posts, visits_of("a.cz"), LISTS)
    assert found.drop(columns=VISIT).values.tolist() == [
        [".a.cz", "enc", "shared", "t.test"],
        [".a.cz", "one", "shared", "t.test"],
        [".a.cz", "two", "shared", "t.test"],
        [".tracker.test", "uid", "sent", "Tracker"],
        ["192.0.2.1", "vid", "sent", "192.0.2.1"],
        ["192.0.2.1", "vid", "shared", "t.test"],  # at the end of a long POST body
    ]
    empty = uses(cookies.iloc[:0], requests.iloc[:0], posts.iloc[:0], visits_of("a.cz"), LISTS)
    assert empty.empty and empty.columns.tolist() == found.columns.tolist()


def test_sorts_sites_by_when_they_use_an_id():
    used = pd.DataFrame.from_dict(
        {  # site: used before, after reject, after accept
            "continued.cz": [True, True, True],
            "started.cz": [False, True, True],
            "stopped.cz": [True, False, True],
            "never.cz": [False, False, True],
            "none.cz": [True, False, False],
            "odd.cz": [False, True, False],  # after reject but not after accept: the first type that fits
        },
        orient="index",
        columns=STATES,
    )
    assert site_type(used).to_dict() == {
        "continued.cz": "continued",
        "started.cz": "started",
        "stopped.cz": "stopped",
        "never.cz": "never",
        "none.cz": "none after either choice",
        "odd.cz": "started",
    }
