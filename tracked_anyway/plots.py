"""Charts for the notebooks, in one quiet style: bars, dots or intervals with the first row on top, a light grid, and
fixed colors for the states and choices. The colors keep one meaning in every chart and stay apart for color-blind
readers: gray is a first load (before), orange reject, green accept, blue a plain reload; INK is for charts about
anything else."""

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.ticker import PercentFormatter

BLUE, GRAY, INK = "#257de0", "#c2c2c2", "#33415c"  # BLUE: the plain reload; GRAY: lines and axes
STATE_COLORS = {"before": "#6b6b6b", "after reject": "#f47230", "after accept": "#00b894"}
CHOICE_COLORS = {"reject": "#f47230", "accept": "#00b894"}
STYLE = {
    "figure.dpi": 110,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": GRAY,
    "axes.grid": True,
    "axes.axisbelow": True,
    "axes.titlesize": "medium",
    "axes.titlelocation": "left",
    "axes.labelcolor": "#666666",
    "grid.color": "#e7e7e7",
    "xtick.color": "#666666",
    "ytick.color": "#666666",
    "legend.frameon": False,
}


def bars(
    data: pd.Series | pd.DataFrame,
    label: str,
    colors: str | dict[str, str] = INK,
    title: str = "",
    percent: bool = False,
    vertical: bool = False,
    stacked: bool = False,
    ax: Axes | None = None,
) -> Axes:
    """A bar per row of data, horizontal with the first row on top, unless vertical. A DataFrame gets a bar
    per column in each row, or one stacked bar, colored by colors[column] and named in a legend in column
    order; a Series's bars are colored by colors[row] if colors is a dict. label names the axis of the values;
    percent shows them as percentages."""
    frame = data.to_frame() if isinstance(data, pd.Series) else data
    if not vertical:  # pandas draws the first row, and the first column of a group, at the bottom
        frame = frame.iloc[::-1] if stacked else frame.iloc[::-1, ::-1]
    by_row = isinstance(data, pd.Series) and isinstance(colors, dict)
    color = INK if by_row else [colors[column] for column in frame.columns] if isinstance(colors, dict) else colors
    if ax is None:
        per_row = 0.3 + 0.12 * (len(frame.columns) - 1) * (not stacked)
        ax = plt.subplots(figsize=(7, 3.5 if vertical else max(2, 1 + per_row * len(frame))))[1]
    draw = frame.plot.bar if vertical else frame.plot.barh
    draw(ax=ax, width=0.8, color=color, stacked=stacked, edgecolor="white", linewidth=1, legend=False, rot=0)
    if by_row:
        for bar, row in zip(ax.containers[0], frame.index, strict=True):
            bar.set_facecolor(colors[row])
    ax.set(title=title, xlabel="" if vertical else label, ylabel=label if vertical else "")
    ax.grid(axis="x" if vertical else "y", visible=False)
    if percent:
        (ax.yaxis if vertical else ax.xaxis).set_major_formatter(PercentFormatter(1, decimals=0))
    if len(frame.columns) > 1:
        handles, names = ax.get_legend_handles_labels()
        flip = not vertical and not stacked
        legend = (handles[::-1], names[::-1]) if flip else (handles, names)
        ax.legend(*legend, loc="upper left", bbox_to_anchor=(1, 1))  # beside the plot, never over a bar
    return ax


def dots(frame: pd.DataFrame, colors: dict[str, str], label: str, title: str = "", ax: Axes | None = None) -> Axes:
    """A row of dots per row of frame, the first on top: a dot per column, colored by colors[column] and named in
    a legend, on a light line from the smallest value to the largest. The values are shares, shown from 0 to
    100%; a missing value gets no dot. label names the axis of the values."""
    if ax is None:
        ax = plt.subplots(figsize=(7, 1 + 0.32 * len(frame)))[1]
    rows = range(len(frame))
    ax.hlines(rows, frame.min(axis=1), frame.max(axis=1), color=GRAY, zorder=1)
    for column in frame.columns:
        ax.scatter(frame[column], rows, color=colors[column], label=column, zorder=2)
    ax.set(yticks=rows, yticklabels=frame.index, xlim=(0, 1), ylim=(len(frame) - 0.5, -0.5), xlabel=label, title=title)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper left", bbox_to_anchor=(1, 1))  # beside the plot, never over a dot
    return ax


def intervals(
    frame: pd.DataFrame, label: str, title: str = "", colors: str | dict[str, str] = INK, ax: Axes | None = None
) -> Axes:
    """A dot per row of frame at its value, on a line from its low to its high (such as a confidence interval),
    the first row on top, beside a line at 0. frame has the columns value, low and high; label names their axis.
    A row is colored by colors[row] if colors is a dict."""
    if ax is None:
        ax = plt.subplots(figsize=(7, 1 + 0.32 * len(frame)))[1]
    rows = range(len(frame))
    for row, (name, value, low, high) in zip(rows, frame[["value", "low", "high"]].itertuples(), strict=True):
        color = colors[name] if isinstance(colors, dict) else colors
        ax.errorbar(value, row, xerr=[[value - low], [high - value]], fmt="o", color=color, capsize=3)
    ax.axvline(0, color=GRAY, zorder=1)
    ax.set(yticks=rows, yticklabels=frame.index, ylim=(len(frame) - 0.5, -0.5), xlabel=label, title=title)
    ax.grid(axis="y", visible=False)
    return ax
