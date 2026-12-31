"""Exercise the health command offline, including an unrelated green run."""

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci/main_health.py"


def test_main_health(tmp_path):
    gh = tmp_path / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        + """
import datetime, json, os, sys
case = os.environ["CASE"]
endpoint = sys.argv[2]
head = "a" * 40
def run(name, sha=head, result="success"):
    return dict(path=".github/workflows/" + name, id=1, event="push",
                head_sha=sha, status="completed", conclusion=result)
if case == "error":
    sys.exit(1)
if endpoint.endswith("commits/main"):
    print("b"*40 if case == "moving" and os.path.exists("seen") else head)
    if case == "moving": open("seen","w").close()
elif "event=push" in endpoint and "head_sha="+head in endpoint:
    names = "tests.yml source-hygiene.yml pdf-integration.yml".split()
    runs = [run(name) for name in names]
    if case == "missing":
        runs[0]["head_sha"] = "b" * 40
    elif case == "pending":
        runs[0].update(status="queued", conclusion=None)
    else:
        runs[0]["conclusion"] = "success" if case in ("moving","night") else case
    print(json.dumps(dict(workflow_runs=runs)))
elif "event=schedule" in endpoint:
    night = run("nightly-full.yml")
    if case == "night": night["conclusion"] = "failure"
    night.update(event="schedule", created_at=datetime.datetime.now(datetime.UTC).isoformat())
    print(json.dumps(dict(workflow_runs=[night])))
elif "jobs?" in endpoint:
    print(2)
elif endpoint.endswith("jobs/2/logs"):
    print("FAILED tests/test_value.py::test_case[2] - details")
    print("FAIL tests/js/sample.test.js")
else:
    sys.exit(1)
""",
        encoding="utf-8",
        newline="\n",
    )
    # Route only the external CLI dependency through this interpreter. Windows
    # cannot execute a Python shebang; a batch shim would parse '&' in API URLs.
    launcher = tmp_path / "run_health.py"
    launcher.write_text(
        "import runpy, subprocess, sys\n"
        "real_run = subprocess.run\n"
        "def run(args, **kwargs):\n"
        "    assert args[0] == 'gh'\n"
        f"    return real_run([sys.executable, {str(gh)!r}, *args[1:]], **kwargs)\n"
        "subprocess.run = run\n"
        f"sys.argv = [{str(SCRIPT)!r}, '--dry-run']\n"
        f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n",
        encoding="utf-8",
    )
    for case in (
        "success",
        "failure",
        "missing",
        "cancelled",
        "pending",
        "moving",
        "night",
        "error",
    ):
        result = subprocess.run(
            [sys.executable, str(launcher)],
            env={
                **os.environ,
                "CASE": case,
                "PATH": str(tmp_path),
                "TMPDIR": str(tmp_path),
                "TEMP": str(tmp_path),
                "TMP": str(tmp_path),
            },
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert result.stdout, result.stderr
        data = json.loads(result.stdout)
        assert result.returncode == int(case != "success")
        assert data["healthy"] == (case == "success")
        if case != "error":
            assert data["commit"] == "a" * 40
        if case == "failure":
            assert data["failing_tests"] == [
                "tests/js/sample.test.js",
                "tests/test_value.py::test_case[2]",
            ]


def test_health_lock_contends_and_releases(tmp_path):
    """A second process fails closed while locked and succeeds after close."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("main_health", SCRIPT)
    health = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(health)
    lock_path = tmp_path / "assetutilities-main-health.lock"
    env = {
        **os.environ,
        "TMPDIR": str(tmp_path),
        "TEMP": str(tmp_path),
        "TMP": str(tmp_path),
        "PATH": str(tmp_path),
    }
    with lock_path.open("a+b") as lock:
        health.acquire_lock(lock)
        # Any API call proves the competing process got past the lock.
        probe = (
            "import runpy, sys\n"
            f"module = runpy.run_path({str(SCRIPT)!r})\n"
            "def unexpected_api(*args):\n"
            "    raise AssertionError('API reached while another process holds lock')\n"
            "module['main'].__globals__['api'] = unexpected_api\n"
            "sys.argv = ['main_health.py', '--dry-run']\n"
            "sys.exit(module['main']())\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert result.returncode == 1
        data = json.loads(result.stdout)
        assert data["commit"] is None
        assert data["healthy"] is False
        assert len(data["problems"]) == 1
        assert "verification error" in data["problems"][0]
    with lock_path.open("a+b") as lock:
        health.acquire_lock(lock)


def test_inaccessible_lock_reports_unhealthy(tmp_path):
    # A directory at the lock path denies opening even for privileged users.
    (tmp_path / "assetutilities-main-health.lock").mkdir()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dry-run"],
        env={**os.environ, "TMPDIR": str(tmp_path), "TEMP": str(tmp_path), "TMP": str(tmp_path)},
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["healthy"] is False
    assert report["commit"] is None
    assert len(report["problems"]) == 1
    assert "verification error" in report["problems"][0]
