"""Third parties and trackers. A request's host belongs to a domain (the part one registers, by the
public suffix list), the domain to an owner, and the request is a tracker request if DuckDuckGo's
tracker list would block it. parties.json adds Czech owners and trackers that list misses, each
with its source: a page that shows who owns the domain or what it tracks.

The list is pinned to a commit of github.com/duckduckgo/tracker-blocklists (CC BY-NC-SA 4.0) and
downloaded into data/ on first use. Run this to see the third-party domains neither list knows, the
most common first, to extend parties.json.

python -m tracked_anyway.parties --crawl data/pilot
"""

import argparse
import functools
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pandas as pd
import tldextract

from tracked_anyway.sites import ROOT, download

COMMIT = "978bafaa58a83eba4a1198458b0803a677a13680"  # 2026-12-03
TDS = ROOT / "data" / f"tds-{COMMIT[:7]}.json"
CZECH = Path(__file__).with_name("parties.json")
SUFFIXES = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True)
TYPES = {"xhr": "xmlhttprequest", "fetch": "xmlhttprequest"}  # resource types as the list names them
# A call to Meta's Conversions API gateway, on any host: https://connect.facebook.net/signals/plugins/openbridge3.js
GATEWAY = re.compile(r"/events(\?cee=|/[0-9a-f]{64})")  # or /events/<SHA-256 of the site's domain>
Lists = dict[str, dict[str, Any]]
pattern = functools.cache(re.compile)


def download_tds(path: Path = TDS) -> Path:
    """Path to DuckDuckGo's list at COMMIT, downloaded on first use."""
    return download(
        f"https://raw.githubusercontent.com/duckduckgo/tracker-blocklists/{COMMIT}/web/v6/extension-tds.json", path
    )


def load(tds: Path | None = None) -> Lists:
    """Owners ({domain: owner}) and trackers ({domain: entry}) from DuckDuckGo's list, with
    parties.json on top. Owners go by their short name: "Google" for "Google Ads (Google)"."""
    ddg = json.loads((tds or download_tds()).read_text())
    czech = json.loads(CZECH.read_text())
    names = {entity: info.get("displayName", entity) for entity, info in ddg["entities"].items()}
    names = {entity: m[1] if (m := re.search(r"\((.+)\)$", name)) else name for entity, name in names.items()}
    owners = {domain: names.get(entity, entity) for domain, entity in ddg["domains"].items()}
    owners |= {domain: name for name, domains in czech["owners"].items() for domain in domains}
    return {"owners": owners, "trackers": ddg["trackers"] | czech["trackers"]}


def find(host: str, table: dict[str, Any]) -> Any:
    """table's entry for host or the nearest domain above it: for a.b.cz, a.b.cz, then b.cz."""
    parts = host.split(".")
    return next((table[d] for i in range(len(parts) - 1) if (d := ".".join(parts[i:])) in table), None)


def domain(host: str) -> str:
    """The part of host one registers, e.g. idnes.cz for i.idnes.cz; the host itself for an IP address."""
    return SUFFIXES(host).top_domain_under_public_suffix or host


def owner(host: str, lists: Lists) -> str:
    """Who owns host, by the lists; its domain if they don't say."""
    return find(host, lists["owners"]) or domain(host)


def covers(condition: dict[str, list[str]], site: str, kind: str) -> bool:
    """Whether a rule's options or exceptions cover requests of this kind on this site."""
    return all(
        value in condition.get(key, [value]) for key, value in (("domains", site), ("types", TYPES.get(kind, kind)))
    )


def blocked(url: str, site: str, kind: str, entry: dict[str, Any]) -> bool:
    """Whether DuckDuckGo would block a request to a listed tracker: the first rule matching the URL
    decides, else the tracker's default."""
    for rule in entry.get("rules", []):
        if pattern(rule["rule"]).search(url) and covers(rule.get("options", {}), site, kind):
            excepted = "exceptions" in rule and covers(rule["exceptions"], site, kind)
            return rule.get("action") != "ignore" and not excepted
    return entry.get("default", "block") == "block"


def label(requests: pd.DataFrame, visits: pd.DataFrame, lists: Lists) -> pd.DataFrame:
    """requests with each one's domain and owner (Facebook for a call to Meta's gateway), whether
    it is third-party (its owner is neither the site's nor that of a page the site moved to), whether
    it is a tracker request, and the tracker's categories (empty if it isn't one)."""
    hosts = [urlsplit(url).hostname or "" for url in requests["url"]]
    by_host = {host: owner(host, lists) for host in set(hosts)}
    facebook = owner("facebook.com", lists)
    owners = [
        facebook if GATEWAY.search(url) else by_host[host] for host, url in zip(hosts, requests["url"], strict=True)
    ]
    entries = {host: find(host, lists["trackers"]) for host in set(hosts)}
    moved = visits.dropna(subset="final_url").groupby("site")["final_url"].agg(list).to_dict()
    first = {
        site: {owner(site, lists)} | {owner(urlsplit(url).hostname or site, lists) for url in moved.get(site, [])}
        for site in set(requests["site"])
    }
    trackers = [
        bool(entries[host]) and blocked(url, site, kind, entries[host])
        for host, url, site, kind in zip(hosts, requests["url"], requests["site"], requests["type"], strict=True)
    ]
    return requests.assign(
        domain=[domain(host) for host in hosts],
        owner=owners,
        third_party=[
            bool(host) and who not in first[site]
            for host, who, site in zip(hosts, owners, requests["site"], strict=True)
        ],
        tracker=trackers,
        categories=[entries[host]["categories"] if t else [] for host, t in zip(hosts, trackers, strict=True)],
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crawl", type=Path, default=ROOT / "data", help="the crawl's folder (default data/)")
    ap.add_argument("-n", type=int, default=40, help="how many domains to show (default 40)")
    args = ap.parse_args()
    lists = load()
    requests = pd.read_parquet(args.crawl / "tables" / "requests.parquet", columns=["site", "url", "type"])
    visits = pd.read_parquet(args.crawl / "tables" / "visits.parquet", columns=["site", "final_url"])
    found = label(requests, visits, lists)
    unknown = found.loc[
        [
            third and find(urlsplit(url).hostname or "", lists["trackers"]) is None
            for third, url in zip(found["third_party"], found["url"], strict=True)
        ]
    ]
    paths = unknown["url"].str.replace(r"^\w+://|\?.*", "", regex=True).str[:70]
    top = unknown.assign(path=paths).groupby("domain").agg(sites=("site", "nunique"), path=("path", "first"))
    for name, row in top.sort_values("sites", ascending=False).head(args.n).iterrows():
        print(f"{row['sites']:4} sites  {name:30} {row['path']}")


if __name__ == "__main__":
    main()
