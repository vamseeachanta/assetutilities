# ABOUTME: Algorithm-specific metric definition + observation contract (workspace-hub#3432):
# ABOUTME: single-algorithm scope, whole-prefix ownership, immutable versioned definitions,
# ABOUTME: closed quality_state enum, fail-closed population, no cross-algorithm equivalence.
"""Algorithm-specific metric definitions and observations.

This module implements the on-main
``docs/architecture/algorithm-run-dataset-contract.yaml`` ``records.metric_definition``
+ ``records.metric_observation`` + ``metrics`` blocks and the approved+remediated
#3432 plan. It is stdlib-only plus :mod:`identity` (the canonical-serialization +
digest owner) and the shared numeric checks in
:mod:`assetutilities.calculations._checks`, and reuses :mod:`identity` terminal-status semantics, matching
:mod:`envelope`, :mod:`identity`, :mod:`artifact`, :mod:`output_contract`.

Design invariants (from the approved+remediated #3432 plan):

- **Scope is a single algorithm.** ``metrics.scope == single_algorithm`` and
  ``definition_owner_cardinality == 1``: a metric belongs to EXACTLY one algorithm.
  ``metric_id`` MUST be WHOLE-PREFIX-owned by its ``algorithm_id`` -- validated by a
  segment-boundary prefix match, NOT split-on-last-``/`` (a workflow_id may itself
  contain ``/``). The :class:`MetricDefinitionStore` enforces one owner per metric_id.
- **metric_definition_id binds the semantics and is immutable once published.** It is
  an :func:`identity.canonical_digest` over metric_id + algorithm_id +
  definition_version + the full definition body. Re-registering an existing
  (metric_id, definition_version) with ANY differing field FAILS CLOSED; a semantic
  change MUST mint a NEW ``definition_version``. The store is append-only.
- **directionality is ALWAYS present** (deliberate strengthening): explicit ``"none"``
  when a direction is not meaningful, never omission -- so "no direction" is
  machine-distinguishable from "unspecified".
- **quality_state is a closed 4-value enum** (valid | not_applicable | invalid |
  missing) keeping not-applicable, null and numeric-zero mutually DISTINCT and
  machine-validatable. ``unit_or_dimension == "NA"`` (a DEFINITION statement: no
  dimension concept) and ``quality_state == "not_applicable"`` (an OBSERVATION
  statement) share the "NA" token but are DISTINCT meanings in DISTINCT fields.
- **Independent versioning.** Definitions are versioned independently from
  observations; an observation snapshots the EXACT ``metric_definition_version`` /
  ``metric_definition_id`` it used, so a later definition version never mutates it.
- **Fail-closed population.** Only a terminal ``succeeded`` (validated, reproducible)
  run with observation ``quality_state == valid`` AND a matching algorithm owner AND a
  validating (registered) ``definition_version`` enters metric populations. Failed /
  non-reproducible runs are EXCLUDED from metrics AND insights AND decisions (not just
  metrics) while staying visible in run_health (see :mod:`output_contract`).
- **No cross-algorithm equivalence.** Relating/comparing two different algorithms'
  metrics is REJECTED -- an explicit Phase-1 non-goal; ``meaning`` is non-transferable.
"""

from __future__ import annotations

import numbers
import re
from copy import deepcopy
from decimal import Decimal
from typing import Any

from assetutilities.calculations._checks import (
    require_finite,
    require_non_negative,
)
from assetutilities.workflow_api import identity

# ---- on-main contract constants -------------------------------------------
SCOPE = "single_algorithm"
DEFINITION_OWNER_CARDINALITY = 1
CROSS_ALGORITHM_EQUIVALENCE = "forbidden_in_phase_1"
ELIGIBLE_RUN_STATUSES = ("succeeded_validated_reproducible",)

DEFINITION_DATASET_TABLE = "metric_definitions"
DEFINITION_OWNER = "source_repository"
OBSERVATION_DATASET_TABLE = "metric_observations"
OBSERVATION_OWNER = "dedicated_hf_dataset"

# The contract-required definition fields (verbatim from ``metrics.required_definition_fields``).
REQUIRED_DEFINITION_FIELDS = (
    "metric_id",
    "algorithm_id",
    "definition_version",
    "meaning",
    "unit_or_dimension",
    "derivation",
    "applicability",
    "quality_rule",
)

