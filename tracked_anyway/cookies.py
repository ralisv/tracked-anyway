"""ID cookies: cookies that give a browser its own lasting ID, so a tracker knows it again later.

A cookie is an ID cookie if it lives at least 30 days from the branch's first load and two fresh
browsers that did the same thing got clearly different values: some piece of the value (split at
punctuation), at least 6 long, is less than 2/3 alike. Englehardt & Narayanan (2016) use 90 days and
8 characters; 30 days keeps Seznam's IDs and 6 Clarity's. Unix times less than a day apart count as
alike.

The same thing means: neither has clicked yet (a site's two branches before the click), or both
clicked the same button on different sites (how a third party's cookie gets compared). After the
click a site's two branches aren't compared: one rejected and one accepted, so their consent cookies
differ on purpose. A cookie with no such pair, like a site's _ga that only the accept branch got, is
judged by its name: an ID if that name was one on most other domains. A value two browsers both
got can't tell them apart, so it is never an ID.

What a cookie is for comes from cookies.json (common names, each with its source), else the Open
Cookie Database (github.com/jkwakman/Open-Cookie-Database, Apache-2.0, pinned to a commit and
downloaded into data/ on first use), else DuckDuckGo's categories for its domain. A tracking cookie is
an ID cookie that isn't for consent or security. Its owner, and whether it is third-party, are those of
a request to its domain (see parties.label). Run this to see the commonest ID cookies cookies.json
doesn't list, to extend it:

python -m tracked_anyway.cookies --crawl data/final-crawl
"""

import argparse
import functools
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import unquote

import pandas as pd

from tracked_anyway import parties
from tracked_anyway.analysis import state
from tracked_anyway.sites import ROOT, download

MIN_DAYS = 30
MIN_ID_LENGTH = 6
ALIKE = 0.66  # two pieces at least this alike hold the same ID
DAY = 86400
UNIX_TIME = re.compile(r"(?P<letters>[a-z]*)(?P<time>\d{10}|\d{13})", re.IGNORECASE)  # in s or ms
COMMIT = "3a5d178025e9bb1fa357a3042bf7c60a8b21f6fc"  # 2026-12-11
COOKIE_DB = ROOT / "data" / f"open-cookie-database-{COMMIT[:7]}.csv"
COOKIES_JSON = Path(__file__).with_name("cookies.json")
MIN_PREFIX = 4  # shorter prefix entries (_s, SR, tp, …) would match far too many names
HARMLESS = {"Consent", "Security"}
TRACKER_PURPOSES = {  # DuckDuckGo's categories that tell what a cookie is for, the stronger first
    "Advertising": "Marketing",
    "Ad Motivated Tracking": "Marketing",
    "Action Pixels": "Marketing",
    "Third-Party Analytics Marketing": "Marketing",
    "Analytics": "Analytics",
    "Audience Measurement": "Analytics",
    "Session Replay": "Analytics",
}


def pieces(value: str) -> list[str]:
    """A cookie value split at punctuation: GA1.1.1758716732.1796842067 → GA1, 1, 1758716732, 1796842067."""
    return re.split(r"[^\w-]+", unquote(value))


def close_times(x: str, y: str) -> bool:
    """Whether two pieces are Unix times less than a day apart, after the same letters (s1796842065)."""
    a, b = UNIX_TIME.fullmatch(x), UNIX_TIME.fullmatch(y)
    if not (a and b and a["letters"] == b["letters"] and len(a["time"]) == len(b["time"])):
        return False
    return abs(int(a["time"]) - int(b["time"])) < DAY * (1000 if len(a["time"]) == 13 else 1)


def different_ids(a: str, b: str) -> bool:
    """Whether two values of a cookie hold different IDs: two pieces in the same place, both at least
    MIN_ID_LENGTH long, are less than ALIKE alike and aren't close times."""
    return any(
        min(len(x), len(y)) >= MIN_ID_LENGTH
        and not close_times(x, y)
        and SequenceMatcher(None, x, y, autojunk=False).ratio() < ALIKE
        for x, y in zip(pieces(a), pieces(b))
    )


