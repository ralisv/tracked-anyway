"""Site list: the top .cz domains of a pinned Tranco list (https://tranco-list.eu)."""

import argparse
import csv
import urllib.request
from collections.abc import Iterable, Sequence
from pathlib import Path

TRANCO_ID = "648YX"
ROOT = Path(__file__).resolve().parent.parent


def download(url: str, path: Path) -> Path:
    """path, downloaded from url on first use: written, then renamed, so a crash never leaves half a file."""
    if not path.exists():
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(data)
        part.replace(path)
    return path


def download_tranco(list_id: str = TRANCO_ID) -> Path:
    """Path to the full list, downloaded into data/tranco/ on first use."""
    return download(f"https://tranco-list.eu/download/{list_id}/1000000", ROOT / "data" / "tranco" / f"{list_id}.csv")


def cz_sites(rows: Iterable[Sequence[str]], n: int | None = None) -> list[tuple[int, int, str]]:
    """Tranco (rank, domain) rows → the top n .cz domains (default all), each as
    (rank among .cz, Tranco rank, domain)."""
    cz = sorted((int(rank), domain) for rank, domain in rows if domain.endswith(".cz"))[:n]
    return [(i, rank, domain) for i, (rank, domain) in enumerate(cz, 1)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, help="keep only the top N .cz domains (default all)")
    ap.add_argument(
        "--out", type=Path, default=ROOT / "data" / "sites.csv", help="output file (default data/sites.csv)"
    )
    args = ap.parse_args()

    with download_tranco().open(newline="") as f:
        sites = cz_sites(csv.reader(f), args.n)
    with args.out.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["rank", "tranco_rank", "domain"])
        writer.writerows(sites)
    print(f"{len(sites)} .cz domains (Tranco ranks {sites[0][1]}-{sites[-1][1]}) → {args.out}")


if __name__ == "__main__":
    main()