# The plan strengthens the record with label + data_type + an ALWAYS-present
# directionality; these are required by this module in addition to the contract set.
_EXTRA_REQUIRED_FIELDS = ("label", "data_type", "directionality")

# These fields also admit structured content in place of non-blank text.
_STRUCTURED_FIELDS = ("derivation", "applicability", "derivation_evidence")

# A quality_rule of the form "<low>..<high>" declares a closed interval that
# every numeric measurement must lie in, endpoints included (e.g. "0..1").
_INTERVAL_RULE = re.compile(r"(-?\d+(?:\.\d+)?)\.\.(-?\d+(?:\.\d+)?)")
_NONNEGATIVE_RULE = "rule:reject_if_nan_or_negative"

# The only run status that may populate metrics (validated + reproducible succeeded).
_SUCCEEDED = "succeeded"

# Closed 4-value quality_state enum. numeric-zero (valid) != not_applicable != missing.
QUALITY_STATES = frozenset({"valid", "not_applicable", "invalid", "missing"})

# Surfaces a failed run is excluded from (mirrors output_contract's forbidden set,
# named for the population layer): failed runs never reach these.
POPULATION_SURFACES = frozenset({"metrics", "insights", "decisions"})

# The metric_id segment separator used for whole-prefix ownership.
_SEGMENT_SEP = "/"


class MetricsError(ValueError):
    """Raised when a metric definition/observation violates the #3432 contract."""


# ---------------------------------------------------------------------------
# whole-prefix ownership
# ---------------------------------------------------------------------------

def is_owned_prefix(metric_id: Any, algorithm_id: Any) -> bool:
    """True iff ``metric_id`` is WHOLE-PREFIX-owned by ``algorithm_id``.

    The metric_id must equal the algorithm_id followed by ``/`` and a non-empty
    metric segment. This is a segment-boundary match (NOT ``str.startswith`` alone),
    so ``algorithm_id`` may itself contain ``/`` (a workflow_id) and a sibling like
    ``team/algo1x/...`` is NOT falsely owned by ``team/algo1``.
    """
    if not isinstance(metric_id, str) or not isinstance(algorithm_id, str):
        return False
    if not algorithm_id or not metric_id:
        return False
    prefix = algorithm_id + _SEGMENT_SEP
    return metric_id.startswith(prefix) and len(metric_id) > len(prefix)


# ---------------------------------------------------------------------------
# metric definition
# ---------------------------------------------------------------------------

def make_metric_definition(
    *,
    metric_id: Any = None,
    algorithm_id: Any = None,
    definition_version: Any = None,
    label: Any = None,
    meaning: Any = None,
    unit_or_dimension: Any = None,
    data_type: Any = None,
    derivation: Any = None,
    applicability: Any = None,
    directionality: Any = None,
    quality_rule: Any = None,
) -> dict:
    """Build + validate a :class:`dict` MetricDefinition, minting its
    ``metric_definition_id``.

    Fail-closed rules:

    - Every contract-required field (:data:`REQUIRED_DEFINITION_FIELDS`) plus the
      plan's strengthened fields (label, data_type, directionality) MUST be present
      and non-empty; ``directionality`` MUST be explicit (use ``"none"`` when a
      direction is not meaningful). Each field must be non-blank text, except
      ``derivation`` and ``applicability``, which also accept canonical dicts,
      lists and tuples with at least one non-blank text or finite numeric
      value. Null entries may accompany content. Booleans are refused.
    - Interval rules require two ordered decimal endpoints separated by
      ``..``, without spaces, brackets or exponents. Descriptive rules must
      not contain ``..`` or be enclosed in parentheses or square brackets
      (including mixed or reversed brackets), regardless of separator.
    - ``metric_id`` MUST be whole-prefix-owned by ``algorithm_id`` (single owner).
    - ``metric_definition_id`` is an :func:`identity.canonical_digest` binding
      metric_id + algorithm_id + definition_version + the full body; a changed field
      mints a different id (the basis for append-only immutability in the store).
    """
    body = {
        "metric_id": metric_id,
        "algorithm_id": algorithm_id,
        "definition_version": definition_version,
        "label": label,
        "meaning": meaning,
        "unit_or_dimension": unit_or_dimension,
        "data_type": data_type,
        "derivation": derivation,
        "applicability": applicability,
        "directionality": directionality,
        "quality_rule": quality_rule,
    }
    missing = [
        k
        for k in (*REQUIRED_DEFINITION_FIELDS, *_EXTRA_REQUIRED_FIELDS)
        if not _present(k, body[k])
    ]
    if missing:
        raise MetricsError(
            f"metric definition missing or empty required field(s): {sorted(missing)} "
            "(directionality is ALWAYS required -- use 'none' when not meaningful)"
        )
    interval = _INTERVAL_RULE.fullmatch(quality_rule)
    stripped = quality_rule.strip()
    if interval:
        if Decimal(interval.group(1)) > Decimal(interval.group(2)):
            raise MetricsError(f"quality_rule interval {quality_rule!r} is empty")
    elif ".." in quality_rule or (
        stripped.startswith(("[", "]", "("))
        and stripped.endswith(("]", "[", ")"))
    ):
        raise MetricsError(f"malformed quality_rule interval {quality_rule!r}")
    if not is_owned_prefix(metric_id, algorithm_id):
        raise MetricsError(
            f"metric_id {metric_id!r} is not whole-prefix-owned by algorithm_id "
            f"{algorithm_id!r}; a metric belongs to exactly one algorithm and its id "
            f"must be '{algorithm_id}{_SEGMENT_SEP}<metric-segment>'"
        )
    try:
        metric_definition_id = identity.canonical_digest("metric_definition_id", body)
    except identity.IdentityError as exc:
        raise MetricsError(f"metric definition has no canonical form: {exc}") from exc
    return {**body, "metric_definition_id": metric_definition_id}


