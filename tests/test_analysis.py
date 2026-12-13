import pandas as pd

from tracked_anyway.analysis import clean, outcome, per_visit, state, usable

VISITS = pd.DataFrame(
    {
        "site": ["a.cz", "a.cz", "b.cz", "b.cz"],
        "choice": ["reject", "reject", "accept", "accept"],
        "phase": ["before", "after", "before", "after"],
        "status": [200, 403, None, 200],
        "error": [None, None, "Page.goto: net::ERR_NAME_NOT_RESOLVED", "Page.goto: Timeout 30000ms"],
        "final_url": ["https://a.cz/", "https://a.cz/", "chrome-error://chromewebdata/", "https://b.cz/"],
    }
)


def test_names_the_state_after_the_choice():
    rows = pd.DataFrame({"choice": ["reject", "reject", "accept", "accept"], "phase": VISITS["phase"]})
    assert state(rows).tolist() == ["before", "after reject", "before", "after accept"]
    assert state(pd.DataFrame({"choice": ["reject"], "phase": ["clicking"]})).tolist() == ["clicking"]


def test_tells_dead_and_blocked_visits():
    assert outcome(VISITS).tolist() == ["ok", "blocked", "dead", "ok"]  # a timed-out page may still have loaded
    failed = pd.DataFrame(
        {
            "status": [None, 502, 503],
            "error": ["Page.goto: Timeout 30000ms", None, None],
            "final_url": ["chrome-error://chromewebdata/", "https://a.cz/", "https://a.cz/"],
        }
    )
    assert outcome(failed).tolist() == ["dead", "dead", "blocked"]


def test_counts_rows_per_visit_with_zeros_in_the_order_of_visits():
    rows = pd.DataFrame(
        {
            "site": ["b.cz", "a.cz", "a.cz", "a.cz"],
            "choice": ["accept", "reject", "reject", "reject"],
            "phase": ["after", "before", "before", "clicking"],
        }
    )
    visits = VISITS.set_index(pd.Index([10, 11, 12, 13]))
    assert per_visit(rows, visits).to_dict() == {10: 2, 11: 0, 12: 0, 13: 1}


def test_keeps_branches_with_both_visits_ok():
    rows = [  # site, choice, result, status before, status after (None: no such visit)
        ("a.cz", "reject", "done", 200, 200),
        ("a.cz", "accept", "no dialog", 200, 200),
        ("b.cz", "reject", "done", 200, 403),  # blocked after the click
        ("b.cz", "accept", "done", 200, 200),
        ("c.cz", "reject", "done", 200, 200),  # c.cz has no accept branch, which doesn't matter
        ("d.cz", "reject", "done", 200, None),  # its after visit is missing
        ("d.cz", "accept", "done", None, None),  # it has no visits
    ]
    branches = pd.DataFrame([row[:3] for row in rows], columns=["site", "choice", "result"]).set_axis(range(7, 0, -1))
    visits = pd.DataFrame(
        [
            (s, c, phase, status)
            for s, c, _, *statuses in rows
            for phase, status in zip(("before", "after"), statuses)
            if status is not None
        ],
        columns=["site", "choice", "phase", "status"],
    ).assign(error=None, final_url="https://x.cz/")
    assert usable(branches, visits).to_dict() == {7: True, 6: True, 5: False, 4: True, 3: True, 2: False, 1: False}
    assert clean(branches, visits).tolist() == [True, False, False, True, True, False, False]
