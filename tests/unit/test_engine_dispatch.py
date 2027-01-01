"""Dispatch regressions for all formerly deferred workflow handlers."""

import datetime
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

from assetutilities.common.cli_parser import parse_hybrid_arguments
from assetutilities.engine import engine


@pytest.mark.parametrize(
    "basename, target",
    [
        ("csv_utilities", "assetutilities.modules.csv_utilities.csv_utilities_router."
            "CSVUtilitiesRouter.router"),
        ("text_analytics", "assetutilities.common.text_analytics.TextAnalytics.router"),
        (
            "gitpython",
            "assetutilities.modules.git_utilities.git_utilities.GitUtilities.router",
        ),
    ],
)
def test_workflow_handler_is_reachable(basename, target):
    cfg = {"basename": basename}
    with mock.patch(target, side_effect=lambda cfg: cfg) as handler, mock.patch(
        "assetutilities.engine.app_manager.save_cfg",
        side_effect=lambda cfg_base: cfg_base,
    ):
        assert engine(cfg=cfg, config_flag=False) is cfg
    handler.assert_called_once_with(cfg)


# --- Previously-unreachable handlers: must now be reached --------------------


def test_read_pdf_handler_is_reachable():
    """read_pdf now has a dispatch branch and reaches ReadPDF.read_pdf."""
    with mock.patch(
        "assetutilities.modules.pdf_utilities.read_pdf.ReadPDF.read_pdf",
        return_value="SENTINEL",
    ) as m, mock.patch(
        "assetutilities.engine.app_manager.save_cfg",
        side_effect=lambda cfg_base: cfg_base,
    ):
        result = engine(cfg={"basename": "read_pdf"}, config_flag=False)
    assert m.called
    assert result["result"] == "SENTINEL"


def test_edit_pdf_handler_is_reachable():
    """edit_pdf now has a dispatch branch and reaches EditPDF.edit_pdf."""
    with mock.patch(
        "assetutilities.modules.pdf_utilities.edit_pdf.EditPDF.edit_pdf",
        return_value=None,
    ) as m, mock.patch(
        "assetutilities.engine.app_manager.save_cfg",
        side_effect=lambda cfg_base: cfg_base,
    ):
        engine(cfg={"basename": "edit_pdf"}, config_flag=False)
    assert m.called


# --- Unknown basename: generic failure mode preserved ------------------------


def test_unknown_basename_still_raises():
    with pytest.raises(Exception) as exc:
        engine(cfg={"basename": "definitely_not_a_basename"}, config_flag=False)
    # Not a NotImplementedError -- the generic "not found" path.
    assert not isinstance(exc.value, NotImplementedError)
    assert "not found" in str(exc.value)
    assert "csv_utilities" in str(exc.value)  # the message lists the known names


def test_unknown_override_rejected_before_configuration(tmp_path):
    cfg = {"basename": "file_management", "file_management": {"flag": False}}
    with pytest.raises(ValueError, match="bogus"):
        engine(cfg=cfg, overrides={"basename": "bogus"}, root_folder=str(tmp_path))
    assert not (tmp_path / "results").exists()


_YAML_ROUTER = "assetutilities.common.yml_utilities.WorkingWithYAML.router"


@pytest.mark.parametrize("name", ["yaml_utilities", "yml_utilities"])
def test_override_runs_with_packaged_defaults(tmp_path, name):
    """Finding 1: the packaged YAML defaults scan files without a KeyError."""
    (tmp_path / "a.yml").write_text("x: 1\n", encoding="utf-8")
    cfg = {"basename": "file_management"}
    with mock.patch(_YAML_ROUTER, side_effect=lambda cfg: cfg) as router:
        result = engine(cfg=cfg, overrides={"basename": name},
                        root_folder=str(tmp_path))
    router.assert_called_once()
    assert result["basename"] == result["Analysis"]["basename"] == name
    assert result["file_management"]["flag"] is True
    found = result["file_management"]["input_files"]["yml"]
    assert [Path(str(f)).name for f in found] == ["a.yml"]


@pytest.mark.parametrize("name", ["yaml_utilities", "yml_utilities"])
def test_yaml_basename_runs_with_packaged_defaults(tmp_path, name):
    with mock.patch(_YAML_ROUTER, side_effect=lambda cfg: cfg):
        result = engine(cfg={"basename": name}, root_folder=str(tmp_path))
    assert result["file_management"]["input_files"] == {"yml": []}


