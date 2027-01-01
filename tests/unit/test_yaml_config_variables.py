"""Config integration for #59; expected values use direct text substitution.

Syntax sources: YAML 1.2.2 (2021), sections 3.2.2.2 and 7.1;
Jinja 3.1 template documentation, Variables and Escaping. Fixture numbers
are arbitrary input data, not engineering constants or acceptance limits.
"""

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml
from loguru import logger

from assetutilities.common.ApplicationManager import ConfigureApplicationInputs
from assetutilities.common.yml_utilities import (
    WorkingWithYAML,
    resolve_placeholders,
    ymlInput,
)

EXAMPLE = (
    Path(__file__).resolve().parents[2]
    / "docs/modules/yml_utilities/examples/variables.yml"
)


@pytest.mark.parametrize("loader", [ymlInput, WorkingWithYAML().ymlInput])
def test_loader_resolves_example(loader):
    """By hand: label=sample; output='results/' + 'sample' + '.csv'."""
    cfg = loader(str(EXAMPLE))
    assert cfg["data"]["groups"] == [
        {"label": "sample", "target": {"folder": "results"}}
    ]
    assert cfg["output"] == "results/sample.csv"
    assert cfg["placeholder_tests"]["method"] == "placeholder"
    assert cfg["placeholder_tests"]["library"] == "assetutilities"


def test_resolution_after_update_merge(tmp_path):
    """By hand: update changes label to revised, so output=revised.csv."""
    default = tmp_path / "default.yml"
    default.write_text(
        'label: original\noutput: "{{ label }}.csv"\n', encoding="utf-8", newline="\n"
    )
    update = tmp_path / "update.yml"
    update.write_text("label: revised\n", encoding="utf-8", newline="\n")
    assert ymlInput(str(default), str(update))["output"] == "revised.csv"


def test_resolution_after_stream_merge(tmp_path):
    """The second document supplies label; substitution gives sample.csv."""
    source = tmp_path / "stream.yml"
    source.write_text(
        'output: "{{ label }}.csv"\n---\nlabel: sample\n',
        encoding="utf-8",
        newline="\n",
    )
    assert ymlInput(str(source))["output"] == "sample.csv"


def test_application_merge_uses_final_context(tmp_path):
    """By hand: argument label wins; base/{{ label }} becomes base/final."""
    manager = ConfigureApplicationInputs()
    manager.ApplicationInputFile = str(tmp_path / "packaged.yml")
    manager.ApplicationInputFile_dict = {
        "folder": "base",
        "output": "{{ folder }}/{{ label }}",
    }
    custom = tmp_path / "custom.yml"
    custom.write_text(
        'label: custom\ncopy: "{{ output }}"\n', encoding="utf-8", newline="\n"
    )
    manager.customYaml = str(custom)
    manager.CustomInputs = None
    original = deepcopy(manager.ApplicationInputFile_dict)
    cfg = manager.generateYMLInput({}, {"label": "final"})
    assert cfg["output"] == "base/final"
    # One pass renders the original output value, without expanding it again.
    assert cfg["copy"] == "{{ folder }}/{{ label }}"
    assert manager.ApplicationInputFile_dict == original


def test_application_defaults_without_custom_file(tmp_path):
    """By hand: the packaged label is substituted even without custom input."""
    manager = ConfigureApplicationInputs()
    manager.ApplicationInputFile = str(tmp_path / "packaged.yml")
    manager.ApplicationInputFile_dict = {"label": "base", "copy": "{{ label }}"}
    manager.customYaml = None
    manager.CustomInputs = None
    assert manager.generateYMLInput({}, {})["copy"] == "base"


def test_embedded_configuration_resolves_before_filename(tmp_path):
    """By hand: meta.label becomes sample, so overwrite name is probe_sample."""
    cfg = {
        "label": "sample",
        "meta": {"label": "{{ label }}"},
        "default": {"log_level": "INFO", "config": {"overwrite": {"output": True}}},
    }
    original = deepcopy(cfg)
    result = ConfigureApplicationInputs().configure_embed(
        cfg, "probe", str(tmp_path), log_to_file=False
    )
    assert result["Analysis"]["file_name_for_overwrite"] == "probe_sample"
    assert cfg == original


def test_plain_scalars_and_template_newlines_preserved():
    """No YAML reparse: number and flag retain types; substitutions are strings."""
    data = {
        "number": 7,
        "flag": False,
        "nothing": None,
        "text": "plain\n",
        "copy": "{{ number }}\n",
        "yaml_text": "{{ value }}",
        "value": "yes: [a, b] # text",
    }
    result = resolve_placeholders(data)
    assert result == {**data, "copy": "7\n", "yaml_text": "yes: [a, b] # text"}
    assert result is not data


@pytest.mark.parametrize("value", ["{{ missing }}", "{{ invalid", "{{ ''.__class__ }}"])
def test_unresolved_invalid_and_unsafe_templates_remain_literal(value):
    """Undefined, malformed and sandbox-blocked expressions retain their text."""
    assert resolve_placeholders({"value": value}) == {"value": value}


def test_escaped_template_is_rendered_only_once():
    """Jinja Escaping: raw block prints literal braces, not the referenced value."""
    data = {"label": "sample", "copy": "{% raw %}{{ label }}{% endraw %}"}
    assert resolve_placeholders(data)["copy"] == "{{ label }}"


