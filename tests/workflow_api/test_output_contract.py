# ABOUTME: TDD tests for the curated-output + rolling-report contract
# ABOUTME: (workspace-hub#3431): curated taxonomy, digest_contribution, output_equality_digest,
# ABOUTME: failure disjointness/signature stability, surface eligibility, and the rolling report.
"""Curated output + rolling algorithm report contract tests (no engine dependency).

These pin the normative rules from the on-main
``docs/architecture/algorithm-run-dataset-contract.yaml`` ``records.output`` +
``identity.output_equality`` + ``failure_policy`` blocks:

- An Output record carries role, native_schema {id, version}, media_type,
  shape/row_count, per-field units, coordinate/sign convention (when applicable),
  validation_state, review_state, artifact_refs (referencing Artifacts by
  content_digest via :mod:`artifact`) and ``digest_contribution``.
- Curated-vs-excluded is a declared allowlist (primary_result / validation_evidence
  / selected_report / decision_support). Anything unlabeled defaults to EXCLUDED
  (fail-closed) -- never recorded / digested.
- ``digest_contribution`` DEFAULTS to ``included``; ``excluded`` is permitted ONLY
  via an explicitly declared + justified rule (fail-closed).
- ``output_equality_digest`` (default ``raw_bytes_sha256``) is a
  digest-of-sorted-digests, NOT raw byte concatenation. A semantic canonicalizer is
  allowed ONLY when the 5 fields are declared; undeclared normalization is
  presentation_only. Exact-rerun mismatch rejects without mutation (identity policy).
- Success vs failure requirement sets are provably disjoint: ``failure_signature``
  is the XOR discriminator. The signature strips volatile paths/timestamps/pids/hosts
  and normalizes stack frames by module qualname so the same fault hashes identically
  cross-machine. Failed runs are eligible only for run_health / diagnostics.
- The rolling report renders mandatory Inputs + Outputs, separates failed runs, pins
  every displayed run to an EXACT HF revision (a moving ref fails), draws eligibility
  from a SOURCE-REPO ledger (not HF visibility), and is HTML-safe.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from assetutilities.workflow_api import identity, output_contract, report


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _digest(tag: str) -> str:
    return hashlib.sha256(tag.encode()).hexdigest()


def _schema(**over) -> dict:
    base = {
        "id": "well-log-v",
        "version": "2.1.0",
        "fields": {"depth_m": "number", "name": "string"},
        "required": ["depth_m"],
    }
    base.update(over)
    return base


def _ref(tag: str) -> dict:
    return {"content_digest": _digest(tag)}


def _curated_output(*, label="primary_result", refs=("a",), digest_contribution=None,
                    exclusion_rule=None, **over) -> dict:
    kwargs = dict(
        role="result_table",
        native_schema=_schema(),
        media_type="application/json",
        curated_label=label,
        artifact_refs=[_ref(t) for t in refs],
        row_count=3,
        units={"depth_m": "m"},
    )
    if digest_contribution is not None:
        kwargs["digest_contribution"] = digest_contribution
    if exclusion_rule is not None:
        kwargs["exclusion_rule"] = exclusion_rule
    kwargs.update(over)
    return output_contract.make_output_record(**kwargs)


# ---------------------------------------------------------------------------
# 1. output record fields + native schema preserved
# ---------------------------------------------------------------------------

def test_output_record_fields_and_native_schema_preserved():
    rec = output_contract.make_output_record(
        role="result_table",
        native_schema=_schema(),
        media_type="application/json",
        curated_label="primary_result",
        artifact_refs=[_ref("a")],
        shape=[3, 2],
        row_count=3,
        units={"depth_m": "m"},
        convention={"axis": "z-down", "sign": "compression-positive"},
        validation_state="validated",
        review_state="reviewed",
    )
    for field in ("role", "native_schema", "media_type", "shape", "row_count",
                  "units", "convention", "validation_state", "review_state",
                  "artifact_refs", "digest_contribution", "curated_label"):
        assert field in rec
    # native_schema preserved verbatim (id + version at minimum)
    assert rec["native_schema"]["id"] == "well-log-v"
    assert rec["native_schema"]["version"] == "2.1.0"
    # artifact_refs reference artifacts by content_digest (do NOT redefine artifacts)
    assert rec["artifact_refs"][0]["content_digest"] == _digest("a")
    # residency + dataset_table match the on-main contract
    assert output_contract.DATASET_TABLE == "outputs"
    assert output_contract.RESIDENCY == "hf_object_and_normalized_record"


# ---------------------------------------------------------------------------
# 2. curated taxonomy allowlist; unlabeled defaults EXCLUDED (fail-closed)
# ---------------------------------------------------------------------------

def test_curated_taxonomy_allowlist_unlabeled_defaults_excluded():
    assert output_contract.CURATED_LABELS == frozenset(
        {"primary_result", "validation_evidence", "selected_report", "decision_support"}
    )
    for good in output_contract.CURATED_LABELS:
        assert output_contract.is_curated_label(good) is True
    # unlabeled / unknown -> excluded (never recorded)
    assert output_contract.is_curated_label(None) is False
    assert output_contract.is_curated_label("scratch_dump") is False

    # an unlabeled output cannot be recorded at all (fail-closed)
    with pytest.raises(output_contract.OutputContractError):
        _curated_output(label=None)
    with pytest.raises(output_contract.OutputContractError):
        _curated_output(label="scratch_dump")


# ---------------------------------------------------------------------------
# 3. digest_contribution defaults included; exclusion must be declared+justified
# ---------------------------------------------------------------------------

def test_digest_contribution_defaults_included_and_exclusion_must_be_declared():
    rec = _curated_output()
    assert rec["digest_contribution"] == "included"

    # silent / undeclared exclusion fails closed
    with pytest.raises(output_contract.OutputContractError):
        _curated_output(digest_contribution="excluded")
    with pytest.raises(output_contract.OutputContractError):
        _curated_output(digest_contribution="excluded", exclusion_rule={"rule_id": "r1"})

    # a declared + justified exclusion rule is permitted
    ex = _curated_output(
        digest_contribution="excluded",
        exclusion_rule={"rule_id": "constant-header",
                        "justification": "byte-identical constant banner, reproduced exactly"},
    )
    assert ex["digest_contribution"] == "excluded"
    assert ex["exclusion_rule"]["rule_id"] == "constant-header"


# ---------------------------------------------------------------------------
# 4. output_equality_digest = digest-of-sorted-digests (NOT concatenation)
# ---------------------------------------------------------------------------

def test_output_equality_digest_is_digest_of_sorted_artifact_digests():
    o1 = _curated_output(refs=("x", "y"))
    o2 = _curated_output(label="validation_evidence", refs=("z",))

    res = output_contract.output_equality_digest([o1, o2])
    assert res["algorithm"] == "raw_bytes_sha256"

    all_digs = sorted([_digest("x"), _digest("y"), _digest("z")])
    expected = hashlib.sha256(identity.canonicalize(all_digs).encode()).hexdigest()
    assert res["digest"] == expected

    # NOT raw byte concatenation (boundary-ambiguous)
    concat = hashlib.sha256("".join(all_digs).encode()).hexdigest()
    assert res["digest"] != concat

    # order independence (sorted): reversed input -> same digest
    res_rev = output_contract.output_equality_digest([o2, o1])
    assert res_rev["digest"] == res["digest"]

    # a declared-excluded output does NOT contribute to the digest
    o_excl = _curated_output(
        refs=("w",),
        digest_contribution="excluded",
        exclusion_rule={"rule_id": "r", "justification": "nondeterministic-but-approved presentation only"},
    )
    res_with_excl = output_contract.output_equality_digest([o1, o2, o_excl])
    assert res_with_excl["digest"] == res["digest"]


# ---------------------------------------------------------------------------
# 5. undeclared semantic canonicalizer fails closed (declared needs 5 fields)
# ---------------------------------------------------------------------------

def test_undeclared_semantic_canonicalizer_fails_closed():
    o1 = _curated_output(refs=("x",))
    assert output_contract.SEMANTIC_EXCEPTION_REQUIRED == (
        "canonicalizer_id", "canonicalizer_version", "raw_hash", "semantic_hash", "explicit_approval",
    )

    # partial declaration -> fail closed
    with pytest.raises(output_contract.OutputContractError):
        output_contract.output_equality_digest(
            [o1], semantic_canonicalizer={"canonicalizer_id": "sortcols", "canonicalizer_version": "1"},
        )

    # full declaration -> semantic algorithm, digest is the declared semantic_hash
    decl = {
        "canonicalizer_id": "sortcols",
        "canonicalizer_version": "1.0.0",
        "raw_hash": _digest("x"),
        "semantic_hash": _digest("sem"),
        "explicit_approval": "owner@ok",
    }
    res = output_contract.output_equality_digest([o1], semantic_canonicalizer=decl)
    assert res["digest"] == _digest("sem")
    assert res["algorithm"].startswith("semantic:")


# ---------------------------------------------------------------------------
# 6. exact-rerun output mismatch rejects without mutation
# ---------------------------------------------------------------------------

def test_exact_rerun_output_mismatch_rejects_without_mutation():
    run1 = output_contract.output_equality_digest([_curated_output(refs=("x",))])
    run2 = output_contract.output_equality_digest([_curated_output(refs=("DIFFERENT",))])
    assert run1["digest"] != run2["digest"]

    prior = {"run_id": "r-1", "output_equality_digest": run1["digest"]}
    snapshot = dict(prior)
    with pytest.raises(identity.OutputMismatchError):
        output_contract.assert_output_equality(run1["digest"], run2["digest"], prior_record=prior)
    # reject_without_mutation: prior record untouched
    assert prior == snapshot

    # equal digests accepted
    assert output_contract.assert_output_equality(run1["digest"], run1["digest"]) is True


# ---------------------------------------------------------------------------
# 7. success vs failure requirement sets are disjoint (failure_signature XOR)
# ---------------------------------------------------------------------------

def test_success_and_failure_requirements_disjoint():
    norm = output_contract.make_failure_normalization(
        failure_phase="solve",
        failure_code="singular_matrix",
        failure_signature="fsig-1:abc",
        curated_diagnostic_digests=[_digest("diag")],
        replay_evidence={"seed": 7, "inputs": "input_set_id:1"},
    )
    # reproducible_failure MUST carry a failure_signature
    output_contract.assert_status_requirements("reproducible_failure", norm)
    with pytest.raises(output_contract.OutputContractError):
        output_contract.assert_status_requirements(
            "reproducible_failure", {k: v for k, v in norm.items() if k != "failure_signature"}
        )

    # succeeded MUST NOT carry a failure_signature (XOR discriminator)
    output_contract.assert_status_requirements("succeeded", {"outputs": ["o1"]})
    with pytest.raises(output_contract.OutputContractError):
        output_contract.assert_status_requirements("succeeded", {"failure_signature": "fsig-1:abc"})


# ---------------------------------------------------------------------------
# 8. failure_signature stable cross-machine
# ---------------------------------------------------------------------------

def test_failure_signature_stable_cross_machine():
    machine_a = dict(
        phase="solve",
        code="ZeroDivisionError",
        frames=[
            {"file": "/home/alice/proj/.venv/lib/python3.11/site-packages/numpy/core/_methods.py",
             "func": "_mean", "lineno": 42},
            {"file": "/home/alice/proj/src/algo/run.py", "module": "algo.run", "func": "solve", "lineno": 88},
        ],
        detail="failed at 2026-07-11T14:58:01Z pid=12345 host=ace-linux-1 in /home/alice/proj/tmp/x",
    )
    machine_b = dict(
        phase="solve",
        code="ZeroDivisionError",
        frames=[
            {"file": "/opt/ci/build/.venv/lib/python3.11/site-packages/numpy/core/_methods.py",
             "func": "_mean", "lineno": 47},
            {"file": "/opt/ci/build/src/algo/run.py", "module": "algo.run", "func": "solve", "lineno": 91},
        ],
        detail="failed at 2026-07-12T09:03:55Z pid=999 host=ci-runner-7 in /opt/ci/build/tmp/y",
    )
    sig_a = output_contract.failure_signature(**machine_a)
    sig_b = output_contract.failure_signature(**machine_b)
    assert sig_a == sig_b  # same fault -> identical signature cross-machine

    # a genuinely different fault (different code) -> different signature
    other = dict(machine_a)
    other["code"] = "ValueError"
    assert output_contract.failure_signature(**other) != sig_a


# ---------------------------------------------------------------------------
# 9. failed run forbidden from metric/insight/decision surfaces
# ---------------------------------------------------------------------------

def test_failed_run_forbidden_from_metric_insight_decision_surfaces():
    assert output_contract.FAILURE_ELIGIBLE_SURFACES == frozenset({"run_health", "diagnostics"})
    assert output_contract.FAILURE_FORBIDDEN_SURFACES == frozenset(
        {"metric_observations", "insights", "decision_briefs"}
    )
    for surface in output_contract.FAILURE_ELIGIBLE_SURFACES:
        assert output_contract.assert_surface_allowed("reproducible_failure", surface) is True
    for surface in output_contract.FAILURE_FORBIDDEN_SURFACES:
        with pytest.raises(output_contract.OutputContractError):
            output_contract.assert_surface_allowed("reproducible_failure", surface)
    # a succeeded run may publish to any of those surfaces
    assert output_contract.assert_surface_allowed("succeeded", "decision_briefs") is True


# ---------------------------------------------------------------------------
# 10. report pins an EXACT HF revision (moving ref fails)
# ---------------------------------------------------------------------------

_EXACT_REV = "a" * 40


def _run(run_id="r-1", status="succeeded", rev=_EXACT_REV, **over):
    base = dict(
        run_id=run_id,
        status=status,
        hf_revision=rev,
        inputs=[{"name": "grid", "value": "512x512"}],
        outputs=[{"role": "result_table", "value": "ok"}],
    )
    base.update(over)
    return base


def _ledger(*run_ids):
    return [{"run_id": rid, "published": True} for rid in run_ids]


def test_report_pins_exact_revision_moving_ref_fails():
    assert report.is_exact_revision(_EXACT_REV) is True
    for moving in ("main", "HEAD", "refs/heads/main", "v1.0.0", "a" * 39):
        assert report.is_exact_revision(moving) is False

    runs = [_run(rev=_EXACT_REV)]
    ledger = _ledger("r-1")
    # finalized (pinned) with an exact revision succeeds and shows the revision
    html = report.render_report(algorithm="deep-solver", runs=runs, ledger=ledger, pinned=True)
    assert _EXACT_REV in html

    # a pinned report over a moving ref fails
    with pytest.raises(output_contract.OutputContractError):
        report.render_report(
            algorithm="deep-solver", runs=[_run(rev="main")], ledger=ledger, pinned=True
        )
    # a DRAFT (unpinned) report tolerates a not-yet-pinned revision
    draft = report.render_report(
        algorithm="deep-solver", runs=[_run(rev="main")], ledger=ledger, pinned=False
    )
    assert "DRAFT" in draft.upper()


# ---------------------------------------------------------------------------
# 11. report renders mandatory Inputs + Outputs and separates failed runs
# ---------------------------------------------------------------------------

def test_report_renders_mandatory_inputs_outputs_and_separates_failures():
    runs = [
        _run(run_id="r-ok", status="succeeded",
             optional={"convergence": "residual 1e-9 in 12 iters"}),
        _run(run_id="r-bad", status="reproducible_failure",
             outputs=[], inputs=[{"name": "grid", "value": "1024"}]),
    ]
    ledger = _ledger("r-ok", "r-bad")
    html = report.render_report(algorithm="deep-solver", runs=runs, ledger=ledger, pinned=True)

    # mandatory sections always present
    assert "Inputs" in html
    assert "Outputs" in html
    # only-applicable optional section rendered when provided...
    assert "convergence" in html
    # ...and absent when not provided (no empty optional scaffolding)
    assert "sensitivity" not in html
    # failed run is clearly separated + labelled
    assert "failed-run" in html
    assert "r-bad" in html and "r-ok" in html
    # the failed run id appears after the failed-runs boundary
    assert html.index("failed-run") < html.index("r-bad")


# ---------------------------------------------------------------------------
# 12. report eligibility from the SOURCE-REPO ledger, not HF visibility
# ---------------------------------------------------------------------------

def test_report_eligibility_from_source_repo_ledger_not_hf_visibility():
    runs = [
        _run(run_id="r-published", hf_visible=False),   # in ledger, HF says hidden
        _run(run_id="r-unpublished", hf_visible=True),  # NOT in ledger, HF says visible
    ]
    ledger = _ledger("r-published")  # source-repo publications.jsonl is the source of truth
    html = report.render_report(algorithm="deep-solver", runs=runs, ledger=ledger, pinned=True)
    assert "r-published" in html      # ledger wins over HF invisibility
    assert "r-unpublished" not in html  # HF visibility does NOT make it eligible


# ---------------------------------------------------------------------------
# 13. report rejects / escapes unsafe HTML
# ---------------------------------------------------------------------------

def test_report_rejects_unsafe_html():
    payload = "<script>alert('x')</script>"
    runs = [_run(run_id="r-xss", inputs=[{"name": "note", "value": payload}])]
    ledger = _ledger("r-xss")
    html = report.render_report(algorithm="deep-solver", runs=runs, ledger=ledger, pinned=True)
    assert payload not in html          # raw script must never survive
    assert "&lt;script&gt;" in html     # it is HTML-escaped instead


# ---------------------------------------------------------------------------
# 14. output violating its declared native schema is rejected
# ---------------------------------------------------------------------------

def test_output_violating_declared_native_schema_rejected():
    schema = _schema()
    # conforming payload passes
    assert output_contract.assert_payload_conforms(schema, {"depth_m": 1500.0, "name": "A-1"}) is True

    # missing required field
    with pytest.raises(output_contract.OutputContractError):
        output_contract.assert_payload_conforms(schema, {"name": "A-1"})
    # wrong type
    with pytest.raises(output_contract.OutputContractError):
        output_contract.assert_payload_conforms(schema, {"depth_m": "deep", "name": "A-1"})
    # undeclared extra field (fail-closed)
    with pytest.raises(output_contract.OutputContractError):
        output_contract.assert_payload_conforms(schema, {"depth_m": 1.0, "name": "A-1", "rogue": 9})


@pytest.mark.parametrize("flag", ["false", 1, False, None])
def test_publication_requires_an_explicit_acceptance(flag):
    ledger = [{"run_id": "r-1", "published": flag}]
    assert report.eligible_run_ids(ledger) == set()
    ledger[0]["state"] = "published"
    assert report.eligible_run_ids(ledger) == set()
    assert report.eligible_run_ids([{"run_id": "r-1", "state": "published"}]) == {"r-1"}
    assert not report.eligible_run_ids([dict(_ledger("r-1")[0], state="rejected")])


@pytest.mark.parametrize("change", ["algorithm", "run_algorithm", "revision", "newline", "duplicate"])
def test_pinned_run_must_match_the_accepted_publication(change):
    entry = dict(_ledger("r-1")[0], algorithm_id="alpha", hf_revision=_EXACT_REV)
    ledger = [entry]
    run = _run()
    if change == "algorithm":
        entry["algorithm_id"] = "beta"
    elif change == "run_algorithm":
        run["algorithm_id"] = "beta"
    elif change == "revision":
        run["hf_revision"] = "b" * 40
    elif change == "newline":
        run["hf_revision"] = entry["hf_revision"] = _EXACT_REV + "\n"
    else:
        ledger.append(dict(entry, hf_revision="b" * 40))
    with pytest.raises(output_contract.OutputContractError):
        report.render_report(algorithm="alpha", runs=[run], ledger=iter(ledger), pinned=True)


def test_rejected_attempt_does_not_hide_a_corrected_publication():
    ledger = [
        {"run_id": "r-1", "published": False, "revision": "c" * 40},
        dict(_ledger("r-1")[0], algorithm_id="alpha", hf_revision=_EXACT_REV),
    ]
    run = _run(status="reproducible_failure", optional={"diagnostics": "retry limit"})
    html = report.render_report(algorithm="alpha", runs=[run], ledger=iter(ledger), pinned=True)
    assert "retry limit" in html and "succeeded-run" not in html


@pytest.mark.parametrize("status", [None, "failed", "running", "unknown"])
def test_unknown_status_cannot_render_as_success(status):
    with pytest.raises(output_contract.OutputContractError):
        report.render_report(algorithm="alpha", runs=[_run(status=status)], ledger=_ledger("r-1"))


@pytest.mark.parametrize("surface", ["insights", "metric_observations", "decision_briefs", "other"])
def test_failure_cannot_supply_claims_through_optional_sections(surface):
    run = _run(status="reproducible_failure", optional={surface: "unsupported claim"})
    with pytest.raises(output_contract.OutputContractError):
        report.render_report(algorithm="alpha", runs=[run], ledger=_ledger("r-1"), pinned=True)


@pytest.mark.parametrize("surface", ["metric_observations", "insights", "decision_briefs"])
def test_free_text_cannot_stand_in_for_derived_evidence(surface):
    run = _run(optional={surface: "approve candidate"})
    ledger = [dict(_ledger("r-1")[0], terminal_status="succeeded", hf_revision=_EXACT_REV)]
    with pytest.raises(output_contract.OutputContractError, match="evidence"):
        report.render_report(algorithm="alpha", runs=[run], ledger=ledger, pinned=True)


# ---------------------------------------------------------------------------
# malformed run lists fail with the contract error, not AttributeError (#311)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_run", [None, "r-1", ["r-1"], 7])
def test_report_rejects_a_run_entry_that_is_not_a_dict(bad_run):
    with pytest.raises(output_contract.OutputContractError, match="must be a dict"):
        report.render_report(algorithm="alpha", runs=[bad_run], ledger=_ledger("r-1"))


@pytest.mark.parametrize("run_id", [None, "", "  ", 7, ["r-1"]])
def test_report_rejects_a_missing_or_non_string_run_id(run_id):
    with pytest.raises(output_contract.OutputContractError, match="run_id"):
        report.render_report(
            algorithm="alpha", runs=[_run(run_id=run_id)], ledger=_ledger("r-1")
        )


def test_report_rejects_a_duplicate_run_id():
    runs = [_run(), _run(inputs=[{"name": "grid", "value": "other"}])]
    with pytest.raises(output_contract.OutputContractError, match="duplicate run_id"):
        report.render_report(algorithm="alpha", runs=runs, ledger=_ledger("r-1"))


@pytest.mark.parametrize("status", ["succeeded", "reproducible_failure"])
@pytest.mark.parametrize("optional", ["diagnostics", ["diagnostics"], 3])
def test_report_rejects_optional_sections_that_are_not_a_dict(status, optional):
    run = _run(status=status, optional=optional)
    with pytest.raises(output_contract.OutputContractError, match="optional sections"):
        report.render_report(algorithm="alpha", runs=[run], ledger=_ledger("r-1"))
    # also when the run is not published, so bad input never passes silently
    with pytest.raises(output_contract.OutputContractError, match="optional sections"):
        report.render_report(algorithm="alpha", runs=[run], ledger=[])


@pytest.mark.parametrize("optional", [None, {}])
def test_report_accepts_absent_or_empty_optional_sections(optional):
    html = report.render_report(
        algorithm="alpha", runs=[_run(optional=optional)], ledger=_ledger("r-1")
    )
    assert "r-1" in html and "optional-" not in html


def test_rejected_disposition_is_never_eligible_even_if_marked_published():
    entry = dict(_ledger("r-1")[0], disposition="rejected")
    assert report.eligible_run_ids([entry]) == set()
    html = report.render_report(algorithm="alpha", runs=[_run()], ledger=[entry])
    assert "r-1" not in html


# ---------------------------------------------------------------------------
# after-merge read of #387: unusual inputs and the public release note
# ---------------------------------------------------------------------------

_NOTE = Path(__file__).resolve().parents[2] / "changelog.d" / "311-report-run-validation.md"


@pytest.mark.parametrize("run_id", [float("nan"), np.int64(1), np.int32(0), b"r-1", "\t\n"])
def test_report_rejects_unusual_run_ids(run_id):
    with pytest.raises(output_contract.OutputContractError, match="run_id"):
        report.render_report(
            algorithm="alpha", runs=[_run(run_id=run_id)], ledger=_ledger("r-1")
        )


def test_report_rejects_a_run_with_no_run_id_key():
    """``{}`` used to be skipped silently; it now fails (review of #387)."""
    with pytest.raises(output_contract.OutputContractError, match="run_id"):
        report.render_report(algorithm="alpha", runs=[{}], ledger=_ledger("r-1"))


def test_report_accepts_a_numpy_string_run_id():
    html = report.render_report(
        algorithm="alpha", runs=[_run(run_id=np.str_("r-1"))], ledger=_ledger("r-1")
    )
    assert html.count("<article") == 1


@pytest.mark.parametrize("optional", [[], "", 0, float("nan"), np.int64(0), ()])
def test_report_rejects_empty_or_falsy_non_dict_optional(optional):
    """``[]`` and ``""`` used to hit the early return and render (review of #387)."""
    with pytest.raises(output_contract.OutputContractError, match="optional sections"):
        report.render_report(
            algorithm="alpha", runs=[_run(optional=optional)], ledger=_ledger("r-1")
        )


def test_report_accepts_a_run_with_no_optional_key():
    run = _run()
    assert "optional" not in run
    html = report.render_report(algorithm="alpha", runs=[run], ledger=_ledger("r-1"))
    assert html.count("<article") == 1 and "optional-" not in html


_CHANGELOG = _NOTE.parents[1] / "CHANGELOG.md"

# The complete entry, word for word. Before #387, ``{}`` and a blank ``run_id``
# were silently skipped, ``optional=[]`` and ``optional=""`` rendered one
# article, a non-dict run raised ``AttributeError`` and a list ``run_id`` raised
# ``TypeError``; the behaviour tests above pin the new outcome of each. Every
# sentence is a claim (including which ``optional`` values stay valid), so the
# whole entry is compared rather than chosen sentences or terms.
_NOTE_ENTRY = (
    "- `workflow_api.report.render_report` now raises `OutputContractError` for non-dict runs, "
    "missing, blank, non-string or duplicate run IDs, and non-dict `optional` values other "
    "than `None`. An omitted `optional`, `None` and `{}` remain valid. Previously, some "
    "malformed runs were silently skipped or rendered, and others raised `AttributeError` or "
    "`TypeError`. Ledger records with `disposition=\"rejected\"` are never eligible "
    "(refs #311, #383)."
)


def _normalise(text: str) -> str:
    return " ".join(text.split())


def _check_release_note(note: Path, changelog: Path) -> None:
    """The fragment must equal the entry; once folded, CHANGELOG.md must contain it.

    ``scripts/release/changelog_fragments.py fold`` copies the fragment into
    CHANGELOG.md and deletes the file, so the entry is checked wherever it lives.
    """
    entry = _normalise(_NOTE_ENTRY)
    if note.is_file():
        assert _normalise(note.read_text(encoding="utf-8")) == entry
    else:
        assert entry in _normalise(changelog.read_text(encoding="utf-8"))


def test_release_note_matches_the_behaviour_change():
    """The real note, from its fragment or, after a release, CHANGELOG.md.

    Checking single terms let "no malformed runs were silently skipped" pass, and
    checking two chosen sentences let ``{}`` become ``[]`` in the third.
    """
    _check_release_note(_NOTE, _CHANGELOG)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # Round 2: a false history.
        (
            "Previously, some malformed runs were silently skipped or rendered, and others "
            "raised `AttributeError` or `TypeError`.",
            "Previously, no malformed runs were silently skipped. All raised `AttributeError` "
            "or rendered a run twice.",
        ),
        # Round 3: a false list of valid values (``optional=[]`` raises).
        ("`None` and `{}` remain valid", "`None` and `[]` remain valid"),
    ],
    ids=["false-history", "false-valid-values"],
)
def test_release_note_check_rejects_a_false_claim(tmp_path, old, new):
    """The second reader's counter-examples, built from the fixed entry, must fail."""
    assert old in _NOTE_ENTRY
    note = tmp_path / "changelog.d" / _NOTE.name
    note.parent.mkdir()
    note.write_text(_NOTE_ENTRY.replace(old, new) + "\n", encoding="utf-8")
    with pytest.raises(AssertionError):
        _check_release_note(note, tmp_path / "CHANGELOG.md")
    # The same false entry also fails once folded into a changelog.
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\n## [Unreleased]\n", encoding="utf-8")
    _load_fold()(changelog, note.parent, None, None, False)
    assert not note.exists()
    with pytest.raises(AssertionError):
        _check_release_note(note, changelog)