def pairs_differ(candidates: pd.DataFrame) -> pd.Series:
    """For each domain and name, whether browsers in the same state ("before", "after reject", …) got
    different IDs: in some state, most pairs of browsers next to each other (by site) did. A domain and
    name no two browsers got in one state is left out."""
    browsers = candidates.sort_values(["site", "choice", "value"])
    browsers = browsers.drop_duplicates(["domain", "name", "state", "site", "choice"])
    values = browsers.groupby(["domain", "name", "state"])["value"].agg(list)  # one per browser, by site
    pairs = values.loc[values.map(len) >= 2]
    differing = pairs.map(lambda v: sum(map(different_ids, v, v[1:])) / (len(v) - 1))
    return differing.groupby(level=["domain", "name"]).max().gt(0.5)


def is_id(cookies: pd.DataFrame, visits: pd.DataFrame) -> pd.Series:
    """Whether each cookie is an ID cookie: it lives at least MIN_DAYS from its branch's first load (the
    "before" visit's start), its value is at least MIN_ID_LENGTH long, no other browser got the same value,
    and pairs_differ says its domain and name hold IDs. Without a pair there, its name must hold IDs on
    most domains that have one."""
    starts = visits.loc[visits["phase"] == "before"].set_index(["site", "choice"])["start"]
    rows = cookies.join(starts, on=["site", "choice"])
    rows = rows.assign(domain=rows["domain"].str.lstrip("."), state=state(rows))
    lifetime = pd.to_datetime(rows["expires"], unit="s", utc=True) - pd.to_datetime(rows["start"], utc=True)
    candidate = (lifetime >= pd.Timedelta(days=MIN_DAYS)) & (rows["value"].str.len() >= MIN_ID_LENGTH)
    browser = rows["site"] + " " + rows["choice"]
    shared = browser.groupby([rows["domain"], rows["name"], rows["value"]]).transform("nunique").gt(1)
    by_domain = pairs_differ(rows.loc[candidate])
    by_name = pd.Series(by_domain.groupby(level="name").mean()).gt(0.5)
    # its domain's verdict, else its name's, else not an ID
    keys = pd.Series(list(zip(rows["domain"], rows["name"])), index=rows.index, dtype=object)
    verdict = keys.map(by_domain.to_dict()).fillna(pd.Series(rows["name"]).map(by_name)).fillna(False)
    return (candidate & ~shared & verdict).astype(bool)


def json_entries(cookies: pd.DataFrame, path: Path = COOKIES_JSON) -> pd.Series:
    """Each cookie's entry in cookies.json (its purpose, vendor and source), or missing if it doesn't list
    it. A name ending in * is a prefix; an entry with a domain covers only that domain and its subdomains.
    The most specific entry decides: one with a domain first, then an exact name, then the longest prefix."""
    entries = sorted(
        json.loads(path.read_text())["cookies"],
        key=lambda entry: (not entry.get("domain"), entry["name"].endswith("*"), -len(entry["name"])),
    )

    def named(pattern: str, name: str) -> bool:
        return name.startswith(pattern[:-1]) if pattern.endswith("*") else name == pattern

    def within(domain: str, parent: str | None) -> bool:
        parent = (parent or "").lstrip(".")
        return not parent or domain == parent or domain.endswith("." + parent)

    @functools.cache
    def entries_for(name: str) -> list[dict[str, str]]:
        return [entry for entry in entries if named(entry["name"], name)]

    domains = cookies["domain"].str.lstrip(".")
    found = [
        next((entry for entry in entries_for(name) if within(domain, entry.get("domain"))), None)
        for name, domain in zip(cookies["name"], domains, strict=True)
    ]
    return pd.Series(found, index=cookies.index, dtype=object)


def json_purposes(cookies: pd.DataFrame, path: Path = COOKIES_JSON) -> pd.Series:
    """What cookies.json says each cookie is for, or missing if it doesn't list it (see json_entries)."""
    return json_entries(cookies, path).str.get("purpose")


def download_db(path: Path = COOKIE_DB) -> Path:
    """Path to the Open Cookie Database at COMMIT, downloaded on first use."""
    return download(
        f"https://raw.githubusercontent.com/jkwakman/Open-Cookie-Database/{COMMIT}/open-cookie-database.csv", path
    )