def test_recursive_alias_preserves_graph(tmp_path):
    """YAML 1.2.2 sections 3.2.2.2 and 7.1 describe shared alias nodes."""
    source = tmp_path / "recursive.yml"
    source.write_text(
        "label: sample\nnode: &node\n  self: *node\n", encoding="utf-8", newline="\n"
    )
    result = ymlInput(str(source))
    assert result["node"]["self"] is result["node"]


def test_engine_loads_example_through_standard_cfg_path(tmp_path, monkeypatch):
    """By hand: engine must return placeholder and results/sample.csv unchanged."""
    from assetutilities.engine import engine

    source = tmp_path / "variables.yml"
    source.write_text(
        EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
    )
    monkeypatch.chdir(tmp_path)
    cfg = engine(inputfile=str(source), root_folder=str(tmp_path))
    assert cfg["output"] == "results/sample.csv"
    assert cfg["placeholder_tests"]["method"] == "placeholder"
    assert cfg["placeholder_tests"]["library"] == "assetutilities"
    assert list((tmp_path / "results").glob("*.yml"))


def test_engine_override_makes_expression_valid(tmp_path):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    source.write_text(
        "basename: yaml_utilities\n"
        "parts: 0\n"
        'portion: "{{ 12 / parts }}"\n'
        "file_management: {flag: false}\n",
        encoding="utf-8",
    )
    result = engine(inputfile=str(source), overrides={"parts": 3})
    assert result["portion"] == "4.0"


@pytest.mark.parametrize(
    "selector", ['basename: "{{ workflow }}"', 'meta: {basename: "{{ workflow }}"}']
)
def test_engine_override_selects_defaults_and_runner(tmp_path, monkeypatch, selector):
    from assetutilities.engine import engine
    from assetutilities.engine_registry import FileManagementRunner

    source = tmp_path / "input.yml"
    source.write_text(
        "workflow: yaml_utilities\n" + selector + "\nfile_management: {flag: false}\n",
        encoding="utf-8",
    )
    calls = []

    def record_run(self, cfg):
        calls.append(cfg["Analysis"]["basename"])
        return cfg

    monkeypatch.setattr(FileManagementRunner, "run", record_run)
    result = engine(inputfile=str(source), overrides={"workflow": "file_management"})
    assert calls == ["file_management"]
    assert result["basename"] == "file_management"
    assert result["file_management"]["filename"]["extension"] == []


