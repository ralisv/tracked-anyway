from urllib.parse import quote

import pandas as pd

from tracked_anyway.signals import consent_mode, decode_tc_string, tcf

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


def test_handles_tables_without_signs():
    requests = table([("a.cz", "reject", "after", "https://a.cz/")], ["url"])
    cookies = table([("a.cz", "reject", "after", "_ga", "GA1.1.1758716732.1796842067")], ["name", "value"])
    for found, columns in [
        (consent_mode(requests), ["gcs", "granted"]),
        (tcf(cookies, requests), ["consent", "interest"]),
    ]:
        assert found.empty and list(found.columns) == ["site", "choice", "phase", *columns]
