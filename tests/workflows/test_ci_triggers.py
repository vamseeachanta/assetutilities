"""Pin pull-request coverage and preserve the existing test gate contract."""

from functools import cache
from pathlib import Path
import ast
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

import yaml

WORKFLOW_PATH = Path(__file__).resolve().parents[2] / ".github/workflows/tests.yml"


@cache
def _workflow() -> dict:
    """Parse the read-only workflow once across all routing cases."""
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def test_pull_requests_allow_every_base_branch() -> None:
    """Every base branch must receive the test gates."""
    workflow = _workflow()
    events = workflow.get("on", workflow.get(True))
    assert "pull_request" in events
    trigger = events["pull_request"] or {}
    assert "branches" not in trigger
    assert "branches-ignore" not in trigger


def test_push_branches_remain_main_only() -> None:
    """Keep feature-branch pushes from duplicating pull-request runs."""
    workflow = _workflow()
    events = workflow.get("on", workflow.get(True))
    assert events["push"]["branches"] == ["main"]


def test_existing_gate_jobs_are_preserved() -> None:
    """Keep the gate ids and explicit check names stable."""
    assert {key: job.get("name") for key, job in _workflow()["jobs"].items()} == {
        "gates": "Gates",
    }


def test_concurrency_cancels_pull_request_runs_only() -> None:
    """Push and dispatch runs get unique groups; only PR runs cancel."""
    concurrency = _workflow()["concurrency"]
    assert "github.run_id" in concurrency["group"]
    assert "github.event_name == 'pull_request' && github.ref" in concurrency["group"]
    assert (
        concurrency["cancel-in-progress"]
        == "${{ github.event_name == 'pull_request' }}"
    )


def _evaluate_expression(expression: str, context: dict) -> object:
    """Evaluate the YAML's quoted literals, equality and short-circuit subset."""
    expression = expression.strip()
    if expression.startswith("${{") and expression.endswith("}}"):
        expression = expression[3:-2].strip()
    parts = re.split(r"('(?:[^']|'')*')", expression)
    for index, part in enumerate(parts):
        if index % 2:
            parts[index] = repr(part[1:-1].replace("''", "'"))
        else:
            parts[index] = part.replace("&&", " and ").replace("||", " or ")

    def visit(node: ast.AST) -> object:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, (ast.Attribute, ast.Name)):
            key = ast.unparse(node)
            if key in context:
                return context[key]
        if isinstance(node, ast.BoolOp):
            value = visit(node.values[0])
            for operand in node.values[1:]:
                if isinstance(node.op, ast.Or) and value:
                    return value
                if isinstance(node.op, ast.And) and not value:
                    return value
                value = visit(operand)
            return value
        if (
            isinstance(node, ast.Compare)
            and len(node.ops) == 1
            and isinstance(node.ops[0], ast.Eq)
        ):
            value, other = visit(node.left), visit(node.comparators[0])
            if isinstance(value, str) and isinstance(other, str):
                return value.casefold() == other.casefold()
            return value == other
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "fromJSON"
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Constant)
            and not node.keywords
        ):
            return json.loads(visit(node.args[0]))
        raise ValueError(f"Unsupported expression: {expression}")

    try:
        tree = ast.parse("(" + "".join(parts) + ")", mode="eval")
    except SyntaxError as error:
        raise ValueError(f"Unsupported expression: {expression}") from error
    return visit(tree.body)


@pytest.mark.parametrize(
    "expression", ["unknown.context", "fromJSON(vars.PR_GATE_RUNNER)", "!true"]
)
def test_expression_evaluator_rejects_unsupported_syntax(expression: str) -> None:
    """An evaluator error must not masquerade as a successful hosted fallback."""
    with pytest.raises(ValueError, match="Unsupported expression"):
        _evaluate_expression(expression, {})


