import json
from urllib.parse import quote

import pandas as pd

from tracked_anyway.signals import (
    analytics_consent,
    consent_mode,
    consent_records,
    decode_tc_string,
    granted_categories,
    tcf,
)

BASE64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def tc(consents=(), interests=(), version=2, created=17970000000):
    """A TC string's core segment, field by field as the IAB TCF v2 spec lays it out, with no vendors. created
    and last updated are in tenths of a second: 17970000000 is in December 2026."""
    flags = "".join("1" if purpose in consents else "0" for purpose in range(1, 25))
    flags += "".join("1" if purpose in interests else "0" for purpose in range(1, 25))
    bits = f"{version:06b}" + f"{created:036b}" * 2 + "0" * 74 + flags + "0" * 13 + "0" * 34  # CMP ID … all 0
    bits += "0" * (-len(bits) % 6)
    return "".join(BASE64URL[int(bits[i : i + 6], 2)] for i in range(0, len(bits), 6))


def table(rows, columns):
    return pd.DataFrame(rows, columns=["site", "choice", "phase", *columns])


def test_reads_google_consent_mode():
    requests = table(
        [
            ("a.cz", "reject", "before", "https://www.google-analytics.com/g/collect?v=2&gcs=G111&cid=1"),
            ("a.cz", "reject", "after", "https://www.google-analytics.com/g/collect?v=2&gcs=G100&cid=1"),
            ("a.cz", "reject", "after", "https://ad.doubleclick.net/activity;src=1;gcs=G111;gcd=13r3"),  # ; between
            ("a.cz", "reject", "after", "https://www.google-analytics.com/g/collect?gcs=G100"),
            ("b.cz", "reject", "clicking", "https://www.google.com/ccm/collect?gcs=G101&en=page_view"),
            ("b.cz", "reject", "after", "https://www.google.com/ccm/collect?gcs=G1--"),  # not set
            ("b.cz", "accept", "after", "https://x.cz/?u=https%3A%2F%2Fg.cz%2F%3Fgcs%3DG111"),  # inside another URL
            ("b.cz", "accept", "after", "https://x.cz/?tags=gcs=G111&xgcs=G111"),  # no gcs parameter
            ("b.cz", "accept", "after", "https://x.cz/?gcs=G2111"),  # not a gcs value
            ("b.cz", "accept", "after", None),  # no URL
            ("c.cz", "reject", "after", "https://www.google.com/ccm/collect?gcs=G100#top"),  # before a fragment
            ("c.cz", "accept", "after", "https://x.cz/?gcs=G111&gcs=G100"),  # twice: the first counts
        ],
        ["url"],
    )
    found = consent_mode(requests)
    assert found[["site", "choice", "phase"]].values.tolist() == [
        ["a.cz", "reject", "after"],
        ["a.cz", "reject", "before"],
        ["b.cz", "reject", "after"],
        ["b.cz", "reject", "clicking"],
        ["c.cz", "accept", "after"],
        ["c.cz", "reject", "after"],
    ]
    assert found["gcs"].tolist() == [["G100", "G111"], ["G111"], ["G1--"], ["G101"], ["G111"], ["G100"]]
    assert found["granted"].tolist() == [True, True, False, True, True, False]  # G101 grants analytics alone


def test_tells_what_google_analytics_hits_say():
    requests = table(
        [
            ("a.cz", "reject", "before", "https://www.google-analytics.com/g/collect?v=2&gcs=G111&cid=1"),
            ("a.cz", "reject", "before", "https://www.google-analytics.com/g/collect?v=2&gcs=G100&cid=1"),
            ("a.cz", "reject", "after", "https://www.google-analytics.com/g/collect?v=2&gcs=G100&cid=1"),
            ("a.cz", "reject", "after", "https://region1.analytics.google.com/g/collect?v=2&gcs=G1-0"),  # ad unset
            ("a.cz", "accept", "after", "https://www.google-analytics.com/analytics.js"),  # no hit
            ("a.cz", "accept", "after", "https://ad.doubleclick.net/activity;src=1;gcs=G100"),  # no GA hit
            ("b.cz", "reject", "before", "https://www.google-analytics.com/g/collect?v=2&gcs=G100"),
            ("b.cz", "reject", "before", "https://www.google-analytics.com/collect?v=1&cid=1"),  # without gcs
            ("b.cz", "reject", "after", "https://www.google-analytics.com/collect?v=1&cid=1"),
            ("b.cz", "reject", "clicking", "https://www.google-analytics.com/g/collect?v=2&gcs=G1--"),  # unset
            ("c.cz", "reject", "after", "https://x.cz/?u=https://www.google-analytics.com/collect"),  # not at the start
            ("d.cz", "reject", "after", "https://www.google-analytics.com/g/collect?v=2&gcs=G100&cid=1"),
            ("d.cz", "reject", "after", "https://www.google-analytics.com/j/collect?v=1&cid=1"),  # Universal
            ("e.cz", "reject", "after", "https://region1.analytics.google.com/g/s/collect?v=2&gcs=G100"),
        ],
        ["url"],
    )
    assert analytics_consent(requests).values.tolist() == [
        ["a.cz", "reject", "after", "analytics denied in every hit"],
        ["a.cz", "reject", "before", "granted, unset or none in some hit"],
        ["b.cz", "reject", "after", "no consent signal"],
        ["b.cz", "reject", "before", "granted, unset or none in some hit"],
        ["b.cz", "reject", "clicking", "granted, unset or none in some hit"],
        ["d.cz", "reject", "after", "granted, unset or none in some hit"],
        ["e.cz", "reject", "after", "analytics denied in every hit"],
    ]


