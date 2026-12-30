from __future__ import annotations

from collections.abc import Mapping
from numbers import Number
from os import PathLike, fspath
from typing import Any, Optional

# Reader imports
from assetutilities.common._validation import _blank
from assetutilities.common.ApplicationManager import (
    ConfigureApplicationInputs,
    merge_template_context,
)

# Loguru logging shim (issue #28). Drop-in replacement for `logging.info(...)`;
# the run-log file is still configured by ApplicationManager via set_logging.
from assetutilities.common.logging_setup import logger
from assetutilities.constants._numeric import check_magnitude
from assetutilities.common.file_management import FileManagement
from assetutilities.common.update_deep import AttributeDict
from assetutilities.common.yml_utilities import WorkingWithYAML, resolve_placeholders
from assetutilities.engine_registry import runner_registry

library_name = "assetutilities"

app_manager = ConfigureApplicationInputs()
wwyaml = WorkingWithYAML()


def _run_name_part(value: Any) -> Any:
    """Accept text or a finite real number as a RunName substitution.

    None, NaN, infinities, booleans, durations, dates, complex numbers,
    masked entries and containers would render as text such as "None" or
    "nan" and make unrelated runs share one log and result file.
    """
    if isinstance(value, str):
        return value
    if not isinstance(value, Number):
        raise ValueError(f"RunName substitution must be text or a number, got {value!r}")
    check_magnitude("RunName substitution", value)
    return value