def test_engine_rejects_changed_selector_after_defaults(tmp_path):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    source.write_text(
        """basename: "{{ 'file_management' if default is defined else 'yaml_utilities' }}"
file_management: {flag: false}
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="basename"):
        engine(inputfile=str(source))


@pytest.fixture
def custom_results(tmp_path):
    from assetutilities.engine import engine

    output = tmp_path / "output"
    for case in ("A", "B"):
        source = tmp_path / f"input-{case}.yml"
        source.write_text(
            "basename: yaml_utilities\n"
            f"job: {case}\n"
            'RunName: "{{ job }}"\n'
            "DefaultInputFile: null\n"
            "parts: 3\n"
            "CustomInputs: |\n"
            "  file_management: {flag: false}\n"
            f"  case: {case}\n"
            '  total: "{{ 12 * (parts | default(1)) }}"\n',
            encoding="utf-8",
        )
        engine(inputfile=str(source), root_folder=str(output))
    return {
        path.name: yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in (output / "results").glob("*.yml")
    }


def test_custom_inputs_keep_both_run_names(custom_results):
    assert {name: cfg["case"] for name, cfg in custom_results.items()} == {
        "A.yml": "A",
        "B.yml": "B",
    }


def test_custom_inputs_use_outer_variables(custom_results):
    assert {cfg["total"] for cfg in custom_results.values()} == {"36"}


@pytest.mark.parametrize(
    ("overrides", "expected"), [(None, "36"), ({"items": [4, 5]}, "48")]
)
def test_custom_file_can_use_outer_variable_named_items(tmp_path, overrides, expected):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    source.write_text(
        """\
basename: yaml_utilities
items: [3, 4, 5]
RunName: A
DefaultInputFile: null
CustomInputs: |
  file_management: {flag: false}
  total: "{{ 12 * items[0] }}"
""",
        encoding="utf-8",
    )
    output = tmp_path / "output"
    result = engine(inputfile=str(source), root_folder=str(output), overrides=overrides)
    saved = yaml.safe_load((output / "results/A.yml").read_text(encoding="utf-8"))
    for data in (result, saved):
        assert data["total"] == expected
        assert data.get("items") == (overrides or {}).get("items")


def test_null_custom_override_keeps_each_file_run(tmp_path):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    for case in ("A", "B"):
        source.write_text(
            "basename: yaml_utilities\n"
            f"job: {case}\n"
            'RunName: "{{ job }}"\n'
            "DefaultInputFile: null\n"
            "CustomInputs: |\n"
            "  file_management: {flag: false}\n"
            f"  case: {case}\n",
            encoding="utf-8",
        )
        engine(
            inputfile=str(source),
            root_folder=str(tmp_path),
            overrides={"CustomInputs": None},
        )
    assert {
        path.name: yaml.safe_load(path.read_text(encoding="utf-8"))["case"]
        for path in (tmp_path / "results").glob("*.yml")
    } == {"A.yml": "A", "B.yml": "B"}
    assert {path.stem for path in (tmp_path / "logs").glob("*.log")} == {"A", "B"}


@pytest.mark.parametrize("from_file", [False, True])
def test_custom_values_override_aliased_outer_mappings_independently(tmp_path, from_file):
    from assetutilities.engine import engine

    text = """\
basename: yaml_utilities
job: A
RunName: "{{ job }}"
DefaultInputFile: null
left: &shared {parts: 3}
right: *shared
CustomInputs: |
  file_management: {flag: false}
  left: {parts: 3}
  right: {parts: 1}
  total: "{{ 12 * left.parts }}"
"""
    if from_file:
        source = tmp_path / "input.yml"
        source.write_text(text, encoding="utf-8")
        result = engine(inputfile=str(source), root_folder=str(tmp_path))
    else:
        cfg = yaml.safe_load(text)
        result = engine(cfg=cfg, root_folder=str(tmp_path))
        assert cfg["left"] is cfg["right"]
        assert cfg["left"]["parts"] == 3
    saved = yaml.safe_load((tmp_path / "results/A.yml").read_text(encoding="utf-8"))
    for data in (result, saved):
        assert data["left"]["parts"] == 3
        assert data["right"]["parts"] == 1
        assert data["total"] == "36"


def test_custom_override_does_not_change_aliased_outer_run_name(tmp_path):
    from assetutilities.engine import engine

    shared = {"job": "A"}
    shared["self"] = shared
    cfg = {
        "basename": "yaml_utilities",
        "left": shared,
        "right": shared,
        "RunName": "{{ left.job }}",
        "DefaultInputFile": None,
        "CustomInputs": "file_management: {flag: false}",
    }
    result = engine(
        cfg=cfg, root_folder=str(tmp_path), overrides={"right": {"job": "B"}}
    )
    assert result["Analysis"]["file_name"] == "A"
    assert result["right"]["job"] == "B"
    assert shared["job"] == "A"
    assert shared["self"] is shared


@pytest.mark.parametrize("target", ["input", "base", "hardlink", "log"])
def test_custom_output_collision_preserves_inputs(tmp_path, target):
    from assetutilities.engine import engine

    results = tmp_path / "results"
    results.mkdir()
    source = results / "input.yml"
    base = results / "base.yml"
    base.write_text("parts: 3\n", encoding="utf-8")
    cfg = {
        "basename": "yaml_utilities",
        "job": "A",
        "RunName": "{{ job }}",
        "DefaultInputFile": None if target == "input" else str(base),
        "CustomInputs": "file_management: {flag: false}",
    }
    source.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    original = source.read_bytes(), base.read_bytes()
    if target == "hardlink":
        (results / "hardlink.yml").hardlink_to(source)
    if target == "log":
        (tmp_path / "logs").mkdir()
        (tmp_path / "logs/log.log").symlink_to(base)

    with pytest.raises(ValueError, match="input"):
        engine(
            inputfile=str(source), root_folder=str(tmp_path), overrides={"job": target}
        )
    assert (source.read_bytes(), base.read_bytes()) == original
    if target != "log":
        assert not (tmp_path / "logs" / f"{target}.log").exists()


@pytest.mark.parametrize(
    "selector", [{"basename": "{{ workflow }}"}, {"meta": {"basename": "{{ workflow }}"}}]
)
def test_custom_selector_must_still_match_after_defaults(tmp_path, monkeypatch, selector):
    from assetutilities.common.file_management import FileManagement
    from assetutilities.engine import engine

    base = tmp_path / "base.yml"
    base.write_text("workflow: file_management\n", encoding="utf-8")
    cfg = {
        **selector,
        "workflow": "yaml_utilities",
        "RunName": "A",
        "DefaultInputFile": str(base),
        "CustomInputs": "file_management: {flag: false}",
    }
    monkeypatch.setattr(FileManagement, "router", lambda *_: pytest.fail("routed files"))
    with pytest.raises(ValueError, match="basename"):
        engine(cfg=cfg, root_folder=str(tmp_path))
    assert not (tmp_path / "results/A.yml").exists()


def test_custom_run_cannot_overwrite_its_input(tmp_path):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    original = (
        "basename: yaml_utilities\n"
        "job: A\n"
        'RunName: "{{ job }}"\n'
        "DefaultInputFile: null\n"
        "CustomInputs: |\n"
        "  file_management: {flag: false}\n"
        "  case: A\n"
    )
    source.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError, match="RunName"):
        engine(
            inputfile=str(source),
            root_folder=str(tmp_path),
            overrides={"job": source.resolve().with_suffix("").as_posix()},
        )
    assert source.read_text(encoding="utf-8") == original
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("name", ["../out", r"..\out", "C:out", ".", "..", "bad\nname"])
def test_custom_run_rejects_paths_even_with_null_override(tmp_path, name):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "{{ job }}",
        "DefaultInputFile": None,
        "CustomInputs": "file_management: {flag: false}",
    }
    with pytest.raises(ValueError, match="RunName"):
        engine(
            cfg=cfg,
            root_folder=str(tmp_path),
            overrides={"CustomInputs": None, "job": name},
        )
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("missing", [None, float("nan")], ids=["None", "NaN"])
def test_missing_run_name_override_keeps_earlier_runs(tmp_path, missing):
    """The second reader's R6 case: each run must stop before it writes."""
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    output = tmp_path / "output"
    for case in ("A", "B"):
        source.write_text(
            "basename: yaml_utilities\n"
            f"job: {case}\n"
            'RunName: "{{ job }}"\n'
            "DefaultInputFile: null\n"
            "CustomInputs: |\n"
            "  file_management: {flag: false}\n"
            f"  case: {case}\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="RunName"):
            engine(
                inputfile=str(source),
                root_folder=str(output),
                overrides={"job": missing},
            )
    assert not output.exists()


@pytest.mark.parametrize(
    "value",
    [
        None,
        float("nan"),
        np.float32("nan"),
        float("inf"),
        True,
        np.bool_(True),
        np.ma.masked,
        timedelta(hours=1),
        np.timedelta64(1, "D"),
        datetime(2026, 12, 30, 10, 42),
        datetime(2026, 12, 30).date(),
        np.datetime64("2026-12-30"),
        complex(1, 2),
        [1],
        {"a": 1},
    ],
    ids=repr,
)
@pytest.mark.parametrize("template", ["{{ job }}", "run_{{ meta.job }}"])
def test_custom_run_name_refuses_non_name_values(tmp_path, value, template):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "meta": {"job": "A"},
        "RunName": template,
        "DefaultInputFile": None,
        "CustomInputs": "file_management: {flag: false}",
    }
    with pytest.raises(ValueError, match="RunName"):
        engine(
            cfg=cfg,
            root_folder=str(tmp_path),
            overrides={"job": value, "meta": {"job": value}},
        )
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("value", "stem"), [("A", "A"), (np.int32(7), "7"), (2.5, "2.5"), (0, "0")]
)
def test_custom_run_name_accepts_text_and_finite_numbers(tmp_path, value, stem):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "{{ job }}",
        "DefaultInputFile": None,
        "CustomInputs": "file_management: {flag: false}\ncase: x",
    }
    engine(cfg=cfg, root_folder=str(tmp_path), overrides={"job": value})
    assert [path.name for path in (tmp_path / "results").glob("*.yml")] == [
        f"{stem}.yml"
    ]
    assert [path.stem for path in (tmp_path / "logs").glob("*.log")] == [stem]


