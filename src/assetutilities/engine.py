from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Optional

# Reader imports
from assetutilities.common.ApplicationManager import ConfigureApplicationInputs

# Loguru logging shim (issue #28). Drop-in replacement for `logging.info(...)`;
# the run-log file is still configured by ApplicationManager via set_logging.
from assetutilities.common.logging_setup import logger
from assetutilities.common.file_management import FileManagement
from assetutilities.common.update_deep import AttributeDict
from assetutilities.common.yml_utilities import WorkingWithYAML
from assetutilities.engine_registry import runner_registry

library_name = "assetutilities"

app_manager = ConfigureApplicationInputs()
wwyaml = WorkingWithYAML()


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

    Additive params (workspace-hub#3297); defaults are byte-identical to today's
    behavior:

    - ``root_folder`` (default None): on the file/default path, explicitly
      override the resolved ``analysis_root_folder`` so all outputs land under
      this dir. None => today's os.getcwd()/input-file-dir resolution.
    - ``log_to_file`` (default True): consumed only by the ``embed`` path; the
      file/default path keeps its forced-file logging regardless.
    - ``embed`` (default False): when True, dispatch the caller's in-memory
      ``cfg`` directly under ``root_folder`` (re-entrant, sandboxed, no-file
      logging) -- the embeddable run path #3282 consumes.
    """
    if overrides and (embed or not config_flag):
        raise ValueError("overrides need the default path: merge them into cfg instead")
    loaded_from_file = cfg is None
    if cfg is None:
        if inputfile is None:
            raise ValueError("engine() needs an input file or a configuration (cfg)")
        app_manager.validate_arguments_run_methods(inputfile, argv=[])
        cfg = wwyaml.ymlInput(inputfile, updateYml=None)
        if not cfg:
            raise ValueError(f"no configuration found in {inputfile}")
        cfg = AttributeDict(cfg)

    overrides = overrides or {}
    if "basename" in overrides:
        basename = overrides["basename"]
    elif "basename" in cfg:
        basename = cfg["basename"]
    elif "basename" in (overrides.get("meta") or {}):
        basename = overrides["meta"]["basename"]
    elif "basename" in (cfg.get("meta") or {}):
        basename = cfg["meta"]["basename"]
    else:
        raise ValueError("basename not found in cfg")

    runner_class = runner_registry.get(basename) if isinstance(basename, str) else None
    if runner_class is None:
        known = ", ".join(runner_registry.names())
        raise ValueError(
            f"Analysis for basename: {basename} not found. ... FAIL (known: {known})"
        )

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
        fm = FileManagement()
        cfg_base = app_manager.configure(
            cfg,
            library_name,
            basename,
            overrides,
            inputfile if loaded_from_file else None,
            root_folder=root_folder,
        )
        cfg_base = fm.router(cfg_base)
        result_folder_dict, cfg_base = app_manager.configure_result_folder(
            None, cfg_base
        )
    else:
        cfg_base = cfg

    logger.info(f"{basename}, application ... START")

    cfg_base = runner_class().run(cfg_base)
    if not isinstance(cfg_base, Mapping):
        raise TypeError(
            f"Runner {runner_class.__name__} for basename {basename!r} "
            f"returned {type(cfg_base).__name__}, not a configuration mapping"
        )

    logger.info(f"{basename}, application ... END")
    cfg_base = app_manager.save_cfg(cfg_base=cfg_base)
    return cfg_base
