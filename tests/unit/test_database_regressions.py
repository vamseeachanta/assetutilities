# ABOUTME: Regression and branch tests for common/database.py that need no database server.
# ABOUTME: Drivers are faked; pandas writes go to an in-memory SQLite connection.

import sqlite3
import sys
import types

import numpy as np
import pandas as pd
import pytest
from assetutilities.common.database import Database, get_db_connection

# Synthetic, non-secret. Contains characters that URL-encoding changes.
FAKE_PASSWORD = "n0t/a real+password"


def properties(server_type, **extra):
    return {
        "server_type": server_type,
        "server": "db.example.internal",
        "database": "analytics",
        "user": "reader",
        "password": FAKE_PASSWORD,
        "port": 5432,
        **extra,
    }


class FakeSQLAlchemyError(Exception):
    """Stands in for sqlalchemy.exc.SQLAlchemyError (sqlalchemy is optional)."""


class FakeEngine:
    def connect(self):
        return "connection"


@pytest.fixture
def drivers(monkeypatch):
    """Install fake drivers; ``drivers.error`` makes create_engine fail."""
    state = types.SimpleNamespace(error=None, urls=[])

    def create_engine(url, **_options):
        state.urls.append(url)
        if state.error is not None:
            raise state.error
        return FakeEngine()

    fakes = {
        "sqlalchemy": types.SimpleNamespace(create_engine=create_engine),
        "sqlalchemy.exc": types.SimpleNamespace(SQLAlchemyError=FakeSQLAlchemyError),
        "psycopg2": types.SimpleNamespace(Error=RuntimeError),
        "pyodbc": types.SimpleNamespace(),
        "pymongo": types.SimpleNamespace(
            MongoClient=lambda: types.SimpleNamespace(
                admin=types.SimpleNamespace(command=lambda _name: {"ok": 1})
            )
        ),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)
    return state


class TestConnectionStatus:
    @pytest.mark.parametrize("server_type", ["postgresql", "mssql"])
    def test_success(self, drivers, server_type):
        dbe, connected = get_db_connection(properties(server_type))
        assert connected is True
        assert dbe.conn == "connection"
        assert dbe.set_up_db_connection({}) is True

    @pytest.mark.parametrize("server_type", ["postgresql", "mssql", "mongodb"])
    def test_driver_failure_is_not_reported_as_success(self, drivers, server_type):
        drivers.error = RuntimeError("unreachable")
        dbe, connected = get_db_connection(properties(server_type))
        assert connected is False
        assert dbe.set_up_db_connection({}) is False

    @pytest.mark.parametrize("server_type", ["postgresql", "mssql"])
    def test_driver_error_never_logs_the_password(self, drivers, caplog, server_type):
        from urllib.parse import quote_plus

        secrets = [FAKE_PASSWORD, quote_plus(FAKE_PASSWORD)]
        drivers.error = RuntimeError(f"bad url {secrets[0]} / {secrets[1]}")
        with caplog.at_level("DEBUG"):
            get_db_connection(properties(server_type))
        assert "bad url" in caplog.text
        assert not any(secret in caplog.text for secret in secrets)

    def test_raised_error_is_redacted_too(self, monkeypatch, caplog):
        def fail(_self):
            raise RuntimeError(f"bad {FAKE_PASSWORD}")

        monkeypatch.setattr(Database, "enable_connection_and_cursor", fail)
        assert get_db_connection(properties("postgresql"))[1] is False
        assert "bad ***" in caplog.text
        assert FAKE_PASSWORD not in caplog.text

    def test_generic_mssql_driver_falls_back_to_the_specific_one(self, drivers, monkeypatch):
        seen = []

        def create_engine(url, **_options):
            seen.append(url)
            if len(seen) == 1:
                raise FakeSQLAlchemyError("no generic driver")
            return FakeEngine()

        monkeypatch.setattr(sys.modules["sqlalchemy"], "create_engine", create_engine)
        assert get_db_connection(properties("mssql"))[1] is True
        assert "ODBC+Driver+13" in seen[1]

    def test_trusted_mssql_connection_has_no_credentials(self, drivers):
        assert get_db_connection(properties("mssql", user=None))[1] is True
        assert "Trusted_Connection" in drivers.urls[0]
        assert "Pwd" not in drivers.urls[0]

    def test_explicit_connection_string_is_used(self, drivers):
        cfg = properties("postgresql", connection_string="postgresql://x/y")
        assert get_db_connection(cfg)[1] is True
        assert drivers.urls == ["postgresql://x/y"]

    def test_access_failure_is_raised(self, drivers, monkeypatch):
        def connect(_text):
            raise RuntimeError("no driver")

        monkeypatch.setitem(sys.modules, "pyodbc", types.SimpleNamespace(connect=connect))
        with pytest.raises(ConnectionError, match="no driver"):
            Database(properties("accdb")).enable_connection_and_cursor()


