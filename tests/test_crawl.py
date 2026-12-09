import json
import sys
import time
from pathlib import Path

from tracked_anyway.crawl import crawl

# Stands in for walkthrough.py: ok.test finishes, flaky.test crashes on its first try, and slow.test
# starts a grandchild (like a browser) and hangs.
FAKE = """
import subprocess, sys, time
from pathlib import Path
url, folder = sys.argv[1], Path(sys.argv[3])
if "slow" in url:
    (folder / "grandchild").write_text(str(subprocess.Popen(["sleep", "60"]).pid))
    time.sleep(60)
if "flaky" in url and not (folder / "tried").exists():
    (folder / "tried").touch()
    sys.exit(1)
for choice in ("reject", "accept"):
    (folder / choice).mkdir()
    (folder / choice / "record.json.zst").touch()
"""


def alive(pid: int) -> bool:
    status = Path(f"/proc/{pid}/status")
    return status.exists() and "(zombie)" not in status.read_text()


def test_crawl_retries_crashes_kills_slow_sites_and_skips_done_ones(tmp_path):
    raw, log = tmp_path / "raw", tmp_path / "crawl.jsonl"
    for choice in ("reject", "accept"):
        (raw / "done.test" / choice).mkdir(parents=True)
        (raw / "done.test" / choice / "record.json.zst").touch()

    sites = ["ok.test", "flaky.test", "slow.test", "done.test"]
    crawl(sites, raw, log, workers=4, timeout=2, tries=2, command=[sys.executable, "-c", FAKE])

    tries = [json.loads(line) for line in log.read_text().splitlines()]
    assert sorted((t["site"], t["attempt"], t["done"]) for t in tries) == [
        ("flaky.test", 1, False),
        ("flaky.test", 2, True),
        ("ok.test", 1, True),
        ("slow.test", 1, False),
        ("slow.test", 2, False),
    ]
    assert {t["exit"] for t in tries if t["site"] == "slow.test"} == {-9}
    time.sleep(0.2)
    assert not alive(int((raw / "slow.test" / "grandchild").read_text()))
