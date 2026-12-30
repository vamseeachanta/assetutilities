# ABOUTME: Tests that the catch-all handlers in common/ and workflow_api/ now catch only the
# ABOUTME: errors they expect, so an unexpected error is raised or logged with its cause (#280).

import ast
import importlib.metadata
import pathlib
import subprocess
import sys
import types
import urllib.parse

import pandas as pd
import pytest

from assetutilities.common import logging_setup
from assetutilities.common.database import Database
from assetutilities.common.readers.data_reader import ReadData
from assetutilities.common.transform import Transform
from assetutilities.workflow_api import envelope

SRC = pathlib.Path(__file__).resolve().parents[2] / "src" / "assetutilities"


def _unnamed_catch_all_handlers(root):
    """'relpath:lineno' of every `except Exception:` / `except BaseException:` that
    neither binds the error nor re-raises it, i.e. one that discards the cause."""
    found = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler) or node.name is not None:
                continue
            if not (
                isinstance(node.type, ast.Name)
                and node.type.id in {"Exception", "BaseException"}
            ):
                continue
            if any(isinstance(child, ast.Raise) for child in ast.walk(node)):
                continue
            found.append(f"{path.relative_to(SRC)}:{node.lineno}")
    return found


@pytest.mark.parametrize("package", ["common", "workflow_api"])
def test_no_unnamed_catch_all_handler_discards_the_cause(package):
    assert _unnamed_catch_all_handlers(SRC / package) == []


class _Unconvertible:
    """A token whose float() fails with an error the reader does not expect."""

    def __float__(self):
        raise RuntimeError("unexpected token failure")


class _Line:
    def __init__(self, tokens):
        self._tokens = tokens

    def split(self):
        return self._tokens


class TestDataReader:
    def _read(self, monkeypatch, lines):
        reader = ReadData()
        monkeypatch.setattr(
            reader, "from_ascii_file_get_lines_as_string_arrays", lambda _cfg: lines
        )
        return reader.from_ascii_file_get_structured_data_delimited_white_space({})

    def test_a_text_row_is_kept_as_text(self, monkeypatch):
        result = self._read(monkeypatch, ["1 2", "a b"])
        assert result == [[1.0, "a"], [2.0, "b"]]

    def test_an_unexpected_conversion_error_is_raised(self, monkeypatch):
        with pytest.raises(RuntimeError, match="unexpected token failure"):
            self._read(monkeypatch, [_Line([_Unconvertible()])])


class TestTransformCoordinates:
    cfg = {"Latitude": "lat", "Longitude": "lon", "label": "p"}

    def test_bad_and_out_of_range_coordinates_have_no_position(self):
        pytest.importorskip("utm")
        df = pd.DataFrame({"lat": [28.0, "n/a", 95.0], "lon": [-93.0, -93.0, -93.0]})
        out = Transform().gis_deg_to_distance(df, self.cfg)
        assert out["p_zone"].tolist()[0] == 15
        assert out["p_x"].isna().tolist() == [False, True, True]

    def test_an_unexpected_conversion_error_is_raised(self, monkeypatch):
        def from_latlon(_lat, _lon):
            raise RuntimeError("projection library failure")

        monkeypatch.setitem(sys.modules, "utm", types.SimpleNamespace(from_latlon=from_latlon))
        df = pd.DataFrame({"lat": [28.0], "lon": [-90.0]})
        with pytest.raises(RuntimeError, match="projection library failure"):
            Transform().gis_deg_to_distance(df, self.cfg)


class TestTransformJsonColumns:
    settings = {"json_transformation": {"columns": ["data"]}}

    def test_a_scalar_dict_is_read_row_wise(self):
        df = pd.DataFrame({"data": [{"a": 1, "b": 2}]})
        out = Transform().dataframe_to_html(df, self.settings)
        assert "<table" in out[0]["data"]

    def test_an_unexpected_error_is_raised(self, monkeypatch):
        def from_dict(*_args, **_kwargs):
            raise RuntimeError("unexpected frame failure")

        monkeypatch.setattr(pd.DataFrame, "from_dict", from_dict)
        df = pd.DataFrame({"data": [{"a": 1}]})
        with pytest.raises(RuntimeError, match="unexpected frame failure"):
            Transform().dataframe_to_html(df, self.settings)


class TestVisualizationSave:
    def _visualization(self, tmp_path, first_error):
        pytest.importorskip("matplotlib")
        from assetutilities.common.visualizations import Visualization

        calls = []

        def savefig(name, dpi):
            calls.append(dpi)
            if len(calls) == 1:
                raise first_error

        viz = Visualization()
        viz.plt_settings = {"file_name": str(tmp_path / "plot.png")}
        viz.plt = types.SimpleNamespace(savefig=savefig, close=lambda: None)
        return viz, calls

    @pytest.mark.parametrize(
        "error",
        [ValueError("Image size too large"), OverflowError("Exceeded cell block limit in Agg")],
    )
    def test_large_plot_is_saved_at_100_dpi(self, tmp_path, error):
        viz, calls = self._visualization(tmp_path, error)
        viz.save_and_close()
        assert calls == [800, 100]

    def test_an_unexpected_save_error_is_raised(self, tmp_path):
        viz, calls = self._visualization(tmp_path, PermissionError("read-only folder"))
        with pytest.raises(PermissionError):
            viz.save_and_close()
        assert calls == [800]


