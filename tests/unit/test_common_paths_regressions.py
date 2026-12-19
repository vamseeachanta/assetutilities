# ABOUTME: Regression and branch tests for path, file-selection and plot-setting helpers.
# ABOUTME: Covers utilities, file_management, path_resolver, visualization components and templates.

import os
import re
from pathlib import Path

import pytest
from assetutilities.common import utilities
from assetutilities.common.data import AttributeDict
from assetutilities.common.file_management import FileManagement
from assetutilities.common.path_resolver import PathResolver
from assetutilities.common.visualization.visualization_templates_matplotlib import (
    VisualizationTemplates,
)
from assetutilities.common.visualization.visualization_templates_plotly import (
    VisualizationTemplatesPlotly,
)
from assetutilities.common.visualization_components import VisualizationComponents


class TestValidPaths:
    @pytest.mark.parametrize(
        ("check", "name"),
        [(utilities.is_file_valid_func, "f.txt"), (utilities.is_dir_valid_func, "d")],
    )
    def test_relative_lookup_order(self, tmp_path, monkeypatch, check, name):
        root, cwd = tmp_path / "root", tmp_path / "cwd"
        for folder in (root, cwd):
            (folder / "d").mkdir(parents=True)
            (folder / "f.txt").write_text("")
        monkeypatch.chdir(cwd)
        assert check(name, str(root)) == (True, os.path.join(str(root), name))
        assert check(name, str(tmp_path)) == (True, os.path.abspath(name))
        assert check(name) == (True, os.path.abspath(name))
        assert check("absent", str(root)) == (False, "absent")
        assert check("absent") == (False, "absent")
        absent = str(tmp_path / "absent")
        assert check(absent, str(root)) == (False, absent)


class TestRepositoryPaths:
    CFG = {"library_name": "assetutilities", "filename": "f.txt", "filepath": "d"}

    def test_file_in_an_explicit_repository(self, tmp_path):
        (tmp_path / "f.txt").write_text("")
        cfg = {**self.CFG, "repository_path": str(tmp_path)}
        expected = (True, os.path.join(str(tmp_path), "f.txt"))
        assert utilities.get_repository_filename(cfg) == expected

    def test_missing_file_is_named(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="f.txt"):
            utilities.get_repository_filename({**self.CFG, "repository_path": str(tmp_path)})

    def test_missing_repository(self, tmp_path):
        cfg = {**self.CFG, "repository_path": str(tmp_path / "absent")}
        for function in (utilities.get_repository_filename, utilities.get_repository_filepath):
            with pytest.raises(FileNotFoundError, match="Directory Not Found"):
                function(cfg)

    def test_directory_in_an_explicit_repository(self, tmp_path):
        (tmp_path / "d").mkdir()
        cfg = {**self.CFG, "repository_path": str(tmp_path)}
        expected = (True, os.path.join(str(tmp_path), "d"))
        assert utilities.get_repository_filepath(cfg) == expected

    def test_missing_directory_in_an_explicit_repository(self, tmp_path):
        cfg = {**self.CFG, "repository_path": str(tmp_path)}
        with pytest.raises(FileNotFoundError, match="Directory Not Found"):
            utilities.get_repository_filepath(cfg)

    def test_repository_path_is_optional(self):
        valid, path = utilities.get_repository_filepath(
            {"library_name": "assetutilities", "filepath": "src"}
        )
        assert valid and os.path.isdir(path)

    @pytest.mark.parametrize(
        "function", [utilities.get_repository_filename, utilities.get_repository_filepath]
    )
    def test_unknown_library_is_named(self, function):
        with pytest.raises(ImportError, match="no_such_lib_x"):
            function({**self.CFG, "library_name": "no_such_lib_x"})


