from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from typing import Any, Optional

import yaml

from assetutilities.common.update_deep import update_deep_dictionary


def read_update_file(updateYml: str) -> Mapping[str, Any]:
    """Return the values of an update file; a file without values gives ``{}``.

    Raises ``ValueError`` with the file name when the file is missing, is not
    valid YAML or does not hold keys and values. Running on the defaults instead
    would look like a normal run with the wrong input.
    """
    try:
        with open(updateYml, encoding="utf-8") as ymlfile:
            values = yaml.safe_load(ymlfile)
        if values is None:
            return {}
        if not isinstance(values, Mapping):
            raise TypeError(f"expected keys and values, found a {type(values).__name__}")
    except (OSError, UnicodeDecodeError, yaml.YAMLError, TypeError) as e:
        raise ValueError(
            f"Update Input file could not be loaded successfully: {updateYml}: {e}"
        ) from e
    return values


def ymlInput(defaultYml: str, updateYml: Optional[str] = None) -> Any:
    """Load a YAML file and merge the optional update file into it."""
    with open(defaultYml, encoding="utf-8") as ymlfile:
        cfg = yaml.safe_load(ymlfile)
    if cfg is None:
        cfg = {}

    if updateYml is not None:
        cfg = update_deep(cfg, read_update_file(updateYml))

    return cfg


def update_deep(
    d: MutableMapping[str, Any], u: Mapping[str, Any]
) -> MutableMapping[str, Any]:
    """Backward-compatible alias of :func:`update_deep_dictionary`."""
    return update_deep_dictionary(d, u)
