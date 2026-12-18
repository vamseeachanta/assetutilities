"""Exercise the run-folder template with Git, isolated from checkout rules."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


EXAMPLE = Path(__file__).resolve().parents[2] / "examples/source-file-workflow"


def _git(repo: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess[bytes]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    home = str(repo.parent / "empty-home")
    env.update(
        HOME=home,
        USERPROFILE=home,
        XDG_CONFIG_HOME=home,
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        # Bytes: in text mode Windows adds a carriage return to every name.
        input=stdin.encode("utf-8"),
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _init(repo: Path) -> None:
    repo.mkdir()
    _git(repo, "init", "--quiet", "--template=").check_returncode()


def _snapshot(root: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(root): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def _ignored(repo: Path, paths: list[str]) -> set[str]:
    template = EXAMPLE / ".gitignore"
    assert template.is_file(), "Missing run-folder .gitignore template"
    _init(repo)
    (repo / ".gitignore").write_bytes(template.read_bytes())
    (repo / "input.yml").write_bytes((EXAMPLE / "input.yml").read_bytes())
    for name in paths:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")

    before = _snapshot(repo)
    result = _git(
        repo,
        "check-ignore",
        "--no-index",
        "--stdin",
        stdin="\n".join([".gitignore", "input.yml", *paths]) + "\n",
    )
    # Git returns 1 when none of the requested paths match.
    assert result.returncode in (0, 1), result.stderr
    assert _snapshot(repo) == before
    return set(result.stdout.decode("utf-8").splitlines())


def test_only_generated_directories_at_run_root_are_ignored(tmp_path: Path) -> None:
    paths = [
        "results/summary.csv",
        "results/run 1/series.dat",
        "outputs/report.txt",
        "outputs/nested/chart.png",
        "scratch/work.bin",
        "scratch/cache/step.tmp",
        "results-archive/source.csv",
        "outputs.yml",
        "scratchpad/notes.txt",
        "inputs/source.dat",
        "inputs/nested/source.csv",
        "inputs/results/reference.csv",
        "inputs/outputs/expected.txt",
        "inputs/scratch/sample.dat",
        ".settings.yml",
        "_source/notes.txt",
    ]
    assert _ignored(tmp_path / "run", paths) == {
        "results/summary.csv",
        "results/run 1/series.dat",
        "outputs/report.txt",
        "outputs/nested/chart.png",
        "scratch/work.bin",
        "scratch/cache/step.tmp",
    }


def test_same_named_regular_files_remain_visible(tmp_path: Path) -> None:
    assert _ignored(tmp_path / "run", ["results", "outputs", "scratch"]) == set()


def test_matching_is_independent_of_caller_repository_and_global_ignores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    caller = tmp_path / "caller"
    _init(caller)
    _git(
        caller, "symbolic-ref", "refs/heads/alias", "refs/heads/main"
    ).check_returncode()
    (caller / ".gitignore").write_text("*.dat\n", encoding="utf-8")
    excludes = caller / "excludes"
    excludes.write_text("*.yml\n", encoding="utf-8")
    (caller / ".gitconfig").write_text(
        f'[core]\nexcludesFile = "{excludes.as_posix()}"\n', encoding="utf-8"
    )
    before = _snapshot(caller)
    monkeypatch.setenv("HOME", str(caller))
    monkeypatch.setenv("GIT_DIR", str(caller / ".git"))
    monkeypatch.setenv("GIT_COMMON_DIR", str(caller / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(caller))
    monkeypatch.setenv("GIT_INDEX_FILE", str(caller / ".git/index"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.excludesFile")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(excludes))

    paths = ["inputs/source.dat", "outputs/report.txt"]
    assert _ignored(tmp_path / "run", paths) == {"outputs/report.txt"}
    assert _snapshot(caller) == before
