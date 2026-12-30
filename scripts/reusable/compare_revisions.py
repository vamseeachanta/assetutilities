#!/usr/bin/env python3
"""Compare trusted local Git revisions without checking either one out in place.

Run from the repository root with Python 3.12 and a reviewed YAML file. Only run trusted code
and synthetic inputs: subprocesses isolate imports and files, not permissions.
Use deterministic functions in src/ or the repository root with JSON-compatible
arguments and results. Snapshots omit symlinks and untracked files. Supply
abs_tol and rel_tol per case. Neither tolerance hides the underlying values.
For pytest, map dependency names to import directories in dependency_paths.
Use {} for no extra packages. Pytest selects configuration inside the snapshot
before the worker fixes the node ID root and limits conftest lookup. Each run
has a private pytest cache outside the export. Node IDs and failure messages
replace snapshot and scratch roots in native, escaped and forward-slash paths.
IDs use <source> and <tmp> so literal relative parameters stay distinct.
Unquoted YAML times such as 12:30 are refused (YAML 1.1
reads them as base-60 numbers); quote them to pass text.
Resolved means a failure signature disappeared.
Compare the node outcomes before drawing conclusions about a fix.
A failed subtest keeps its node failed even if the parent call passes.
Differences are evidence for review. Exit 0 means the comparison completed.
No assertions, approvals or waivers are generated.
"""

import argparse
import csv
import importlib
import inspect
import io
import json
import math
import os
from pathlib import Path
import re
import site
import subprocess
import sys
import tarfile
import tempfile

CALCULATIONS = "compare_calculation_revisions"
TESTS = "compare_test_failure_sets"
EXAMPLES = "scripts/reusable/examples/compare_revisions"
EXAMPLE = f"python scripts/reusable/compare_revisions.py {CALCULATIONS} {EXAMPLES}/regression_cases.yaml"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(root, *args):
    result = subprocess.run(
        ["git", "-C", root, *args], capture_output=True, timeout=30,
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
                 GIT_OPTIONAL_LOCKS="0"),
    )
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return result.stdout


def commit(root, ref):
    require(isinstance(ref, str) and re.fullmatch(r"[\w][\w./-]*(?:[~^]\d*)*", ref),
            f"unsafe revision {ref!r}")
    return git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def fields(data, required, optional=()):
    require(isinstance(data, dict), "expected a YAML mapping")
    missing = set(required) - data.keys()
    unknown = data.keys() - set(required) - set(optional)
    require(not missing, f"missing fields {sorted(missing)}")
    require(not unknown, f"unknown fields {sorted(unknown)}")


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def tolerance(name, value):
    """Accept a finite real number >= 0 using the repository's shared checks."""
    src = str(Path(__file__).resolve().parents[2] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from assetutilities.calculations._checks import require_non_negative

    require_non_negative(name, value)


def read_config(path, command):
    import yaml

    class Loader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            require(not self.check_event(yaml.AliasEvent), "YAML aliases are unsupported")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            result = super().construct_mapping(node, deep)
            require(len(result) == len(node.value), "duplicate YAML key")
            require(all(isinstance(k, str) for k in result), "expected string keys")
            return result

        def refuse_sexagesimal(self, node):
            # YAML 1.1 reads 12:30 as 750 and 1:30.5 as 90.5: refuse, never guess.
            require(":" not in node.value,
                    f"ambiguous time-like value {node.value!r}: quote it or write a number")
            constructor = {"tag:yaml.org,2002:int": yaml.SafeLoader.construct_yaml_int,
                           "tag:yaml.org,2002:float": yaml.SafeLoader.construct_yaml_float}
            return constructor[node.tag](self, node)

    for tag in ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float"):
        Loader.add_constructor(tag, Loader.refuse_sexagesimal)
    require(path.is_file(), f"missing input file {path}")
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)
    calculations = command == CALCULATIONS
    keys = ["cases"] if calculations else ["targets", "dependency_paths"]
    fields(data, ["baseline", "candidate", *keys], ["dependency_paths"])
    items = data[keys[0]]
    require(isinstance(items, list) and items, f"expected nonempty {keys[0]} list")
    seen = set()
    for item in items:
        if calculations:
            fields(item, ["id", "callable", "abs_tol", "rel_tol"], ["args", "kwargs"])
            name = item["id"]
            require(isinstance(name, str) and re.fullmatch(r"\w[\w.-]*", name), "invalid case id")
            fn = item["callable"]
            require(isinstance(fn, str) and re.fullmatch(r"[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)+", fn)
                    and "__" not in fn, f"invalid callable {fn!r}")
            require(("args" in item or "kwargs" in item) and isinstance(item.get("args", []), list)
                    and isinstance(item.get("kwargs", {}), dict), f"{name}: supply args or kwargs")
            for key in ("abs_tol", "rel_tol"):
                tolerance(f"{name}: {key}", item[key])
        else:
            name = item
            require(isinstance(name, str) and name.isprintable() and not name.startswith(("-", "@")),
                    f"invalid pytest target {name!r}")
            base = name.split("::")[0]
            require(base and not Path(base).is_absolute() and ".." not in Path(base).parts
                    and "\\" not in base and ":" not in base, f"unsafe pytest target {name!r}")
        require(name not in seen, f"duplicate {name}")
        seen.add(name)
    encode(data)  # Reject non-finite arguments and non-JSON YAML types before running code.
    return data


