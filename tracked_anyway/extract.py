"""Turns a crawl (raw/<site>/<choice>/… and crawl.jsonl) into Parquet tables in its tables/ folder,
one row per thing.

Every row has its site and choice ("reject" or "accept"), and most a phase ("before" the choice,
"clicking", "after" it) or a screen ("before", "step-<n>" while clicking, "after"; the same names as
the screenshots). Dialogs are numbered by order on their screen, best first; buttons and switches
refer to their dialog by that order. A click names its dialog by frame and index, as in the dialogs
table. Pages' HTML and text stay in the raw files: they are too big for tables.

taskset -c 8-15,24-31 python -m tracked_anyway.extract --crawl data/pilot
"""

import argparse
import csv
import json
import os
import zipfile
from collections import defaultdict
from compression import zstd
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from tracked_anyway.walkthrough import CHOICES, ROOT, finished

Rows = dict[str, list[dict[str, Any]]]


def phase(time: str, record: dict[str, Any]) -> str:
    """The phase a moment (an ISO time) falls in."""
    t = datetime.fromisoformat(time)
    if t < datetime.fromisoformat(record["before"]["end"]):
        return "before"
    return "clicking" if t < datetime.fromisoformat(record["after"]["start"]) else "after"


def visit_rows(key: dict[str, str], visit: dict[str, Any], rows: Rows) -> None:
    """One visit's own row, and its cookies, POST bodies and storage."""
    tcf = visit["consent"]["tcf"]
    fields = ("url", "final_url", "status", "error", "start", "end")
    rows["visits"].append(key | {f: visit.get(f) for f in fields} | {"tcf": json.dumps(tcf) if tcf else None})
    rows["cookies"] += [key | cookie for cookie in visit["cookies"]]
    rows["posts"] += [key | post for post in visit["posts"]]
    for frame in visit["frames"]:
        for kind in ("local", "session"):
            for name, value in frame.get(kind, {}).items():
                if isinstance(value, str):  # a site's stand-in for localStorage also lists its methods and length
                    rows["storage"].append(key | {"frame": frame["url"], "kind": kind, "key": name, "value": value})


def screen_rows(key: dict[str, str], consent: dict[str, Any], rows: Rows) -> None:
    """The dialogs found on one screen, with their buttons and switches."""
    for order, dialog in enumerate(consent["dialogs"]):
        own = {k: v for k, v in dialog.items() if k not in ("box", "buttons", "switches")}
        rows["dialogs"].append(key | {"order": order} | own | dialog["box"])
        for button in dialog["buttons"]:
            rows["buttons"].append(
                key | {"order": order} | {k: v for k, v in button.items() if k != "box"} | button["box"]
            )
        rows["switches"] += [key | {"order": order} | switch for switch in dialog.get("switches", [])]


def request_row(key: dict[str, str], entry: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """One request from the network log, with the names of the cookies it sent and set."""
    request, response = entry["request"], entry["response"]
    return key | {
        "phase": phase(entry["startedDateTime"], record),
        "time": entry["startedDateTime"],
        "method": request["method"],
        "url": request["url"],
        "status": response["status"],
        "type": entry.get("_resourceType"),
        "mime": response["content"].get("mimeType"),
        "server_ip": entry.get("serverIPAddress"),
        "cookies": [c["name"] for c in request["cookies"]],
        "set_cookies": [c["name"] for c in response["cookies"]],
    }


def branch_rows(site: str, choice: str, record: dict[str, Any], har: list[dict[str, Any]], rows: Rows) -> None:
    """Every row from one branch: its record and its network log."""
    key = {"site": site, "choice": choice}
    clicks = record["clicks"]
    steps = clicks["steps"]
    n = sum(bool(step["clicked"]) for step in steps)
    rows["branches"].append(key | {"result": clicks["result"], "clicks": n} | record["versions"])
    rows["clicks"] += [key | {"step": i, "url": s["url"]} | s["clicked"] for i, s in enumerate(steps) if s["clicked"]]

    for name in ("before", "after"):
        visit_rows(key | {"phase": name}, record[name], rows)
    screens = [("before", record["before"]["consent"]), ("after", record["after"]["consent"])]
    screens += [(f"step-{i}", step["consent"]) for i, step in enumerate(steps)]
    for screen, consent in screens:
        screen_rows(key | {"screen": screen}, consent, rows)

    calls = {"before": record["before"]["fingerprinting"], "clicking": clicks.get("fingerprinting", [])}
    for name, found in (calls | {"after": record["after"]["fingerprinting"]}).items():
        rows["fingerprinting"] += [key | {"phase": name} | call for call in found]
    rows["requests"] += [request_row(key, entry, record) for entry in har]


def site_tables(folder: Path) -> dict[str, pa.Table]:
    """The rows of one site's finished branches, as one Arrow table per kind of row."""
    rows: Rows = defaultdict(list)
    for choice in CHOICES:
        if finished(folder / choice):
            record = json.loads(zstd.decompress((folder / choice / "record.json.zst").read_bytes()))
            with zipfile.ZipFile(folder / choice / "network.har.zip") as har:
                entries = json.loads(har.read("har.har"))["log"]["entries"]
            branch_rows(folder.name, choice, record, entries, rows)
    return {name: pa.Table.from_pylist(found) for name, found in rows.items()}


def sites_table(folders: list[Path], sites_csv: Path, log: Path) -> pa.Table:
    """One row per site crawled: its ranks, its tries and their seconds, and whether both branches finished."""
    with sites_csv.open() as f:
        ranks = {row["domain"]: row for row in csv.DictReader(f)}
    tries = defaultdict(list)
    for line in log.read_text().splitlines() if log.exists() else []:
        entry = json.loads(line)
        tries[entry["site"]].append(entry)
    return pa.Table.from_pylist(
        [
            {
                "site": folder.name,
                "rank": int(ranks[folder.name]["rank"]) if folder.name in ranks else None,
                "tranco_rank": int(ranks[folder.name]["tranco_rank"]) if folder.name in ranks else None,
                "tries": len(tries[folder.name]),
                "seconds": sum(t["seconds"] for t in tries[folder.name]),
                "done": all(finished(folder / choice) for choice in CHOICES),
            }
            for folder in folders
        ]
    )


def extract(raw: Path, out: Path, sites_csv: Path, log: Path, workers: int | None = None) -> dict[str, int]:
    """Reads every site in raw, several at a time, and writes one Parquet file per table to out.
    Returns the number of rows of each table."""
    folders = sorted(p for p in raw.iterdir() if p.is_dir())
    parts: dict[str, list[pa.Table]] = defaultdict(list)
    with ProcessPoolExecutor(workers or len(os.sched_getaffinity(0))) as pool:
        for tables in pool.map(site_tables, folders, chunksize=4):
            for name, table in tables.items():
                parts[name].append(table)
    parts["sites"] = [sites_table(folders, sites_csv, log)]

    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, tables in sorted(parts.items()):
        table = pa.concat_tables(tables, promote_options="permissive")
        pq.write_table(table, out / f"{name}.parquet")
        counts[name] = table.num_rows
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crawl", type=Path, default=ROOT / "data", help="the crawl's folder (default data/)")
    args = ap.parse_args()
    counts = extract(args.crawl / "raw", args.crawl / "tables", ROOT / "data" / "sites.csv", args.crawl / "crawl.jsonl")
    for name, rows in counts.items():
        print(f"{name:15} {rows:>9,} rows")


if __name__ == "__main__":
    main()
