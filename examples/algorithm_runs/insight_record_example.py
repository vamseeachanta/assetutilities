"""Offline example for #311. All bindings are synthetic and unpublished."""

from copy import deepcopy
from html import escape
import json
import math
import re

from assetutilities.workflow_api import identity, metrics


def binding(row):
    """Stand-in for a separately resolved, accepted fixture at an exact revision."""
    return identity.canonical_digest("fixture_binding", row)


def _row(
    run_id,
    value,
    revision,
    *,
    algorithm_version="v1",
    schema_version="v1",
    environment_digest="fixture-env",
    definition_version="v1",
    unit_or_dimension="m",
):
    definition = metrics.make_metric_definition(
        metric_id="alpha/extent",
        algorithm_id="alpha",
        label="Extent",
        definition_version=definition_version,
        unit_or_dimension=unit_or_dimension,
        meaning="Synthetic extent",
        data_type="scalar",
        directionality="none",
        derivation="fixture output",
        applicability="alpha fixture only",
        quality_rule="finite scalar",
    )
    observation = metrics.make_metric_observation(
        definition=definition,
        run_id=run_id,
        value=value,
        quality_state="valid",
        derivation_evidence=f"fixtures/{run_id}/extent",
    )
    return {
        "run_id": run_id,
        "algorithm_id": "alpha",
        "algorithm_version": algorithm_version,
        "schema_version": schema_version,
        "environment_digest": environment_digest,
        "dataset": "synthetic/alpha",
        "hf_revision": revision,
        "report_path": "reports/algorithms/alpha/index.html",
        "report_commit": "d" * 40,
        "terminal_status": "succeeded",
        "validated": True,
        "reproducible": True,
        "definition": definition,
        "observation": observation,
    }


def fixtures(**candidate_changes):
    """Authored inputs in docs/examples/algorithm-insight-records.md."""
    rows = [
        _row("baseline", 0, "a" * 40),
        _row("candidate", 2, "b" * 40, **candidate_changes),
    ]
    return rows, {row["run_id"]: binding(row) for row in rows}


def _check(row, accepted):
    for field in (
        "run_id",
        "algorithm_id",
        "algorithm_version",
        "schema_version",
        "environment_digest",
        "dataset",
        "report_path",
        "hf_revision",
        "report_commit",
    ):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError(f"missing {field}")
    for field in ("hf_revision", "report_commit"):
        if not re.fullmatch("[a-f0-9]{40}", row[field]):
            raise ValueError(f"unresolved {field}")
    if accepted.get(row["run_id"]) != binding(row):
        raise ValueError("missing or changed accepted fixture")
    if row.get("validated") is not True or row.get("reproducible") is not True:
        raise ValueError("validation and replay required")

    definition, observation = row.get("definition"), row.get("observation")
    if not isinstance(definition, dict) or not isinstance(observation, dict):
        raise ValueError("definition and observation required")
    body = {k: v for k, v in definition.items() if k != "metric_definition_id"}
    if definition.get("metric_definition_id") != identity.canonical_digest(
        "metric_definition_id", body
    ):
        raise ValueError("changed metric definition")
    store = metrics.MetricDefinitionStore()
    store.register(definition)
    if not metrics.population_eligible(
        terminal_status=row.get("terminal_status"),
        run_algorithm_id=row["algorithm_id"],
        observation=observation,
        store=store,
    ):
        raise ValueError("ineligible observation")
    value = observation.get("value")
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("expected a finite scalar")
    expected = metrics.make_metric_observation(
        definition=definition,
        run_id=row["run_id"],
        value=value,
        quality_state="valid",
        derivation_evidence=observation.get("derivation_evidence"),
    )
    if expected != observation:
        raise ValueError("observation does not match run and definition")


