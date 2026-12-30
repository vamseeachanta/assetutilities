# ABOUTME: Regression and branch tests for the YAML loading, merging and diff helpers.
# ABOUTME: Covers yml_utilities, update_deep, attribute_dict and the legacy ymlInput module.

import copy

import numpy as np
import pytest
import yaml
from assetutilities.common import yml_utilities as yu
from assetutilities.common import ymlInput as legacy
from assetutilities.common.attribute_dict import AttributeDict, objdict
from assetutilities.common.update_deep import AttributeDict as MergeAttributeDict
from assetutilities.common.update_deep import update_deep_dictionary


@pytest.fixture
def wwy():
    return yu.WorkingWithYAML()


@pytest.fixture
def log_messages():
    from loguru import logger

    messages = []
    sink = logger.add(lambda message: messages.append(str(message)), level="DEBUG")
    yield messages
    logger.remove(sink)


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


class TestYmlInput:
    def test_missing_file_is_reported_with_its_path(self, wwy, tmp_path):
        with pytest.raises(FileNotFoundError, match="Not valid file.*absent.yml"):
            wwy.ymlInput(str(tmp_path / "absent.yml"))

    def test_multi_document_file_is_merged_in_order(self, wwy, tmp_path):
        path = write(tmp_path / "multi.yml", "a: 1\nb: {x: 1}\n---\nb: {y: 2}\na: 3\n")
        assert wwy.ymlInput(path) == {"a": 3, "b": {"x": 1, "y": 2}}

    def test_byte_order_mark_is_ignored(self, wwy, tmp_path):
        path = tmp_path / "bom.yml"
        path.write_bytes(b"\xef\xbb\xbfx: 1\n")
        assert wwy.load_yml_with_utf_8_sig(str(path)) == {"x": 1}

    @pytest.mark.parametrize("reader", ["ymlInput", "yml_read_stream"])
    @pytest.mark.parametrize("override", ["load: [200", "load: 200\nload: 100"])
    def test_invalid_stream_raises(self, wwy, tmp_path, reader, override):
        path = write(tmp_path / "bad.yml", "load: 100\n---\n" + override)
        with pytest.raises(yaml.YAMLError):
            getattr(wwy, reader)(path)

    @pytest.mark.parametrize("reader", ["ymlInput", "yml_read_stream"])
    @pytest.mark.parametrize("override", ["load:200", "- load: 200", "[]", "false", "0", "null", "''"])
    def test_nonmapping_override_raises(self, wwy, tmp_path, reader, override):
        path = write(tmp_path / "bad.yml", "load: 100\n---\n" + override)
        with pytest.raises(yaml.YAMLError, match="document 2.*mapping"):
            getattr(wwy, reader)(path)

    def test_empty_documents_do_not_hide_invalid_ones(self, wwy, tmp_path):
        text = "---\n# empty\n---\nload: 100\n---\n---\nload: 200\n"
        path = write(tmp_path / "stream.yml", text)
        assert wwy.yml_read_stream(path) == {"load": 200}
        with pytest.raises(yaml.YAMLError, match="document 1.*mapping"):
            wwy.yml_read_stream(write(tmp_path / "bad.yml", "load:100\n" + text))

    @pytest.mark.parametrize("path", [np.int32(99999), np.ma.masked, np.nan, None, 2j])
    def test_stream_refuses_non_paths(self, wwy, path):
        with pytest.raises(ValueError, match="path"):
            wwy.yml_read_stream(path)

    def test_missing_stream_raises(self, wwy, tmp_path):
        with pytest.raises(Exception, match="inefficient data"):
            wwy.yml_read_stream(str(tmp_path / "absent.yml"))


MERGES = pytest.mark.parametrize(
    "merge", [yu.update_deep, update_deep_dictionary, legacy.update_deep]
)


class TestUpdateDeep:
    @MERGES
    def test_none_section_is_replaced_without_sharing_the_update(self, merge):
        update = {"a": {"b": 1}}
        merged = merge({"a": None}, update)
        merge(merged, {"a": {"b": 2}})
        assert merged == {"a": {"b": 2}}
        assert update == {"a": {"b": 1}}

    @MERGES
    def test_scalar_section_is_replaced_by_all_keys_of_a_mapping(self, merge):
        assert merge({"a": 5}, {"a": {"b": 1, "c": {"d": 2}}}) == {
            "a": {"b": 1, "c": {"d": 2}}
        }