def dependencies(paths):
    """Support both local checkouts and prepare_calculation_source.py exports."""
    require(isinstance(paths, dict), "dependency_paths must map package names to import roots")
    roots, versions = [], {}
    for name, path in sorted(paths.items()):
        require(name.isidentifier() and isinstance(path, str) and path, "invalid dependency path")
        root = Path(path).resolve()
        require((root / name / "__init__.py").is_file(), f"missing package {name} under {path}")
        marker = root.parent / "REVISION"
        if marker.is_file() and not (root.parent / ".git").exists():
            version = marker.read_text(encoding="ascii").strip()
            require(re.fullmatch("[0-9a-f]{40}", version), f"invalid REVISION for {name}")
        else:
            require(git(root, "ls-files", "--", f"{name}/__init__.py"), f"untracked {name}")
            require(not git(root, "status", "--porcelain", "--", name), f"dirty dependency {name}")
            version = commit(root, "HEAD")
        roots.append(str(root))
        versions[name] = version
    return roots, versions


def calculate(cases):
    results = []
    for case in cases:
        module, attr = case["callable"].rsplit(".", 1)
        fn = getattr(importlib.import_module(module), attr)
        require(callable(fn) and Path(inspect.getfile(fn)).resolve().is_relative_to(Path.cwd()),
                f"{case['callable']} must be defined in the selected source")
        args, kwargs = case.get("args", []), case.get("kwargs", {})
        inspect.signature(fn).bind(*args, **kwargs)
        try:
            value = fn(*args, **kwargs)
        except Exception as exc:
            cls = type(exc)
            results.append({"exception": f"{cls.__module__}.{cls.__qualname__}"})
        else:
            results.append({"value": value})
    return results


def normalize_paths(field, text):
    """Accept a printable nodeid or a nonblank, possibly multiline failure message."""
    require(isinstance(field, str) and field in ("nodeid", "message"), "invalid pytest field")
    require(isinstance(text, str) and text.strip() and "\0" not in text, "invalid pytest text")
    require(field != "nodeid" or text.isprintable(), "invalid pytest node ID")
    source = "<source>" if field == "nodeid" else "."
    # Replace the nested snapshot first. Pytest IDs and OSError can escape
    # backslashes, while WindowsPath repr uses slashes.
    for root, label in ((str(Path.cwd()), source), (tempfile.gettempdir(), "<tmp>")):
        for spelling in (repr(root)[1:-1], root, root.replace("\\", "/")):
            text = text.replace(spelling, label)
    return text


