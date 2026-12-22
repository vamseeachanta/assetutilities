"""Exercise the isolation checks with real Git worktrees in temporary folders."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/evaluation/check_trial_worktree.py"
SPEC = importlib.util.spec_from_file_location("check_trial_worktree", SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
BRANCH = "trial/compound-engineering"
LOCAL = ".compound-engineering/config.local.yaml"


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        env=env,
        text=True,
    )


@pytest.fixture
def primary(tmp_path):
    repo = tmp_path / "primary"
    repo.mkdir()
    git(repo, "init", "-b", "main", "--template=")
    (repo / ".gitignore").write_text(".compound-engineering/*.local.yaml\n")
    git(repo, "add", ".gitignore")
    git(
        repo,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "fixture",
    )
    return repo


def check(primary, trial):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(primary)],
        cwd=trial,
        env=dict(os.environ, GIT_DIR="unrelated", GIT_WORK_TREE="unrelated"),
        capture_output=True,
        text=True,
        check=False,
    )


def test_verified_trial_leaves_main_and_local_settings_untouched(primary):
    trial = primary.with_name("assetutilities-ce-trial")
    before = git(primary, "rev-parse", "HEAD")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    config = trial / LOCAL
    config.parent.mkdir()
    config.write_text("local-only")
    result = check(primary, trial)
    assert result.returncode == 0, result.stderr
    assert before.strip() in result.stdout
    assert str(primary) not in result.stdout
    assert git(primary, "rev-parse", "HEAD") == before
    assert git(primary, "status", "--porcelain") == ""
    assert git(trial, "status", "--porcelain") == ""
    assert config.read_text() == "local-only"


@pytest.mark.parametrize(
    "fault",
    [
        "primary",
        "copy",
        "wrong_branch",
        "dirty",
        "tracked_config",
        "ignored_plan",
        "detached",
        "diverged",
    ],
)
def test_refuses_wrong_checkout_or_unsafe_initial_state(primary, fault):
    trial = primary.with_name("assetutilities-ce-trial")
    if fault == "primary":
        trial = primary
    elif fault == "copy":
        git(primary, "clone", "--local", str(primary), str(trial))
        git(trial, "switch", "-c", BRANCH)
    else:
        branch = "other" if fault == "wrong_branch" else BRANCH
        git(primary, "worktree", "add", "-b", branch, str(trial), "main")
    if fault == "dirty":
        (trial / "untracked.txt").write_text("local work")
    elif fault == "tracked_config":
        (trial / LOCAL).parent.mkdir()
        (trial / LOCAL).write_text("sensitive")
        git(trial, "add", "-f", LOCAL)
    elif fault == "ignored_plan":
        (primary / ".git/info").mkdir(exist_ok=True)
        with (primary / ".git/info/exclude").open("a") as stream:
            stream.write("docs/plans/\n")
    elif fault == "detached":
        git(trial, "switch", "--detach")
    elif fault == "diverged":
        git(
            trial,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--allow-empty",
            "-m",
            "other",
        )
    result = check(primary, trial)
    assert result.returncode == 1
    assert "sensitive" not in result.stderr
    assert str(trial) not in result.stderr
    assert not result.stdout


def test_trial_artifacts_pass_the_repository_contract():
    result = subprocess.run(
        [
            sys.executable,
            "scripts/maintenance/verify_repo_structure.py",
            "--working-tree-files",
            "CONCEPTS.md",
            "docs/plans/trial.md",
            "docs/solutions/trial.md",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("swapped", [True, False])
def test_another_linked_worktree_cannot_stand_in_for_primary(primary, swapped):
    other = primary.with_name("other-checkout")
    git(primary, "worktree", "add", "-b", "other", str(other), "main")
    if swapped:
        git(primary, "switch", "-c", BRANCH)
        trial = primary
    else:
        trial = primary.with_name("trial")
        git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    before = git(primary, "worktree", "list", "--porcelain")
    result = check(other, trial)
    assert result.returncode == 1
    assert not result.stdout
    assert "primary" in result.stderr
    assert str(primary.parent) not in result.stderr
    assert git(primary, "worktree", "list", "--porcelain") == before


@pytest.mark.parametrize("mode", ["symlink", "hardlink", "directory"])
def test_ignored_setup_file_must_be_private_to_the_trial(primary, mode):
    trial = primary.with_name("trial")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    source = primary / LOCAL
    source.parent.mkdir()
    source.write_text("fixture settings")
    config = trial / LOCAL
    config.parent.mkdir()
    if mode == "symlink":
        config.symlink_to(source)
    elif mode == "hardlink":
        os.link(source, config)
    else:
        config.mkdir()
    assert git(trial, "status", "--porcelain") == ""
    result = check(primary, trial)
    assert result.returncode == 1
    assert not result.stdout
    assert "configuration" in result.stderr
    assert str(primary.parent) not in result.stderr
    assert "fixture settings" not in result.stderr
    assert source.read_text() == "fixture settings"


@pytest.mark.parametrize("mode", ["symlink_dir", "file_as_dir"])
def test_local_config_directory_must_be_a_private_directory(primary, mode):
    trial = primary.with_name("trial")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    source_dir = primary / ".compound-engineering"
    source_dir.mkdir()
    (source_dir / "config.local.yaml").write_text("fixture settings")
    # Ignore the directory itself to prove git status cannot catch a linked dir.
    (primary / ".git/info").mkdir(exist_ok=True)
    with (primary / ".git/info/exclude").open("a") as stream:
        stream.write(".compound-engineering\n")
    target_dir = trial / ".compound-engineering"
    if mode == "symlink_dir":
        target_dir.symlink_to(source_dir)
    else:
        target_dir.write_text("not a directory")
    assert git(trial, "status", "--porcelain") == ""
    result = check(primary, trial)
    assert result.returncode == 1
    assert not result.stdout
    assert "configuration" in result.stderr
    assert str(primary.parent) not in result.stderr
    assert "fixture settings" not in result.stderr


@pytest.mark.parametrize("mechanism", ["is_junction", "reparse_tag"])
def test_local_config_directory_rejects_junction_before_iterating(
    tmp_path, monkeypatch, mechanism
):
    trial = tmp_path / "trial"
    target_dir = trial / ".compound-engineering"
    target_dir.mkdir(parents=True)
    (target_dir / "config.local.yaml").write_text("fixture settings")
    real_stat = target_dir.lstat()
    real_lstat = Path.lstat
    real_is_junction = getattr(Path, "is_junction", None)

    def fail_iterdir(self):
        raise AssertionError("must reject junction before iterating")

    monkeypatch.setattr(Path, "iterdir", fail_iterdir)
    if mechanism == "is_junction":
        monkeypatch.setattr(
            Path,
            "is_junction",
            lambda self: self == target_dir,
            raising=False,
        )
    else:
        if real_is_junction is not None:
            monkeypatch.setattr(Path, "is_junction", lambda self: False)

        def fake_lstat(self):
            if self == target_dir:
                return SimpleNamespace(
                    st_mode=real_stat.st_mode,
                    st_nlink=1,
                    st_reparse_tag=0xA0000003,
                )
            return real_lstat(self)

        monkeypatch.setattr(Path, "lstat", fake_lstat)

    with pytest.raises(ValueError, match="separate directory"):
        module._check_local_dir(trial)


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions require Windows")
def test_local_config_directory_rejects_windows_junction(primary):
    trial = primary.with_name("trial")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    source_dir = primary / ".compound-engineering"
    source_dir.mkdir()
    source_config = source_dir / "config.local.yaml"
    source_config.write_text("fixture settings")
    (primary / ".git/info").mkdir(exist_ok=True)
    with (primary / ".git/info/exclude").open("a") as stream:
        stream.write(".compound-engineering\n")
    target_dir = trial / ".compound-engineering"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(target_dir), str(source_dir)],
        cwd=primary.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert (target_dir / "config.local.yaml").samefile(source_config)
    assert git(trial, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="separate directory"):
        module._check_local_dir(trial)
    result = check(primary, trial)
    assert result.returncode == 1
    assert not result.stdout
    assert "configuration" in result.stderr
    assert str(primary.parent) not in result.stderr
    assert "fixture settings" not in result.stderr


@pytest.mark.parametrize(
    "filename", ["other.local.yaml", "config.local.example.yaml"]
)
@pytest.mark.parametrize("fault", ["symlink", "hardlink", "tracked"])
def test_other_local_setup_files_stay_private_and_untracked(
    primary, filename, fault
):
    trial = primary.with_name("trial")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    (primary / ".git/info").mkdir(exist_ok=True)
    with (primary / ".git/info/exclude").open("a") as stream:
        stream.write(".compound-engineering/config.local.example.yaml\n")
    source = primary / ".compound-engineering" / filename
    source.parent.mkdir(exist_ok=True)
    source.write_text("fixture template")
    target = trial / ".compound-engineering" / filename
    target.parent.mkdir(exist_ok=True)
    if fault == "symlink":
        target.symlink_to(source)
    elif fault == "hardlink":
        os.link(source, target)
    else:
        target.write_text("fixture template")
        git(trial, "add", "-f", f".compound-engineering/{filename}")
    result = check(primary, trial)
    assert result.returncode == 1
    assert not result.stdout
    assert "configuration" in result.stderr or "tracked" in result.stderr
    assert str(primary.parent) not in result.stderr
    assert "fixture template" not in result.stderr


@pytest.mark.parametrize(
    "tracked_path",
    [
        ".compound-engineering/config.local.yaml",
        ".compound-engineering/config.local.YAML",
        ".compound-engineering/other.local.YAML",
        ".compound-engineering/config.local.example.YAML",
        ".COMPOUND-ENGINEERING/config.local.yaml",
    ],
)
def test_committed_local_setup_files_on_main_are_rejected_case_insensitively(
    primary, tracked_path
):
    tracked = primary / tracked_path
    tracked.parent.mkdir(parents=True, exist_ok=True)
    tracked.write_text("fixture settings")
    git(primary, "add", "-f", tracked_path)
    git(
        primary,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "track local setup file on main",
    )
    trial = primary.with_name("trial")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    assert git(trial, "status", "--porcelain", "--untracked-files=all") == ""
    if sys.platform == "win32":
        assert (trial / tracked_path.lower()).samefile(trial / tracked_path)
    result = check(primary, trial)
    assert result.returncode == 1
    assert not result.stdout
    assert "tracked" in result.stderr
    assert str(primary.parent) not in result.stderr
    assert "fixture settings" not in result.stderr


def test_committed_non_local_file_in_local_dir_is_still_allowed(primary):
    shared = primary / ".compound-engineering/shared.yaml"
    shared.parent.mkdir(parents=True, exist_ok=True)
    shared.write_text("shared-config\n")
    git(primary, "add", ".compound-engineering/shared.yaml")
    git(
        primary,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "track shared config",
    )
    trial = primary.with_name("trial")
    git(primary, "worktree", "add", "-b", BRANCH, str(trial), "main")
    assert git(trial, "status", "--porcelain", "--untracked-files=all") == ""
    result = check(primary, trial)
    assert result.returncode == 0, result.stderr