@pytest.mark.parametrize(
    "expression,expected",
    [
        ("('' || 'yes') && 'selected' || 'fallback'", "selected"),
        ("'yes'\n    && ('selected' || 'fallback')", "selected"),
        ("'' && ('yes' || 'selected') || 'fallback'", "fallback"),
        ("'yes' || unknown.context", "yes"),
        ("'' && unknown.context", ""),
        ("'literal && || (text)'", "literal && || (text)"),
        ("'it''s a literal'", "it's a literal"),
    ],
)
def test_expression_evaluator_grouping_and_literals(
    expression: str, expected: str
) -> None:
    """Preserve grouping, short-circuiting and quoted text during evaluation."""
    assert _evaluate_expression(expression, {}) == expected


@pytest.mark.parametrize(
    "selector",
    [
        None,
        "",
        "[",
        "unknown",
        '["self-hosted", "Linux", "ARM64"]',
        "self-hosted-arm64",
        "SELF-HOSTED-ARM64",
    ],
    ids=["unset", "empty", "malformed", "unknown", "old-json", "token", "case"],
)
@pytest.mark.parametrize(
    "event,head_repository,draft,action,eligible",
    [
        ("pull_request", "target/repository", False, "opened", False),
        ("pull_request", "target/repository", True, "opened", False),
        ("pull_request", "target/repository", True, "edited", False),
        ("pull_request", "fork/repository", False, "opened", False),
        ("pull_request", "fork/repository", True, "opened", False),
        ("pull_request", "", False, "opened", False),
        ("push", "target/repository", False, "", True),
        ("workflow_dispatch", "target/repository", False, "", True),
        ("push", "", False, "", True),
        ("workflow_dispatch", "", False, "", True),
        ("pull_request_target", "target/repository", False, "opened", False),
        ("schedule", "", False, "", False),
        ("workflow_call", "", False, "", False),
    ],
    ids=[
        "same-repo",
        "draft",
        "edited-draft",
        "fork",
        "draft-fork",
        "missing-head",
        "push",
        "dispatch",
        "push-without-pr",
        "dispatch-without-pr",
        "other-event",
        "schedule",
        "workflow-call",
    ],
)
def test_gates_runner_routing(
    selector: str | None,
    event: str,
    head_repository: str,
    draft: bool,
    action: str,
    eligible: bool,
) -> None:
    """Evaluate the exact YAML expression for trusted and untrusted inputs."""
    context = {
        "github.event_name": event,
        "github.repository": "target/repository",
        "github.event.pull_request.head.repo.full_name": head_repository,
        "github.event.pull_request.draft": draft,
        "github.event.action": action,
    }
    if selector is not None:
        context["vars.PR_GATE_RUNNER"] = selector
    else:
        # Missing Actions properties evaluate as an empty string.
        context["vars.PR_GATE_RUNNER"] = ""
    expected = "ubuntu-latest"
    if eligible and selector and selector.casefold() == "self-hosted-arm64":
        expected = ["self-hosted", "Linux", "ARM64"]
    assert (
        _evaluate_expression(_workflow()["jobs"]["gates"]["runs-on"], context)
        == expected
    )