def db_purposes(cookies: pd.DataFrame, path: Path | None = None) -> pd.Series:
    """What the Open Cookie Database says each cookie is for: by its name, else by its longest prefix entry
    at least MIN_PREFIX long (_ga_ covers _ga_2QX4Y). The few names it lists twice take the first."""
    db = pd.read_csv(path or download_db())
    db = db.assign(name=db["Cookie / Data Key name"].str.strip())
    wild = db["Wildcard match"] == 1
    exact = db.loc[~wild].drop_duplicates("name").set_index("name")["Category"].to_dict()
    wildcards = db.loc[wild & (db["name"].str.len() >= MIN_PREFIX)]
    prefixes = sorted(zip(wildcards["name"], wildcards["Category"], strict=True), key=lambda p: -len(p[0]))

    @functools.cache
    def purpose(name: str) -> str | None:
        return exact.get(name) or next((category for prefix, category in prefixes if name.startswith(prefix)), None)

    return pd.Series(cookies["name"]).map(purpose)


def tracker_purposes(cookies: pd.DataFrame, lists: parties.Lists) -> pd.Series:
    """What DuckDuckGo's tracker list says each cookie's domain is used for, by TRACKER_PURPOSES."""

    @functools.cache
    def purpose(domain: str) -> str | None:
        categories = (parties.find(domain, lists["trackers"]) or {}).get("categories", [])
        return next((p for category, p in TRACKER_PURPOSES.items() if category in categories), None)

    return cookies["domain"].str.lstrip(".").map(purpose)


def purposes(
    cookies: pd.DataFrame, lists: parties.Lists, cookies_json: Path = COOKIES_JSON, cookie_db: Path | None = None
) -> pd.Series:
    """What each cookie is for ("Consent", "Security", "Functional", "Analytics", "Marketing", …), or
    missing if no list knows: cookies.json, else the Open Cookie Database, else DuckDuckGo's list."""
    by_json = json_purposes(cookies, cookies_json)
    return by_json.fillna(db_purposes(cookies, cookie_db)).fillna(tracker_purposes(cookies, lists))


def label(
    cookies: pd.DataFrame,
    visits: pd.DataFrame,
    lists: parties.Lists,
    cookies_json: Path = COOKIES_JSON,
    cookie_db: Path | None = None,
) -> pd.DataFrame:
    """cookies with `id` (see is_id), `purpose` (see purposes), `tracking` (an ID cookie that isn't for
    consent or security), and the `owner` and `third_party` of a request to the cookie's domain (see
    parties.label). visits needs site, choice, phase, start and final_url; lists is parties.load()."""
    ids = is_id(cookies, visits)
    purpose = purposes(cookies, lists, cookies_json, cookie_db)
    requests = cookies[["site"]].assign(url="https://" + cookies["domain"].str.lstrip("."), type="")
    party = parties.label(requests, visits, lists)
    return cookies.assign(
        id=ids,
        purpose=purpose,
        tracking=ids & ~purpose.isin(HARMLESS),
        owner=party["owner"],
        third_party=party["third_party"],
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crawl", type=Path, default=ROOT / "data", help="the crawl's folder (default data/)")
    ap.add_argument("-n", type=int, default=40, help="how many names to show (default 40)")
    args = ap.parse_args()
    cookies = pd.read_parquet(args.crawl / "tables" / "cookies.parquet")
    visits = pd.read_parquet(args.crawl / "tables" / "visits.parquet")
    labelled = label(cookies, visits, parties.load())
    unlisted = labelled.loc[labelled["id"] & json_purposes(labelled).isna()]
    unlisted = unlisted.assign(domain=unlisted["domain"].str.lstrip("."), purpose=unlisted["purpose"].fillna("?"))
    top = unlisted.groupby("name").agg(
        sites=("site", "nunique"), domain=("domain", "first"), purpose=("purpose", "first")
    )
    for name, row in top.sort_values("sites", ascending=False).head(args.n).iterrows():
        print(f"{row['sites']:4} sites  {name:30} {row['domain']:30} {row['purpose']}")


if __name__ == "__main__":
    main()
