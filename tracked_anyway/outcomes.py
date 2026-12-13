"""Where tracking IDs go. A tracking ID is a cookie that cookies.label marks as tracking. A visit uses one if
the ID reaches a third party (as parties.label calls one) during that visit, in one of two ways:

- sent: a third party's tracking cookie goes out in the Cookie header of a request to a host within its domain;
- shared: a piece of its value (cookies.pieces) is in the URL or POST body of a request to a third party.
  Only pieces that can single out a browser count: at least 8 long, with a digit, not a Unix time within
  3 days of the visit, not part of a TCF consent string made within 3 days of it, and in no other branch's cookies.

The receiver is the owner of the cookie's domain (sent) or of the request's host (shared). uses() searches the
whole crawl once; analysis.per_visit then tells which visits used an ID.
site_type() sorts sites by when they use one.
"""

import base64
import re
from urllib.parse import unquote, urlsplit

import pandas as pd

from tracked_anyway import parties
from tracked_anyway.analysis import STATES, VISIT
from tracked_anyway.cookies import DAY

MIN_PIECE_LENGTH = 8  # as Englehardt & Narayanan (2016)
NEAR_DAYS = 3  # a Unix time this close to the visit is a time stamp, not an ID
TIME_STAMP = re.compile(r"[a-z]*(\d{10})(?:\d{3}){0,2}", re.IGNORECASE)  # as cookies.UNIX_TIME, and µs too
COOKIE = [*VISIT, "domain", "name"]  # a cookie in one visit's jar


def host_within(url: str, domain: str) -> bool:
    """Whether a browser sends a cookie of this domain to url's host: .b.cz covers b.cz and a.b.cz, a host-only
    cookie's domain (no leading dot) its host alone."""
    host = urlsplit(url).hostname or ""
    return host == domain.lstrip(".") or (domain.startswith(".") and host.endswith(domain))


def is_near_time(piece: str, start: float) -> bool:
    """Whether piece is a Unix time within NEAR_DAYS of start (in seconds), e.g. 1796842067 or s1796842067123."""
    match = TIME_STAMP.fullmatch(piece)
    return match is not None and abs(int(match[1]) - start) < NEAR_DAYS * DAY


def is_consent_string(text: str, start: float) -> bool:
    """Whether text starts with an IAB TCF v2 consent string made within NEAR_DAYS of start (in seconds):
    base64url whose first 6 bits, the version, are 2 and whose next 36 are when it was made, in tenths of a
    second. Pages send it to ad tech in gdpr_consent=, but it holds only choices, a vendor list and times
    (rounded to the day since TCF 2.2), so it is not an ID. The format:
    github.com/InteractiveAdvertisingBureau/GDPR-Transparency-and-Consent-Framework"""
    try:
        bits = int.from_bytes(base64.urlsafe_b64decode(text[:8]), "big")
    except ValueError:
        return False
    return bits >> 42 == 2 and abs((bits >> 6) % 2**36 / 10 - start) < NEAR_DAYS * DAY


def id_pieces(cookies: pd.DataFrame, visits: pd.DataFrame) -> pd.DataFrame:
    """The pieces of each visit's tracking IDs that can single out its browser (see above): one row per visit,
    cookie (domain and name) and piece. cookies are the whole crawl's, from cookies.label; visits need start."""
    # split at punctuation but dots, so a consent string and its segments stay one word
    words = cookies["value"].fillna("").map(unquote).str.split(r"[^\w.-]+", regex=True)
    rows = cookies[[*COOKIE, "tracking"]].assign(word=words).explode("word")
    rows = rows.assign(piece=rows["word"].str.split(".")).explode("piece")
    rows = rows.loc[(rows["piece"].str.len() >= MIN_PIECE_LENGTH) & rows["piece"].str.contains(r"\d")]
    branch = pd.Series(rows["site"] + " " + rows["choice"])
    in_one_branch = branch.groupby(rows["piece"]).transform("nunique") == 1  # among all cookies, IDs or not
    starts = pd.to_datetime(visits.set_index(VISIT)["start"], utc=True).map(pd.Timestamp.timestamp)
    rows = rows.loc[in_one_branch & rows["tracking"]].join(starts, on=VISIT)
    kept = [
        not is_near_time(piece, start) and not is_consent_string(word, start)
        for piece, word, start in zip(rows["piece"], rows["word"], rows["start"], strict=True)
    ]
    return rows.loc[kept, [*COOKIE, "piece"]].drop_duplicates()


