# tracked-anyway

Does "Reject all" work on Czech websites, and can you tell by looking at the site?

We visit several thousand `.cz` websites from the [Tranco](https://tranco-list.eu/) list of popular
sites. On each one we measure third-party tracker requests and identifier cookies three times:
before any choice in the cookie dialog, after "Reject all", and after "Accept all". Then we test
whether what a visitor can see (the site's type, its operator, the dialog's design) predicts how
much it tracks and whether it honors the rejection. Ablations check whether that still works
without obvious giveaways, such as tracking scripts embedded in the page.

## Setup

You need [Nix](https://nixos.org) with flakes. `nix develop` (or `direnv allow`) opens a shell with
Chromium, Playwright and the Python tools. Then run
`pytest`.

## Running

Walk through one site in real windows, to watch what happens:

```
python -m tracked_anyway.walkthrough https://www.idnes.cz/ --show
```

Crawl every site in `data/sites.csv`, 8 at a time:

```
python -m tracked_anyway.crawl
```

- Stop it at any time, and run the same command again to go on: sites already done are skipped.
- A site that crashes, or takes over 8 minutes, gets up to 3 tries.
- `--sample 100 --seed 1 --out data/pilot` crawls 100 random sites into another folder, e.g. for a
  pilot.
- `--workers` sets how many sites run at once. More than 8 can choke a home connection, and pages
  then time out.

Turn a crawl into tables:

```
make tables                    # the crawl in data/
make tables CRAWL=data/pilot   # another crawl
```

List the third-party domains neither tracker list knows, to extend `tracked_anyway/parties.json`:

```
python -m tracked_anyway.parties --crawl data/pilot
```

## Layout

- `tracked_anyway/`: the Python package with the logic.
- `tests/`: its tests.
- `data/`: everything downloaded or generated (not in git).
  - `data/sites.csv`: the sites to visit, the 4980 `.cz` domains in Tranco list
    [648YX](https://tranco-list.eu/list/648YX/1000000). Make it with `python -m tracked_anyway.sites`.
  - `data/raw/<site>/`: one folder per site, with its `crawl.log` and a folder per choice (`reject/`,
    `accept/`) holding the record (`record.json.zst`), the network log (`network.har.zip`) and the
    screenshots (`*.avif`).
  - `data/crawl.jsonl`: every try of every site, with how long it took and whether it finished.
  - `data/tables/`: the crawl as Parquet tables, one per kind of row (sites, visits, requests,
    cookies, dialogs, clicks, …).
  - `data/tds-978bafa.json`: DuckDuckGo's tracker list, downloaded on first use.

## Credits

Trackers and their owners come from DuckDuckGo's
[tracker blocklists](https://github.com/duckduckgo/tracker-blocklists) (CC BY-NC-SA 4.0), with our
own additions for Czech trackers in `tracked_anyway/parties.json`.
