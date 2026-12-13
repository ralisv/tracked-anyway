"""Consent signals of each visit: what the browser told Google and ad tech about consent, and what the consent
tool itself saved, to set against the choice made. A signal already there before the click says little about
the click, and legitimate interest left on after reject is how many TCF tools work, not a refusal overridden.

- consent_mode: Google's tags send gcs=G1<ad_storage><analytics_storage> with each hit, 1 for granted, 0 for
  denied and - for not set, so G111 tells Google both were granted and G100 neither. analytics_consent sorts
  each visit's Google Analytics hits by what they said about analytics storage.
- tcf: the TC string a TCF consent tool keeps (the euconsent-v2 cookie) and passes to ad tech (gdpr_consent= in
  URLs) lists the purposes with consent and those claimed under legitimate interest (IAB TCF v2).
- consent_records: the consent tool's own record, in cookieconsent's cc_cookie, OneTrust's OptanonConsent,
  Cookiebot's CookieConsent, Complianz's cmplz_<category>, CookieYes's cookieyes-consent and
  cookielawinfo-checkbox-<category>, Shoptet's CookiesConsent and Cookie-Script's CookieScriptConsent, says
  which categories the visitor granted. Required categories, which no one can refuse, never count.

Visits are keyed by site, choice and phase, as in analysis.py. Requests also have the "clicking" phase, so what
is read from them can have it too.
"""

import base64
import json
import re
from datetime import UTC, datetime
from typing import Any, NamedTuple
from urllib.parse import parse_qs, unquote, unquote_plus

import pandas as pd

from tracked_anyway.analysis import VISIT

GCS_VALUE = r"G1[01-]{2}"
# a Google Analytics hit: GA4's g/collect and g/s/collect, Universal Analytics' collect and j/collect
GA_HIT = r"^https?://[^/]*(?:google-analytics\.com|analytics\.google\.com)/(?:[gj]/|g/s/)?collect"
TC_YEARS = range(2019, 2031)  # when a TC string can have been made; other base64 values mostly fall outside
# where the fields of a TC string's core segment are, in bits (IAB TCF v2)
TC_VERSION, TC_CREATED = slice(0, 6), slice(6, 42)
TC_CONSENTS, TC_INTERESTS = slice(152, 176), slice(176, 200)
# names tools give the categories one can't refuse; "non-necessary" is CookieYes's optional one
REQUIRED_CATEGORY = re.compile(
    r"(?<!non.)necess|essential|required|strict|basic|techni|nezbytn|nutn|^(C0001|1)$", re.IGNORECASE
)


class TCString(NamedTuple):
    """The purposes (1–24) a TC string's core segment gives consent for and claims legitimate interest for."""

    consents: list[int]
    interests: list[int]


def url_parameter(requests: pd.DataFrame, name: str) -> pd.DataFrame:
    """The visit and value of URL parameter name (after ?, & or ;) of each request that has it; the first value
    if it is there twice."""
    found = requests.loc[requests["url"].str.contains(f"{name}=", regex=False), [*VISIT, "url"]]
    return found[VISIT].assign(value=found["url"].str.extract(rf"[?&;]{name}=([^&;#]*)", expand=False)).dropna()


def consent_mode(requests: pd.DataFrame) -> pd.DataFrame:
    """One row per visit whose requests sent Google consent mode's gcs: the values sent (`gcs`, sorted) and
    whether one granted ad or analytics storage or both (`granted`: G101, G110, G111, …; only G111 grants both)."""
    sent = url_parameter(requests, "gcs")
    sent = sent.loc[sent["value"].str.fullmatch(GCS_VALUE)]
    sent = sent.assign(granted=sent["value"].str[2:].str.contains("1"))  # a 1 after G1
    return sent.groupby(VISIT, as_index=False).agg(
        gcs=("value", lambda values: sorted(set(values))), granted=("granted", "any")
    )


def analytics_consent(requests: pd.DataFrame) -> pd.DataFrame:
    """One row per visit that sent Google Analytics hits (GA_HIT), with what their gcs said about analytics
    storage (`analytics`): "analytics denied in every hit" (G1x0), "no consent signal" (no hit sent gcs) or
    "granted, unset or none in some hit"."""
    hits = requests.loc[requests["url"].str.contains(GA_HIT), [*VISIT, "url"]]
    gcs = hits["url"].str.extract(rf"[?&;]gcs=({GCS_VALUE})", expand=False)
    hits = hits.assign(signal=gcs.notna(), denied=gcs.str[3] == "0")  # G1x0: analytics storage denied
    visits = hits.groupby(VISIT, as_index=False).agg(signal=("signal", "any"), denied=("denied", "all"))
    kinds = pd.Series("granted, unset or none in some hit", visits.index)
    kinds = kinds.mask(~visits["signal"], "no consent signal").mask(visits["denied"], "analytics denied in every hit")
    return visits[VISIT].assign(analytics=kinds)


