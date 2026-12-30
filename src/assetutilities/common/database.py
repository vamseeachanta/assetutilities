from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any
import os
import re
import traceback

from loguru import logger

from assetutilities.calculations._checks import require_finite, require_non_negative
from assetutilities.common._validation import _blank

if TYPE_CHECKING:
    import pandas as pd


def get_db_connection(db_properties: dict[str, Any]) -> tuple[Database, bool]:
    dbe = Database(db_properties)
    try:
        dbe.enable_connection_and_cursor()
        # The SQL drivers' errors are logged, not raised, so a missing
        # connection object is the only sign of failure.
        connection_status = dbe.conn is not None
        return dbe, connection_status
    except Exception as e:
        connection_status = False
        logger.error(f"Error as {dbe._redact(e)}")
        logger.warning(
            "No connection for environment: {}".format(
                db_properties.get("server", None)
            )
        )
        return dbe, connection_status


def get_db_properties_for_service(service: str) -> dict[str, Any]:
    import yaml

    working_directory = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    filename = os.path.join(working_directory, "data", "database.yml")

    with open(filename) as ymlfile:
        database_dict = yaml.safe_load(ymlfile)
    db_properties = database_dict[service].copy()
    current_env = os.environ.get("environment", "stage")
    db_properties.update(database_dict["common"][current_env])
    return db_properties


def test_saving_service_data_to_db() -> None:
    pass


