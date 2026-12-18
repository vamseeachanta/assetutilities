# ABOUTME: Branch tests for the fail-closed checks of the workflow API contract modules.
# ABOUTME: Covers output contract, identity, inputs, metrics, artifact, runner and HF error mapping.
"""Every rejection here guards published evidence, so each branch is pinned."""

from __future__ import annotations

import hashlib
from decimal import Decimal

import pytest

from assetutilities.workflow_api import artifact, envelope, identity, inputs, metrics, runner
from assetutilities.workflow_api import output_contract as oc
from assetutilities.workflow_api.publication import egress, hf_port, ledger

DIGEST = hashlib.sha256(b"x").hexdigest()


class TestFailureSignature:
    def signature(self, path):
        return oc.failure_signature(
            phase="run", code="E1", frames=[{"file": path, "func": "f"}]
        )

    def test_third_party_frame_is_the_same_on_windows_and_posix(self):
        posix = self.signature("/home/u/.venv/lib/python3.12/site-packages/pkg/sub/mod.py")
        windows = self.signature(r"C:\work\.venv\Lib\site-packages\pkg\sub\mod.py")
        named = oc.failure_signature(
            phase="run", code="E1", frames=[{"module": "pkg.sub.mod", "name": "f"}]
        )
        assert posix == windows == named

    def test_project_frame_is_the_same_on_windows_and_posix(self):
        assert self.signature("/home/u/repo/mod.py") == self.signature(r"D:\repo\mod.py")

    def test_standard_library_frame_keeps_its_package(self):
        assert oc._module_from_file("/usr/lib/python3.12/json/decoder.py") == "json.decoder"

    def test_volatile_detail_is_ignored(self):
        def signature(detail):
            return oc.failure_signature(phase="run", code="E1", detail=detail)

        first = signature(r"2026-01-02T03:04:05Z pid=12 host=a C:\tmp\x failed")
        second = signature("2027-11-12 13:14:15 pid 99 host: b /var/tmp/y failed")
        assert first == second != signature("other failure")

    @pytest.mark.parametrize(
        ("frame", "message"), [("text", "must be a dict"), ({"func": "f"}, "'module' or 'file'")]
    )
    def test_bad_frames_are_rejected(self, frame, message):
        with pytest.raises(oc.OutputContractError, match=message):
            oc.failure_signature(phase="run", code="E1", frames=[frame])


class TestOutputRecord:
    def record(self, **changes):
        fields = {
            "role": "table",
            "native_schema": {"id": "s", "version": "1"},
            "media_type": "text/csv",
            "curated_label": sorted(oc.CURATED_LABELS)[0],
            "artifact_refs": [DIGEST],
        }
        return oc.make_output_record(**{**fields, **changes})

    def test_digest_strings_become_references(self):
        record = self.record()
        assert record["artifact_refs"] == [{"content_digest": DIGEST}]
        assert record["digest_contribution"] == oc.DIGEST_INCLUDED

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"role": ""}, "role"),
            ({"media_type": ""}, "media_type"),
            ({"native_schema": {"id": "s"}}, "'version'"),
            ({"artifact_refs": []}, "non-empty list"),
            ({"artifact_refs": [5]}, "got int"),
            ({"artifact_refs": ["abc"]}, "64-char"),
            ({"digest_contribution": "maybe"}, "'maybe'"),
            ({"digest_contribution": "excluded"}, "exclusion_rule dict"),
            (
                {"digest_contribution": "excluded", "exclusion_rule": {"justification": "j"}},
                "'rule_id'",
            ),
            (
                {"digest_contribution": "excluded", "exclusion_rule": {"rule_id": "r"}},
                "'justification'",
            ),
            ({"exclusion_rule": {"rule_id": "r", "justification": "j"}}, "only applies"),
        ],
    )
    def test_invalid_records_are_rejected(self, changes, message):
        with pytest.raises(oc.OutputContractError, match=message):
            self.record(**changes)

    def test_only_included_curated_outputs_reach_the_digest(self):
        excluded = self.record(
            digest_contribution="excluded",
            exclusion_rule={"rule_id": "r", "justification": "j"},
        )
        digest = oc.output_equality_digest([self.record(), excluded, {"curated_label": "x"}])
        assert digest["input_digest_count"] == 1
        with pytest.raises(oc.OutputContractError, match="must be a dict"):
            oc.output_equality_digest(["text"])
        with pytest.raises(oc.OutputContractError, match="declaration must be a dict"):
            oc.output_equality_digest([], semantic_canonicalizer="text")


