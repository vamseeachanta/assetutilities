from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from numbers import Number
from typing import Any
import datetime
from copy import deepcopy
import os
import pkgutil
from pathlib import Path
from uuid import uuid4
# Standard library imports

import numpy as np

# Third party imports
import yaml
from loguru import logger

# Reader imports
from assetutilities.common._validation import _blank
from assetutilities.common.data import AttributeDict, SaveData
from assetutilities.common.set_logging import set_logging
from assetutilities.common.update_deep import update_deep_dictionary
from assetutilities.common.yml_utilities import resolve_placeholders
from assetutilities.constants._numeric import check_magnitude

save_data = SaveData()


def _run_name_part(value: Any) -> Any:
    """Accept text or a finite real number as a RunName or label substitution.

    None, NaN, infinities, booleans, durations, dates, complex numbers,
    masked entries and containers would render as text such as "None" or
    "nan" and make unrelated runs share one log and result file. The engine and
    the label check pass this to resolve_placeholders as ``finalize``.
    """
    if isinstance(value, str):
        return value
    if not isinstance(value, Number):
        raise ValueError(
            f"RunName or label substitution must be text or a number, got {value!r}"
        )
    check_magnitude("RunName or label substitution", value)
    return value


def _load_custom_yaml(stream: Any) -> Any:
    """Only an absent YAML document means no overrides. Null has a node."""
    loader = yaml.SafeLoader(stream)
    try:
        node = loader.get_single_node()
        return {} if node is None else loader.construct_document(node)
    finally:
        loader.dispose()


def merge_template_context(
    outer: Mapping[str, Any], updates: Mapping[str, Any]
) -> dict[str, Any]:
    """Overlay two mappings without writing through shared YAML aliases.

    Only copy branches that receive updates. Unchanged values, including
    recursive outer aliases, are used for lookup without traversing them.
    """
    if not isinstance(outer, Mapping) or not isinstance(updates, Mapping):
        raise TypeError("Template context and updates must be mappings")
    context = dict(outer)
    for key, value in updates.items():
        previous = outer.get(key)
        if isinstance(previous, Mapping) and isinstance(value, Mapping):
            value = merge_template_context(previous, value)
        context[key] = value
    return context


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


