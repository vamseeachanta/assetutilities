from __future__ import annotations

import json
import os
from collections import OrderedDict
from typing import Any

import yaml
from yaml import SafeDumper

from assetutilities.common._atomic import atomic_open


class NoAliasDumper(SafeDumper):
    """Safe dumper that writes repeated objects in full, without anchors or aliases.

    A subclass, so the setting applies only where this dumper is passed. Before #250
    the module set ``ignore_aliases`` on ``yaml.SafeDumper`` itself, which changed
    every ``yaml.safe_dump`` in the program once this module was imported.
    """

    def ignore_aliases(self, data: Any) -> bool:
        return True


# Name kept for callers that import it.
noalias_dumper = NoAliasDumper


def saveDataJson(data: Any, fileName: str) -> None:
    def check_keys(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate JSON key after serialization")

    with atomic_open(fileName + ".json", "w+", encoding="utf-8") as f:
        json.dump(data, f, allow_nan=False)
        # Check the actual encoded names, including nested numeric and boolean keys.
        f.seek(0)
        json.load(f, object_pairs_hook=check_keys)


class OrderedDumper(NoAliasDumper):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        def represent_dict_order(self: Any, data: Any) -> Any:
            return self.represent_mapping(
                    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, data.items()
                )
        self.add_representer(OrderedDict, represent_dict_order)


def dump_ordered_yaml(
    ordered_data: Any, output_filename: str, Dumper: Any = yaml.Dumper
) -> None:
    class OrderedDumper(Dumper):
        pass

    class UnsortableList(list):
        def sort(self, *args: Any, **kwargs: Any) -> None:
            pass

    class UnsortableOrderedDict(OrderedDict):
        def items(self, *args: Any, **kwargs: Any) -> Any:
            return UnsortableList(OrderedDict.items(self, *args, **kwargs))

    OrderedDumper.add_representer(
        UnsortableOrderedDict, yaml.representer.SafeRepresenter.represent_dict
    )
    with open(output_filename, "w") as f:
        yaml.dump(ordered_data, f, Dumper=OrderedDumper)


def dump_ordered(dictionary: Any) -> str:
    """
    Dump ordered dictionary
    """
    class LocalDumper(yaml.Dumper):
        pass

    LocalDumper.add_representer(
        OrderedDict,
        lambda dumper, data: dumper.represent_mapping(
            "tag:yaml.org,2002:map", data.items()
        ),
    )

    return yaml.dump(dictionary, Dumper=LocalDumper)


def saveDataYaml(data: Any, fileName: str, default_flow_style: Any = False) -> None:
    #     setup_yaml()
    if default_flow_style is None:
        with atomic_open(fileName + ".yml") as f:
            yaml.dump(data, f)
    elif default_flow_style == "NonAlias":
        with atomic_open(fileName + ".yml") as f:
            yaml.dump(data, f, Dumper=noalias_dumper)
    elif default_flow_style == "OrderedDumper":
        with atomic_open(fileName + ".yml") as f:
            yaml.dump(data, f, Dumper=OrderedDumper)
    elif default_flow_style in ("ruamel", "round_trip_dump"):
        # Round-trip (comment/format preserving) dump via the shared ruamel helper.
        # Previously these branches referenced an unimported ``ruamel`` symbol and
        # raised NameError; they now delegate to the canonical ruamel utility so the
        # YAML-split feature and these save paths share one round-trip implementation.
        from assetutilities.modules.yml_utilities.ruamel_yaml import save_yml

        save_yml(data, fileName + ".yml")
    else:
        with atomic_open(fileName + ".yml") as f:
            yaml.dump(data, f, default_flow_style=default_flow_style)


def saveDataFrame(df: Any, fileName: str) -> None:
    # Joined, not "\\"-separated: off Windows a backslash is part of the name.
    df.to_csv(os.path.join("results", "catenary", fileName + ".csv"))


def setup_yaml() -> None:
    """https://stackoverflow.com/a/8661021"""

    def represent_dict_order(self: Any, data: Any) -> Any:
        return self.represent_mapping(
            "tag:yaml.org,2002:map", data.items()
        )
    yaml.add_representer(OrderedDict, represent_dict_order)
