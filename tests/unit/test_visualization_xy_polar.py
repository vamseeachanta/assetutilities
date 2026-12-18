# ABOUTME: Tests for the XY and polar plots behind the engine's visualization workflow.
# ABOUTME: Compares the drawn curves, labels, styles and date steps with values worked out by hand.

import math

import matplotlib

matplotlib.use("Agg")

import matplotlib.figure
import matplotlib.pyplot as plt
import pandas as pd
import pytest
from assetutilities.common.update_deep import AttributeDict
from assetutilities.common.visualization.visualization_common import VisualizationCommon
from assetutilities.common.visualization.visualization_polar import VisualizationPolar
from assetutilities.common.visualization.visualization_xy import (
    PLOTLY_SYMBOLS,
    VisualizationXY,
)
from PIL import Image

DAY = 24 * 60 * 60 * 1000


@pytest.fixture(autouse=True)
def small_figures(monkeypatch):
    real_save = matplotlib.figure.Figure.savefig
    monkeypatch.setattr(
        matplotlib.figure.Figure,
        "savefig",
        lambda self, name, **options: real_save(self, name, **{**options, "dpi": 20}),
    )
    plt.close("all")
    yield
    plt.close("all")


def _attributes(value):
    if isinstance(value, dict):
        return AttributeDict({key: _attributes(item) for key, item in value.items()})
    return value


@pytest.fixture
def make_cfg(tmp_path):
    (tmp_path / "Plot").mkdir()

    def make(kind, groups, engine="matplotlib", source="input", **settings):
        return _attributes(
            {
                "data": {"type": source, "groups": groups},
                "settings": {
                    "type": kind,
                    "plt_engine": engine,
                    "legend": {"label": [], "flag": True},
                    "file_name": "plot",
                    "plt_save_extensions": [".html" if engine == "plotly" else ".png"],
                    "title": "Title",
                    "xlabel": "X",
                    "ylabel": "Y",
                    **settings,
                },
                "Analysis": {
                    "result_folder": str(tmp_path),
                    "analysis_root_folder": str(tmp_path),
                    "file_name": "run",
                },
            }
        )

    return make


def _xy_group(curves, label="L", x=(1, 2)):
    return {"x": [list(x)], "y": [[i, i + 1] for i in range(curves)], "label": label}


def _polar_group(curves, label="P"):
    return {"theta": [[0, 90]], "r": [[i, i + 1] for i in range(curves)], "label": label}


def _xy(cfg):
    viz = VisualizationXY()
    df, cfg = viz.get_data_df_and_plot_properties(cfg)
    if cfg["settings"]["plt_engine"] == "plotly":
        return viz.get_xy_plot_plotly(df, cfg["settings"], cfg)
    return viz.get_xy_plot_matplotlib(df, cfg["settings"], cfg, None)["ax"]


def _polar(cfg):
    viz = VisualizationPolar()
    df, cfg = viz.get_data_df_and_plot_properties(cfg)
    cfg["settings"]["traces"] = len(df.columns) // 2
    if cfg["settings"]["plt_engine"] == "plotly":
        return viz.get_polar_plot_plotly(df, cfg["settings"])["fig"]
    return viz.get_polar_plot_matplotlib(df, cfg["settings"], cfg)["ax"]


# ------------------------------------------------------------ styles and labels


@pytest.mark.parametrize(
    ("label", "count", "expected"),
    [
        ("A", 1, ["A"]),
        ("A", 2, ["A, 1", "A, 2"]),
        (["p", "q"], 2, ["p", "q"]),
        (None, 2, ["Series 4", "Series 5"]),
        ("", 1, ["Series 4"]),
    ],
)
def test_every_curve_of_a_group_gets_a_label(label, count, expected):
    assert VisualizationCommon().get_curve_labels(label, count, 4) == expected


def test_labels_stay_with_their_group_when_it_has_several_curves(make_cfg):
    # The second curve of the first group used to get the second group's label.
    groups = [_xy_group(2, "A"), _xy_group(1, "B")]
    ax = _xy(make_cfg("xy", groups))
    assert [line.get_label() for line in ax.lines] == ["A, 1", "A, 2", "B"]
    polar = _polar(make_cfg("polar", [_polar_group(2, "A"), _polar_group(1, "B")]))
    assert [line.get_label() for line in polar.lines] == ["A, 1", "A, 2", "B"]