def test_decodes_tc_strings():
    assert decode_tc_string(tc(consents=[1, 3], interests=[2, 7, 10])) == ([1, 3], [2, 7, 10])
    assert decode_tc_string(tc(consents=range(1, 25))) == (list(range(1, 25)), [])
    assert decode_tc_string(tc() + ".IFoEUQQgAIQwgIwQ") == ([], [])  # other segments after a dot
    assert decode_tc_string(quote(" " + tc(interests=[24]))) == ([], [24])  # as some URLs carry it
    assert decode_tc_string(tc(consents=[1], version=1)) is None  # TCF v1
    # made in 1970 or in 2187: some other value that starts with C
    assert decode_tc_string(tc(consents=[1], created=0)) is None
    assert decode_tc_string(tc(consents=[1], created=2**36 - 1)) is None
    for placeholder in ["${GDPR_CONSENT_755}", "[GDPR_CONSENT]", "", "0", "tcunavailable", "CQvHZEAQvHZEAAHA"]:
        assert decode_tc_string(placeholder) is None
    assert decode_tc_string(tc()[:-1]) is None  # cut short in the middle of a byte
    for other in ["CQvHZEAQ+vHZ/EAAHA", "%ZZ", "čeština", "C"]:  # standard base64, a bad escape, not ASCII, 6 bits
        assert decode_tc_string(other) is None


def test_finds_tc_strings_of_each_visit():
    interest, consent, both, none = tc(interests=[2, 7]), tc(consents=[1]), tc(consents=[1, 2], interests=[2]), tc()
    cookies = table(
        [
            ("a.cz", "reject", "after", "euconsent-v2", interest),
            ("a.cz", "reject", "after", "_ga", "GA1.1.1758716732.1796842067"),
            ("a.cz", "accept", "after", "euconsent-v2", both),
            ("b.cz", "reject", "after", "euconsent-v2", None),
            ("b.cz", "reject", "before", "consent", none),  # another cookie's name
        ],
        ["name", "value"],
    )
    requests = table(
        [
            ("a.cz", "reject", "clicking", f"https://ads.test/bid?gdpr=1&gdpr_consent={none}&x=1"),
            ("a.cz", "reject", "after", f"https://ads.test/sync;gdpr_consent={consent}"),  # another string in the visit
            ("b.cz", "reject", "after", "https://ads.test/bid?gdpr_consent=${GDPR_CONSENT_755}"),
            ("b.cz", "accept", "after", "https://ads.test/bid?gdpr=1"),
        ],
        ["url"],
    )
    assert tcf(cookies, requests).values.tolist() == [
        ["a.cz", "accept", "after", True, True],
        ["a.cz", "reject", "after", True, True],
        ["a.cz", "reject", "clicking", False, False],
    ]