def test_custom_run_rejects_paths_in_rendered_label(tmp_path):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": None,
        "CustomInputs": 'file_management: {flag: false}\nmeta: {label: "{{ suffix }}"}',
    }
    with pytest.raises(ValueError, match="label"):
        engine(cfg=cfg, root_folder=str(tmp_path), overrides={"suffix": "x/../../out"})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("from_defaults", [False, True])
def test_custom_total_uses_merged_parts(tmp_path, from_defaults):
    from assetutilities.engine import engine

    defaults = tmp_path / "base.yml"
    if from_defaults:
        defaults.write_text("parts: 3\n", encoding="utf-8")
    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": defaults if from_defaults else None,
        "CustomInputs": (
            "file_management: {flag: false}\n"
            'total: "{{ 12 * (parts | default(1)) }}"\n'
        ),
    }
    if not from_defaults:
        cfg["CustomInputs"] += "parts: 3\n"
    result = engine(cfg=cfg, root_folder=str(tmp_path))
    saved = yaml.safe_load((tmp_path / "results/test.yml").read_text(encoding="utf-8"))
    assert result["parts"] == saved["parts"] == 3
    assert result["total"] == saved["total"] == "36"


@pytest.mark.parametrize("replace_text", [False, True])
def test_custom_override_skips_replaced_expression(tmp_path, replace_text):
    from assetutilities.engine import engine

    text = 'file_management: {flag: false}\nportion: "{{ 12 / parts }}"'
    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": None,
        "parts": 0,
        "CustomInputs": text,
    }
    overrides = {"portion": 4}
    if replace_text:
        cfg["CustomInputs"] = "unused: true"
        overrides["CustomInputs"] = text
    result = engine(cfg=cfg, overrides=overrides, root_folder=str(tmp_path))
    saved = yaml.safe_load((tmp_path / "results/test.yml").read_text(encoding="utf-8"))
    assert result["portion"] == saved["portion"] == 4
    assert "unused" not in saved


def test_custom_templates_render_once_without_copying_outer_data(tmp_path):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": None,
        "outer": "{{ parts }}",
        "parts": 0,
        "CustomInputs": (
            "file_management: {flag: false}\n"
            "parts: 3\n"
            'literal: "{{ outer }}"\n'
            'total: "{{ 12 * parts }}"\n'
            "column: [null, null, null]\n"
            "missing: .nan\n"
        ),
    }
    result = engine(cfg=cfg, root_folder=str(tmp_path))
    saved = yaml.safe_load((tmp_path / "results/test.yml").read_text(encoding="utf-8"))
    for data in (result, saved):
        assert data["literal"] == "{{ parts }}"
        assert "outer" not in data
        assert data["total"] == "36"
        assert data["column"] == [None, None, None]
        assert np.isnan(data["missing"])


def test_custom_templates_can_use_nested_outer_and_inner_values(tmp_path):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": None,
        "batch": {"amount": 12, "parts": 0},
        "CustomInputs": (
            "file_management: {flag: false}\n"
            "batch: {parts: 3}\n"
            'portion: "{{ batch.amount / batch.parts }}"\n'
        ),
    }
    result = engine(cfg=cfg, root_folder=str(tmp_path))
    assert result["portion"] == "4.0"
    assert result["batch"] == {"parts": 3}
    assert cfg["batch"] == {"amount": 12, "parts": 0}


@pytest.mark.parametrize("path", [" ", "{{ missing }}", "bad\x00path"])
def test_custom_default_path_requires_resolved_text(tmp_path, path):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": path,
        "CustomInputs": "file_management: {flag: false}",
    }
    with pytest.raises(ValueError, match="DefaultInputFile"):
        engine(cfg=cfg, root_folder=str(tmp_path))