@pytest.mark.parametrize(
    "event,ref",
    [
        ("pull_request", "refs/heads/main"),
        ("pull_request_target", "refs/heads/main"),
        ("schedule", "refs/heads/main"),
        ("workflow_dispatch", "refs/heads/main"),
        ("workflow_dispatch", "refs/heads/Main"),
        ("workflow_dispatch", "refs/heads/MAIN"),
        ("workflow_dispatch", "refs/heads/main-extra"),
        ("workflow_dispatch", "refs/tags/main"),
    ],
)
@pytest.mark.parametrize("enabled", [False, True])
def test_nightly_runner_requires_qualified_pool(event, ref, enabled, tmp_path):
    nightly = yaml.safe_load((WORKFLOW_PATH.parent / "nightly-full.yml").read_text())
    jobs = nightly["jobs"]
    assert jobs["report"]["runs-on"] == "ubuntu-latest"
    assert jobs["full-tests"]["needs"] == "route"
    route = jobs["route"]
    assert route["runs-on"] == "ubuntu-latest"
    (step,) = route["steps"]
    assert route["outputs"]["main"] == "${{ steps." + step["id"] + ".outputs.main }}"
    output = tmp_path / "output"
    output.touch()
    subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env={**os.environ, "GITHUB_REF": ref, "GITHUB_OUTPUT": str(output)},
        check=True,
    )
    outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
    context = {
        "github.event_name": event,
        "github.ref": ref,
        "needs.route.outputs.main": outputs.get("main", ""),
        "vars.NIGHTLY_RUNNER": "self-hosted-arm64" if enabled else "",
    }
    expected = "ubuntu-latest"
    if (
        enabled
        and ref == "refs/heads/main"
        and event in {"schedule", "workflow_dispatch"}
    ):
        expected = ["self-hosted", "Linux", "ARM64"]
    assert _evaluate_expression(jobs["full-tests"]["runs-on"], context) == expected
    for step in jobs["full-tests"]["steps"]:
        if "sudo " in step.get("run", ""):
            assert step["if"] == "runner.environment == 'github-hosted'"


@pytest.mark.parametrize(
    "ref, expected",
    [
        ("refs/heads/main", True),
        ("refs/heads/feature", False),
        ("refs/tags/main", False),
        ("refs/heads/Main", False),
    ],
)
def test_nightly_report_only_on_main(ref, expected, tmp_path):
    """Only a main dispatch may call the issue script, even after test failure."""
    nightly = yaml.safe_load(WORKFLOW_PATH.with_name("nightly-full.yml").read_text())
    report = nightly["jobs"]["report"]
    condition = report["if"]
    assert "always()" in condition
    context = {"always": True, "github.ref": ref, "github.event_name": "workflow_dispatch"}
    if not _evaluate_expression(condition.replace("always()", "always"), context):
        assert not expected
        return

    # Actions compares refs case-insensitively. Exercise the final step offline.
    script = tmp_path / "scripts/ci/nightly_health_issue.sh"
    script.parent.mkdir(parents=True)
    script.write_text('echo "$1"')
    command = report["steps"][-1]["run"].replace("${{ needs.full-tests.result }}", "success")
    result = subprocess.run(
        ["bash", "-e", "-c", command],
        cwd=tmp_path,
        env={**os.environ, "GITHUB_REF": ref},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == ("success" if expected else "")


def test_runner_json_is_a_fixed_label_list() -> None:
    """Only literal labels may be decoded; repository variables are selectors."""
    expression = _workflow()["jobs"]["gates"]["runs-on"]
    assert re.findall(r"fromJSON\(([^)]*)\)", expression) == [
        '\'["self-hosted", "Linux", "ARM64"]\''
    ]


def test_workflow_has_read_only_permissions() -> None:
    """Jobs inherit only read access to repository contents."""
    workflow = _workflow()
    assert workflow.get("permissions") == {"contents": "read"}
    for job in workflow["jobs"].values():
        assert "permissions" not in job
        assert "secrets" not in job


def test_checkouts_do_not_persist_credentials() -> None:
    """Dependency and test commands must not inherit checkout credentials."""
    checkouts = [
        step
        for job in _workflow()["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("actions/checkout@")
    ]
    assert checkouts
    for checkout in checkouts:
        assert checkout["with"].get("persist-credentials") is False


def test_selected_tests_run_inside_gates() -> None:
    """The PR runs the selector's targets in the Gates job, not a fan-out."""
    steps = _workflow()["jobs"]["gates"]["steps"]
    commands = "\n".join(step.get("run", "") for step in steps)
    assert "scripts/ci/select_test_targets.py" in commands
    assert "uv run python -m pytest $TARGETS -q -n logical" in commands
    assert "uses" not in _workflow()["jobs"]["gates"]


def test_selected_tests_have_a_timeout_and_leave_slow_tests_to_nightly() -> None:
    """A hung test stops; slow tests stay out; the pytest.ini filters still hold."""
    steps = _workflow()["jobs"]["gates"]["steps"]
    run = next(s["run"] for s in steps if s.get("name") == "Run selected tests")
    assert "--timeout=60" in run
    assert '-m "not slow and not live_data and not pdf_integration"' in run


def _concurrency_for(event: str, ref: str, run_id: str) -> tuple[str, bool]:
    """Evaluate the actual YAML group and cancellation for one event."""
    concurrency = _workflow()["concurrency"]
    context = {
        "github.workflow": "Tests",
        "github.event_name": event,
        "github.ref": ref,
        "github.run_id": run_id,
    }
    group = re.sub(
        r"\$\{\{(.*?)\}\}",
        lambda match: str(_evaluate_expression(match[1], context)),
        concurrency["group"],
    )
    cancel = concurrency["cancel-in-progress"]
    if isinstance(cancel, str):
        cancel = _evaluate_expression(
            cancel.removeprefix("${{").removesuffix("}}"), context
        )
    return group, cancel


def test_pull_request_concurrency_groups() -> None:
    """Runs of one PR share a group; distinct PRs remain independent."""
    first = _concurrency_for("pull_request", "refs/pull/1/merge", "101")
    repeat = _concurrency_for("pull_request", "refs/pull/1/merge", "102")
    other = _concurrency_for("pull_request", "refs/pull/2/merge", "103")
    assert first == repeat == ("Tests-refs/pull/1/merge", True)
    assert other == ("Tests-refs/pull/2/merge", True)
    assert first[0] != other[0]


@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "schedule"])
def test_non_pull_request_runs_have_unique_groups(event: str) -> None:
    """Every non-PR event uses its run id without cancelling other runs."""
    first = _concurrency_for(event, "refs/heads/main", "101")
    second = _concurrency_for(event, "refs/heads/main", "102")
    assert first == ("Tests-101", False)
    assert second == ("Tests-102", False)
    assert first[0] != second[0]