def test_release_note_check_reads_changelog_after_fold(tmp_path):
    """After ``fold`` deletes the fragment, the entry is found in CHANGELOG.md."""
    note = tmp_path / "changelog.d" / _NOTE.name
    note.parent.mkdir()
    note.write_text(_NOTE_ENTRY.replace("non-dict runs, ", "non-dict runs,\n  ") + "\n",
                    encoding="utf-8")
    _check_release_note(note, tmp_path / "CHANGELOG.md")
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\n## [Unreleased]\n\n- An older entry.\n", encoding="utf-8")
    _load_fold()(changelog, note.parent, None, None, False)
    assert not note.exists()
    _check_release_note(note, changelog)


def _load_fold():
    path = _NOTE.parents[1] / "scripts" / "release" / "changelog_fragments.py"
    spec = importlib.util.spec_from_file_location("_changelog_fragments", path)
    module = importlib.util.module_from_spec(spec)
    # The script defines a dataclass, which looks its module up in sys.modules.
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[spec.name]
    return module.fold


@pytest.mark.parametrize("bad", [None, "unknown", "g" * 64])
def test_invalid_digests_never_establish_equality(bad):
    with pytest.raises(identity.OutputMismatchError):
        output_contract.assert_output_equality(bad, bad)


def _load_output(load):
    return _curated_output(refs=(f"load_kN\n{load}\n",), media_type="text/csv")


