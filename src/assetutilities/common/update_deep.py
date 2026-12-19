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
    the old one. ``d`` is changed in place. Lists are not copied, so the result
    shares them with ``u``.
    """
    for k, v in u.items():
        # this condition handles the problem
        if not isinstance(d, Mapping):
            # Start a fresh mapping: returning ``u`` itself would let a later
            # merge write into the caller's update values.
            d = {}
        if isinstance(v, Mapping):
            r = update_deep_dictionary(d.get(k, {}), v)
            d[k] = r
        else:
            d[k] = u[k]

    return d