class TestNamesAndColors:
    def test_cwd_is_the_default_directory(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert utilities.add_cwd_to_filename("f.txt") == os.path.join(os.getcwd(), "f.txt")

    @pytest.mark.parametrize(
        ("first", "second", "expected"),
        [
            ("run_a.yml", "run_b.yml", "run_a_b"),
            # Only the leading common part is dropped, not every later repeat.
            ("a1.yml", "a2a3.yml", "a1_2a3"),
        ],
    )
    def test_common_name(self, first, second, expected):
        assert utilities.get_common_name_from_2_filenames(first, second) == expected

    @pytest.mark.parametrize("n", [5, 20])
    def test_single_set_is_hex(self, n):
        assert all(re.fullmatch("#[0-9a-f]{6}", c) for c in utilities.get_colors("single", n))

    def test_multi_set_is_hex(self):
        colors = utilities.get_colors("multi", 8)
        assert {name: len(values) for name, values in colors.items()} == {
            "set1": 8,
            "set2": 8,
            "set3": 8,
        }
        for values in colors.values():
            assert all(re.fullmatch("#[0-9A-F]{6}", color) for color in values)

    def test_unknown_set_is_rejected(self):
        with pytest.raises(ValueError, match="'other'"):
            utilities.get_colors("other")

    def test_default_module_path_is_the_package(self):
        assert os.path.isdir(utilities.get_module_path())

    def test_application_cfg_is_saved(self, tmp_path):
        class Cfg(dict):
            Analysis = {"result_folder": str(tmp_path), "file_name": "run"}

        utilities.save_application_cfg(AttributeDict(Analysis=Cfg.Analysis))
        assert "file_name: run" in (tmp_path / "run.yml").read_text()


class TestFileFilters:
    def names(self, tmp_path, cfg_filter):
        files = []
        for name in ("alpha.csv", "ahpla.csv", "beta.csv"):
            path = tmp_path / name
            path.write_text("")
            files.append(path)
        kept = FileManagement().get_filtered_files(files, cfg_filter)
        return [path.name for path in kept]

    @pytest.mark.parametrize(
        ("cfg_filter", "expected"),
        [
            ({"contains": "alpha"}, ["alpha.csv"]),
            ({"contains": ["al", "pha"]}, ["alpha.csv"]),
            ({"not_contains": "alpha"}, ["ahpla.csv", "beta.csv"]),
            ({"not_contains": ["alpha", "beta"]}, ["ahpla.csv"]),
            ({"regex": "["}, []),
        ],
    )
    def test_text_and_lists(self, tmp_path, cfg_filter, expected):
        assert self.names(tmp_path, cfg_filter) == expected


class TestFileManagementDirectories:
    def cfg(self, root, **settings):
        return AttributeDict(
            file_management={"flag": True, "input_directory": None, **settings},
            Analysis={
                "analysis_root_folder": str(root),
                "result_folder": str(root / "results"),
            },
        )

    def test_new_relative_output_is_created_under_the_analysis_root(
        self, tmp_path, monkeypatch
    ):
        root, cwd = tmp_path / "root", tmp_path / "cwd"
        root.mkdir()
        cwd.mkdir()
        monkeypatch.chdir(cwd)
        cfg = self.cfg(root, output_directory="new/out")
        output = FileManagement().get_file_management_output_directory(cfg)
        assert output == root / "new" / "out"
        assert output.is_dir()
        assert list(cwd.iterdir()) == []

    def test_new_absolute_output_is_created(self, tmp_path):
        target = tmp_path / "elsewhere"
        cfg = self.cfg(tmp_path, output_directory=str(target))
        assert FileManagement().get_file_management_output_directory(cfg) == target
        assert target.is_dir()

    def test_missing_input_directory_raises(self, tmp_path):
        cfg = self.cfg(tmp_path, input_directory="absent")
        with pytest.raises(ValueError, match="absent is not valid"):
            FileManagement().get_file_management_input_directory(cfg)

    def test_router_selects_files_by_extension_pattern_and_filter(self, tmp_path):
        for name in ("run_1.csv", "run_2.csv", "other.csv", "run_1.txt"):
            (tmp_path / name).write_text("")
        cfg = self.cfg(
            tmp_path,
            filename={
                "extension": ["csv", "txt"],
                "pattern": "run",
                "filters": {"not_contains": "2"},
            },
        )
        files = FileManagement().router(cfg).file_management["input_files"]
        assert {ext: [p.name for p in paths] for ext, paths in files.items()} == {
            "csv": ["run_1.csv"],
            "txt": ["run_1.txt"],
        }


class TestOutputDirectoryFallbacks:
    @pytest.mark.parametrize(
        ("cfg", "expected"),
        [
            ({"visualization": None}, "output"),
            ({"visualization": None, "file_management": None}, "output"),
            ({"file_management": {"output_directory": "fm"}}, "fm"),
            ({"Analysis": {"result_plot_folder": None, "result_folder": "res"}}, "res"),
            ({"Analysis": {"result_plot_folder": "plot", "result_folder": "res"}}, "plot"),
            ({"Analysis": None}, "output"),
        ],
    )
    def test_empty_sections_are_skipped(self, tmp_path, cfg, expected):
        cfg = {**cfg, "_config_dir_path": str(tmp_path)}
        assert PathResolver.resolve_output_directory(cfg) == str(tmp_path / expected)


class TestMasterPlotSettings:
    def test_one_group_does_not_affect_the_next(self):
        cfg = {
            "master_settings": {"groups": {"style": "line", "axis": {"x": 1}}},
            "data": {
                "groups": [
                    {"file": "a", "label": "A", "axis": {"y": 2}},
                    {"file": "b"},
                ]
            },
        }
        result = VisualizationComponents().get_cfg_with_master_data(cfg)
        assert result["data"]["groups"] == [
            {"style": "line", "axis": {"x": 1, "y": 2}, "file": "a", "label": "A"},
            {"style": "line", "axis": {"x": 1}, "file": "b"},
        ]
        assert cfg["master_settings"] == {"groups": {"style": "line", "axis": {"x": 1}}}

    def test_unknown_plot_type_is_rejected(self):
        with pytest.raises(Exception, match="Other plots"):
            VisualizationComponents().visualization_router({"settings": {"type": "pie"}})


class TestPlotTemplates:
    @pytest.mark.parametrize(
        ("factory", "method"),
        [
            (VisualizationTemplates, "get_xy_scatter_input"),
            (VisualizationTemplates, "get_xy_line_input"),
            (VisualizationTemplates, "get_xy_scatter_csv"),
            (VisualizationTemplates, "get_xy_line_csv"),
            (VisualizationTemplates, "get_x_datetime_input_matplotlib"),
            (VisualizationTemplatesPlotly, "get_xy_line_df"),
            (VisualizationTemplatesPlotly, "get_x_datetime_input_plotly"),
        ],
    )
    def test_template_is_packaged_and_fresh(self, factory, method):
        get_template = getattr(factory(), method)
        analysis = {"file_name": "run"}
        template = get_template(analysis)
        assert template.settings["type"]
        assert template.Analysis is analysis
        template["settings"]["title"] = "changed"
        assert get_template().settings["title"] != "changed"
        assert get_template().Analysis == {}


@pytest.mark.parametrize("kind", ["file", "dir"])
def test_path_lookup_order(tmp_path, monkeypatch, kind):
    """The analysis root wins over the current directory, for both lookups."""
    lookup = utilities.is_file_valid_func if kind == "file" else utilities.is_dir_valid_func
    create = Path.touch if kind == "file" else Path.mkdir
    root, cwd = tmp_path / "root", tmp_path / "cwd"
    for folder in (root, cwd):
        folder.mkdir()
    create(cwd / "item")
    monkeypatch.chdir(cwd)
    assert lookup("item") == (True, str(cwd / "item"))
    assert lookup("item", str(root)) == (True, str(cwd / "item"))
    create(root / "item")
    assert lookup("item", str(root)) == (True, str(root / "item"))
    assert lookup(str(cwd / "item"), str(root)) == (True, str(cwd / "item"))
    assert lookup("absent", str(root)) == (False, "absent")
    assert lookup(str(cwd / "absent")) == (False, str(cwd / "absent"))
