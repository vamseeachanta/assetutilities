from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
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


def _meta(source: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    """Return the ``meta`` block of ``source``; anything but a mapping is refused."""
    meta = source.get("meta")
    if meta is None:
        return {}
    if not isinstance(meta, Mapping):
        raise ValueError(f"{name} meta must be a mapping, not {type(meta).__name__}")
    return meta


def _selectors(source: Mapping[str, Any], name: str) -> list[Any]:
    """Return the runner names ``source`` gives; two different names are refused."""
    found = []
    if "basename" in source:
        found.append(source["basename"])
    meta = _meta(source, name)
    if "basename" in meta:
        found.append(meta["basename"])
    if len(found) == 2 and not (
        isinstance(found[0], str) and isinstance(found[1], str) and found[0] == found[1]
    ):
        raise ValueError(
            f"{name} names two runners: basename {found[0]!r} and "
            f"meta.basename {found[1]!r}"
        )
    return found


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
      A runner named by the overrides (``basename`` or ``meta.basename``) wins
      over the one of ``cfg``, and the result names it in both places that
      ``cfg`` used. Accepted runner name: a registered name as ``str``. Two
      different names in one source, a ``meta`` that is not a mapping, and any
      other value (None, NaN, bool, number, bytes, empty text) raise ValueError
      before any folder is created.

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

    overrides = deepcopy(overrides) if overrides else {}
    # Selectors of the overrides win over those of cfg, in either spelling.
    selected = _selectors(overrides, "overrides")
    if selected:
        basename = selected[0]
        # The merged configuration names the runner that actually runs.
        overrides["basename"] = basename
        if "basename" in _meta(cfg, "cfg"):
            overrides.setdefault("meta", {})["basename"] = basename
    else:
        selected = _selectors(cfg, "cfg")
        if not selected:
            raise ValueError("basename not found in cfg")
        basename = selected[0]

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