def test_null_contribution_still_counts_the_load():
    for load, prefix in [(100, "b0b6724b"), (200, "4a3a7a55")]:
        record = dict(_load_output(load), digest_contribution=None)
        result = output_contract.output_equality_digest([record])
        assert result["input_digest_count"] == 1
        assert result["digest"].startswith(prefix)


@pytest.mark.parametrize("contribution", ["excluded", "typo"])
def test_digest_rejects_undeclared_exclusion(contribution):
    record = dict(_load_output(100), digest_contribution=contribution)
    with pytest.raises(output_contract.OutputContractError):
        output_contract.output_equality_digest([record])


def test_semantic_declaration_is_bound_to_current_load():
    declaration = {
        "canonicalizer_id": "sortcols",
        "canonicalizer_version": "1",
        "raw_hash": _digest("load_kN\n100\n"),
        "semantic_hash": _digest("load_kN\n100\n"),
        "explicit_approval": True,
    }
    with pytest.raises(output_contract.OutputContractError, match="raw_hash"):
        output_contract.output_equality_digest(
            [_load_output(200)], semantic_canonicalizer=declaration
        )
    declaration["raw_hash"] = declaration["semantic_hash"] = _digest("load_kN\n200\n")
    result = output_contract.output_equality_digest(
        iter([_load_output(200)]), semantic_canonicalizer=declaration
    )
    assert result["digest"].startswith("dd72f346")


