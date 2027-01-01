"""End-to-end comparisons in a disposable repository with a dirty checkout."""

from contextlib import chdir
import csv
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path, PureWindowsPath
import runpy
import site
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
import unittest.mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/reusable/compare_revisions.py"
CALCULATIONS = "compare_calculation_revisions"
TESTS = "compare_test_failure_sets"


class TestCompareRevisions(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.git("init", "-q")
        # Both commits include two independent, unmodified engineering tests.
        self.real_nodes = [
            "tests/unit/test_constants.py::TestPressureConversions::test_psi_to_mpa_one_mpa",
            "tests/modules/calculations/test_lifecycle_cost.py::TestLifecycleCost::test_net_present_value_happy_path",
        ]
        for path in [node.split("::")[0] for node in self.real_nodes] + [
            "src/assetutilities/__init__.py",
            "src/assetutilities/constants/__init__.py",
            "src/assetutilities/constants/conversions.py",
            "src/assetutilities/constants/_numeric.py",
            "src/assetutilities/calculations/_checks.py",
            "src/assetutilities/calculations/lifecycle_cost.py",
        ]:
            self.write(path, (ROOT / path).read_text(encoding="utf-8"))
        for value in (1, 2):
            self.write("src/sample.py", f"""
def compute(x):
    print("diagnostic")
    if x < 0:
        raise {('ValueError' if value == 1 else 'TypeError')}('invalid')
    return {{"answer": [x * {value}]}}
""")
            self.write("test_numbers.py", f"""
import digitalmodel
import sample

def test_same():
    assert digitalmodel.flag == 0

def test_difference():
    raise ValueError('case|{value}')

def test_fixed():
    assert sample.compute(1)['answer'] == [2]

def test_new():
    assert sample.compute(1)['answer'] == [1]

def test_only_{value}():
    pass
""")
            self.write("test_collect.py", "raise RuntimeError('collection')\n")
            self.git("add", ".")
            self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                     "commit", "-qm", "synthetic")
        self.write("src/sample.py", "raise RuntimeError('checkout leaked')\n")
        self.config = {"baseline": "HEAD^", "candidate": "HEAD"}
        self.cases = [
            {"id": key, "callable": "sample.compute", "args": [x],
             "abs_tol": tol, "rel_tol": 0}
            for key, x, tol in [("delta", 1, 0), ("close", 1, 1),
                                ("stable", 0, 0), ("refused", -1, 0)]
        ]

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(data, encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True
        ).strip()

    def compare(self, command, *args, ok=True, text=None):
        self.write("input.yaml", json.dumps(self.config) if text is None else text)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), command, "input.yaml", *args],
            cwd=self.root, env=self.env, capture_output=True, text=True,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr)
            self.assertFalse(result.stdout)
        return result.stdout

    def test_values_and_exception_types(self):
        self.config["cases"] = self.cases
        output = self.compare(CALCULATIONS)
        self.assertEqual(output, self.compare(CALCULATIONS))
        rows = list(csv.DictReader(io.StringIO(output)))
        self.assertEqual([r["status"] for r in rows],
                         ["changed", "within_tolerance", "unchanged", "exception"])
        self.assertEqual(json.loads(rows[0]["baseline_value"]), {"answer": [1]})
        self.assertEqual(json.loads(rows[0]["candidate_value"]), {"answer": [2]})
        self.assertEqual(rows[-1]["baseline_exception"], "builtins.ValueError")
        self.assertEqual(rows[-1]["candidate_exception"], "builtins.TypeError")
        self.assertNotIn("approved", output)

    def test_dry_and_invalid_inputs_preserve_files(self):
        self.config["cases"] = self.cases
        args = ("--output", "report.csv")
        self.compare(CALCULATIONS, *args, "--dry")
        report = self.root / "report.csv"
        self.assertFalse(report.exists())
        self.compare(CALCULATIONS, *args)
        original = report.read_bytes()
        self.compare(CALCULATIONS, *args)
        for bad in ({"abs_tol": -1}, {"rel_tol": True}, {"approved": True},
                    {"callable": "os.system"}, {"callable": "sample.missing"}):
            self.config["cases"] = [dict(self.cases[0], **bad)]
            self.compare(CALCULATIONS, *args, ok=False)
        self.config.update(cases=self.cases, baseline="--help")
        self.compare(CALCULATIONS, *args, ok=False)
        self.assertEqual(report.read_bytes(), original)

    def test_pytest_signatures_collection_and_node_sets(self):
        self.write("dep/src/digitalmodel/__init__.py", "flag = 1\n")
        self.write("dep/REVISION", self.git("rev-parse", "HEAD") + "\n")
        self.config.update(targets=["test_numbers.py", "test_collect.py", *self.real_nodes],
                           dependency_paths={"digitalmodel": "dep/src"})
        output = self.compare(TESTS)
        self.assertEqual(output, self.compare(TESTS))
        self.assertIn("digitalmodel: " + self.git("rev-parse", "HEAD"), output)
        self.assertIn("Selected nodes: 7 baseline, 7 candidate", output)
        for node in self.real_nodes:
            self.assertNotIn("| " + node + " |", output)  # no failures or node changes
        self.assertIn("| shared | test_numbers.py::test_same", output)
        self.assertIn("| resolved | test_numbers.py::test_fixed", output)
        self.assertIn("| new | test_numbers.py::test_new", output)
        self.assertIn("| shared | test_collect.py | collection |", output)
        self.assertIn("| resolved | test_numbers.py::test_difference", output)
        self.assertIn("| new | test_numbers.py::test_difference", output)
        self.assertIn(r"case\|2", output)
        self.assertIn("test_only_1", output)
        self.assertIn("test_only_2", output)

    def test_identical_revisions_share_path_parameter_failures(self):
        self.write("test_file.py", """from pathlib import Path
import tempfile
import pytest

source = Path(__file__).parent

@pytest.mark.parametrize("path", [
    str(source / "input.csv"),
    (source / "other.csv").as_posix(),
    (Path(tempfile.gettempdir()) / "input.csv").as_posix(),
    "./input.csv",
])
def test_file(path):
    assert Path(path).is_file()
""")
        self.git("add", "test_file.py")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                 "commit", "-qm", "path parameters")
        self.config.update(baseline="HEAD", targets=["test_file.py"], dependency_paths={})
        output = self.compare(TESTS)
        self.assertIn("Selected nodes: 4 baseline, 4 candidate", output)
        self.assertEqual(output.count("| shared |"), 4, output)
        # On Windows pytest escapes the separator and Markdown escapes it again.
        sep = "/" if os.name != "nt" else "\\\\" * 2
        for path in (f"&lt;source>{sep}input.csv", "&lt;source>/other.csv",
                     "&lt;tmp>/input.csv", "./input.csv"):
            self.assertIn(f"| shared | test_file.py::test_file[{path}] | call |", output)
        for unexpected in ("| new |", "| unverified |", "| resolved |", "| Node ID | Baseline |"):
            self.assertNotIn(unexpected, output)

    def test_failed_subtest_is_not_a_failed_to_passed_transition(self):
        for body in ("self.assertEqual(1, 2)",
                     "with self.subTest(rate=1):\n            self.assertEqual(1, 2)"):
            self.write("test_rates.py", f"""import unittest

class TestChecks(unittest.TestCase):
    def test_rate(self):
        {body}
""")
            self.git("add", "test_rates.py")
            self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                     "commit", "-qm", "failing rate check")
        self.config.update(targets=["test_rates.py"], dependency_paths={})
        output = self.compare(TESTS)
        node = "test_rates.py::TestChecks::test_rate"
        self.assertIn(f"| shared | {node} | call | AssertionError: 1 != 2 |", output)
        self.assertNotIn(f"| {node} | failed |", output)

    def test_parent_pass_preserves_all_subtest_failures(self):
        # Replay the report sequence even on pytest versions without native subtests.
        evidence = runpy.run_path(str(SCRIPT))["Evidence"]()
        node = "test_rates.py::test_rate"
        for outcome, detail in (("failed", "first"), ("failed", "second"), ("passed", None)):
            evidence.pytest_runtest_logreport(pytest.TestReport(
                node, ("test_rates.py", 0, "test_rate"), {}, outcome, detail, "call"))
        self.assertEqual(evidence.nodes[node], "failed")
        self.assertEqual(evidence.failures, [(node, "call", "first"), (node, "call", "second")])

    def test_child_python_imports_the_selected_revision(self):
        self.write("test_child.py", """import subprocess
import sys

def test_import():
    subprocess.run([sys.executable, "-c", "import assetutilities"], check=True)
""")
        for source in ("", "raise RuntimeError('broken candidate')"):
            self.write("src/assetutilities/__init__.py", source)
            self.git("add", "test_child.py", "src/assetutilities/__init__.py")
            self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                     "commit", "-qm", "child import")
        self.config.update(targets=["test_child.py"], dependency_paths={})
        output = self.compare(TESTS)
        self.assertIn("| new | test_child.py::test_import | call |", output)
        self.assertIn("| test_child.py::test_import | passed | failed |", output)

    def test_time_like_yaml_scalars_are_refused(self):
        head = "baseline: HEAD^\ncandidate: HEAD\ncases:\n"
        case = "  - {{id: t, callable: sample.compute, args: [{}], abs_tol: 0, rel_tol: 0}}\n"
        # YAML 1.1 would read 12:30 as 12*60+30 = 750 and 1:30.5 as 60+30.5 = 90.5, -1:10 as -70.
        for value in ("12:30", "1:30.5", "-1:10", "!!int 12:30"):
            self.compare(CALCULATIONS, ok=False, text=head + case.format(value))
        for key in ("abs_tol", "rel_tol"):
            bad = case.format(1).replace(f"{key}: 0", f"{key}: 0:30")
            self.compare(CALCULATIONS, ok=False, text=head + bad)
        # Quoted, the time stays text and reaches the callable, which refuses it.
        rows = list(csv.DictReader(io.StringIO(
            self.compare(CALCULATIONS, text=head + case.format("'12:30'")))))
        self.assertEqual(rows[0]["status"], "exception")
        self.assertEqual(rows[0]["baseline_exception"], "builtins.TypeError")
        # Ordinary numbers still load: 1.5e+3 = 1500 and 1_000 = 1000 are not times.
        for value, doubled in (("1.5e+3", 3000.0), ("1_000", 2000)):
            rows = list(csv.DictReader(io.StringIO(
                self.compare(CALCULATIONS, text=head + case.format(value)))))
            self.assertEqual(json.loads(rows[0]["candidate_value"]), {"answer": [doubled]})

    def test_tolerances_refuse_non_numbers(self):
        for bad in (None, True, False, ".nan", ".inf", "-1", "'0.1'", "2026-12-27", "[0]"):
            text = ("baseline: HEAD^\ncandidate: HEAD\ncases:\n  - {id: t, callable: "
                    f"sample.compute, args: [1], abs_tol: {bad}, rel_tol: 0}}\n")
            self.compare(CALCULATIONS, ok=False, text=text)

    def compare_warning_filters(self, first, second):
        self.write("test_demo.py", """import warnings

def test_calc():
    warnings.warn("invalid value encountered in divide", RuntimeWarning)
""")
        for files in (first, second):
            for name, contents in files.items():
                self.write(name, contents)
            self.git("add", "test_demo.py", *files)
            self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                     "commit", "-qm", "warning policy")
        self.config.update(targets=["test_demo.py"], dependency_paths={})
        return self.compare(TESTS)

    def test_snapshot_warning_filters_follow_pytest_discovery(self):
        output = self.compare_warning_filters(
            {"pyproject.toml": '[project]\nname = "demo"\n',
             "tox.ini": "[pytest]\nfilterwarnings = error::RuntimeWarning\n"},
            {"tox.ini": "[tox]\n", "setup.cfg": "[tool:pytest]\nfilterwarnings = error::RuntimeWarning\n"},
        )
        self.assertIn("| shared | test_demo.py::test_calc | call |", output)
        self.assertIn("RuntimeWarning", output)

    def test_sibling_targets_use_local_policy_until_common_setup(self):
        self.write("a/pytest.ini", "[pytest]\nfilterwarnings = error::RuntimeWarning\n")
        self.write("a/test_demo.py", """import warnings

def test_calc():
    warnings.warn("invalid value encountered in divide", RuntimeWarning)
""")
        self.write("b/test_b.py", "def test_b(): pass\n")
        self.git("add", "a", "b")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                 "commit", "-qm", "sibling targets")
        # A common setup.py takes priority over per-target configuration.
        self.write("setup.py", "")
        self.git("add", "setup.py")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                 "commit", "-qm", "common setup")
        self.config.update(targets=["b/test_b.py", "a/test_demo.py"], dependency_paths={})
        output = self.compare(TESTS)
        self.assertIn("Selected nodes: 2 baseline, 2 candidate", output)
        self.assertIn("| resolved | a/test_demo.py::test_calc | call | RuntimeWarning", output)
        self.assertIn("| a/test_demo.py::test_calc | failed | passed |", output)
        self.assertNotIn("b/test_b.py", output)

    def test_cache_fixture_reports_new_failure_with_private_cache(self):
        self.write("pytest.ini", (ROOT / "pytest.ini").read_text(encoding="utf-8"))
        for expected in (0, 1):
            self.write("test_rate.py", f"""from pathlib import Path

def test_rate(cache, pytestconfig):
    assert Path(pytestconfig.getini("cache_dir")).parent == Path.cwd().parent
    assert cache.get("rates/default", 0) == {expected}
    cache.set("rates/default", 1)
""")
            self.git("add", "pytest.ini", "test_rate.py")
            self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                     "commit", "-qm", "cache expectation")
        self.config.update(targets=["test_rate.py"], dependency_paths={})
        output = self.compare(TESTS)
        self.assertIn("| new | test_rate.py::test_rate | call |", output)
        self.assertIn("| test_rate.py::test_rate | passed | failed |", output)
        self.assertNotIn("| setup |", output)

    @unittest.skipIf(pytest.version_tuple < (8, 1), "pyproject fallback requires pytest 8.1")
    def test_snapshot_pyproject_fallback_stays_inside_nested_target(self):
        self.write("nested/pyproject.toml", '[project]\nname = "demo"\n')
        self.write("nested/test_config.py", """def test_config(pytestconfig):
    assert pytestconfig.inipath.name == "pyproject.toml"
""")
        self.git("add", "nested")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                 "commit", "-qm", "nested project")
        self.config.update(baseline="HEAD", targets=["nested/test_config.py"], dependency_paths={})
        self.assertIn("No failures observed.", self.compare(TESTS))

    def test_snapshot_toml_precedence_tracks_installed_pytest(self):
        policy = '[pytest]\nfilterwarnings = ["error::RuntimeWarning"]\n'
        output = self.compare_warning_filters(
            {".pytest.toml": policy, "pytest.ini": "[pytest]\nfilterwarnings = ignore\n"},
            {"pytest.toml": policy, ".pytest.toml": ""},
        )
        if pytest.version_tuple >= (9,):
            self.assertIn("| shared | test_demo.py::test_calc | call |", output)
            self.assertIn("RuntimeWarning", output)
        else:
            self.assertIn("No failures observed.", output)

    def test_both_commands_resolve_a_temporary_directory_alias(self):
        scratch = self.root / "long temp name"
        scratch.mkdir()
        alias = self.root / "alias"
        if os.name == "nt":
            subprocess.check_call(["cmd", "/c", "mklink", "/J", alias.name, scratch.name],
                                  cwd=self.root)
        else:
            alias.symlink_to(scratch, target_is_directory=True)
        self.env.update(TMPDIR=str(alias), TEMP=str(alias), TMP=str(alias))
        for factor in (1, 2):
            self.write("test_alias.py", f"""import os
from pathlib import Path

def calculate(x):
    for key in ("TMPDIR", "TEMP", "TMP"):
        assert Path(os.environ[key]) == Path.cwd().resolve().parent
    return x * {factor}

def test_source():
    assert (Path.cwd() / "missing.csv").is_file()

def test_scratch(tmp_path):
    (tmp_path / "missing.csv").read_text()
""")
            self.git("add", "test_alias.py")
            self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                     "commit", "-qm", "temporary paths")
        self.config["cases"] = [dict(self.cases[0], callable="test_alias.calculate")]
        row, = csv.DictReader(io.StringIO(self.compare(CALCULATIONS)))
        self.config.pop("cases")
        self.config.update(targets=["test_alias.py"], dependency_paths={})
        output = self.compare(TESTS)
        for node in ("test_source", "test_scratch"):
            self.assertIn(f"| shared | test_alias.py::{node} | call |", output)
        self.assertNotIn("| new |", output)
        self.assertNotIn("| resolved |", output)
        self.assertEqual((row["status"], row["baseline_value"], row["candidate_value"]),
                         ("changed", "1", "2"))

    def test_windows_file_errors_keep_relative_path_in_shared_signature(self):
        module = runpy.run_path(str(SCRIPT))
        runs = []
        for folder in ("before", "after"):
            scratch = PureWindowsPath(r"C:\Temp") / folder
            source = scratch / "source"
            evidence = module["Evidence"]()
            evidence.nodes["test_demo.py::test_read"] = "failed"
            with unittest.mock.patch.object(Path, "cwd", return_value=source), \
                    unittest.mock.patch.object(tempfile, "gettempdir", return_value=str(scratch)):
                for root in (source, scratch):
                    path = root / "missing.csv"
                    error = FileNotFoundError(2, "No such file or directory", str(path))
                    for message in (f"FileNotFoundError: {error}", f"ValueError: {path}",
                                    f"ValueError: {path.as_posix()}",
                                    f"assert WindowsPath('{path.as_posix()}').is_file()"):
                        crash = SimpleNamespace(message=message)
                        report = SimpleNamespace(nodeid="test_demo.py::test_read",
                                                 longrepr=SimpleNamespace(reprcrash=crash))
                        evidence.record(report, "call")
            runs.append(vars(evidence))
        output = module["failure_report"](["old", "new"], {}, *runs)
        self.assertEqual(output.count("| shared |"), 8, output)
        self.assertNotIn("| new |", output)
        self.assertNotIn("| resolved |", output)
        self.assertIn(r".\\\\missing.csv", output)
        self.assertIn(r"&lt;tmp>\\\\missing.csv", output)
        self.assertIn("WindowsPath('./missing.csv')", output)
        self.assertIn("WindowsPath('&lt;tmp>/missing.csv')", output)

    def test_parent_pytest_config_does_not_change_node_ids(self):
        parent = self.root / "parent"
        (parent / "scratch").mkdir(parents=True)
        # A bare parent pytest.ini would make each temporary folder name part of the node ID.
        (parent / "pytest.ini").write_text("[pytest]\n")
        self.write("dep/src/digitalmodel/__init__.py", "flag = 1\n")
        self.write("dep/REVISION", self.git("rev-parse", "HEAD") + "\n")
        self.config.update(targets=["test_numbers.py"],
                           dependency_paths={"digitalmodel": "dep/src"})
        self.env = dict(self.env, TMPDIR=str(parent / "scratch"))
        output = self.compare(TESTS)
        self.assertIn("Selected nodes: 5 baseline, 5 candidate", output)
        self.assertIn("| shared | test_numbers.py::test_same | call |", output)
        self.assertNotIn("| new | test_numbers.py::test_same", output)
        self.assertNotIn("unverified", output)
        # Parent options and conftest files are ignored as well.
        (parent / "pytest.ini").write_text("[pytest]\naddopts = -k nothing_matches\n")
        (parent / "conftest.py").write_text("raise RuntimeError('parent conftest')\n")
        self.assertEqual(self.compare(TESTS), output)

    def test_worker_package_dirs_keep_installed_folders_only(self):
        module = runpy.run_path(str(SCRIPT))
        package_dirs = module["package_dirs"]
        user = self.root.parent / (self.root.name + "-user-site")
        user.mkdir()
        self.addCleanup(user.rmdir)
        added = self.root.parent / (self.root.name + "-pth-added")
        added.mkdir()
        self.addCleanup(added.rmdir)
        inside = self.root / "src"
        inside.mkdir(exist_ok=True)
        venv = self.root / ".venv/lib/site-packages"
        venv.mkdir(parents=True)
        paths = ["", str(inside), str(added), str(self.root / "missing"), str(added)]
        # Site folders survive even inside the repository; the working copy does not.
        self.assertEqual(package_dirs(paths, self.root, [str(venv), str(user)]),
                         [str(venv), str(user), str(added)])
        with unittest.mock.patch.object(site, "ENABLE_USER_SITE", True), \
                unittest.mock.patch.object(site, "getusersitepackages", return_value=str(user)):
            self.assertIn(str(user), module["site_dirs"]())
        with unittest.mock.patch.object(site, "ENABLE_USER_SITE", False), \
                unittest.mock.patch.object(site, "getusersitepackages", return_value=str(user)):
            self.assertNotIn(str(user), module["site_dirs"]())

    def test_bad_test_selection(self):
        self.config["dependency_paths"] = {}
        for target in ("--help", "../outside", "absent.py", "test_numbers.py::missing"):
            self.config["targets"] = [target]
            self.compare(TESTS, ok=False)
        self.config.update(targets=["test_numbers.py"],
                           dependency_paths={"digitalmodel": "missing"})
        self.compare(TESTS, ok=False)

    def test_worker_rejects_invalid_paths_targets_and_reports(self):
        import numpy as np

        module = runpy.run_path(str(SCRIPT))
        sha = self.git("rev-parse", "HEAD")
        data = dict(self.config, cases=self.cases)
        options = module["pytest_options"]
        collect = module["Evidence"]().pytest_collection_finish
        record = module["Evidence"]().record
        logreport = module["Evidence"]().pytest_runtest_logreport
        report = SimpleNamespace(nodeid="test_numbers.py::test_same", longrepr="failed")
        source = self.root / "export"
        self.write("export/sample.py", "")
        targets = ["sample.py"]
        for bad in (True, np.bool_(False), np.ma.masked, np.nan, None, np.int32(1),
                    timedelta(seconds=1), datetime(2026, 12, 27),
                    np.timedelta64(1, "ns"), np.datetime64("2026-12-27"), 1j,
                    np.ma.masked_all((3, 1)), "bad\ntext"):
            with self.subTest(value=repr(bad)), chdir(source):
                with unittest.mock.patch.object(tempfile, "TemporaryDirectory",
                                                side_effect=AssertionError("unexpected export")):
                    for args in ((bad, data, []), (sha, bad, []), (sha, data, bad),
                                 (sha, data, [bad]), (sha, {"cases": bad}, [])):
                        with self.assertRaises(ValueError):
                            module["run_revision"](*args)
                for args in ((bad, self.root, targets), (source, bad, targets),
                             (source, self.root, bad), (source, self.root, [bad])):
                    with self.assertRaises(ValueError):
                        options(*args)
                for session in (bad, SimpleNamespace(items=bad), SimpleNamespace(items=[bad]),
                                SimpleNamespace(items=[SimpleNamespace(nodeid=bad)])):
                    with self.assertRaises(ValueError):
                        collect(session)
                with self.assertRaises(ValueError):
                    module["normalize_paths"](bad, "test.py")
                with self.assertRaises(ValueError):
                    record(bad, "call")
                with self.assertRaises(ValueError):
                    logreport(bad)
                for field in ("nodeid", "when", "outcome"):
                    invalid = unittest.mock.Mock(spec=pytest.TestReport, nodeid="test.py",
                                                 when="call", outcome="passed")
                    setattr(invalid, field, bad)
                    with self.assertRaises(ValueError):
                        logreport(invalid)
                with self.assertRaises(ValueError):
                    record(report, bad)
                with self.assertRaises(ValueError):
                    record(SimpleNamespace(nodeid=bad, longrepr="failed"), "call")
                if not isinstance(bad, str):  # Failure messages can span lines.
                    with self.assertRaises(ValueError):
                        record(SimpleNamespace(nodeid=report.nodeid, longrepr=bad), "call")
                with self.assertRaises(ValueError):
                    module["run_tests"](targets, bad)
                with self.assertRaises(ValueError):
                    module["run_tests"]([bad], self.root)
        for target in ("::test_same", "sample.py::"):
            with chdir(source), self.assertRaises(ValueError):
                options(source, self.root, [target])
        for detail in ("", "   ", "bad\0text"):
            with self.assertRaises(ValueError):
                record(SimpleNamespace(nodeid=report.nodeid, longrepr=detail), "call")


if __name__ == "__main__":
    unittest.main()