@pytest.mark.parametrize(
    "file, job, consumer",
    [
        ("tests.yml", "gates", "pytest"),
        ("nightly-full.yml", "full-tests", "pytest"),
        ("docs.yml", "docs", "mkdocs build"),
        ("pages.yml", "build", "mkdocs build"),
    ],
)
def test_calculation_source_precedes_consumers(file, job, consumer):
    workflow = yaml.safe_load(WORKFLOW_PATH.with_name(file).read_text())
    steps = workflow["jobs"][job]["steps"]
    source = next(
        i
        for i, step in enumerate(steps)
        if step.get("uses") == "./.github/actions/calculation-source"
    )
    assert "if" not in steps[source]
    assert not steps[source].get("continue-on-error", False)
    first_use = next(
        i for i, step in enumerate(steps) if consumer in step.get("run", "")
    )
    assert source < first_use
    if job == "gates":
        merge = next(i for i, s in enumerate(steps) if s.get("id") == "local_merge")
        assert merge < source


def test_gate_contracts_run_before_the_selector() -> None:
    """These suites run on every PR, whatever the selector later chooses."""
    commands = [step.get("run", "") for step in _workflow()["jobs"]["gates"]["steps"]]
    contracts = next(
        index for index, run in enumerate(commands) if "test_ci_triggers.py" in run
    )
    assert commands[contracts].split() == [
        *"uv run python -m pytest -q".split(),
        "tests/workflows/test_ci_triggers.py",
        "tests/release",
        "tests/devtools/test_test_target_explain.py",
        "tests/ci/test_select_test_targets.py",
    ]
    selector = next(
        index
        for index, run in enumerate(commands)
        if "scripts/ci/select_test_targets.py" in run
    )
    assert contracts < selector


