from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from os import PathLike, fspath
from typing import Any, Optional

# Reader imports
from assetutilities.common.ApplicationManager import ConfigureApplicationInputs

# Loguru logging shim (issue #28). Drop-in replacement for `logging.info(...)`;
# the run-log file is still configured by ApplicationManager via set_logging.
from assetutilities.common.logging_setup import logger
from assetutilities.common.file_management import FileManagement
from assetutilities.common.update_deep import AttributeDict
from assetutilities.common.yml_utilities import WorkingWithYAML
from assetutilities.engine_registry import EngineRunner, runner_registry

library_name = "assetutilities"

app_manager = ConfigureApplicationInputs()
wwyaml = WorkingWithYAML()


def _meta(source: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    """Read optional mapping metadata from a named configuration mapping."""
    meta = source.get("meta", {})
    if not isinstance(meta, Mapping):
        raise ValueError(f"{name} meta must be a mapping, not {type(meta).__name__}")
    return meta


def _selectors(
    source: Mapping[str, Any], name: str
) -> tuple[str, type[EngineRunner]] | None:
    """Resolve a named mapping's optional, matching registered runner names."""
    if not isinstance(source, Mapping):
        raise ValueError(f"{name} must be a mapping")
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
    if not found:
        return None
    basename = found[0]
    runner = runner_registry.get(basename) if isinstance(basename, str) else None
    if runner is None:
        known = ", ".join(runner_registry.names())
        raise ValueError(
            f"Analysis for basename: {basename} not found. ... FAIL (known: {known})"
        )
    return basename, runner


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

    Supply a YAML file path (``inputfile``) or an in-memory mapping (``cfg``).
    When both are given, only ``cfg`` is read. The input and optional
    ``overrides`` mapping may each specify ``basename`` or ``meta.basename``.
    Within each source these must be identical registered strings if both
    occur. Omit ``meta`` or give a mapping, including an empty one. Null is
    invalid. Both sources are validated before setup. An override wins over
    a valid input name and may supply a missing one. The selected spelling
    survives the merge with packaged defaults.

    Paths are nonempty text or text path objects. ``root_folder`` redirects
    outputs and is required for embedded runs. The three switches accept
    Python booleans. With ``config_flag=False`` the runner gets the original
    configuration directly. With ``embed=True`` it gets a per-call configuration
    without packaged defaults and ``log_to_file`` controls logging. Overrides
    are supported only on the default, configured path.
    """
    for field, flag in (
        ("config_flag", config_flag), ("log_to_file", log_to_file), ("embed", embed)
    ):
        if not isinstance(flag, bool):
            raise ValueError(f"{field} must be a boolean")
    for field, path in (("inputfile", inputfile), ("root_folder", root_folder)):
        if path is not None:
            value = fspath(path) if isinstance(path, PathLike) else path
            if not isinstance(value, str) or not value.strip() or "\0" in value:
                raise ValueError(f"{field} must be a nonempty text path")

    if overrides is None:
        overrides = {}
    override_runner = _selectors(overrides, "overrides")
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

    input_runner = _selectors(cfg, "cfg")
    selected = override_runner or input_runner
    if selected is None:
        raise ValueError("basename not found in cfg")
    basename, runner_class = selected
    if loaded_from_file:
        cfg = AttributeDict(cfg)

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
        # Merge the selected spelling last, even when a nested alias shares
        # a defaults file whose top-level basename uses the canonical name.
        overrides = {**overrides, "basename": basename}
        if "basename" in _meta(cfg, "cfg"):
            overrides["meta"] = {**overrides.get("meta", {}), "basename": basename}
        fm = FileManagement()
        cfg_base = app_manager.configure(
            cfg,
            library_name,
            basename,
            deepcopy(overrides),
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