@pytest.mark.parametrize("cfg", [
    {"basename": "file_management", "file_management": {"flag": False}},
    {"meta": {"basename": "file_management"}, "file_management": {"flag": False}},
    {"basename": "file_management", "meta": {"basename": "file_management"},
     "file_management": {"flag": False}},
])
def test_nested_override_wins_over_cfg(tmp_path, cfg):
    """Finding 2: overrides["meta"]["basename"] selects the runner."""
    with pytest.raises(ValueError, match="bogus"):
        engine(cfg=cfg, overrides={"meta": {"basename": "bogus"}},
               root_folder=str(tmp_path))
    assert not (tmp_path / "results").exists()
    with mock.patch(_YAML_ROUTER, side_effect=lambda cfg: cfg) as router:
        result = engine(cfg=cfg, overrides={"meta": {"basename": "yaml_utilities"}},
                        root_folder=str(tmp_path))
    router.assert_called_once()
    assert result["Analysis"]["basename"] == "yaml_utilities"
    assert result.get("basename", "yaml_utilities") == "yaml_utilities"
    assert result["meta"]["basename"] == "yaml_utilities"


def test_cli_meta_override_selects_runner(tmp_path):
    """The parser turns --meta basename=bogus into the nested mapping."""
    inputfile = tmp_path / "in.yml"
    inputfile.write_text("basename: file_management\n", encoding="utf-8")
    _, overrides = parse_hybrid_arguments(
        argv=[str(inputfile), "--meta", "basename=bogus"]
    )
    assert overrides == {"meta": {"basename": "bogus"}}
    cfg = {"basename": "file_management", "file_management": {"flag": False}}
    with pytest.raises(ValueError, match="bogus"):
        engine(cfg=cfg, overrides=overrides, root_folder=str(tmp_path))


@pytest.mark.parametrize("from_file", [True, False])
def test_nested_alias_survives_saved_yaml_round_trip(tmp_path, from_file):
    if from_file:
        source = tmp_path / "in.yml"
        source.write_text("meta: {basename: yml_utilities}\n", encoding="utf-8")
        first = engine(inputfile=str(source))
    else:
        first = engine(cfg={"meta": {"basename": "yml_utilities"}},
                       root_folder=str(tmp_path))

    saved = tmp_path / "results" / (first["Analysis"]["file_name"] + ".yml")
    second = engine(inputfile=str(saved), root_folder=str(tmp_path))
    for result in (first, second):
        assert result["basename"] == result["meta"]["basename"] == "yml_utilities"
        assert result["Analysis"]["basename"] == "yml_utilities"


@pytest.mark.parametrize("overrides", [
    {"basename": "file_management"},
    {"meta": {"basename": "file_management"}},
], ids=["top-level", "nested"])
def test_override_survives_inherited_metadata_on_reload(tmp_path, overrides):
    defaults = tmp_path / "defaults.yml"
    defaults.write_text(
        "meta: {basename: yaml_utilities, project: example}\n"
        "selected: '{{ meta.basename }}'\n", encoding="utf-8",
    )
    source = tmp_path / "input.yml"
    source.write_text(
        "basename: yaml_utilities\nfile_management: {flag: false}\n"
        f"default_yaml: {defaults.as_posix()}\n", encoding="utf-8",
    )
    first = engine(inputfile=str(source), overrides=overrides)
    second = engine(inputfile=str(tmp_path / "results" / "input.yml"))
    for result in (first, second):
        assert result["basename"] == result["Analysis"]["basename"] == "file_management"
        assert result["meta"] == {"basename": "file_management", "project": "example"}
        assert result["selected"] == "file_management"


@pytest.mark.parametrize("args", [
    ["--basename", "file_management"],
    ["--meta", "basename=file_management"],
])
def test_override_cannot_hide_conflicting_input_selectors(tmp_path, args):
    source = tmp_path / "in.yml"
    source.write_text("basename: file_management\nmeta: {basename: yaml_utilities}\n",
                      encoding="utf-8")
    inputfile, overrides = parse_hybrid_arguments(argv=[str(source), *args])
    with pytest.raises(ValueError, match="cfg names two runners"):
        engine(inputfile=inputfile, overrides=overrides)
    assert not (tmp_path / "results").exists()
    assert not (tmp_path / "logs").exists()


@pytest.mark.parametrize("key", ["basename", "meta.basename"])
@pytest.mark.parametrize("bad", [
    None, float("nan"), "", "bogus", True, np.bool_(False), np.int32(1),
    np.timedelta64(1, "s"), np.datetime64("2026-01-01"), np.ma.masked,
    datetime.datetime(2026, 1, 1), datetime.timedelta(1), 1j,
])
def test_override_cannot_hide_invalid_input_selector(tmp_path, key, bad):
    cfg = {"basename": bad} if key == "basename" else {"meta": {"basename": bad}}
    with pytest.raises(ValueError, match="basename"):
        engine(cfg=cfg, overrides={"basename": "file_management"},
               root_folder=str(tmp_path))
    assert not (tmp_path / "results").exists()