class TestPayloadTypes:
    @pytest.mark.parametrize(
        ("spec", "good", "bad"),
        [
            ("null", None, 0),
            ("boolean", True, 1),
            ("integer", 1, True),
            ("number", 1.5, True),
            ("string", "a", 1),
            ("array", [1], {"a": 1}),
            ("object", {"a": 1}, [1]),
        ],
    )
    def test_each_type(self, spec, good, bad):
        schema = {"fields": {"v": spec}}
        assert oc.assert_payload_conforms(schema, {"v": good}) is True
        with pytest.raises(oc.OutputContractError, match="violates declared type"):
            oc.assert_payload_conforms(schema, {"v": bad})

    @pytest.mark.parametrize(
        ("schema", "payload", "message"),
        [
            ("text", {}, "native_schema must be a dict"),
            ({}, {}, "'fields' mapping"),
            ({"fields": {}}, "text", "payload must be a dict"),
            ({"fields": {"a": "any"}, "required": ["a"]}, {}, "missing required field 'a'"),
            ({"fields": {}}, {"b": 1}, "undeclared field"),
            ({"fields": {"a": "colour"}}, {"a": 1}, "unknown native_schema field type"),
        ],
    )
    def test_bad_schema_or_payload(self, schema, payload, message):
        with pytest.raises(oc.OutputContractError, match=message):
            oc.assert_payload_conforms(schema, payload)


class TestRunStatus:
    def normalization(self, **changes):
        fields = {
            "failure_phase": "run",
            "failure_code": "E1",
            "failure_signature": "fsig-1:0",
            "curated_diagnostic_digests": [DIGEST],
            "replay_evidence": "log",
        }
        return {**fields, **changes}

    def test_complete_failure_record_is_accepted(self):
        record = oc.make_failure_normalization(**self.normalization())
        assert oc.assert_status_requirements("reproducible_failure", record) is True

    def test_incomplete_failure_records_are_rejected(self):
        incomplete = self.normalization(replay_evidence=None)
        with pytest.raises(oc.OutputContractError, match="replay_evidence"):
            oc.make_failure_normalization(**incomplete)
        with pytest.raises(oc.OutputContractError, match="replay_evidence"):
            oc.assert_status_requirements("reproducible_failure", incomplete)

    @pytest.mark.parametrize(
        ("status", "record"),
        [("succeeded", "text"), ("running", {}), ("reproducible_failure", {})],
    )
    def test_bad_status_or_record(self, status, record):
        with pytest.raises(oc.OutputContractError):
            oc.assert_status_requirements(status, record)

    def test_unknown_surface_and_status_fail_closed(self):
        with pytest.raises(oc.OutputContractError, match="unknown surface"):
            oc.assert_surface_allowed("reproducible_failure", "billboard")
        with pytest.raises(oc.OutputContractError, match="non-terminal status"):
            oc.assert_surface_allowed("running", "run_health")


