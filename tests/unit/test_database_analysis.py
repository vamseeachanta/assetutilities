# ABOUTME: Tests for the analysis, input and failure paths of common/database.py.
# ABOUTME: SQL scripts are small files in a temporary folder and run on in-memory SQLite.

import logging
import secrets
import sqlite3
import sys
import types

import pandas as pd
import pytest
import yaml
from assetutilities.common import database
from assetutilities.common.database import (
    Database,
    get_db_connection,
    get_db_properties_for_service,
)

STATISTICS = [
    "id",
    "SchemaName",
    "TableName",
    "ColumnName",
    "DataType",
    "StatisticsClassId",
    "StartTime",
    "EndTime",
    "Rows",
    "Minimum",
    "Maximum",
    "Average",
    "RMS",
    "StandardDeviation",
]
# SQLite calls its only schema "main".
SCRIPTS = {
    "tables_in_database.sql": (
        "select name as TABLE_NAME, 'main' as TABLE_SCHEMA from sqlite_master"
        " where name in ('readings', 'notes') order by name desc"
    ),
    "functions_in_database.sql": "select 'f' as name",
    "sql_version.sql": "select 'v1' as version",
    "get_all_records_from_table.sql": "select * from {}",
    "table_columns_info.sql": (
        "select name as \"Column Name\", type as \"Data type\""
        " from pragma_table_info(replace('{}', 'main.', ''))"
    ),
    "table_statistics.sql": (
        "select count({0}) as table_rows, min({0}) as minimum,"
        " max({0}) as maximum from {1}"
    ),
    "get_column_timetraces.sql": (
        "select {0}, {1} from {2} where {0} >= '{3}' and {0} < '{4}'"
    ),
    "get_table_statistics_by_table_name.sql": (
        "select * from saved_statistics where TableName = '{1}'"
    ),
}


@pytest.fixture
def db(tmp_path, monkeypatch):
    instance = Database({"server_type": "sqlite", "schema": "main"})
    instance.conn = sqlite3.connect(":memory:")
    instance.parse_dates = None
    pd.DataFrame(
        {
            "value": [1.0, 3.0, 8.0],
            "time": ["2020-01-01 00:10:00", "2020-01-01 00:50:00", "2020-01-01 02:30:00"],
        }
    ).to_sql("readings", instance.conn, index=False)
    pd.DataFrame({"note": ["b", "a"]}).to_sql("notes", instance.conn, index=False)
    pd.DataFrame({"StatisticsClassType": ["Time Range"], "StatisticsClassId": [7]}).to_sql(
        "StatisticsClass", instance.conn, index=False
    )
    for name, sql in SCRIPTS.items():
        (tmp_path / name).write_text(sql)
    monkeypatch.setattr(instance, "_sql_script_path", lambda name: str(tmp_path / name))
    instance.saved = []
    monkeypatch.setattr(
        instance, "save_to_db", lambda df, table: instance.saved.append((table, df))
    )
    yield instance
    instance.conn.close()


def _selected(**kinds):
    cfg = {
        "simple": False,
        "table_statistics": {"flag": False, "statistics_df_columns": STATISTICS},
        "timeline_statistics": {"flag": False},
    }
    cfg.update(kinds)
    return cfg


class TestAnalysis:
    def test_simple_analysis_describes_the_database(self, db):
        result = db.perform_analysis(_selected(simple=True))
        assert result["db_version_df"]["version"].tolist() == ["v1"]
        assert result["db_function_df"]["name"].tolist() == ["f"]
        assert result["column_df_array_tables"] == ["readings", "notes"]
        columns = result["table_column_df_array"][0]["Column Name"].tolist()
        assert columns == ["value", "time"]

    def test_table_statistics_are_saved_for_every_table(self, db):
        db.get_db_tables()
        cfg = {"flag": True, "statistics_df_columns": STATISTICS}
        assert db.perform_analysis(_selected(table_statistics=cfg)) == {}
        assert [table for table, _ in db.saved] == ["TableStatistics"] * 2
        readings = db.saved[0][1].set_index("ColumnName")
        assert readings.loc["value", ["Rows", "Minimum", "Maximum"]].tolist() == [3, 1, 8]
        assert readings["StatisticsClassId"].tolist() == [7, 7]

    def test_a_failing_table_does_not_stop_the_others(self, db, monkeypatch, caplog):
        db.get_db_tables()
        real = db.get_table_columns

        def broken(table):
            if table == "readings":
                raise RuntimeError("no access")
            return real(table)

        monkeypatch.setattr(db, "get_table_columns", broken)
        frames, names = db.get_columns_for_all_db_tables(db.analysis.tables)
        assert names == ["readings", "notes"]
        assert (len(frames[0]), len(frames[1])) == (0, 1)
        db.get_table_basic_statistics(STATISTICS)
        assert [df["TableName"].iloc[0] for _, df in db.saved] == ["notes"]

    def test_extreme_events_are_returned_with_their_settings(self, db, monkeypatch):
        monkeypatch.setattr(db, "perform_extreme_event_analysis", lambda cfg: ["frame"])
        events = {"flag": True, "sets": []}
        assert db.perform_analysis(_selected(extreme_events=events)) == {
            "cfg_extreme_events": events,
            "extreme_events_df_array": ["frame"],
        }