@pytest.mark.parametrize(
    ("field", "value"),
    [("run_dict", np.ma.masked), ("cfg_argv_dict", np.timedelta64(1, "D"))],
)
def test_application_merge_requires_mappings(tmp_path, field, value):
    manager = ConfigureApplicationInputs()
    manager.ApplicationInputFile = str(tmp_path / "base.yml")
    manager.ApplicationInputFile_dict = {}
    manager.get_custom_file({})
    args = {"run_dict": {}, "cfg_argv_dict": {}, field: value}
    with pytest.raises(TypeError, match=field):
        manager.generateYMLInput(**args)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("run_dict", np.nan),
        ("cfg", None),
        ("basename", np.int32(1)),
        ("root_folder", " "),
        ("log_to_file", np.bool_(False)),
    ],
)
def test_application_rejects_invalid_output_controls(tmp_path, monkeypatch, field, value):
    monkeypatch.chdir(tmp_path)
    manager = ConfigureApplicationInputs()
    manager.get_custom_file({"CustomInputs": "case: A"})
    args = {
        "run_dict": {"RunName": "test"},
        "basename": "yaml_utilities",
        "cfg": {},
        "root_folder": str(tmp_path),
        field: value,
    }
    with pytest.raises((TypeError, ValueError), match=field):
        manager.get_application_configuration_parameters(**args)
    assert not list(tmp_path.iterdir())


def test_custom_inputs_render_default_path_before_loading_defaults(tmp_path):
    from assetutilities.engine import engine

    (tmp_path / "base.yml").write_text("parts: 3\n", encoding="utf-8")
    source = tmp_path / "input.yml"
    source.write_text(
        "basename: yaml_utilities\n"
        "RunName: test\n"
        f"folder: {tmp_path.as_posix()}\n"
        'DefaultInputFile: "{{ folder }}/base.yml"\n'
        "CustomInputs: |\n"
        "  file_management: {flag: false}\n"
        '  portion: "{{ 12 / parts }}"\n',
        encoding="utf-8",
    )
    result = engine(inputfile=str(source), root_folder=str(tmp_path))
    saved = yaml.safe_load((tmp_path / "results/test.yml").read_text(encoding="utf-8"))
    assert result["portion"] == saved["portion"] == "4.0"


def test_custom_inputs_render_with_overrides_without_mutating_cfg(tmp_path):
    from assetutilities.engine import engine

    (tmp_path / "base.yml").write_text("loaded: true\n", encoding="utf-8")
    cfg = {
        "basename": "yaml_utilities",
        "RunName": "{{ job }}",
        "job": "old",
        "folder": "absent",
        "DefaultInputFile": "{{ folder }}/base.yml",
        "parts": 0,
        "CustomInputs": 'file_management: {flag: false}\nportion: "{{ 12 / parts }}"',
    }
    original = deepcopy(cfg)
    overrides = {"job": "new", "folder": str(tmp_path), "parts": np.int32(3)}
    result = engine(cfg=cfg, overrides=overrides, root_folder=str(tmp_path))
    assert result["loaded"] is True
    assert result["portion"] == "4.0"
    assert (tmp_path / "results/new.yml").is_file()
    assert cfg == original


@pytest.mark.parametrize(
    "name",
    [
        True,
        np.bool_(False),
        np.int32(3),
        np.ma.masked,
        np.nan,
        None,
        timedelta(days=1),
        np.timedelta64(1, "ns"),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        1 + 0j,
        " ",
        "{{ broken",
        "{{ missing }}",
    ],
)
def test_custom_inputs_require_a_resolved_run_name(tmp_path, name):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": name,
        "DefaultInputFile": None,
        "CustomInputs": "file_management: {flag: false}",
    }
    with pytest.raises(ValueError, match="RunName"):
        engine(cfg=cfg, root_folder=str(tmp_path))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("inputfile", np.int32(42)),
        ("root_folder", " "),
        ("cfg", np.nan),
        ("overrides", np.ma.masked),
        ("config_flag", np.bool_(True)),
        ("log_to_file", None),
        ("embed", np.timedelta64(0, "ns")),
    ],
)
def test_engine_rejects_invalid_controls_before_dispatch(
    tmp_path, monkeypatch, field, value
):
    from assetutilities.engine import engine

    monkeypatch.chdir(tmp_path)
    args = {"cfg": {"basename": "yaml_utilities", "file_management": {"flag": False}}}
    if field == "inputfile":
        args.clear()
    args[field] = value
    with pytest.raises((ValueError, TypeError), match=field):
        engine(**args)


@pytest.mark.parametrize(
    "filename", ["variable_example_1.yml", "variable_example_2.yml"]
)
def test_original_issue_examples_load(filename):
    """By hand: both examples reuse the scalar defined at the document root."""
    source = (
        Path(__file__).resolve().parents[1]
        / "modules/yml_utilities/yml/variables"
        / filename
    )
    cfg = ymlInput(str(source))
    assert cfg["data"]["groups"][0]["label"] == cfg["define"]


@pytest.mark.parametrize("from_file", [False, True])
@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{% raw %}{{ label }}{% endraw %}", "{{ label }}"),
        ("{{ indirect }}", "{{ label }}"),
    ],
)
def test_embedded_engine_renders_once(tmp_path, from_file, template, expected):
    """File and mapping inputs retain literal braces after a single pass."""
    import yaml

    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "label": "sample",
        "indirect": "{{ label }}",
        "copy": template,
        "default": {"log_level": "INFO", "config": {"overwrite": {"output": True}}},
        "file_management": {"flag": False},
    }
    original = deepcopy(cfg)
    if from_file:
        source = tmp_path / "input.yml"
        source.write_text(yaml.safe_dump(cfg), encoding="utf-8", newline="\n")
        result = engine(inputfile=str(source), embed=True, root_folder=str(tmp_path))
    else:
        result = engine(cfg=cfg, embed=True, root_folder=str(tmp_path))
    assert result["copy"] == expected
    assert cfg == original