def test_digest_requires_artifact_evidence():
    with pytest.raises(output_contract.OutputContractError, match="artifact_refs"):
        output_contract.output_equality_digest([dict(_load_output(100), artifact_refs=[])])


@pytest.mark.parametrize("depth", [float("nan"), float("inf"), -float("inf")])
def test_numeric_depth_must_be_finite(depth):
    with pytest.raises(output_contract.OutputContractError, match="depth_m"):
        output_contract.assert_payload_conforms(_schema(), {"depth_m": depth})


def test_failure_signature_preserves_stress_units():
    def signature(unit):
        return output_contract.failure_signature(
            phase="solve", code="overload", detail=f"stress = 2 {unit}"
        )

    assert signature("N/m2") != signature("N/mm2")


@pytest.mark.parametrize("digests", [[None], [_digest("log"), "bad"], _digest("log")])
def test_diagnostics_require_individual_digests(digests):
    record = dict(
        failure_phase="solve", failure_code="E1",
        failure_signature=output_contract.failure_signature(phase="solve", code="E1"),
        curated_diagnostic_digests=digests, replay_evidence="log",
    )
    with pytest.raises(output_contract.OutputContractError, match="diagnostic"):
        output_contract.make_failure_normalization(**record)
    with pytest.raises(output_contract.OutputContractError, match="diagnostic"):
        output_contract.assert_status_requirements("reproducible_failure", record)


