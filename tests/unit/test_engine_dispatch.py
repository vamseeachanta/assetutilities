"""Dispatch regressions for all formerly deferred workflow handlers."""

from unittest import mock

import pytest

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


def test_override_selects_runner_and_defaults(tmp_path):
    cfg = {"basename": "file_management", "file_management": {"flag": False}}
    with mock.patch("assetutilities.common.yml_utilities.WorkingWithYAML.router",
                    side_effect=lambda cfg: cfg) as router:
        result = engine(cfg=cfg, overrides={"basename": "yaml_utilities"},
                        root_folder=str(tmp_path))
    router.assert_called_once()
    assert result["basename"] == result["Analysis"]["basename"] == "yaml_utilities"
    assert "files" in result["file_management"]


def test_yaml_alias_loads_packaged_defaults(tmp_path):
    cfg = {"basename": "yml_utilities", "file_management": {"flag": False}}
    result = engine(cfg=cfg, root_folder=str(tmp_path))
    assert "files" in result["file_management"]
    assert result["basename"] == result["Analysis"]["basename"]


def test_direct_plain_dict_skips_disabled_file_processing(tmp_path):
    (tmp_path / "results").mkdir()
    cfg = {"basename": "file_management", "file_management": {"flag": False},
           "Analysis": {"analysis_root_folder": str(tmp_path), "file_name": "case"}}
    with mock.patch("assetutilities.common.file_management.FileManagement.get_files_in_directory") as scan:
        assert engine(cfg=cfg, config_flag=False) == cfg
    scan.assert_not_called()


def test_same_minute_results_survive_without_overwrite(tmp_path):
    import datetime
    import yaml

    cfg = {"basename": "file_management", "file_management": {"flag": False},
           "default": {"config": {"overwrite": {"output": False}}}}
    now = datetime.datetime(2026, 12, 26, 16, 1)
    with mock.patch("assetutilities.common.ApplicationManager.datetime") as clock:
        clock.datetime.now.return_value = now
        results = [engine(cfg=dict(cfg, case=i), embed=True, log_to_file=False,
                          root_folder=str(tmp_path)) for i in (1, 2)]
    for i, result in enumerate(results, 1):
        path = tmp_path / "results" / (result["Analysis"]["file_name"] + ".yml")
        saved = yaml.safe_load(path.read_text())
        assert saved["case"] == i
        assert saved["Analysis"]["file_name"] == path.stem