class TestTimeline:
    CFG = {
        "flag": True,
        "schema": "main",
        "time_interval_in_hours": 1,
        "sets": [{"table": "readings", "columns": ["value"], "time": "time"}],
    }

    @pytest.fixture
    def saved_statistics(self, db):
        def save(columns):
            frame = pd.DataFrame(columns, columns=["ColumnName", "Minimum", "Maximum"])
            frame.insert(0, "TableName", "readings")
            frame.to_sql("saved_statistics", db.conn, index=False)

        return save

    @pytest.mark.parametrize("report", ["events", "aligned"])
    def test_saved_timeline_feeds_reports(self, db, saved_statistics, report):
        db.conn.execute("update StatisticsClass set StatisticsClassId = 2")
        first, last = "2020-01-01 09:00:00", "2020-01-01 10:00:00"
        db.conn.executemany("insert into readings values (?, ?)", [(9, first), (100, last)])
        saved_statistics([["time", first, last]])
        db.get_timeline_statistics(self.CFG, STATISTICS)
        ((_, frame),) = db.saved
        db.stats = frame.copy()
        db.stats["Maximum"] = db.stats["Maximum"].astype(str)
        cfg = {"df": "stats", "table_name": "readings", "statistic": "Maximum"}
        if report == "events":
            cfg.update(column_name="value", number_of_events=1, related_quantities=[])
            (events,) = db.perform_extreme_event_analysis({"sets": [cfg]})
            assert events["value_Maximum"].tolist() == [100]
        else:
            aligned = db.prepare_input_statistics(dict(cfg, x=["StartTime"], y=["value"]))
            assert aligned["value"].tolist() == [9, 100]

    def test_time_column_may_stand_anywhere(self, db, saved_statistics):
        # The limits were read from row 0, so this stopped unless time came first.
        first, last = "2020-01-01 00:10:00", "2020-01-01 02:30:00"
        saved_statistics([["value", "1", "8"], ["time", first, last]])
        db.perform_analysis(_selected(timeline_statistics=self.CFG))
        ((table, frame),) = db.saved
        assert table == "TableStatistics"
        # Hours 0 and 2 hold readings; hour 1 has none and gets no row.
        assert frame["Rows"].tolist() == [2, 1]
        assert frame["Average"].tolist() == [2, 8]
        assert frame["StartTime"].tolist() == [
            pd.Timestamp("2020-01-01 00:00"),
            pd.Timestamp("2020-01-01 02:00"),
        ]
        assert frame["StandardDeviation"].iloc[0] == pytest.approx(2**0.5)

    @pytest.mark.parametrize(
        "rows",
        [
            [],
            [["time", "2021-05-01 00:00:00", "2021-05-01 00:00:00"]],
            [["value", "1", "8"]],
        ],
        ids=["no statistics", "no readings in range", "no time column"],
    )
    def test_nothing_is_saved_without_usable_statistics(self, db, saved_statistics, rows):
        saved_statistics(rows)
        db.get_timeline_statistics(self.CFG, STATISTICS)
        assert db.saved == []