class Evidence:
    """Collect structured pytest reports, including setup and teardown failures."""

    def __init__(self):
        self.nodes = {}
        self.failures = []

    def pytest_collection_finish(self, session):
        """Accept a pytest session with a list of items bearing printable node IDs."""
        items = getattr(session, "items", None)
        require(isinstance(items, list), "invalid pytest session")
        self.nodes = {normalize_paths("nodeid", getattr(item, "nodeid", None)): "unrun"
                      for item in items}

    def record(self, report, phase):
        """Take a failed pytest report with a printable node ID and its pytest phase."""
        require(isinstance(phase, str) and phase in ("collection", "setup", "call", "teardown"),
                "invalid pytest phase")
        node = normalize_paths("nodeid", getattr(report, "nodeid", None))
        detail = getattr(report, "longrepr", None)
        crash = getattr(detail, "reprcrash", None)
        message = getattr(crash, "message", None) if crash else getattr(report, "longreprtext", detail)
        message = normalize_paths("message", message)
        if not crash:
            message = message.strip().splitlines()[-1]
        message = re.sub(r" at 0x[0-9a-fA-F]+>", ">", message)
        self.failures.append((node, phase, " ".join(message.split())))
        return node

    def pytest_collectreport(self, report):
        if report.failed:
            self.record(report, "collection")

    def pytest_runtest_logreport(self, report):
        """Accept a pytest TestReport for setup, call or teardown, including subtests."""
        import pytest

        require(isinstance(report, pytest.TestReport)
                and isinstance(report.when, str) and report.when in ("setup", "call", "teardown")
                and isinstance(report.outcome, str) and report.outcome in ("passed", "failed", "skipped"),
                "invalid pytest test report")
        node = (self.record(report, report.when) if report.failed
                else normalize_paths("nodeid", report.nodeid))
        # The parent call can pass after a failed subtest with the same node ID.
        if self.nodes.get(node) == "failed":
            return
        if report.when == "call" or not report.passed:
            self.nodes[node] = report.outcome


def pytest_options(source, scratch, targets):
    """Take the export and private parent Paths and a nonempty list of relative targets."""
    import pytest
    from _pytest.config import findpaths

    require(isinstance(source, Path) and source.is_dir(), "invalid snapshot directory")
    require(isinstance(scratch, Path) and source.parent == scratch.resolve(), "invalid scratch directory")
    require(isinstance(targets, list) and targets, "expected nonempty targets list")
    for target in targets:
        require(isinstance(target, str) and target.isprintable() and target.strip()
                and not target.startswith(("-", "@")), "invalid pytest target")
        base = target.split("::", 1)[0]
        path = Path(base)
        require(base and "\\" not in base and ":" not in base and not target.endswith("::")
                and not path.is_absolute() and ".." not in path.parts and (source / path).exists(),
                "expected a target in the snapshot")
    # Relative Path.parents stops at ".". Let pytest do its entire search
    # (including setup.py and sibling targets) before setting --rootdir.
    setup = findpaths.determine_setup
    overrides = {"override_ini": None} if "override_ini" in inspect.signature(setup).parameters else {}
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(source)
        patch.setattr(findpaths, "absolutepath", Path)
        config = setup(inifile=None, args=targets, rootdir_cmd_arg=None,
                       invocation_dir=Path("."), **overrides)[1]
    if config is None:
        config = scratch / "empty.ini"
        config.touch(exist_ok=False)
    else:
        config = source / config
    return [f"--rootdir={source}", f"--confcutdir={source}", "-c", str(config),
            "-o", f"cache_dir={scratch / '.pytest_cache'}"]


def run_tests(targets, scratch):
    """Run a nonempty list of snapshot-relative targets under the private scratch Path."""
    import pytest

    evidence = Evidence()
    code = pytest.main(["--color=no", "--continue-on-collection-errors",
                        *pytest_options(Path.cwd(), scratch, targets), "--", *targets], plugins=[evidence])
    require(code == 0 or (code == 1 and evidence.failures), f"pytest exited {code}")
    require("unrun" not in evidence.nodes.values(), "pytest left selected tests unrun")
    return vars(evidence)


def worker():
    """Start without site startup hooks; the caller's resolved package folders follow."""
    request = json.load(sys.stdin)
    roots = [str(Path.cwd() / "src"), str(Path.cwd()), *request["roots"]]
    sys.path[:0] = roots
    # Child interpreters inherit the environment, not the worker's sys.path.
    os.environ["PYTHONPATH"] = os.pathsep.join(roots)
    sys.path.extend(p for p in request["site"] if p not in sys.path)
    if "cases" in request:
        result = calculate(request["cases"])
    else:
        result = run_tests(request["targets"], Path(request["result"]).parent)
    Path(request["result"]).write_text(encode(result), encoding="utf-8")


