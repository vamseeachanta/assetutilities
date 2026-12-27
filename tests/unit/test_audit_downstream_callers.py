"""Exercise the caller audit on real Git objects, independent of the working tree."""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts/reusable/audit_downstream_callers.py"
)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


@pytest.fixture
def snapshot(tmp_path):
    repo = tmp_path / "consumer"
    package = repo / "src" / "app"
    package.mkdir(parents=True)
    (package / "bridge.py").write_text(
        "from shared.io import load as read\n__all__ = ['read']\n"
    )
    (package / "__init__.py").write_text(
        "from .bridge import read as fetch\nfrom . import bridge\n"
    )
    (package / "cycle.py").write_text(
        "from .cycle import second as first\nfrom .cycle import first as second\nfirst()\n"
    )
    (package / "use.py").write_text(
        "from app import fetch as get\n"
        "import shared.io as io\n"
        "from shared.io import Reader as R\n"
        "get()\n"
        "alias = io.load\n"
        "alias()\n"
        "def run():\n"
        "    reader = R()\n"
        "    reader.lookup()\n"
        "def shadow(get):\n"
        "    get()\n"
        "from other import Reader\n"
        "Reader().lookup()\n"
        "def load(): pass\n"
        "load()  # io.load()\n"
        "class Local:\n"
        "    async def lookup(self): pass\n"
        "import shared.unrelated\n"
        "import shared.io\n"
        "result = shared.io.load()\n"
        "result()\n"
        "R('argument omitted').lookup()\n"
        "from app import bridge\n"
        "bridge.read()\n"
        "from shared.io import *\n"
        "raise RuntimeError('never execute a consumer')\n"
    )
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "snapshot")
    revision = git(repo, "rev-parse", "HEAD")
    (package / "use.py").write_text("invalid working tree!\n")
    return {
        "symbols": ["shared.io.load", "shared.io.Reader.lookup"],
        "consumers": [{"path": "consumer", "revision": revision, "source": "src"}],
    }


def audit(tmp_path, config):
    path = tmp_path / "callers.yaml"
    path.write_text(yaml.safe_dump(config) if isinstance(config, dict) else config)
    return subprocess.run(
        [sys.executable, SCRIPT, path], capture_output=True, text=True, check=False
    )


def test_trace_reexports_instances_and_local_definitions(tmp_path, snapshot):
    result = audit(tmp_path, snapshot)
    assert result.returncode == 0, result.stderr
    report = result.stdout
    assert snapshot["consumers"][0]["revision"] in report
    assert "re-export | `src/app/bridge.py:1`" in report
    assert "re-export | `src/app/__init__.py:1`" in report
    assert "import | `src/app/use.py:1`" in report
    for line in (4, 6, 9, 20, 22, 24):
        assert f"call | `src/app/use.py:{line}`" in report
    for line in (11, 13, 15, 21):
        assert f"call | `src/app/use.py:{line}`" not in report
    for line in (14, 17):
        assert f"possible copy (review) | `src/app/use.py:{line}`" in report
    assert "src/app/use.py:18" not in report
    assert "alias | `src/app/use.py:20`" not in report
    assert "argument omitted" not in report
    assert "cycle.py" not in report
    assert "wildcard (review) | `src/app/use.py:25`" in report
    assert "equivalence" in report


def test_repeatable_and_multiple_consumers(tmp_path, snapshot):
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "consumer", "other")
    snapshot["consumers"].append({"path": other.name, "revision": "HEAD"})
    first = audit(tmp_path, snapshot)
    assert first.returncode == 0, first.stderr
    assert first.stdout.count("src/app/use.py:14") == 2
    assert audit(tmp_path, snapshot).stdout == first.stdout


@pytest.mark.parametrize(
    "field,value",
    [
        ("revision", "--help"),
        ("revision", "missing"),
        ("source", "../outside"),
        ("source", "absent"),
        ("path", "consumer/src"),
        ("path", "missing"),
    ],
)
def test_bad_second_consumer_has_no_partial_report(tmp_path, snapshot, field, value):
    snapshot["consumers"].append({**snapshot["consumers"][0], field: value})
    result = audit(tmp_path, snapshot)
    assert result.returncode != 0 and field in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "!!python/object:builtins.object {}",
        "symbols: []\nsymbols: [x.y]\nconsumers: []",
        "symbols: [bad-name]\nconsumers: [{path: ., revision: HEAD}]",
    ],
)
def test_invalid_yaml(tmp_path, bad):
    result = audit(tmp_path, bad)
    assert result.returncode != 0 and "error" in result.stderr
    assert not result.stdout


def test_broken_source_fails_closed(tmp_path, snapshot):
    repo = tmp_path / "consumer"
    git(repo, "commit", "-qam", "broken")
    pinned = audit(tmp_path, snapshot)
    assert pinned.returncode == 0 and "src/app/use.py:4" in pinned.stdout
    snapshot["consumers"][0]["revision"] = "HEAD"
    result = audit(tmp_path, snapshot)
    assert result.returncode != 0 and "src/app/use.py" in result.stderr
    assert not result.stdout


def test_no_match_and_dirty_revision(tmp_path, snapshot):
    snapshot["symbols"] = ["unrelated.api.load_other"]
    result = audit(tmp_path, snapshot)
    assert result.returncode == 0, result.stderr
    assert "no static matches" in result.stdout


def test_reject_source_symlinks(tmp_path, snapshot):
    repo = tmp_path / "consumer"
    git(repo, "restore", "src")
    (repo / "src/link.py").symlink_to("app/use.py")
    git(repo, "add", "src/link.py")
    git(repo, "commit", "-qm", "link")
    snapshot["consumers"][0]["revision"] = "HEAD"
    result = audit(tmp_path, snapshot)
    assert result.returncode != 0 and "src/link.py" in result.stderr
    assert not result.stdout
