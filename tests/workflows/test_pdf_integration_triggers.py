"""Pin PDF workflow event coverage and cancellation policy."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW_PATH = (
    Path(__file__).resolve().parents[2] / ".github/workflows/pdf-integration.yml"
)


def _workflow(path: Path = WORKFLOW_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _gates() -> dict:
    return _workflow(WORKFLOW_PATH.with_name("tests.yml"))


def _evaluate_expression(expression: str, context: dict) -> object:
    """Evaluate the equality and short-circuit subset used by concurrency."""
    expression = expression.strip()
    for operator in ("||", "&&", "=="):
        if operator in expression:
            left, right = expression.split(operator, 1)
            value = _evaluate_expression(left, context)
            if operator == "||":
                return value or _evaluate_expression(right, context)
            if operator == "&&":
                return value and _evaluate_expression(right, context)
            return value == _evaluate_expression(right, context)
    if expression.startswith("'") and expression.endswith("'"):
        return expression[1:-1]
    return context[expression]


def _concurrency_for(event: str, ref: str, run_id: str) -> tuple[str, bool]:
    concurrency = _gates()["concurrency"]
    context = {
        "github.workflow": _gates()["name"],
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
    """Superseded runs share a group only within one pull request."""
    first = _concurrency_for("pull_request", "refs/pull/1/merge", "101")
    repeat = _concurrency_for("pull_request", "refs/pull/1/merge", "102")
    other = _concurrency_for("pull_request", "refs/pull/2/merge", "103")
    assert first == repeat == ("Tests-refs/pull/1/merge", True)
    assert other == ("Tests-refs/pull/2/merge", True)
    assert first[0] != other[0]


@pytest.mark.parametrize("event", ["push", "workflow_dispatch"])
def test_non_pull_request_runs_have_unique_groups(event: str) -> None:
    """Three quick runs cannot replace each other's pending work."""
    pdf = _workflow()
    assert "concurrency" not in pdf
    assert "concurrency" not in pdf["jobs"]["pdf-integration"]
    runs = [_concurrency_for(event, "refs/heads/main", str(i)) for i in range(3)]
    assert runs == [(f"Tests-{i}", False) for i in range(3)]


def test_pull_request_activity_types_include_retargeting() -> None:
    events = _workflow().get("on", _workflow().get(True))
    assert "pull_request" not in events
    assert _gates()[True]["pull_request"] == {
        "types": ["opened", "synchronize", "reopened", "edited", "ready_for_review"],
    }
    assert events["push"]["branches"] == ["main"]
    assert "workflow_dispatch" in events


def test_trigger_contract_runs_in_pdf_job() -> None:
    commands = [
        step.get("run", "") for step in _workflow()["jobs"]["pdf-integration"]["steps"]
    ]
    assert (
        "uv run python -m pytest tests/workflows/test_pdf_integration_triggers.py"
        in commands
    )


def test_pr_pdf_checks_share_gates_before_selection() -> None:
    """Even a docs-only change must run both PDF suites on the guarded merge."""
    steps = _gates()["jobs"]["gates"]["steps"]
    merge = next(i for i, step in enumerate(steps) if step.get("id") == "local_merge")
    select = next(i for i, step in enumerate(steps) if step.get("id") == "select")
    pdf = next(
        step
        for step in steps[merge + 1 : select]
        if "test_pdf_integration_triggers.py" in step.get("run", "")
    )
    assert pdf["if"] == "github.event_name == 'pull_request'"
    assert not pdf.get("continue-on-error")
    assert pdf["run"].split() == [
        *"uv run python -m pytest -q -p no:cacheprovider --timeout=60".split(),
        "tests/workflows/test_pdf_integration_triggers.py",
        "tests/modules/reportgen/test_standard_report.py",
    ]


def test_only_passed_pdf_suites_are_excluded_from_selected_tests() -> None:
    steps = _gates()["jobs"]["gates"]["steps"]
    pdf = next(step for step in steps if step.get("id") == "pdf_checks")
    selected = next(step for step in steps if step.get("name") == "Run selected tests")
    paths = [p for p in pdf["run"].split() if p.startswith("tests/")]
    assert selected["env"]["PYTEST_ADDOPTS"] == (
        "${{ steps.pdf_checks.outcome == 'success' && '"
        + " ".join(f"--deselect={path}::" for path in paths)
        + "' || '' }}"
    )