def engine(
    inputfile: Optional[str] = None,
    cfg: Optional[dict[str, Any]] = None,
    config_flag: bool = True,
    root_folder: Optional[str] = None,
    log_to_file: bool = True,
    embed: bool = False,
    overrides: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run an assetutilities workflow and return its final configuration.

    The command line of the calling program is never read. ``__main__`` passes
    its own arguments as ``inputfile`` and ``overrides``.

    - ``inputfile``: YAML input file. Read only when ``cfg`` is None.
    - ``cfg``: configuration in memory. Its ``basename`` (or ``meta.basename``)
      names the registered runner.
    - ``config_flag`` (default True): merge the packaged defaults and set up the
      result folders. False passes ``cfg`` to the runner as it is.
    - ``overrides``: values that replace those of the input file or ``cfg``. Only
      for the default path, so not with ``embed`` or ``config_flag=False``.
    - ``root_folder`` (default None): on the file/default path, explicitly
      override the resolved ``analysis_root_folder`` so all outputs land under
      this dir. None => today's os.getcwd()/input-file-dir resolution.
    - ``log_to_file`` (default True): consumed only by the ``embed`` path; the
      file/default path keeps its forced-file logging regardless.
    - ``embed`` (default False): when True, dispatch the caller's in-memory
      ``cfg`` directly under ``root_folder`` (re-entrant, sandboxed, no-file
      logging) -- the embeddable run path #3282 consumes.

    Paths must be nonblank text or text path objects, flags must be Python
    booleans, and cfg and overrides must be mappings when supplied. Workflow
    names must be nonblank strings. Data values follow the selected workflow.

    CustomInputs accepts YAML mapping text. A null override leaves supplied
    text in place. RunName must resolve to a single filename component, and
    each value substituted into it must be text or a finite real number
    (not None, NaN, a boolean, a date or a duration). It and
    DefaultInputFile to a nonblank path or null. Only these two controls are
    rendered against the outer mapping and overrides before parsing the text.
    Inner expressions see the final merged values, with outer variables as
    fallbacks. The original selector must still choose the same workflow
    after merging. A custom log or result cannot replace either input file.
    """
    for key, flag in (
        ("config_flag", config_flag),
        ("embed", embed),
        ("log_to_file", log_to_file),
    ):
        if not isinstance(flag, bool):
            raise TypeError(f"{key} must be a boolean")
    for key, path in (("inputfile", inputfile), ("root_folder", root_folder)):
        if isinstance(path, PathLike):
            path = fspath(path)
        if path is not None and (_blank(path) or "\x00" in path):
            raise ValueError(f"{key} must be a nonblank path")
    if overrides is not None and not isinstance(overrides, Mapping):
        raise TypeError("overrides must be a mapping")
    if overrides and (embed or not config_flag):
        raise ValueError("overrides need the default path: merge them into cfg instead")
    configured = config_flag and not embed
    loaded_from_file = cfg is None
    if cfg is None:
        if inputfile is None:
            raise ValueError("engine() needs an input file or a configuration (cfg)")
        app_manager.validate_arguments_run_methods(inputfile, argv=[])
        cfg = wwyaml.ymlInput(
            inputfile, updateYml=None, resolve_placeholders=not configured
        )
        if not cfg:
            raise ValueError(f"no configuration found in {inputfile}")
    if not isinstance(cfg, Mapping):
        raise TypeError("cfg must be a mapping")
    if loaded_from_file and not configured:
        cfg = AttributeDict(cfg)

    # Null supplies no replacement text. Keep the same custom run for
    # selector resolution, filename validation and the manager.
    if overrides and "CustomInputs" in overrides and overrides["CustomInputs"] is None:
        overrides = dict(overrides)
        overrides.pop("CustomInputs")

    # Always render against a plain dict so keys like "items" stay variables.
    context = merge_template_context(cfg, overrides or {})
    if "basename" in context:
        basename = context["basename"]
    elif "meta" in context:
        basename = context["meta"]["basename"]
    else:
        raise ValueError("basename not found in cfg")

    if configured:
        basename = resolve_placeholders(basename, context)
    if _blank(basename) or "\x00" in basename:
        raise TypeError("basename must be a nonblank string")

    if embed:
        # ---- EMBEDDABLE RUN PATH (the crux #3282 uses) ----
        # Per-call instance => no module-singleton re-entrancy (does not touch
        # customYaml/CustomInputs). Dispatches the caller cfg directly under the
        # injected root; raises ValueError if cfg/root_folder missing.
        cfg_base = ConfigureApplicationInputs().configure_embed(
            cfg,
            basename,
            root_folder,
            log_to_file=log_to_file,
            placeholders_resolved=loaded_from_file,
        )
        fm = FileManagement()
        cfg_base = fm.router(cfg_base)
    elif config_flag:
        if context.get("CustomInputs") is not None:
            # Keep the YAML literal until its own defaults and overrides are
            # known. Only the two controls needed to load and name it use
            # the outer context alone.
            cfg = dict(context)
            cfg["RunName"] = resolve_placeholders(
                context["RunName"], context, finalize=_run_name_part
            )
            cfg["DefaultInputFile"] = resolve_placeholders(
                context["DefaultInputFile"], context
            )
            # Do not insert the raw document into itself as a template.
            overrides = {
                key: value
                for key, value in (overrides or {}).items()
                if key not in ("CustomInputs", "RunName", "DefaultInputFile")
            }
        fm = FileManagement()
        cfg_base = app_manager.configure(
            cfg,
            library_name,
            basename,
            overrides or {},
            inputfile if loaded_from_file else None,
            root_folder=root_folder,
        )
        if (
            cfg_base.get("basename", basename) != basename
            or cfg_base.get("meta", {}).get("basename", basename) != basename
        ):
            raise ValueError("Configured basename disagrees with the selected workflow")
        cfg_base = fm.router(cfg_base)
        result_folder_dict, cfg_base = app_manager.configure_result_folder(
            None, cfg_base
        )
    else:
        cfg_base = cfg

    logger.info(f"{basename}, application ... START")

    runner_class = runner_registry.get(basename)
    if runner_class is None:
        known = ", ".join(runner_registry.names())
        raise Exception(
            f"Analysis for basename: {basename} not found. ... FAIL (known: {known})"
        )
    cfg_base = runner_class().run(cfg_base)
    if not isinstance(cfg_base, Mapping):
        raise TypeError(
            f"Runner {runner_class.__name__} for basename {basename!r} "
            f"returned {type(cfg_base).__name__}, not a configuration mapping"
        )

    logger.info(f"{basename}, application ... END")
    cfg_base = app_manager.save_cfg(cfg_base=cfg_base)
    return cfg_base
