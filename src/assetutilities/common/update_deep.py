from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from typing import Any

# The same class under its old import path.
from assetutilities.common.attribute_dict import AttributeDict

__all__ = ["AttributeDict", "update_deep_dictionary"]


def update_deep_dictionary(
    d: MutableMapping[str, Any], u: Mapping[str, Any]
) -> MutableMapping[str, Any]:
    """Merge ``u`` into ``d`` and return the result.

    Mappings are merged key by key; any other value, including a list, replaces
    the old one. The root changes in place. Copy each updated mapping so that
    overriding a YAML alias leaves its siblings intact. Lists remain shared.
    """
    for k, v in u.items():
        # this condition handles the problem
        if not isinstance(d, Mapping):
            # Start a fresh mapping: returning ``u`` itself would let a later
            # merge write into the caller's update values.
            d = {}
        if isinstance(v, Mapping):
            current = d.get(k, {})
            # SafeLoader creates plain dicts. Preserve other callers' mapping types.
            if type(current) is dict:
                current = current.copy()
            d[k] = update_deep_dictionary(current, v)
        else:
            d[k] = u[k]

    return d