_INVALID_NUMBERS = (
    True, np.bool_(False), np.ma.masked, None, np.nan, np.timedelta64(1, "ns"),
    np.datetime64("2026-01-01"), 1j,
)
_INVALID_TEXT = (*_INVALID_NUMBERS, np.int32(3))


@pytest.mark.parametrize("field", output_contract.FAILURE_NORMALIZATION_REQUIRED)
@pytest.mark.parametrize("stage", ["construct", "status"])
def test_failure_record_requires_valid_evidence_at_both_stages(field, stage):
    record = dict(
        failure_phase="solve", failure_code="overload", failure_signature="fsig-1:abc",
        curated_diagnostic_digests=[_digest("log")], replay_evidence="log",
    )
    invalid = (
        *_INVALID_TEXT, " \t\u202f", "", np.array([1, 2]),
        datetime(2026, 1, 1), timedelta(seconds=1), [], (), {}, [True],
        {"log": [None, " "]}, {"seed": 7, "log": np.nan},
    )
    for value in invalid:
        bad = {**record, field: value}
        with pytest.raises(output_contract.OutputContractError, match=field):
            if stage == "construct":
                output_contract.make_failure_normalization(**bad)
            else:
                output_contract.assert_status_requirements("reproducible_failure", bad)
    if stage == "status":
        with pytest.raises(output_contract.OutputContractError, match=field):
            output_contract.assert_status_requirements(
                "reproducible_failure", {k: v for k, v in record.items() if k != field}
            )


