"""Synthetic, offline records. Expected values come from the example's two rows."""

import copy
import json

import pytest

from examples.algorithm_runs import insight_record_example as example


def test_comparison_is_reproducible_and_links_facts_to_pending_review():
    rows, accepted = example.fixtures()
    before = copy.deepcopy((rows, accepted))
    record = example.compare(*rows, accepted)
    assert before == (rows, accepted)
    assert json.loads(json.dumps(record, allow_nan=False)) == example.compare(
        *rows, accepted
    )
    assert record["evidence_kind"] == "synthetic_unpublished"
    assert record["facts"] == rows
    insight = record["insight"]
    assert insight["difference"] == {"value": 2, "unit": "m"}  # 2 m minus 0 m
    assert insight["algorithm_id"] == "alpha"
    assert insight["derivation_version"] == "candidate-minus-baseline/v1"
    assert insight["run_ids"] == ["baseline", "candidate"]
    assert insight["observation_ids"] == [
        row["observation"]["metric_observation_id"] for row in rows
    ]
    assert insight["revisions"] == ["a" * 40, "b" * 40]
    assert insight["assumptions"] and insight["quality"]
    brief = record["decision_brief"]
    assert brief["insight_id"] == insight["insight_id"]
    assert brief["review_state"] == "pending_human_review"
    assert brief["result"] == "no_decision"
    assert "recommendation" not in brief
    for key in (
        "question",
        "evidence_summary",
        "alternatives",
        "constraints",
        "reviewer_role",
        "timestamp",
        "decision_brief_id",
    ):
        assert brief[key]
    reversed_record = example.compare(*reversed(rows), accepted)
    assert reversed_record["insight"]["difference"]["value"] == -2
    assert reversed_record["insight"]["insight_id"] != insight["insight_id"]


@pytest.mark.parametrize(
    "field",
    [
        "algorithm_version",
        "schema_version",
        "environment_digest",
        "definition_version",
        "unit_or_dimension",
    ],
)
def test_version_or_unit_drift_is_explicit_and_never_pooled(field):
    rows, accepted = example.fixtures(**{field: "other"})
    report = example.compare(*rows, accepted)
    assert report["insight"]["incompatible_fields"] == [field]
    assert "difference" not in report["insight"]
    assert report["decision_brief"]["result"] == "no_decision"


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("run_id", ""),
        ("run_id", "unknown"),
        ("algorithm_id", "other"),
        ("hf_revision", "main"),
        ("hf_revision", "c" * 40),
        ("dataset", ""),
        ("report_commit", "HEAD"),
        ("report_path", "another/report.html"),
        ("environment_digest", " "),
        ("schema_version", None),
        ("terminal_status", "failed"),
        ("validated", 1),
        ("reproducible", False),
    ],
)
def test_bad_or_unbound_run_evidence_is_rejected(field, invalid):
    rows, accepted = example.fixtures()
    rows[1][field] = invalid
    with pytest.raises(ValueError):
        example.compare(*rows, accepted)


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("run_id", "baseline"),
        ("metric_observation_id", ""),
        ("metric_definition_id", "unknown"),
        ("metric_definition_version", "old"),
        ("quality_state", "invalid"),
        ("algorithm_id", "beta"),
        ("value", True),
        ("value", "2"),
        ("value", float("inf")),
        ("value", float("nan")),
        ("value", None),
        ("value", 99),
    ],
)
def test_invalid_or_altered_observation_is_rejected(field, invalid):
    rows, accepted = example.fixtures()
    rows[1]["observation"][field] = invalid
    with pytest.raises(ValueError):
        example.compare(*rows, accepted)


def test_replayed_evidence_cannot_supply_both_operands():
    rows, accepted = example.fixtures()
    with pytest.raises(ValueError):
        example.compare(rows[0], rows[0], accepted)
    rows[1]["observation"] = rows[0]["observation"]
    with pytest.raises(ValueError):
        example.compare(*rows, accepted)


def test_accepted_binding_is_required_in_addition_to_status():
    rows, _ = example.fixtures()
    with pytest.raises(ValueError):
        example.compare(*rows, {})


@pytest.mark.parametrize("change", ["terminal_status", "validated", "reproducible"])
def test_even_a_bound_failure_is_ineligible(change):
    rows, accepted = example.fixtures()
    rows[0][change] = "failed" if change == "terminal_status" else False
    accepted["baseline"] = example.binding(rows[0])
    with pytest.raises(ValueError):
        example.compare(*rows, accepted)


@pytest.mark.parametrize(
    "change",
    [
        "missing_id",
        "missing_definition",
        "forged_definition",
        "invalid_quality",
        "different_run",
        "missing_value",
    ],
)
def test_binding_alone_does_not_establish_a_valid_observation(change):
    rows, accepted = example.fixtures()
    row = rows[1]
    if change == "missing_id":
        row["observation"]["metric_observation_id"] = ""
    elif change == "missing_definition":
        row["definition"] = None
    elif change == "forged_definition":
        row["definition"]["meaning"] = "Changed without updating the definition ID"
    elif change == "invalid_quality":
        row["observation"]["quality_state"] = "missing"
    elif change == "different_run":
        row["observation"]["run_id"] = "baseline"
    else:
        row["observation"]["value"] = None
    accepted["candidate"] = example.binding(row)
    with pytest.raises(ValueError):
        example.compare(*rows, accepted)


def test_rendered_comparison_keeps_the_complete_machine_record_and_pending_review():
    import html

    rows, accepted = example.fixtures()
    record = example.compare(*rows, accepted)
    page = example.render_comparison(record, accepted)
    visible, evidence = page.split('<pre id="evidence">')
    assert "Synthetic" in visible and "unpublished" in visible
    assert "Measured facts" in visible and "Derived insight" in visible
    assert "0 m" in visible and "2 m" in visible
    assert "Difference" in visible and "pending_human_review" in visible
    assert "no_decision" in visible and 'href="#evidence"' in visible
    for row in rows:
        assert row["hf_revision"] in visible and row["run_id"] in visible
    assert json.loads(html.unescape(evidence.split("</pre>")[0])) == record


@pytest.mark.parametrize("change", ["decision", "review", "value", "revision", "missing_binding"])
def test_unverified_claims_cannot_be_rendered(change):
    rows, accepted = example.fixtures()
    record = example.compare(*rows, accepted)
    if change == "decision":
        record["decision_brief"]["recommendation"] = "accept"
    elif change == "review":
        record["decision_brief"]["review_state"] = "approved"
    elif change == "value":
        record["insight"]["difference"]["value"] = 100
    elif change == "revision":
        record["facts"][0]["hf_revision"] = "c" * 40
    else:
        accepted = {}
    with pytest.raises(ValueError):
        example.render_comparison(record, accepted)


def test_incompatible_comparison_escapes_values_and_omits_the_difference():
    rows, accepted = example.fixtures(unit_or_dimension="<script>test</script>")
    page = example.render_comparison(example.compare(*rows, accepted), accepted)
    assert "unit_or_dimension" in page and "Difference" not in page
    assert "<script>" not in page and "&lt;script&gt;" in page