def test_selected_run_omits_only_contracts_already_run() -> None:
    """A full selection must run the same checks exactly once."""
    steps = _workflow()["jobs"]["gates"]["steps"]
    first = next(s for s in steps if "test_ci_triggers.py" in s.get("run", ""))
    selected = next(s for s in steps if s.get("name") == "Run selected tests")
    contracts = {p for p in first["run"].split() if p.startswith("tests/")}
    assert "if" not in first
    assert not first.get("continue-on-error", False)
    omitted = re.findall(r"--deselect=(tests/\S+)", selected["run"])
    assert {p.rstrip("/") for p in omitted} == contracts
    assert "tests/release/" in omitted


def test_source_hygiene_runs_once_per_pull_request() -> None:
    """A push trigger for every branch would double the run of each PR."""
    path = WORKFLOW_PATH.with_name("source-hygiene.yml")
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    events = workflow.get("on", workflow.get(True))
    assert events["push"] == {"branches": ["main"]}
    assert "pull_request" in events


def test_pull_request_activity_types_include_retargeting() -> None:
    """Retargeting must start fresh gates; leaving draft must start them too."""
    workflow = _workflow()
    events = workflow.get("on", workflow.get(True))
    assert events["pull_request"] == {
        "types": ["opened", "synchronize", "reopened", "edited", "ready_for_review"]
    }


@pytest.mark.parametrize("draft", [True, False])
@pytest.mark.parametrize(
    "action", ["opened", "synchronize", "reopened", "edited", "ready_for_review"]
)
def test_draft_and_edited_pull_requests_keep_every_gate(
    draft: bool, action: str
) -> None:
    """Every subscribed PR activity must retain both gates, including drafts."""
    workflow = _workflow()
    events = workflow.get("on", workflow.get(True))
    assert action in events["pull_request"]["types"]
    context = {
        "github.event_name": "pull_request",
        "github.event.action": action,
        "github.event.pull_request.draft": draft,
    }
    for job_id, job in workflow["jobs"].items():
        for node in [job, *job.get("steps", [])]:
            assert "draft" not in str(node.get("if", "")), job_id
        condition = job.get("if", True)
        if isinstance(condition, str):
            condition = _evaluate_expression(condition, context)
        assert condition is True, job_id


def test_edit_events_cannot_skip_jobs_or_steps() -> None:
    """An edit must not replace failing checks with skipped checks."""
    for job in _workflow()["jobs"].values():
        for node in [job, *job.get("steps", [])]:
            condition = str(node.get("if", ""))
            assert not re.search(r"github\.event\.(action|changes)\b", condition)


@pytest.mark.parametrize(
    "job_id,checkout_index",
    [
        (job_id, index)
        for job_id, job in _workflow()["jobs"].items()
        for index, step in enumerate(job.get("steps", []))
        if step.get("uses", "").startswith("actions/checkout@")
    ],
)
def test_checkouts_build_current_base_merge(job_id: str, checkout_index: int) -> None:
    """Every checkout must build and guard a merge of the current base and head."""
    steps = _workflow()["jobs"][job_id]["steps"]
    checkout = steps[checkout_index]
    merge = steps[checkout_index + 1]
    assert merge["if"] == "github.event_name == 'pull_request'"
    assert merge["id"] == "local_merge"
    assert merge["env"] == {
        "BASE_REF": "${{ github.event.pull_request.base.ref }}",
        "BASE_URL": "${{ github.event.pull_request.base.repo.clone_url }}",
        "PR_HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
        "EVENT_BASE_SHA": "${{ github.event.pull_request.base.sha }}",
    }
    assert checkout["with"]["ref"] == (
        "${{ github.event.pull_request.head.sha || github.sha }}"
    )
    assert checkout["with"]["repository"] == (
        "${{ github.event.pull_request.head.repo.full_name || github.repository }}"
    )
    script = merge["run"]
    for fragment in (
        'git fetch --no-tags "$BASE_URL"',
        'git merge --no-ff --no-edit "$PR_HEAD_SHA"',
        "git cat-file -p HEAD",
        "${#parents[@]}",
        "${parents[0]}",
        "${parents[1]}",
        'echo "tip=$tip" >> "$GITHUB_OUTPUT"',
        "event_base=$EVENT_BASE_SHA",
        "exit 1",
    ):
        assert fragment in script
    assert "${{" not in script
    assert script.count("$EVENT_BASE_SHA") == 1


