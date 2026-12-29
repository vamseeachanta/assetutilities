# ABOUTME: RunProjection builder (workspace-hub#3433): binds the five record types
# ABOUTME: (identity/artifact/inputs/output/metrics) under ONE run_id, strict-identity-bound,
# ABOUTME: with the HF data-plane vs source-repo authority-plane dataset layout constants.
"""Project a completed run into a publishable ``RunProjection``.

A :class:`RunProjection` binds the five on-branch record types under a SINGLE
identity and is the unit the promotion machine drives to Hugging Face + the
source-repo report.

Design invariants (from the approved+remediated #3433 plan):

- **Strict identity bind.** Identity is RE-DERIVED via :func:`identity.derive_run_identity`
  from the declared clean context; the input RECORDS' :func:`inputs.canonical_input_set_digest`
  MUST equal that identity's ``input_set_id`` (the records and the identity agree), every
  metric observation MUST carry the projection's ``run_id`` + ``algorithm_id``, and every
  output ``artifact_ref`` MUST resolve to a projected artifact. Envelope hashes are stored
  as EVIDENCE only and never participate in identity.
- **Object integrity at projection time.** Each artifact's ``content_digest`` is re-hashed
  against the supplied ``object_bytes`` via :func:`artifact.verify_integrity`, so a tampered
  byte is rejected before anything is staged for upload.
- **Two planes.** The HF **data plane** holds content-addressed runs/inputs/outputs/metrics/
  objects (objects at :func:`artifact.storage_locator_for` paths). The SOURCE-REPO **authority
  plane** holds the rolling report + the append-only ``publications.jsonl`` ledger. The
  Publication acceptance ledger lives in the SOURCE REPO, NOT the HF dataset.

Stdlib-only (composes :mod:`identity`, :mod:`artifact`, :mod:`inputs`,
:mod:`output_contract`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from assetutilities.workflow_api import artifact, identity, inputs, output_contract

# ---- dataset layout constants ---------------------------------------------
# HF DATA plane: content-addressed tables + the objects store.
HF_DATA_PLANE_TABLES = ("runs", "inputs", "outputs", "metrics", "objects")
# SOURCE-REPO AUTHORITY plane: the rolling report + the append-only publication ledger.
SOURCE_REPO_AUTHORITY_PLANE = ("report", "publications_ledger")

# The rolling report's stable path pattern (moving revision NOT allowed; see promotion).
REPORT_PATH_PATTERN = "reports/algorithms/{algorithm_id}/index.html"


# ---- dataset card (valid HF dataset card: YAML frontmatter + Markdown body) ---
# The run-ledger is aceengineer's own algorithm-run data (a content-addressed object
# store, NOT tabular parquet), so the license is the HF ``other`` identifier and NO
# ``configs:`` block is emitted (a fabricated one would make the datasets viewer error
# on a store that has no tabular tables).
DATASET_CARD_LICENSE = "other"
DATASET_CARD_TAGS = ("algorithm-runs", "reproducible", "digitalmodel")


def _yaml_dq(value: Any) -> str:
    """A double-quoted YAML scalar with the two structural chars escaped.

    Stdlib-only (this module imports no yaml); sufficient for the plain string values we
    emit (algorithm ids / repo ids), which never contain control characters.
    """
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def render_dataset_card(
    *,
    algorithm_id: Any,
    run_id: Any = None,
    algorithm_version_id: Any = None,
    terminal_status: str | None = None,
    repo_id: str | None = None,
    run_count: int | None = None,
    license: str = DATASET_CARD_LICENSE,
    tags: Iterable[str] = DATASET_CARD_TAGS,
) -> bytes:
    """Render a VALID Hugging Face dataset card for an algorithm-run ledger.

    Returns ``<YAML frontmatter>\\n<Markdown body>`` bytes. The frontmatter carries a
    valid ``license`` / ``pretty_name`` / ``tags`` (so the hub does not warn about missing
    metadata) and deliberately NO ``configs:`` block -- this is a content-addressed object
    store, not tabular parquet, so a fabricated configs block would make the datasets
    viewer error. The body documents the actual (workspace-hub#3433) contract.

    Parameterized (``algorithm_id`` / ``repo_id`` / ``run_count`` ...) so it is generic
    across repos and pilots, never hardcoded to one dataset.
    """
    pretty = f"{algorithm_id} algorithm-run ledger"
    front = [
        "---",
        f"license: {license}",
        f"pretty_name: {_yaml_dq(pretty)}",
        "tags:",
        *[f"- {t}" for t in tags],
        "---",
    ]

    repo_line = f"`{repo_id}`" if repo_id else "this Hugging Face dataset"
    count_note = (
        f" It currently holds {run_count} accepted run(s)."
        if run_count is not None
        else ""
    )
    version_line = (
        f"- **algorithm version:** `{algorithm_version_id}`\n"
        if algorithm_version_id
        else ""
    )
    latest_lines = ""
    if run_id:
        latest_lines = (
            f"- **latest run id:** `{run_id}`"
            + (f" (`{terminal_status}`)" if terminal_status else "")
            + "\n"
        )

    body = f"""# {pretty}

A repository-linked, content-addressed **algorithm-run ledger** for the `{algorithm_id}`
algorithm, produced by the workspace-hub#3433 publication pipeline. {repo_line} is the
**data plane**: it stores the immutable, reproducible artifacts of individual algorithm
runs.{count_note}

{version_line}{latest_lines}
## Layout

```
objects/<sha256[:2]>/<sha256>
```

Every run artifact is stored **content-addressed** at a path derived from the SHA-256
digest of its bytes. The path is a pure function of the content, so the objects are
immutable and their integrity is **re-verifiable by re-hashing**: download an object and
confirm its SHA-256 equals the digest in its path (and in the run record).

## Immutability & authority

- Each run is committed at an **immutable revision** (an exact 40-hex commit sha). A
  corrective re-publish is a *new* revision, never an overwrite of an earlier one.
- Eligibility is **not** read from Hugging Face visibility. Each accepted run is referenced
  by the source repository's rolling report and pinned in an append-only `publications.jsonl`
  ledger. **That ledger is the sole eligibility authority** -- an object visible here but
  absent from the ledger is not an accepted run.

## Consuming a run

```python
import hashlib
from huggingface_hub import hf_hub_download

digest = "<sha256-of-the-object>"                       # from the report / ledger
path = f"objects/{{digest[:2]}}/{{digest}}"
local = hf_hub_download(
    repo_id={_yaml_dq(repo_id) if repo_id else '"<owner>/<dataset>"'},
    filename=path,
    revision="<exact-40-hex-revision>",                 # pin the immutable revision
    repo_type="dataset",
)
with open(local, "rb") as fh:
    data = fh.read()
assert hashlib.sha256(data).hexdigest() == digest       # re-hash to verify integrity
```

Pin the exact `revision` and re-hash the bytes: a run is trustworthy only when its
content re-hashes to the digest by which you fetched it.
"""
    return (("\n".join(front) + "\n\n" + body)).encode("utf-8")


class ProjectionError(ValueError):
    """Raised when a run cannot be projected under a single strict identity."""


class _FrozenDict(dict):
    """Keep dict compatibility with canonicalization and input admission."""

    def __deepcopy__(self, memo):
        # Metric validation snapshots evidence again. Its nested records are
        # already immutable, so copying need not call the blocked __setitem__.
        return self

    def _readonly(self, *args, **kwargs):
        raise TypeError("projection records are read-only")

    __setitem__ = __delitem__ = __ior__ = _readonly
    clear = pop = popitem = setdefault = update = _readonly


def _snapshot(value: Any) -> Any:
    if isinstance(value, _FrozenDict):
        return value
    if isinstance(value, Mapping):
        return _FrozenDict((key, _snapshot(item)) for key, item in value.items())
    if isinstance(value, (tuple, list)):
        return tuple(_snapshot(item) for item in value)
    if isinstance(value, (bytearray, memoryview)):
        return bytes(value)
    return value


class RunProjection:
    """An immutable projection of one run's five records under a single identity."""

    __slots__ = (
        "run_id", "algorithm_id", "algorithm_version_id", "input_set_id",
        "terminal_status", "input_records", "artifacts", "outputs",
        "output_equality_digest", "metric_observations", "object_bytes",
        "evidence", "_card",
    )

    def __setattr__(self, name, value):
        if hasattr(self, name):
            raise AttributeError("projection is read-only")
        object.__setattr__(self, name, _snapshot(value))

    def __delattr__(self, name):
        raise AttributeError("projection is read-only")

    def __init__(
        self,
        *,
        run_id: Any,
        algorithm_id: Any,
        algorithm_version_id: Any,
        input_set_id: Any,
        terminal_status: str | None,
        input_records: Iterable[dict[str, Any]],
        artifacts: Iterable[dict[str, Any]],
        outputs: Any,
        output_equality_digest: dict[str, Any],
        metric_observations: Iterable[dict[str, Any]],
        object_bytes: Mapping[str, bytes],
        evidence: dict[str, Any] | None,
        card: bytes | None = None,
    ) -> None:
        self.run_id = run_id
        self.algorithm_id = algorithm_id
        self.algorithm_version_id = algorithm_version_id
        self.input_set_id = input_set_id
        self.terminal_status = terminal_status
        self.input_records = tuple(input_records)
        self.artifacts = tuple(artifacts)
        self.outputs = tuple(outputs)
        self.output_equality_digest = dict(output_equality_digest)
        self.metric_observations = tuple(metric_observations)
        if self.metric_observations and terminal_status != "succeeded":
            raise ProjectionError("only successful runs can publish metric observations")
        self.object_bytes = dict(object_bytes)
        self.evidence = dict(evidence or {})
        self._card = card

    # -- derived views -----------------------------------------------------
    def object_digests(self) -> tuple[str, ...]:
        """The content_digests of every projected artifact (content-addressed)."""
        return tuple(a["content_digest"] for a in self.artifacts)

    def storage_locators(self) -> dict[str, str]:
        """``{content_digest: objects/<..>/<digest>}`` for each artifact."""
        return {d: artifact.storage_locator_for(d) for d in self.object_digests()}

    def run_record(self) -> dict[str, Any]:
        """The stable, identity-bearing run row (written ONCE, never mutated)."""
        return {
            "run_id": self.run_id,
            "algorithm_id": self.algorithm_id,
            "algorithm_version_id": self.algorithm_version_id,
            "input_set_id": self.input_set_id,
            "terminal_status": self.terminal_status,
            "output_equality_digest": self.output_equality_digest.get("digest"),
            "object_digests": sorted(self.object_digests()),
        }

    def dataset_card(self, *, repo_id: str | None = None, run_count: int | None = None) -> bytes:
        """The dataset card bytes (a generated default unless a card was supplied).

        The generated default is a VALID Hugging Face dataset card -- YAML frontmatter
        (``license`` / ``pretty_name`` / ``tags``) plus a Markdown body that describes the
        content-addressed algorithm-run ledger contract -- so a live publish no longer
        emits the "empty or missing yaml metadata in repo card" warning. ``repo_id`` and
        ``run_count`` are optional context (the projection is a single run and does not
        itself know the destination repo id or the repo-wide run total); pass them from the
        publisher when known.
        """
        if self._card is not None:
            return self._card
        return render_dataset_card(
            algorithm_id=self.algorithm_id,
            run_id=self.run_id,
            algorithm_version_id=self.algorithm_version_id,
            terminal_status=self.terminal_status,
            repo_id=repo_id,
            run_count=run_count,
        )

    def report_path(self) -> str:
        return REPORT_PATH_PATTERN.format(algorithm_id=self.algorithm_id)

    def with_card(self, card: bytes) -> "RunProjection":
        """Return a copy carrying a replacement dataset card (used to test Gate C)."""
        return RunProjection(
            run_id=self.run_id, algorithm_id=self.algorithm_id,
            algorithm_version_id=self.algorithm_version_id, input_set_id=self.input_set_id,
            terminal_status=self.terminal_status, input_records=self.input_records,
            artifacts=self.artifacts, outputs=self.outputs,
            output_equality_digest=self.output_equality_digest,
            metric_observations=self.metric_observations, object_bytes=self.object_bytes,
            evidence=self.evidence, card=card,
        )


# ---------------------------------------------------------------------------
# builder (strict identity + object integrity)
# ---------------------------------------------------------------------------

_OMITTED: Any = object()


def _check_output_equality(outputs: tuple, supplied: dict) -> dict:
    """Verify curated records and return their recomputed raw or semantic digest.

    The supplied record must match exactly. Raw counts must be finite
    integral scalars, since e.g. True compares equal to a count of one.
    """
    # The digest filters out uncurated records. Publication retains every
    # record, so none may be filtered out by its label.
    for output in outputs:
        if not isinstance(output, dict) or not output_contract.is_curated_label(
            output.get("curated_label")
        ):
            raise ProjectionError("each output requires an allowed curated_label")
    if not isinstance(supplied, dict):
        raise ProjectionError("output equality must be a digest record")
    declaration = None
    algorithm = supplied.get("algorithm")
    if isinstance(algorithm, str) and algorithm.startswith("semantic:"):
        name, _, version = algorithm[len("semantic:"):].rpartition("@")
        declaration = {
            "canonicalizer_id": name,
            "canonicalizer_version": version,
            "raw_hash": supplied.get("raw_hash"),
            "semantic_hash": supplied.get("digest"),
            "explicit_approval": supplied.get("explicit_approval"),
        }
    try:
        if declaration is None:
            output_contract.assert_payload_conforms(
                {"fields": {"algorithm": "string", "version": "string",
                            "digest": "string", "input_digest_count": "integer"}},
                supplied,
            )
        expected = output_contract.output_equality_digest(
            outputs, semantic_canonicalizer=declaration
        )
    except output_contract.OutputContractError as exc:
        raise ProjectionError(f"invalid output equality: {exc}") from exc
    if supplied != expected:
        raise ProjectionError("output equality does not match projected outputs")
    return expected


def build_projection(
    *,
    identity_context: dict[str, Any],
    input_records: Iterable[dict[str, Any]],
    artifacts: Iterable[dict[str, Any]],
    outputs: Iterable[dict[str, Any]],
    output_equality_digest: dict[str, Any],
    metric_observations: Iterable[dict[str, Any]],
    object_bytes: Mapping[str, bytes],
    terminal_status: str,
    metric_store: Any = _OMITTED,
    evidence: dict[str, Any] = _OMITTED,
) -> RunProjection:
    """Build a projection for an identity-bearing terminal run.

    Input records must match the identity context. Artifacts must cover
    exactly the supplied object bytes. Every output must be curated, with
    references to those artifacts and a matching equality record. Observations
    require a store and must match this run and their registered definitions.
    Record iterables may be single-use. Evidence is optional metadata.
    """
    if not isinstance(terminal_status, str) or not identity.mints_identity(terminal_status):
        raise ProjectionError(
            f"terminal_status {terminal_status!r} is not identity-bearing "
            f"{sorted(identity.IDENTITY_BEARING_STATUSES)}"
        )

    if not isinstance(identity_context, dict):
        raise ProjectionError("identity_context must be a dictionary")
    if not isinstance(output_equality_digest, dict):
        raise ProjectionError("output_equality_digest must be a dictionary")
    if not isinstance(object_bytes, Mapping):
        raise ProjectionError("object_bytes must map artifact digests to bytes")
    if evidence is _OMITTED:
        evidence = {}
    elif not isinstance(evidence, dict):
        raise ProjectionError("evidence must be a dictionary")
    if metric_store is not _OMITTED and not callable(getattr(metric_store, "matches_observation", None)):
        raise ProjectionError("metric_store must provide matches_observation")

    try:
        ident = identity.derive_run_identity(**identity_context)
    except identity.IdentityError as exc:
        raise ProjectionError(f"identity derivation failed: {exc}") from exc

    algorithm_id = identity_context["algorithm_id"]

    # Validate and publish the same records, even for one-shot iterators.
    snapshots = {}
    for name, records in (
        ("input_records", input_records), ("artifacts", artifacts),
        ("outputs", outputs), ("metric_observations", metric_observations),
    ):
        if isinstance(records, (str, bytes, Mapping)):
            raise ProjectionError(f"{name} must be an iterable of records")
        try:
            snapshots[name] = tuple(map(_snapshot, records))
        except TypeError as exc:
            raise ProjectionError(f"{name} must be an iterable of records") from exc
        if not all(isinstance(record, dict) for record in snapshots[name]):
            raise ProjectionError(f"{name} entries must be dictionaries")
    input_records = snapshots["input_records"]
    artifacts = snapshots["artifacts"]
    outputs = snapshots["outputs"]
    metric_observations = snapshots["metric_observations"]
    object_bytes = _snapshot(object_bytes)
    output_equality_digest = _snapshot(output_equality_digest)

    # strict bind: the input RECORDS must reproduce the identity's input_set_id
    records_digest = inputs.canonical_input_set_digest(input_records)
    if records_digest != ident["input_set_id"]:
        raise ProjectionError(
            "input records do not match the declared identity input_set_id "
            f"(records={records_digest!r} identity={ident['input_set_id']!r}); "
            "identity binds the records, not the envelope"
        )

    # object integrity: re-hash every artifact against the supplied bytes
    digests = set()
    for art in artifacts:
        if not artifact._digest_ok(art.get("content_digest")):
            raise ProjectionError("artifact must contain a valid SHA-256 content_digest")
        digest = art["content_digest"]
        digests.add(digest)
        if digest not in object_bytes:
            raise ProjectionError(f"artifact {digest!r} has no bytes in object_bytes")
        try:
            artifact.verify_integrity(art, stored_bytes=object_bytes[digest])
        except artifact.ArtifactError as exc:
            raise ProjectionError(
                f"artifact {digest!r} bytes fail integrity at projection time: {exc}"
            ) from exc

    if object_bytes.keys() != digests:
        raise ProjectionError("object_bytes contains objects outside the projected artifacts")

    output_equality_digest = _check_output_equality(outputs, output_equality_digest)

    # every output artifact_ref must resolve to a projected artifact
    for out in outputs:
        for ref in out.get("artifact_refs", ()):
            ref_digest = ref["content_digest"] if isinstance(ref, dict) else ref
            if ref_digest not in digests:
                raise ProjectionError(
                    f"output role {out.get('role')!r} references artifact {ref_digest!r} "
                    "not present in the projection"
                )

    for obs in metric_observations:
        if obs.get("run_id") != ident["run_id"]:
            raise ProjectionError(
                f"metric observation run_id {obs.get('run_id')!r} != projection run_id "
                f"{ident['run_id']!r} (strict identity bind)"
            )
        if obs.get("algorithm_id") != algorithm_id:
            raise ProjectionError(
                f"metric observation algorithm_id {obs.get('algorithm_id')!r} != "
                f"{algorithm_id!r}"
            )
        if metric_store is _OMITTED or not metric_store.matches_observation(obs):
            raise ProjectionError("metric observation does not match a registered definition")

    return RunProjection(
        run_id=ident["run_id"],
        algorithm_id=algorithm_id,
        algorithm_version_id=ident["algorithm_version_id"],
        input_set_id=ident["input_set_id"],
        terminal_status=terminal_status,
        input_records=input_records,
        artifacts=artifacts,
        outputs=outputs,
        output_equality_digest=output_equality_digest,
        metric_observations=metric_observations,
        object_bytes=object_bytes,
        evidence=evidence,
    )