def _present(field: str, value: Any) -> bool:
    """Count text and nested numbers as content, ignoring keys and nulls.

    Structured fields accept dicts, lists and tuples. The caller checks the
    entire record for finite numbers and canonical types through identity.
    """
    if isinstance(value, str):
        return bool(value.strip())
    if field not in _STRUCTURED_FIELDS or not isinstance(value, (dict, list, tuple)):
        return False

    found = False
    items = value.values() if isinstance(value, dict) else value
    for item in items:
        # Check every branch, including siblings after the first useful leaf.
        if isinstance(item, bool):
            raise MetricsError(f"{field} cannot contain booleans")
        if isinstance(item, (int, float, Decimal)) or _present(field, item):
            found = True
    return found


# ---------------------------------------------------------------------------
# append-only, immutable definition store (single owner per metric_id)
# ---------------------------------------------------------------------------

def _validate_definition(definition: dict) -> None:
    if not isinstance(definition, dict) or not definition.get("metric_definition_id"):
        raise MetricsError("definition must be built via make_metric_definition")
    body = definition.copy()
    claimed_id = body.pop("metric_definition_id")
    if body.keys() != set(REQUIRED_DEFINITION_FIELDS + _EXTRA_REQUIRED_FIELDS):
        raise MetricsError("unexpected or missing metric definition fields")
    if make_metric_definition(**body)["metric_definition_id"] != claimed_id:
        raise MetricsError("metric_definition_id does not match the definition")