class TestAttributeDictCopies:
    @pytest.mark.parametrize("cls", [AttributeDict, MergeAttributeDict])
    def test_deepcopy_keeps_attribute_access_and_is_independent(self, cls):
        original = cls(a={"b": [1]})
        clone = copy.deepcopy(original)
        clone.a["b"].append(2)
        clone.extra = 1
        assert type(clone) is cls
        assert clone == {"a": {"b": [1, 2]}, "extra": 1}
        assert original == {"a": {"b": [1]}}

    @pytest.mark.parametrize("cls", [AttributeDict, MergeAttributeDict])
    def test_deepcopy_supports_a_self_reference(self, cls):
        original = cls()
        original["me"] = original
        clone = copy.deepcopy(original)
        assert clone["me"] is clone

    def test_objdict_deepcopy_keeps_attribute_access(self):
        assert copy.deepcopy(objdict(a=1)).a == 1


def test_placeholder_prefers_mapping_value():
    data = {"loads": {"values": 250}, "peak_kN": "{{ loads.values | float }}"}
    assert yu.resolve_placeholders(data)["peak_kN"] == "250.0"


@pytest.mark.parametrize("lookup", ["loads.values", "loads['values']", "loads.items"])
def test_missing_mapping_key_does_not_render_as_zero(lookup):
    template = "{{ " + lookup + " | float }}"
    data = {"loads": {}, "peak_kN": template}
    assert yu.resolve_placeholders(data)["peak_kN"] == template


@pytest.mark.parametrize("key", [True, np.bool_(True), 1 + 0j])
def test_placeholder_key_cannot_alias_numeric_load(key):
    template = "{{ loads[key] | float }}"
    data = {"loads": {1: 250}, "key": key, "peak_kN": template}
    assert yu.resolve_placeholders(data)["peak_kN"] == template


