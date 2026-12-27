"""End-to-end comparisons in a disposable repository with a dirty checkout."""

import csv
import io
import json
import os
from pathlib import Path
import runpy
import site
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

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


if __name__ == "__main__":
    unittest.main()
