# ABOUTME: TDD tests for the algorithm-specific metric definition + observation
# ABOUTME: contract (workspace-hub#3432): single-algorithm scope, immutable versioned
# ABOUTME: definitions, closed quality_state enum, fail-closed population, no cross-algo equivalence.
"""Algorithm-specific metric definition + observation contract tests (no engine dependency).

These pin the normative rules from the on-main
``docs/architecture/algorithm-run-dataset-contract.yaml`` ``records.metric_definition``
+ ``records.metric_observation`` + ``metrics`` + ``failure_policy`` blocks and the
approved+remediated #3432 plan:

- A MetricDefinition carries metric_id, algorithm_id, definition_version, label,
  meaning, unit_or_dimension, data_type, derivation, applicability, directionality
  (ALWAYS present -- explicit ``"none"`` when not meaningful) and quality_rule.
- ``metric_id`` MUST be whole-prefix-owned by its ``algorithm_id`` (a workflow_id may
  itself contain ``/``); exactly ONE algorithm owns a metric_id.
- ``metric_definition_id`` is a digest binding metric_id + algorithm_id +
  definition_version + the body; immutable once published (a changed field on an
  existing (metric_id, definition_version) fails closed; new semantics -> new version).
- Definitions are versioned INDEPENDENTLY of observations; a historical observation
  retains the EXACT definition_version it used.
- ``quality_state`` is a closed 4-value enum (valid | not_applicable | invalid |
  missing) keeping not-applicable, null and numeric-zero mutually DISTINCT.
- Population is fail-closed: only terminal ``succeeded`` + ``valid`` + matching
  algorithm owner + a validating definition_version enters metrics; failed runs are
  excluded from metrics AND insights AND decisions.
- No cross-algorithm equivalence (Phase-1 non-goal): relating two algorithms' metrics
  is rejected.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest

from assetutilities.workflow_api import identity, metrics


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _def_kwargs(**over) -> dict:
    base = dict(
        metric_id="team/wave/algo1/rmse",
        algorithm_id="team/wave/algo1",
        definition_version="1.0.0",
        label="Root mean squared error",
        meaning="RMSE of predicted vs measured response for algo1.",
        unit_or_dimension="m",
        data_type="scalar",
        derivation="ref:derivations/rmse@1",
        applicability="rule:applies_when_response_present",
        directionality="lower_is_better",
        quality_rule="rule:reject_if_nan_or_negative",
    )
    base.update(over)
    return base


def _definition(**over) -> dict:
    return metrics.make_metric_definition(**_def_kwargs(**over))


def _observation(definition, **over) -> dict:
    kwargs = dict(
        run_id="run-" + "a" * 8,
        value=1.5,
        quality_state="valid",
        derivation_evidence="ref:evidence/run-aaaaaaaa/rmse",
        uncertainty=None,
    )
    kwargs.update(over)
    return metrics.make_metric_observation(definition=definition, **kwargs)


# ---------------------------------------------------------------------------
# 1. required fields + directionality always present
# ---------------------------------------------------------------------------

def test_metric_definition_carries_all_required_fields():
    d = _definition()
    for field in (
        "metric_id",
        "algorithm_id",
        "definition_version",
        "label",
        "meaning",
        "unit_or_dimension",
        "data_type",
        "derivation",
        "applicability",
        "directionality",
        "quality_rule",
    ):
        assert field in d and d[field] is not None
    # digest identity is present and deterministic.
    assert d["metric_definition_id"] == _definition()["metric_definition_id"]

    # Omitting ANY contract-required field fails closed.
    for field in metrics.REQUIRED_DEFINITION_FIELDS:
        bad = _def_kwargs()
        bad.pop(field)
        with pytest.raises(metrics.MetricsError):
            metrics.make_metric_definition(**bad)

    # directionality is ALWAYS required and must be explicit (never None/absent);
    # when not meaningful it is the explicit token "none", not omission.
    with pytest.raises(metrics.MetricsError):
        metrics.make_metric_definition(**_def_kwargs(directionality=None))
    none_dir = _definition(
        metric_id="team/wave/algo1/category", data_type="categorical",
        unit_or_dimension="NA", directionality="none",
    )
    assert none_dir["directionality"] == "none"


# ---------------------------------------------------------------------------
# 2. whole-prefix ownership (workflow_id may contain '/')
# ---------------------------------------------------------------------------

def test_metric_id_prefixed_by_algorithm_id_whole_prefix():
    # algorithm_id itself contains '/', and the metric_id extends it by a '/'-segment.
    ok = _definition(
        algorithm_id="team/wave/algo1", metric_id="team/wave/algo1/precision"
    )
    assert ok["algorithm_id"] == "team/wave/algo1"

    # Wrong prefix: shares a leading string but not on a segment boundary -> reject.
    with pytest.raises(metrics.MetricsError):
        metrics.make_metric_definition(
            **_def_kwargs(algorithm_id="team/wave/algo1",
                          metric_id="team/wave/algo1x/precision")
        )
    # Unrelated prefix -> reject.
    with pytest.raises(metrics.MetricsError):
        metrics.make_metric_definition(
            **_def_kwargs(algorithm_id="team/wave/algo1",
                          metric_id="other/algo/precision")
        )
    # metric_id equal to algorithm_id (no metric segment) -> reject.
    with pytest.raises(metrics.MetricsError):
        metrics.make_metric_definition(
            **_def_kwargs(algorithm_id="team/wave/algo1",
                          metric_id="team/wave/algo1")
        )


# ---------------------------------------------------------------------------
# 3. exactly one algorithm owner per metric_id
# ---------------------------------------------------------------------------

def test_single_algorithm_owner_per_metric_id():
    store = metrics.MetricDefinitionStore()
    # A parent algorithm and a child whose id extends the parent: the SAME
    # metric_id "team/wave/algo/sub/m" is a valid whole-prefix of both, but only
    # ONE may own it (definition_owner_cardinality == 1).
    d_child = metrics.make_metric_definition(
        **_def_kwargs(algorithm_id="team/wave/algo/sub",
                      metric_id="team/wave/algo/sub/m")
    )
    store.register(d_child)
    d_parent = metrics.make_metric_definition(
        **_def_kwargs(algorithm_id="team/wave/algo",
                      metric_id="team/wave/algo/sub/m")
    )
    with pytest.raises(metrics.MetricsError):
        store.register(d_parent)


# ---------------------------------------------------------------------------
# 4. immutability once published
# ---------------------------------------------------------------------------

def test_definition_version_is_immutable_once_published():
    store = metrics.MetricDefinitionStore()
    v1 = _definition()
    store.register(v1)
    # Idempotent re-register of the identical body is fine.
    again = store.register(_definition())
    assert again["metric_definition_id"] == v1["metric_definition_id"]

    # ANY changed field on the SAME (metric_id, definition_version) fails closed.
    changed = _definition(meaning="a materially different meaning")
    assert changed["metric_definition_id"] != v1["metric_definition_id"]
    with pytest.raises(metrics.MetricsError):
        store.register(changed)

    # A semantic change MUST mint a NEW definition_version -> accepted, appended.
    v2 = _definition(definition_version="2.0.0",
                     meaning="a materially different meaning")
    store.register(v2)
    assert set(store.versions("team/wave/algo1/rmse")) == {"1.0.0", "2.0.0"}


# ---------------------------------------------------------------------------
# 5. independent versioning: history retained
# ---------------------------------------------------------------------------

def test_definitions_versioned_independently_history_retained():
    store = metrics.MetricDefinitionStore()
    v1 = _definition(definition_version="1.0.0")
    store.register(v1)
    obs = _observation(v1)
    assert obs["metric_definition_version"] == "1.0.0"
    assert obs["metric_definition_id"] == v1["metric_definition_id"]

    # Publishing a new version does NOT mutate the past observation or lose v1.
    v2 = _definition(definition_version="2.0.0", unit_or_dimension="mm")
    store.register(v2)
    assert obs["metric_definition_version"] == "1.0.0"
    assert obs["metric_definition_id"] == v1["metric_definition_id"]
    assert store.get("team/wave/algo1/rmse", "1.0.0")["metric_definition_id"] == v1[
        "metric_definition_id"
    ]
    assert store.get("team/wave/algo1/rmse", "2.0.0")["unit_or_dimension"] == "mm"


# ---------------------------------------------------------------------------
# 6. observation binds run + exact definition_version
# ---------------------------------------------------------------------------

def test_observation_binds_run_and_definition_version():
    d = _definition()
    obs = _observation(d, run_id="run-12345678")
    assert obs["run_id"] == "run-12345678"
    assert obs["metric_definition_version"] == d["definition_version"]
    assert obs["metric_definition_id"] == d["metric_definition_id"]
    assert obs["algorithm_id"] == d["algorithm_id"]
    # observation identity binds the run + the exact definition version.
    assert obs["metric_observation_id"] == _observation(d, run_id="run-12345678")[
        "metric_observation_id"
    ]
    assert obs["metric_observation_id"] != _observation(d, run_id="run-99999999")[
        "metric_observation_id"
    ]


# ---------------------------------------------------------------------------
# 7. closed quality_state enum: NA vs null vs numeric-zero distinct
# ---------------------------------------------------------------------------

def test_quality_state_enum_distinguishes_na_null_zero():
    d = _definition()
    assert metrics.QUALITY_STATES == frozenset(
        {"valid", "not_applicable", "invalid", "missing"}
    )
    # A real measured ZERO is a VALID value, not "no value".
    zero = _observation(d, value=0, quality_state="valid")
    na = _observation(d, value=None, quality_state="not_applicable")
    missing = _observation(d, value=None, quality_state="missing")
    assert zero["value"] == 0 and zero["quality_state"] == "valid"
    assert na["quality_state"] == "not_applicable" and na["value"] is None
    assert missing["quality_state"] == "missing" and missing["value"] is None
    # All three states are mutually distinct.
    assert len({zero["quality_state"], na["quality_state"], missing["quality_state"]}) == 3

    # An out-of-enum quality_state fails closed.
    with pytest.raises(metrics.MetricsError):
        _observation(d, quality_state="bogus")
    # valid REQUIRES a present value (so numeric-zero != missing/NA cannot collapse).
    with pytest.raises(metrics.MetricsError):
        _observation(d, value=None, quality_state="valid")
    # not_applicable / missing MUST NOT smuggle a numeric value.
    with pytest.raises(metrics.MetricsError):
        _observation(d, value=0, quality_state="not_applicable")
    with pytest.raises(metrics.MetricsError):
        _observation(d, value=0, quality_state="missing")


# ---------------------------------------------------------------------------
# 8. only succeeded + valid + owner-matched + validating-version enter population
# ---------------------------------------------------------------------------

def test_only_succeeded_valid_owner_matched_enter_population():
    store = metrics.MetricDefinitionStore()
    d = _definition()
    store.register(d)
    obs = _observation(d)

    # All four conditions satisfied -> eligible.
    assert metrics.population_eligible(
        terminal_status="succeeded",
        run_algorithm_id=d["algorithm_id"],
        observation=obs,
        store=store,
    ) is True

    # (a) non-succeeded terminal status -> excluded.
    assert not metrics.population_eligible(
        terminal_status="reproducible_failure",
        run_algorithm_id=d["algorithm_id"], observation=obs, store=store,
    )
    # (b) non-valid quality_state -> excluded.
    assert not metrics.population_eligible(
        terminal_status="succeeded", run_algorithm_id=d["algorithm_id"],
        observation=_observation(d, value=None, quality_state="missing"), store=store,
    )
    # (c) run's algorithm owner mismatch -> excluded.
    assert not metrics.population_eligible(
        terminal_status="succeeded", run_algorithm_id="team/wave/other",
        observation=obs, store=store,
    )
    # (d) definition_version not registered / not validating -> excluded.
    unregistered = metrics.MetricDefinitionStore()
    assert not metrics.population_eligible(
        terminal_status="succeeded", run_algorithm_id=d["algorithm_id"],
        observation=obs, store=unregistered,
    )


# ---------------------------------------------------------------------------
# 9. failed run excluded from metrics AND insights AND decisions
# ---------------------------------------------------------------------------

def test_failed_run_excluded_from_metrics_insights_decisions():
    for surface in ("metrics", "insights", "decisions"):
        assert metrics.assert_population_admissible("succeeded", surface) is True
        with pytest.raises(metrics.MetricsError):
            metrics.assert_population_admissible("reproducible_failure", surface)
        with pytest.raises(metrics.MetricsError):
            metrics.assert_population_admissible("indeterminate_failure", surface)
    # run_health stays visible for failed runs (not a population surface here).
    with pytest.raises(metrics.MetricsError):
        metrics.assert_population_admissible("succeeded", "run_health")


# ---------------------------------------------------------------------------
# 10. no cross-algorithm equivalence (Phase-1 non-goal)
# ---------------------------------------------------------------------------

def test_no_cross_algorithm_equivalence_edge():
    a = _definition(algorithm_id="team/wave/algo1", metric_id="team/wave/algo1/rmse")
    b = _definition(algorithm_id="team/wave/algo2", metric_id="team/wave/algo2/rmse")
    with pytest.raises(metrics.MetricsError):
        metrics.assert_no_cross_algorithm(a, b)
    # Same algorithm -> not a cross-algorithm relation.
    a2 = _definition(algorithm_id="team/wave/algo1", metric_id="team/wave/algo1/mae")
    assert metrics.assert_no_cross_algorithm(a, a2) is True


# ---------------------------------------------------------------------------
# 11. fixtures cover every observation shape
# ---------------------------------------------------------------------------

def test_fixtures_cover_scalar_categorical_vector_uncertainty_na_invalid():
    scalar_def = _definition(metric_id="team/wave/algo1/rmse", data_type="scalar")
    cat_def = _definition(
        metric_id="team/wave/algo1/regime", data_type="categorical",
        unit_or_dimension="NA", directionality="none",
    )
    vec_def = _definition(
        metric_id="team/wave/algo1/spectrum", data_type="vector",
        unit_or_dimension="m", directionality="none",
    )

    scalar = _observation(scalar_def, value=2.0, quality_state="valid")
    categorical = _observation(cat_def, value="turbulent", quality_state="valid")
    vector = _observation(vec_def, value=[0.1, 0.2, 0.3], quality_state="valid")
    with_uncertainty = _observation(
        scalar_def, value=2.0, quality_state="valid",
        uncertainty={"kind": "stddev", "value": 0.05, "unit": "m"},
    )
    na = _observation(cat_def, value=None, quality_state="not_applicable")
    invalid = _observation(scalar_def, value=None, quality_state="invalid")

    assert scalar["value"] == 2.0
    assert categorical["value"] == "turbulent"
    assert vector["value"] == [0.1, 0.2, 0.3]
    assert with_uncertainty["uncertainty"]["value"] == 0.05
    assert na["quality_state"] == "not_applicable"
    assert invalid["quality_state"] == "invalid"

    # unit_or_dimension "NA" (a DEFINITION statement: no dimension) is a DISTINCT
    # concept from quality_state "not_applicable" (an OBSERVATION statement) even
    # though both spell "NA"; they live in different fields.
    assert cat_def["unit_or_dimension"] == "NA"
    assert na["quality_state"] == "not_applicable"
    assert "unit_or_dimension" not in na
    assert "quality_state" not in cat_def


@pytest.mark.parametrize("operation", ["register", "observe"])
def test_stale_definition_id_rejected(operation):
    definition = _definition()
    definition["unit_or_dimension"] = "mm"
    with pytest.raises(metrics.MetricsError):
        if operation == "register":
            metrics.MetricDefinitionStore().register(definition)
        else:
            _observation(definition, value=1500)


def test_published_definition_is_independent_of_callers():
    store = metrics.MetricDefinitionStore()
    definition = _definition(derivation={"steps": ["rmse"]})
    key = definition["metric_id"], definition["definition_version"]
    first = store.register(definition)
    again = store.register(definition)
    for exposed in (definition, first, again, store.get(*key)):
        exposed["unit_or_dimension"] = "mm"
        exposed["derivation"]["steps"].clear()
        assert store.get(*key) == _definition(derivation={"steps": ["rmse"]})


@pytest.fixture
def registered_observation():
    store = metrics.MetricDefinitionStore()
    definition = store.register(_definition())
    observation = _observation(definition)

    def eligible():
        return metrics.population_eligible(
            terminal_status="succeeded", run_algorithm_id=observation["algorithm_id"],
            observation=observation, store=store,
        )

    return observation, eligible


@pytest.mark.parametrize("key,value", [
    ("algorithm_id", "team/wave/algo2"), ("metric_definition_version", "2.0.0"),
    ("value", -1.5),
])
def test_recomputed_id_cannot_override_registered_definition(registered_observation, key, value):
    observation, eligible = registered_observation
    observation[key] = value
    body = {k: v for k, v in observation.items()
            if k not in ("metric_observation_id", "derivation_evidence")}
    observation["metric_observation_id"] = identity.canonical_digest("metric_observation_id", body)
    assert not eligible()


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), 2.5])
def test_population_rejects_changed_measurement(registered_observation, value):
    observation, eligible = registered_observation
    observation["value"] = value
    assert not eligible()


@pytest.mark.parametrize("field", [
    "run_id", "value", "uncertainty", "derivation_evidence", "metric_definition_version",
    "metric_observation_id",
])
def test_population_requires_complete_record(registered_observation, field):
    observation, eligible = registered_observation
    del observation[field]
    assert not eligible()


@pytest.mark.parametrize("value", [-1.5, False, "NaN", "", []])
def test_valid_rmse_requires_nonnegative_number(value):
    with pytest.raises(metrics.MetricsError):
        _observation(_definition(), value=value)
    assert _observation(_definition(quality_rule="finite"), value=-1.5)["value"] == -1.5


def test_observation_snapshots_vector_and_uncertainty():
    value = [0.1, 0.2, 0.3]
    uncertainty = {"kind": "stddev", "value": 0.05, "unit": "m"}
    observation = _observation(_definition(data_type="vector"), value=value, uncertainty=uncertainty)
    value[0] = 1.0
    uncertainty["value"] = 1.0
    assert observation["value"] == [0.1, 0.2, 0.3]
    assert observation["uncertainty"]["value"] == 0.05


@pytest.mark.parametrize("value,unit", [(-0.05, "m"), (False, "m"), (0.05, "s")])
def test_standard_deviation_requires_nonnegative_number_in_metric_unit(value, unit):
    with pytest.raises(metrics.MetricsError):
        _observation(_definition(), uncertainty={"kind": "stddev", "value": value, "unit": unit})


def test_structured_quality_state_is_a_metrics_error():
    with pytest.raises(metrics.MetricsError):
        _observation(_definition(), quality_state=[])


def test_structured_definition_version_is_a_metrics_error():
    with pytest.raises(metrics.MetricsError):
        metrics.MetricDefinitionStore().register(_definition(definition_version=[1, 0]))


# ---------------------------------------------------------------------------
# round 2: interval rules, evidence, empty definition fields, input domain
# ---------------------------------------------------------------------------

def _recovery_factor(**over):
    # The recovery-factor definition of tests/workflow_api/test_publication.py.
    fields = dict(
        metric_id="wed/gasfield/recovery_factor", algorithm_id="wed/gasfield",
        definition_version="1", label="Recovery factor", meaning="fraction recovered",
        unit_or_dimension="fraction", data_type="number", derivation="curated",
        applicability="all", directionality="higher_is_better", quality_rule="0..1",
    )
    fields.update(over)
    return metrics.make_metric_definition(**fields)


def _admitted(definition, value, evidence="log"):
    store = metrics.MetricDefinitionStore()
    store.register(definition)
    observation = _observation(definition, value=value, derivation_evidence=evidence)
    return metrics.population_eligible(
        terminal_status="succeeded", run_algorithm_id=definition["algorithm_id"],
        observation=observation, store=store,
    )


@pytest.mark.parametrize("value", [0, 0.0, 0.5, 1, 1.0, np.int32(1), np.float64(0.25)])
def test_interval_rule_admits_values_inside_and_on_endpoints(value):
    assert _admitted(_recovery_factor(), value)


@pytest.mark.parametrize("value", [-0.1, 1.5, 1.0000001, -1e-12])
def test_interval_rule_refuses_values_outside(value):
    with pytest.raises(metrics.MetricsError, match=r"\[0, 1\]"):
        _admitted(_recovery_factor(), value)


def test_interval_rule_checks_every_vector_element():
    definition = _recovery_factor(metric_id="wed/gasfield/rf_series", data_type="vector")
    assert _admitted(definition, [0, 0.5, 1])
    for value in ([1.5, 0.5], [0.5, -0.1, 0.5], [0.5, 1.5]):
        with pytest.raises(metrics.MetricsError):
            _admitted(definition, value)


def test_empty_interval_rule_is_refused():
    with pytest.raises(metrics.MetricsError, match="empty"):
        _recovery_factor(quality_rule="1..0")


@pytest.mark.parametrize("rule,endpoint,outside", [
    ("0..1", Decimal("1"), Decimal("1.00000000000000006")),
    ("0..1", Decimal("1"), Decimal("1.0000000000000000001")),
    ("rule:reject_if_nan_or_negative", Decimal("-0"), Decimal("-1E-400")),
    ("0.100000000000000001..1", Decimal("0.100000000000000001"), Decimal("0.1")),
    ("0..9007199254740992", np.uint64(2**53), np.uint64(2**53 + 1)),
], ids=["above-one", "above-one-tiny", "below-zero", "decimal-bound", "large-integer"])
def test_quality_rules_compare_exact_values(rule, endpoint, outside):
    definition = _recovery_factor(quality_rule=rule)
    assert _admitted(definition, endpoint)
    observation = _observation(definition, value=endpoint)
    observation["value"] = int(outside) if isinstance(outside, np.integer) else outside
    body = {k: v for k, v in observation.items()
            if k not in ("metric_observation_id", "derivation_evidence")}
    observation["metric_observation_id"] = identity.canonical_digest("metric_observation_id", body)
    store = metrics.MetricDefinitionStore()
    store.register(definition)
    assert not metrics.population_eligible(
        terminal_status="succeeded", run_algorithm_id=definition["algorithm_id"],
        observation=observation, store=store,
    )
    with pytest.raises(metrics.MetricsError, match="measurement"):
        _admitted(definition, outside)
    with pytest.raises(metrics.MetricsError, match="measurement"):
        _admitted(_recovery_factor(quality_rule=rule, data_type="vector"), [endpoint, outside])


@pytest.mark.parametrize("rule", [
    "1.0000000000000000001..1", "0..1 ", " 0..1", "0 .. 1", "1e-3..1", ".5..1", "[0, 1]",
    "[0,1)", "(0,1)", "[0,]", "[0,1[", "]0,1[", "]0,1]",
    "[0;1]", "]0;1[", "[0; 1)", "  [0 1]  ",
])
def test_invalid_interval_cannot_become_a_descriptive_rule(rule):
    with pytest.raises(metrics.MetricsError, match="quality_rule"):
        _recovery_factor(quality_rule=rule)


@pytest.mark.parametrize("field", ["value", "uncertainty"])
def test_numeric_fields_fail_closed_on_invalid_scalars(registered_observation, field):
    observation, eligible = registered_observation
    for bad in (
        True, np.bool_(True), np.ma.masked, None, np.float32("nan"), Decimal("sNaN"),
        np.timedelta64(1, "ns"), np.datetime64("NaT"), 1j, "1.0x", 10**400,
    ):
        value = bad if field == "value" else {"kind": "stddev", "value": bad, "unit": "m"}
        observation[field] = value
        assert not eligible()
        with pytest.raises(metrics.MetricsError):
            _observation(_definition(), **{field: value})


def test_run_id_must_be_nonblank_text():
    for invalid in (None, True, np.bool_(False), np.ma.masked, np.nan, np.timedelta64(1, "ns"),
                    np.datetime64("NaT"), 1j, "  "):
        with pytest.raises(metrics.MetricsError, match="run_id"):
            _observation(_definition(), run_id=invalid)


@pytest.mark.parametrize("evidence", [
    float("nan"), None, "", "  ", {}, [], 0, 1.5, True, {"from": float("nan")},
])
def test_missing_or_nonfinite_evidence_is_refused(evidence):
    with pytest.raises(metrics.MetricsError):
        _observation(_recovery_factor(), value=0.5, derivation_evidence=evidence)


def test_nonfinite_evidence_cannot_enter_population(registered_observation):
    observation, eligible = registered_observation
    observation["derivation_evidence"] = float("nan")
    assert not eligible()


@pytest.mark.parametrize("empty", [
    {"from": None}, {"x": None}, [None], [""], {"": ""}, [[]], [{}],
    {"from": [None, None]}, ({"steps": [None, " \u3000", {}]},), [False],
])
def test_empty_evidence_cannot_enter_population(registered_observation, empty):
    observation, eligible = registered_observation
    observation["derivation_evidence"] = empty
    assert not eligible()
    with pytest.raises(metrics.MetricsError, match="derivation_evidence"):
        _observation(_definition(), derivation_evidence=empty)


@pytest.mark.parametrize("field", ["derivation", "applicability", "derivation_evidence"])
@pytest.mark.parametrize("invalid", [
    [None], {"from": [None, "", {}, (" ",)]}, {"from": "primary", "other": [True]},
], ids=["null", "nested-empty", "boolean"])
def test_structured_fields_require_content_and_validate_every_leaf(field, invalid):
    def build(record):
        if field == "derivation_evidence":
            return _observation(_definition(), derivation_evidence=record)
        return _definition(**{field: record})

    for record in ({"commit": "abc", "note": None}, [None, {"offset": 0}], (Decimal("0"),)):
        assert build(record)[field] == record
    for bad in (
        np.bool_(False), np.ma.masked, float("nan"), Decimal("NaN"), np.timedelta64(1, "ns"),
        np.datetime64("2020-01-01"), 1j, "2 m",
    ):
        with pytest.raises(metrics.MetricsError):
            build({"from": "primary", "other": [bad]})
    with pytest.raises(metrics.MetricsError):
        build(invalid)


@pytest.mark.parametrize("field", ["unit_or_dimension", "quality_rule", "meaning", "label"])
@pytest.mark.parametrize("empty", [[], {}, (), " ", float("nan"), True, 0])
def test_empty_required_definition_field_is_refused(field, empty):
    with pytest.raises(metrics.MetricsError, match="missing or empty"):
        _recovery_factor(**{field: empty})


@pytest.mark.parametrize("field", ["derivation", "applicability"])
def test_structured_definition_fields_must_be_nonempty_and_finite(field):
    assert _recovery_factor(**{field: {"steps": ["sum"]}})[field] == {"steps": ["sum"]}
    for empty in ([], {}, " "):
        with pytest.raises(metrics.MetricsError):
            _recovery_factor(**{field: empty})
    with pytest.raises(metrics.MetricsError):
        _recovery_factor(**{field: {"steps": float("nan")}})


@pytest.mark.parametrize("value", [
    True, np.bool_(True), None, float("nan"), float("inf"), Decimal("NaN"), 1j,
    np.timedelta64(1, "s"), np.datetime64("2020-01-01"), np.ma.masked,
    "0.5", "2020-01-01", "12:00",
])
def test_numeric_measurement_input_domain(value):
    with pytest.raises(metrics.MetricsError):
        _observation(_recovery_factor(), value=value)


def test_numpy_integers_are_stored_as_python_numbers():
    observation = _observation(_recovery_factor(), value=np.int32(1))
    assert type(observation["value"]) is int and observation["value"] == 1
    assert _observation(_recovery_factor(), value=Decimal("0.5"))["value"] == Decimal("0.5")


def test_integer_and_boolean_data_types():
    count = _recovery_factor(metric_id="wed/gasfield/wells", data_type="integer",
                             quality_rule="valid when rows exist", unit_or_dimension="count")
    assert _observation(count, value=np.int32(3))["value"] == 3
    for value in (3.0, True, 2.5):
        with pytest.raises(metrics.MetricsError):
            _observation(count, value=value)
    flag = _recovery_factor(metric_id="wed/gasfield/flag", data_type="boolean",
                            quality_rule="any screening", unit_or_dimension="NA")
    assert _observation(flag, value=False)["value"] is False
    for value in (1, 0, np.bool_(True), "true"):
        with pytest.raises(metrics.MetricsError):
            _observation(flag, value=value)


def test_numpy_standard_deviation_is_stored_as_python_number():
    uncertainty = {"kind": "stddev", "value": np.float32(0.25), "unit": "m"}
    observation = _observation(_definition(), uncertainty=uncertainty)
    assert type(observation["uncertainty"]["value"]) is float
