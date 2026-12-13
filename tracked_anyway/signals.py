"""Consent signals of each visit: what the browser told Google and ad tech about consent, to set against the
choice made. A signal already there before the click says little about the click, and legitimate interest left
on after reject is how many TCF tools work, not a refusal overridden.

- consent_mode: Google's tags send gcs=G1<ad_storage><analytics_storage> with each hit, 1 for granted, 0 for
  denied and - for not set, so G111 tells Google both were granted and G100 neither.
- tcf: the TC string a TCF consent tool keeps (the euconsent-v2 cookie) and passes to ad tech (gdpr_consent= in
  URLs) lists the purposes with consent and those claimed under legitimate interest (IAB TCF v2).

Visits are keyed by site, choice and phase, as in analysis.py. Requests also have the "clicking" phase, so what
is read from them can have it too.
"""

import base64
import re
from datetime import UTC, datetime
from typing import NamedTuple
from urllib.parse import unquote_plus

import pandas as pd

from tracked_anyway.analysis import VISIT

GCS_VALUE = r"G1[01-]{2}"
TC_YEARS = range(2019, 2031)  # when a TC string can have been made; other base64 values mostly fall outside
# where the fields of a TC string's core segment are, in bits (IAB TCF v2)
TC_VERSION, TC_CREATED = slice(0, 6), slice(6, 42)
TC_CONSENTS, TC_INTERESTS = slice(152, 176), slice(176, 200)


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