def _run_filename(name: str, started: datetime.datetime) -> str:
    # Separate concurrent runs even when the clock returns the same instant.
    return f"{name}_{started:%Y%m%d_%Hh%Mm}_{uuid4().hex}"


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
        """Configure a named workflow from optional run values and overrides.

        The library and workflow are nonblank names. Both sets of values
        are mappings, inputfile and root_folder are optional text paths,
        and log_to_file is a Python boolean.
        """
        cfg = self.unify_application_and_default_and_custom_yamls(
            run_dict, library_name, basename, cfg_argv_dict, inputfile
        )
        cfg = self.get_application_configuration_parameters(
            run_dict, basename, cfg, root_folder=root_folder, log_to_file=log_to_file
        )
        cfg = self.configure_overwrite_filenames(cfg)
        if self.CustomInputs is not None and run_dict is not None:
            # Use the actual stem after label and overwrite settings. Check
            # both destinations before logging can truncate either input.
            analysis = cfg["Analysis"]
            stem = analysis["file_name"]
            outputs = [Path(analysis["result_folder"]) / f"{stem}.yml"]
            if log_to_file:
                outputs.append(Path(analysis["log_folder"]) / f"{stem}.log")
            for output in outputs:
                if output.exists() and any(
                    source is not None and output.samefile(source)
                    for source in (inputfile, run_dict["DefaultInputFile"])
                ):
                    raise ValueError("RunName would overwrite an input file")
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
            custom_file_name = f"{custom_file_name}_{label}"
        file_name = _run_filename(custom_file_name, application_start_time)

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
                "embed": True,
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
        """Load named defaults, optional run mapping or file, and mapping overrides."""
        if run_dict is not None and not isinstance(run_dict, Mapping):
            raise TypeError("run_dict must be a mapping")
        if not isinstance(cfg_argv_dict, Mapping):
            raise TypeError("cfg_argv_dict must be a mapping")
        for key, name in (("library_name", library_name), ("basename", basename)):
            if _blank(name) or "\x00" in name:
                raise ValueError(f"{key} must be a nonblank string")
        if isinstance(inputfile, os.PathLike):
            inputfile = os.fspath(inputfile)
        if inputfile is not None and (_blank(inputfile) or "\x00" in inputfile):
            raise ValueError("inputfile must be a nonblank path")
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
            except Exception as e:
                raise FileNotFoundError(
                    f"Application input file {self.ApplicationInputFile} not found"
                ) from e
            self.ApplicationInputFile_dict = yaml.safe_load(data)

        # Get updated configuration file for Analysis
        return self.generateYMLInput(run_dict, cfg_argv_dict, selected_basename=basename)

    def get_custom_file(
        self, run_dict: dict[str, Any] | None = None, inputfile: str | None = None
    ) -> None:
        """Choose the values that update the packaged defaults.

        In this order: ``CustomInputs`` text in ``run_dict``, then ``inputfile``.
        Without both, ``generateYMLInput`` merges ``run_dict`` itself. The command
        line is not read here: it can belong to another program (issue #258).
        """
        self.CustomInputs = (run_dict or {}).get("CustomInputs", None)
        self.customYaml: str | None = None if self.CustomInputs is not None else inputfile
        if self.customYaml is None and not run_dict:
            logger.info(
                "No update values file is provided. Running program default values "
                "from {}",
                Path(self.ApplicationInputFile).as_posix(),
            )

    def generateYMLInput(
        self,
        run_dict: dict[str, Any] | None,
        cfg_argv_dict: dict[str, Any],
        *,
        selected_basename: str | None = None,
    ) -> dict[str, Any]:
        """Merge mapping overrides into defaults and render the result once.

        run_dict is an optional mapping, required for CustomInputs. Its YAML
        text must describe a mapping and DefaultInputFile may be a nonblank
        text path, a text path object or None. cfg_argv_dict is a mapping.
        selected_basename, when supplied, is the nonblank workflow name
        selected before loading defaults.
        """
        if selected_basename is not None and (
            _blank(selected_basename) or "\x00" in selected_basename
        ):
            raise ValueError("selected_basename must be a nonblank string")
        if run_dict is not None and not isinstance(run_dict, Mapping):
            raise TypeError("run_dict must be a mapping")
        if not isinstance(cfg_argv_dict, Mapping):
            raise TypeError("cfg_argv_dict must be a mapping")
        if os.path.isfile(self.ApplicationInputFile):
            with open(self.ApplicationInputFile, encoding="utf-8") as ymlfile:
                cfg = yaml.safe_load(ymlfile)
        else:
            cfg = deepcopy(self.ApplicationInputFile_dict)

        # File arguments are text paths or os.PathLike. open() takes an integer
        # (True and NumPy integers included) as a descriptor and the ``with``
        # block would then close the host's stdout or read its stdin, so any
        # other type is refused before it reaches open().
        if self.customYaml is not None and not isinstance(self.customYaml, (str, os.PathLike)):
            raise ValueError(
                f"Update input file must be a path, got {self.customYaml!r}"
            )
        if self.customYaml is not None:
            try:
                with open(self.customYaml, encoding="utf-8") as ymlfile:
                    # An empty or comment-only document means "change nothing".
                    cfgCustomValues = _load_custom_yaml(ymlfile)
                if not isinstance(cfgCustomValues, Mapping):
                    raise TypeError(
                        f"top level must be a mapping, got {type(cfgCustomValues).__name__}"
                    )
                default_yaml_file = cfgCustomValues.get("default_yaml", None)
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
            # Accepted: YAML text whose top level is a mapping. Empty, blank or
            # comment-only text is an empty mapping (it changes nothing).
            # Anything else, including a boolean, NaN, bytes, a NumPy scalar,
            # a duration, a date or a masked entry, is refused.
            if not isinstance(self.CustomInputs, str):
                raise ValueError(
                    f"CustomInputs must be YAML text, got {self.CustomInputs!r}"
                )
            custom_file_data = self.CustomInputs.replace("\\'", "'").replace(
                "\\n", "\n"
            )
            try:
                cfgCustomValues = _load_custom_yaml(custom_file_data)
            except yaml.YAMLError as e:
                raise ValueError(f"CustomInputs is not valid YAML: {e}") from e
            if not isinstance(cfgCustomValues, Mapping):
                raise ValueError(
                    "CustomInputs must be a YAML mapping, got "
                    f"{type(cfgCustomValues).__name__}"
                )
            if run_dict is None:
                raise TypeError("CustomInputs requires a run_dict mapping")
            default_yaml_file = run_dict["DefaultInputFile"]

        if (self.customYaml is not None) or (self.CustomInputs is not None):
            if isinstance(default_yaml_file, os.PathLike):
                default_yaml_file = os.fspath(default_yaml_file)
            if default_yaml_file is not None and (
                _blank(default_yaml_file)
                or "\x00" in default_yaml_file
                or any(marker in default_yaml_file for marker in ("{{", "{%", "{#"))
            ):
                source = "default_yaml" if self.customYaml is not None else "DefaultInputFile"
                raise ValueError(f"{source} must resolve to a nonblank path")
            if default_yaml_file is not None:
                with open(default_yaml_file, encoding="utf-8") as fp:
                    defaults = yaml.safe_load(fp)
                if defaults is not None:
                    if not isinstance(defaults, Mapping):
                        raise ValueError(
                            f"Default input file {default_yaml_file} must hold a "
                            f"YAML mapping, got {type(defaults).__name__}"
                        )
                    cfg = update_deep_dictionary(cfg, defaults)
            cfg = update_deep_dictionary(cfg, cfgCustomValues)
            logger.debug(
                f"Update default app configuration with contents in file {self.customYaml} ... DONE"
            )
        elif run_dict:
            cfg = update_deep_dictionary(cfg, run_dict)

        logger.debug("Update default app configuration with argument overrides: {}", cfg_argv_dict)
        cfg = update_deep_dictionary(cfg, cfg_argv_dict)

        # Outer variables are fallbacks for custom YAML only. They need not
        # become part of the saved configuration or be evaluated themselves.
        if self.CustomInputs is not None and run_dict is not None:
            context = merge_template_context(run_dict, cfg)
            if selected_basename is not None:
                # The packaged basename can hide the outer expression.
                selector = run_dict.get("basename")
                if "basename" not in run_dict:
                    selector = run_dict.get("meta", {}).get("basename")
                if selector is not None and (
                    resolve_placeholders(selector, context) != selected_basename
                ):
                    raise ValueError("Custom basename changed after loading defaults")
            # Render the label only as a filename. Ordinary data rendering
            # would turn a null into "None" instead of using its fallback.
            meta = cfg.get("meta")
            label = meta.get("label") if isinstance(meta, Mapping) else None
            if isinstance(label, str):
                try:
                    label = resolve_placeholders(label, context, finalize=_run_name_part)
                except ValueError as e:
                    raise ValueError(f"meta.label: {e}") from e
                # Keep the original context intact for single-pass references.
                data = {**cfg, "meta": {**meta, "label": None}}
                rendered = resolve_placeholders(data, context)
                rendered["meta"]["label"] = label
                return rendered
            return resolve_placeholders(cfg, context)
        return resolve_placeholders(cfg)

    def get_application_configuration_parameters(
        self,
        run_dict: dict[str, Any] | None,
        basename: str,
        cfg: dict[str, Any],
        root_folder: str | None = None,
        log_to_file: bool = True,
    ) -> dict[str, Any]:
        """Set up output for a nonblank workflow name and mutable config.

        run_dict is optional except for custom YAML, which requires a resolved
        RunName. The name including any label must be one filename component.
        root_folder accepts a nonblank text path, a text path object or None.
        log_to_file must be a Python boolean.
        """
        if run_dict is not None and not isinstance(run_dict, Mapping):
            raise TypeError("run_dict must be a mapping")
        if not isinstance(cfg, MutableMapping):
            raise TypeError("cfg must be a mutable mapping")
        if _blank(basename) or "\x00" in basename:
            raise ValueError("basename must be a nonblank string")
        if isinstance(root_folder, os.PathLike):
            root_folder = os.fspath(root_folder)
        if root_folder is not None and (_blank(root_folder) or "\x00" in root_folder):
            raise ValueError("root_folder must be a nonblank path")
        if not isinstance(log_to_file, bool):
            raise TypeError("log_to_file must be a boolean")

        application_start_time = datetime.datetime.now()

        if self.customYaml is not None:
            custom_file_name = Path(self.customYaml).stem
            analysis_root_folder = os.path.split(self.customYaml)[0]
            if analysis_root_folder == "":
                analysis_root_folder = os.getcwd()
        elif self.CustomInputs is not None:
            if run_dict is None:
                raise TypeError("CustomInputs requires a run_dict mapping")
            custom_file_name = run_dict["RunName"]
            if _blank(custom_file_name) or custom_file_name in (".", ".."):
                raise ValueError("RunName must be a nonblank filename")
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
            custom_file_name = f"{custom_file_name}_{filename_label}"

        # Logs and results both use this stem. Reject paths on either
        # platform before creating either directory or opening any files.
        if self.CustomInputs is not None and (
            not custom_file_name.isprintable()
            or any(char in custom_file_name for char in '<>:"/\\|?*')
            or any(marker in custom_file_name for marker in ("{{", "{%", "{#"))
        ):
            raise ValueError("RunName and label must resolve to one filename")

        file_name = _run_filename(custom_file_name, application_start_time)
        file_name_for_overwrite = custom_file_name

        result_folder_dict, cfg_with_fm = self.configure_result_folder(
            analysis_root_folder
        )

        log_folder = os.path.join(analysis_root_folder, "logs")
        if log_to_file:
            # Parallel runs in one folder may create it at the same time.
            os.makedirs(log_folder, exist_ok=True)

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
        # An in-memory configuration may have no ``default`` block.
        config = (cfg.get("default") or {}).get("config") or {}
        if (config.get("overwrite") or {}).get("output") is True:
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
        self, inputfile: str | None, argv: list[str] | None = None
    ) -> tuple[str | None, dict[str, Any]]:
        """
        Validate inputs for following run methods:
        - module (i.e. python -m digitalmodel input.yml "{'key':'value'}")
        - module with CLI args (i.e. python -m digitalmodel input.yml --key subkey=value)
        - from python file (i.e. test_*.py)
        - from function call (i.e. engine(inputfile))

        ``argv`` holds the arguments after the program name. Without ``argv`` and
        ``inputfile`` the command line of the process is used, which is what the
        ``python -m`` entry points of other packages need.
        """
        # Import the cli_parser here to use the hybrid parser
        from assetutilities.common.cli_parser import parse_hybrid_arguments
        
        # Use the new hybrid parser that handles both old and new formats
        return parse_hybrid_arguments(inputfile, argv)

    def save_cfg(self, cfg_base: dict[str, Any]) -> dict[str, Any]:
        output_dir = cfg_base["Analysis"]["analysis_root_folder"]

        filename = cfg_base["Analysis"]["file_name"]
        filename_path = os.path.join(output_dir, "results", filename)
        cfg_base = self.standardize_yml_data(cfg_base)

        save_data.saveDataYaml(cfg_base, filename_path, default_flow_style=False)
        return cfg_base

    def standardize_yml_data(self, data: Any) -> Any:
        """Normalize a result value for YAML, preserving scalar data.

        Accept dictionaries, lists, tuples, paths, NumPy arrays and scalars.
        Other values pass through unchanged.
        """
        if isinstance(data, dict):
            # An AttributeDict can have a result field named "items".
            return {key: self.standardize_yml_data(data[key]) for key in data}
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