@pytest.mark.parametrize(
    "curves", [[1, 3], [3, 1], [1] * 6, [25], [2, 2]], ids=str
)
def test_any_number_of_groups_and_curves_can_be_drawn(make_cfg, curves):
    ax = _xy(make_cfg("xy", [_xy_group(n) for n in curves]))
    polar = _polar(make_cfg("polar", [_polar_group(n) for n in curves]))
    colors = VisualizationCommon().get_colors("single", max(curves))
    expected = [colors[i % len(colors)] for n in curves for i in range(n)]
    for axes in (ax, polar):
        assert [line.get_color() for line in axes.lines] == expected
        styles = ["-", "--", "-.", ":"]
        assert [line.get_linestyle() for line in axes.lines] == [
            styles[group % 4] for group, n in enumerate(curves) for _ in range(n)
        ]


def test_without_pairs_every_curve_has_its_own_colour_and_a_full_line(make_cfg):
    cfg = make_cfg("xy", [_xy_group(2), _xy_group(1)], pairs=False)
    ax = _xy(cfg)
    assert len({line.get_color() for line in ax.lines}) == 3
    assert {line.get_linestyle() for line in ax.lines} == {"-"}
    assert cfg["settings"]["alpha"] == [1.0, 1.0, 1.0]
    assert cfg["settings"]["markerprops"] == [{"marker": None, "markersize": None}] * 3


def test_multi_colours_are_valid_and_limited():
    colors = VisualizationCommon().get_colors("multi", 3)
    assert all(matplotlib.colors.is_color_like(c) for s in colors.values() for c in s)
    with pytest.raises(ValueError, match="less than 9"):
        VisualizationCommon().get_colors("multi", 9)


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({}, (None, None)),
        ({"marker": None}, (None, 2)),
        ({"marker": {"edge_color": "g"}}, ("g", 2)),
        ({"marker": {"size": 7}, "color": "r"}, ("r", 7)),
    ],
)
def test_marker_settings(settings, expected):
    result = VisualizationCommon().marker_settings(settings)
    assert (result["markerfacecolor"], result["markersize"]) == expected


@pytest.mark.parametrize(
    ("settings", "drawn"),
    [
        ({"legend": True}, True),
        ({"legend": True, "legend_location": "lower center"}, True),
        ({"legend": False}, False),
        ({}, False),
    ],
)
def test_common_legend(settings, drawn):
    plt.plot([1, 2], label="a")
    VisualizationCommon().add_legend(plt, settings)
    assert (plt.gca().get_legend() is not None) is drawn


def test_common_scales():
    viz = VisualizationCommon()
    viz.plt = plt
    viz.plt_settings = {"xscale": {"log": True}, "yscale": {"log": True}}
    viz.add_x_y_scale_formats()
    assert (plt.gca().get_xscale(), plt.gca().get_yscale()) == ("log", "log")


# --------------------------------------------------------------------- xy plots


@pytest.mark.parametrize(
    ("mode", "lines", "points"),
    [(["line"], 1, 0), (["scatter"], 0, 1), (["line", "scatter"], 1, 0)],
)
def test_xy_modes_in_matplotlib(make_cfg, mode, lines, points):
    ax = _xy(make_cfg("xy", [_xy_group(1)], mode=mode, suptitle="All"))
    assert (len(ax.lines), len(ax.collections)) == (lines, points)
    if len(mode) == 2:
        assert ax.lines[0].get_marker() == "o"
    assert ax.figure.get_suptitle() == "All"
    assert (ax.get_title(), ax.get_xlabel(), ax.get_ylabel()) == ("Title", "X", "Y")


@pytest.mark.parametrize(
    ("mode", "drawn"),
    [
        (["line"], "lines"),
        (["scatter"], "markers"),
        (["line", "scatter"], "lines+markers"),
    ],
)
def test_xy_modes_in_plotly(make_cfg, mode, drawn):
    # Matplotlib marker names such as "o" are not valid in Plotly.
    groups = [_xy_group(1)] * 3
    fig = _xy(make_cfg("xy", groups, "plotly", mode=mode, suptitle="All"))
    assert [trace.mode for trace in fig.data] == [drawn] * 3
    if "scatter" in mode:
        assert [trace.marker.symbol for trace in fig.data] == [
            "circle",
            "triangle-down",
            "triangle-up",
        ]
    if "line" in mode:
        assert [trace.line.dash for trace in fig.data] == ["solid", "dash", "dashdot"]
    assert fig.layout.title.text == "All"


def test_every_default_marker_has_a_plotly_symbol():
    import plotly.graph_objects as go

    cfg = {"settings": {}}
    props = VisualizationCommon().get_plot_markerprops_for_df(
        cfg, {"plot_count_array": [1] * 15}
    )
    markers = [prop["marker"] for prop in props]
    assert len(set(markers)) == 15
    for marker in markers:
        go.Scatter(marker={"symbol": PLOTLY_SYMBOLS[marker]})