class TestDatabaseSurvey:
    def test_a_failed_table_is_logged_with_its_cause_and_the_rest_continue(
        self, monkeypatch, caplog
    ):
        db = Database({"server_type": "sqlite"})

        def get_table_columns(name):
            if name == "bad":
                raise RuntimeError("columns query failed")
            return pd.DataFrame({"Column Name": ["x"]})

        monkeypatch.setattr(db, "get_table_columns", get_table_columns)
        tables = pd.DataFrame({"TABLE_NAME": ["bad", "good"], "TABLE_SCHEMA": ["s", "s"]})
        with caplog.at_level("ERROR"):
            columns, names = db.get_columns_for_all_db_tables(tables)
        # The message used self.analysis, which this method never sets, so the
        # handler itself raised AttributeError before.
        assert names == ["bad", "good"]
        assert columns[0].empty and len(columns[1]) == 1
        assert "table 0 of 2: bad" in caplog.text
        assert "columns query failed" in caplog.text

    def test_a_failed_statistics_table_is_logged_with_its_cause(self, monkeypatch, caplog):
        db = Database({"server_type": "sqlite"})
        db.analysis = types.SimpleNamespace(
            tables=pd.DataFrame({"TABLE_NAME": ["t"], "TABLE_SCHEMA": ["s"]})
        )
        monkeypatch.setattr(db, "get_schema_statistics_class", lambda: None)

        def get_table_statistics(_name):
            raise RuntimeError("statistics query failed")

        monkeypatch.setattr(db, "get_table_statistics", get_table_statistics)
        with caplog.at_level("ERROR"):
            db.get_table_basic_statistics(["a"])
        assert "FAILURE DB table statistics for table 0 of 1: t" in caplog.text
        assert "statistics query failed" in caplog.text

    @pytest.mark.parametrize("password", ["synthetic-pw", "syn th/etic+pw"])
    def test_a_password_in_the_driver_error_is_not_logged(self, monkeypatch, caplog, password):
        # Driver errors can hold the whole DSN, with the password as given or URL-encoded.
        encoded = urllib.parse.quote_plus(password)
        db = Database({"server_type": "mssql", "password": password})
        db.analysis = types.SimpleNamespace(
            tables=pd.DataFrame({"TABLE_NAME": ["t"], "TABLE_SCHEMA": ["s"]})
        )
        monkeypatch.setattr(db, "get_schema_statistics_class", lambda: None)

        def fail(_name):
            try:
                raise ValueError(f"login failed: mssql://reader:{encoded}@db")
            except ValueError as cause:
                raise RuntimeError(f"query failed: PWD={password};") from cause

        monkeypatch.setattr(db, "get_table_columns", fail)
        monkeypatch.setattr(db, "get_table_statistics", fail)
        with caplog.at_level("ERROR"):
            db.get_columns_for_all_db_tables(db.analysis.tables)
            db.get_table_basic_statistics(["a"])
        assert caplog.text.count("query failed: PWD=***;") == 2
        assert caplog.text.count("login failed: mssql://reader:***@db") == 2
        assert password not in caplog.text and encoded not in caplog.text


class TestMssqlDriverFallback:
    def test_a_non_driver_error_is_not_retried_with_the_specific_driver(
        self, monkeypatch, caplog
    ):
        seen = []

        class FakeSQLAlchemyError(Exception):
            pass

        def create_engine(url, **_options):
            seen.append(url)
            raise RuntimeError("not a driver problem")

        monkeypatch.setitem(
            sys.modules, "sqlalchemy", types.SimpleNamespace(create_engine=create_engine)
        )
        monkeypatch.setitem(
            sys.modules,
            "sqlalchemy.exc",
            types.SimpleNamespace(SQLAlchemyError=FakeSQLAlchemyError),
        )
        db = Database(
            {
                "server_type": "mssql",
                "server": "db.example.internal",
                "database": "analytics",
                "user": "reader",
                "password": "synthetic",
            }
        )
        db.enable_connection_and_cursor()
        assert len(seen) == 1
        assert "MSSQL connection failed: not a driver problem" in caplog.text


class TestEnvelopeVersion:
    def test_a_missing_git_gives_no_sha(self, monkeypatch):
        def run(*_args, **_kwargs):
            raise FileNotFoundError("git")

        monkeypatch.setattr(subprocess, "run", run)
        assert envelope._git_sha_or_none() is None

    def test_a_git_timeout_gives_no_sha(self, monkeypatch):
        def run(*_args, **_kwargs):
            raise subprocess.TimeoutExpired("git", 5)

        monkeypatch.setattr(subprocess, "run", run)
        assert envelope._git_sha_or_none() is None

    def test_an_unexpected_git_error_is_raised(self, monkeypatch):
        def run(*_args, **_kwargs):
            raise RuntimeError("unexpected")

        monkeypatch.setattr(subprocess, "run", run)
        with pytest.raises(RuntimeError):
            envelope._git_sha_or_none()

    def test_an_uninstalled_package_has_no_version(self):
        version = envelope.code_version("no-such-package-280")
        assert version["package_version"] is None

    def test_an_unexpected_metadata_error_is_raised(self, monkeypatch):
        def version(_name):
            raise RuntimeError("broken metadata")

        monkeypatch.setattr(importlib.metadata, "version", version)
        with pytest.raises(RuntimeError, match="broken metadata"):
            envelope.code_version()


class TestLoggerFallback:
    def test_without_loguru_the_stdlib_shim_is_used(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "loguru", None)
        assert isinstance(logging_setup._make_logger(), logging_setup._StdlibLoggerShim)