class TestIdentity:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (Decimal("1E3"), "1000"),
            (1e3, "1000"),
            (Decimal("0.0"), "0"),
            (-0.0, "0"),
            (0.1, "0.1"),
            ((1, None, True), "[1,null,true]"),
        ],
    )
    def test_canonical_values(self, value, expected):
        assert identity.canonicalize(value) == expected

    @pytest.mark.parametrize(
        "value", [float("nan"), float("inf"), Decimal("NaN"), {1: "a"}, {"a"}, "12 mm"]
    )
    def test_values_without_a_canonical_form_are_rejected(self, value):
        with pytest.raises(identity.IdentityError):
            identity.canonicalize(value)

    def test_identity_type_and_components_are_checked(self):
        with pytest.raises(identity.IdentityError, match="identity_type"):
            identity.canonical_digest("", {})
        with pytest.raises(identity.IdentityError, match="must be a dict"):
            identity.input_record_id("text")
        with pytest.raises(identity.IdentityError, match="missing required"):
            identity.input_record_id({})

    def test_input_set_accepts_mappings_and_ignores_order(self):
        pairs = [("a", "1"), ("b", "2")]
        mappings = [{"role": role, "input_record_id": rid} for role, rid in reversed(pairs)]
        assert identity.input_set_id(pairs) == identity.input_set_id(mappings)
        with pytest.raises(identity.IdentityError, match="explicit"):
            identity.input_set_id([(None, "1")])

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"seed": None}, "implicit_seed"),
            ({"execution_parameters": None}, "implicit_execution_default"),
            ({"execution_parameters": []}, "must be a dict"),
            ({"input_set_id": None}, "requires algorithm_version_id"),
        ],
    )
    def test_run_id_needs_explicit_parts(self, changes, message):
        parts = {
            "algorithm_version_id": "a",
            "input_set_id": "i",
            "execution_parameters": {},
            "seed": 0,
        }
        assert len(identity.run_id(**parts)) == 64
        with pytest.raises(identity.IdentityError, match=message):
            identity.run_id(**{**parts, **changes})

    def test_run_id_rejects_run_scoped_parameters(self):
        with pytest.raises(identity.IdentityError, match="forbids run-scoped"):
            identity.run_id(
                algorithm_version_id="a",
                input_set_id="i",
                execution_parameters={sorted(identity.RUN_ID_FORBIDDEN)[0]: 1},
                seed=0,
            )

    def test_statuses(self):
        assert identity.is_terminal_status("succeeded")
        assert not identity.is_terminal_status("indeterminate_failure")
        assert identity.run_identity_for_status("indeterminate_failure", "r") is None
        with pytest.raises(identity.IdentityError, match="unknown run status"):
            identity.run_identity_for_status("running", "r")


class TestInputs:
    @pytest.mark.parametrize(
        ("value", "leaks"),
        [
            ("file:///a", True),
            ("/a", True),
            ("~/a", True),
            ("C:/a", True),
            ("\\\\share\\a", True),
            ("https://example.org/a", False),
            ("a/b", False),
            ("", False),
            (5, False),
        ],
    )
    def test_local_path_detection(self, value, leaks):
        assert inputs._is_abs_local_path(value) is leaks

    def test_paths_nested_in_lists_are_found(self):
        record = inputs.make_input(
            kind="parameter_set", role="r", schema_version="1", canonical_repr={"a": ["C:/x"]}
        )
        assert inputs.admission_reason(record) == "path_leaking"

    def test_bare_locator_strings(self):
        assert inputs._locator_uri({"uri": "u"}) == inputs._locator_uri("u") == "u"
        assert inputs._locator_versioned("hf://ds/wells@sha256:1")
        assert not inputs._locator_versioned("hf://ds/wells")
        assert not inputs._locator_versioned(None)

    def test_unhashed_record(self):
        record = inputs.make_input(kind="parameter_set", role="r", schema_version="1")
        assert inputs.admission_reason(record) == "unhashed"
        with pytest.raises(inputs.AdmissionError, match="unhashed"):
            inputs.admit(record)

    def test_only_parameter_sets_count_towards_the_overlap(self):
        records = [{"kind": "api", "canonical_repr": {"n": 1}}]
        assert inputs.check_no_parameter_double_count(records, {"n": 1}) is True