@pytest.mark.parametrize("loc", ["best", "upper center", "lower center"])
def test_plotly_legend_grid_and_limits(make_cfg, loc):
    cfg = make_cfg(
        "xy",
        [_xy_group(1)],
        "plotly",
        legend={"label": ["mine"], "flag": True, "loc": loc},
        xlim=[0, 5],
        ylim=[1, 2],
        grid=False,
    )
    fig = _xy(cfg)
    assert fig.data[0].name == "mine"
    assert fig.layout.legend.orientation == ("v" if loc == "best" else "h")
    assert (fig.layout.xaxis.range, fig.layout.yaxis.range) == ((0, 5), (1, 2))
    assert fig.layout.xaxis.showgrid is False


def test_legend_options_are_applied_together(make_cfg):
    legend = {"label": [], "loc": "lower left", "prop": {"size": 5}, "framealpha": 0.2}
    ax = _xy(make_cfg("xy", [_xy_group(1)], legend=legend))
    drawn = ax.get_legend()
    # The position used to be dropped as soon as a font size was given.
    assert drawn._loc_real == matplotlib.legend.Legend.codes["lower left"]
    assert drawn.get_texts()[0].get_fontsize() == 5
    assert drawn.get_frame().get_alpha() == 0.2


def test_xy_limits_in_matplotlib(make_cfg):
    ax = _xy(make_cfg("xy", [_xy_group(1)], xlim=[0, 5], ylim=[1, 2]))
    assert (ax.get_xlim(), ax.get_ylim()) == ((0, 5), (1, 2))


def test_more_x_than_y_columns_reuse_y(make_cfg):
    group = {"x": [[1, 2], [3, 4]], "y": [[5, 6]], "label": ["p", "q"]}
    ax = _xy(make_cfg("xy", [group]))
    assert [list(line.get_xdata()) for line in ax.lines] == [[1, 2], [3, 4]]
    assert [list(line.get_ydata()) for line in ax.lines] == [[5, 6], [5, 6]]


def test_unequal_lengths_are_refused(make_cfg):
    with pytest.raises(ValueError, match="do not match"):
        _xy(make_cfg("xy", [{"x": [[1]], "y": [[1, 2]]}]))


def test_unknown_plot_engine_is_refused(make_cfg):
    cfg = make_cfg("xy", [_xy_group(1)], "other")
    with pytest.raises(ValueError, match="Invalid plot engine"):
        VisualizationXY().xy_plot_set_up_and_save(cfg, cfg["settings"])


# ------------------------------------------------------------------ date axes


def _dates(as_text):
    dates = ["2000-01-01", "2020-01-01"]
    return dates if as_text else list(pd.to_datetime(dates))


@pytest.mark.parametrize("as_text", [True, False])
@pytest.mark.parametrize(
    ("locator", "step"),
    # 7305 days: 24 months, 104 weeks, 730 days and 4 years per step.
    [
        ("monthly", "M24"),
        ("weekly", 104 * 7 * DAY),
        ("daily", 730 * DAY),
        ("yearly", "M48"),
        ("other", None),
    ],
)
def test_plotly_date_steps_use_the_units_plotly_knows(make_cfg, as_text, locator, step):
    group = {"x": [_dates(as_text)], "y": [[1, 2]], "label": "D"}
    fig = _xy(make_cfg("xy_x_datetime", [group], "plotly", locator=locator))
    assert fig.layout.xaxis.dtick == step


@pytest.mark.parametrize(
    ("locator", "expected"),
    [
        ("yearly", "YearLocator"),
        ("monthly", "MonthLocator"),
        ("weekly", "WeekdayLocator"),
        ("daily", "DayLocator"),
        ("other", "MonthLocator"),
        (None, "AutoDateLocator"),
    ],
)
def test_matplotlib_date_locators(make_cfg, locator, expected):
    group = {"x": [_dates(False)], "y": [[1, 2]], "label": "D"}
    ax = _xy(make_cfg("xy_x_datetime", [group], locator=locator))
    assert type(ax.xaxis.get_major_locator()).__name__ == expected


def test_plotly_date_format_accepts_an_empty_plot(make_cfg):
    import plotly.graph_objects as go

    viz, cfg = VisualizationXY(), make_cfg("xy_x_datetime", [])
    assert viz.format_x_axis_dates_plotly(go.Figure(), cfg).layout.xaxis.dtick is None
    empty = go.Figure(go.Scatter(x=[], y=[]))
    assert viz.format_x_axis_dates_plotly(empty, cfg).layout.xaxis.dtick is None


