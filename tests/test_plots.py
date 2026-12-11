import pandas as pd
from matplotlib.figure import Figure

from tracked_anyway.plots import bars


def test_draws_the_first_row_on_top():
    ax = bars(pd.Series({"a": 3, "b": 2, "c": 1}), "count", ax=Figure().subplots())
    assert [label.get_text() for label in ax.get_yticklabels()][::-1] == ["a", "b", "c"]


def test_groups_a_bar_per_column_named_in_column_order():
    data = pd.DataFrame({"reject": [0.5, 0.2], "accept": [0.3, 0.1]}, index=["x", "y"])
    ax = bars(data, "share", {"reject": "#f47230", "accept": "#00b894"}, percent=True, ax=Figure().subplots())
    assert len(ax.patches) == 4
    legend = ax.get_legend()
    assert legend is not None and [text.get_text() for text in legend.get_texts()] == ["reject", "accept"]
    assert ax.xaxis.get_major_formatter()(0.5, 0) == "50%"