def test_merge_checkout_contract_is_nonempty_and_api_independent() -> None:
    """The contract cannot silently disappear or depend on computed merges."""
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "actions/checkout@" in text
    assert "merge_commit_sha" not in text
    assert "gh api" not in text
    assert not re.search(r"\[\[.*(?:base\.sha|EVENT_BASE_SHA)", text)


def _git(directory: Path, *arguments: str) -> str:
    """Run fixture Git commands without inherited repository bindings."""
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    return subprocess.check_output(
        ["git", *arguments], cwd=directory, env=env, text=True, stderr=subprocess.STDOUT
    ).strip()


def _commit(directory: Path, branch: str, filename: str, content: str) -> str:
    """Import synthetic fixture data without changing any configured identity."""
    message = "Update fixture content\n\nCo-Authored-By: Codex <noreply@openai.com>\n"
    parent = _git(
        directory, "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}"
    )
    stream = (
        f"commit refs/heads/{branch}\n"
        "committer Fixture <fixture> 1 +0000\n"
        f"data {len(message.encode())}\n{message}"
        + (f"from {parent}\n" if parent else "")
        + f"M 100644 inline {filename}\ndata {len(content.encode())}\n{content}\n"
    )
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    subprocess.run(
        ["git", "fast-import", "--quiet"],
        cwd=directory,
        env=env,
        # Bytes: in text mode Windows adds carriage returns, and the sizes are wrong.
        input=stream.encode(),
        capture_output=True,
        check=True,
    )
    return _git(directory, "rev-parse", branch)


def _merge_fixture(root: Path, case: str) -> tuple[Path, str, str, str, str]:
    """Create a bare base repository and a detached runner checkout."""
    origin = root / "origin.git"
    _git(root, "init", "--bare", str(origin))
    event_base = _commit(origin, "main", "base.txt", "original\n")
    _git(origin, "branch", "feature", event_base)
    filename = "base.txt" if case == "conflict" else "feature.txt"
    head = _commit(origin, "feature", filename, "feature\n")
    if case == "shallow":
        for index in range(6):
            _commit(origin, "main", "history.txt", f"{index}\n")
    if case != "descendant":
        _commit(origin, "main", "base.txt", "current base\n")
    tip = _git(origin, "rev-parse", "main")
    runner = root / "runner"
    url = origin.as_uri()
    _git(root, "clone", "--depth=1", "--branch=feature", url, str(runner))
    _git(runner, "checkout", "--detach", head)
    return runner, url, head, tip, event_base


@pytest.mark.parametrize(
    "case", ["moved", "conflict", "shallow", "descendant", "no-api"]
)
def test_local_merge_behaviour(tmp_path: Path, case: str) -> None:
    """Execute the shipped script against real histories, including stale events."""
    runner, url, head, tip, event_base = _merge_fixture(tmp_path, case)
    merge = next(
        step
        for step in _workflow()["jobs"]["gates"]["steps"]
        if step.get("id") == "local_merge"
    )
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env.update(
        BASE_REF="main",
        BASE_URL=url,
        PR_HEAD_SHA=head,
        EVENT_BASE_SHA=event_base,
        GITHUB_OUTPUT=str(tmp_path / "output"),
    )
    if case == "no-api":
        if os.name == "nt":
            pytest.skip("Windows programs do not start from a folder of symlinks")
        binaries = tmp_path / "bin"
        binaries.mkdir()
        for name in ("git", "sed"):
            (binaries / name).symlink_to(shutil.which(name))
        env["PATH"] = str(binaries)
        assert shutil.which("gh", path=env["PATH"]) is None
        assert shutil.which("curl", path=env["PATH"]) is None
    result = subprocess.run(
        [shutil.which("bash"), "-e", "-o", "pipefail", "-c", merge["run"]],
        cwd=runner,
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
    )
    if case == "conflict":
        assert result.returncode != 0
        assert "::error::" in result.stdout
        assert "tested=" not in result.stdout
        assert _git(runner, "rev-parse", "HEAD") == tip
        assert not (runner / ".git" / "MERGE_HEAD").exists()
        return
    assert result.returncode == 0, result.stdout + result.stderr
    parents = _git(runner, "show", "-s", "--format=%P", "HEAD").split()
    assert parents == [tip, head]
    tested = _git(runner, "rev-parse", "HEAD")
    tree = _git(runner, "rev-parse", "HEAD^{tree}")
    assert (
        f"tested={tested} first_parent={tip} second_parent={head} "
        f"tip={tip} event_base={event_base} tree={tree}"
    ) in result.stdout
    assert (tmp_path / "output").read_text() == f"tip={tip}\n"
    if case == "shallow":
        assert _git(runner, "merge-base", tip, head) == event_base


