# ABOUTME: Tests for common/saveData.py — standalone save functions (dump_ordered, saveDataYaml).
# ABOUTME: Covers saveDataJson, saveDataYaml, dump_ordered, and dump_ordered_yaml.

import json
import os
import tempfile
from collections import OrderedDict
from pathlib import Path

import pytest
import yaml

from assetutilities.common.saveData import (
    dump_ordered,
    dump_ordered_yaml,
    saveDataJson,
    saveDataYaml,
)


class TestSaveDataJson:
    """Tests for saveDataJson — write dict as JSON file."""

    def test_saves_dict_to_json_file(self):
        # Arrange
        data = {"key": "value", "num": 42}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "output")

            # Act
            saveDataJson(data, filename)

            # Assert
            assert os.path.exists(filename + ".json")
            with open(filename + ".json") as f:
                loaded = json.load(f)
            assert loaded == data

    def test_saves_nested_dict(self):
        # Arrange
        data = {"outer": {"inner": [1, 2, 3]}}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "nested")

            # Act
            saveDataJson(data, filename)

            # Assert
            with open(filename + ".json") as f:
                loaded = json.load(f)
            assert loaded["outer"]["inner"] == [1, 2, 3]

    def test_saves_empty_dict(self):
        # Arrange
        data = {}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "empty")

            # Act
            saveDataJson(data, filename)

            # Assert
            with open(filename + ".json") as f:
                loaded = json.load(f)
            assert loaded == {}


class TestSaveDataYaml:
    """Tests for saveDataYaml — write dict as YAML file."""

    def test_saves_dict_to_yaml_file(self):
        # Arrange
        data = {"key": "value", "items": [1, 2]}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "output")

            # Act
            saveDataYaml(data, filename)

            # Assert
            assert os.path.exists(filename + ".yml")
            with open(filename + ".yml") as f:
                loaded = yaml.safe_load(f)
            assert loaded["key"] == "value"

    def test_saves_with_none_flow_style(self):
        # Arrange
        data = {"a": 1}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "none_style")

            # Act
            saveDataYaml(data, filename, default_flow_style=None)

            # Assert
            assert os.path.exists(filename + ".yml")

    def test_saves_with_non_alias_dumper(self):
        # Arrange
        data = {"a": 1, "b": 2}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "non_alias")

            # Act
            saveDataYaml(data, filename, default_flow_style="NonAlias")

            # Assert
            assert os.path.exists(filename + ".yml")

    def test_saves_with_ordered_dumper(self):
        # Arrange
        data = OrderedDict([("z", 1), ("a", 2)])

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "ordered")

            # Act
            saveDataYaml(data, filename, default_flow_style="OrderedDumper")

            # Assert
            assert os.path.exists(filename + ".yml")

    def test_default_flow_style_false_produces_block(self):
        # Arrange
        data = {"key": "value"}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "block_style")

            # Act
            saveDataYaml(data, filename, default_flow_style=False)

            # Assert: block style produces multi-line YAML
            with open(filename + ".yml") as f:
                content = f.read()
            assert "key: value" in content


class TestDumpOrdered:
    """Tests for dump_ordered — returns YAML string from OrderedDict."""

    def test_returns_yaml_string(self):
        # Arrange
        data = OrderedDict([("b", 2), ("a", 1)])

        # Act
        result = dump_ordered(data)

        # Assert
        assert isinstance(result, str)
        assert "b:" in result
        assert "a:" in result

    def test_empty_ordered_dict(self):
        # Arrange
        data = OrderedDict()

        # Act
        result = dump_ordered(data)

        # Assert
        assert isinstance(result, str)

    def test_plain_dict_also_works(self):
        # Arrange
        data = {"x": 10}

        # Act
        result = dump_ordered(data)

        # Assert
        assert "x:" in result
        assert "10" in result


class TestDumpOrderedYaml:
    """Tests for dump_ordered_yaml — write OrderedDict to YAML file."""

    def test_writes_yaml_file(self):
        # Arrange
        data = OrderedDict([("first", 1), ("second", 2)])

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = os.path.join(tmpdir, "ordered_output.yml")

            # Act
            dump_ordered_yaml(data, output_path)

            # Assert
            assert os.path.exists(output_path)
            with open(output_path) as f:
                content = f.read()
            assert "first" in content
            assert "second" in content

    def test_plain_dict_writes_yaml_file(self):
        # Arrange
        data = {"alpha": "a", "beta": "b"}

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = os.path.join(tmpdir, "plain_dict.yml")

            # Act
            dump_ordered_yaml(data, output_path)

            # Assert
            assert os.path.exists(output_path)


