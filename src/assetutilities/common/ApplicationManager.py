from __future__ import annotations

from collections.abc import Callable
from typing import Any
import datetime
from copy import deepcopy
import functools
import os
import pkgutil
import sys
from pathlib import Path
from assetutilities.common.path_resolver import PathResolver
# Standard library imports

import numpy as np

# Third party imports
import yaml
from loguru import logger

# Reader imports
from assetutilities.common.data import AttributeDict, SaveData
from assetutilities.common.set_logging import set_logging
from assetutilities.common.update_deep import update_deep_dictionary
from assetutilities.common.yml_utilities import resolve_placeholders

save_data = SaveData()


def applicationTimer(func: Callable[..., Any]) -> Callable[..., Any]:
    # Standard library imports
    import functools

    @functools.wraps(func)
    def wrapper_applicationTimer(*args: Any, **kwargs: Any) -> Any:
        # Standard library imports
        import time

        start_time = time.perf_counter()

        function_value = func(*args, **kwargs)

        end_time = time.perf_counter()
        run_time = end_time - start_time
        logger.info(f"Finished {func.__name__!r} in {run_time:.2f} secs")

        return function_value

    return wrapper_applicationTimer


def setupApplicationRuns(func: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(func)
    def wrapper_applicationRuns(*args: Any, **kwargs: Any) -> Any:
        app_runs = ApplicationRuns(basename=func.__name__)
        logger.info("  ******Set Up Application Runs .... ******")
        cfg = app_runs.configureApplication()
        kwargs["cfg"] = cfg

        # Standard library imports
        import time

        save_results = SaveApplicationResults()

        start_time = time.perf_counter()
        function_value = func(*args, **kwargs)
        end_time = time.perf_counter()
        run_time = end_time - start_time
        if (
            cfg.default.__contains__("data_source")
            and cfg.default["data_source"] == "db"
        ):
            save_results.saveApplicationResultsToDB(
                cfg=kwargs["cfg"], run_time=run_time, run_dict=None
            )

        if (
            cfg.default.__contains__("data_source")
            and cfg.default["data_source"] == "db"
        ):
            run_df = app_runs.getRuns()
            if (run_df is not None) and (len(run_df) > 0):
                for row_index in range(0, len(run_df)):
                    start_time = time.perf_counter()
                    run_dict = run_df.to_dict("records")[row_index]
                    cfg = app_runs.configureApplication(run_dict)
                    kwargs["cfg"] = cfg
                    function_value = func(*args, **kwargs)

                    end_time = time.perf_counter()
                    run_time = end_time - start_time
                    save_results.saveApplicationResultsToDB(
                        cfg=kwargs["cfg"], run_time=run_time, run_dict=run_dict
                    )

        logger.info("  ****** Application Runs .... COMPLETE ******")

        return function_value

    return wrapper_applicationRuns


class ConfigureApplicationInputs:
    def __init__(self) -> None:
        pass

    def configure(
        self,
        run_dict: dict[str, Any] | None,
        library_name: str,
        basename: str,
        cfg_argv_dict: dict[str, Any],
        inputfile: str | None = None,
        root_folder: str | None = None,
        log_to_file: bool = True,
    ) -> dict[str, Any]:
        cfg = self.unify_application_and_default_and_custom_yamls(
            run_dict, library_name, basename, cfg_argv_dict, inputfile
        )
        cfg = self.get_application_configuration_parameters(
            run_dict, basename, cfg, root_folder=root_folder, log_to_file=log_to_file
        )
        cfg = self.configure_overwrite_filenames(cfg)
        cfg = self.convert_cfg_to_attribute_dictionary(cfg)
        cfg = set_logging(cfg)

        # logger.debug(cfg)

        return cfg

    def configure_embed(
        self,
        cfg: dict[str, Any],
        basename: str,
        root_folder: str | None,
        log_to_file: bool = False,
        *,
        placeholders_resolved: bool = False,
    ) -> dict[str, Any]:
        """Embeddable configuration for an in-memory cfg (workspace-hub#3297).

        Unlike ``configure``, this does NOT run the
        ``unify_application_and_default_and_custom_yamls`` step (which discards the
        caller cfg in favor of the packaged base_config). It dispatches the
        caller's cfg directly: merges the computed Analysis block INTO the caller
        cfg, routes all results + logs under the INJECTED ``root_folder`` (never
        ``os.getcwd()``), and uses no-file logging by default. A per-call instance
        is expected (see ``engine``) so no ``customYaml``/``CustomInputs`` instance
        state is touched -> re-entrant. Already-rendered file inputs set
        ``placeholders_resolved`` to preserve single-pass substitution.
        """
        if cfg is None or root_folder is None:
            raise ValueError("configure_embed requires both cfg and root_folder")

        cfg = deepcopy(cfg) if placeholders_resolved else resolve_placeholders(cfg)
        application_start_time = datetime.datetime.now()

        custom_file_name = basename
        label = cfg.get("meta", {}).get("label", None)
        if label is not None:
            custom_file_name = custom_file_name + "_" + label
        file_name = (
            custom_file_name + "_" + application_start_time.strftime("%Y%m%d_%Hh%Mm")
        )

        analysis_root_folder = root_folder  # INJECTED, authoritative; never os.getcwd()
        result_folder_dict, _ = self.configure_result_folder(analysis_root_folder)
        log_folder = os.path.join(analysis_root_folder, "logs")

        # Config-relative routers (PathResolver) resolve via cfg["_config_dir_path"]
        # (default os.getcwd()). Rebase it to the injected root so EVERY router's
        # writes land under root_folder, not cwd.
        cfg["_config_dir_path"] = analysis_root_folder

        app_config_params = {
            "Analysis": {
                "basename": basename,
                "analysis_root_folder": analysis_root_folder,
                "file_name": file_name,
                "file_name_for_overwrite": custom_file_name,
                "log_folder": log_folder,
                "log_to_file": log_to_file,
                "start_time": application_start_time,
                "cfg_array_file_names": None,
                "DefaultInputFile": cfg.get("default_yaml", None),
                "CustomInputFile": None,
            }
        }
        app_config_params["Analysis"] = update_deep_dictionary(
            app_config_params["Analysis"], result_folder_dict
        )
        cfg = update_deep_dictionary(cfg, app_config_params)
        cfg = self.configure_overwrite_filenames(cfg)
        cfg = self.convert_cfg_to_attribute_dictionary(cfg)
        cfg = set_logging(cfg)

        return cfg

    def unify_application_and_default_and_custom_yamls(
        self,
        run_dict: dict[str, Any] | None,
        library_name: str,
        basename: str,
        cfg_argv_dict: dict[str, Any],
        inputfile: str | None = None,
    ) -> dict[str, Any]:
        application_input_file_path = os.path.join(
            os.getcwd(), "src", library_name, "tests", "test_data", basename + ".yml"
        )
        self.ApplicationInputFile = application_input_file_path
        self.get_custom_file(run_dict, inputfile)
        if not os.path.isfile(self.ApplicationInputFile):
            try:
                filename = os.path.join(
                    "base_configs", "modules", basename, basename + ".yml"
                )
                self.ApplicationInputFile = filename
                data = pkgutil.get_data(library_name, self.ApplicationInputFile)
            except Exception:
                raise FileNotFoundError(
                    f"Application input file {self.ApplicationInputFile} not found"
                )
            self.ApplicationInputFile_dict = yaml.safe_load(data)

        # Get updated configuration file for Analysis
        cfg = self.generateYMLInput(run_dict, cfg_argv_dict)

        return cfg

    def get_custom_file(
        self, run_dict: dict[str, Any] | None = None, inputfile: str | None = None
    ) -> None:
        # Detect if running under pytest.
        #
        # The argv-based check only works in the main pytest process. Under
        # pytest-xdist each test runs in a separate worker subprocess whose
        # sys.argv is ['-c'] (execnet bootstrap), so the argv check returns
        # False there and the engine would silently skip merging the per-test
        # input YAML -- flipping file_management.flag and raising
        # KeyError: 'input_directory' (issue #101). PYTEST_CURRENT_TEST is set
        # by pytest in every test-executing process, including xdist workers,
        # so it is the robust signal; "pytest" in sys.modules is an additional
        # fallback. The original argv check is kept for backward compatibility.
        is_pytest = (
            "PYTEST_CURRENT_TEST" in os.environ
            or "pytest" in sys.modules
            or any("pytest" in arg or "_pytest" in arg for arg in sys.argv[0:2])
        )

        try:
            # During pytest, use the inputfile parameter if provided
            if is_pytest and inputfile is not None:
                self.customYaml: str | None = inputfile
            # Otherwise, only use sys.argv[1] if NOT running under pytest
            elif not is_pytest and len(sys.argv) > 1 and sys.argv[1] is not None:
                self.customYaml = sys.argv[1]
            else:
                self.customYaml = None
        except Exception as e:
            logger.debug(f"Custom yaml could not be resolved from argv: {e}")
            self.customYaml = None
            if not is_pytest:
                logger.info(
                    "No update values file is provided. Running program default values "
                    "from {}",
                    Path(self.ApplicationInputFile).as_posix(),
                )

        # Only override customYaml if run_dict has CustomInputs
        if run_dict is not None:
            self.CustomInputs = run_dict.get("CustomInputs", None)
            if self.CustomInputs is not None:
                self.customYaml = None
        else:
            self.CustomInputs = None

    def generateYMLInput(
        self, run_dict: dict[str, Any] | None, cfg_argv_dict: dict[str, Any]
    ) -> dict[str, Any]:
        if os.path.isfile(self.ApplicationInputFile):
            with open(self.ApplicationInputFile, encoding="utf-8") as ymlfile:
                cfg = yaml.safe_load(ymlfile)
        else:
            cfg = deepcopy(self.ApplicationInputFile_dict)

        if self.customYaml is not None:
            try:
                with open(self.customYaml, encoding="utf-8") as ymlfile:
                    cfgCustomValues = yaml.safe_load(ymlfile)
                    default_yaml_file = cfgCustomValues.get("default_yaml", None)

                with open(self.customYaml, encoding="utf-8") as fp:
                    custom_file_data = fp.read()
            except Exception as e:
                # Library code must not kill the host process: engine() callers
                # need to catch this, emit a summary carrying screening_status
                # and record the failure in their provenance block. Raising
                # preserves the original message and the cause (issue #80).
                logger.error("Update Input file could not be loaded successfully.")
                logger.error("Error is : {}", e)
                raise ValueError(
                    f"Update Input file could not be loaded successfully: "
                    f"{self.customYaml}"
                ) from e
        elif self.CustomInputs is not None:
            custom_file_data = self.CustomInputs.replace("\\'", "'").replace(
                "\\n", "\n"
            )
            default_yaml_file = run_dict["DefaultInputFile"]
        else:
            custom_file_data = ""
            default_yaml_file = None

        if (self.customYaml is not None) or (self.CustomInputs is not None):
            if default_yaml_file is None:
                cfgDefaultAndCustomValues = yaml.safe_load(custom_file_data)
            else:
                with open(default_yaml_file, encoding="utf-8") as fp:
                    default_file_data = fp.read()
                custom_and_default_yaml_data = (
                    custom_file_data + "\n" + default_file_data
                )
                cfgDefaultAndCustomValues = yaml.safe_load(
                    custom_and_default_yaml_data
                )

            cfg = update_deep_dictionary(cfg, cfgDefaultAndCustomValues)
            logger.debug(
                f"Update default app configuration with contents in file {self.customYaml} ... DONE"
            )
            logger.debug(
                "Update default app configuration with dictionary content in:  ... START"
            )
            logger.debug(f"\t{cfg_argv_dict}")
            cfg = update_deep_dictionary(cfg, cfg_argv_dict)
            logger.debug(
                "Update default app configuration with dictionary content ... FINISH"
            )

        # Resolve after defaults, custom input and argument overrides are merged.
        return resolve_placeholders(cfg)

    def get_application_configuration_parameters(
        self,
        run_dict: dict[str, Any] | None,
        basename: str,
        cfg: dict[str, Any],
        root_folder: str | None = None,
        log_to_file: bool = True,
    ) -> dict[str, Any]:
        application_start_time = datetime.datetime.now()

        if self.customYaml is not None:
            custom_file_name = os.path.split(self.customYaml)[1].split(".")[0]
            analysis_root_folder = os.path.split(self.customYaml)[0]
            if analysis_root_folder == "":
                analysis_root_folder = os.getcwd()
        elif self.CustomInputs is not None:
            custom_file_name = run_dict["RunName"]
            analysis_root_folder = os.path.join(os.getcwd(), "tests", "cfg", basename)
        else:
            custom_file_name = os.path.split(self.ApplicationInputFile)[1].split(".")[0]
            analysis_root_folder = os.getcwd()

        # Explicit injection override (workspace-hub#3297). When root_folder is
        # None (every existing caller) the resolved root above is byte-identical
        # to today, preserving the load-bearing clobber of a stale/relative
        # Analysis.analysis_root_folder at the update_deep_dictionary merge below.
        if root_folder is not None:
            analysis_root_folder = root_folder

        filename_label = cfg.get("meta", {}).get("label", None)
        if filename_label is not None:
            custom_file_name = custom_file_name + "_" + filename_label

        file_name = (
            custom_file_name + "_" + application_start_time.strftime("%Y%m%d_%Hh%Mm")
        )
        file_name_for_overwrite = custom_file_name

        result_folder_dict, cfg_with_fm = self.configure_result_folder(
            analysis_root_folder
        )

        log_folder = os.path.join(analysis_root_folder, "logs")
        if log_to_file:
            if not os.path.exists(log_folder):
                os.mkdir(log_folder)

        cfg_array_file_names = None

        app_config_params = {
            "Analysis": {
                "basename": basename,
                "analysis_root_folder": analysis_root_folder,
                "file_name": file_name,
                "file_name_for_overwrite": file_name_for_overwrite,
                "log_folder": log_folder,
                "log_to_file": log_to_file,
                "start_time": application_start_time,
                "cfg_array_file_names": cfg_array_file_names,
                "DefaultInputFile": cfg.get("default_yaml", None),
                "CustomInputFile": self.customYaml,
            }
        }

        app_config_params["Analysis"] = update_deep_dictionary(
            app_config_params["Analysis"], result_folder_dict
        )

        cfg = update_deep_dictionary(cfg, app_config_params)

        return cfg

    def configure_result_folder(
        self,
        analysis_root_folder: str | None,
        cfg_with_fm: dict[str, Any] | None = None,
    ) -> tuple[dict[str, str], dict[str, Any]]:
        if cfg_with_fm is None:
            cfg_with_fm = {}
        if analysis_root_folder is None:
            analysis_root_folder = cfg_with_fm["Analysis"]["analysis_root_folder"]

        result_sub_folder = "results"
        if len(cfg_with_fm) != 0 and "file_management" in cfg_with_fm:
            result_sub_folder_cfg = cfg_with_fm["file_management"].get(
                "output_directory", None
            )
            if result_sub_folder_cfg is not None:
                result_sub_folder = result_sub_folder_cfg

        # Properly resolve relative paths from config directory
        if os.path.isabs(result_sub_folder):
            result_folder = result_sub_folder
        else:
            # Use Path for better path handling with relative paths
            config_dir = Path(analysis_root_folder)
            result_path = (config_dir / result_sub_folder).resolve()
            result_folder = str(result_path)
        
        if not os.path.exists(result_folder):
            os.makedirs(result_folder, exist_ok=True)

        result_data_folder = os.path.join(result_folder, "Data")
        os.makedirs(result_data_folder, exist_ok=True)

        result_plot_folder = os.path.join(result_folder, "Plot")
        os.makedirs(result_plot_folder, exist_ok=True)

        result_folder_dict = {
            "result_folder": result_folder,
            "result_data_folder": result_data_folder,
            "result_plot_folder": result_plot_folder,
            # Preserve config tracking if available
        }
        # Add config path tracking if present in cfg_with_fm
        if cfg_with_fm and "_config_dir_path" in cfg_with_fm:
            result_folder_dict["_config_dir_path"] = cfg_with_fm["_config_dir_path"]
        if cfg_with_fm and "_config_file_path" in cfg_with_fm:
            result_folder_dict["_config_file_path"] = cfg_with_fm["_config_file_path"]

        if len(cfg_with_fm) != 0:
            cfg_with_fm["Analysis"] = update_deep_dictionary(
                cfg_with_fm["Analysis"], result_folder_dict
            )

        return result_folder_dict, cfg_with_fm

    def configure_overwrite_filenames(self, cfg: dict[str, Any]) -> dict[str, Any]:
        if cfg["default"]["config"]["overwrite"]["output"] is True:
            cfg["Analysis"]["file_name"] = cfg["Analysis"]["file_name_for_overwrite"]
        try:
            fe_folder = cfg["Analysis"].get("fe_folder", None)
            if fe_folder is None:
                cfg["Analysis"]["fe_folder"] = cfg["Analysis"]["result_folder"]
        except KeyError as e:
            logger.info("No fe_folder key in Analysis section of yml file")
            logger.info(f"Error is : {e}")

        return cfg

    def convert_cfg_to_attribute_dictionary(self, cfg: dict[str, Any]) -> AttributeDict:
        cfg = AttributeDict(cfg)

        return cfg

    def validate_arguments_run_methods(
        self, inputfile: str | None
    ) -> tuple[str | None, dict[str, Any]]:
        """
        Validate inputs for following run methods:
        - module (i.e. python -m digitalmodel input.yml "{'key':'value'}")
        - module with CLI args (i.e. python -m digitalmodel input.yml --key subkey=value)
        - from python file (i.e. test_*.py)
        - from function call (i.e. engine(inputfile))

        """
        # Import the cli_parser here to use the hybrid parser
        from assetutilities.common.cli_parser import parse_hybrid_arguments
        
        # Use the new hybrid parser that handles both old and new formats
        return parse_hybrid_arguments(inputfile)

    def save_cfg(self, cfg_base: dict[str, Any]) -> dict[str, Any]:
        output_dir = cfg_base["Analysis"]["analysis_root_folder"]

        filename = cfg_base["Analysis"]["file_name"]
        filename_path = os.path.join(output_dir, "results", filename)
        cfg_base = self.standardize_yml_data(cfg_base)

        save_data.saveDataYaml(cfg_base, filename_path, default_flow_style=False)
        return cfg_base

    def standardize_yml_data(self, data: Any) -> Any:
        """
        Recursively clean up the yml data structure to ensure readability
        and consistency.
        """
        if isinstance(data, dict):  # Process dictionaries
            return {
                key: self.standardize_yml_data(value) for key, value in data.items()
            }
        elif isinstance(data, (list, tuple)):  # Process lists; YAML has no tuple
            return [self.standardize_yml_data(item) for item in data]
        elif isinstance(data, Path):  # Convert WindowsPath to string
            return str(data)
        elif isinstance(data, np.ndarray):  # Convert NumPy arrays to lists
            return data.tolist()
        elif isinstance(data, np.generic):
            # Any NumPy scalar (int, float, bool, str) to its Python equivalent
            return data.item()
        return data