def test_success_must_omit_even_a_falsy_failure_signature():
    for value in (None, "", False, np.ma.masked, np.array([1, 2])):
        with pytest.raises(output_contract.OutputContractError, match="failure_signature"):
            output_contract.assert_status_requirements("succeeded", {"failure_signature": value})


def test_status_requires_terminal_text_and_a_record_dict():
    for value in (np.array("succeeded"), " ", *_INVALID_TEXT):
        with pytest.raises(output_contract.OutputContractError, match="status"):
            output_contract.assert_status_requirements(value, {})
        with pytest.raises(output_contract.OutputContractError, match="record"):
            output_contract.assert_status_requirements("succeeded", value)


@pytest.mark.parametrize("field", ["rule_id", "justification"])
def test_exclusion_requires_nonblank_text_at_construction_and_replay(field):
    for bad in (" ", "\t\n\u3000", "", *_INVALID_TEXT):
        rule = {"rule_id": "r", "justification": "presentation only"}
        rule[field] = bad
        changes = dict(digest_contribution="excluded", exclusion_rule=rule)
        with pytest.raises(output_contract.OutputContractError, match=field):
            _curated_output(**changes)
        with pytest.raises(output_contract.OutputContractError, match=field):
            output_contract.output_equality_digest([dict(_curated_output(), **changes)])