def test_reads_what_consent_tools_recorded():
    def cc(categories, key="categories"):
        return quote(json.dumps({key: categories, "revision": 0, "data": None}))

    cases = [  # name, value, the optional categories granted (None: not a record read here)
        ("cc_cookie", cc(["necessary"]), []),
        ("cc_cookie", cc(["necessary", "analytics"], key="level"), ["analytics"]),  # before version 3
        ("cc_cookie", quote('["necessary","analytics"]'), ["analytics"]),
        ("cc_cookie", cc([]), []),
        ("cc_cookie", "not json", None),
        ("cc_cookie", cc("necessary"), None),
        ("cc_cookie", "", None),
        ("cc_cookie", "null", None),
        ("OptanonConsent", "isGpcEnabled=0&groups=C0001%3A1%2CC0002%3A0%2CC0004%3A0&geolocation=CZ", []),
        ("OptanonConsent", "groups=C0003%3A1%2CC0001%3A1%2CC0002%3A0", ["C0003"]),
        ("OptanonConsent", "groups=1%3A1%2C2%3A1%2C4%3A0", ["2"]),  # older group names
        ("OptanonConsent", "groups=SEU01%3A1%2CSEU02%3A0", None),  # which group is required?
        ("OptanonConsent", "isGpcEnabled=0&version=6", None),
        (
            "CookieConsent",
            quote("{stamp:'x1',necessary:true,preferences:false,statistics:true,marketing:false}"),
            ["statistics"],
        ),
        ("CookieConsent", '{"necessary":true,"preferences":false,"statistics":false,"marketing":false}', []),
        ("CookieConsent", "-2", None),
        ("CookieConsent", "1,0,0,0", None),
        ("cmplz_statistics", "allow", ["statistics"]),
        ("cmplz_marketing", "deny", []),
        ("cmplz_functional", "allow", None),  # always on, says nothing about the choice
        ("cmplz_banner-status", "dismissed", None),
        ("cookielawinfo-checkbox-analytics", "no", []),
        ("cookielawinfo-checkbox-advertisement", "yes", ["advertisement"]),
        ("cookielawinfo-checkbox-functional", "yes", ["functional"]),  # optional in CookieYes
        ("cookielawinfo-checkbox-non-necessary", "yes", ["non-necessary"]),
        ("cookieyes-consent", "consentid:Q2x,consent:no,action:yes,necessary:yes,functional:no,analytics:no", []),
        ("cookieyes-consent", "consent:yes,action:yes,necessary:yes,analytics:yes,other:no", ["analytics"]),
        ("cookieyes-consent", "consentid:Q2x,consent:no,action:", None),
        (
            "CookiesConsent",
            quote('{"consent":"analytics,personalisation,marketing","cookieId":"x1"}'),
            ["analytics", "marketing", "personalisation"],
        ),
        ("CookiesConsent", '{"consent":"none","cookieId":"x1"}', []),  # Shoptet after reject
        ("CookiesConsent", '{"PersonalizationStorage":0,"AnalyticsStorage":1}', None),  # another tool's
        ("CookieScriptConsent", '{"action":"reject","consenttime":1,"categories":"[]"}', []),
        ("CookieScriptConsent", '{"action":"reject","categories":["strict"]}', []),  # strict is required
        (
            "CookieScriptConsent",
            '{"action":"accept","categories":"[\\"performance\\",\\"targeting\\"]"}',
            ["performance", "targeting"],
        ),
        ("CookieScriptConsent", '{"googleconsentmap":{"ad_storage":"targeting"},"bannershown":1}', None),  # no choice
        ("_ga", "GA1.1.1758716732.1796842067", None),
    ]
    for name, value, expected in cases:
        assert granted_categories(name, value) == expected, (name, value)


def test_never_counts_required_categories():
    named = ["necessary", "basics", "required", "essential", "strictly-necessary", "necessary-basic", "cc_technical"]
    named += ["technical_storage", "necessary_files", "functional", "functionality"]  # cc_cookie values after reject
    for category in named:
        assert granted_categories("cc_cookie", quote(json.dumps({"categories": [category]}))) == [], category
    assert granted_categories("cc_cookie", quote('{"categories":["functional","analytics"]}')) == ["analytics"]
    assert granted_categories("cc_cookie", quote('{"categories":["necessary","functionality"]}')) == ["functionality"]
    cookiebot = '{"IsEssential":true,"IsAnalytics":false,"IsMarketing":true}'
    assert granted_categories("CookieConsent", cookiebot) == ["IsMarketing"]
    for name in ["necessary", "nezbytne", "nezbytna-cookies", "technicke"]:
        assert granted_categories(f"cookielawinfo-checkbox-{name}", "yes") == [], name


def test_sums_up_records_per_visit():
    cookies = table(
        [
            ("a.cz", "reject", "after", "cmplz_statistics", "allow"),
            ("a.cz", "reject", "after", "cmplz_marketing", "deny"),
            ("a.cz", "reject", "after", "cmplz_banner-status", "dismissed"),
            ("a.cz", "accept", "after", "cmplz_statistics", "allow"),
            ("a.cz", "accept", "after", "cmplz_marketing", "allow"),
            ("b.cz", "reject", "after", "cc_cookie", quote('{"categories":["necessary"]}')),
            ("b.cz", "reject", "after", "cc_cookie", None),
            ("b.cz", "reject", "before", "_ga", "GA1.1.1758716732.1796842067"),
            ("c.cz", "reject", "before", "cookielawinfo-checkbox-necessary", "yes"),
            ("c.cz", "reject", "before", "cookielawinfo-checkbox-analytics", "yes"),  # on before any choice
        ],
        ["name", "value"],
    )
    assert consent_records(cookies).values.tolist() == [
        ["a.cz", "accept", "after", True],
        ["a.cz", "reject", "after", True],
        ["b.cz", "reject", "after", False],
        ["c.cz", "reject", "before", True],
    ]


def test_handles_tables_without_signs():
    requests = table([("a.cz", "reject", "after", "https://a.cz/")], ["url"])
    cookies = table([("a.cz", "reject", "after", "_ga", "GA1.1.1758716732.1796842067")], ["name", "value"])
    for found, columns in [
        (consent_mode(requests), ["gcs", "granted"]),
        (analytics_consent(requests), ["analytics"]),
        (tcf(cookies, requests), ["consent", "interest"]),
        (consent_records(cookies), ["granted"]),
    ]:
        assert found.empty and list(found.columns) == ["site", "choice", "phase", *columns]