@pytest.mark.parametrize("file", ["docs.yml", "source-hygiene.yml"])
def test_auxiliary_prs_cancel_only_superseded_runs(file: str) -> None:
    workflow = yaml.safe_load(WORKFLOW_PATH.with_name(file).read_text())
    assert workflow["concurrency"] == _workflow()["concurrency"]


@pytest.mark.parametrize(
    "file, job",
    [
        ("tests.yml", "gates"),
        ("pdf-integration.yml", "pdf-integration"),
        ("docs.yml", "docs"),
        ("nightly-full.yml", "full-tests"),
    ],
)
def test_uv_cache_and_environment_use_the_same_lockfile(file, job) -> None:
    workflow = yaml.safe_load(WORKFLOW_PATH.with_name(file).read_text())
    steps = workflow["jobs"][job]["steps"]
    uv = next(s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@"))
    assert uv["with"]["enable-cache"] is True
    assert uv["with"]["cache-dependency-glob"] == "uv.lock"
    assert workflow["env"]["UV_LOCKED"] == "true"
    # PDF still shares the test cache after its PR checks moved into Gates.
    if job != "full-tests":
        assert workflow["env"]["UV_NO_DEV"] == "true"
        assert uv["with"]["cache-suffix"] == ("docs" if job == "docs" else "test")
    if job == "docs":
        # The main-branch build populates the cache for new pull requests.
        pages = yaml.safe_load(WORKFLOW_PATH.with_name("pages.yml").read_text())
        main_steps = pages["jobs"]["build"]["steps"]
        main_uv = next(
            s for s in main_steps if s.get("uses", "").startswith("astral-sh/setup-uv@")
        )
        assert main_uv["with"] == uv["with"]
        for key in ("UV_PYTHON", "UV_NO_DEV", "UV_LOCKED"):
            assert pages["env"][key] == workflow["env"][key]


def test_main_runs_the_whole_fast_suite(tmp_path: Path) -> None:
    steps = _workflow()["jobs"]["gates"]["steps"]
    select = next(step for step in steps if step.get("id") == "select")
    selected = next(step for step in steps if step.get("name") == "Run selected tests")
    assert select["env"]["EVENT_NAME"] == "${{ github.event_name }}"
    output = tmp_path / "output"
    subprocess.run(
        ["bash", "-c", select["run"]],
        cwd=tmp_path,
        env={**os.environ, "EVENT_NAME": "push", "GITHUB_OUTPUT": str(output)},
        check=True,
    )
    assert output.read_text() == "xdist_targets=tests\n"
    assert selected["env"]["TARGETS"] == "${{ steps.select.outputs.xdist_targets }}"


def test_push_keeps_only_selected_case_timings(tmp_path: Path) -> None:
    steps = _workflow()["jobs"]["gates"]["steps"]
    selected = next(step for step in steps if step.get("name") == "Run selected tests")
    report = next(step for step in steps if step.get("name") == "Keep test timings")
    upload = next(step for step in steps if step.get("with", {}).get("name") == "test-results-gates")
    assert report["if"] == upload["if"] == "always() && github.event_name == 'push'"
    assert upload["with"]["path"] == "${{ runner.temp }}/test-results-gates.xml"
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert 'if [[ "$GITHUB_EVENT_NAME" == push ]]' in selected["run"]
    assert '--junitxml="$RUNNER_TEMP/selected.xml"' in selected["run"]
    assert '"${report[@]}"' in selected["run"]
    (tmp_path / "selected.xml").write_text(
        '<testsuite hostname="omit"><testcase classname="tests.test_a" '
        'name="test_x[omit]" time="1.25"><failure>omit</failure></testcase>'
        '<testcase classname="tests.test_a" name="test_y" time="0"/></testsuite>'
    )
    subprocess.run(
        ["bash", "-c", report["run"]],
        env={**os.environ, "RUNNER_TEMP": str(tmp_path)},
        check=True,
    )
    xml = (tmp_path / "test-results-gates.xml").read_text()
    assert "omit" not in xml
    cases = ET.fromstring(xml).findall("testcase")
    assert [c.get("time") for c in cases] == ["1.25", "0"]
    assert cases[0].get("name").startswith("test_x")
    assert cases[1].get("classname") == "tests.test_a"


@pytest.mark.parametrize(
    "families,expected",
    [
        ("Liberation Sans Narrow", 1),
        ("Other Liberation Sans", 1),
        ("Liberation Sans", 0),
        ("Other,Liberation Sans", 0),
        ("Other,Liberation Sans,Third", 0),
    ],
)
def test_nightly_pool_requires_liberation_sans(families, expected):
    workflow = yaml.safe_load(WORKFLOW_PATH.with_name("nightly-full.yml").read_text())
    steps = workflow["jobs"]["full-tests"]["steps"]
    check = next(s for s in steps if "fc-list" in s.get("run", ""))
    assert check["if"] == "runner.environment == 'self-hosted'"
    stubs = """
    libreoffice() { :; }
    fc-list() { echo "$FAMILIES"; }
    """
    result = subprocess.run(
        ["bash", "-e", "-c", stubs + check["run"]],
        env={**os.environ, "FAMILIES": families},
    )
    assert result.returncode == expected


def test_nightly_includes_pdf_conversion() -> None:
    workflow = yaml.safe_load(WORKFLOW_PATH.with_name("nightly-full.yml").read_text())
    assert workflow[True]["schedule"]
    steps = workflow["jobs"]["full-tests"]["steps"]
    assert any("libreoffice-writer" in step.get("run", "") for step in steps)
    assert any(
        "pytest tests " in step.get("run", "") and '-m "not live_data"' in step["run"]
        for step in steps
    )
    pdf = yaml.safe_load(WORKFLOW_PATH.with_name("pdf-integration.yml").read_text())
    steps = pdf["jobs"]["pdf-integration"]["steps"]
    unit = next(
        s for s in steps if s.get("name") == "Run Word output and converter unit tests"
    )
    assert "if" not in unit
    for needle in ("libreoffice-writer", "-m pdf_integration"):
        step = next(step for step in steps if needle in step.get("run", ""))
        assert step["if"] == "github.event_name != 'pull_request'"


def test_nightly_issue_without_junit_does_not_guess_cause(tmp_path):
    reporter = WORKFLOW_PATH.parents[2] / "scripts/ci/nightly_health_issue.sh"
    # Simulate an open issue and capture the comment without contacting GitHub.
    stub = 'gh() { echo "$@" >&2; if [[ "$1 $2" == "issue list" ]]; then echo 1; fi; }'
    calls = subprocess.run(
        ["bash", "-s", "--", "failure", "missing-results"],
        input=stub + "\n" + reporter.read_text(encoding="utf-8"),
        env={**os.environ, "GITHUB_REF": "refs/heads/main", "GH_REPO": "example/project"},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    ).stderr
    assert "No failing test cases were available" in calls
    assert "run log" in calls
    assert "outside pytest" not in calls