@pytest.mark.parametrize("kind", ["number", "integer"])
def test_numeric_fields_require_finite_scalars_and_accept_numpy_integers(kind):
    schema = _schema(fields={"depth_m": kind, "name": "string"})
    assert output_contract.assert_payload_conforms(schema, {"depth_m": np.int32(3)})
    with pytest.raises(output_contract.OutputContractError, match="missing required field"):
        output_contract.assert_payload_conforms(schema, {"name": "A"})
    for bad in (*_INVALID_NUMBERS, "3m", "2026-01-01", "12:00", np.float32("inf")):
        with pytest.raises(output_contract.OutputContractError, match="depth_m"):
            output_contract.assert_payload_conforms(schema, {"depth_m": bad})


@pytest.mark.parametrize("left,right", [
    ("stress = 2 N /m2", "stress = 2 N /mm2"),
    ("rate = 2 /s", "rate = 2 /min"),
    ("2 /s", "2 /min"),
    ("pressure = 2.5e-3 kN  /m²", "pressure = 2.5e-3 kN  /mm²"),
    ("D = 2 m² /s", "D = 2 m² /h"),
    ("rate = 2 N /m2/s", "rate = 2 N /mm2/s"),
    ("rate = 2 N /m2 /s", "rate = 2 N /m2 /h"),
    ("q = 2 kg m /s", "q = 2 kg m /h"),
    ("M = 2 kN·m /s", "M = 2 kN·m /h"),
    ("M = 2 kN⋅m /s", "M = 2 kN⋅m /h"),
    ("flux = 2 W/m² /K", "flux = 2 W/m² /C"),
    ("M = 2 N.m /s", "M = 2 N.m /h"),
    ("M = 2 kN*m /s", "M = 2 kN*m /h"),
    ("D = 2 m²\u202f/s", "D = 2 m²\u202f/h"),
    ("M = 2\u00a0kN * m /s", "M = 2\u00a0kN * m /h"),
    ("2\u00a0/s", "2\u00a0/h"),
    ("k = 2 W /m.K", "k = 2 W /mm.K"),
    ("h = 2 W /m2.K", "h = 2 W /mm2.K"),
    ("mu = 2 kg /m.s", "mu = 2 kg /m.h"),
    ("q = 2 m3 /s.m", "q = 2 m3 /h.m"),
    ("2 kg /m-s", "2 kg /m-h"),
    ("2 at /s", "2 at /h"),
    ("h [W /m2.K] = 2", "h [W /mm2.K] = 2"),
    ("stress [N /m2] = 2", "stress [N /mm2] = 2"),
    ("Q [m³ /s] = 2", "Q [m³ /h] = 2"),
    ("stress = 2, units = N /m2", "stress = 2, units = N /mm2"),
    ("flux [N /m2/s] = 2", "flux [N /mm2/s] = 2"),
    ("flux = 2 /m²/s", "flux = 2 /mm²/s"),
    ("units = N /m2/s", "units = N /mm2/s"),
    ("units = /m²/s", "units = /mm²/s"),
    ("h = 2 [W /m2.K]", "h = 2 [W /mm2.K]"),
    ("stress = 2 [N /m2]", "stress = 2 [N /mm2]"),
    ("M = 2 (N.m) /s", "M = 2 (N.m) /h"),
    ("P = 2 MPa(g) /s", "P = 2 MPa(g) /h"),
    ("Q = 2 m³(STP) /s", "Q = 2 m³(STP) /h"),
    ("rate = 2 (/s)", "rate = 2 (/h)"),
    ("q = 2 [W /(m².K)] /s", "q = 2 [W /(m².K)] /h"),
])
def test_failure_signature_keeps_spaced_denominators(left, right):
    args = dict(phase="solve", code="overload")
    assert output_contract.failure_signature(**args, detail=left) != (
        output_contract.failure_signature(**args, detail=right)
    )


