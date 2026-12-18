# ABOUTME: Tests for common/visualizations.py, the Matplotlib plots that sibling repositories use.
# ABOUTME: Reads lines, bars, labels and limits back from the figure instead of comparing pictures.

import matplotlib

matplotlib.use("Agg")

import matplotlib.figure
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from assetutilities.common.visualizations import Visualization
from matplotlib.colors import to_hex


@pytest.fixture(autouse=True)
def small_figures(monkeypatch):
    """Save at a low resolution and leave no figure open."""
    real_save = matplotlib.figure.Figure.savefig

    def save(self, name, **options):
        return real_save(self, name, **{**options, "dpi": 20})

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", save)
    plt.close("all")
    yield
    plt.close("all")


@pytest.fixture
def df():
    return pd.DataFrame(
        {"x": [1.0, 2.0, 4.0], "x2": [2, 3, 5], "a": [10.0, 20, 40], "b": [1.0, 2, 3]}
    )


def _settings(**changes):
    return {
        "x": ["x"],
        "y": ["a"],
        "label": ["A"],
        "title": "Title",
        "xlabel": "X",
        "ylabel": "Y",
        "grid": False,
        **changes,
    }


def _drawn(df, **changes):
    viz = Visualization()
    viz.from_df_columns(df, _settings(**changes))
    viz.add_title_and_axis_labels()
    return viz, plt.gcf()


def _subplots(df, rows, cols, **changes):
    viz = Visualization()
    viz.multiple_plots({"nrows": rows, "ncols": cols, "suptitle": "All"})
    for index in range(rows * cols):
        viz.autoselect_current_subplot(index)
        viz.plot_subplot(df, _settings(title=f"plot {index}", **changes))
        viz.add_title_and_axis_labels()
    return viz


def _points(line):
    return [tuple(map(float, point)) for point in line.get_xydata()]


@pytest.mark.parametrize("kind", [{}, {"plt_kind": "line"}])
def test_title_and_labels_go_on_the_axes_with_the_data(df, kind):
    # Two empty axes used to be added on top, which hid the curve.
    _, figure = _drawn(df, suptitle="All", **kind)
    (ax,) = figure.axes
    assert _points(ax.lines[0]) == [(1, 10), (2, 20), (4, 40)]
    assert (ax.get_title(), ax.get_xlabel(), ax.get_ylabel()) == ("Title", "X", "Y")
    assert figure.get_suptitle() == "All"


def test_several_y_columns_or_x_columns_give_one_line_each(df):
    Visualization().from_df_columns(df, _settings(y=["a", "b"], label=["A", "B"]))
    assert [line.get_label() for line in plt.gca().lines] == ["A", "B"]
    plt.close("all")
    for kind in ({}, {"plt_kind": "line"}):
        Visualization().from_df_columns(
            df, _settings(x=["x", "x2"], label=["P", "Q"], **kind)
        )
        assert _points(plt.gca().lines[1]) == [(2, 10), (3, 20), (5, 40)]
        plt.close("all")
    Visualization().from_df_columns(
        df, _settings(x=["x", "x2"], label=["P", "Q"], plt_kind="bar")
    )
    assert len(plt.gca().containers) == 2


def test_empty_frames_are_skipped_and_labels_follow_the_frame(df):
    viz = Visualization()
    settings = _settings(array_label=[["first"], ["empty"], ["third"]])
    viz.from_df_array([df, df.iloc[:0], df], settings)
    assert [line.get_label() for line in plt.gca().lines] == ["first", "third"]


def test_settings_given_at_creation_are_used_when_none_are_passed(df):
    viz = Visualization(_settings(size="A4", orientation="portrait"))
    viz.from_df_columns(df)
    viz.add_title_and_axis_labels()
    assert plt.gca().get_title() == "Title"


@pytest.mark.parametrize(
    ("size", "orientation", "inches"),
    [
        ("A4", "landscape", (11.69, 8.27)),
        ("A4", "portrait", (8.27, 11.69)),
        ("A3", "landscape", (16.53, 11.69)),
        ("A3", "portrait", (11.69, 16.53)),
        ("half_letter", "landscape", (8.5, 5.5)),
        ("half_letter", "portrait", (5.5, 8.5)),
    ],
)
def test_paper_sizes(size, orientation, inches):
    viz = Visualization({"size": size, "orientation": orientation})
    assert tuple(viz.fig.get_size_inches()) == pytest.approx(inches)


