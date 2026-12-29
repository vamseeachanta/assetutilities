"""Behavioral tests for the trial evidence CLI; all observations are synthetic."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/evaluation/compound_trial.py"


def run_trial(tmp_path, record, plugin_repo=None):
    """Execute the public CLI without repository bindings inherited by children."""
    path = tmp_path / "trial.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    command = [sys.executable, str(SCRIPT), str(path), "--root", str(tmp_path)]
    if plugin_repo:
        command.extend(["--plugin-repo", str(plugin_repo[0])])
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def deferred_record():
    """Criteria are transcribed from the success criteria of the trial epic."""
    return {
        "schema_version": 1,  # Local record format, not a plugin version.
        "plugin": {"version": "unresolved", "revision": None},
        "criteria": {
            name: {
                "status": "NOT_EVALUATED",
                "reason": "Synthetic example: live observations have not been collected.",
                "evidence": [],
            }
            for name in (
                "install_clean",
                "advisory_value",
                "plan_work",
                "compound_capture",
                "rollout_recommendation",
            )
        },
    }


def test_missing_observations_defer_rollout(tmp_path):
    """Hand count: no PASS, no FAIL, five NOT_EVALUATED from the epic checklist."""
    result = run_trial(tmp_path, deferred_record())
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["disposition"] == "defer"
    assert report["counts"] == {"PASS": 0, "FAIL": 0, "NOT_EVALUATED": 5}
    assert report["ready_for_maintainer_review"] is False


@pytest.fixture(scope="module")
def plugin_repo(tmp_path_factory):
    """A synthetic marketplace with different plugin and marketplace versions."""
    repo = tmp_path_factory.mktemp("plugin")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], text=True, env=env
        ).strip()

    git("init", "-b", "main", "--template=")
    manifest = repo / "plugins/compound-engineering/.claude-plugin/plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"name":"compound-engineering","version":"2.3.4"}')
    marketplace = repo / ".claude-plugin/marketplace.json"
    marketplace.parent.mkdir()
    marketplace.write_text('{"metadata":{"version":"1.0.2"}}')
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "synthetic candidate",
    )
    # A later local edit must never stand in for the recorded commit.
    manifest.write_text('{"name":"compound-engineering","version":"1.0.2"}')
    return repo, git("rev-parse", "HEAD")


def observed_record(tmp_path, plugin_repo):
    """Create synthetic observations; hashes are computed independently by hashlib."""
    artifact = tmp_path / "observation.txt"
    artifact.write_text(
        "Synthetic observation, not a live plugin trial.\n", encoding="utf-8"
    )
    record = deferred_record()
    record["plugin"] = {"version": "2.3.4", "revision": plugin_repo[1]}
    for criterion in record["criteria"].values():
        criterion.update(
            status="PASS",
            reason="Synthetic observation for CLI testing only.",
            evidence=[
                {
                    "path": "observation.txt",
                    "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                }
            ],
        )
    return record


def test_complete_record_is_ready_for_review_not_adoption(tmp_path, plugin_repo):
    """Hand count: five PASS, no FAIL, no NOT_EVALUATED; adoption is not decided."""
    result = run_trial(tmp_path, observed_record(tmp_path, plugin_repo), plugin_repo)
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["counts"] == {"PASS": 5, "FAIL": 0, "NOT_EVALUATED": 0}
    assert report["ready_for_maintainer_review"] is True
    assert report["disposition"] == "ready_for_review"


def test_one_failure_prevents_rollout_even_with_pending_checks(tmp_path, plugin_repo):
    """Hand count: three PASS, one FAIL, one NOT_EVALUATED; FAIL governs."""
    record = observed_record(tmp_path, plugin_repo)
    record["criteria"]["advisory_value"]["status"] = "FAIL"
    record["criteria"]["plan_work"] = deferred_record()["criteria"]["plan_work"]
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["counts"] == {"PASS": 3, "FAIL": 1, "NOT_EVALUATED": 1}
    assert report["disposition"] == "do_not_roll_out"


@pytest.mark.parametrize("change", ["tamper", "missing", "unrecorded"])
def test_observations_need_matching_artifact_bytes(tmp_path, plugin_repo, change):
    """An observed criterion without its original matching evidence is invalid."""
    record = observed_record(tmp_path, plugin_repo)
    if change == "tamper":
        (tmp_path / "observation.txt").write_text("Changed bytes", encoding="utf-8")
    elif change == "missing":
        record["criteria"]["install_clean"]["evidence"][0]["path"] = "absent.txt"
    else:
        record["criteria"]["install_clean"]["evidence"] = []
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 2
    assert "invalid trial record" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    "change",
    [
        "schema_version",
        "boolean_version",
        "extra_top_key",
        "missing_criterion",
        "extra_criterion",
        "unknown_status",
        "empty_reason",
        "string_evidence",
        "missing_revision",
        "short_revision",
        "empty_plugin_version",
        "extra_plugin_key",
        "bad_digest",
        "extra_evidence_key",
        "duplicate_evidence",
        "null_criterion",
    ],
)
def test_malformed_records_are_rejected(tmp_path, plugin_repo, change):
    """Malformed data cannot establish the epic's complete success criteria."""
    record = observed_record(tmp_path, plugin_repo)
    criterion = record["criteria"]["install_clean"]
    if change == "schema_version":
        record["schema_version"] = 2
    elif change == "boolean_version":
        record["schema_version"] = True
    elif change == "extra_top_key":
        record["adopt"] = True
    elif change == "missing_criterion":
        del record["criteria"]["rollout_recommendation"]
    elif change == "extra_criterion":
        record["criteria"]["invented"] = criterion.copy()
    elif change == "unknown_status":
        criterion["status"] = "SKIPPED"
    elif change == "empty_reason":
        criterion["reason"] = "  "
    elif change == "string_evidence":
        criterion["evidence"] = "observation.txt"
    elif change == "missing_revision":
        record["plugin"]["revision"] = None
    elif change == "short_revision":
        record["plugin"]["revision"] = "abc"
    elif change == "empty_plugin_version":
        record["plugin"]["version"] = " "
    elif change == "extra_plugin_key":
        record["plugin"]["installed"] = True
    elif change == "bad_digest":
        criterion["evidence"][0]["sha256"] = "bad"
    elif change == "extra_evidence_key":
        criterion["evidence"][0]["trusted"] = True
    elif change == "duplicate_evidence":
        criterion["evidence"] *= 2
    else:
        record["criteria"]["install_clean"] = None
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 2
    assert "invalid trial record" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    "kind", ["absolute", "parent", "symlink", "drive", "backslash"]
)
def test_evidence_paths_stay_within_root(tmp_path, plugin_repo, kind):
    """Even correctly hashed evidence cannot escape the selected evidence root."""
    record = observed_record(tmp_path, plugin_repo)
    item = record["criteria"]["install_clean"]["evidence"][0]
    external = tmp_path.parent / "outside.txt"
    external.write_bytes((tmp_path / "observation.txt").read_bytes())
    if kind == "absolute":
        item["path"] = str(tmp_path / "observation.txt")
    elif kind == "parent":
        item["path"] = "../outside.txt"
    elif kind == "symlink":
        (tmp_path / "link.txt").symlink_to(external)
        item["path"] = "link.txt"
    elif kind == "drive":
        item["path"] = "C:observation.txt"
    else:
        item["path"] = "folder\\observation.txt"
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 2
    assert "invalid trial record" in result.stderr