@pytest.mark.parametrize("left, right", [
    ("code 2 at /scratch/u1/job.log", "code 2 at /scratch/u2/job.log"),
    ("h = 2 [W /m2.K] at /scratch/u1/job.log", "h = 2 [W /m2.K] at /scratch/u2/job.log"),
    ("cannot read file:///home/user-1/m.yml", "cannot read file:///home/user-2/m.yml"),
    ("stress = 2 N /m2 in file:///tmp/a and /opt/results/a",
     "stress = 2 N /m2 in file:///home/user/b and /var/log/b"),
])
def test_failure_signature_normalizes_paths(left, right):
    args = dict(phase="solve", code="overload")
    assert output_contract.failure_signature(**args, detail=left) == (
        output_contract.failure_signature(**args, detail=right)
    )


def test_failure_signature_keeps_the_dotted_unit_but_strips_the_log_path():
    args = dict(phase="solve", code="overload")
    recorded = output_contract.failure_signature(
        **args, detail="h = 2 W /m2.K at /scratch/u1/job.log"
    )
    moved = output_contract.failure_signature(
        **args, detail="h = 2 W /m2.K at /scratch/u2/job.log"
    )
    changed = output_contract.failure_signature(
        **args, detail="h = 2 W /mm2.K at /scratch/u2/job.log"
    )
    assert recorded == moved
    assert moved != changed


@pytest.mark.parametrize("quantity", ["time = 2 s", "rate = 2 N /m2 /s"])
def test_failure_signature_normalizes_paths_immediately_after_units(quantity):
    args = dict(phase="solve", code="overload")
    assert output_contract.failure_signature(**args, detail=f"{quantity} /tmp/a") == (
        output_contract.failure_signature(**args, detail=f"{quantity} /home/user/b")
    )


@pytest.mark.parametrize("detail", ["value = 2e-3 {}", "M = 2 N.m ({})"])
def test_failure_signature_strips_paths_outside_the_quantity(detail):
    args = dict(phase="solve", code="overload")
    assert output_contract.failure_signature(**args, detail=detail.format("/a/b")) == (
        output_contract.failure_signature(**args, detail=detail.format("/c/d"))
    )


@pytest.mark.parametrize("field", ["phase", "code", "detail", "frames"])
def test_failure_signature_rejects_invalid_inputs(field):
    for bad in (" \t", *_INVALID_TEXT):
        args = dict(phase="solve", code="overload", detail="stress = 2 N /m2")
        args[field] = bad
        with pytest.raises(output_contract.OutputContractError, match=field):
            output_contract.failure_signature(**args)


@pytest.mark.parametrize("field", ["module", "func", "file", "filename", "name"])
def test_failure_signature_refuses_invalid_frame_text(field):
    for bad in (" \t", *_INVALID_TEXT):
        frame = {"module": "solver", field: bad}
        with pytest.raises(output_contract.OutputContractError, match=field):
            output_contract.failure_signature(phase="solve", code="overload", frames=[frame])