def compare(baseline, candidate, accepted):
    """Compare two distinct eligible fixtures. No publication or recommendation."""
    facts = deepcopy([baseline, candidate])
    baseline, candidate = facts
    for row in facts:
        _check(row, accepted)
    definitions = [row["definition"] for row in facts]
    metrics.assert_no_cross_algorithm(*definitions)
    first, second = definitions
    if first["metric_id"] != second["metric_id"]:
        raise ValueError("different metrics")
    runs = [row["run_id"] for row in facts]
    observations = [row["observation"]["metric_observation_id"] for row in facts]
    if len(set(runs)) != 2 or len(set(observations)) != 2:
        raise ValueError("duplicate evidence")

    changes = [
        key
        for key in ("algorithm_version", "schema_version", "environment_digest")
        if baseline[key] != candidate[key]
    ]
    changes.extend(
        key
        for key in ("definition_version", "unit_or_dimension")
        if first[key] != second[key]
    )
    if not changes and first["metric_definition_id"] != second["metric_definition_id"]:
        raise ValueError("conflicting definitions for one version")
    insight = {
        "algorithm_id": first["algorithm_id"],
        "metric_id": first["metric_id"],
        "run_ids": runs,
        "observation_ids": observations,
        "revisions": [row["hf_revision"] for row in facts],
        "evidence_bindings": [accepted[run_id] for run_id in runs],
        "derivation_version": "candidate-minus-baseline/v1",
        "assumptions": ["Comparable fixture inputs and identical metric semantics"],
        "quality": "Synthetic only. No inference of cause or statistical confidence.",
        "incompatible_fields": changes,
    }
    if not changes:
        delta = candidate["observation"]["value"] - baseline["observation"]["value"]
        if not math.isfinite(delta):
            raise ValueError("non-finite difference")
        insight["difference"] = {"value": delta, "unit": first["unit_or_dimension"]}
    insight["insight_id"] = identity.canonical_digest("insight_id", insight)
    brief = {
        "question": "Should the candidate replace the baseline?",
        "insight_id": insight["insight_id"],
        "evidence_summary": "Incompatible runs"
        if changes
        else "One synthetic difference",
        "alternatives": ["Retain baseline", "Investigate candidate"],
        "constraints": ["No verified public evidence", "Human review required"],
        "result": "no_decision",
        "review_state": "pending_human_review",
        "reviewer_role": "algorithm owner",
        "reviewer": None,
        "timestamp": "2026-01-01T00:00:00Z",
    }
    brief["decision_brief_id"] = identity.canonical_digest("decision_brief_id", brief)
    return {
        "evidence_kind": "synthetic_unpublished",
        "facts": facts,
        "insight": insight,
        "decision_brief": brief,
    }


def render_comparison(record, accepted):
    """Recompute the fixture claim before showing it with its machine evidence."""
    facts = record.get("facts")
    if not isinstance(facts, list) or len(facts) != 2:
        raise ValueError("two facts required")
    verified = compare(*facts, accepted)
    evidence = json.dumps(verified, sort_keys=True, allow_nan=False, indent=2)
    if json.dumps(record, sort_keys=True, allow_nan=False, indent=2) != evidence:
        raise ValueError("comparison or decision differs from its derivation")

    insight = verified["insight"]
    brief = verified["decision_brief"]
    items = "".join(
        f"<li>{escape(row['run_id'])} measured {row['observation']['value']} "
        f"{escape(row['definition']['unit_or_dimension'])} at "
        f"{escape(row['dataset'])}@{row['hf_revision']}</li>"
        for row in verified["facts"]
    )
    if "difference" in insight:
        delta = insight["difference"]
        result = f"Difference (candidate minus baseline) {delta['value']} {escape(delta['unit'])}"
    else:
        result = "No comparison. Changed fields include " + ", ".join(insight["incompatible_fields"])
    return (
        '<section class="comparison"><h2>Synthetic comparison (unpublished)</h2>'
        f"<h3>Measured facts</h3><ul>{items}</ul>"
        f"<h3>Derived insight</h3><p>{result}</p><p>{escape(insight['quality'])}</p>"
        f"<h3>Decision brief</h3><p>{escape(brief['question'])}</p>"
        f"<p>{brief['result']} ({brief['review_state']})</p>"
        '<a href="#evidence">Machine-readable evidence</a>'
        f'<pre id="evidence">{escape(evidence)}</pre></section>'
    )


if __name__ == "__main__":
    rows, accepted = fixtures()
    print(
        json.dumps(compare(*rows, accepted), indent=2, sort_keys=True, allow_nan=False)
    )