@pytest.mark.parametrize("explicit_context", [False, True])
@pytest.mark.parametrize(
    "template",
    [
        '{{ nested.labels.append("changed") }}',
        '{{ nested.update({"label": "changed"}) }}',
    ],
)
def test_rendering_preserves_nested_context(template, explicit_context):
    """Templates cannot mutate caller lists or mappings through public methods."""
    context = {"nested": {"labels": [], "label": "sample"}, "output": template}
    original = deepcopy(context)
    result = resolve_placeholders(context, context if explicit_context else None)
    assert context == original
    assert result["nested"] == original["nested"]
    assert result["output"] == template


def test_embedded_rendering_preserves_nested_caller_data(tmp_path):
    """The automatic embedded render cannot append to caller-owned lists."""
    cfg = {
        "nested": {"labels": []},
        "output": '{{ nested.labels.append("changed") }}',
        "default": {"log_level": "INFO", "config": {"overwrite": {"output": True}}},
    }
    original = deepcopy(cfg)
    result = ConfigureApplicationInputs().configure_embed(cfg, "probe", str(tmp_path))
    assert cfg == original
    assert result["nested"] == original["nested"]


@pytest.mark.parametrize("loader", [ymlInput, WorkingWithYAML().ymlInput])
@pytest.mark.parametrize(
    ("entry", "key", "expected"),
    [("2024: annual", 2024, "annual"), ("on: push", True, "push")],
)
def test_loader_renders_with_non_string_root_keys(
    tmp_path, loader, entry, key, expected
):
    """Non-string YAML keys survive; the string label still renders once."""
    source = tmp_path / "mixed.yml"
    source.write_text(
        entry + '\nlabel: sample\noutput: "{{ label }}"\n',
        encoding="utf-8",
        newline="\n",
    )
    result = loader(source.as_posix())
    assert result[key] == expected
    assert result["output"] == "sample"


def test_application_merge_renders_with_non_string_root_keys(tmp_path):
    """The application loader accepts the same mixed-key context as YAML input."""
    manager = ConfigureApplicationInputs()
    manager.ApplicationInputFile = (tmp_path / "packaged.yml").as_posix()
    manager.ApplicationInputFile_dict = {
        2024: "annual",
        "label": "sample",
        "copy": "{{ label }}",
    }
    manager.customYaml = None
    manager.CustomInputs = None
    result = manager.generateYMLInput({}, {})
    assert result[2024] == "annual"
    assert result["copy"] == "sample"


def test_type_error_in_template_retains_literal():
    """An incompatible operation is rejected without discarding the input text."""
    template = "{{ 1 + 'sample' }}"
    assert resolve_placeholders({"output": template})["output"] == template


@pytest.mark.parametrize("loader", [ymlInput, WorkingWithYAML().ymlInput])
def test_loader_opt_out_keeps_templates_after_all_merges(tmp_path, loader):
    """Opting out preserves expressions, escaped braces and Jinja comments."""
    source = tmp_path / "source.yml"
    source.write_text(
        'label: original\ncopy: "{{ label }}"\nmath: "$10^{{3}}$"\n'
        'comment: "before{# keep #}after"\n---\nextra: stream\n',
        encoding="utf-8",
        newline="\n",
    )
    update = tmp_path / "update.yml"
    update.write_text("label: revised\n", encoding="utf-8", newline="\n")
    result = loader(source.as_posix(), update.as_posix(), resolve_placeholders=False)
    assert result == {
        "label": "revised",
        "copy": "{{ label }}",
        "math": "$10^{{3}}$",
        "comment": "before{# keep #}after",
        "extra": "stream",
    }


@pytest.mark.parametrize("contents_only", [False, True])
def test_comparison_reports_template_and_literal_as_different(tmp_path, contents_only):
    """Comparisons record the original string, rather than its rendered value."""
    import yaml

    source = tmp_path / "source.yml"
    target = tmp_path / "target.yml"
    source.write_text(
        'label: sample\ncopy: "{{ label }}"\n', encoding="utf-8", newline="\n"
    )
    target.write_text("label: sample\ncopy: sample\n", encoding="utf-8", newline="\n")
    cfg = {"file_name1": source.as_posix(), "file_name2": target.as_posix()}
    helper = WorkingWithYAML()
    if contents_only:
        cfg["map_list"] = {"file_name1": ["copy"], "file_name2": ["copy"]}
        helper.compare_yaml_file_contents_deepdiff(cfg)
    else:
        helper.compare_yaml_files_deepdiff(cfg)
    outputs = list(tmp_path.glob("wwyaml_*_values_changed.yml"))
    assert len(outputs) == 1
    changes = yaml.safe_load(outputs[0].read_text(encoding="utf-8"))
    assert list(changes.values()) == [
        {"old_value": "{{ label }}", "new_value": "sample"}
    ]