@pytest.fixture
def db():
    """A Database whose engine and connection are one in-memory SQLite database."""
    instance = Database({"server_type": "sqlite"})
    instance.engine = instance.conn = sqlite3.connect(":memory:")
    instance.parse_dates = None
    yield instance
    instance.conn.close()


def test_upsert_preserves_nanosecond_key(db):
    original = 1767225600000000000
    db.conn.execute("CREATE TABLE samples (id INTEGER PRIMARY KEY, load REAL)")
    db.conn.execute("INSERT INTO samples VALUES (?, 15)", (original,))
    sql, params = db.build_upsert_statement(
        pd.DataFrame({"id": [original + 100], "load": [100.5]}),
        {"table_name": "samples", "primary_key": "id"},
    )
    db.conn.execute(sql, params)
    assert db.conn.execute("SELECT * FROM samples ORDER BY id").fetchall() == [
        (original, 15),
        (original + 100, 100.5),
    ]


class TestSaveToDb:
    def rows(self, db, table="t"):
        return pd.read_sql_query(f"select * from {table}", db.conn)

    @pytest.mark.parametrize("if_exists", ["replace", "append"])
    def test_every_chunk_is_kept(self, db, monkeypatch, if_exists):
        pd.DataFrame({"a": [99]}).to_sql("t", db.conn, index=False)
        monkeypatch.setattr(Database, "SAVE_CHUNK_ROWS", 2)
        db.save_to_db(pd.DataFrame({"a": range(5)}), "t", if_exists=if_exists)
        old = [99] if if_exists == "append" else []
        assert self.rows(db)["a"].tolist() == old + [0, 1, 2, 3, 4]

    def test_fail_still_refuses_an_existing_table(self, db, monkeypatch):
        pd.DataFrame({"a": [99]}).to_sql("t", db.conn, index=False)
        monkeypatch.setattr(Database, "SAVE_CHUNK_ROWS", 2)
        with pytest.raises(ValueError, match="already exists"):
            db.save_to_db(pd.DataFrame({"a": range(5)}), "t", if_exists="fail")
        assert self.rows(db)["a"].tolist() == [99]

    def test_empty_frame_writes_nothing(self, db):
        db.save_to_db(pd.DataFrame({"a": []}), "t")
        assert db.conn.execute("select count(*) from sqlite_master").fetchone() == (0,)

    @pytest.mark.parametrize(
        ("arguments", "columns"),
        [
            ({}, ["a"]),
            ({"index": True}, ["index", "a"]),
            ({"cfg": {"index": True, "index_label": "row"}}, ["row", "a"]),
        ],
    )
    def test_index_option(self, db, arguments, columns):
        db.save_to_db(pd.DataFrame({"a": [1]}), "t", **arguments)
        assert self.rows(db).columns.tolist() == columns

    @pytest.mark.parametrize("exists", [True, False])
    def test_pre_conditions_run_only_for_an_existing_table(self, db, monkeypatch, exists):
        inspected, executed = [], []

        def has_table(name, schema=None):
            inspected.append((name, schema))
            return exists

        inspector = types.SimpleNamespace(has_table=has_table)
        monkeypatch.setitem(
            sys.modules, "sqlalchemy", types.SimpleNamespace(inspect=lambda _engine: inspector)
        )
        monkeypatch.setattr(
            db, "executeQueryWithParameters", lambda query, arg_array: executed.append(query)
        )
        cfg = {
            "table_name": "t",
            "pre_conditions": {"flag": True, "sets": [{"sql": "delete", "arg_array": []}]},
        }
        db.save_to_db(pd.DataFrame({"a": [1]}), cfg=cfg)
        assert inspected == [("t", None)]
        assert executed == (["delete"] if exists else [])

    def test_application_data_sets(self, db):
        cfg = types.SimpleNamespace(
            save_data={
                "sets": [
                    {"attribute": "frame", "table_name": "t"},
                    {"attribute": "nothing", "table_name": "u"},
                ]
            }
        )
        app = types.SimpleNamespace(cfg=cfg, frame=pd.DataFrame({"a": [1]}), nothing=None)
        db.save_application_data(app)
        assert self.rows(db)["a"].tolist() == [1]