class TestNoGlobalAliasChange:
    """#250: importing saveData must not change ``yaml.safe_dump`` for the program."""

    def test_safe_dump_keeps_anchors_after_import_in_fresh_process(self):
        # A fresh interpreter, so no earlier import in this test session hides the effect.
        import subprocess
        import sys

        code = (
            "import yaml\n"
            "shared = [1, 2]\n"
            "before = yaml.safe_dump({'a': shared, 'b': shared})\n"
            "import assetutilities.common.saveData\n"
            "import assetutilities.common.yml_utilities\n"
            "after = yaml.safe_dump({'a': shared, 'b': shared})\n"
            "assert before == after, (before, after)\n"
            "assert '*id001' in after, after\n"
            "print('ok')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "ok"

    def test_changelog_no_alias_example(self):
        from assetutilities.common.saveData import NoAliasDumper

        changelog = Path(__file__).resolve().parents[2] / "CHANGELOG.md"
        section = changelog.read_text(encoding="utf-8").split("### YAML output:", 1)[1]
        assert "`yaml.dump(data, Dumper=NoAliasDumper)`" in section.split("### ", 1)[0]

        shared = [1, 2]
        data = {"a": shared, "b": shared}
        loaded = yaml.safe_load(yaml.dump(data, Dumper=NoAliasDumper))
        assert loaded == data
        assert loaded["a"] is not loaded["b"]

    def test_safe_dumper_class_is_not_patched(self):
        from assetutilities.common import saveData

        assert yaml.SafeDumper.ignore_aliases is not saveData.NoAliasDumper.ignore_aliases
        assert saveData.noalias_dumper is saveData.NoAliasDumper
        assert issubclass(saveData.NoAliasDumper, yaml.SafeDumper)

    @pytest.mark.parametrize("style", ["NonAlias", "OrderedDumper"])
    def test_named_dumpers_still_write_repeated_objects_in_full(self, style):
        shared = [1, 2]
        data = {"a": shared, "b": shared}

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "shared")
            saveDataYaml(data, filename, default_flow_style=style)
            with open(filename + ".yml") as f:
                text = f.read()

        assert "&" not in text and "*" not in text, text
        assert yaml.safe_load(text) == {"a": [1, 2], "b": [1, 2]}

    def test_ordered_dumper_keeps_insertion_order(self):
        data = OrderedDict([("z", 1), ("a", 2)])

        with tempfile.TemporaryDirectory() as tmpdir:
            filename = os.path.join(tmpdir, "ordered")
            saveDataYaml(data, filename, default_flow_style="OrderedDumper")
            with open(filename + ".yml") as f:
                text = f.read()

        assert text.index("z:") < text.index("a:"), text

    def test_dump_ordered_does_not_register_a_global_representer(self):
        before = yaml.Dumper.yaml_representers.copy()
        text = dump_ordered(OrderedDict([("z", 1), ("a", 2)]))
        assert list(yaml.safe_load(text)) == ["z", "a"]
        assert yaml.Dumper.yaml_representers == before

    def test_class_writer_honours_ordered_no_alias_mode(self, tmp_path):
        from assetutilities.common.writers import SaveData

        shared = [1, 2]
        data = OrderedDict([("Vessels", shared), ("Lines", shared)])
        SaveData().saveDataYaml(data, str(tmp_path / "model"), "OrderedDumper")
        loaded = yaml.safe_load((tmp_path / "model.yml").read_text())
        assert list(loaded) == list(data)
        assert loaded == data
        assert loaded["Vessels"] is not loaded["Lines"]


def test_json_rejects_malformed_destination(tmp_path):
    with pytest.raises(UnicodeEncodeError):
        saveDataJson({"load": 90}, str(tmp_path / "loads\udcff"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("key, text", [(1, "1"), (True, "true"), (None, "null")])
def test_json_rejects_colliding_case_keys(tmp_path, key, text):
    with pytest.raises(ValueError, match="duplicate"):
        saveDataJson({"cases": [{key: 135, text: 80}]}, str(tmp_path / "lc"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("style", ["json", "NonAlias", "OrderedDumper"])
def test_failed_save_preserves_previous_load(tmp_path, style):
    from decimal import Decimal

    def save(load):
        name = str(tmp_path / "loads")
        if style == "json":
            saveDataJson({"F": load}, name)
        else:
            saveDataYaml({"F": load}, name, style)

    save(100)
    target = tmp_path / ("loads.json" if style == "json" else "loads.yml")
    before = target.read_bytes()
    with pytest.raises((TypeError, yaml.representer.RepresenterError)):
        save(Decimal("125.3"))
    assert target.read_bytes() == before
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_json_rejects_nonfinite_stress(tmp_path, value):
    with pytest.raises(ValueError):
        saveDataJson({"stress": value}, str(tmp_path / "lc"))
    assert not list(tmp_path.iterdir())
