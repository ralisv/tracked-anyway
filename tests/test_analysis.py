import pandas as pd

from tracked_anyway.analysis import outcome, per_visit, state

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
