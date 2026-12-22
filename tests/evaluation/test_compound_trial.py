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


@pytest.mark.parametrize("ref_kind", ["branch", "tag", "annotated_tag"])
def test_hex_ref_or_tag_cannot_spoof_plugin_commit_id(tmp_path, ref_kind):
    """A 40-hex branch/tag name or annotated tag OID is not the commit's own SHA."""
    repo = tmp_path / "spoof"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], text=True, env=env
        ).strip()

    git("init", "-b", "main", "--template=")
    manifest = repo / "plugins/compound-engineering/.claude-plugin/plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"name":"compound-engineering","version":"2.3.4"}')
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
        "fixture",
    )
    fake_id = "0" * 40
    if ref_kind == "branch":
        git("branch", fake_id, "HEAD")
        claimed = fake_id
    elif ref_kind == "tag":
        git("tag", fake_id, "HEAD")
        claimed = fake_id
    else:
        git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.org",
            "-c",
            "tag.gpgsign=false",
            "tag",
            "-a",
            "v2.3.4",
            "-m",
            "annotated fixture tag",
        )
        claimed = git("rev-parse", "refs/tags/v2.3.4")

    spoofed = (repo, claimed)
    result = run_trial(tmp_path, observed_record(tmp_path, spoofed), spoofed)
    assert result.returncode == 2
    assert "plugin" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("bad_repo", ["missing", "file", "git_dir"])
def test_invalid_plugin_repo_paths_are_rejected_cleanly(tmp_path, plugin_repo, bad_repo):
    """Missing paths, files, and .git metadata dirs must not bypass root checks."""
    record = observed_record(tmp_path, plugin_repo)
    if bad_repo == "missing":
        target = tmp_path / "does-not-exist"
    elif bad_repo == "file":
        target = tmp_path / "not-a-dir.txt"
        target.write_text("fixture", encoding="utf-8")
    else:
        target = plugin_repo[0] / ".git"
    result = run_trial(tmp_path, record, (target,))
    assert result.returncode == 2
    assert "plugin" in result.stderr
    assert str(target) not in result.stderr
    assert "Traceback" not in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("bad_manifest", ["directory", "non_object_json"])
def test_non_regular_or_non_object_manifest_is_rejected(tmp_path, bad_manifest):
    """A directory or non-object JSON at plugin.json cannot verify a plugin."""
    repo = tmp_path / "bad_manifest"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], text=True, env=env
        ).strip()

    git("init", "-b", "main", "--template=")
    manifest = repo / "plugins/compound-engineering/.claude-plugin/plugin.json"
    if bad_manifest == "directory":
        (manifest / "nested.json").parent.mkdir(parents=True)
        (manifest / "nested.json").write_text('{"name":"compound-engineering","version":"2.3.4"}')
    else:
        manifest.parent.mkdir(parents=True)
        manifest.write_text('["compound-engineering", "2.3.4"]')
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
        "fixture",
    )
    broken = (repo, git("rev-parse", "HEAD"))
    result = run_trial(tmp_path, observed_record(tmp_path, broken), broken)
    assert result.returncode == 2
    assert "invalid trial record" in result.stderr
    assert not result.stdout


