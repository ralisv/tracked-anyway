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

## Layout

- `tracked_anyway/`: the Python package with the logic.
- `tests/`: its tests.
- `data/`: everything downloaded or generated (not in git).
  - `data/sites.csv`: the sites to visit, the 4980 `.cz` domains in Tranco list
    [648YX](https://tranco-list.eu/list/648YX/1000000). Make it with `python -m tracked_anyway.sites`.