def decode_tc_string(value: str) -> TCString | None:
    """What a TCF v2 TC string's core segment says (see TCString), or None if value isn't one: not base64url, too
    short, another version or made outside TC_YEARS. value may be URL-encoded and have more segments after a dot."""
    core = unquote_plus(value).strip().split(".")[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", core) or len(core) % 4 == 1:  # base64 is never 4n + 1 long
        return None
    bits = "".join(f"{byte:08b}" for byte in base64.urlsafe_b64decode(core + "=" * (-len(core) % 4)))
    if len(bits) < TC_INTERESTS.stop or int(bits[TC_VERSION], 2) != 2:
        return None
    if datetime.fromtimestamp(int(bits[TC_CREATED], 2) / 10, UTC).year not in TC_YEARS:  # in tenths of a second
        return None

    def purposes(field: slice) -> list[int]:
        return [purpose for purpose, bit in enumerate(bits[field], start=1) if bit == "1"]

    return TCString(purposes(TC_CONSENTS), purposes(TC_INTERESTS))


def tcf(cookies: pd.DataFrame, requests: pd.DataFrame) -> pd.DataFrame:
    """One row per visit with a TC string, in its euconsent-v2 cookie or a gdpr_consent= URL parameter: whether
    any string gave a purpose consent (`consent`) or claimed a legitimate interest (`interest`)."""
    in_cookies = cookies.loc[cookies["name"] == "euconsent-v2", [*VISIT, "value"]].dropna()
    strings = pd.concat([in_cookies, url_parameter(requests, "gdpr_consent")], ignore_index=True).drop_duplicates()
    tcs = strings["value"].map(decode_tc_string).dropna()  # None if not a TC string
    per_string = strings.loc[tcs.index, VISIT].assign(
        consent=[bool(tc.consents) for tc in tcs], interest=[bool(tc.interests) for tc in tcs]
    )
    return per_string.groupby(VISIT, as_index=False)[["consent", "interest"]].any()


def json_value(text: Any) -> Any:
    """text read as JSON, or None if it isn't a string of JSON."""
    try:
        return json.loads(text)
    except TypeError, ValueError:
        return None


def record_categories(name: str, value: str) -> dict[str, bool] | None:
    """Each category a consent tool's record cookie names, with whether it is granted; None if the cookie isn't
    a record read here or can't be read."""
    text = unquote(value)
    stored = json_value(text) if name in ("cc_cookie", "CookiesConsent", "CookieScriptConsent") else None
    found = stored if isinstance(stored, dict) else {}
    if name == "cc_cookie":  # the granted ones: {"categories": [...], …}, before version 3 {"level": [...], …}
        stored = stored.get("categories", stored.get("level")) if isinstance(stored, dict) else stored
        return dict.fromkeys(map(str, stored), True) if isinstance(stored, list) else None
    if name == "CookiesConsent" and isinstance(consent := found.get("consent"), str):  # Shoptet's: {"consent": "…"}
        return dict.fromkeys([category for category in consent.split(",") if category not in ("", "none")], True)
    if name == "CookieScriptConsent" and "action" in found:  # {"action": "reject", "categories": "[]", …}
        categories = found.get("categories", [])  # a list, or a list as JSON; no action yet: no choice made
        categories = categories if isinstance(categories, list) else json_value(categories)
        return dict.fromkeys(map(str, categories), True) if isinstance(categories, list) else None
    if name == "OptanonConsent":  # …&groups=C0001:1,C0002:0&…
        groups = parse_qs(value).get("groups", [""])[0]
        return {group: on == "1" for group, _, on in (item.partition(":") for item in groups.split(",") if item)}
    if name in ("CookieConsent", "cookieyes-consent"):  # {stamp:'…',necessary:true,…}; consentid:…,consent:no,…
        pairs = re.findall(r"(\w+)\"?:(true|false|yes|no)\b", text)
        # CookieYes's consent and action say whether the visitor chose, not what
        return {key: on in ("true", "yes") for key, on in pairs if key not in ("consent", "action")}
    if match := re.fullmatch(r"cmplz_(preferences|statistics|marketing)|cookielawinfo-checkbox-(.+)", name):
        return {match[1] or match[2]: text in ("allow", "yes")}
    return None


def granted_categories(name: str, value: str) -> list[str] | None:
    """The optional categories a consent tool's record cookie says were granted (sorted; empty if none), or None
    if it isn't a record read here. Required categories go by REQUIRED_CATEGORY, or, in a cc_cookie that has none
    of those names, by "function" (some sites call theirs "functional"). OneTrust, Cookiebot and CookieYes always
    store their required category, so a value without one is not read."""
    categories = record_categories(name, value)
    if categories is None:
        return None
    required = {category for category in categories if REQUIRED_CATEGORY.search(category)}
    if name == "cc_cookie" and not required:
        required = {category for category in categories if "function" in category.lower()}
    if name in ("OptanonConsent", "CookieConsent", "cookieyes-consent") and not required:
        return None
    return sorted(category for category, on in categories.items() if on and category not in required)


def consent_records(cookies: pd.DataFrame) -> pd.DataFrame:
    """One row per visit whose cookies hold a consent tool's record that can be read: whether one granted an
    optional category (`granted`). A cookie without a value is not read."""
    kept = cookies.dropna(subset="value")
    categories = pd.Series(list(map(granted_categories, kept["name"], kept["value"])), kept.index)
    categories = categories.dropna()  # None if not a record read here
    records = kept.loc[categories.index, VISIT].assign(granted=categories.map(bool))
    return records.groupby(VISIT, as_index=False)[["granted"]].any()