@pytest.mark.parametrize("count", [1, 2, 4])
def test_grouped_bars_do_not_overlap_and_ticks_are_centred(df, count):
    columns = [f"c{i}" for i in range(count)]
    data = pd.DataFrame({"x": ["p", "q"], **{c: [1.0, 2.0] for c in columns}})
    Visualization().from_df_columns(
        data, _settings(y=columns, label=columns, plt_kind="bar")
    )
    ax = plt.gca()
    edges = sorted((b.get_x(), b.get_x() + b.get_width()) for b in ax.patches)
    assert len(edges) == 2 * count
    assert all(left[1] <= right[0] + 1e-9 for left, right in zip(edges, edges[1:]))
    if count > 1:
        first_group = [b[0].get_x() + b[0].get_width() / 2 for b in ax.containers]
        assert ax.get_xticks()[0] == pytest.approx(np.mean(first_group))
        assert [t.get_text() for t in ax.get_xticklabels()] == ["p", "q"]


def test_scatter_points_are_annotated(df):
    df["name"] = ["one", "two", "three"]
    for column, expected in (("name", "one"), (None, "(1.0, 10.0)")):
        Visualization().from_df_columns(
            df, _settings(plt_kind="scatter", annotate={"column": column})
        )
        assert plt.gca().texts[0].get_text() == expected
        assert len(plt.gca().collections[0].get_offsets()) == 3
        plt.close("all")


def test_polar_plots(df):
    Visualization().from_df_columns(df, _settings(plt_kind="polar"))
    (ax,) = plt.gcf().axes
    assert ax.name == "polar"
    viz = Visualization()
    viz.from_df_columns(df, _settings(plt_kind="polar_scatter"))
    assert list(viz.plot_object.data[0].r) == [10, 20, 40]


def test_limits_scales_and_inverted_axes(df):
    _drawn(
        df,
        xlim=[1, 5],
        ylim=[1, 100],
        xscale={"log": False},
        yscale={"log": True},
        invert_xaxis=True,
    )
    ax = plt.gca()
    assert ax.get_xlim() == (5, 1)
    assert ax.get_ylim() == (1, 100)
    assert (ax.get_xscale(), ax.get_yscale()) == ("linear", "log")
    plt.close("all")
    _drawn(df, xlim=None, ylim=None, xscale={"log": True}, invert_yaxis=True)
    assert plt.gca().get_xscale() == "log"
    assert plt.gca().yaxis_inverted()


def test_tick_spacing_follows_the_resolution(df):
    viz, figure = _drawn(df, xlim=[0, 4], ylim=[0, 40], xres=2, yres=20)
    viz.resolution_adjust(figure.axes[0])
    assert list(figure.axes[0].get_xticks()) == [0, 2, 4]
    assert list(figure.axes[0].get_yticks()) == [0, 20, 40]


@pytest.mark.parametrize(
    ("factor", "exponents"), [(1e-6, True), (1.0, False), (-1.0, False), (-1e-6, True)]
)
def test_only_tiny_values_get_exponent_labels(df, factor, exponents):
    df["a"] *= factor
    _, figure = _drawn(df)
    figure.canvas.draw()
    labels = [tick.get_text() for tick in figure.axes[0].get_yticklabels()]
    assert any("e-0" in label for label in labels) is exponents


def test_both_minor_grids_can_be_shown(df):
    flags = {"x": {"flag": True}, "y": {"flag": True}}
    _, figure = _drawn(df, grid=True, grid_minor=flags)
    ax = figure.axes[0]
    figure.canvas.draw()
    for axis in (ax.xaxis, ax.yaxis):
        assert axis.get_gridlines()[0].get_visible()
        assert axis.get_minor_ticks()[0].gridline.get_visible()


@pytest.mark.parametrize(
    ("location", "drawn"),
    [(None, True), ("best", True), ("lower center", True), ("somewhere", False)],
)
def test_legend(df, location, drawn):
    viz, figure = _drawn(df, legend=True)
    if location:
        viz.plt_settings["legend_location"] = location
    viz.add_legend()
    legend = figure.axes[0].get_legend()
    assert (legend is not None) is drawn
    if drawn:
        assert [text.get_text() for text in legend.get_texts()] == ["A"]


def test_text_fields(df):
    fields = [
        {"x": 1, "y": 10, "text": "red", "color": "r"},
        {"x": 2, "y": 20, "text": "plain", "color": None},
    ]
    viz, figure = _drawn(df, text_fields=fields)
    viz.add_text_fields()
    texts = figure.axes[0].texts
    assert [(t.get_text(), to_hex(t.get_color())) for t in texts] == [
        ("red", "#ff0000"),
        ("plain", "#000000"),
    ]


