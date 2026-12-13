"""Helpers for the analysis notebooks: how each visit went, its state, how many things it had, which
branches count, how to pair visits, and confidence intervals.

A visit is one load of a site, keyed by site, choice and phase ("before" or "after"), as in the
visits table. Each branch has two: before the choice and after it. A branch is usable if both its visits are ok,
and clean if the choice was also clicked. Sites with both branches usable and no dialog are the plain-reload control.
"""

import numpy as np
import pandas as pd

VISIT = ["site", "choice", "phase"]
STATES = ["before", "after reject", "after accept"]
BOT_STATUS = [401, 403, 429, 444, 468, 503]  # what bot checks answer with, e.g. Cloudflare's 403


def state(rows: pd.DataFrame) -> pd.Series:
    """Each row's state: "before" the choice, "clicking", "after reject" or "after accept"."""
    return pd.Series(rows["phase"]).where(rows["phase"] != "after", "after " + rows["choice"])


def outcome(visits: pd.DataFrame) -> pd.Series:
    """How each visit went: "dead" (the site never answered, the wait ended on Chrome's error page, or the
    server failed), "blocked" (a bot check answered, judged by the status alone; the HTML would tell for
    sure) or "ok"."""
    blocked = visits["status"].isin(BOT_STATUS)
    dead = (
        visits["error"].str.startswith("Page.goto: net::", na=False)
        | visits["final_url"].str.startswith("chrome-error:", na=False)
        | (visits["status"].ge(500) & ~blocked)
    )
    return pd.Series("ok", index=visits.index).mask(blocked, "blocked").mask(dead, "dead")


def per_visit(rows: pd.DataFrame, visits: pd.DataFrame) -> pd.Series:
    """For each visit, the number of rows that belong to it (0 if none), in the same order as visits.
    Rows from the clicking phase belong to no visit and aren't counted. To count distinct values, drop
    duplicate rows first."""
    keys = pd.MultiIndex.from_arrays([visits[key] for key in VISIT])
    return rows.value_counts(VISIT).reindex(keys, fill_value=0).set_axis(visits.index)


def usable(branches: pd.DataFrame, visits: pd.DataFrame) -> pd.Series:
    """Whether each branch can be measured, in the order of branches: both its visits are ok (see outcome).
    visits need what outcome needs."""
    ok_visits = (outcome(visits) == "ok").groupby([visits["site"], visits["choice"]]).sum().rename("ok visits")
    return pd.Series(branches.join(ok_visits, on=["site", "choice"])["ok visits"]).eq(2)


def clean(branches: pd.DataFrame, visits: pd.DataFrame) -> pd.Series:
    """Whether each branch is clean, in the order of branches: usable, and the choice was clicked (result
    "done")."""
    return usable(branches, visits) & (branches["result"] == "done")


def no_dialog(branches: pd.DataFrame, visits: pd.DataFrame) -> pd.Series:
    """Whether each branch is in the plain-reload control, in the order of branches: both of its site's
    branches are usable and found no dialog, so the second visit of each is a plain reload."""
    without = usable(branches, visits) & (branches["result"] == "no dialog")
    return without.groupby(branches["site"]).transform("sum") == 2


def before_after(visits: pd.DataFrame, column: str) -> pd.DataFrame:
    """One row per branch of visits, indexed by site, with column's value in the visit before the choice (column
    before) and in the one after it (column after)."""
    wide = visits.pivot(index=["site", "choice"], columns="phase", values=column)
    return wide.reset_index("choice", drop=True).reindex(columns=["before", "after"])


def paired(visits: pd.DataFrame) -> pd.DataFrame:
    """The visits of the sites with both branches in visits, one per state: the reject branch's first load stands
    for before, then the visits after reject and after accept."""
    both = visits.groupby("site")["choice"].transform("nunique") == 2
    return visits.loc[both & ((visits["choice"] == "reject") | (visits["phase"] == "after"))]


def confidence_interval(
    values: pd.Series, control: pd.Series | None = None, n: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """A 95% confidence interval (low, high) for the mean of values (e.g. whether each site used an ID after
    reject), or for that mean minus the mean of control (e.g. each site's change after a plain reload). By the
    bootstrap: each group's sites are drawn again with replacement, n times, from a fixed seed; the interval
    holds the middle 95% of the results. Values with the same index label are one site's and are drawn
    together, so index them by site if a site can have more than one (e.g. both its branches)."""
    rng = np.random.default_rng(seed)

    def resampled_means(sample: pd.Series) -> np.ndarray:
        sites = sample.groupby(level=0, sort=False).agg(["sum", "size"]).to_numpy(dtype=float)
        drawn = sites[rng.integers(len(sites), size=(n, len(sites)))]
        return drawn[..., 0].sum(axis=1) / drawn[..., 1].sum(axis=1)

    results = resampled_means(values) - (0 if control is None else resampled_means(control))
    low, high = np.percentile(results, [2.5, 97.5])
    return float(low), float(high)


def share(values: pd.Series) -> str:
    """The share of true values as "k of n (p%, CI low–high%)", with the CI of confidence_interval."""
    low, high = confidence_interval(values)
    return f"{values.sum():,} of {len(values):,} ({values.mean():.1%}, CI {low:.1%}–{high:.1%})"


def difference(values: pd.Series, control: pd.Series) -> str:
    """The mean of values minus that of control in percentage points, with the CI of confidence_interval, as
    "+1.6 points (CI +0.1 to +3.0)"."""
    low, high = confidence_interval(values, control)
    return f"{100 * (values.mean() - control.mean()):+.1f} points (CI {100 * low:+.1f} to {100 * high:+.1f})"
