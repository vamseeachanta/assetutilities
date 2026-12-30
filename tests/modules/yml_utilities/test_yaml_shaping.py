"""Structure-preserving row formatting, YAML 1.2.2 (2021), section 7.4.1."""

import copy

import pytest
from ruamel.yaml import YAML

from assetutilities.modules.yml_utilities import save_yml


@pytest.mark.parametrize(
    "rows",
    [
        [[1, 2, 3], [4, 5]],
        [["a, b", "c: d"], ["[x]", "#note"]],
        [[True, None], [False, "null"]],
        [["a\nb", "c"], ["d", "e"]],
    ],
)
def test_shaping_preserves_every_value_and_input_object(tmp_path, rows):
    """Expected rows are the literal synthetic input, with no calculation.

    Three-element rows must retain all entries; commas, colons and newlines
    belong to scalar values and must not become YAML delimiters.
    """
    data = {"rows": rows}
    before = copy.deepcopy(data)
    destination = tmp_path / "shaped.yml"
    save_yml(data, destination, shape_output=True)
    assert YAML(typ="safe").load(destination) == before
    assert data == before


def test_shaping_keeps_block_scalar_text_and_row_comments(tmp_path):
    """The apparent sequence in the note is literal YAML block-scalar text."""
    data = YAML().load(
        "note: |\n  - - alpha\n    - beta\n" "rows:\n  - - 1  # first entry\n    - 2\n"
    )
    destination = tmp_path / "shaped.yml"
    save_yml(data, destination, shape_output=True)
    assert YAML(typ="safe").load(destination) == {
        "note": "- - alpha\n  - beta\n",
        "rows": [[1, 2]],
    }
    assert "# first entry" in destination.read_text(encoding="utf-8-sig")


def test_shaping_emits_scalar_pairs_in_flow_style(tmp_path):
    """The formatting contract is a two-scalar row written as '[a, b]'."""
    destination = tmp_path / "shaped.yml"
    save_yml({"rows": [[1, 2], [3, 4]]}, destination, shape_output=True)
    text = destination.read_text(encoding="utf-8-sig")
    assert "- [1, 2]" in text
    assert "- [3, 4]" in text


def test_failed_dump_preserves_previous_yaml(tmp_path):
    import numpy as np
    from ruamel.yaml.representer import RepresenterError

    path = tmp_path / "load.yml"
    path.write_bytes(b"load_kN: 80\n")
    with pytest.raises(RepresenterError):
        save_yml({"load_kN": np.float64(12.5)}, path)
    assert path.read_bytes() == b"load_kN: 80\n"
    assert list(tmp_path.iterdir()) == [path]


def test_read_only_yaml_is_not_replaced(tmp_path):
    path = tmp_path / "load.yml"
    path.write_bytes(b"load_kN: 80\n")
    path.chmod(0o444)
    try:
        with pytest.raises(PermissionError):
            save_yml({"load_kN": 10}, path)
        assert path.read_bytes() == b"load_kN: 80\n"
        assert list(tmp_path.iterdir()) == [path]
    finally:
        path.chmod(0o600)


@pytest.mark.parametrize(
    "options",
    [{"mode": "r"}, {"encoding": None}, {"newline": None}],
)
def test_invalid_atomic_write_options_do_not_replace_output(tmp_path, options):
    from assetutilities.common._atomic import atomic_open

    path = tmp_path / "load.yml"
    path.write_bytes(b"load_kN: 80\n")
    with pytest.raises(ValueError):
        with atomic_open(path, **options):
            pass
    assert path.read_bytes() == b"load_kN: 80\n"
    assert list(tmp_path.iterdir()) == [path]


def test_blank_atomic_destination_is_refused(tmp_path, monkeypatch):
    from assetutilities.common._atomic import atomic_open

    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        with atomic_open("   "):
            pass
    assert not list(tmp_path.iterdir())