# -------------------------------------------------------------- data from files


@pytest.fixture
def csv_group(tmp_path):
    pd.DataFrame({"t": [0, 90], "r": [1, 2], "s": [3, 4]}).to_csv(
        tmp_path / "data.csv", index=False
    )

    def make(name="data.csv", first=("t",), second=("r",), label="c"):
        columns = {"theta": list(first), "x": list(first)}
        columns.update({"r": list(second), "y": list(second)})
        return {"file_name": name, "label": label, "columns": columns}

    return make


@pytest.mark.parametrize("order", [("data.csv", "no.csv"), ("no.csv", "data.csv")])
@pytest.mark.parametrize(("kind", "draw"), [("xy", _xy), ("polar", _polar)])
def test_a_missing_file_is_skipped(make_cfg, csv_group, kind, draw, order):
    # A missing first file stopped the polar plot with an UnboundLocalError.
    ax = draw(make_cfg(kind, [csv_group(name) for name in order], source="csv"))
    assert [line.get_label() for line in ax.lines] == ["c, r"]
    assert list(ax.lines[0].get_ydata()) == [1, 2]


@pytest.mark.parametrize(("kind", "draw"), [("xy", _xy), ("polar", _polar)])
@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ([], ["c, r", "c, s"]),
        (["one", "two"], ["one", "two"]),
        (["only one"], ["c, r", "c, s"]),
    ],
)
def test_labels_for_file_columns(make_cfg, csv_group, kind, draw, given, expected):
    groups = [csv_group(second=("r", "s"))]
    legend = {"label": given, "flag": True}
    ax = draw(make_cfg(kind, groups, source="csv", legend=legend))
    assert [line.get_label() for line in ax.lines] == expected


def test_labels_follow_the_side_with_more_columns(make_cfg, csv_group):
    groups = [csv_group(first=("r", "s"), second=("t",))]
    assert [line.get_label() for line in _xy(make_cfg("xy", groups, source="csv")).lines] == ["c, r", "c, s"]
    unlabelled = [csv_group(first=("r", "s"), second=("t",), label=None)]
    polar = _polar(make_cfg("polar", unlabelled, source="csv"))
    assert [line.get_label() for line in polar.lines] == ["r", "s"]


# ------------------------------------------------------------------ polar plots


def test_groups_can_share_one_list_of_angles(make_cfg):
    # YAML anchors give the same list to several groups. Each group converted it
    # again, so the second group was drawn at wrong angles.
    theta = [[0, 90, 180]]
    groups = [{"theta": theta, "r": [[1, 2, 3]], "label": name} for name in "ab"]
    ax = _polar(make_cfg("polar", groups))
    for line in ax.lines:
        assert list(line.get_xdata()) == pytest.approx([0, math.pi / 2, math.pi])
    assert theta == [[0, 90, 180]]


@pytest.mark.parametrize(
    ("kind", "mode"), [("polar", "lines"), ("polar_scatter", "markers")]
)
def test_interactive_polar_plot_draws_every_curve_in_radians(make_cfg, kind, mode):
    fig = _polar(make_cfg(kind, [_polar_group(2)], "plotly"))
    assert len(fig.data) == 2
    assert [trace.name for trace in fig.data] == ["P, 1", "P, 2"]
    for trace in fig.data:
        assert (trace.mode, trace.thetaunit) == (mode, "radians")
        assert list(trace.theta) == pytest.approx([0, math.pi / 2])
    assert fig.layout.title.text == "Title"


def test_polar_scatter_and_axis_options(make_cfg):
    cfg = make_cfg(
        "polar_scatter",
        [_polar_group(1)],
        set_rmax=4,
        set_rticks=[1, 2],
        set_rlabel_position=45,
        set_theta_zero_location="N",
        set_thetagrids=[0, 90],
        set_theta_direction=-1,
        set_thetamin=0,
        set_thetamax=180,
        arrows=[{"theta": [0, 45], "r": [0, 1], "color": "b"}],
        legend={"label": [], "flag": True, "prop": {"size": 5}},
    )
    ax = _polar(cfg)
    assert len(ax.collections) == 1
    assert ax.get_rmax() == 4
    assert list(ax.get_yticks()) == [1, 2]
    assert ax.get_theta_offset() == pytest.approx(math.pi / 2)
    assert ax.get_theta_direction() == -1
    assert (ax.get_thetamin(), ax.get_thetamax()) == (0, 180)
    assert len(ax.patches) == 1