class MetricDefinitionStore:
    """Append-only store of MetricDefinitions with immutable published versions.

    Enforces (fail-closed):

    - **One algorithm owner per metric_id** (``definition_owner_cardinality == 1``):
      registering a metric_id already owned by a different ``algorithm_id`` is rejected.
    - **Immutable (metric_id, definition_version)**: re-registering the SAME key with a
      differing body (a differing ``metric_definition_id``) is rejected; an identical
      re-register is idempotent. A semantic change MUST mint a NEW ``definition_version``
      (a distinct key), which is appended so history is retained.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[Any, Any], dict[str, Any]] = {}  # (metric_id, definition_version) -> definition dict
        self._owner: dict[Any, Any] = {}  # metric_id -> algorithm_id

    def register(self, definition: dict[str, Any]) -> dict:
        """Register ``definition`` (append-only). Returns the stored definition."""
        _validate_definition(definition)
        metric_id = definition["metric_id"]
        algorithm_id = definition["algorithm_id"]
        version = definition["definition_version"]
        did = definition["metric_definition_id"]

        owner = self._owner.get(metric_id)
        if owner is not None and owner != algorithm_id:
            raise MetricsError(
                f"metric_id {metric_id!r} is already owned by algorithm {owner!r}; "
                f"a second owner {algorithm_id!r} violates definition_owner_cardinality=1"
            )

        key = (metric_id, version)
        existing = self._by_key.get(key)
        if existing is not None:
            if existing["metric_definition_id"] != did:
                raise MetricsError(
                    f"metric definition ({metric_id!r}, version {version!r}) is already "
                    "published and immutable; a changed field must mint a NEW "
                    "definition_version, not overwrite the existing one"
                )
            return deepcopy(existing)  # idempotent re-register of the identical body

        stored = deepcopy(definition)
        self._by_key[key] = stored
        self._owner[metric_id] = algorithm_id
        return deepcopy(stored)

    def get(self, metric_id: Any, definition_version: Any) -> dict:
        """Return the stored definition for ``(metric_id, definition_version)``."""
        try:
            return deepcopy(self._by_key[(metric_id, definition_version)])
        except (KeyError, TypeError):
            raise MetricsError(
                f"no registered definition for ({metric_id!r}, {definition_version!r})"
            )

    def matches_observation(self, observation: dict[str, Any]) -> bool:
        """Require a complete observation dict for an exact registered version.

        Rebuild the observation with make_metric_observation so that value,
        uncertainty and evidence use the same domain at both admission points.
        """
        if not isinstance(observation, dict):
            return False
        definition = self.get_by_id(observation.get("metric_definition_id"))
        if definition is None:
            return False
        try:
            expected = make_metric_observation(
                definition=definition,
                run_id=observation["run_id"],
                value=observation["value"],
                quality_state=observation["quality_state"],
                derivation_evidence=observation["derivation_evidence"],
                uncertainty=observation["uncertainty"],
            )
        except (KeyError, TypeError, MetricsError, identity.IdentityError):
            return False
        return all(observation.get(key) == expected[key] for key in (
            "algorithm_id", "metric_definition_version", "metric_observation_id"
        ))

    def versions(self, metric_id: Any) -> tuple:
        """Return all registered ``definition_version`` values for ``metric_id``."""
        return tuple(v for (m, v) in self._by_key if m == metric_id)

    def is_registered(self, metric_definition_id: Any) -> bool:
        """True iff a definition with this exact ``metric_definition_id`` is stored."""
        return self.get_by_id(metric_definition_id) is not None

    def get_by_id(self, metric_definition_id: str) -> dict | None:
        """Return a snapshot of the exact published version, if registered."""
        for definition in self._by_key.values():
            if definition["metric_definition_id"] == metric_definition_id:
                return deepcopy(definition)
        return None


# ---------------------------------------------------------------------------
# metric observation
# ---------------------------------------------------------------------------

def _measurement(definition: dict, number: Any) -> Any:
    """Check a scalar or vector element against a validated metric definition.

    Accept canonical finite Decimal values and finite reals within float
    range, including NumPy scalars. Preserve Decimal and integer precision.
    Integer definitions require an integral type.
    """
    rule = definition["quality_rule"]
    try:
        if isinstance(number, Decimal):
            # The canonical validator rejects both quiet and signalling NaNs
            # without converting a finite Decimal to a binary float.
            identity.canonicalize(number)
            checked = number
        else:
            finite = require_finite("measurement", number)
            checked = int(number) if isinstance(number, numbers.Integral) else finite
        if definition["data_type"] == "integer" and not isinstance(checked, int):
            raise ValueError(f"measurement must be an integer, got {number!r}")
        interval = _INTERVAL_RULE.fullmatch(rule)
        if rule == _NONNEGATIVE_RULE and checked < 0:
            raise ValueError(f"measurement must be non-negative, got {number!r}")
        if interval:
            low, high = map(Decimal, interval.groups())
            # Match identity's shortest round-trip spelling for floats.
            exact = Decimal(str(checked)) if isinstance(checked, float) else checked
            if not low <= exact <= high:
                raise ValueError(f"measurement must be in [{low}, {high}], got {number!r}")
    except (ValueError, ArithmeticError) as exc:
        raise MetricsError(f"invalid measurement (quality_rule {rule!r}): {exc}") from exc
    return checked


def _validate_value(definition: dict, value: Any) -> Any:
    """Check a ``valid`` measurement against the definition; return its snapshot."""
    kind = definition["data_type"]
    if kind == "categorical":
        if not isinstance(value, str) or not value.strip():
            raise MetricsError("categorical value must be non-empty text")
        return value
    if kind == "boolean":
        if not isinstance(value, bool):
            raise MetricsError("boolean value must be True or False")
        return value
    if kind == "vector":
        if not isinstance(value, (list, tuple)) or not value:
            raise MetricsError("vector value must be a non-empty sequence")
        return [_measurement(definition, number) for number in value]
    if kind in ("scalar", "number", "integer"):
        return _measurement(definition, value)
    raise MetricsError(f"unsupported metric data_type: {kind!r}")


def _validate_evidence(evidence: Any) -> None:
    """Require text or a canonical dict/list/tuple with text or a finite number."""
    if not _present("derivation_evidence", evidence):
        raise MetricsError("observation requires non-empty derivation_evidence")
    try:
        identity.canonicalize(evidence)
    except identity.IdentityError as exc:
        raise MetricsError(f"derivation_evidence has no canonical form: {exc}") from exc


def make_metric_observation(
    *,
    definition: dict[str, Any],
    run_id: Any,
    value: Any,
    quality_state: Any,
    derivation_evidence: Any,
    uncertainty: Any = None,
) -> dict:
    """Build + validate a MetricObservation bound to ``run_id`` + the EXACT definition
    version, minting its ``metric_observation_id``.

    Snapshots ``metric_definition_id`` / ``metric_definition_version`` / ``algorithm_id``
    from ``definition`` so a later definition version never mutates this observation.

    Fail-closed rules:

    - ``quality_state`` MUST be in :data:`QUALITY_STATES`.
    - ``quality_state == valid`` REQUIRES a present ``value`` (so a real numeric ZERO
      stays DISTINCT from ``missing`` / ``not_applicable`` -- never collapses to null).
    - ``quality_state`` in {``not_applicable``, ``missing``} MUST NOT carry a value.
    - ``run_id`` must be non-blank text and ``derivation_evidence`` is required.

    Accepted input domain of a ``valid`` value, by the definition's ``data_type``:

    - ``number``/``scalar``: one finite real number (``int``, ``float``, finite
      ``Decimal``, NumPy integer or floating scalar); ``integer``: the same, but
      integral types only (``3.0`` is refused); ``vector``: a non-empty list or
      tuple of such numbers. NumPy scalars are stored as ``int``/``float``.
      Booleans, NaN, infinity, ``None``, complex values, NumPy durations and
      dates, masked entries and text (including numeric or date text) are refused.
    - ``quality_rule == "rule:reject_if_nan_or_negative"`` also refuses values
      below 0; ``quality_rule == "<low>..<high>"`` (e.g. ``"0..1"``) refuses values
      outside the closed interval [low, high], endpoints accepted. Other rule text
      is descriptive and adds no numeric check.
    - ``categorical``: non-blank text; ``boolean``: Python ``True``/``False`` only.
    - ``derivation_evidence``: non-blank text or a canonical dict, list or tuple
      containing non-blank text or a finite number. Null entries are allowed
      alongside content. Booleans and unit-bearing numeric text are refused.
    - ``uncertainty``: ``None`` or a ``stddev`` mapping with a finite non-negative
      real in float range and the definition's ``unit_or_dimension`` as its unit.
    """
    _validate_definition(definition)
    if not _present("run_id", run_id):
        raise MetricsError("observation requires a non-empty run_id")
    if not isinstance(quality_state, str) or quality_state not in QUALITY_STATES:
        raise MetricsError(
            f"quality_state {quality_state!r} is not in the closed enum "
            f"{sorted(QUALITY_STATES)}"
        )
    if quality_state == "valid" and value is None:
        raise MetricsError(
            "quality_state 'valid' requires a present value; a real numeric 0 is a "
            "value, but None is 'missing'/'not_applicable', which stays distinct"
        )
    if quality_state in ("not_applicable", "missing") and value is not None:
        raise MetricsError(
            f"quality_state {quality_state!r} MUST NOT carry a value "
            f"(got {value!r}); not-applicable/missing are the absence of a value"
        )
    if quality_state == "valid":
        value = _validate_value(definition, value)
    if uncertainty is not None:
        if not isinstance(uncertainty, dict) or uncertainty.get("kind") != "stddev":
            raise MetricsError("expected a standard deviation uncertainty")
        spread = uncertainty.get("value")
        try:
            require_non_negative("standard deviation", spread)
        except (ValueError, OverflowError) as exc:
            raise MetricsError(str(exc)) from exc
        spread = int(spread) if isinstance(spread, numbers.Integral) else float(spread)
        uncertainty = {**uncertainty, "value": spread}
        if uncertainty.get("unit") != definition["unit_or_dimension"]:
            raise MetricsError("standard deviation must use the metric unit")
    _validate_evidence(derivation_evidence)

    body = {
        "run_id": run_id,
        "metric_definition_id": definition["metric_definition_id"],
        "metric_definition_version": definition["definition_version"],
        "algorithm_id": definition["algorithm_id"],
        "value": deepcopy(value),
        "quality_state": quality_state,
        "uncertainty": deepcopy(uncertainty),
    }
    try:
        metric_observation_id = identity.canonical_digest("metric_observation_id", body)
    except identity.IdentityError as exc:
        raise MetricsError(f"metric observation has no canonical form: {exc}") from exc
    return {
        **body,
        "derivation_evidence": deepcopy(derivation_evidence),
        "metric_observation_id": metric_observation_id,
    }


# ---------------------------------------------------------------------------
# fail-closed population eligibility
# ---------------------------------------------------------------------------

def population_eligible(
    *,
    terminal_status: str | None,
    run_algorithm_id: Any,
    observation: dict[str, Any],
    store: Any,
) -> bool:
    """True iff ``observation`` may enter a metric population (fail-closed).

    ALL of the following must hold (any miss -> ``False``):

    1. ``terminal_status == 'succeeded'`` (validated + reproducible);
    2. ``observation.quality_state == 'valid'``;
    3. the run's algorithm matches the metric's owning algorithm
       (``run_algorithm_id == observation.algorithm_id``);
    4. the observation's ``metric_definition_id`` is a validating (registered) version
       in ``store``.
    """
    if terminal_status != _SUCCEEDED:
        return False
    if not isinstance(observation, dict):
        return False
    if observation.get("quality_state") != "valid":
        return False
    if run_algorithm_id != observation.get("algorithm_id"):
        return False
    return store is not None and store.matches_observation(observation)


def assert_population_admissible(terminal_status: str | None, surface: str) -> bool:
    """Reject a failed run entering a population surface (fail-closed).

    Failed / non-reproducible runs are EXCLUDED from metrics AND insights AND
    decisions (not just metrics) -- only a terminal ``succeeded`` run is admissible.
    ``surface`` MUST be one of :data:`POPULATION_SURFACES` (run_health is NOT a
    population surface -- failed runs stay visible there, handled by
    :mod:`output_contract`). Returns ``True`` when admissible.
    """
    if surface not in POPULATION_SURFACES:
        raise MetricsError(
            f"{surface!r} is not a population surface {sorted(POPULATION_SURFACES)}; "
            "run_health visibility of failed runs is owned by output_contract"
        )
    if terminal_status != _SUCCEEDED:
        raise MetricsError(
            f"a {terminal_status!r} run is excluded from the {surface!r} population "
            "(only validated+reproducible 'succeeded' runs enter metrics/insights/decisions)"
        )
    return True


# ---------------------------------------------------------------------------
# no cross-algorithm equivalence (Phase-1 non-goal)
# ---------------------------------------------------------------------------

def assert_no_cross_algorithm(definition_a: dict[str, Any], definition_b: dict[str, Any]) -> bool:
    """Reject relating/comparing two DIFFERENT algorithms' metrics (fail-closed).

    Cross-algorithm equivalence is ``forbidden_in_phase_1``: ``meaning`` is declared
    non-transferable, so two metrics from different ``algorithm_id`` values may never
    be related or compared. Two metrics of the SAME algorithm are not a
    cross-algorithm relation and are permitted. Returns ``True`` when same-algorithm.
    """
    if not isinstance(definition_a, dict) or not isinstance(definition_b, dict):
        raise MetricsError("both definitions must be dicts")
    algo_a = definition_a.get("algorithm_id")
    algo_b = definition_b.get("algorithm_id")
    if not algo_a or not algo_b:
        raise MetricsError("both definitions must carry an algorithm_id")
    if algo_a != algo_b:
        raise MetricsError(
            f"cross-algorithm equivalence is {CROSS_ALGORITHM_EQUIVALENCE}: cannot "
            f"relate metric of {algo_a!r} to metric of {algo_b!r} (meaning is "
            "non-transferable; Phase-1 non-goal)"
        )
    return True