@pytest.mark.parametrize("helper", ["analyze_yaml_keys", "compare_yaml_root_keys"])
def test_key_helpers_do_not_render_template_values(tmp_path, helper):
    """Key-only analysis must not evaluate expressions stored as template data."""
    source = tmp_path / "keys.yml"
    source.write_text('value: "{{ 1 / 0 }}"\n', encoding="utf-8", newline="\n")
    operation = getattr(WorkingWithYAML(), helper)
    operation(*([source.as_posix()] * (2 if helper == "compare_yaml_root_keys" else 1)))


@pytest.mark.parametrize(
    "template", ["{% raw %}{{ label }}{% endraw %}", "{{ indirect }}"]
)
def test_placeholder_diagnostic_reports_already_resolved_value(
    template, yaml_diagnostic_records
):
    """A diagnostic reports the single-pass result without rendering it again."""
    cfg = resolve_placeholders(
        {
            "label": "sample",
            "indirect": "{{ label }}",
            "placeholder_tests": {"method": template},
        }
    )
    assert WorkingWithYAML().test_variable_placeholder(cfg) == (True, "{{ label }}")
    assert yaml_diagnostic_records == [
        ("INFO", "yml key placeholder is reusable: {{ label }}")
    ]


@pytest.fixture
def yaml_diagnostic_records():
    """Capture diagnostics without depending on the configured output sinks."""
    records = []
    sink = logger.add(
        lambda message: records.append(
            (message.record["level"].name, message.record["message"])
        )
    )
    try:
        yield records
    finally:
        logger.remove(sink)


def test_single_variable_diagnostic_uses_logger(yaml_diagnostic_records):
    cfg = {"data": {"groups": [{"label": "sample"}]}}
    assert WorkingWithYAML().test_single_variable(cfg) == (True, "sample")
    assert yaml_diagnostic_records == [("INFO", "Label is reusable: sample")]


def test_unreadable_update_logs_errors_and_preserves_cause(
    tmp_path, yaml_diagnostic_records
):
    manager = ConfigureApplicationInputs()
    manager.ApplicationInputFile = (tmp_path / "packaged.yml").as_posix()
    manager.ApplicationInputFile_dict = {"label": "sample"}
    manager.customYaml = (tmp_path / "absent.yml").as_posix()
    manager.CustomInputs = None
    with pytest.raises(ValueError) as failure:
        manager.generateYMLInput({}, {})
    assert isinstance(failure.value.__cause__, FileNotFoundError)
    assert yaml_diagnostic_records == [
        ("ERROR", "Update Input file could not be loaded successfully."),
        ("ERROR", f"Error is : {failure.value.__cause__}"),
    ]


def test_no_input_logs_default_fallback(tmp_path, yaml_diagnostic_records):
    manager = ConfigureApplicationInputs()
    source = tmp_path / "default.yml"
    manager.ApplicationInputFile = str(source)
    manager.get_custom_file()
    assert manager.customYaml is None
    assert manager.CustomInputs is None
    assert (
        "INFO",
        "No update values file is provided. Running program default "
        f"values from {source.as_posix()}",
    ) in yaml_diagnostic_records


@pytest.mark.parametrize(
    "loader", [ymlInput, WorkingWithYAML().load_yml_with_utf_8_sig]
)
def test_utf8_readers_accept_bom_and_non_ascii_text(tmp_path, loader):
    """Explicit UTF-8 reads retain non-ASCII YAML values and accept an initial BOM."""
    source = tmp_path / "unicode.yml"
    source.write_text("\ufefflabel: café\n", encoding="utf-8", newline="\n")
    assert loader(source.as_posix()) == {"label": "café"}


@pytest.mark.parametrize("missing", [None, float("nan")], ids=["None", "NaN"])
@pytest.mark.parametrize(
    ("run_name", "label"),
    [
        ("{{ 'run_' ~ job }}", None),
        ("{{ job | lower }}", None),
        ("run_{{ job | string }}", None),
        ("{{ '%s' | format(job) }}", None),
        ("test", "{{ job }}"),
        ("test", "{{ 'x_' ~ job }}"),
        ("test", "{{ job | upper }}"),
    ],
    ids=["concat", "lower", "string", "format", "label", "label-concat", "label-upper"],
)
def test_missing_value_in_converted_name_keeps_earlier_runs(
    tmp_path, missing, run_name, label
):
    """The second reader's R7 cases: text conversion must not hide a missing value."""
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    output = tmp_path / "output"
    meta = f'  meta: {{label: "{label}"}}\n' if label else ""
    for case in ("A", "B"):
        source.write_text(
            "basename: yaml_utilities\n"
            f"job: {case}\n"
            f"RunName: \"{run_name}\"\n"
            "DefaultInputFile: null\n"
            "CustomInputs: |\n"
            "  file_management: {flag: false}\n"
            f"{meta}"
            f"  case: {case}\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="RunName" if label is None else "label"):
            engine(
                inputfile=str(source),
                root_folder=str(output),
                overrides={"job": missing},
            )
    assert not output.exists()


@pytest.mark.parametrize(
    ("run_name", "label", "stem"),
    [
        ("{{ 'run_' ~ job }}", None, "run_A"),
        ("{{ job | lower }}", None, "a"),
        ("{{ job | default('x') }}", None, "A"),
        ("test", "{{ 'x_' ~ job }}", "test_x_A"),
        ("test", "{{ n }}", "test_7"),
    ],
)
def test_converted_name_accepts_text_and_numbers(tmp_path, run_name, label, stem):
    from assetutilities.engine import engine

    custom = "file_management: {flag: false}\ncase: x\nmissing: .nan\n"
    if label:
        custom += f'meta: {{label: "{label}"}}\n'
    cfg = {
        "basename": "yaml_utilities",
        "job": "A",
        "RunName": run_name,
        "DefaultInputFile": None,
        "CustomInputs": custom,
    }
    engine(cfg=cfg, root_folder=str(tmp_path), overrides={"n": np.int32(7)})
    assert [path.name for path in (tmp_path / "results").glob("*.yml")] == [
        f"{stem}.yml"
    ]
    assert [path.stem for path in (tmp_path / "logs").glob("*.log")] == [stem]


@pytest.mark.parametrize(
    "value",
    [True, np.bool_(False), np.ma.masked, np.timedelta64(1, "D"),
     datetime(2026, 12, 30), complex(1, 2), float("inf")],
    ids=repr,
)
def test_label_substitution_refuses_non_name_values(tmp_path, value):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "test",
        "DefaultInputFile": None,
        "CustomInputs": 'file_management: {flag: false}\nmeta: {label: "{{ suffix ~ \'\' }}"}',
    }
    with pytest.raises(ValueError, match="label"):
        engine(cfg=cfg, root_folder=str(tmp_path), overrides={"suffix": value})
    assert not list(tmp_path.iterdir())