def package_dirs(paths, repository, sites):
    """Import folders the caller's site setup resolved, minus the working copy.

    sites (site-packages and an enabled user site) are always kept, even in a
    repository-local .venv. Other entries, such as folders added by .pth path
    lines or site.addsitedir hooks, are kept when outside the repository, so the
    editable working copy cannot leak in. The worker runs no .pth hook itself.
    """
    repository, kept = Path(repository).resolve(), []
    for entry in [*sites, *paths]:
        if not entry or entry in kept or not os.path.exists(entry):
            continue
        if entry in sites or not Path(entry).resolve().is_relative_to(repository):
            kept.append(entry)
    return kept


def site_dirs():
    sites = list(site.getsitepackages())
    if site.ENABLE_USER_SITE:
        sites.append(site.getusersitepackages())
    return sites


def run_revision(sha, data, roots):
    """Run a full Git commit ID with read_config's selection and absolute import directories."""
    require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha),
            "expected a full Git commit ID")
    require(isinstance(data, dict) and ("cases" in data) != ("targets" in data),
            "expected cases or targets")
    key = "cases" if "cases" in data else "targets"
    require(isinstance(data[key], list) and data[key], f"expected nonempty {key} list")
    require(isinstance(roots, list) and all(
        isinstance(p, str) and p.isprintable() and Path(p).is_absolute() and Path(p).is_dir()
        for p in roots
    ), "invalid import roots")
    with tempfile.TemporaryDirectory() as directory:
        # Expand Windows short names and directory aliases before deriving any worker paths.
        directory = os.path.realpath(directory)
        source = Path(directory) / "source"
        result = Path(directory) / "result.json"
        with tarfile.open(fileobj=io.BytesIO(git(".", "archive", "--format=tar", sha))) as archive:
            # Old revisions can contain links to unrelated external workspaces.
            members = (m for m in archive if m.isfile() or m.isdir())
            archive.extractall(source, members=members, filter="data")
        request = {key: data[key], "roots": roots, "site": package_dirs(sys.path, Path.cwd(), site_dirs()),
                   "result": str(result)}
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("GIT_", "PYTHON", "PYTEST_"))}
        env.update(PYTHONHASHSEED="0", TMPDIR=directory, TEMP=directory, TMP=directory)
        proc = subprocess.run(
            [sys.executable, "-B", "-P", "-S", "-c",
             "import runpy, sys; runpy.run_path(sys.argv.pop())['worker']()", str(Path(__file__).resolve())],
            input=encode(request), text=True, cwd=source, env=env, capture_output=True, timeout=60,
        )
        if proc.returncode or not result.is_file():
            raise ValueError(f"comparison failed at {sha}: {(proc.stdout + proc.stderr)[-1600:]}")
        return json.loads(result.read_text(encoding="utf-8"))


def close(left, right, case):
    if type(left) in (int, float) and type(right) in (int, float):
        # Avoid float round-off hiding distinct large integers at zero tolerance.
        if not case["abs_tol"] and not case["rel_tol"]:
            return left == right
        return math.isclose(left, right, abs_tol=case["abs_tol"], rel_tol=case["rel_tol"])
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(close(a, b, case) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(close(left[k], right[k], case) for k in left)
    return left == right


def calculation_report(cases, revisions, before, after):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", "callable", "baseline", "candidate", "status", "baseline_value",
                     "candidate_value", "baseline_exception", "candidate_exception", "abs_tol", "rel_tol"])
    for case, a, b in zip(cases, before, after, strict=True):
        left = encode(a["value"]) if "value" in a else ""
        right = encode(b["value"]) if "value" in b else ""
        if not left or not right:
            status = "exception"
        elif left == right:
            status = "unchanged"
        elif close(a["value"], b["value"], case):
            status = "within_tolerance"
        else:
            status = "changed"
        writer.writerow([case["id"], case["callable"], *revisions, status, left, right,
                         a.get("exception", ""), b.get("exception", ""), case["abs_tol"], case["rel_tol"]])
    return output.getvalue()