def test_polar_data_without_groups(make_cfg):
    cfg = make_cfg("polar", [])
    cfg["data"] = AttributeDict({"type": "input", "theta": [[0, 90]], "r": [[1, 2]]})
    ax = _polar(cfg)
    assert list(ax.lines[0].get_ydata()) == [1, 2]


@pytest.mark.parametrize("engine", ["matplotlib", "plotly"])
@pytest.mark.parametrize("kind", ["polar", "xy"])
def test_plots_are_saved(make_cfg, tmp_path, kind, engine):
    groups = [_polar_group(1) if kind == "polar" else _xy_group(1)]
    cfg = make_cfg(kind, groups, engine)
    if kind == "polar":
        VisualizationPolar().polar_plot_set_up_and_save(cfg, cfg["settings"])
    else:
        VisualizationXY().xy_plot_set_up_and_save(cfg, cfg["settings"])
    suffix = ".html" if engine == "plotly" else ".png"
    assert (tmp_path / "Plot" / f"plot{suffix}").stat().st_size > 0


def test_plot_name_falls_back_to_the_analysis_name(make_cfg, tmp_path):
    cfg = make_cfg("xy", [], file_name=None, plt_save_extensions=[".png", ".svg"])
    assert VisualizationCommon().get_plot_name_path(cfg) == [
        str(tmp_path / "Plot" / f"run{suffix}") for suffix in (".png", ".svg")
    ]


# ----------------------------------------------------------------- pictures


@pytest.fixture
def image_settings(tmp_path):
    Image.new("RGB", (4, 4), "red").save(tmp_path / "back.png")
    return {
        "flag": True,
        "image_path": "back.png",
        "transperancy": 0.5,
        "r": 1,
        "theta_center": 90,
        "x": {"min": 0, "max": 3},
        "y": {"min": 0, "max": 2},
    }


def test_picture_behind_an_xy_plot(make_cfg, image_settings):
    cfg = make_cfg("xy", [_xy_group(1)], add_image=image_settings)
    drawn = VisualizationCommon().add_image_to_xy_plot(cfg, cfg["settings"])
    (picture,) = drawn["ax"].images
    assert tuple(picture.get_extent()) == (0, 3, 0, 2)
    assert picture.get_alpha() == 0.5
    VisualizationXY().xy_plot_set_up_and_save(cfg, cfg["settings"])


def test_picture_on_a_polar_plot(make_cfg, image_settings):
    cfg = make_cfg("polar", [_polar_group(1)], add_image=image_settings)
    ax = _polar(cfg)
    VisualizationCommon().add_image_to_polar_plot(cfg, cfg["settings"], {"ax": ax})
    (box,) = ax.artists
    assert box.xy == pytest.approx((math.pi / 2, 1))
    assert box.offsetbox.get_data()[0, 0, 3] == 127


def test_missing_or_unsupported_pictures_do_not_stop_the_plot(make_cfg, image_settings):
    viz = VisualizationCommon()
    cfg = make_cfg("polar", [], add_image=image_settings)
    assert viz.add_image_to_polar_plot(cfg, cfg["settings"], {"fig": 1}) is None
    cfg["settings"]["add_image"]["image_path"] = "absent.png"
    assert viz.add_image_to_xy_plot(cfg, cfg["settings"]) is None
    ax = plt.subplot()
    viz.add_image_to_polar_plot(cfg, cfg["settings"], {"ax": ax})
    assert len(ax.artists) == 0


# ------------------------------------------------------- plots from a DataFrame


@pytest.mark.parametrize("as_file", [True, False])
def test_interactive_line_per_column_within_a_date_range(make_cfg, tmp_path, as_file):
    frame = pd.DataFrame(
        {"Date": ["2020-01-01", "2020-01-02", "2020-01-03"], "a": [1, 2, 3], "b": [4, None, 6]}
    )
    source = frame
    if as_file:
        source = str(tmp_path / "frame.csv")
        frame.to_csv(source, index=False)
    limits = {"flag": True, "start_time": "2020-01-02", "end_time": "2020-01-03"}
    cfg = make_cfg(
        "xy",
        [{"file_name": source}],
        "plotly",
        source="df",
        xlabel="Date",
        ylabel="Value",
        columns_var_name="name",
        customize_xdate_ticks=limits,
    )
    cfg["master_settings"] = {"groups": {"marker": True}}
    fig = VisualizationXY().get_xy_plot_plotly(None, cfg["settings"], cfg)
    assert {trace.name: list(trace.y) for trace in fig.data} == {"a": [2, 3], "b": [6]}


def test_other_frame_sources_are_refused():
    with pytest.raises(ValueError, match="Invalid data source"):
        VisualizationXY().load_and_prepare_data("data.txt")