def test_data_rendering_still_shows_missing_values():
    from assetutilities.common.yml_utilities import resolve_placeholders

    data = {"a": None, "b": float("nan"), "s": "{{ a }}-{{ b }}"}
    assert resolve_placeholders(data)["s"] == "None-nan"


@pytest.mark.parametrize("missing", [None, float("nan")], ids=["null", "nan"])
def test_label_default_names_and_saves_both_cases(tmp_path, missing):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    output = tmp_path / "output"
    for case in ("A", "B"):
        source.write_text(
            "basename: yaml_utilities\n"
            f"job: {case}\n"
            "RunName: test\n"
            "DefaultInputFile: null\n"
            "CustomInputs: |\n"
            "  file_management: {flag: false}\n"
            f"  case: {case}\n"
            '  meta: {label: "{{ job | default(case) }}"}\n'
            '  ordinary: "{{ job }}"\n',
            encoding="utf-8",
        )
        result = engine(
            inputfile=str(source), root_folder=str(output), overrides={"job": missing}
        )
        assert result["meta"]["label"] == case
        assert result["ordinary"] == str(missing)

    for folder, ext in (("results", "yml"), ("logs", "log")):
        assert {p.stem for p in (output / folder).glob(f"*.{ext}")} == {"test_A", "test_B"}
    for case in ("A", "B"):
        path = output / "results" / f"test_{case}.yml"
        saved = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert saved["meta"]["label"] == saved["case"] == case


@pytest.mark.parametrize(
    ("expression", "job"),
    [
        ("{{ 'run_%r' | format(job) }}", None),
        ("{{ 'run_%r' | format(job) }}", float("nan")),
        ("{{ '%r' | format(absent) }}", "A"),
        ("{{ job | string }}", [None]),
        ("{{ job | string }}", [float("nan")]),
        ("{{ job | string }}", []),
        ("{{ job | string }}", [None, None, None]),
        ("{{ job | string }}", {}),
        ("{{ '%r' | format(job[0]) }}", [np.timedelta64(1, "D")]),
    ],
)
@pytest.mark.parametrize("field", ["RunName", "label"])
def test_name_rejects_printable_representations(tmp_path, field, expression, job):
    from assetutilities.engine import engine

    source = tmp_path / "input.yml"
    output = tmp_path / "output"
    run_name = expression if field == "RunName" else "test"
    label = f'  meta: {{label: "{expression}"}}\n' if field == "label" else ""
    for case in ("A", "B"):
        source.write_text(
            "basename: yaml_utilities\n"
            f"job: {case}\n"
            f'RunName: "{run_name}"\n'
            "DefaultInputFile: null\n"
            "CustomInputs: |\n"
            "  file_management: {flag: false}\n"
            f"  case: {case}\n"
            f"{label}",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match=field):
            engine(inputfile=str(source), root_folder=str(output), overrides={"job": job})
        assert not output.exists()


def test_indexed_name_uses_scalar_and_label_fallback(tmp_path):
    from assetutilities.engine import engine

    cfg = {
        "basename": "yaml_utilities",
        "RunName": "{{ 'run_%r' | format(jobs[0].name) }}_{{ jobs[0].id }}",
        "DefaultInputFile": None,
        "CustomInputs": (
            "file_management: {flag: false}\n"
            'meta: {label: "{{ jobs[1] | default(jobs[0].name) }}"}'
        ),
        "jobs": [{"name": "A", "id": np.int32(7)}, None],
    }
    result = engine(cfg=cfg, root_folder=str(tmp_path))
    assert result["meta"]["label"] == "A"
    assert (tmp_path / "results" / "run_'A'_7_A.yml").is_file()
    assert (tmp_path / "logs" / "run_'A'_7_A.log").is_file()


@pytest.mark.parametrize("control", ["context", "finalize"])
@pytest.mark.parametrize(
    "invalid",
    [
        True, np.bool_(False), np.ma.masked, float("nan"), np.int32(7),
        np.timedelta64(1, "D"), timedelta(days=1), datetime(2026, 12, 30),
        np.datetime64("2026-12-30"), 1j, "not a control",
    ],
    ids=repr,
)
def test_renderer_rejects_invalid_controls_even_without_placeholders(control, invalid):
    with pytest.raises(TypeError, match=control):
        resolve_placeholders("literal", **{control: invalid})
