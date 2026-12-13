import pandas as pd
from matplotlib.collections import LineCollection
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from tracked_anyway.plots import bars, dots, intervals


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


def test_colors_a_series_bar_by_its_row():
    ax = bars(pd.Series({"a": 2, "b": 1}), "count", {"a": "#f47230", "b": "#00b894"}, ax=Figure().subplots())
    assert [to_hex(bar.get_facecolor()) for bar in ax.patches][::-1] == ["#f47230", "#00b894"]


def test_colors_an_interval_by_its_row():
    data = pd.DataFrame({"value": [2.0, 4.0], "low": [1.0, 3.5], "high": [3.5, 5.0]}, index=["x", "y"])
    ax = intervals(data, "points", colors={"x": "#f47230", "y": "#257de0"}, ax=Figure().subplots())
    dots = [line for line in ax.lines if line.get_marker() == "o"]
    assert [to_hex(dot.get_color()) for dot in dots] == ["#f47230", "#257de0"]


def test_draws_a_dot_per_column_with_the_first_row_on_top():
    data = pd.DataFrame({"before": [0.4, 0.2], "after": [0.5, None]}, index=["x", "y"])
    ax = dots(data, {"before": "#8a8a8a", "after": "#f47230"}, "share", ax=Figure().subplots())
    assert [label.get_text() for label in ax.get_yticklabels()] == ["x", "y"]
    assert ax.get_ylim()[0] > ax.get_ylim()[1]  # the y axis runs downwards
    legend = ax.get_legend()
    assert legend is not None and [text.get_text() for text in legend.get_texts()] == ["before", "after"]
    assert ax.xaxis.get_major_formatter()(0.5, 0) == "50%"


def test_draws_a_dot_on_its_interval_with_the_first_row_on_top_and_zero_in_view():
    data = pd.DataFrame({"value": [2.0, 4.0], "low": [1.0, 3.5], "high": [3.5, 5.0]}, index=["x", "y"])
    ax = intervals(data, "points", ax=Figure().subplots())
    assert [label.get_text() for label in ax.get_yticklabels()] == ["x", "y"]
    assert ax.get_ylim()[0] > ax.get_ylim()[1]  # the y axis runs downwards
    lines = [c for c in ax.collections if isinstance(c, LineCollection)]  # each row's interval
    assert [line.get_segments()[0][:, 0].tolist() for line in lines] == [[1.0, 3.5], [3.5, 5.0]]
    assert ax.get_xlim()[0] <= 0  # 0 is in view