def markdown(value):
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def failure_report(revisions, versions, before, after):
    lines = [f"- Baseline: {revisions[0]}", f"- Candidate: {revisions[1]}"]
    for name, version in sorted(({"digitalmodel": "not supplied"} | versions).items()):
        lines.append(f"- {name}: {version}")
    a, b = before["nodes"], after["nodes"]
    lines.extend([f"- Selected nodes: {len(a)} baseline, {len(b)} candidate", "",
                  "| Status | Node ID | Phase | Failure signature |", "|---|---|---|---|"])
    old, new = ({tuple(row) for row in run["failures"]} for run in (before, after))
    for label, rows in (("new", new - old), ("shared", old & new), ("resolved", old - new)):
        for node, phase, signature in sorted(rows):
            status = label
            if label == "resolved" and phase != "collection" and b.get(node) not in ("passed", "failed"):
                status = "unverified"
            lines.append(f"| {status} | {markdown(node)} | {phase} | {markdown(signature)} |")
    if not (old or new):
        lines.append("\nNo failures observed.")
    changes = sorted(node for node in a.keys() | b.keys() if a.get(node) != b.get(node))
    if changes:
        lines.extend(["", "| Node ID | Baseline | Candidate |", "|---|---|---|"])
        for node in changes:
            lines.append(f"| {markdown(node)} | {a.get(node, 'absent')} | {b.get(node, 'absent')} |")
    return "\n".join(lines) + "\n"


def write_report(output, report):
    if output is None:
        sys.stdout.write(report)
    elif output.exists():
        require(output.read_bytes() == report.encode(), f"{output} differs, choose a fresh output")
    else:
        with output.open("x", encoding="utf-8", newline="") as stream:
            stream.write(report)


def main():
    import yaml

    parser = argparse.ArgumentParser(description=__doc__, epilog=f"Example: {EXAMPLE}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text, example in (
        (CALCULATIONS, "Compare callable results and exception types as CSV", "regression_cases.yaml"),
        (TESTS, "Compare pytest nodes and failure signatures as Markdown", "test_comparison.yaml"),
    ):
        sub = commands.add_parser(name, help=help_text, description=help_text,
                                  epilog=f"Example: python scripts/reusable/compare_revisions.py {name} {EXAMPLES}/{example}")
        sub.add_argument("input", type=Path, help="reviewed YAML, paths relative to repository root")
        sub.add_argument("--output", type=Path, help="new report file (default stdout)")
        sub.add_argument("--dry", action="store_true", help="validate inputs and resolve revisions only")
    args = parser.parse_args()
    try:
        require(not git(".", "rev-parse", "--show-prefix").strip(), "run from the repository root")
        data = read_config(args.input, args.command)
        revisions = [commit(".", data[k]) for k in ("baseline", "candidate")]
        roots, versions = dependencies(data.get("dependency_paths", {}))
        if args.output:
            require(args.output.parent.is_dir() and not args.output.is_symlink()
                    and (not args.output.exists() or args.output.is_file())
                    and args.output.resolve() != args.input.resolve(), "unsafe output path")
        for sha in revisions:
            for case in data.get("cases", []):
                module = case["callable"].rsplit(".", 1)[0].replace(".", "/")
                paths = [f":(literal){base}{module}{suffix}"
                         for base in ("", "src/") for suffix in (".py", "/__init__.py")]
                require(git(".", "ls-tree", "-r", "--name-only", sha, "--", *paths),
                        f"missing module for {case['callable']} at {sha}")
            for target in data.get("targets", []):
                path = target.split("::")[0]
                require(git(".", "ls-tree", "-r", "--name-only", sha, "--", f":(literal){path}"),
                        f"missing target {path} at {sha}")
        if args.dry:
            print(f"{args.command}: {revisions[0]} -> {revisions[1]}")
            return
        runs = [run_revision(sha, data, roots) for sha in revisions]
        if args.command == CALCULATIONS:
            report = calculation_report(data["cases"], revisions, *runs)
        else:
            report = failure_report(revisions, versions, *runs)
        write_report(args.output, report)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError, yaml.YAMLError,
            subprocess.SubprocessError, tarfile.TarError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
