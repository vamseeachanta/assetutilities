from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from typing import Any, Optional

import yaml
from loguru import logger

from assetutilities.common.update_deep import update_deep_dictionary


def ymlInput(defaultYml: str, updateYml: Optional[str] = None) -> Any:
    with open(defaultYml, encoding="utf-8") as ymlfile:
        cfg = yaml.safe_load(ymlfile)

    if updateYml is not None:
        #  Update values file
        try:
            with open(updateYml, encoding="utf-8") as ymlfile:
                cfgUpdateValues = yaml.safe_load(ymlfile)
            #  Convert to logs
            # print(cfgUpdateValues)
            cfg = update_deep(cfg, cfgUpdateValues)
        except Exception as e:
            # Surface the cause; this handler previously discarded it entirely
            # (issue #80). Fallback behaviour is unchanged.
            logger.warning(
                "Update Input file could not be loaded successfully. Running program default values"
            )
            logger.error(f"Error is : {e}")

    return cfg


def update_deep(
    d: MutableMapping[str, Any], u: Mapping[str, Any]
) -> MutableMapping[str, Any]:
    """Backward-compatible alias of :func:`update_deep_dictionary`."""
    return update_deep_dictionary(d, u)
