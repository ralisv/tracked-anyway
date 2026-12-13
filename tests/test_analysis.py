import pandas as pd

from tracked_anyway.analysis import (
    before_after,
    clean,
    confidence_interval,
    difference,
    no_dialog,
    outcome,
    paired,
    per_visit,
    share,
    state,
    usable,
)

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


def test_finds_both_branches_of_sites_without_a_dialog():
    rows = [  # site, choice, result, status after the click
        ("a.cz", "reject", "no dialog", 200),  # neither branch found one: a plain reload
        ("a.cz", "accept", "no dialog", 200),
        ("b.cz", "reject", "no dialog", 200),  # the accept branch found one
        ("b.cz", "accept", "done", 200),
        ("c.cz", "reject", "no dialog", 200),
        ("c.cz", "accept", "no dialog", 403),  # blocked after
        ("d.cz", "reject", "no dialog", 200),  # no accept branch
    ]
    branches = pd.DataFrame([row[:3] for row in rows], columns=["site", "choice", "result"])
    visits = pd.DataFrame(
        [
            (s, c, phase, status if phase == "after" else 200)
            for s, c, _, status in rows
            for phase in ("before", "after")
        ],
        columns=["site", "choice", "phase", "status"],
    ).assign(error=None, final_url="https://x.cz/")
    assert no_dialog(branches, visits).tolist() == [True, True, False, False, False, False, False]


def test_puts_each_branch_before_and_after_side_by_side():
    visits = pd.DataFrame(
        {
            "site": ["a.cz", "a.cz", "b.cz", "b.cz", "b.cz", "b.cz"],
            "choice": ["reject", "reject", "reject", "reject", "accept", "accept"],
            "phase": ["after", "before", "before", "after", "before", "after"],
            "used": [True, False, True, True, False, True],
        }
    )
    wide = before_after(visits, "used")
    assert wide.columns.tolist() == ["before", "after"] and wide.index.tolist() == ["a.cz", "b.cz", "b.cz"]
    assert wide.values.tolist() == [[False, True], [False, True], [True, True]]  # b.cz: accept, then reject


def test_keeps_one_visit_per_state_of_sites_with_both_branches():
    rows = [
        (site, choice, phase)
        for site, choices in [("a.cz", ["reject", "accept"]), ("b.cz", ["reject"]), ("c.cz", ["accept"])]
        for choice in choices
        for phase in ["before", "after"]
    ]
    visits = pd.DataFrame(rows, columns=["site", "choice", "phase"])
    assert paired(visits).values.tolist() == [
        ["a.cz", "reject", "before"],
        ["a.cz", "reject", "after"],
        ["a.cz", "accept", "after"],
    ]


def test_gives_confidence_intervals_for_a_share_and_a_difference():
    values = pd.Series([1, 0, 1, 1, 0, 1, 0, 1, 1, 1] * 20)
    low, high = confidence_interval(values)
    assert low < values.mean() < high and abs(high - low - 2 * 1.96 * (0.7 * 0.3 / 200) ** 0.5) < 0.01
    assert confidence_interval(values) == (low, high)  # the same seed, the same interval
    assert confidence_interval(pd.Series([1.0] * 50)) == (1.0, 1.0)
    low, high = confidence_interval(values, pd.Series([1, 0, 0, 0, 0] * 40))  # both drawn again: wider
    assert low < values.mean() - 0.2 < high and abs(high - low - 2 * 1.96 * (0.21 / 200 + 0.16 / 200) ** 0.5) < 0.01
    pairs = pd.Series([1, 1, 0, 0] * 50, index=[i // 2 for i in range(200)])  # 100 sites, two equal values each
    low, high = confidence_interval(pairs)
    assert abs(high - low - 2 * 1.96 * (0.25 / 100) ** 0.5) < 0.01  # as wide as for 100 values, not 200


def test_writes_a_share_with_its_base_and_interval():
    assert share(pd.Series([True, False, False, False] * 300)) == "300 of 1,200 (25.0%, CI 22.5%–27.5%)"


def test_writes_a_difference_in_points_with_its_interval():
    changes = pd.Series([1, 0, -1, 0] * 50)  # each branch: 1 if it started, -1 if it stopped
    assert difference(changes, pd.Series([0, 0, 0, 1] * 50)) == "-25.0 points (CI -37.5 to -13.5)"