class TestInputData:
    def test_every_kind_of_set_becomes_an_attribute(self, db, monkeypatch):
        monkeypatch.setattr(db, "enable_connection_and_cursor", lambda: None)
        count = "select count(*) as n from {}"
        sets = [
            {"label": "table", "schema": "main", "table_name": "notes", "column_name": None},
            {
                "label": "script",
                "query": {
                    "filename": "get_all_records_from_table.sql",
                    "arguments": ["notes"],
                },
            },
            {"label": "args", "query": {"sql": count, "arg_array": ["readings"]}},
            {"label": "plain", "query": {"sql": "select 1 as one"}},
            {"label": "none", "query": {}},
        ]
        db.get_input_data({"source": "db", "sets": sets})
        assert db.input_data_table["note"].tolist() == ["b", "a"]
        assert db.input_data_script["note"].tolist() == ["b", "a"]
        assert db.input_data_args["n"].tolist() == [3]
        assert db.input_data_plain["one"].tolist() == [1]
        assert db.input_data_none.empty

    def test_failures_are_reported_without_the_password(self, monkeypatch, caplog):
        value = secrets.token_hex(8)
        instance = Database({"password": value})

        def refuse():
            raise ConnectionError(f"refused for {value}")

        monkeypatch.setattr(instance, "enable_connection_and_cursor", refuse)
        caplog.set_level(logging.INFO)
        instance.get_input_data({"source": "file"})
        instance.get_input_data({"source": "db"})
        assert "refused for" in caplog.text
        assert value not in caplog.text
        assert not hasattr(instance, "input_data_table")


class TestConnection:
    def test_a_refused_connection_gives_false(self, monkeypatch):
        def refuse(self):
            raise ConnectionError("refused")

        monkeypatch.setattr(Database, "enable_connection_and_cursor", refuse)
        connection, status = get_db_connection({"server": "db.example.internal"})
        assert status is False
        assert connection.server == "db.example.internal"

    def test_access_file_uses_the_configured_path(self, monkeypatch):
        seen = []
        sqlalchemy = types.SimpleNamespace(create_engine=None)
        monkeypatch.setitem(sys.modules, "sqlalchemy", sqlalchemy)
        for name in ("pyodbc", "pypyodbc"):
            module = types.SimpleNamespace(
                connect=lambda text, name=name: seen.append((name, text)) or name
            )
            monkeypatch.setitem(sys.modules, name, module)
        instance = Database({"server_type": "accdb", "database": "C:/data/wells.accdb"})
        instance.enable_connection_and_cursor()
        assert instance.conn == "pypyodbc"
        assert all(r"DBQ=C:\data\wells.accdb;" in text for _, text in seen)

    @pytest.mark.parametrize("environment", [None, "production"])
    def test_service_settings_follow_the_environment(
        self, tmp_path, monkeypatch, environment
    ):
        (tmp_path / "common").mkdir()
        (tmp_path / "data").mkdir()
        services = {
            "wells": {"database": "wells"},
            "common": {"stage": {"server": "s"}, "production": {"server": "p"}},
        }
        (tmp_path / "data" / "database.yml").write_text(yaml.safe_dump(services))
        monkeypatch.setattr(database, "__file__", str(tmp_path / "common" / "x.py"))
        monkeypatch.delenv("environment", raising=False)
        if environment:
            monkeypatch.setenv("environment", environment)
        assert get_db_properties_for_service("wells") == {
            "database": "wells",
            "server": "p" if environment else "s",
        }


def test_table_analysis_queries_accept_missing_scripts(db, tmp_path, caplog):
    for path in tmp_path.glob("*.sql"):
        path.unlink()
    db.schema = "main"
    assert db.get_db_tables() is None
    assert db.get_db_functions() is None
    assert db.get_schema_statistics_class() is None
    assert db.get_table_statistics_from_db("readings") is None
    assert db.get_table_columns("readings") is None
    assert db.get_table_column_statistics("readings", "value", "REAL") is None
    trace = ("readings", "value", "REAL", "2020", "2021", "time")
    assert db.get_table_column_time_traces(*trace) is None
    assert db.get_input_data_set("readings") is None


def test_only_chosen_columns_are_summarised(db):
    db.table_statistics = pd.DataFrame(columns=STATISTICS)
    db.StatisticsClass_df = db.get_schema_statistics_class()
    db.get_table_statistics("readings", ["value"])
    assert db.table_statistics["ColumnName"].tolist() == ["value"]


def test_a_failed_statement_is_logged_not_raised(db, caplog):
    assert db.executeQueryWithParameters("select * from {}", ["absent"]) is None
    db.engine = None
    db.executeNoDataQuery("delete from {}", ["absent"])