class TestMetrics:
    def definition(self, algorithm="team/algo", **changes):
        fields = {
            "metric_id": f"{algorithm}/peak",
            "algorithm_id": algorithm,
            "definition_version": "1",
            "label": "Peak",
            "meaning": "largest value",
            "unit_or_dimension": "kN",
            "data_type": "number",
            "derivation": "max",
            "applicability": "all",
            "directionality": "none",
            "quality_rule": "finite",
        }
        return metrics.make_metric_definition(**{**fields, **changes})

    def test_prefix_needs_text_on_both_sides(self):
        assert not metrics.is_owned_prefix(None, "a")
        assert not metrics.is_owned_prefix("a/b", "")
        assert not metrics.is_owned_prefix("a/", "a")

    def test_store_rejects_hand_made_and_unknown_definitions(self):
        store = metrics.MetricDefinitionStore()
        for definition in ("text", {"metric_id": "a/b"}):
            with pytest.raises(metrics.MetricsError):
                store.register(definition)
        with pytest.raises(metrics.MetricsError, match="no registered definition"):
            store.get("a/b", "1")

    def test_observation_needs_definition_and_run(self):
        valid = {"value": 1, "quality_state": "valid", "derivation_evidence": "log"}
        with pytest.raises(metrics.MetricsError, match="make_metric_definition"):
            metrics.make_metric_observation(definition={}, run_id="r", **valid)
        with pytest.raises(metrics.MetricsError, match="run_id"):
            metrics.make_metric_observation(definition=self.definition(), run_id="", **valid)

    def test_population_excludes_unregistered_or_foreign_observations(self):
        definition = self.definition()
        store = metrics.MetricDefinitionStore()
        observation = metrics.make_metric_observation(
            definition=definition,
            run_id="r",
            value=0,
            quality_state="valid",
            derivation_evidence="log",
        )

        def eligible(algorithm="team/algo", observed=observation):
            return metrics.population_eligible(
                terminal_status="succeeded",
                run_algorithm_id=algorithm,
                observation=observed,
                store=store,
            )

        assert not eligible()
        store.register(definition)
        assert eligible()
        assert not eligible(algorithm="other")
        assert not eligible(observed="text")

    def test_cross_algorithm_inputs_are_checked(self):
        with pytest.raises(metrics.MetricsError, match="must be dicts"):
            metrics.assert_no_cross_algorithm("a", {})
        with pytest.raises(metrics.MetricsError, match="carry an algorithm_id"):
            metrics.assert_no_cross_algorithm({}, {})


class TestArtifact:
    def test_bytes_are_required(self):
        with pytest.raises(artifact.ArtifactError, match="raw bytes, got str"):
            artifact.physical_byte_digest("text")

    @pytest.mark.parametrize("locator", ["", None, "~/x", "a/../b", "\\\\s\\x"])
    def test_unsafe_locators(self, locator):
        with pytest.raises(artifact.StorageLocatorError):
            artifact.validate_storage_locator(locator, DIGEST)

    @pytest.mark.parametrize("changes", [{"size_bytes": True}, {"size_bytes": -1}, {"media_type": ""}])
    def test_invalid_records(self, changes):
        fields = {
            "content_digest": DIGEST,
            "size_bytes": 1,
            "media_type": "text/plain",
            "native_format": "txt",
        }
        with pytest.raises(artifact.ArtifactError):
            artifact.make_artifact(**{**fields, **changes})

    def test_exactly_one_object_is_verified(self):
        with pytest.raises(artifact.ArtifactError, match="exactly one"):
            artifact.verify_integrity({})

    @pytest.mark.parametrize(
        ("evidence", "reason"),
        [
            ("text", "unstructured_license_evidence"),
            ({}, "redistribution_not_public"),
            ({"redistribution": "public"}, "ambiguous_license"),
            ({"redistribution": "public", "license": "MIT", "ref": "/home/x"}, "path_leak"),
        ],
    )
    def test_license_evidence(self, evidence, reason):
        assert artifact._license_permits_public(evidence) == (False, reason)


class TestRunner:
    def test_registry_lookup_by_configuration(self):
        row = runner.load_registry()["workflows"][0]
        assert runner.lookup_row_for_cfg({"basename": row["id"]})["id"] == row["id"]
        assert runner.lookup_row_for_cfg({"basename": "no_such_basename"}) is None
        assert runner.lookup_row_for_cfg({}) is None

    def test_output_count_mismatch_is_a_warning(self, tmp_path):
        results = tmp_path / "results"
        results.mkdir()
        (results / "a.csv").write_text("1")
        locator = runner.ResultLocator(outputs=["a.csv", "b.csv"])
        payload, warnings = runner.extract_result({}, locator, str(tmp_path))
        assert [item["basename"] for item in payload["outputs"]] == ["a.csv"]
        assert warnings == ["emitted 1 files; registry outputs lists 2"]

    def test_inline_cfg_failure_is_an_error_envelope(self):
        result = runner.run_workflow(cfg={"basename": "no_such_basename"})
        assert result.status == "error"
        assert result.workflow_id == "(inline-cfg)"
        assert result.warnings