@pytest.mark.parametrize(
    "raw",
    ["[]", '{"schema_version":1,"schema_version":1}', '{"schema_version":NaN}', "{"],
)
def test_noncanonical_json_is_rejected(tmp_path, raw):
    """Ambiguous or incomplete input yields a diagnostic rather than a traceback."""
    path = tmp_path / "raw.json"
    path.write_text(raw, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "invalid trial record" in result.stderr
    assert "Traceback" not in result.stderr


def test_shipped_example_has_no_observed_plugin_results(tmp_path):
    """The worked example must report five pending criteria, never plugin success."""
    example = SCRIPT.parents[2] / "examples/compound-engineering/deferred-trial.json"
    record = json.loads(example.read_text(encoding="utf-8"))
    result = run_trial(tmp_path, record)
    assert result.returncode == 1
    assert json.loads(result.stdout)["counts"] == {
        "PASS": 0,
        "FAIL": 0,
        "NOT_EVALUATED": 5,
    }


def test_local_plugin_config_is_ignored_without_ignoring_evidence(tmp_path):
    """The setup issue requires local config exclusion, not exclusion of trial docs."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    # Exercise the committed rules in isolation from the user's global excludes.
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "init", "-q", "--template="], cwd=tmp_path, env=env, check=True)
    (tmp_path / ".gitignore").write_bytes((SCRIPT.parents[2] / ".gitignore").read_bytes())
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        # Bytes: in text mode Windows adds a carriage return to every name.
        input=(
            b".compound-engineering/config.local.yaml\n"
            b".compound-engineering/config.local.example.yaml\n"
            b".compound-engineering/shared.yaml\n"
            b"examples/compound-engineering/deferred-trial.json\n"
        ),
        cwd=tmp_path,
        env=env,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        b".compound-engineering/config.local.yaml",
        b".compound-engineering/config.local.example.yaml",
    ]


def test_symlink_cycle_is_an_invalid_record_without_path_disclosure(
    tmp_path, plugin_repo
):
    """A filesystem resolution failure must not become an unhandled exception."""
    record = observed_record(tmp_path, plugin_repo)
    (tmp_path / "cycle.txt").symlink_to("cycle.txt")
    record["criteria"]["install_clean"]["evidence"][0]["path"] = "cycle.txt"
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 2
    assert "invalid trial record" in result.stderr
    assert "Traceback" not in result.stderr
    assert str(tmp_path) not in result.stderr


def test_validation_preserves_input_and_evidence_bytes(tmp_path, plugin_repo):
    """Re-reading evidence must not refresh a hash or modify the observation."""
    record = observed_record(tmp_path, plugin_repo)
    run_trial(tmp_path, record, plugin_repo)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 0
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before


@pytest.mark.parametrize(
    "fault", ["marketplace", "missing_commit", "no_source", "unknown_version"]
)
def test_passing_observation_requires_the_pinned_plugin_manifest(
    tmp_path, plugin_repo, fault
):
    record = observed_record(tmp_path, plugin_repo)
    if fault == "marketplace":
        record["plugin"]["version"] = "1.0.2"
    elif fault == "missing_commit":
        record["plugin"]["revision"] = "a" * 40
    elif fault == "unknown_version":
        record["plugin"]["version"] = "unresolved"
    result = run_trial(tmp_path, record, None if fault == "no_source" else plugin_repo)
    assert result.returncode == 2
    assert not result.stdout
    assert "invalid trial record" in result.stderr
    assert "plugin" in result.stderr
    assert str(plugin_repo[0]) not in result.stderr
    assert "Traceback" not in result.stderr


def test_matching_empty_file_is_not_trial_evidence(tmp_path, plugin_repo):
    record = observed_record(tmp_path, plugin_repo)
    empty = tmp_path / "empty.txt"
    empty.touch()
    record["criteria"]["advisory_value"]["evidence"] = [
        {"path": empty.name, "sha256": hashlib.sha256(b"").hexdigest()}
    ]
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 2
    assert "empty" in result.stderr and not result.stdout


@pytest.mark.parametrize("alias", ["symbolic", "hard"])
def test_repeated_observation_via_alias_is_rejected(tmp_path, plugin_repo, alias):
    record = observed_record(tmp_path, plugin_repo)
    original = tmp_path / "observation.txt"
    other = tmp_path / "other.txt"
    if alias == "symbolic":
        other.symlink_to(original)
    else:
        os.link(original, other)
    evidence = record["criteria"]["advisory_value"]["evidence"]
    evidence.append(dict(evidence[0], path=other.name))
    result = run_trial(tmp_path, record, plugin_repo)
    assert result.returncode == 2
    assert "duplicate" in result.stderr and not result.stdout


def test_wrong_source_directory_cannot_borrow_parent_plugin(tmp_path, plugin_repo):
    record = observed_record(tmp_path, plugin_repo)
    result = run_trial(tmp_path, record, (plugin_repo[0] / "plugins",))
    assert result.returncode == 2
    assert "plugin" in result.stderr and not result.stdout


def test_manifest_must_be_a_regular_file_in_the_pinned_tree(tmp_path):
    """Git stores a symlink destination as a blob, even if it looks like JSON."""
    repo = tmp_path / "linked"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args, data=None):
        return subprocess.check_output(
            ["git", *args], input=data, cwd=repo, text=True, env=env
        ).strip()

    git("init", "-b", "main", "--template=")
    manifest = "plugins/compound-engineering/.claude-plugin/plugin.json"
    blob = git(
        "hash-object",
        "-w",
        "--stdin",
        data='{"name":"compound-engineering","version":"2.3.4"}',
    )
    git("update-index", "--add", "--cacheinfo", "120000", blob, manifest)
    revision = git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit-tree",
        git("write-tree"),
        "-m",
        "fixture",
    )
    linked = (repo, revision)
    result = run_trial(tmp_path, observed_record(tmp_path, linked), linked)
    assert result.returncode == 2
    assert "manifest" in result.stderr and not result.stdout


@pytest.fixture
def two_commit_repo(tmp_path):
    """Commit A pins 2.3.4; commit B pins 9.9.9. Refs may try to alias A."""
    repo = tmp_path / "pinned"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=repo, text=True, env=env
        ).strip()

    def commit(version):
        manifest = repo / "plugins/compound-engineering/.claude-plugin/plugin.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(f'{{"name":"compound-engineering","version":"{version}"}}')
        git("add", ".")
        git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.org",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            "commit",
            "-m",
            version,
        )
        return git("rev-parse", "HEAD")

    git("init", "-b", "main", "--template=")
    return repo, git, commit("2.3.4"), commit("9.9.9")


def test_hex_named_tag_cannot_redirect_the_pinned_commit(tmp_path, two_commit_repo):
    """A tag spelled as commit A but pointing at B must not change what A reads."""
    repo, git, first, second = two_commit_repo
    git("tag", first, second)
    record = observed_record(tmp_path, (repo, first))
    assert run_trial(tmp_path, record, (repo,)).returncode == 0
    record["plugin"]["version"] = "9.9.9"
    result = run_trial(tmp_path, record, (repo,))
    assert result.returncode == 2
    assert "plugin" in result.stderr and not result.stdout


def test_hex_named_branch_is_not_a_commit_id(tmp_path, two_commit_repo):
    """A missing object ID must fail even when a branch carries that name."""
    repo, git, _first, second = two_commit_repo
    spoof = "f" * 40
    git("branch", spoof, second)
    record = observed_record(tmp_path, (repo, spoof))
    record["plugin"]["version"] = "9.9.9"
    result = run_trial(tmp_path, record, (repo,))
    assert result.returncode == 2
    assert "plugin" in result.stderr and not result.stdout


def test_annotated_tag_object_id_is_not_a_commit_id(tmp_path, two_commit_repo):
    repo, git, first, _second = two_commit_repo
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "-c",
        "tag.gpgsign=false",
        "tag",
        "-a",
        "-m",
        "release",
        "v2.3.4",
        first,
    )
    tag_id = git("rev-parse", "v2.3.4")
    result = run_trial(tmp_path, observed_record(tmp_path, (repo, tag_id)), (repo,))
    assert result.returncode == 2
    assert "commit" in result.stderr and not result.stdout


def _clone(source, dest, *options):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(
        ["git", "clone", "-q", *options, str(source), str(dest)],
        check=True,
        env=env,
        capture_output=True,
    )
    return env


def test_bare_repository_child_is_not_the_plugin_root(tmp_path, plugin_repo):
    """In a bare repo every subdirectory reports an empty prefix."""
    bare = tmp_path / "plugin.git"
    _clone(plugin_repo[0], bare, "--bare")
    record = observed_record(tmp_path, plugin_repo)
    result = run_trial(tmp_path, record, (bare / "refs",))
    assert result.returncode == 2
    assert "root" in result.stderr and not result.stdout
    assert str(bare) not in result.stderr


@pytest.mark.parametrize("name", ["plugin.git", "plugin.git\n"])
def test_bare_repository_root_is_accepted(tmp_path, plugin_repo, name):
    """Git ends each printed path with one LF; a name ending in LF keeps its own."""
    bare = tmp_path / name
    _clone(plugin_repo[0], bare, "--bare")
    record = observed_record(tmp_path, plugin_repo)
    result = run_trial(tmp_path, record, (bare,))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["ready_for_maintainer_review"] is True


def test_git_directory_is_not_the_plugin_root(tmp_path, plugin_repo):
    clone = tmp_path / "clone"
    _clone(plugin_repo[0], clone)
    record = observed_record(tmp_path, plugin_repo)
    result = run_trial(tmp_path, record, (clone / ".git",))
    assert result.returncode == 2
    assert "root" in result.stderr and not result.stdout


def test_directory_outside_configured_worktree_is_not_the_root(tmp_path, plugin_repo):
    """With core.worktree set, a sibling directory is outside the work tree."""
    clone = tmp_path / "clone"
    env = _clone(plugin_repo[0], clone)
    (clone / "actual").mkdir()
    (clone / "other").mkdir()
    subprocess.run(
        ["git", "-C", str(clone), "config", "core.worktree", str(clone / "actual")],
        check=True,
        env=env,
    )
    record = observed_record(tmp_path, plugin_repo)
    outside = run_trial(tmp_path, record, (clone / "other",))
    assert outside.returncode == 2
    assert "root" in outside.stderr and not outside.stdout
    inside = run_trial(tmp_path, record, (clone / "actual",))
    assert inside.returncode == 0, inside.stderr


@pytest.mark.parametrize("name", ["clone", "clone\n"])
def test_worktree_root_is_accepted(tmp_path, plugin_repo, name):
    clone = tmp_path / name
    _clone(plugin_repo[0], clone)
    record = observed_record(tmp_path, plugin_repo)
    result = run_trial(tmp_path, record, (clone,))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_unusable_plugin_repo_path_is_rejected_cleanly(tmp_path, plugin_repo, kind):
    target = tmp_path / "not-a-repo"
    if kind == "file":
        target.write_text("plain file\n")
    record = observed_record(tmp_path, plugin_repo)
    result = run_trial(tmp_path, record, (target,))
    assert result.returncode == 2
    assert "Traceback" not in result.stderr and not result.stdout
    assert str(target) not in result.stderr


def _load_trial_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("compound_trial_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")
@pytest.mark.parametrize("swap_to", ["fifo", "directory"])
def test_evidence_swapped_after_is_file_is_rejected_on_the_descriptor(
    tmp_path, monkeypatch, swap_to
):
    """A path replaced between is_file() and open() is checked on the open fd."""
    import threading

    trial = _load_trial_module()
    root = tmp_path.resolve()
    artifact = root / "observation.txt"
    data = b"synthetic observation\n"
    artifact.write_bytes(data)
    real_is_file = Path.is_file

    def is_file_then_swap(self):
        answer = real_is_file(self)
        if self == artifact and answer:
            artifact.unlink()
            if swap_to == "fifo":
                os.mkfifo(artifact)
            else:
                artifact.mkdir()
        return answer

    monkeypatch.setattr(trial.Path, "is_file", is_file_then_swap)
    evidence = [{"path": artifact.name, "sha256": hashlib.sha256(data).hexdigest()}]
    outcome = []

    def check():
        try:
            trial.verify_evidence(evidence, root)
        except BaseException as exc:  # recorded and asserted below
            outcome.append(exc)
        else:
            outcome.append(None)

    worker = threading.Thread(target=check, daemon=True)
    worker.start()
    worker.join(timeout=10)
    if worker.is_alive():
        # Release a reader blocked on the FIFO so the thread can end.
        os.close(os.open(artifact, os.O_WRONLY | os.O_NONBLOCK))
        worker.join(timeout=10)
        pytest.fail("verify_evidence blocked opening a FIFO")
    assert isinstance(outcome[0], ValueError), outcome
    assert "regular file" in str(outcome[0])


def test_superseded_instruction_links_to_historical_procedure():
    review = SCRIPT.parents[2] / "docs/evaluations/advisory-review.md"
    source = (
        "https://github.com/vamseeachanta/assetutilities/blob/"
        "51291a9058b4d7aa84723005339b523e097e7bd2/"
        "docs/evaluations/compound-engineering-trial.html#L117"
    )
    finding = review.read_text(encoding="utf-8").split("**Document review.**")[1].split("\n\n")[0]
    assert source in finding
    assert "report-only" in finding
