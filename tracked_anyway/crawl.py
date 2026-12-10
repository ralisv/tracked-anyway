"""Walks through the sites in data/sites.csv, several at a time. Each site runs walkthrough.py in a child
process, which is killed with its browsers if it takes too long, and tried again if it crashed. Sites
done before are skipped, so a stopped crawl picks up where it left off. Every try is logged to
data/crawl.jsonl, and each site's own output goes to its crawl.log. Sites go in a random order (set by
--seed), so that the heavy top-ranked ones don't all run at once.

taskset -c 8-15,24-31 python -m tracked_anyway.crawl --sample 100
"""

import argparse
import csv
import json
import os
import random
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import UTC, datetime
from itertools import count, repeat
from pathlib import Path

from tracked_anyway.walkthrough import CHOICES, ROOT, finished

WALKTHROUGH = [sys.executable, "-m", "tracked_anyway.walkthrough"]


def done(folder: Path) -> bool:
    return all(finished(folder / choice) for choice in CHOICES)


def start(command: list[str], site: str, folder: Path) -> subprocess.Popen:
    """Runs command for site in a child process, in a process group of its own, so that kill() stops
    it with its browsers. Its output goes to the site's crawl.log."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "crawl.log").open("a") as log:
        args = [*command, f"https://{site}/", "--folder", str(folder)]
        return subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)


def kill(child: subprocess.Popen) -> None:
    """Kills child and everything it started, e.g. browsers that a crashed walkthrough left behind."""
    with suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def crawl(
    sites: list[str], raw: Path, log: Path, workers: int = 8, timeout: float = 480, tries: int = 3, command=WALKTHROUGH
) -> None:
    """Walks through up to workers sites at a time, each into raw/<site>, skipping sites done before.
    Sites that crash, or are killed after timeout seconds (exit -9), get another round, up to tries
    rounds. Logs every try to log."""
    running: set[subprocess.Popen] = set()

    def one_try(site: str, attempt: int) -> bool:
        """Runs site, kills it once it ends or runs out of time, logs it, and says whether it is done."""
        began = time.monotonic()
        child = start(command, site, raw / site)
        running.add(child)
        with suppress(subprocess.TimeoutExpired):
            child.wait(timeout)
        kill(child)
        running.discard(child)

        ok, seconds = done(raw / site), round(time.monotonic() - began)
        entry = {"site": site, "attempt": attempt, "end": datetime.now(UTC).isoformat(), "seconds": seconds}
        with log.open("a") as f:
            f.write(json.dumps(entry | {"exit": child.returncode, "done": ok}) + "\n")
        n = next(counter)
        minutes = round((time.monotonic() - round_began) / n * (len(todo) - n) / 60)
        left = f"about {minutes // 60} h {minutes % 60} min left"
        print(f"[{left}] {site}: {'done' if ok else 'failed'}, try {attempt}, {seconds} s", flush=True)
        return ok

    todo = [site for site in sites if not done(raw / site)]
    with ThreadPoolExecutor(workers) as pool:
        try:
            for attempt in range(1, tries + 1):
                counter, round_began = count(1), time.monotonic()
                results = list(pool.map(one_try, todo, repeat(attempt)))
                todo = [site for site, ok in zip(todo, results, strict=True) if not ok]
        except BaseException:  # Ctrl+C or SIGTERM: start no more sites, kill the running ones
            pool.shutdown(wait=False, cancel_futures=True)
            for child in list(running):
                kill(child)
            raise


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", type=int, help="only this many sites, picked at random (the same ones each time)")
    ap.add_argument("--seed", type=int, default=0, help="which random order and sample (default 0)")
    ap.add_argument("--out", type=Path, default=ROOT / "data", help="folder for raw/ and crawl.jsonl (default data/)")
    ap.add_argument("--workers", type=int, default=8, help="sites at a time (default 8)")
    ap.add_argument("--timeout", type=float, default=480, help="seconds before a site is killed (default 480)")
    ap.add_argument("--tries", type=int, default=3, help="tries for a site that crashes or is killed (default 3)")
    args = ap.parse_args()
    with (ROOT / "data" / "sites.csv").open() as f:
        sites = [row["domain"] for row in csv.DictReader(f)]
    sites = random.Random(args.seed).sample(sites, args.sample or len(sites))

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # so that crawl kills the children
    crawl(sites, args.out / "raw", args.out / "crawl.jsonl", args.workers, args.timeout, args.tries)


if __name__ == "__main__":
    main()