class TestEnvelopeWithoutGit:
    def test_missing_git_gives_no_revision(self, monkeypatch):
        def fail(*_args, **_options):
            raise OSError("no git")

        monkeypatch.setattr(envelope.subprocess, "run", fail)
        assert envelope.code_version("no-such-package-x") == {
            "package_version": None,
            "git_sha": None,
        }


class TestLedgerProof:
    def test_wrong_proofs_are_rejected(self):
        proof = {token: True for token in ledger.promotion_mod.REQUIREMENTS["accepted"]}
        proof.update(
            cross_system_verification=True, verified_hf_revision="h", verified_report_commit="c"
        )
        pinned = {"exact_hf_revision": "h", "source_report_commit": "c"}
        journal = [{"state": "report_pinned", "proof": pinned}]
        validate = ledger.Ledger._validate_accepted_proof
        assert validate(journal, proof) is None
        for key, value, message in (
            ("verified_hf_revision", "", "missing/false"),
            ("cross_system_verification", "yes", "must be True"),
            ("verified_hf_revision", "other", "pinned report revision"),
            ("verified_report_commit", "other", "pinned report commit"),
        ):
            with pytest.raises(ledger.LedgerError, match=message):
                validate(journal, {**proof, key: value})


def http_error(code):
    error = Exception("secret-adjacent text")
    error.status_code = code
    return error


class TestHfErrorMapping:
    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (http_error(503), hf_port.HfTransientError),
            (http_error(429), hf_port.HfTransientError),
            (http_error(404), hf_port.HfUnavailableError),
            (http_error(403), hf_port.HfError),
            (http_error(418), hf_port.HfError),
            (http_error("bad"), hf_port.HfError),
            (TimeoutError(), hf_port.HfTransientError),
            (type("ReadTimeout", (Exception,), {})(), hf_port.HfTransientError),
            (type("GatedRepoError", (Exception,), {})(), hf_port.HfError),
            (type("EntryNotFoundError", (Exception,), {})(), hf_port.HfUnavailableError),
        ],
    )
    def test_class_and_message(self, error, expected):
        mapped = hf_port._classify(error)
        assert type(mapped) is expected
        assert "secret-adjacent" not in str(mapped)

    def test_port_errors_pass_through(self):
        error = hf_port.HfError("x")
        assert hf_port._classify(error) is error

    def test_unknown_revisions_are_rejected(self):
        port = hf_port.InMemoryHfPort()
        for call in (
            lambda: port.fetch_object("r", DIGEST),
            lambda: port.fetch_card("r"),
            lambda: port.list_objects("r"),
            lambda: port.list_paths("r"),
        ):
            with pytest.raises(hf_port.HfError, match="unknown revision"):
                call()
        revision = port.create_commit(objects={}, card=b"c")
        with pytest.raises(hf_port.HfError, match="no object"):
            port.fetch_object(revision, DIGEST)


class TestEgressValidator:
    class Validator:
        available = True

        def __init__(self):
            self.seen = []

        def validate(self, texts):
            self.seen.extend(texts)
            return {"ok": "bad" not in texts, "uncovered": ["legal"]}

    def test_generated_texts_reach_the_external_validator(self):
        validator = self.Validator()
        gate = egress.EgressGate(external_validator=validator)
        result = gate.gate_source_texts(text for text in ["a", "b"])
        assert validator.seen == ["a", "b"]
        assert (result.available, result.uncovered) == (True, ["legal"])
        with pytest.raises(egress.EgressDenied, match="external_validator"):
            gate.gate_source_texts(text for text in ["bad"])