def test_cli_null_meta_cannot_replace_input_mapping(tmp_path):
    source = tmp_path / "in.yml"
    source.write_text("meta: {basename: file_management}\n", encoding="utf-8")
    inputfile, overrides = parse_hybrid_arguments(
        argv=[str(source), "{'basename': 'yaml_utilities', 'meta': None}"]
    )
    with pytest.raises(ValueError, match="overrides meta must be a mapping"):
        engine(inputfile=inputfile, overrides=overrides)
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("options", [{}, {"config_flag": False}, {"embed": True}])
def test_explicit_null_metadata_is_invalid_on_every_path(tmp_path, options):
    results = tmp_path / "results"
    results.mkdir()
    cfg = {"basename": "file_management", "meta": None,
           "file_management": {"flag": False},
           "Analysis": {"analysis_root_folder": str(tmp_path), "file_name": "case"}}
    with pytest.raises(ValueError, match="cfg meta must be a mapping"):
        engine(cfg=cfg, root_folder=str(tmp_path), **options)
    assert not list(results.iterdir())


@pytest.mark.parametrize("field, value", [
    ("cfg", np.int32(42)),
    ("overrides", False),
    ("overrides", np.ma.masked),
    ("inputfile", np.timedelta64(1234567, "s")),
    ("root_folder", float("nan")),
    ("embed", "false"),
    ("config_flag", np.bool_(True)),
    ("log_to_file", None),
])
def test_invalid_engine_argument_rejected_before_setup(tmp_path, field, value):
    options = {"root_folder": str(tmp_path)}
    if field != "inputfile":
        options["cfg"] = {"basename": "file_management"}
    options[field] = value
    with pytest.raises(ValueError, match=field):
        engine(**options)
    assert not (tmp_path / "results").exists()


def test_yaml_document_must_be_a_mapping(tmp_path):
    source = tmp_path / "in.yml"
    source.write_text("- [basename, file_management]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cfg must be a mapping"):
        engine(inputfile=str(source))
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("overrides, cfg", [
    ({"basename": "yaml_utilities", "meta": {"basename": "file_management"}}, {}),
    ({"basename": "yaml_utilities", "meta": {"basename": None}}, {}),
    ({}, {"basename": "yaml_utilities", "meta": {"basename": "file_management"}}),
    ({"meta": "basename"}, {}),
    ({}, {"basename": "yaml_utilities", "meta": ["basename"]}),
])
def test_conflicting_or_malformed_selectors_rejected(tmp_path, overrides, cfg):
    cfg = {"basename": "file_management", **cfg, "file_management": {"flag": False}}
    with pytest.raises(ValueError):
        engine(cfg=cfg, overrides=overrides, root_folder=str(tmp_path))
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("bad", [
    None, float("nan"), "", True, 3, 1j, b"yaml_utilities", ["yaml_utilities"],
    np.int32(1), np.bool_(True), np.timedelta64(1, "s"), np.ma.masked,
    datetime.datetime(2026, 1, 1), datetime.timedelta(1), "yaml_utilities ",
])
def test_bad_nested_override_values_rejected(tmp_path, bad):
    cfg = {"basename": "file_management", "file_management": {"flag": False}}
    with pytest.raises(ValueError):
        engine(cfg=cfg, overrides={"meta": {"basename": bad}},
               root_folder=str(tmp_path))


def test_caller_overrides_not_mutated(tmp_path):
    overrides = {"meta": {"basename": "yaml_utilities"}}
    cfg = {"basename": "file_management", "file_management": {"flag": False}}
    with mock.patch(_YAML_ROUTER, side_effect=lambda cfg: cfg):
        engine(cfg=cfg, overrides=overrides, root_folder=str(tmp_path))
    assert overrides == {"meta": {"basename": "yaml_utilities"}}


def test_direct_plain_dict_skips_disabled_file_processing(tmp_path):
    (tmp_path / "results").mkdir()
    cfg = {"basename": "file_management", "file_management": {"flag": False},
           "Analysis": {"analysis_root_folder": str(tmp_path), "file_name": "case"}}
    with mock.patch("assetutilities.common.file_management.FileManagement.get_files_in_directory") as scan:
        assert engine(cfg=cfg, config_flag=False) == cfg
    scan.assert_not_called()
