"""Exercise source inspection failures without exhausting real resources."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

CHECKER = Path(__file__).resolve().parents[2] / "scripts/hygiene/check_python_style.py"
RELATIVE = "src/assetutilities/example.py"


@pytest.fixture
def checker() -> ModuleType:
    """Load a fresh checker so compiler overrides stay local to each test."""
    spec = importlib.util.spec_from_file_location("hygiene_checker", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("stage", ["parse", "compile"])
@pytest.mark.parametrize("error", [MemoryError, RecursionError])
@pytest.mark.parametrize("legacy", [False, True], ids=["unlisted", "legacy"])
def test_cli_reports_inspection_failure(
    checker: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stage: str,
    error: type[Exception],
    legacy: bool,
) -> None:
    """A failed inspection must report only the relative path and error type."""
    source = tmp_path / RELATIVE
    source.parent.mkdir(parents=True)
    source.write_bytes(b'print("legacy")\n' if legacy else b"value = 1\n")
    baseline = tmp_path / "config/quality/python-hygiene-baseline.json"
    baseline.parent.mkdir(parents=True)
    entries = {}
    if legacy:
        entries[RELATIVE] = hashlib.sha256(source.read_bytes()).hexdigest()
    baseline.write_text(json.dumps(entries), encoding="utf-8")
    sentinel = tmp_path / "untouched.txt"
    sentinel.write_bytes(b"preserve this file")
    before = {path: path.read_bytes() for path in (source, baseline, sentinel)}

    failure = Mock(side_effect=error("synthetic detail that must stay private"))
    with monkeypatch.context() as patch:
        patch.setattr(sys, "argv", [str(CHECKER), "--root", str(tmp_path)])
        if stage == "parse":
            patch.setattr(checker.ast, "parse", failure)
        else:
            # Shadow compile only in the checker, leaving Python's parser intact.
            patch.setattr(checker, "compile", failure, raising=False)
        status = checker.main()

    output = capsys.readouterr()
    assert status == 1
    assert (
        output.out == f"{RELATIVE}:0: SOURCE cannot inspect source ({error.__name__})\n"
    )
    assert output.err == ""
    for path, contents in before.items():
        assert path.read_bytes() == contents


def test_inspection_failure_keeps_conflict_marker(
    checker: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One marker inside a valid string must survive a later compiler error."""
    source = tmp_path / "example.py"
    source.write_bytes(b'"""\n' + b"=" * 7 + b'\n"""\n')
    monkeypatch.setattr(
        checker, "compile", Mock(side_effect=RecursionError), raising=False
    )

    assert checker.check_file(source, RELATIVE, {}) == [
        f"{RELATIVE}:2: MERGE unresolved conflict marker",
        f"{RELATIVE}:0: SOURCE cannot inspect source (RecursionError)",
    ]
