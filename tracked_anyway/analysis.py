"""Helpers for the analysis notebooks: how each visit went, its state, how many things it had, and which
branches count.

A visit is one load of a site, keyed by site, choice and phase ("before" or "after"), as in the
visits table. Each branch has two: before the choice and after it. A branch is usable if both its visits are ok,
and clean if the choice was also clicked.
"""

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