class Database:
    def __init__(self, db_properties: dict[str, Any]) -> None:
        from assetutilities.common.data import AttributeDict

        self.init_assign_db_properties(db_properties)
        self.analysis = AttributeDict()

    def init_assign_db_properties(self, db_properties: dict[str, Any]) -> None:
        self.highAvailability = True
        self.server_type = db_properties.get("server_type", None)
        self.server = db_properties.get("server", None)
        self.database = db_properties.get("database", None)
        self.schema = db_properties.get("schema", None)
        self.user = db_properties.get("user", None)
        self.password = db_properties.get("password", None)
        self.port = db_properties.get("port", None)
        self.connection_string = db_properties.get("connection_string", None)
        self.parse_dates = db_properties.get("pd_parse_dates_columns", True)
        self.cursor = None
        self.conn = None

    # Maximum number of attempts for the retry decorator. Bounds what was
    # previously unbounded recursion (issue #80), preventing a RecursionError /
    # stack overflow when an operation fails persistently.
    DB_RETRY_MAX_ATTEMPTS = 5

    def db_retry_decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        from functools import wraps

        @wraps(f)
        def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            max_attempts = getattr(self, "DB_RETRY_MAX_ATTEMPTS", 5)
            last_exc = None
            for _ in range(max_attempts):
                try:
                    return f(self, *args, **kwargs)
                except Exception as e:
                    last_exc = e
                    logger.info(str(e))
            # Exhausted all attempts; re-raise the last error instead of
            # recursing forever.
            if last_exc is not None:
                raise last_exc

        return wrapper

    def get_input_data(self, cfg_input: dict[str, Any]) -> None:
        try:
            self.enable_connection_and_cursor()
        except Exception as e:
            logger.error(f"No connection to input db, error {self._redact(e)}")
        try:
            if cfg_input["source"] == "db":
                self.get_input_data_from_db(cfg_input)
            else:
                logger.warning("No input data source defined")
        except Exception as e:
            logger.error(f"Error getting input data in error {e}")

    def _redact(self, message: Any) -> str:
        """Strip this connection's password out of arbitrary text.

        Driver errors routinely embed the whole DSN, password included, so the
        exception text is as much of a leak as printing the properties dict.
        """
        from urllib.parse import quote, quote_plus

        text = str(message)
        if self.password:
            password = str(self.password)
            # Drivers may echo the password as given or URL-encoded.
            for secret in (password, quote_plus(password), quote(password)):
                text = text.replace(secret, "***")
        return text

    def _redacted_traceback(self, error: BaseException) -> str:
        """Traceback text of ``error`` with this connection's password removed.

        Logged as plain text: attaching the exception to the record would print
        the driver's own message, which can hold the whole DSN, unredacted.
        """
        return self._redact(
            "".join(traceback.format_exception(type(error), error, error.__traceback__))
        )

    def describe_connection(self) -> str:
        """Non-secret identification of the configured connection.

        Never includes password or connection_string (issue #80).
        """
        return (
            f"server={self.server}, database={self.database}, user={self.user} "
            "(credentials redacted)"
        )

    def set_up_db_connection(self, db_properties: dict[str, Any]) -> bool:
        try:
            self.enable_connection_and_cursor()
            return self.conn is not None
        except Exception as e:
            # The previous implementation printed the whole db_properties dict,
            # which carries `password` and `connection_string` (issue #80).
            logger.error(f"Error as {self._redact(e)}")
            logger.warning(f"No connection for environment: {self.describe_connection()}")
            return False

    def enable_connection_and_cursor(self) -> None:
        from urllib.parse import quote_plus

        from sqlalchemy import create_engine  # type: ignore

        if self.server_type == "mssql":
            logger.info("  ******DATABASE******")
            logger.info(
                f"Attempt to connect to Server: {self.server}, user: {self.user}, password:not displayed, database: {self.database}"
            )
            try:
                if self.user is not None:
                    connection_string_driver_specific = (
                        "Driver={ODBC Driver 13 for SQL Server};Server="
                        + self.server
                        + ";Database="
                        + self.database
                        + ";Uid="
                        + self.user
                        + ";Pwd="
                        + self.password
                        + ";"
                    )
                    connection_string_generic = (
                        "Driver=SQL+Server;Server="
                        + self.server
                        + ";Database="
                        + self.database
                        + ";Uid="
                        + self.user
                        + ";Pwd="
                        + self.password
                        + ";"
                    )
                    if self.highAvailability:
                        connection_string_driver_specific = (
                            connection_string_driver_specific
                            + "MultiSubnetFailover=Yes;"
                        )
                        connection_string_generic = (
                            connection_string_generic + "MultiSubnetFailover=Yes;"
                        )
                    connection_string_generic = (
                        "mssql+pyodbc:///?odbc_connect="
                        + quote_plus(connection_string_generic)
                    )
                    connection_string_driver_specific = (
                        "mssql+pyodbc:///?odbc_connect="
                        + quote_plus(connection_string_driver_specific)
                    )
                    from sqlalchemy.exc import SQLAlchemyError  # type: ignore

                    try:
                        self.engine = create_engine(
                            connection_string_generic, echo=False
                        )
                    except SQLAlchemyError as error:
                        logger.warning(
                            f"Generic driver did not work ({self._redact(error)}). Utilizing specific driver"
                        )
                        self.engine = create_engine(
                            connection_string_driver_specific,
                            echo=False,
                        )
                else:
                    import pyodbc  # type: ignore

                    server_database_string = f"Server={self.server};Database={self.database};Trusted_Connection=yes;"
                    sql_alchemy_connection_string_generic = (
                        "mssql+pyodbc:///?odbc_connect="
                        + quote_plus("Driver={SQL Server};" + server_database_string)
                    )
                    self.engine = create_engine(
                        sql_alchemy_connection_string_generic,
                        echo=False,
                    )

                    # pyodbc_connection_string_generic = "Driver={SQL Server};" + server_database_string
                    # self.conn = pyodbc.connect(pyodbc_connection_string_generic)
                    # self.get_db_version()

                self.conn = self.engine.connect()
                logger.info(
                    f"Connection to Server: {self.server} Successful by user {self.user} to database {self.database}!"
                )

            except Exception as e:
                # Log the cause; it was discarded before (issue #80).
                logger.error(f"MSSQL connection failed: {self._redact(e)}")

        if self.server_type == "postgresql":
            import psycopg2  # type: ignore

            logger.info("  ******DATABASE******")
            logger.info(
                f"Attempt to connect to Server: {self.server}, user: {self.user}, password:not displayed, database: {self.database}"
            )
            try:
                if self.connection_string is not None:
                    self.engine = create_engine(self.connection_string)
                    self.conn = self.engine.connect()
                    logger.info(
                        f"Connection to Server: {self.server} Successful by user {self.user} to database {self.database}!"
                    )
                else:
                    connection_string = f"postgresql+psycopg2://{self.user}:{self.password}@{self.server}:{self.port}/{self.database}"
                    self.engine = create_engine(connection_string)
                    self.conn = self.engine.connect()
                    logger.info(
                        f"Connection to Server: {self.server} Successful by user {self.user} to database {self.database}!"
                    )
            except (Exception, psycopg2.Error) as error:
                message = self._redact(error)
                logger.error(f"Error while connecting to PostgreSQL {message}")

        if self.server_type == "mongodb":
            from pprint import pprint

            from pymongo import MongoClient  # type: ignore

            logger.info("  ******DATABASE******")
            logger.info(
                f"Attempt to connect to Server: {self.server}, user: {self.user}, password:not displayed, database: {self.database}"
            )
            try:
                client = MongoClient()
                db = client.admin
                # Issue the serverStatus command and print the results
                serverStatusResult = db.command("serverStatus")
                pprint(serverStatusResult)

                # MongoDB is a non-SQL store; building a postgresql+psycopg2
                # engine here was a copy/paste error that silently connected to
                # Postgres instead of Mongo (review 2026-05-23). Surface the
                # missing wiring instead of misconnecting.
                raise NotImplementedError(
                    "MongoDB SQLAlchemy engine wiring is not implemented; "
                    "use the MongoClient `client` directly."
                )
            except Exception as error:
                message = self._redact(error)
                logger.error(f"Error while connecting to MongoDB {message}")

        if self.server_type in ["accdb", "mdb"]:
            logger.info("  ******DATABASE******")
            logger.info(
                f"Attempt to connect to Server: {None}, user: {None}, password:not displayed, database: {self.database}"
            )
            try:
                # Could not get this working
                from pathlib import PureWindowsPath

                import pyodbc  # type: ignore

                # Build the DBQ from the configured database path. A previous
                # hardcoded developer path (.\...) that overrode
                # this value was removed (review 2026-05-23) so the connection
                # is no longer bound to one machine.
                dbq = rf"DBQ={PureWindowsPath(self.database)}"
                connection_string_generic = (
                    r"Driver={Microsoft Access Driver (*.mdb, *.accdb)};" + dbq + ";"
                )
                self.conn = pyodbc.connect(connection_string_generic)

                import pypyodbc  # type: ignore

                pypyodbc.lowercase = False
                from pathlib import PureWindowsPath

                # Same as above: derive DBQ from the configured database path
                # rather than a hardcoded developer path (review 2026-05-23).
                dbq = rf"DBQ={PureWindowsPath(self.database)}"
                connection_string_generic = (
                    r"Driver={Microsoft Access Driver (*.mdb, *.accdb)};" + dbq + ";"
                )
                self.conn = pypyodbc.connect(connection_string_generic)

            except Exception as e:
                # Raise instead of exiting so callers can report the failure
                # (issue #80). The print that used to sit after sys.exit() was
                # unreachable dead code and has been removed.
                logger.info(f"Access file connection failed: {e}")
                raise ConnectionError(f"Access file connection failed: {e}") from e

    def perform_analysis(self, cfg_analysis: dict[str, Any]) -> dict[str, Any]:
        db_analysis_result = {}
        if cfg_analysis["simple"]:
            logger.info("Performing db data analysis")
            db_analysis_result = self.get_db_basic_analysis_outputs()
        if cfg_analysis["table_statistics"]["flag"]:
            logger.info("Performing db table statistics")
            statistics_df_columns = cfg_analysis["table_statistics"][
                "statistics_df_columns"
            ]
            self.get_table_basic_statistics(statistics_df_columns)
        if cfg_analysis["timeline_statistics"]["flag"]:
            timeline_statistics_cfg = cfg_analysis["timeline_statistics"].copy()
            statistics_df_columns = cfg_analysis["table_statistics"][
                "statistics_df_columns"
            ]
            self.get_timeline_statistics(timeline_statistics_cfg, statistics_df_columns)
        if (
            cfg_analysis.__contains__("extreme_events")
            and cfg_analysis["extreme_events"]["flag"]
        ):
            logger.info("Performing event identification analysis")
            cfg_extreme_events = cfg_analysis["extreme_events"]
            extreme_events_df_array = self.perform_extreme_event_analysis(
                cfg_extreme_events
            )
            db_analysis_result.update(
                {
                    "cfg_extreme_events": cfg_extreme_events,
                    "extreme_events_df_array": extreme_events_df_array,
                }
            )
        return db_analysis_result

    def get_db_basic_analysis_outputs(self) -> dict[str, Any]:
        db_version_df = self.get_db_version()
        db_table_df = self.get_db_tables()
        db_function_df = self.get_db_functions()
        table_column_df_array, column_df_array_tables = (
            self.get_columns_for_all_db_tables(db_table_df)
        )

        db_analysis_result = {
            "db_version_df": db_version_df,
            "db_table_df": db_table_df,
            "db_function_df": db_function_df,
            "table_column_df_array": table_column_df_array,
            "column_df_array_tables": column_df_array_tables,
        }
        return db_analysis_result

    def get_df_from_stored_procedure(self, sp: str, args: list[Any]) -> pd.DataFrame:
        import pandas as pd

        values = []
        for arg in args:
            if isinstance(arg, str):
                # A doubled apostrophe is a literal one inside a SQL string.
                escaped = arg.replace("'", "''")
                values.append(f"'{escaped}'")
            else:
                values.append("NULL" if arg is None else str(arg))
        query = f"exec dbo.{sp} {', '.join(values)}".rstrip()

        logger.debug(query)
        df = pd.read_sql_query(query, self.conn)
        return df

    def get_df_from_query(self, query: str) -> pd.DataFrame:
        import pandas as pd

        logger.debug(query)
        df = pd.read_sql_query(query, self.conn)
        return df

    def get_db_table_analysis_outputs(
        self,
        table_name: str,
        statistics_df_columns: list[str],
        chosen_columns: list[str] | None = None,
    ) -> pd.DataFrame:
        """Return the column statistics of one table in the current schema.

        ``statistics_df_columns`` names the output columns, as in
        :meth:`get_table_basic_statistics`. Nothing is saved to the database.
        """
        import pandas as pd

        self.table_statistics = pd.DataFrame(columns=statistics_df_columns)
        self.StatisticsClass_df = self.get_schema_statistics_class()
        self.get_table_statistics(table_name, chosen_columns)
        return self.table_statistics

    def _sql_script_path(self, script_name: str) -> str:
        return os.path.join(
            "data_manager",
            "data",
            self.server_type,
            "definitions",
            "functions",
            script_name,
        )

    def get_db_version(self) -> pd.DataFrame | None:
        filename = self._sql_script_path("sql_version.sql")
        if os.path.isfile(filename):
            df = self.executeScriptsFromFile(filename)
            self.analysis.update({"version": df})
            return df
        else:
            logger.warning("Not a valid filename")

    def get_db_tables(self) -> pd.DataFrame | None:
        filename = self._sql_script_path("tables_in_database.sql")
        if os.path.isfile(filename):
            df = self.executeScriptsFromFile(filename)
            self.analysis.update({"tables": df})
            return df
        else:
            logger.warning("Not a valid filename")

    def get_db_functions(self) -> pd.DataFrame | None:
        filename = self._sql_script_path("functions_in_database.sql")
        if os.path.isfile(filename):
            df = self.executeScriptsFromFile(filename)
            self.analysis.update({"store_procedures": df})
            return df
        else:
            logger.warning("Not a valid filename")

    def get_columns_for_all_db_tables(
        self, db_table_df: pd.DataFrame
    ) -> tuple[list[pd.DataFrame], list[str]]:
        import pandas as pd

        column_df_array = []
        column_df_array_tables = []
        for row_index in range(0, len(db_table_df)):
            table_name = db_table_df.iloc[row_index].TABLE_NAME
            self.schema = db_table_df.iloc[row_index].TABLE_SCHEMA
            try:
                column_df = self.get_table_columns(table_name)
            except Exception as error:  # broad-except: one bad table must not stop the survey of the rest
                column_df = pd.DataFrame()
                logger.error(
                    f"          ..... FAILURE DB table columns for table {row_index} of {len(db_table_df)}: {table_name}\n"
                    f"{self._redacted_traceback(error)}"
                )
            column_df_array.append(column_df)
            column_df_array_tables.append(table_name)

        return column_df_array, column_df_array_tables

    def get_table_basic_statistics(self, statistics_df_columns: list[str]) -> None:
        import pandas as pd

        self.StatisticsClass_df = None
        for table_index in range(0, len(self.analysis.tables)):
            # for table_index in range(0, 1):
            self.table_statistics = pd.DataFrame(columns=statistics_df_columns)
            self.schema = self.analysis.tables.iloc[table_index].TABLE_SCHEMA
            self.StatisticsClass_df = self.get_schema_statistics_class()
            table_name = self.analysis.tables.iloc[table_index].TABLE_NAME
            logger.info(
                f"          ..... DB table statistics for table {table_index} of {len(self.analysis.tables)}: {table_name}"
            )
            try:
                self.get_table_statistics(table_name)
                if len(self.table_statistics) > 0:
                    self.save_to_db(self.table_statistics, "TableStatistics")
            except Exception as error:  # broad-except: one bad table must not stop the survey of the rest
                logger.error(
                    f"          ..... FAILURE DB table statistics for table {table_index} of {len(self.analysis.tables)}: {table_name}\n"
                    f"{self._redacted_traceback(error)}"
                )

    def get_schema_statistics_class(self) -> pd.DataFrame | None:
        schema_table = self.schema + "." + "StatisticsClass"
        query_argument_array = [schema_table]
        filename = self._sql_script_path("get_all_records_from_table.sql")
        if os.path.isfile(filename):
            df = self.executeScriptsFromFile(filename, query_argument_array)
            return df
        else:
            logger.warning("Not a valid filename")

    def get_table_statistics(
        self, table_name: str, chosen_columns: list[str] | None = None
    ) -> None:
        column_df = self.get_table_columns(table_name)
        for df_row in range(0, len(column_df)):
            # for df_row in range(0, 1):
            column_name = column_df.iloc[df_row]["Column Name"]
            process_column_flag = False
            if chosen_columns is None:
                process_column_flag = True
            elif column_name in chosen_columns:
                process_column_flag = True
            if process_column_flag:
                column_data_type = column_df.iloc[df_row]["Data type"]
                StatisticsClassType = "Time Range"
                StatisticsClassId = self.StatisticsClass_df[
                    self.StatisticsClass_df.StatisticsClassType == StatisticsClassType
                ].StatisticsClassId.iloc[0]

                table_column_statistics_df = self.get_table_column_statistics(
                    table_name, column_name, column_data_type
                )
                start_time = None
                end_time = None
                table_rows = table_column_statistics_df.table_rows.iloc[0]
                minimum = table_column_statistics_df.minimum.iloc[0]
                maximum = table_column_statistics_df.maximum.iloc[0]
                average = None
                RMS = None
                StandardDeviation = None
                column_statistics_array = [
                    1,
                    self.schema,
                    table_name,
                    column_name,
                    column_data_type,
                    StatisticsClassId,
                    start_time,
                    end_time,
                    table_rows,
                    minimum,
                    maximum,
                    average,
                    RMS,
                    StandardDeviation,
                ]
                if table_rows > 0:
                    self.table_statistics.loc[len(self.table_statistics)] = (
                        column_statistics_array
                    )

    def get_table_timetrace_statistics(
        self,
        table_name: str,
        start_time: Any,
        end_time: Any,
        time_column: str,
        chosen_columns: list[str] | None = None,
    ) -> None:
        column_df = self.get_table_columns(table_name)
        for df_row in range(0, len(column_df)):
            # for df_row in range(0, 1):
            column_name = column_df.iloc[df_row]["Column Name"]
            process_column_flag = False
            if chosen_columns is None:
                process_column_flag = True
            elif column_name in chosen_columns:
                process_column_flag = True
            if process_column_flag:
                column_data_type = column_df.iloc[df_row]["Data type"]
                StatisticsClassType = "Time Range"
                StatisticsClassId = self.StatisticsClass_df[
                    self.StatisticsClass_df.StatisticsClassType == StatisticsClassType
                ].StatisticsClassId.iloc[0]
                table_column_timetraces_df = self.get_table_column_time_traces(
                    table_name,
                    column_name,
                    column_data_type,
                    start_time,
                    end_time,
                    time_column,
                )
                table_rows = len(table_column_timetraces_df)
                minimum = table_column_timetraces_df[column_name].min()
                maximum = table_column_timetraces_df[column_name].max()
                average = table_column_timetraces_df[column_name].mean()
                RMS = None
                StandardDeviation = table_column_timetraces_df[column_name].std()
                column_statistics_array = [
                    1,
                    self.schema,
                    table_name,
                    column_name,
                    column_data_type,
                    StatisticsClassId,
                    start_time,
                    end_time,
                    table_rows,
                    minimum,
                    maximum,
                    average,
                    RMS,
                    StandardDeviation,
                ]
                if table_rows > 0:
                    self.table_statistics.loc[len(self.table_statistics)] = (
                        column_statistics_array
                    )

    def get_timeline_statistics(
        self, cfg: dict[str, Any], statistics_df_columns: list[str]
    ) -> None:
        import datetime

        import pandas as pd
        from dateutil import parser

        self.StatisticsClass_df = None
        for table_index in range(0, len(cfg["sets"])):
            # for table_index in range(0, 1):
            self.table_statistics = pd.DataFrame(columns=statistics_df_columns)
            self.schema = cfg["schema"]
            self.StatisticsClass_df = self.get_schema_statistics_class()
            table_name = cfg["sets"][table_index]["table"]
            logger.info(
                "          ..... DB table statistics for table {} of {}: {}".format(
                    table_index, len(cfg["sets"]), table_name
                )
            )
            try:
                entire_table_statistics_df = self.get_table_statistics_from_db(
                    table_name
                )
                if len(entire_table_statistics_df) > 0:
                    table_column_arrays = cfg["sets"][table_index]["columns"]
                    time_column = cfg["sets"][table_index]["time"]
                    min_time = entire_table_statistics_df[
                        entire_table_statistics_df.ColumnName == time_column
                    ].Minimum.iloc[0]
                    max_time = entire_table_statistics_df[
                        entire_table_statistics_df.ColumnName == time_column
                    ].Maximum.iloc[0]
                    min_time = parser.parse(min_time).replace(
                        microsecond=0, second=0, minute=0
                    )
                    time_interval = datetime.timedelta(
                        hours=cfg["time_interval_in_hours"]
                    )
                    # Intervals include the start and exclude the end.
                    number_of_time_intervals = (
                        (parser.parse(max_time) - min_time) // time_interval + 1
                    )
                    for time_interval_index in range(0, number_of_time_intervals):
                        # DEBUG
                        # for time_interval_index in range(0, 2):
                        start_time = min_time + time_interval_index * time_interval
                        end_time = start_time + time_interval
                        self.get_table_timetrace_statistics(
                            table_name,
                            start_time,
                            end_time,
                            time_column,
                            table_column_arrays,
                        )
                    if len(self.table_statistics) > 0:
                        self.save_to_db(self.table_statistics, "TableStatistics")
                    else:
                        logger.warning(
                            "          ..... No table statistics for table {} of {}: {}".format(
                                table_index, len(cfg["sets"]), table_name
                            )
                        )
                else:
                    logger.error(
                        "          ..... FAILURE DB table timeline statistics for table {} of {}: {}".format(
                            table_index, len(cfg["sets"]), table_name
                        )
                    )
            except Exception as e:
                logger.error(f"Error is: {e}")
                logger.error(
                    "          ..... FAILURE DB table timeline statistics for table {} of {}: {}".format(
                        table_index, len(cfg["sets"]), table_name
                    )
                )

    def get_table_statistics_from_db(self, table_name: str) -> pd.DataFrame | None:
        schema_table = self.schema + "." + "TableStatistics"
        query_argument_array = [schema_table, table_name]
        filename = self._sql_script_path("get_table_statistics_by_table_name.sql")
        if os.path.isfile(filename):
            df = self.executeScriptsFromFile(filename, query_argument_array)
            return df
        else:
            logger.warning("Not a valid filename")

    def save_application_data(self, app_object: Any) -> None:
        import pandas as pd

        save_sets = app_object.cfg.save_data["sets"]
        for set_index in range(0, len(save_sets)):
            cfg_set = save_sets[set_index]
            df = getattr(app_object, cfg_set["attribute"], pd.DataFrame())
            if df is not None:
                self.save_to_db(df, cfg=cfg_set)

    def save_to_db(
        self,
        df: pd.DataFrame,
        table_name: str | None = None,
        if_exists: str = "append",
        index: bool = False,
        cfg: dict[str, Any] | None = None,
    ) -> None:
        if cfg is None:
            cfg = {}
        schema = getattr(self, "schema", None)
        schema = cfg.get("schema", schema)
        table_name = cfg.get("table_name", table_name)
        if_exists = cfg.get("if_exists", if_exists)
        index = cfg.get("index", index)
        index_label = cfg.get("index_label", None)

        if cfg.__contains__("pre_conditions") and cfg["pre_conditions"]["flag"]:
            if self._has_table(table_name, schema):
                for set_index in range(0, len(cfg["pre_conditions"]["sets"])):
                    set_info = cfg["pre_conditions"]["sets"][set_index]
                    query = set_info["sql"]
                    arg_array = set_info["arg_array"]
                    self.executeQueryWithParameters(query=query, arg_array=arg_array)

        # Only the first chunk may replace (or refuse) an existing table; applying
        # if_exists to a later chunk would drop the rows already written.
        for start_index in range(0, len(df), self.SAVE_CHUNK_ROWS):
            df_chunk = df.iloc[start_index : start_index + self.SAVE_CHUNK_ROWS]
            df_chunk.to_sql(
                name=table_name,
                con=self.engine,
                schema=schema,
                if_exists=if_exists if start_index == 0 else "append",
                index=index,
                index_label=index_label,
            )

    # Rows per to_sql call in save_to_db.
    SAVE_CHUNK_ROWS = 1000000

    def _has_table(self, table_name: str, schema: str | None = None) -> bool:
        # Engine.has_table was removed in SQLAlchemy 2.0 in favour of inspect().
        from sqlalchemy import inspect  # type: ignore

        return inspect(self.engine).has_table(table_name, schema=schema)

    # A SQL identifier: a leading letter/underscore then letters, digits or
    # underscores, optionally schema-qualified with a single dot. Deliberately
    # strict -- identifiers cannot be passed as bound parameters, so the only
    # safe handling is to reject anything that is not plainly an identifier.
    SQL_IDENTIFIER_PATTERN = re.compile(
        r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$"
    )

    @classmethod
    def _validate_sql_identifier(cls, identifier: Any, role: Any) -> str:
        if not isinstance(identifier, str) or not cls.SQL_IDENTIFIER_PATTERN.match(
            identifier
        ):
            raise ValueError(
                f"Invalid SQL identifier for {role}: {identifier!r}. "
                "Identifiers cannot be parameterised, so only plain "
                "(optionally schema-qualified) names are accepted."
            )
        return identifier

    def build_upsert_statement(
        self, df: pd.DataFrame, cfg: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        """Build a parameterised single-row upsert.

        Returns ``(statement_text, parameters)``. Values are always bound, never
        interpolated, which closes the injection vector that the previous
        ``sqlFileQuery.format(custom_dict=cfg)`` implementation carried (issue
        #80). That implementation quoted values by string concatenation, so any
        value containing an apostrophe broke or subverted the statement, and any
        non-string value raised TypeError.

        Identifiers (table, columns, primary key) cannot be bound, so they are
        validated instead. Schema-qualified table names such as
        ``stocks.analysis`` are accepted because that is the documented usage
        shape; rejecting the dot would break it.

        The statement is constructed here rather than read from
        ``data/<server_type>/sql/common.upsert_single_record.sql``: that template
        does not ship with this package, so the previous code path depended on a
        file that had to exist in the caller's working directory.
        """
        if len(df) == 0:
            raise ValueError("Cannot build an upsert statement from an empty dataframe")

        table_name = self._validate_sql_identifier(
            cfg.get("table_name", None), "table_name"
        )
        primary_key = self._validate_sql_identifier(
            cfg.get("primary_key", None), "primary_key"
        )

        df_columns = [
            self._validate_sql_identifier(column, "column") for column in df.columns
        ]
        if primary_key not in df_columns:
            raise ValueError(
                f"Primary key {primary_key!r} is not a column of the dataframe "
                f"(columns: {df_columns})"
            )

        placeholders = [f":v_{index}" for index in range(len(df_columns))]
        # Reading the entire row can promote integer keys to float.
        parameters = {
            f"v_{index}": self._as_bindable(df.iat[0, index])
            for index in range(len(df_columns))
        }

        update_columns = [column for column in df_columns if column != primary_key]
        if update_columns:
            set_code_block = ", ".join(
                f"{column} = excluded.{column}" for column in update_columns
            )
            conflict_action = f"DO UPDATE SET {set_code_block}"
        else:
            # Nothing to update: the primary key is the only column. An empty
            # SET list is a syntax error, so the correct action is DO NOTHING.
            conflict_action = "DO NOTHING"

        statement = (
            f"INSERT INTO {table_name} ({', '.join(df_columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"ON CONFLICT ({primary_key}) {conflict_action}"
        )
        return statement, parameters

    @staticmethod
    def _as_bindable(value: Any) -> Any:
        """Convert a pandas scalar to something the DBAPI can bind.

        numpy scalars are not accepted by every driver; ``item()`` unwraps them
        to the equivalent Python builtin. NaN/NaT become None so they bind as
        SQL NULL rather than the string 'nan'.
        """
        import pandas as pd

        if value is None:
            return None
        if hasattr(value, "item") and getattr(value, "shape", None) == ():
            value = value.item()
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        return value

    def save_1_row_df_to_postgresql_db_using_primary_key(
        self, df: pd.DataFrame, cfg: dict[str, Any] | None = None
    ) -> None:
        if cfg is None:
            cfg = {"table_name": None, "primary_key": None}
        if len(df) == 0:
            # Nothing to write. The previous implementation fell through to a
            # reference to `filename`, which was only assigned inside the
            # non-empty branch, raising UnboundLocalError (issue #80).
            logger.info("No row to upsert; dataframe is empty")
            return

        statement, parameters = self.build_upsert_statement(df, cfg)
        self.executeNoDataQuery(statement, params=parameters)

    def get_table_columns(self, table_name: str) -> pd.DataFrame | None:
        """Columns of ``table_name``, with "Column Name" and "Data type" fields."""
        schema_table = self.schema + "." + table_name
        filename = self._sql_script_path("table_columns_info.sql")
        if os.path.isfile(filename):
            return self.executeScriptsFromFile(filename, [schema_table])
        logger.warning("Not a valid filename")
        return None

    def get_table_column_statistics(
        self, table_name: str, column_name: str, column_data_type: str
    ) -> pd.DataFrame | None:
        schema_table = self.schema + "." + table_name
        query_argument_array = [column_name, schema_table]
        filename = self._sql_script_path("table_statistics.sql")
        if os.path.isfile(filename):
            logger.info(f"          ............................ Column : {column_name}")
            df_statistics = self.executeScriptsFromFile(filename, query_argument_array)
            return df_statistics
        else:
            logger.warning("Not a valid filename")

    def get_table_column_time_traces(
        self,
        table_name: str,
        column_name: str,
        column_data_type: str,
        start_time: Any,
        end_time: Any,
        time_column: str,
    ) -> pd.DataFrame | None:
        schema_table = self.schema + "." + table_name
        query_argument_array = [
            time_column,
            column_name,
            schema_table,
            start_time,
            end_time,
        ]
        if start_time is not None and end_time is not None:
            logger.info(
                f"          .....getting timetrace for Column : {column_name} from {start_time} to {end_time}"
            )
            filename = self._sql_script_path("get_column_timetraces.sql")
            if os.path.isfile(filename):
                logger.info(f"          ............................ Column : {column_name}")
                df_timetraces = self.executeScriptsFromFile(
                    filename, query_argument_array
                )
                return df_timetraces
            else:
                logger.warning("Not a valid filename")

    def executeScriptsFromFile(
        self, filename: str, arg_array: list[Any] | None = None
    ) -> pd.DataFrame | None:
        """Execute a SQL script file, substituting positional ``arg_array`` values.

        .. warning::
            SQL-INJECTION RISK (issue #80, partially mitigated). This method
            interpolates ``arg_array`` into the SQL text via ``str.format`` rather
            than passing them as bound parameters. Full remediation requires
            migrating the external ``.sql`` template files (which live outside
            this repo, under ``data_manager/data/.../functions``) from ``{}``
            placeholders to DBAPI parameter markers and passing
            ``params=arg_array`` to ``pd.read_sql_query``. Until those templates
            are migrated, callers MUST only pass trusted, validated values in
            ``arg_array`` (never raw user input). Tracked for human follow-up.
        """
        import pandas as pd

        if arg_array is None:
            arg_array = []
        sqlFile = self.read_from_file(filename)
        if len(arg_array) > 0:
            sqlFile = sqlFile.format(*arg_array)

        try:
            logger.debug(f"     .....Executing query: {sqlFile}")
            df = pd.read_sql_query(sqlFile, self.conn, parse_dates=self.parse_dates)
            return df
        except Exception as e:
            logger.error(f"Command skipped: {e}")

    def read_from_file(self, filename: str) -> str:
        with open(filename, encoding="utf-8") as fd:
            return fd.read()

    def executeQueryWithParameters(
        self, query: str, arg_array: list[Any] | None = None
    ) -> pd.DataFrame | None:
        import pandas as pd

        if arg_array is None:
            arg_array = []
        sql = query
        if len(arg_array) > 0:
            sql = sql.format(*arg_array)

        try:
            logger.debug(f"     .....Executing query: {sql}")
            df = pd.read_sql_query(sql, self.conn, parse_dates=self.parse_dates)
            return df
        except Exception as e:
            # self.conn.execute(query)
            logger.error(f"Command skipped: {e}")

    def executeNoDataQuery_using_dict(self, query: str, dict: dict[str, Any]) -> None:
        pass

    def executeNoDataQuery(
        self,
        query: str,
        arg_array: list[Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> None:
        """Execute a statement that returns no rows.

        ``params`` carries bound parameters, which is how callers should pass
        data values. ``arg_array`` is the legacy positional-format path, kept
        for backward compatibility; it interpolates into the statement text and
        so must only ever receive trusted identifiers, never user data.
        """
        if arg_array is None:
            arg_array = []
        sql = query
        if len(arg_array) > 0:
            sql = sql.format(*arg_array)

        try:
            # Log only the leading verb, never the statement body: the previous
            # print echoed every interpolated data value into stdout/logs
            # (issue #80).
            logger.debug(
                f"     .....Executing no-data query: {sql.strip().split(None, 1)[0]}"
            )
            from sqlalchemy import text  # type: ignore
            from sqlalchemy.orm import scoped_session, sessionmaker  # type: ignore

            Session = scoped_session(sessionmaker(bind=self.engine))
            try:
                s = Session()
                s.execute(text(sql), params or {})
                s.commit()
            finally:
                # Returns the connection to the pool, also after a failure.
                Session.remove()
        except Exception as e:
            logger.error(f"Command skipped: {e}")

    def get_input_data_from_db(self, cfg_input: dict[str, Any]) -> None:
        for set_index in range(0, len(cfg_input["sets"])):
            set_info = cfg_input["sets"][set_index]
            logger.info("Preparing input data for: '{}'".format(set_info["label"]))
            self.schema = set_info.get("schema")
            if not set_info.__contains__("query"):
                table_name = set_info["table_name"]
                df = self.get_input_data_set(table_name)
                if set_info["column_name"] is None:
                    df = df
            else:
                if set_info["query"].__contains__("filename"):
                    filename = self._sql_script_path(set_info["query"]["filename"])
                    query_argument_array = set_info["query"]["arguments"]
                    df = self.executeScriptsFromFile(filename, query_argument_array)
                elif set_info["query"].__contains__("sql"):
                    query = set_info["query"]["sql"]
                    if set_info["query"].__contains__("arg_array"):
                        args_array = set_info["query"]["arg_array"]
                        df = self.executeQueryWithParameters(query, args_array)
                    else:
                        df = self.get_df_from_query(query)
                else:
                    import pandas as pd

                    df = pd.DataFrame()
            setattr(self, "input_data_" + set_info["label"], df)
            logger.info(
                "Preparing input data for: '{}'  ... COMPLETE".format(set_info["label"])
            )

    def get_input_data_set(self, table_name: str) -> pd.DataFrame | None:
        schema_table = self.schema + "." + table_name
        query_argument_array = [schema_table]
        filename = self._sql_script_path("get_all_records_from_table.sql")
        if os.path.isfile(filename):
            df = self.executeScriptsFromFile(filename, query_argument_array)
            return df
        else:
            logger.warning("Not a valid filename")

    def perform_extreme_event_analysis(
        self, cfg_extreme_events: dict[str, Any]
    ) -> list[pd.DataFrame]:
        """Rank up to number_of_events distinct intervals per primary quantity.

        The count is a nonnegative whole number. Each interval needs both
        timestamps. Missing measurements do not rank or supply related values.
        Repeated observations agree or raise for the same primary interval
        or for a related interval selected by the ranking.
        """
        result_df_array = []
        for setting in cfg_extreme_events["sets"]:
            count = setting.get("number_of_events")
            require_non_negative("number_of_events", count)
            if count != int(count):
                raise ValueError("number_of_events must be a whole number")
            df = getattr(self, setting["df"])
            quantities = [setting, *setting["related_quantities"]]
            names = [q["column_name"] + "_" + q["statistic"] for q in quantities]
            bounds = ["StartTime", "EndTime"]
            for index, (quantity, name) in enumerate(zip(quantities, names)):
                table = quantity["table_name"]
                rows = df[(df.TableName == table) & (df.StatisticsClassId == 2)]
                stats = self.format_table_statistics_df_for_extreme_events(quantity, rows)
                if names.count(name) > 1:
                    qualified = f"{table}.{name}"
                    stats = stats.rename(columns={name: qualified})
                    name = qualified
                # Appending the same run must not use up a second event slot.
                stats = stats.dropna(subset=[name]).drop_duplicates().set_index(bounds)
                if index:
                    stats = stats[stats.index.isin(result_df.index)]
                if stats.index.has_duplicates:
                    raise ValueError(f"Conflicting values for {name} in the same interval")
                if index == 0:
                    result_df = (
                        stats.sort_values(by=name, ascending=False).head(int(count)).copy()
                    )
                else:
                    # Assignment aligns on both timestamps and leaves gaps missing.
                    result_df[name] = stats[name]
            result_df_array.append(result_df.reset_index())

        return result_df_array

    def prepare_input_statistics(self, data_set_cfg: dict[str, Any]) -> pd.DataFrame:
        df = getattr(self, data_set_cfg["df"])
        table_name = data_set_cfg["table_name"]
        temp_df = df[(df.TableName == table_name) & (df.StatisticsClassId == 2)].copy()
        statistics_df = self.format_table_statistics_df(temp_df, data_set_cfg)
        return statistics_df

    def format_table_statistics_df(
        self, temp_df: pd.DataFrame, data_set_cfg: dict[str, Any]
    ) -> pd.DataFrame:
        """Align a statistics DataFrame using a mapping of nonblank names.

        x and y are lists or tuples of column names. The statistic field
        names the values to align by StartTime and optional EndTime.
        Keep intervals with only gaps and leave absent quantities missing.
        """
        import pandas as pd

        if not isinstance(temp_df, pd.DataFrame):
            raise ValueError("temp_df requires a statistics DataFrame")
        if not isinstance(data_set_cfg, Mapping):
            raise ValueError("data_set_cfg requires a mapping")
        if "x" not in data_set_cfg or "y" not in data_set_cfg:
            # Raise instead of exiting so the caller can report a misconfigured
            # data set rather than losing the whole run (issue #80).
            raise ValueError(
                "Data not defined for formatting table statistics: "
                "data_set_cfg must contain both 'x' and 'y'"
            )
        columns = []
        for axis in ("x", "y"):
            names = data_set_cfg[axis]
            if not isinstance(names, (list, tuple)) or any(_blank(name) for name in names):
                raise ValueError(f"{axis} requires a list of nonblank column names")
            columns.extend(names)
        statistic = data_set_cfg.get("statistic")
        if _blank(statistic):
            raise ValueError("statistic requires a nonblank column name")

        bounds = ["StartTime"]
        if "EndTime" in temp_df:
            bounds.append("EndTime")
        measurements = []
        for name in dict.fromkeys(columns):
            if name in bounds:
                continue
            values = self._statistic_series(temp_df, name, statistic, bounds)
            # An absent quantity has no timezone to contribute to the join.
            if values.empty:
                continue
            if values.index.has_duplicates:
                intervals = values.groupby(level=bounds, sort=False)
                if intervals.nunique().gt(1).any():
                    raise ValueError(f"Conflicting values for {name} in the same interval")
                # first() skips gaps without discarding all-missing intervals.
                values = intervals.first()
            measurements.append(values)
        if not measurements:
            return pd.DataFrame(columns=columns)
        # Outer alignment retains intervals where only one instrument reported.
        aligned = pd.concat(measurements, axis=1).sort_index().reset_index()
        return aligned.reindex(columns=columns)

    @staticmethod
    def _statistic_series(
        rows: pd.DataFrame, column: str, statistic: str, bounds: list[str]
    ) -> pd.Series:
        """Index one statistic by dates or full year-month-day timestamps.

        rows is a statistics DataFrame. The quantity and statistic names
        must be nonblank text. All rows for a quantity must declare the same
        SQL type in DataType or ColumnDataType. Bounds are StartTime and,
        when available, EndTime. Each bound needs complete dates with one
        timezone convention per quantity (all naive or one timezone).
        Numeric columns accept finite reals, decimals or numeric text.
        Integer series stay exact across gaps. Nulls and NaNs (including
        trimmed NaN text) represent gaps, never observed values.
        """
        from datetime import date
        from decimal import Decimal

        import numpy as np
        import pandas as pd

        if not isinstance(rows, pd.DataFrame) or "ColumnName" not in rows:
            raise ValueError("rows requires a statistics frame with ColumnName")
        if _blank(column):
            raise ValueError("column requires a nonblank quantity name")
        if _blank(statistic) or statistic not in rows:
            raise ValueError("statistic requires an existing field name")
        if (
            not isinstance(bounds, list)
            or any(_blank(name) for name in bounds)
            or bounds not in (["StartTime"], ["StartTime", "EndTime"])
        ):
            raise ValueError("bounds requires StartTime and optionally EndTime")
        data = rows[rows.ColumnName == column].copy()
        # Pandas fills omitted calendar fields even with format="ISO8601".
        calendar = re.compile(
            r"\d{4}(?:-\d{1,2}-\d{1,2}|/\d{1,2}/\d{1,2}|\d{4})(?:$|[T ])"
        )
        for bound in bounds:
            if bound not in data or not all(
                isinstance(value, date)
                or (
                    isinstance(value, np.datetime64)
                    and np.datetime_data(value.dtype)[0] not in {"Y", "M"}
                )
                or (isinstance(value, str) and calendar.match(value))
                for value in data[bound]
            ):
                raise ValueError(f"{bound} requires a complete date for each interval")
            # Vectorized ISO parsing can copy an earlier offset onto a naive
            # timestamp. Parse each value independently before building the index.
            parsed = [
                pd.to_datetime(value, format="ISO8601", errors="coerce")
                for value in data[bound]
            ]
            try:
                data[bound] = pd.DatetimeIndex(parsed)
            except ValueError as exc:
                raise ValueError(f"{bound} requires a consistent timezone") from exc
            if data[bound].isna().any():
                raise ValueError(f"{bound} requires a timestamp for each interval")
        values = data.set_index(bounds)[statistic].rename(column)
        if data.empty:
            return values

        # Timeline queries and saved statistics use different metadata names.
        # Check every declaration before allowing values to be sorted as text.
        metadata = data.loc[:, data.columns.isin(["ColumnDataType", "DataType"])]
        types = set()
        for declaration in metadata.to_numpy().flat:
            if _blank(declaration):
                raise ValueError(f"{column} requires nonblank DataType metadata")
            types.add(declaration.strip().casefold())
        if len(types) != 1:
            raise ValueError(f"{column} requires one consistent DataType")
        dtype = types.pop()
        if dtype in {"text", "date", "time", "timestamp", "datetime"} or re.fullmatch(
            r"n?(?:var)?char(?:\(\d+\))?", dtype
        ):
            return values
        if not re.fullmatch(
            r"(?:float[48]?|real|decimal|numeric|double(?: precision)?|"
            r"int[248]?|integer|smallint|bigint|tinyint)(?:\s*\(\d+(?:,\s*\d+)?\))?",
            dtype,
        ):
            raise ValueError(f"Unsupported DataType for {column}: {dtype}")

        # Check flags and durations before pandas can turn them into numbers.
        for value in values.dropna():
            if not isinstance(value, (str, Decimal)):
                require_finite(statistic, value)
        # Object conversion keeps an all-NaT column from exposing its
        # underlying integer sentinel as a measurement.
        values = values.astype(object)
        # Keep gaps in a separate mask so int64 values never need a float sentinel.
        numbers = pd.to_numeric(values, errors="coerce", dtype_backend="numpy_nullable")
        missing = values.isna() | values.map(
            lambda value: isinstance(value, str) and value.strip().casefold() == "nan"
        )
        if (numbers.isna() & ~missing).any() or np.isinf(numbers).any():
            raise ValueError(f"{statistic} must contain finite numbers")
        return numbers

    def format_table_statistics_df_for_extreme_events(
        self, cfg_setting: dict[str, Any], temp_df: pd.DataFrame
    ) -> pd.DataFrame:
        column = cfg_setting["column_name"]
        statistic = cfg_setting["statistic"]
        values = self._statistic_series(
            temp_df, column, statistic, ["StartTime", "EndTime"]
        )
        return values.sort_index().reset_index(name=column + "_" + statistic)

    def get_create_table_sql_code_from_df(
        self,
        df: pd.DataFrame,
        table_name: str = "table_name",
        file_name: str = "results/filename.txt",
    ) -> str:
        from assetutilities.common.data import SaveData

        save_data = SaveData()
        import pandas as pd

        sql_table_code = pd.io.sql.get_schema(
            df.reset_index(), table_name, con=self.conn
        )
        save_data.write_ascii_file_from_text(sql_table_code, file_name)
        return sql_table_code