def find_pieces(wanted: pd.DataFrame, texts: pd.DataFrame, column: str) -> pd.DataFrame:
    """Each row of wanted (id_pieces) with the url of every row of texts, from the same visit, whose column (a
    URL or a POST body) holds its piece. texts need site, choice, phase, url and column."""
    by_visit = wanted.groupby(VISIT)["piece"].agg(list).to_dict()
    keys = zip(*(texts[key] for key in VISIT))
    hits = [
        (*visit, url, piece)
        for visit, url, text in zip(keys, texts["url"], texts[column], strict=True)
        for piece in by_visit.get(visit, [])
        if piece in text
    ]
    return pd.DataFrame(hits, columns=[*VISIT, "url", "piece"]).merge(wanted, on=[*VISIT, "piece"])


def sent(cookies: pd.DataFrame, requests: pd.DataFrame) -> pd.DataFrame:
    """Each visit's third-party tracking cookies whose name went out in the Cookie header of one of the
    visit's requests to a host within the cookie's domain, with that url and the receiver: the cookie's owner."""
    ids = cookies.loc[cookies["tracking"] & cookies["third_party"], [*COOKIE, "owner"]].drop_duplicates()
    ids = ids.rename(columns={"owner": "receiver"})
    names = requests.loc[requests["cookies"].map(len) > 0, [*VISIT, "url", "cookies"]]
    found = ids.merge(names.explode("cookies").rename(columns={"cookies": "name"}), on=[*VISIT, "name"])
    return found.loc[list(map(host_within, found["url"], found["domain"]))]


def shared(
    cookies: pd.DataFrame, requests: pd.DataFrame, posts: pd.DataFrame, visits: pd.DataFrame, lists: parties.Lists
) -> pd.DataFrame:
    """The pieces of each visit's tracking IDs (id_pieces) found in the URL or POST body of one of the
    visit's requests to a third party, with that url and the receiver: its owner."""
    wanted = id_pieces(cookies, visits)
    found = pd.concat([find_pieces(wanted, requests, "url"), find_pieces(wanted, posts, "body")], ignore_index=True)
    party = parties.label(found[["site", "url"]].assign(type=""), visits, lists)  # type only matters to trackers
    return found.assign(receiver=party["owner"]).loc[party["third_party"]]


def uses(
    cookies: pd.DataFrame, requests: pd.DataFrame, posts: pd.DataFrame, visits: pd.DataFrame, lists: parties.Lists
) -> pd.DataFrame:
    """Every use of a tracking ID (see above): one row per visit, cookie (domain and name), channel ("sent" or
    "shared") and receiver, sorted. cookies are the whole crawl's, from cookies.label; requests need
    site, choice, phase, url and cookies (the names sent); posts site, choice, phase, url and body; visits site,
    choice, phase, start and final_url; lists is parties.load()."""
    found = pd.concat(
        [
            sent(cookies, requests).assign(channel="sent"),
            shared(cookies, requests, posts, visits, lists).assign(channel="shared"),
        ]
    )
    columns = [*COOKIE, "channel", "receiver"]
    return found.loc[:, columns].drop_duplicates().sort_values(columns).reset_index(drop=True)


def site_type(used: pd.DataFrame) -> pd.Series:
    """Each site's type, from whether it used a tracking ID in each state (a row per site, a column per state of
    analysis.STATES): "continued" (before and after reject), "started" (after reject, not before), "none after
    either choice", and, among sites that use one after accept, "stopped" (before, not after reject) or "never"
    (neither before nor after reject)."""
    before, after_reject, after_accept = (used[state] for state in STATES)
    return (
        pd.Series("never", index=used.index)
        .mask(before, "stopped")
        .mask(~after_accept, "none after either choice")
        .mask(after_reject, "started")
        .mask(before & after_reject, "continued")
    )
