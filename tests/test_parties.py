import json

import pandas as pd
import pytest

from tracked_anyway.parties import CZECH, domain, label, load, owner

# A tiny DuckDuckGo list: Google under two names, a tracker blocked everywhere, and one blocked by rules.
TDS = {
    "entities": {"Google LLC": {"displayName": "Google"}, "Google Ads": {"displayName": "Google Ads (Google)"}},
    "domains": {"google.com": "Google LLC", "googletagmanager.com": "Google Ads"},
    "trackers": {
        "pixel.test": {"default": "block", "categories": ["Advertising"]},
        "social.test": {
            "default": "ignore",
            "categories": ["Social Network"],
            "rules": [
                {"rule": r"social\.test/sdk\.js", "action": "ignore"},
                {"rule": r"social\.test/.*/events\.js", "exceptions": {"domains": ["shop.cz"]}},
                {"rule": r"social\.test/tr", "exceptions": {"types": ["image"]}},
            ],
        },
    },
}


@pytest.fixture
def lists(tmp_path):
    path = tmp_path / "tds.json"
    path.write_text(json.dumps(TDS))
    return load(path)


def test_finds_the_domain_one_registers():
    assert domain("i.idnes.cz") == "idnes.cz"
    assert domain("a.b.co.uk") == "b.co.uk"
    assert domain("casamia.co.cz") == "casamia.co.cz"  # co.cz sells subdomains to anyone
    assert domain("192.0.2.1") == "192.0.2.1"


def test_groups_domains_by_owner(lists):
    assert owner("www.google.com", lists) == owner("googletagmanager.com", lists) == owner("google.cz", lists)
    assert owner("google.cz", lists) == "Google"
    assert owner("i.idnes.cz", lists) == owner("1gr.cz", lists) == "MAFRA"
    assert owner("cdn.unknown.cz", lists) == "unknown.cz"


def test_labels_third_parties_and_tracker_requests(lists):
    rows = [
        ("news.cz", "https://www.news.cz/", "document"),  # the site itself
        ("news.cz", "https://cdn.news-moved.cz/a.js", "script"),  # the site it moved to
        ("news.cz", "https://a.pixel.test/p.gif", "image"),  # blocked by default
        ("news.cz", "https://social.test/sdk.js", "script"),  # ignored by a rule
        ("news.cz", "https://social.test/en/events.js", "script"),  # blocked by a rule…
        ("shop.cz", "https://social.test/en/events.js", "script"),  # …but not on shop.cz
        ("news.cz", "https://social.test/tr?id=1", "fetch"),  # blocked by a rule…
        ("news.cz", "https://social.test/tr?id=1", "image"),  # …but not as an image
        ("news.cz", "https://social.test/other", "script"),  # ignored by default
        ("news.cz", "https://toplist.cz/count.asp", "image"),  # from parties.json
        ("news.cz", "data:image/png;base64,AAAA", "image"),  # no request to anyone
    ]
    requests = pd.DataFrame(rows, columns=["site", "url", "type"])
    visits = pd.DataFrame({"site": ["news.cz", "shop.cz"], "final_url": ["https://www.news-moved.cz/", None]})
    labelled = label(requests, visits, lists)
    assert labelled["third_party"].tolist() == [False, False] + [True] * 8 + [False]
    assert labelled["tracker"].tolist() == [False, False, True, False, True, False, True, False, False, True, False]
    assert labelled["categories"][2] == ["Advertising"] and labelled["categories"][9] == ["Audience Measurement"]


def test_counts_heurekas_conversions_but_not_its_review_badge(lists):
    urls = [
        "https://www.heureka.cz/ocm/sdk.js?version=2&page=thank_you",  # conversion script
        "https://www.heureka.cz/direct/dotaznik/objednavka.php?id=1&email=a@b.cz",  # order call
        "https://im9.cz/js/ext/1-roi-async.js",  # older conversion script
        "https://ssl.heureka.cz/direct/i/gjs.php?n=wdgt&sak=1",  # review badge
        "https://cz.im9.cz/direct/i/widget.php?key=1",  # its widget
        "https://im9.cz/cb/1-11.png",  # its image
    ]
    requests = pd.DataFrame({"site": "shop.cz", "url": urls, "type": "script"})
    visits = pd.DataFrame({"site": ["shop.cz"], "final_url": [None]})
    assert label(requests, visits, lists)["tracker"].tolist() == [True] * 3 + [False] * 3


def test_gives_metas_gateway_to_facebook(lists):
    urls = [
        "https://capig.shop.cz/events?cee=no",  # on the site's own subdomain
        "https://gw.eu-central-1.on.aws/events?cee=yes",  # on a rented server
        f"https://capig.stape.pro/events/{'0f' * 32}",  # with the site's domain hashed
        "https://shop.cz/events?page=2",  # the site's own events…
        "https://shop.cz/events/2026",  # …and those of a year
    ]
    requests = pd.DataFrame({"site": "shop.cz", "url": urls, "type": "fetch"})
    visits = pd.DataFrame({"site": ["shop.cz"], "final_url": [None]})
    labelled = label(requests, visits, lists)
    facebook = owner("facebook.com", lists)
    assert labelled["owner"].tolist() == [facebook] * 3 + ["shop.cz"] * 2
    assert labelled["third_party"].tolist() == [True] * 3 + [False] * 2


def test_every_listed_party_has_a_source():
    czech = json.loads(CZECH.read_text())
    for domains in czech["owners"].values():
        for name, url in domains.items():
            assert url.startswith("https://"), name
    for name, entry in czech["trackers"].items():
        assert entry["source"].startswith("https://"), name