class TestDiffFiles:
    @pytest.mark.parametrize(
        "right, change",
        [("[100, 10]", "values_changed"), ("[10, 100, 100]", "iterable_item_added")]
    )
    @pytest.mark.parametrize("section", [False, True])
    def test_load_history_order_and_repetitions(self, wwy, tmp_path, right, change, section):
        cfg = {
            "file_name1": write(tmp_path / "run_a.yml", "loads: [10, 100]"),
            "file_name2": write(tmp_path / "run_b.yml", f"loads: {right}"),
            "map_list": {"file_name1": ["loads"], "file_name2": ["loads"]},
        }
        if section:
            wwy.compare_yaml_file_contents_deepdiff(cfg)
        else:
            wwy.compare_yaml_files_deepdiff(cfg)
        changes = (tmp_path / "wwyaml_run_a_b_items.yml").read_text()
        assert change in changes

    def run(self, wwy, tmp_path, left, right):
        cfg = {
            "file_name1": write(tmp_path / "run_a.yml", left),
            "file_name2": write(tmp_path / "run_b.yml", right),
        }
        wwy.compare_yaml_files_deepdiff(cfg)
        return cfg

    def test_changed_value_is_saved(self, wwy, tmp_path):
        self.run(wwy, tmp_path, "x: 1\n", "x: 5\n")
        stem = tmp_path / "wwyaml_run_a_b"
        assert (tmp_path / f"{stem.name}_updated_values.yml").read_text() == "root['x']: 5\n"
        changed = yaml.safe_load((tmp_path / f"{stem.name}_values_changed.yml").read_text())
        assert changed == {"root['x']": {"new_value": 5, "old_value": 1}}

    def test_files_differing_only_by_an_added_key_do_not_fail(self, wwy, tmp_path):
        self.run(wwy, tmp_path, "x: 1\n", "x: 1\nz: 3\n")
        changed = tmp_path / "wwyaml_run_a_b_values_changed.yml"
        assert yaml.safe_load(changed.read_text()) == {}
        assert "root['z']" in (tmp_path / "wwyaml_run_a_b_items.yml").read_text()

    def test_equal_files_write_nothing(self, wwy, tmp_path):
        self.run(wwy, tmp_path, "x: 1\n", "x: 1\n")
        assert sorted(p.name for p in tmp_path.iterdir()) == ["run_a.yml", "run_b.yml"]

    def test_bare_file_names_write_to_the_current_directory(
        self, wwy, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        write(tmp_path / "run_a.yml", "x: 1\n")
        write(tmp_path / "run_b.yml", "x: 2\n")
        wwy.compare_yaml_files_deepdiff(
            {"file_name1": "run_a.yml", "file_name2": "run_b.yml"}
        )
        assert (tmp_path / "wwyaml_run_a_b_items.yml").is_file()

    def test_full_deepdiff_can_be_saved(self, wwy, tmp_path):
        cfg = {
            "file_name1": str(tmp_path / "run_a.yml"),
            "file_name2": str(tmp_path / "run_b.yml"),
        }
        diff = {"values_changed": {"root['x']": {"new_value": 2, "old_value": 1}}}
        wwy.save_diff_files(diff, cfg, deepdiff_save=True)
        saved = tmp_path / "wwyaml_run_a_b_deepdiff.yml"
        assert yaml.safe_load(saved.read_text()) == diff

    def test_empty_diff_is_not_saved(self, wwy, tmp_path):
        wwy.save_diff_files({}, {"file_name1": "a.yml", "file_name2": "b.yml"})
        assert list(tmp_path.iterdir()) == []

    def test_selected_sections_are_compared(self, wwy, tmp_path):
        cfg = {
            "file_name1": write(tmp_path / "run_a.yml", "g: {v: 1}\nother: 1\n"),
            "file_name2": write(tmp_path / "run_b.yml", "h: {v: 2}\nother: 9\n"),
            "map_list": {"file_name1": ["g"], "file_name2": ["h"]},
        }
        wwy.compare_yaml_file_contents_deepdiff(cfg)
        saved = (tmp_path / "wwyaml_run_a_b_updated_values.yml").read_text()
        assert saved == "root['v']: 2\n"

    @pytest.mark.parametrize(
        ("right", "expected"),
        [("x: 9\n", "same root keys"), ("y: 1\n", "root keys for")],
    )
    def test_root_keys_are_compared(self, wwy, tmp_path, log_messages, right, expected):
        left_path = write(tmp_path / "a.yml", "x: 1\n")
        wwy.compare_yaml_root_keys(left_path, write(tmp_path / "b.yml", right))
        wwy.analyze_yaml_keys(left_path)
        assert any(expected in message for message in log_messages)


class TestKeychain:
    @pytest.mark.parametrize("key", [True, np.bool_(True), np.timedelta64(1, "ns")])
    def test_non_numeric_keys_cannot_alias_integer_keys(self, wwy, tmp_path, key):
        path = write(tmp_path / "load.yml", "1: 250\n")
        with pytest.raises(ValueError, match="key"):
            wwy.get_data_from_file_keychain({}, {"file_name": path, "key_chain": [key]})

    def test_numpy_integer_index(self, wwy, tmp_path):
        path = write(tmp_path / "load.yml", "loads_kN: [100, 250]\n")
        chain = {"file_name": path, "key_chain": ["loads_kN", np.int32(1)]}
        assert wwy.get_data_from_file_keychain({}, chain) == 250

    @pytest.mark.parametrize(
        "index",
        [
            True, 0.8, np.bool_(True), np.ma.masked, np.nan, None,
            np.timedelta64(1, "ns"), np.datetime64("2026-01-01"), 1j, "1.5",
        ],
    )
    def test_invalid_index(self, wwy, tmp_path, index):
        path = write(tmp_path / "load.yml", "loads_kN: [100, 250]\n")
        with pytest.raises(ValueError, match="index"):
            chain = {"file_name": path, "key_chain": ["loads_kN", index]}
            wwy.get_data_from_file_keychain({}, chain)

    @pytest.mark.parametrize(
        ("chain", "expected"),
        [(["g", "v"], 3.5), (["g", "l"], [1, 2]), (["g", "l", "1"], 2), ([], None)],
    )
    def test_value_is_returned(self, wwy, tmp_path, chain, expected):
        document = {"g": {"v": 3.5, "l": [1, 2]}}
        path = write(tmp_path / "k.yml", yaml.safe_dump(document))
        value = wwy.get_data_from_file_keychain({}, {"file_name": path, "key_chain": chain})
        assert value == (document if expected is None else expected)

    def test_relative_name_falls_back_to_the_analysis_root(self, wwy, tmp_path):
        write(tmp_path / "k_only_here.yml", "v: 7\n")
        cfg = {"Analysis": {"analysis_root_folder": str(tmp_path)}}
        keychain = {"file_name": "k_only_here.yml", "key_chain": ["v"]}
        assert wwy.get_data_from_file_keychain(cfg, keychain) == 7


class TestLibraryFiles:
    CFG = {
        "library_name": "assetutilities",
        "filename": "base_configs/modules/file_management/file_management.yml",
    }

    def test_packaged_yaml_is_loaded(self, wwy):
        assert wwy.get_library_yaml_file(self.CFG)["basename"] == "file_management"

    def test_packaged_filename_is_resolved(self, wwy):
        path = wwy.get_library_filename(self.CFG)
        assert wwy.get_library_yaml_file({**self.CFG, "filename": path}) is not None
        assert wwy.get_library_filename({**self.CFG, "filename": path}) == path

    def test_missing_packaged_file_raises(self, wwy):
        with pytest.raises(FileNotFoundError):
            wwy.get_library_filename({**self.CFG, "filename": "absent.yml"})

    @pytest.mark.parametrize("method", ["get_library_filename", "get_library_filepath"])
    def test_unknown_library_raises(self, wwy, method):
        cfg = {"library_name": "no_such_lib_x", "filename": "a", "filepath": "a"}
        with pytest.raises(ImportError, match="no_such_lib_x"):
            getattr(wwy, method)(cfg)

    def test_directory_relative_to_the_package(self, wwy):
        cfg = {"library_name": "assetutilities", "filepath": "base_configs"}
        path = wwy.get_library_filepath(cfg, src_relative_location_flag=True)
        assert wwy.get_library_filepath({**cfg, "filepath": path}) == path

    def test_missing_directory_raises(self, wwy):
        cfg = {"library_name": "assetutilities", "filepath": "no_such_dir"}
        with pytest.raises(FileNotFoundError):
            wwy.get_library_filepath(cfg)


class TestVariableChecks:
    @pytest.mark.parametrize(
        ("method", "good", "expected"),
        [
            ("test_single_variable", {"data": {"groups": [{"label": "L"}]}}, "L"),
            (
                "test_directive_block",
                {"data": {"groups": [{"target": {"template": 1}}]}},
                {"template": 1},
            ),
            ("test_variable_placeholder", {"placeholder_tests": {"method": "m"}}, "m"),
        ],
    )
    def test_found_and_missing_values(self, wwy, log_messages, method, good, expected):
        assert getattr(wwy, method)(good) == (True, expected)
        missing = {"data": {"groups": [{}]}}
        assert getattr(wwy, method)(missing) == (False, None)
        # The missing key must be named; it used to be dropped from the message.
        assert any(
            "ccesible: '" in message or "accessible: '" in message
            for message in log_messages
        )

    @pytest.mark.parametrize("method", ["single", "directive_block", "placeholder"])
    def test_router_dispatches_variable_checks(self, wwy, method):
        cfg = {
            "test_variables": {"flag": True, "method": method},
            "data": {"groups": [{"label": "L", "target": {"template": 1}}]},
            "placeholder_tests": {"method": "m"},
        }
        assert wwy.router(cfg) is cfg


@pytest.mark.parametrize("load", [yu.ymlInput, legacy.ymlInput], ids=["main", "legacy"])
class TestUpdateFile:
    """A wrong update file used to give a normal looking run on the defaults (#257)."""

    def test_update_isolated_from_alias(self, load, tmp_path):
        base = write(tmp_path / "base.yml", "A: &line {end: {kN: 100}}\nB: *line\n")
        update = write(tmp_path / "update.yml", "A: {end: {kN: 60}}\n")
        assert load(base, update) == {"A": {"end": {"kN": 60}}, "B": {"end": {"kN": 100}}}

    def test_duplicate_explicit_keys(self, load, tmp_path):
        path = write(tmp_path / "load.yml", "load_kN: 200\nload_kN: 100\n")
        with pytest.raises(yaml.constructor.ConstructorError, match="duplicate"):
            load(path)

    def test_duplicate_update_keys(self, load, tmp_path):
        base = write(tmp_path / "base.yml", "case: {}\n")
        update = write(tmp_path / "update.yml", "case: {limit_kN: 60, limit_kN: 120}\n")
        with pytest.raises(ValueError, match="duplicate"):
            load(base, update)

    def test_one_merge_key_per_mapping(self, load, tmp_path):
        anchors = "base: &a {limit: 60}\nalt: &b {limit: 120}\n"
        valid = anchors + "case: {<<: [*a, *b], '<<': literal}\nother: {<<: *b, limit: 80}\n"
        path = write(tmp_path / "cases.yml", valid)
        assert load(path)["case"] == {"limit": 60, "<<": "literal"}
        assert load(path)["other"] == {"limit": 80}
        path = write(tmp_path / "cases.yml", anchors + "case: {<<: *a, <<: *b}\n")
        with pytest.raises(yaml.constructor.ConstructorError, match="duplicate"):
            load(path)

    def test_merge_key_allows_explicit_override(self, load, tmp_path):
        path = write(
            tmp_path / "base.yml", "A: &a {kN: 100}\nB: &b {<<: *a, kN: 60}\nC: {<<: *b}\n"
        )
        assert load(path) == {"A": {"kN": 100}, "B": {"kN": 60}, "C": {"kN": 60}}

    def test_missing_file_raises_with_its_name(self, load, tmp_path):
        base = write(tmp_path / "base.yml", "a: 1\n")
        with pytest.raises(ValueError, match="could not be loaded.*absent.yml") as error:
            load(base, str(tmp_path / "absent.yml"))
        assert isinstance(error.value.__cause__, FileNotFoundError)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ("a: [1, 2\n", "expected"),
            ("a: 1\n---\na: 2\n", "single document"),
            ("- a\n- b\n", "found a list"),
            ("just text\n", "found a str"),
        ],
        ids=["syntax", "two documents", "list", "text"],
    )
    def test_invalid_file_raises_with_name_and_reason(self, load, tmp_path, text, reason):
        base = write(tmp_path / "base.yml", "a: 1\n")
        update = write(tmp_path / "broken.yml", text)
        with pytest.raises(ValueError, match="(?s)could not be loaded.*broken.yml") as error:
            load(base, update)
        assert reason in str(error.value)

    @pytest.mark.parametrize("text", ["", "# no values yet\n"])
    def test_file_without_values_changes_nothing(self, load, tmp_path, text):
        base = write(tmp_path / "base.yml", "a: 1\n")
        assert load(base, write(tmp_path / "update.yml", text)) == {"a": 1}

    def test_empty_default_file_gives_a_dictionary(self, load, tmp_path):
        base = write(tmp_path / "empty.yml", "# nothing\n")
        assert load(base) == {}
        assert load(base, write(tmp_path / "update.yml", "a: 1\n")) == {"a": 1}


def test_duplicate_merge_keys_in_update(tmp_path):
    text = "base: &a {limit: 60}\nalt: &b {limit: 120}\ncase: {<<: *a, <<: *b}\n"
    with pytest.raises(ValueError, match="duplicate"):
        legacy.read_update_file(write(tmp_path / "update.yml", text))


class TestLegacyYmlInput:
    def test_update_is_merged(self, tmp_path):
        base = write(tmp_path / "a.yml", "a: {x: 1, y: 2}\nname: Ångström\n")
        update = write(tmp_path / "b.yml", "a: {y: 3}\n")
        assert legacy.ymlInput(base, update) == {"a": {"x": 1, "y": 3}, "name": "Ångström"}

    def test_update_is_optional(self, tmp_path):
        assert legacy.ymlInput(write(tmp_path / "a.yml", "a: 1\n")) == {"a": 1}
