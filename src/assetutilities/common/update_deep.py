from __future__ import annotations

import copy
from collections.abc import Mapping, MutableMapping
from typing import Any


class AttributeDict(dict):  # type: ignore[type-arg]
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.__dict__ = self

    def __deepcopy__(self, memo: dict[int, Any]) -> AttributeDict:
        # The default protocol copies __dict__ (which is self) separately, so the
        # result lost attribute access. Register first to support cycles.
        result = type(self)()
        memo[id(self)] = result
        for key, value in self.items():
            result[copy.deepcopy(key, memo)] = copy.deepcopy(value, memo)
        return result


def update_deep_dictionary(
    d: MutableMapping[str, Any], u: Mapping[str, Any]
) -> MutableMapping[str, Any]:
    """for updating values in deep dictionary"""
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


if __name__ == "__main__":
    pass
    # # update_deep_attribute_dictionary not working
    # example_dictionary = ({'employee': {'name': 'vamsee', 'age': 35, 'marks':{'science':10, 'math': 50}}})
    # # update_dict_to_attribute_dict(example_dictionary)
    # update_deep_attribute_dictionary(example_dictionary)
    # print(type(example_dictionary))
    # print(type(example_dictionary['employee']))
    # print("Finished")