@pytest.mark.parametrize("name", ["axhline", "ayhline"])
def test_reference_line_is_drawn_at_its_value(df, name):
    viz, figure = _drawn(df, **{name: 25})
    viz.add_reference_lines_and_spans()
    assert list(figure.axes[0].lines[-1].get_ydata()) == [25, 25]


@pytest.mark.parametrize("datatype", ["number", "datetime"])
def test_span_is_drawn_behind_the_data_with_a_legend(df, datatype):
    limits = [1.0, 2.0]
    if datatype == "datetime":
        df["x"] = pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-04"])
        limits = [df["x"][0], df["x"][1]]
    span = {
        "facecolor": "g",
        "alpha": 0.5,
        "label": "span",
        "x_datatype": datatype,
        "x": limits,
    }
    viz, figure = _drawn(df, axvspan=span)
    viz.add_reference_lines_and_spans()
    (ax,) = figure.axes
    assert ax.patches[0].get_width() == pytest.approx(1)
    assert "span" in [text.get_text() for text in ax.get_legend().get_texts()]


@pytest.mark.parametrize("axis", ["xdate", "ydate"])
def test_automatic_date_format(df, monkeypatch, axis):
    called = []
    figure = matplotlib.figure.Figure
    monkeypatch.setattr(
        figure, "autofmt_ydate", lambda self: called.append("ydate"), raising=False
    )
    monkeypatch.setattr(figure, "autofmt_xdate", lambda self: called.append("xdate"))
    _drawn(df, autofmt={"xdate": axis == "xdate", "ydate": axis == "ydate"})
    assert called == [axis]


@pytest.mark.parametrize(("rows", "cols"), [(1, 1), (2, 1), (1, 3), (2, 2)])
def test_each_subplot_gets_its_own_data(df, rows, cols):
    # With one row, every plot used to go to the first position.
    viz = _subplots(df, rows, cols, plt_kind="line", ayhline=15)
    viz.add_reference_lines_and_spans()
    axes = viz.fig.axes
    assert [ax.get_title() for ax in axes] == [f"plot {i}" for i in range(rows * cols)]
    assert all(_points(ax.lines[0]) == [(1, 10), (2, 20), (4, 40)] for ax in axes)
    # Only the selected subplot gets the reference line.
    assert [len(ax.lines) for ax in axes] == [1] * (rows * cols - 1) + [2]


def test_subplots_use_their_own_style_scale_and_decoration(df, tmp_path):
    flags = {"x": {"flag": False}, "y": {"flag": True}}
    viz = _subplots(
        df,
        2,
        1,
        plt_kind="line",
        linewidth=3,
        linestyle="--",
        color="r",
        marker={"type": "o", "size": 5, "edge_color": "b"},
        ylim=[1, 50],
        xlim=[1, 4],
        yscale={"log": True},
        grid=True,
        grid_minor=flags,
        legend=True,
        legend_location="lower center",
        text_fields=[{"x": 1, "y": 2, "text": "note"}],
        autofmt={"xdate": True, "ydate": False},
    )
    viz.add_legend()
    viz.add_text_fields()
    first, second = viz.fig.axes
    for ax in (first, second):
        line = ax.lines[0]
        assert (line.get_linewidth(), line.get_linestyle()) == (3, "--")
        assert (line.get_marker(), line.get_markersize()) == ("o", 5)
        assert line.get_color() == line.get_markerfacecolor() == "r"
        assert (ax.get_ylim(), ax.get_yscale()) == ((1, 50), "log")
    assert first.get_legend() is None
    assert second.get_legend() is not None
    assert second.texts[0].get_text() == "note"
    viz.cfg_mult["file_name"] = str(tmp_path / "all.png")
    viz.save_and_close()
    assert (tmp_path / "all.png").stat().st_size > 0


def test_grouped_bars_in_a_subplot(df):
    viz = _subplots(df, 1, 2, plt_kind="bar", y=["a", "b"], label=["A", "B"])
    assert [len(ax.containers) for ax in viz.fig.axes] == [2, 2]


def test_number_of_subplots_follows_the_sets():
    viz = Visualization()
    viz.multiple_plots({"sets": ["p", "q", "r"], "suptitle": "All"})
    assert len(viz.fig.axes) == 3


