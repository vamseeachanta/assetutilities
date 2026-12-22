"""Branch decisions use explicit hand-derived set membership, not age guesses.

Fixture: main and topic/done have reachable tips; topic/open does not.
Subtracting protected/current branches leaves only topic/done for review.
The monthly example retains January and the preceding December across a year.
"""

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts/git/branch_hygiene.py"
SPEC = importlib.util.spec_from_file_location("branch_hygiene", SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_classification():
    refs = ["refs/heads/main", "refs/heads/topic/done", "refs/heads/topic/open"]
    result = module.classify(refs, refs[:2], "refs/heads/topic/open", "refs/heads/main")
    assert [row["status"] for row in result] == [
        "protected", "merged_review", "current"
    ]


def test_unmerged_is_preserved_and_default_names_protected():
    refs = [f"refs/heads/{name}" for name in ("main", "master", "develop", "topic")]
    result = module.classify(refs, [], None, "refs/heads/develop")
    assert [row["status"] for row in result] == [
        "protected", "protected", "protected", "unmerged"
    ]


def test_remote_names_and_symbolic_refs():
    refs = ["refs/remotes/origin/main", "refs/remotes/origin/topic"]
    result = module.classify(refs, refs, None, "refs/remotes/origin/main")
    assert [row["status"] for row in result] == ["protected", "merged_review"]
    assert result[1]["ref"] == "refs/remotes/origin/topic"


@pytest.mark.parametrize("month,previous", [("202601", "202512"), ("202603", "202602")])
def test_month_retention(month, previous):
    # Calendar predecessor: January wraps to December of the preceding year.
    refs = [f"refs/heads/{name}" for name in (month, previous, "202401", "topic")]
    result = module.classify(refs, refs, None, "refs/heads/main", month)
    assert [row["monthly"] for row in result] == [
        "retained", "retained", "outside_window", "not_monthly"
    ]


@pytest.mark.parametrize("month", ["202600", "202613", "20261", "abcd01", "000001"])
def test_invalid_month(month):
    with pytest.raises(ValueError):
        module.classify([], [], None, "refs/heads/main", month)


def test_runner_clears_git_bindings(monkeypatch):
    tmp_path = Path("fixture")
    monkeypatch.setenv("GIT_DIR", "unrelated")
    monkeypatch.setenv("GIT_WORK_TREE", "unrelated")
    monkeypatch.setenv("GIT_COMMON_DIR", "unrelated")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(kwargs)
        assert args == ["git", "rev-parse", "--is-inside-work-tree"]
        return subprocess.CompletedProcess(args, 0, "true\n", "")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    assert module.git(tmp_path, "rev-parse", "--is-inside-work-tree") == "true"
    assert not any(key.startswith("GIT_") for key in seen["env"])
    assert seen["cwd"] == tmp_path
    assert seen["shell"] is False


def test_inspection_only_uses_read_commands(monkeypatch):
    tmp_path = Path("fixture")
    calls = []

    def fake_git(repo, *args):
        calls.append(args)
        if args[0] == "remote":
            return "origin"
        if args[0] == "rev-parse":
            return "a" * 40
        if args[0] == "symbolic-ref":
            return "refs/heads/topic/open"
        if "--merged" in args:
            return "refs/heads/main\nrefs/heads/topic/done"
        return (
            "refs/heads/main\t\t\t\nrefs/heads/topic/done\t\t\t\n"
            "refs/heads/topic/open\t\t\tactive\n"
            "refs/remotes/origin/HEAD\trefs/remotes/origin/main\t\t"
        )

    monkeypatch.setattr(module, "git", fake_git)
    report = module.inspect(repo=tmp_path, base="main")
    assert len(report["branches"]) == 3
    assert report["base_commit"] == "a" * 40
    assert report["current"] == "topic/open"
    assert {call[0] for call in calls} == {"rev-parse", "remote", "symbolic-ref", "for-each-ref"}
    assert [row["status"] for row in report["branches"]] == [
        "protected", "merged_review", "current"
    ]


def test_detached_head(monkeypatch):
    tmp_path = Path("fixture")
    def fake_git(repo, *args):
        if args[0] == "symbolic-ref":
            raise module.GitError("symbolic-ref", 1)
        return "a" * 40 if args[0] == "rev-parse" else ""

    monkeypatch.setattr(module, "git", fake_git)
    assert module.inspect(tmp_path, "main")["current"] is None


def test_symbolic_ref_error_is_not_detached(monkeypatch):
    tmp_path = Path("fixture")
    def fake_git(repo, *args):
        if args[0] == "symbolic-ref":
            raise module.GitError("symbolic-ref", 128)
        return "a" * 40

    monkeypatch.setattr(module, "git", fake_git)
    with pytest.raises(module.GitError):
        module.inspect(tmp_path, "main")


def test_cli_json_and_findings_exit(monkeypatch, capsys):
    report = {"branches": [{"status": "merged_review"}]}
    monkeypatch.setattr(module, "inspect", lambda *args: report)
    assert module.main(["--base", "main"]) == 0
    assert json.loads(capsys.readouterr().out) == report
    assert module.main(["--base", "main", "--fail-on-findings"]) == 1


@pytest.mark.parametrize("error", [OSError, RuntimeError, IndexError, KeyError, TypeError])
def test_cli_failure_is_redacted(monkeypatch, capsys, error):
    def fail(*args):
        raise error("sensitive environment details")

    monkeypatch.setattr(module, "inspect", fail)
    assert module.main(["--base", "main"]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "sensitive" not in captured.err
    assert "Branch report failed" in captured.err
    assert "Traceback" not in captured.err


def test_invalid_base_option():
    with pytest.raises(ValueError):
        module.inspect(Path("."), "--all")


@pytest.mark.parametrize("code", [1, 128])
def test_git_failure_does_not_expose_stderr(monkeypatch, code):
    monkeypatch.setattr(module.subprocess, "run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, code, "", "private details"))
    with pytest.raises(module.GitError) as caught:
        module.git(Path("fixture"), "for-each-ref")
    assert caught.value.returncode == code
    assert "private details" not in str(caught.value)


def test_cli_no_findings(monkeypatch, capsys):
    monkeypatch.setattr(module, "inspect", lambda *args: {"branches": []})
    assert module.main(["--base", "main", "--fail-on-findings"]) == 0
    assert json.loads(capsys.readouterr().out) == {"branches": []}


def test_monthly_policy_never_changes_reachability():
    refs = ["refs/heads/202401", "refs/heads/202601"]
    report = module.classify(refs, [], None, "refs/heads/main", "202601")
    assert [row["status"] for row in report] == ["unmerged", "unmerged"]
    assert [row["monthly"] for row in report] == ["outside_window", "retained"]


def test_current_branch_wins_over_merged():
    refs = ["refs/heads/topic"]
    assert module.classify(refs, refs, refs[0], "refs/heads/main")[0]["status"] == "current"


def test_full_base_ref_is_protected():
    refs = ["refs/heads/integration"]
    assert module.classify(refs, refs, None, refs[0])[0]["status"] == "protected"


def test_base_failure_stops_inspection(monkeypatch):
    calls = []

    def fail(repo, *args):
        calls.append(args)
        raise module.GitError(args[0], 128)

    monkeypatch.setattr(module, "git", fail)
    with pytest.raises(module.GitError):
        module.inspect(Path("fixture"), "missing")
    assert len(calls) == 1


def git_runner(repo):
    """Return a function that runs Git in ``repo`` without inherited bindings."""
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }

    def run_git(*args, input=None):
        return subprocess.run(
            ["git", *args], cwd=repo, env=environment,
            input=input.encode("utf-8") if input is not None else None,
            capture_output=True, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.decode("utf-8").strip()

    return run_git


@pytest.fixture(scope="module")
def repository_template(tmp_path_factory):
    """One repository with a single commit, copied for each test."""
    repo = tmp_path_factory.mktemp("template") / "repository"
    repo.mkdir()
    run_git = git_runner(repo)
    # Sample hooks would only make every copy slower.
    run_git("init", "--initial-branch=main", "--template=")
    tree = run_git("hash-object", "-w", "-t", "tree", "--stdin", input="")
    # Build the fixture commit without requiring or changing Git identity settings.
    commit = run_git(
        "hash-object", "-w", "-t", "commit", "--stdin",
        input=f"tree {tree}\nauthor Fixture <> 0 +0000\n"
              "committer Fixture <> 0 +0000\n\nInitial fixture\n",
    )
    run_git("update-ref", "refs/heads/main", commit)
    return repo


@pytest.fixture
def git_repository(repository_template, tmp_path):
    repo = tmp_path / "repository"
    shutil.copytree(repository_template, repo)
    return repo, git_runner(repo)


def create_refs(run_git, commit, *refs):
    """Point every ref at ``commit`` with a single Git process."""
    run_git("update-ref", "--stdin",
            input="".join(f"create {ref} {commit}\n" for ref in refs))


def configure_remotes(repo, *names):
    """Configure remotes the way ``git remote add`` would, via plain config.

    Newer Git (seen on 2.56) refuses ``git remote add`` when the new name's ref
    namespace nests inside or around an existing remote's, for example
    ``fatal: remote name 'mirror/team' is a subset of existing remote 'mirror'``.
    Such overlapping remotes still exist in real repositories (older Git, edited
    config), and ``git remote`` still lists them, so the namespace tests keep
    modelling them by writing the same url and default fetch refspec directly.
    """
    with (repo / ".git/config").open("a", encoding="utf-8", newline="\n") as config:
        for name in names:
            config.write(f'[remote "{name}"]\n\turl = .\n'
                         f"\tfetch = +refs/heads/*:refs/remotes/{name}/*\n")


@pytest.mark.parametrize("base,base_ref", [
    ("integration", "refs/heads/integration"),
    ("heads/integration", "refs/heads/integration"),
    ("refs/heads/integration", "refs/heads/integration"),
    ("origin/integration", "refs/remotes/origin/integration"),
    ("remotes/origin/integration", "refs/remotes/origin/integration"),
    ("refs/remotes/origin/integration", "refs/remotes/origin/integration"),
])
def test_inspection_protects_resolved_base(git_repository, base, base_ref, capsys):
    repo, run_git = git_repository
    commit = run_git("rev-parse", "HEAD")
    run_git("update-ref", base_ref, commit)
    commands = [("status", "--porcelain"), ("rev-parse", "HEAD"),
                ("for-each-ref", "--format=%(refname) %(objectname)")]
    before = [run_git(*args) for args in commands]

    report = module.inspect(repo, base)

    assert report["base"] == base
    assert report["base_commit"] == commit
    assert {row["ref"]: row["status"] for row in report["branches"]} == {
        "refs/heads/main": "protected", base_ref: "protected",
    }
    assert module.main([
        "--repo", repo.as_posix(), "--base", base, "--fail-on-findings",
    ]) == 0
    assert json.loads(capsys.readouterr().out) == report
    assert [run_git(*args) for args in commands] == before


@pytest.mark.parametrize("base", ["HEAD", "HEAD~0", "HEAD^{commit}", "commit_id"])
def test_commit_expression_does_not_protect_unrelated_refs(git_repository, base):
    repo, run_git = git_repository
    commit = run_git("rev-parse", "HEAD")
    run_git("update-ref", "refs/heads/topic", commit)
    if base == "commit_id":
        base = commit

    report = module.inspect(repo, base)

    assert report["base_commit"] == commit
    assert {row["ref"]: row["status"] for row in report["branches"]} == {
        "refs/heads/main": "protected", "refs/heads/topic": "merged_review",
    }


@pytest.mark.parametrize("name,base,status,exit_code", [
    ("trunk", "main", "merged_review", 1),
    ("main", "refs/heads/main", "protected", 0),
    ("integration", "refs/remotes/integration", "protected", 0),
])
def test_single_component_remote_ref(git_repository, capsys, name, base, status, exit_code):
    repo, run_git = git_repository
    ref = f"refs/remotes/{name}"
    run_git("update-ref", ref, run_git("rev-parse", "HEAD"))

    report = module.inspect(repo, base)

    assert {row["ref"]: row["status"] for row in report["branches"]}[ref] == status
    assert module.main([
        "--repo", repo.as_posix(), "--base", base, "--fail-on-findings",
    ]) == exit_code
    captured = capsys.readouterr()
    assert not captured.err
    assert json.loads(captured.out) == report


@pytest.mark.parametrize("name", ["develop", "release/integration"])
@pytest.mark.parametrize("remote_base", [False, True])
@pytest.mark.parametrize("unrelated", [False, True])
@pytest.mark.parametrize("remote", ["mirror", "mirror/team", "mirror/team/nested"])
def test_base_protection_across_namespaces(
    git_repository, capsys, name, remote_base, unrelated, remote,
):
    repo, run_git = git_repository
    commit = run_git("rev-parse", "HEAD")
    configure_remotes(repo, *sorted({"origin", "mirror", remote}))
    assert set(run_git("remote").splitlines()) == {"origin", "mirror", remote}
    protected = [f"refs/heads/{name}", f"refs/remotes/origin/{name}",
                 f"refs/remotes/{remote}/{name}"]
    expected = dict.fromkeys(["refs/heads/main", *protected], "protected")
    if unrelated:
        expected["refs/heads/topic/integration"] = "merged_review"
    create_refs(run_git, commit, *(ref for ref in expected if ref != "refs/heads/main"))
    base = f"{remote}/{name}" if remote_base else name
    commands = [("status", "--porcelain"), ("rev-parse", "HEAD"),
                ("for-each-ref", "--format=%(refname) %(objectname)"),
                ("config", "--local", "--list")]
    before = [run_git(*args) for args in commands]

    report = module.inspect(repo, base)

    assert {row["ref"]: row["status"] for row in report["branches"]} == expected
    assert module.main([
        "--repo", repo.as_posix(), "--base", base, "--fail-on-findings",
    ]) == int(unrelated)
    assert json.loads(capsys.readouterr().out) == report
    assert [run_git(*args) for args in commands] == before


@pytest.mark.parametrize("name", ["main", "master"])
@pytest.mark.parametrize("remote", ["mirror/team", "mirror/team/nested"])
def test_default_names_with_configured_remote_prefix(git_repository, capsys, name, remote):
    repo, run_git = git_repository
    remote_names = ("mirror", "mirror/team", "mirror/team/nested")
    configure_remotes(repo, *remote_names)
    assert set(run_git("remote").splitlines()) == set(remote_names)
    ref = f"refs/remotes/{remote}/{name}"
    run_git("update-ref", ref, run_git("rev-parse", "HEAD"))

    assert module.main([
        "--repo", repo.as_posix(), "--base", "main", "--fail-on-findings",
    ]) == 0
    captured = capsys.readouterr()
    assert not captured.err
    assert {row["ref"]: row["status"] for row in json.loads(captured.out)["branches"]} == {
        "refs/heads/main": "protected", ref: "protected",
    }


@pytest.mark.parametrize("name", ["topic", "topic/nested"])
def test_current_branch_with_tag_collision(git_repository, capsys, name):
    repo, run_git = git_repository
    commit = run_git("rev-parse", "HEAD")
    current_ref = f"refs/heads/{name}"
    run_git("update-ref", current_ref, commit)
    run_git("update-ref", f"refs/tags/{name}", commit)
    run_git("symbolic-ref", "HEAD", current_ref)
    commands = [("status", "--porcelain"), ("rev-parse", "HEAD"),
                ("symbolic-ref", "HEAD"), ("for-each-ref", "--format=%(refname) %(objectname)")]
    before = [run_git(*args) for args in commands]

    report = module.inspect(repo, "main")

    assert report["current"] == name
    assert {row["ref"]: row["status"] for row in report["branches"]} == {
        "refs/heads/main": "protected", current_ref: "current",
    }
    assert module.main([
        "--repo", repo.as_posix(), "--base", "main", "--fail-on-findings",
    ]) == 0
    assert json.loads(capsys.readouterr().out) == report
    assert [run_git(*args) for args in commands] == before


@pytest.mark.parametrize("base,base_ref", [
    ("integration", "refs/heads/integration"),
    ("origin/integration", "refs/remotes/origin/integration"),
])
def test_ambiguous_named_base_is_rejected(git_repository, capsys, base, base_ref):
    repo, run_git = git_repository
    commit = run_git("rev-parse", "HEAD")
    run_git("update-ref", base_ref, commit)
    run_git("update-ref", f"refs/tags/{base}", commit)
    commands = [("status", "--porcelain"), ("rev-parse", "HEAD"),
                ("for-each-ref", "--format=%(refname) %(objectname)")]
    before = [run_git(*args) for args in commands]

    with pytest.raises(ValueError):
        module.inspect(repo, base)
    assert module.main([
        "--repo", repo.as_posix(), "--base", base, "--fail-on-findings",
    ]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "Branch report failed" in captured.err
    assert "Traceback" not in captured.err
    assert base not in captured.err
    assert {row["ref"]: row["status"] for row in module.inspect(repo, base_ref)["branches"]} == {
        "refs/heads/main": "protected", base_ref: "protected",
    }
    assert [run_git(*args) for args in commands] == before


def test_active_linked_branch_is_not_stale(git_repository, tmp_path, capsys):
    repo, run_git = git_repository
    linked = tmp_path / "private checkout"
    run_git("worktree", "add", "-b", "desk/active", str(linked), "main")
    before = run_git("worktree", "list", "--porcelain")
    assert module.main([
        "--repo", str(repo), "--base", "main", "--fail-on-findings",
    ]) == 0
    output = capsys.readouterr().out
    assert linked.name not in output
    assert {row["ref"]: row["status"] for row in json.loads(output)["branches"]} == {
        "refs/heads/main": "protected",
        "refs/heads/desk/active": "protected",
    }
    assert run_git("worktree", "list", "--porcelain") == before

    # Looking back from the linked checkout still preserves its own status.
    run_git("branch", "topic/idle", "main")
    report = module.inspect(linked, "main")
    assert {row["ref"]: row["status"] for row in report["branches"]} == {
        "refs/heads/main": "protected",
        "refs/heads/desk/active": "current",
        "refs/heads/topic/idle": "merged_review",
    }


@pytest.mark.parametrize("linked", [False, True])
def test_occupied_branch_protects_only_its_configured_upstream(
    git_repository, tmp_path, linked, capsys
):
    repo, run_git = git_repository
    configure_remotes(repo, "origin", "mirror")
    upstream = "refs/remotes/origin/topic/shared"
    other = "refs/remotes/mirror/topic/shared"
    create_refs(run_git, run_git("rev-parse", "HEAD"), upstream)
    run_git("branch", "--track", "desk/local", "origin/topic/shared")
    if linked:
        run_git("worktree", "add", str(tmp_path / "other checkout"), "desk/local")
    else:
        run_git("switch", "desk/local")
    before = run_git("worktree", "list", "--porcelain")
    assert module.main(["--repo", str(repo), "--base", "main", "--fail-on-findings"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert {row["ref"]: row["status"] for row in result["branches"]} == {
        "refs/heads/main": "protected",
        "refs/heads/desk/local": "protected" if linked else "current",
        upstream: "protected",
    }
    create_refs(run_git, run_git("rev-parse", "HEAD"), other)
    report = module.inspect(repo, "main")
    assert {row["ref"] for row in report["branches"] if row["status"] == "merged_review"} == {other}
    assert run_git("worktree", "list", "--porcelain") == before


def test_idle_branch_does_not_protect_a_merged_upstream(git_repository):
    repo, run_git = git_repository
    configure_remotes(repo, "origin")
    upstream = "refs/remotes/origin/finished"
    create_refs(run_git, run_git("rev-parse", "HEAD"), upstream)
    run_git("branch", "--track", "local", "origin/finished")
    report = module.inspect(repo, "main")
    assert {row["ref"] for row in report["branches"] if row["status"] == "merged_review"} == {
        "refs/heads/local", upstream
    }


def test_remote_default_is_protected_only_on_its_own_remote(git_repository, capsys):
    repo, run_git = git_repository
    configure_remotes(repo, "origin", "mirror")
    default = "refs/remotes/origin/release/trunk"
    other = "refs/remotes/mirror/release/trunk"
    create_refs(run_git, run_git("rev-parse", "HEAD"), default)
    run_git("symbolic-ref", "refs/remotes/origin/HEAD", default)
    assert module.main(["--repo", str(repo), "--base", "main", "--fail-on-findings"]) == 0
    rows = json.loads(capsys.readouterr().out)["branches"]
    assert {row["ref"]: row["status"] for row in rows} == {
        "refs/heads/main": "protected", default: "protected",
    }
    create_refs(run_git, run_git("rev-parse", "HEAD"), other)
    report = module.inspect(repo, "main")
    assert [row["ref"] for row in report["branches"] if row["status"] == "merged_review"] == [other]


def test_local_upstream_of_an_active_branch_is_protected(git_repository):
    repo, run_git = git_repository
    run_git("branch", "integration", "main")
    run_git("switch", "--track", "-c", "working", "integration")
    rows = module.inspect(repo, "main")["branches"]
    assert {row["ref"]: row["status"] for row in rows} == {
        "refs/heads/main": "protected",
        "refs/heads/integration": "protected",
        "refs/heads/working": "current",
    }


def test_symbolic_remote_head_base_protects_target_branch_across_namespaces(
    git_repository, capsys
):
    repo, run_git = git_repository
    configure_remotes(repo, "origin", "mirror")
    commit = run_git("rev-parse", "HEAD")
    create_refs(
        run_git,
        commit,
        "refs/heads/release/trunk",
        "refs/remotes/origin/release/trunk",
        "refs/remotes/mirror/release/trunk",
        "refs/heads/topic/done",
    )
    run_git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release/trunk")

    report = module.inspect(repo, "origin/HEAD")

    assert report["base"] == "origin/HEAD"
    assert report["base_commit"] == commit
    assert {row["ref"]: row["status"] for row in report["branches"]} == {
        "refs/heads/main": "protected",
        "refs/heads/release/trunk": "protected",
        "refs/remotes/origin/release/trunk": "protected",
        "refs/remotes/mirror/release/trunk": "protected",
        "refs/heads/topic/done": "merged_review",
    }
    assert module.main(["--repo", str(repo), "--base", "origin/HEAD", "--fail-on-findings"]) == 1
    assert json.loads(capsys.readouterr().out) == report


def test_chained_two_hop_remote_head_protects_leaf_target(git_repository):
    repo, run_git = git_repository
    configure_remotes(repo, "origin", "mirror")
    commit = run_git("rev-parse", "HEAD")
    create_refs(
        run_git,
        commit,
        "refs/heads/release/trunk",
        "refs/remotes/origin/release/trunk",
        "refs/remotes/mirror/release/trunk",
        "refs/heads/topic/done",
    )
    run_git("symbolic-ref", "refs/remotes/origin/default", "refs/remotes/origin/release/trunk")
    run_git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/default")

    # With base=main, remote HEAD protects only origin's leaf target.
    main_rows = module.inspect(repo, "main")["branches"]
    assert {row["ref"]: row["status"] for row in main_rows} == {
        "refs/heads/main": "protected",
        "refs/heads/release/trunk": "merged_review",
        "refs/remotes/origin/release/trunk": "protected",
        "refs/remotes/mirror/release/trunk": "merged_review",
        "refs/heads/topic/done": "merged_review",
    }

    # With base=origin/HEAD, the two-hop symref resolves to release/trunk across namespaces.
    head_rows = module.inspect(repo, "origin/HEAD")["branches"]
    assert {row["ref"]: row["status"] for row in head_rows} == {
        "refs/heads/main": "protected",
        "refs/heads/release/trunk": "protected",
        "refs/remotes/origin/release/trunk": "protected",
        "refs/remotes/mirror/release/trunk": "protected",
        "refs/heads/topic/done": "merged_review",
    }


def test_chained_two_hop_symref_in_for_each_ref_listing(monkeypatch):
    tmp_path = Path("fixture")

    def fake_git(repo, *args):
        if args[0] == "remote":
            return "origin\nmirror"
        if args[0] == "rev-parse":
            return "refs/heads/main" if "--symbolic-full-name" in args else "a" * 40
        if args[0] == "symbolic-ref":
            return "refs/heads/main"
        if "--merged" in args:
            return (
                "refs/heads/main\n"
                "refs/remotes/origin/release/trunk\n"
                "refs/remotes/mirror/release/trunk"
            )
        return (
            "refs/heads/main\t\t\tactive\n"
            "refs/remotes/origin/HEAD\trefs/remotes/origin/default\t\t\n"
            "refs/remotes/origin/default\trefs/remotes/origin/release/trunk\t\t\n"
            "refs/remotes/origin/release/trunk\t\t\t\n"
            "refs/remotes/mirror/release/trunk\t\t\t"
        )

    monkeypatch.setattr(module, "git", fake_git)
    rows = module.inspect(tmp_path, "main")["branches"]
    assert {row["ref"]: row["status"] for row in rows} == {
        "refs/heads/main": "protected",
        "refs/remotes/origin/release/trunk": "protected",
        "refs/remotes/mirror/release/trunk": "merged_review",
    }


@pytest.mark.parametrize("linked", [False, True])
def test_active_branch_protects_transitive_upstream_chain(
    git_repository, tmp_path, linked
):
    repo, run_git = git_repository
    configure_remotes(repo, "origin", "mirror")
    commit = run_git("rev-parse", "HEAD")
    upstream = "refs/remotes/origin/release/integration"
    unrelated = "refs/remotes/mirror/release/integration"
    create_refs(run_git, commit, upstream, unrelated)
    run_git("branch", "--track", "integration", "origin/release/integration")
    run_git("branch", "--track", "working", "integration")
    if linked:
        run_git("worktree", "add", str(tmp_path / "linked checkout"), "working")
    else:
        run_git("switch", "working")

    rows = module.inspect(repo, "main")["branches"]

    assert {row["ref"]: row["status"] for row in rows} == {
        "refs/heads/main": "protected",
        "refs/heads/integration": "protected",
        "refs/heads/working": "protected" if linked else "current",
        upstream: "protected",
        unrelated: "merged_review",
    }


@pytest.mark.parametrize("linked", [False, True])
def test_remote_head_does_not_truncate_active_upstream_chain(
    git_repository, tmp_path, linked
):
    repo, run_git = git_repository
    configure_remotes(repo, "origin", "mirror")
    commit = run_git("rev-parse", "HEAD")
    upstream = "refs/remotes/origin/release/integration"
    unrelated = "refs/remotes/mirror/release/integration"
    create_refs(run_git, commit, upstream, unrelated)
    run_git("branch", "--track", "integration", "origin/release/integration")
    run_git("branch", "--track", "working", "integration")
    run_git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/integration")
    if linked:
        run_git("worktree", "add", str(tmp_path / "linked checkout"), "working")
    else:
        run_git("switch", "working")

    rows = module.inspect(repo, "main")["branches"]

    assert {row["ref"]: row["status"] for row in rows} == {
        "refs/heads/main": "protected",
        "refs/heads/integration": "protected",
        "refs/heads/working": "protected" if linked else "current",
        upstream: "protected",
        unrelated: "merged_review",
    }


def test_active_upstream_cycle_terminates_cleanly(git_repository):
    repo, run_git = git_repository
    commit = run_git("rev-parse", "HEAD")
    create_refs(run_git, commit, "refs/heads/alpha", "refs/heads/beta")
    run_git("branch", "--set-upstream-to=beta", "alpha")
    run_git("branch", "--set-upstream-to=alpha", "beta")
    run_git("switch", "alpha")

    rows = module.inspect(repo, "main")["branches"]

    assert {row["ref"]: row["status"] for row in rows} == {
        "refs/heads/main": "protected",
        "refs/heads/alpha": "current",
        "refs/heads/beta": "protected",
    }


def test_batch_preserves_order_and_checks_all_repositories(
    git_repository, tmp_path, capsys
):
    first, first_git = git_repository
    second = tmp_path / "second private checkout"
    shutil.copytree(first, second)
    second_git = git_runner(second)
    second_git("branch", "finished", "main")
    before = [git("show-ref") for git in (first_git, second_git)]
    args = ["--repo", str(first), "--repo", str(second), "--base", "main"]
    assert module.main(args + ["--fail-on-findings"]) == 1
    output = capsys.readouterr().out
    assert str(tmp_path) not in output and second.name not in output
    reports = json.loads(output)["repositories"]
    assert reports == [module.inspect(first, "main"), module.inspect(second, "main")]
    assert module.main(args) == 0
    assert capsys.readouterr().out == output
    assert [git("show-ref") for git in (first_git, second_git)] == before


def test_batch_reports_no_partial_results_when_a_checkout_is_missing(
    git_repository, tmp_path, capsys
):
    repo, _ = git_repository
    missing = tmp_path / "missing private checkout"
    assert module.main([
        "--repo", str(missing), "--repo", str(repo), "--base", "main",
    ]) == 2
    captured = capsys.readouterr()
    assert not captured.out and missing.name not in captured.err