class TestQueries:
    @pytest.mark.parametrize(
        ("arguments", "expected"),
        [
            ([], "exec dbo.p"),
            (["x"], "exec dbo.p 'x'"),
            ([5], "exec dbo.p 5"),
            (["O'Brien", 2, None], "exec dbo.p 'O''Brien', 2, NULL"),
        ],
    )
    def test_stored_procedure_arguments(self, db, monkeypatch, arguments, expected):
        queries = []
        monkeypatch.setattr(pd, "read_sql_query", lambda query, _conn: queries.append(query))
        db.get_df_from_stored_procedure("p", arguments)
        assert queries == [expected]

    @pytest.mark.parametrize("count", [0, 1, 5, 9])
    def test_any_number_of_script_arguments(self, db, tmp_path, count):
        columns = ", ".join(f"{{}} as c{i}" for i in range(count)) or "'{}' as c0"
        script = tmp_path / "q.sql"
        script.write_text(f"select {columns}")
        df = db.executeScriptsFromFile(str(script), list(range(count)))
        assert df.iloc[0].tolist() == (list(range(count)) or ["{}"])
        df = db.executeQueryWithParameters(f"select {columns}", list(range(count)))
        assert df.iloc[0].tolist() == (list(range(count)) or ["{}"])

    def test_failed_query_is_logged_and_gives_none(self, db, caplog):
        assert db.executeQueryWithParameters("select nonsense") is None
        assert "Command skipped" in caplog.text

    def test_plain_query(self, db):
        assert db.get_df_from_query("select 1 as a")["a"].tolist() == [1]

    def test_scripts_are_found_below_the_working_directory(self, db, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        folder = tmp_path / "data_manager" / "data" / "sqlite" / "definitions" / "functions"
        folder.mkdir(parents=True)
        for name in ("sql_version", "tables_in_database", "functions_in_database"):
            (folder / f"{name}.sql").write_text(f"select '{name}' as a")
        (folder / "get_all_records_from_table.sql").write_text("select '{}' as a")
        assert db.get_db_version()["a"].tolist() == ["sql_version"]
        assert db.get_db_tables()["a"].tolist() == ["tables_in_database"]
        assert db.get_db_functions()["a"].tolist() == ["functions_in_database"]
        db.schema = "s"
        assert db.get_input_data_set("t")["a"].tolist() == ["s.t"]
        assert db.get_schema_statistics_class()["a"].tolist() == ["s.StatisticsClass"]
        (folder / "table_columns_info.sql").write_text("select '{}' as a")
        tables = pd.DataFrame({"TABLE_NAME": ["t", "u"], "TABLE_SCHEMA": ["s", "w"]})
        columns, names = db.get_columns_for_all_db_tables(tables)
        assert names == ["t", "u"]
        assert [frame["a"].tolist() for frame in columns] == [["s.t"], ["w.u"]]

    def test_missing_scripts_are_logged(self, db, tmp_path, monkeypatch, caplog):
        monkeypatch.chdir(tmp_path)
        db.schema = "s"
        assert db.get_db_version() is None
        assert db.get_db_tables() is None
        assert db.get_db_functions() is None
        assert db.get_input_data_set("t") is None
        assert db.get_table_statistics_from_db("t") is None
        assert db.get_table_columns("t") is None
        assert db.get_table_column_statistics("t", "c", "float") is None
        assert db.get_table_column_time_traces("t", "c", "float", 0, 1, "time") is None
        assert caplog.text.count("Not a valid filename") == 8

    def test_input_data_sets_become_attributes(self, db):
        db.get_input_data_from_db(
            {
                "sets": [
                    {"label": "plain", "query": {"sql": "select 1 as a"}},
                    {"label": "args", "query": {"sql": "select {} as a", "arg_array": [2]}},
                    {"label": "none", "query": {}},
                ]
            }
        )
        assert db.input_data_plain["a"].tolist() == [1]
        assert db.input_data_args["a"].tolist() == [2]
        assert db.input_data_none.empty


class TestTableStatistics:
    COLUMNS = [f"c{i}" for i in range(14)]

    @pytest.fixture
    def tables(self, db, monkeypatch):
        """Fake the externally kept SQL scripts for one table with two columns."""
        db.schema = "s"
        db.analysis["tables"] = pd.DataFrame({"TABLE_NAME": ["t"], "TABLE_SCHEMA": ["s"]})
        saved = []
        columns = pd.DataFrame({"Column Name": ["time", "v"], "Data type": ["text", "float"]})
        classes = pd.DataFrame(
            {"StatisticsClassType": ["Time Range"], "StatisticsClassId": [2]}
        )
        summary = pd.DataFrame({"table_rows": [3], "minimum": [1], "maximum": [5]})
        monkeypatch.setattr(db, "get_table_columns", lambda _table: columns)
        monkeypatch.setattr(db, "get_schema_statistics_class", lambda: classes)
        monkeypatch.setattr(db, "get_table_column_statistics", lambda *_args: summary)
        monkeypatch.setattr(db, "save_to_db", lambda df, name: saved.append((name, df)))
        return saved

    def test_every_column_is_summarised(self, db, tables):
        db.get_table_basic_statistics(self.COLUMNS)
        ((name, frame),) = tables
        assert name == "TableStatistics"
        assert frame["c3"].tolist() == ["time", "v"]
        assert frame[["c8", "c9", "c10"]].values.tolist() == [[3, 1, 5]] * 2

    @pytest.mark.parametrize(
        ("chosen", "expected"), [(None, ["time", "v"]), (["v"], ["v"])]
    )
    def test_one_table_is_summarised_without_saving(self, db, tables, chosen, expected):
        frame = db.get_db_table_analysis_outputs("t", self.COLUMNS, chosen)
        assert frame["c3"].tolist() == expected
        assert frame[["c2", "c8", "c9", "c10"]].values.tolist() == [["t", 3, 1, 5]] * len(
            expected
        )
        assert tables == []

    def test_timeline_is_split_into_intervals(self, db, tables, monkeypatch):
        whole = pd.DataFrame(
            {
                "ColumnName": ["time"],
                "Minimum": ["2020-01-01 00:10"],
                "Maximum": ["2020-01-01 01:50"],
            }
        )
        intervals = []

        def traces(_table, column, _type, start, end, _time):
            intervals.append((start.hour, end.hour))
            return pd.DataFrame({column: [1.0, 3.0]})

        monkeypatch.setattr(db, "get_table_statistics_from_db", lambda _table: whole)
        monkeypatch.setattr(db, "get_table_column_time_traces", traces)
        cfg = {
            "schema": "s",
            "time_interval_in_hours": 1,
            "sets": [{"table": "t", "columns": ["v"], "time": "time"}],
        }
        db.get_timeline_statistics(cfg, self.COLUMNS)
        assert intervals == [(0, 1), (1, 2)]
        ((_name, frame),) = tables
        assert frame["c11"].tolist() == [2.0, 2.0]  # mean of each interval

    @pytest.mark.parametrize("last", ["09:30", "09:45"])
    def test_last_half_hour(self, db, tables, monkeypatch, last):
        times = ["2020-01-01 09:05", f"2020-01-01 {last}"]
        whole = pd.DataFrame([dict(ColumnName="time", Minimum=times[0], Maximum=times[1])])
        readings = pd.DataFrame({"v": [10, 100]}, index=pd.to_datetime(times))

        def traces(_table, column, _type, start, end, _time):
            return readings[(readings.index >= start) & (readings.index < end)]

        monkeypatch.setattr(db, "get_table_statistics_from_db", lambda _table: whole)
        monkeypatch.setattr(db, "get_table_column_time_traces", traces)
        cfg = {
            "schema": "s",
            "time_interval_in_hours": 0.5,
            "sets": [{"table": "t", "columns": ["v"], "time": "time"}],
        }
        db.get_timeline_statistics(cfg, self.COLUMNS)
        ((_name, frame),) = tables
        assert frame["c10"].tolist() == [10, 100]


def statistics(column, values, table="t"):
    return [
        {
            "TableName": table,
            "StatisticsClassId": 2,
            "ColumnName": column,
            "ColumnDataType": "float",
            "StartTime": f"2020-01-0{day}",
            "EndTime": f"2020-01-0{day + 1}",
            "Maximum": str(value),
        }
        for day, value in enumerate(values, start=1)
    ]


def largest_load(db, rows, related=None, count=2):
    db.stats = pd.DataFrame(rows)
    setting = {
        "df": "stats",
        "table_name": "t",
        "column_name": "load",
        "statistic": "Maximum",
        "number_of_events": count,
        "related_quantities": [] if related is None else [
            {"table_name": "w", "column_name": related, "statistic": "Maximum"}
        ],
    }
    return db.perform_extreme_event_analysis({"sets": [setting]})[0]


class TestExtremeEvents:
    @pytest.mark.parametrize("encode,gap", [(int, None), (str, np.nan), (np.int64, " NaN ")])
    def test_integer_gap_preserves_event_and_related_load(self, db, encode, gap):
        midnight = pd.Timestamp("2026-01-01")
        times = pd.date_range("2025-12-31 23:00", periods=4, freq="h")
        readings = [midnight.value - 100, midnight.value]
        stamps = statistics("time_ns", [*readings, gap])
        loads = statistics("load", [5, 55, 9])
        values = [encode(value) for value in readings] + [gap]
        for i, (stamp, load, value) in enumerate(zip(stamps, loads, values)):
            stamp.update(ColumnDataType="INT8", Maximum=value)
            for row in (stamp, load):
                row.update(StartTime=times[i], EndTime=times[i + 1])
        db.stats = pd.DataFrame(stamps + loads)
        cfg = {"df": "stats", "table_name": "t", "statistic": "Maximum"}
        setting = {
            **cfg, "column_name": "time_ns", "number_of_events": np.int32(1),
            "related_quantities": [{**cfg, "column_name": "load"}],
        }
        (events,) = db.perform_extreme_event_analysis({"sets": [setting]})
        assert events["load_Maximum"].tolist() == [55]
        assert events["StartTime"].tolist() == [midnight]
        assert events["time_ns_Maximum"].tolist() == [midnight.value]

        report = db.prepare_input_statistics({**cfg, "x": ["StartTime"], "y": ["time_ns"]})
        assert report["time_ns"][:2].tolist() == readings
        assert pd.isna(report.loc[2, "time_ns"])

    @pytest.mark.parametrize("offset", ["Z", "-06:00"])
    def test_absent_quantity_preserves_start_timezone(self, db, offset):
        start = "2020-01-01T00:00:00" + offset
        db.stats = pd.DataFrame(statistics("load", [100])).drop(columns="EndTime")
        db.stats["StartTime"] = start
        cfg = {
            "df": "stats", "table_name": "t", "statistic": "Maximum",
            "x": ["StartTime"], "y": ["load", "wind"],
        }
        report = db.prepare_input_statistics(cfg)
        assert report.columns.tolist() == ["StartTime", "load", "wind"]
        assert report["StartTime"].dt.tz == pd.Timestamp(start).tz
        assert report["StartTime"].tolist() == [pd.Timestamp(start)]
        assert report["load"].tolist() == [100]
        assert report["wind"].isna().all()

    @pytest.mark.parametrize("bad", [
        False, np.bool_(True), np.ma.masked, np.nan, None, np.timedelta64(1, "ns"),
        np.datetime64("2020-01-01"), 1j, "bad",
    ])
    @pytest.mark.parametrize("field", ["temp_df", "data_set_cfg"])
    def test_invalid_report_argument(self, db, bad, field):
        args = {
            "temp_df": pd.DataFrame(statistics("load", [100])),
            "data_set_cfg": {"x": ["StartTime"], "y": ["load"], "statistic": "Maximum"},
        }
        args[field] = bad
        with pytest.raises(ValueError, match=f"{field} requires"):
            db.format_table_statistics_df(**args)

    @pytest.mark.parametrize("field", ["x", "y", "statistic"])
    @pytest.mark.parametrize("bad", [
        False, np.bool_(True), np.ma.masked, np.nan, None, np.timedelta64(1, "ns"),
        np.datetime64("2020-01-01"), 1j, " ",
    ])
    def test_invalid_report_field(self, db, field, bad):
        cfg = {"x": ["StartTime"], "y": ["load"], "statistic": "Maximum"}
        cfg[field] = bad if field == "statistic" else [bad]
        with pytest.raises(ValueError, match=field):
            db.format_table_statistics_df(pd.DataFrame(statistics("load", [100])), cfg)

    @pytest.mark.parametrize("bound", ["StartTime", "EndTime"])
    @pytest.mark.parametrize("partial", ["2020-01", "2020", "09:30", "January 2020"])
    def test_partial_date_cannot_match(self, db, bound, partial):
        rows = statistics("load", [100]) + statistics("wind", [55], "w")
        rows[1][bound] = partial
        with pytest.raises(ValueError, match=bound):
            largest_load(db, rows, "wind")

    @pytest.mark.parametrize("gap", ["NAN", " NaN ", "\tnAn\n"])
    def test_nan_text_is_a_gap(self, db, gap):
        rows = statistics("load", [-20, gap])
        events = largest_load(db, rows, count=np.int32(1))
        assert events["load_Maximum"].tolist() == [-20]
        assert largest_load(db, rows[1:]).empty
        rows[1]["Maximum"] = " NaN? "
        with pytest.raises(ValueError, match="Maximum"):
            largest_load(db, rows)

    @pytest.mark.parametrize("repeated", ["100", np.int32(100), np.nan, None])
    def test_repeated_report_readings_align_once(self, db, repeated):
        load = statistics("load", [100])[0]
        rows = [dict(load, Maximum=repeated), load] + statistics("wind", [5, 55])
        db.stats = pd.DataFrame(rows)
        cfg = {
            "df": "stats", "table_name": "t", "statistic": "Maximum",
            "x": ["StartTime", "EndTime"], "y": ["load", "wind", "absent"],
        }
        report = db.prepare_input_statistics(cfg)
        assert report["StartTime"].dt.day.tolist() == [1, 2]
        assert report["EndTime"].dt.day.tolist() == [2, 3]
        assert report["wind"].tolist() == [5, 55]
        assert report.loc[0, "load"] == 100 and pd.isna(report.loc[1, "load"])
        assert report["absent"].isna().all()

    @pytest.mark.parametrize("with_end", [True, False])
    def test_conflicting_report_readings(self, db, with_end):
        load = statistics("load", [100])[0]
        if not with_end:
            del load["EndTime"]
        db.stats = pd.DataFrame([load, dict(load, Maximum="101")])
        cfg = {
            "df": "stats", "table_name": "t", "statistic": "Maximum",
            "x": ["StartTime"], "y": ["load"],
        }
        with pytest.raises(ValueError, match="Conflicting.*load"):
            db.prepare_input_statistics(cfg)

    @pytest.mark.parametrize("bound", ["StartTime", "EndTime"])
    @pytest.mark.parametrize("extra_wind", [False, True])
    def test_missing_bounds_cannot_match(self, db, bound, extra_wind):
        rows = statistics("load", [100]) + statistics("wind", [55, 5], "w")
        rows[0][bound] = rows[1][bound] = None
        with pytest.raises(ValueError, match=bound):
            largest_load(db, rows if extra_wind else rows[:2], "wind")

    @pytest.mark.parametrize("bad", [
        np.nan, pd.NaT, np.ma.masked, False, np.bool_(True), np.int32(1),
        np.timedelta64(1, "ns"), 1j, "", "NaT", "not a time",
    ])
    def test_invalid_related_bound_is_rejected(self, db, bad):
        rows = statistics("load", [100]) + statistics("wind", [55], "w")
        rows[1]["EndTime"] = bad
        with pytest.raises(ValueError, match="EndTime"):
            largest_load(db, rows, "wind")

    def test_absent_bound_column_is_rejected(self, db):
        rows = statistics("load", [100])
        del rows[0]["EndTime"]
        with pytest.raises(ValueError, match="EndTime"):
            largest_load(db, rows)

    @pytest.mark.parametrize("reverse", [False, True])
    @pytest.mark.parametrize("mixed", ["both", "StartTime", "EndTime"])
    def test_mixed_offsets_cannot_change_event_matches(self, db, reverse, mixed):
        load = statistics("load", [9, 100])
        wind = dict(load[1], TableName="w", ColumnName="wind", Maximum="5")
        other = dict(wind, Maximum="55")
        for bound in ("StartTime", "EndTime"):
            for row in (*load, wind, other):
                row[bound] += "T00:00:00"
            if mixed in ("both", bound):
                load[0][bound] += "-06:00"
                other[bound] += "-06:00"
        if reverse:
            load.reverse()
        with pytest.raises(ValueError, match="timezone"):
            largest_load(db, load + [wind, other], "wind", count=np.int32(1))

    @pytest.mark.parametrize("repeated", [5, 55])
    def test_unselected_repeated_wind(self, db, repeated):
        wind = statistics("wind", [5, 55], "w")
        rows = statistics("load", [100]) + wind + [dict(wind[1], Maximum=str(repeated))]
        events = largest_load(db, rows, "wind")
        assert events[["load_Maximum", "wind_Maximum"]].values.tolist() == [[100, 5]]

    def test_appending_same_statistics_does_not_displace_next_event(self, db):
        rows = statistics("load", [100, 90]) + statistics("wind", [5, 6], "w")
        events = largest_load(db, rows + rows, "wind", count=np.int32(2))
        assert events[["load_Maximum", "wind_Maximum"]].values.tolist() == [
            [100, 5], [90, 6]
        ]

    @pytest.mark.parametrize("index,field", [(0, "load_Maximum"), (1, "wind_Maximum")])
    def test_conflicting_event_values(self, db, index, field):
        rows = statistics("load", [100]) + statistics("wind", [5], "w")
        rows.append(dict(rows[index], Maximum="55"))
        with pytest.raises(ValueError, match=f"Conflicting.*{field}"):
            largest_load(db, rows, "wind")

    @pytest.mark.parametrize("bad", [
        True, np.bool_(False), np.ma.masked, np.nan, None, np.inf, -1, 1.5,
        np.timedelta64(1, "ns"), np.datetime64("2020-01-01"), 1j, "bad",
    ])
    def test_invalid_event_count(self, db, bad):
        with pytest.raises(ValueError, match="number_of_events"):
            largest_load(db, statistics("load", [100]), count=bad)

    @pytest.mark.parametrize("bad", [
        True, np.bool_(False), np.ma.masked, np.inf, np.timedelta64(1, "ns"),
        np.datetime64("2020-01-01"), 1j, "bad",
    ])
    def test_invalid_numeric_observation(self, db, bad):
        rows = statistics("load", [100])
        rows[0]["Maximum"] = bad
        with pytest.raises(ValueError, match="Maximum"):
            largest_load(db, rows)

    def test_missing_readings_do_not_conflict_with_an_observation(self, db):
        rows = statistics("load", [-20]) + statistics("wind", [5], "w")
        missing = [dict(row, Maximum=None) for row in rows]
        assert largest_load(db, missing, "wind").empty
        events = largest_load(db, missing + rows, "wind")
        assert events[["load_Maximum", "wind_Maximum"]].values.tolist() == [[-20, 5]]

    def test_all_missing_column_never_ranks_a_datetime_sentinel(self, db):
        rows = statistics("load", [pd.NaT, pd.NaT])
        for row in rows:
            row["Maximum"] = pd.NaT
        assert largest_load(db, rows).empty

    def test_same_quantity_in_two_tables(self, db):
        rows = statistics("load", [100, 90]) + statistics("load", [12, 22], "w")
        events = largest_load(db, rows, "load")
        assert events["t.load_Maximum"].tolist() == [100, 90]
        assert events["w.load_Maximum"].tolist() == [12, 22]

    def test_statistics_align_by_time(self, db):
        rows = statistics("load", [100, 200]) + statistics("wind", [0, 12, 30])[1:]
        cfg = {"x": ["StartTime"], "y": ["load", "wind"], "statistic": "Maximum"}
        frame = db.format_table_statistics_df(pd.DataFrame(rows), cfg)
        assert frame["StartTime"].dt.day.tolist() == [1, 2, 3]
        assert frame.loc[1, ["load", "wind"]].tolist() == [200, 12]
        assert pd.isna(frame.loc[0, "wind"]) and pd.isna(frame.loc[2, "load"])

    def test_missing_values_never_rank(self, db):
        rows = statistics("load", [-20, 0])
        rows[1]["Maximum"] = float("nan")
        events = largest_load(db, rows)
        assert events["load_Maximum"].tolist() == [-20]
        cfg = {"x": ["StartTime"], "y": ["load"], "statistic": "Maximum"}
        assert pd.isna(db.format_table_statistics_df(db.stats, cfg).loc[1, "load"])

    @pytest.mark.parametrize("dtype", ["FLOAT8", "INT8", "float4", "int2", "int4"])
    def test_numeric_alias_ranking(self, db, dtype):
        rows = statistics("load", [9, 100])
        rows[0]["ColumnDataType"] = dtype
        rows[1]["ColumnDataType"] = f" {dtype.lower()} "
        events = largest_load(db, rows, count=np.int32(1))
        assert events["load_Maximum"].tolist() == [100]
        for row in rows:
            row["Maximum"] = None
        assert largest_load(db, rows).empty

    @pytest.mark.parametrize("bad", [
        False, np.bool_(True), np.ma.masked, np.nan, None, np.int32(1),
        np.timedelta64(1, "ns"), np.datetime64("2020-01-01"), 1j, " ", "text", "float(",
    ])
    @pytest.mark.parametrize("index", [0, 1])
    def test_ambiguous_type_metadata(self, db, index, bad):
        rows = statistics("load", [9, 100])
        rows[index]["ColumnDataType"] = bad
        with pytest.raises(ValueError, match="DataType"):
            largest_load(db, rows, count=1)

    @pytest.mark.parametrize("layout", ["absent", "conflicting", "malformed"])
    def test_invalid_type_schema(self, db, layout):
        rows = statistics("load", [9, 100])
        for row in rows:
            if layout == "absent":
                del row["ColumnDataType"]
            elif layout == "conflicting":
                row["DataType"] = "text"
            else:
                row["ColumnDataType"] = "float(garbage)"
        with pytest.raises(ValueError, match="DataType"):
            largest_load(db, rows)

    def test_decimal_ranking(self, db):
        rows = statistics("load", [9, 100])
        for row in rows:
            row["ColumnDataType"] = "decimal"
        assert largest_load(db, rows)["load_Maximum"].tolist() == [100, 9]
        rows[0]["Maximum"] = "invalid"
        with pytest.raises(ValueError):
            largest_load(db, rows)

    def test_related_interval_must_match_both_bounds(self, db):
        wind = statistics("wind", [5], "w")[0]
        longer = dict(wind, EndTime="2020-01-07", Maximum="55")
        events = largest_load(db, statistics("load", [100]) + [longer, wind], "wind")
        assert events["wind_Maximum"].tolist() == [5]
        unmatched = largest_load(db, statistics("load", [100]) + [longer], "wind")
        assert unmatched["wind_Maximum"].isna().all()

    def test_missing_column_in_existing_table(self, db):
        assert largest_load(db, statistics("wind", [5])).empty
        rows = statistics("load", [100]) + statistics("speed", [12], "w")
        assert largest_load(db, rows, "wind")["wind_Maximum"].isna().all()

    def test_largest_events_carry_related_quantities(self, db):
        db.stats = pd.DataFrame(
            statistics("load", [5, 9, 7]) + statistics("wind", [1, 2], table="w")
        )
        related = {"column_name": "wind", "statistic": "Maximum"}
        (events,) = db.perform_extreme_event_analysis(
            {
                "sets": [
                    {
                        "df": "stats",
                        "table_name": "t",
                        "column_name": "load",
                        "statistic": "Maximum",
                        "number_of_events": 2,
                        "related_quantities": [
                            {**related, "table_name": "w"},
                            {**related, "column_name": "none", "table_name": "absent"},
                        ],
                    }
                ]
            }
        )
        assert events["load_Maximum"].tolist() == [9.0, 7.0]
        assert events["wind_Maximum"].iloc[0] == 2.0
        assert pd.isna(events["wind_Maximum"].iloc[1])
        assert events["none_Maximum"].isna().all()

    def test_statistics_table(self, db):
        db.stats = pd.DataFrame(statistics("load", [5, 9]))
        cfg = {"df": "stats", "table_name": "t", "x": ["StartTime"], "y": ["load"]}
        result = db.prepare_input_statistics({**cfg, "statistic": "Maximum"})
        assert result["load"].tolist() == [5.0, 9.0]
        assert result["StartTime"].dt.day.tolist() == [1, 2]


def test_create_table_statement_is_saved(db, tmp_path):
    path = tmp_path / "create.txt"
    text = db.get_create_table_sql_code_from_df(pd.DataFrame({"a": [1]}), "t", str(path))
    assert 'CREATE TABLE "t"' in text
    assert path.read_text().splitlines() == text.splitlines()


@pytest.mark.parametrize("field", ["column", "statistic", "bounds"])
@pytest.mark.parametrize("bad", [
    True, np.bool_(False), np.ma.masked, np.nan, None, np.int32(1),
    np.timedelta64(1, "ns"), np.datetime64("2020-01-01"), 1j, " ",
])
def test_invalid_statistic_selector(db, field, bad):
    rows = pd.DataFrame(statistics("load", [9, 100]))
    args = {"column": "load", "statistic": "Maximum", "bounds": ["StartTime"]}
    args[field] = [bad] if field == "bounds" else bad
    with pytest.raises(ValueError, match=field):
        db._statistic_series(rows, **args)