def test_save_and_close_falls_back_to_a_lower_resolution(df, monkeypatch):
    viz, _ = _drawn(df, file_name="plot.png")
    tried = []

    def savefig(name, dpi):
        tried.append((name, dpi))
        if dpi == 800:
            raise MemoryError("too large")

    monkeypatch.setattr(plt, "savefig", savefig)
    viz.save_and_close()
    assert tried == [("plot.png", 800), ("plot.png", 100)]
    assert plt.get_fignums() == []


@pytest.mark.parametrize(
    "marker", [None, {"type": "o", "size": 4, "edge_color": "g"}]
)
def test_frame_plot_is_saved(tmp_path, marker):
    frame = pd.DataFrame({"a": [1, 2], "b": [2, 3]})
    target = tmp_path / "frame.png"
    Visualization().from_df_get_plot(
        frame,
        {
            "marker": marker,
            "plt_kind": "line" if marker else "bar",
            "ylim": [0, 5],
            "file_name": str(target),
        },
    )
    assert target.stat().st_size > 0


def test_time_line_shows_every_event(tmp_path):
    events = pd.DataFrame(
        {"event": ["start", "stop"]}, index=pd.to_datetime(["2020-01-01", "2020-01-05"])
    )
    ax = Visualization().generate_time_line(
        events,
        {
            "size": {"length": 4, "height": 3},
            "title": "Events",
            "day_interval": 1,
            "xaxis_format": "%d %b",
            "file_name": str(tmp_path / "time.png"),
        },
    )
    assert [text.get_text() for text in ax.texts] == ["start", "stop"]
    # Labels alternate below and above the line.
    assert [text.get_position()[1] for text in ax.texts] == [-5, 5]
    assert (tmp_path / "time.png").is_file()


def test_colour_lists():
    viz = Visualization()
    assert viz.color_lists(5)[0] == "#75968f"
    many = viz.color_lists(15)
    assert many[0] == "#1f77b4"
    assert len(set(many)) == 20


def test_range_graph_plots_every_file(tmp_path, monkeypatch):
    lines = []
    real_save = plt.savefig

    def save(name, **options):
        lines.append([line.get_label() for line in plt.gca().lines])
        real_save(name, **options)

    monkeypatch.setattr(plt, "savefig", save)
    graph = {
        "Title": "Tension",
        "Variable": "T",
        "xlabel": "s",
        "ylabel": "kN",
        "FileName": "tension.png",
        "axhline": 5,
    }
    cfg = {
        "RangeGraph": [graph, {**graph, "ylim": [0, 9], "FileName": "limited.png"}],
        "PlotSettings": {"SupTitle": "Run"},
        "Files": {"data": [{"Label": "one"}, {"Label": "two"}, {"Label": "three"}]},
        "Analysis": {"result_folder": f"{tmp_path}/", "file_name": "run"},
    }
    data = [[{"X": [0, 1], "T": [i, i + 1]}] * 2 for i in range(3)]
    Visualization().orcaflex_range_plot(data, cfg)
    assert [labels[:3] for labels in lines] == [["one", "two", "three"]] * 2
    assert {p.name for p in tmp_path.iterdir()} == {
        "run_tension.png",
        "run_limited.png",
    }


@pytest.mark.parametrize("compare", [False, True])
def test_fatigue_plots_save_one_picture_per_range(tmp_path, compare):
    frame = pd.DataFrame(
        {"S-N Curve": ["D", "D", "F"], "t": [10, 20, 10], "life": [1e2, 1e3, 1e4]}
    )
    data = {
        "PltSupTitle": "Life",
        "PltTitle": "t",
        "PltXLabel": "mm",
        "PltYLabel": "years",
        "PltColumns": ["t", "life"],
        "Label": ["D curve", "F curve"],
        "Axhline": 25,
        "TextFields": [{"x": 10, "y": 100, "Text": "limit"}],
        "XLimRanges": [[0, 30], [5, 15]],
        "YLimRanges": [[1, 1e5], [10, 1e4]],
        "FileName": str(tmp_path / "life"),
        "LineStyles": ["-", "--"],
        "Colors": ["r", "b"],
    }
    if compare:
        sets = {"FatigueLifeReadingSets": [{"Label": ["D", "F"]}] * 2}
        Visualization().plotCustomFatigueComparison([frame, frame], data, sets)
    else:
        Visualization().plotCustomFatigue(frame, data)
    assert {p.name for p in tmp_path.iterdir()} == {"life_0.png", "life_1.png"}