def test_fail_only_record_does_not_require_plugin_repo(tmp_path):
    """A FAIL observation without a pinned revision still governs disposition."""
    artifact = tmp_path / "failure-note.txt"
    artifact.write_text("Synthetic failure evidence.\n", encoding="utf-8")
    record = deferred_record()
    record["criteria"]["install_clean"] = {
        "status": "FAIL",
        "reason": "Synthetic failure before pinning a plugin revision.",
        "evidence": [
            {
                "path": artifact.name,
                "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            }
        ],
    }
    result = run_trial(tmp_path, record)
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["disposition"] == "do_not_roll_out"
    assert report["counts"] == {"PASS": 0, "FAIL": 1, "NOT_EVALUATED": 4}
    assert report["ready_for_maintainer_review"] is False


@pytest.fixture
def bare_plugin(tmp_path, plugin_repo):
    """A bare clone of the fixture; Git default safe.bareRepository=all."""
    bare = tmp_path / "plugin.git"
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    subprocess.run(
        ["git", "clone", "--quiet", "--bare", str(plugin_repo[0]), str(bare)],
        env=env,
        check=True,
    )
    return bare, env


def test_bare_repository_root_is_accepted(tmp_path, plugin_repo, bare_plugin):
    """Positive control: the bare root itself verifies the pinned manifest."""
    bare, _ = bare_plugin
    result = run_trial(tmp_path, observed_record(tmp_path, plugin_repo), (bare,))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["ready_for_maintainer_review"] is True


def test_bare_child_is_not_plugin_root(tmp_path, plugin_repo, bare_plugin):
    """A bare repo's subdirectory reports an empty prefix but is not the root."""
    bare, env = bare_plugin
    record = observed_record(tmp_path, plugin_repo)
    child = bare / "sub"
    child.mkdir()
    flags = subprocess.check_output(
        ["git", "-C", str(child), "rev-parse", "--is-inside-git-dir",
         "--is-bare-repository", "--show-prefix"],
        env=env,
    )
    assert flags.splitlines() == [b"true", b"true", b""]
    result = run_trial(tmp_path, record, (child,))
    assert result.returncode == 2 and not result.stdout
    assert "plugin" in result.stderr and str(child) not in result.stderr


@pytest.fixture
def configured_worktree(tmp_path, plugin_repo):
    """A private clone whose core.worktree points at a separate directory."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    repo = tmp_path / "clone"
    subprocess.run(
        ["git", "clone", "--quiet", str(plugin_repo[0]), str(repo)],
        env=env,
        check=True,
    )
    actual, other = repo / "actual", repo / "other"
    actual.mkdir()
    other.mkdir()
    subprocess.run(
        ["git", "-C", str(repo), "config", "--local",
         "core.worktree", str(actual.resolve())],
        env=env,
        check=True,
    )
    return actual, other, env


def test_configured_worktree_root_is_accepted(
    tmp_path, plugin_repo, configured_worktree
):
    """Positive control: the configured work tree itself is the root."""
    actual, _, _ = configured_worktree
    result = run_trial(tmp_path, observed_record(tmp_path, plugin_repo), (actual,))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["ready_for_maintainer_review"] is True


def test_outside_configured_worktree_is_not_root(
    tmp_path, plugin_repo, configured_worktree
):
    """A sibling of core.worktree reports an empty prefix but is not the root."""
    actual, other, env = configured_worktree
    record = observed_record(tmp_path, plugin_repo)
    flags = subprocess.check_output(
        ["git", "-C", str(other), "rev-parse", "--is-inside-git-dir",
         "--is-bare-repository", "--is-inside-work-tree", "--show-prefix"],
        env=env,
    )
    assert flags.splitlines() == [b"false", b"false", b"false", b""]
    result = run_trial(tmp_path, record, (other,))
    assert result.returncode == 2 and not result.stdout
    assert "plugin" in result.stderr and str(other) not in result.stderr


def test_bare_root_with_final_lf(tmp_path, plugin_repo, bare_plugin):
    """Strip only Git's one terminator: a root named with a final LF stays exact."""
    bare, env = bare_plugin
    root = bare.rename(bare.with_name(bare.name + "\n"))
    child = root / "sub"
    child.mkdir()
    # The old name now links to the child, so stripping both LFs finds `sub`.
    bare.symlink_to(child, target_is_directory=True)
    raw = subprocess.check_output(
        ["git", "-C", str(child), "rev-parse", "--absolute-git-dir"], env=env
    )
    assert raw == os.fsencode(root.resolve()) + b"\n"
    assert Path(os.fsdecode(raw.rstrip(b"\n"))).samefile(child)
    record = observed_record(tmp_path, plugin_repo)
    bad = run_trial(tmp_path, record, (child,))
    assert bad.returncode == 2 and not bad.stdout
    good = run_trial(tmp_path, record, (root,))
    assert good.returncode == 0, good.stderr


def test_worktree_root_with_final_lf(tmp_path, plugin_repo):
    """A non-bare root whose name ends in LF is still accepted."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    repo = tmp_path / "clone\n"
    subprocess.run(
        ["git", "clone", "--quiet", str(plugin_repo[0]), str(repo)],
        env=env,
        check=True,
    )
    result = run_trial(tmp_path, observed_record(tmp_path, plugin_repo), (repo,))
    assert result.returncode == 0, result.stderr
