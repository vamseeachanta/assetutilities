"""Exercise the reusable Bash helper without contacting a package index."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "scripts/release/build.sh"


@pytest.fixture
def release_case(tmp_path):
    """Synthetic metadata: tag = 'v' + '1.2.3', hence expected v1.2.3."""
    project = tmp_path / "sample package"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        '[project]\nname = "sample-package"\nversion = "1.2.3"\n',
        encoding="utf-8",
        newline="\n",
    )
    fake_uv = tmp_path / "fake uv"
    fake_uv.write_text(
        f"#!{Path(sys.executable).as_posix()}\n"
        "import json, os, pathlib, sys\n"
        "with open(os.environ['CALLS'], 'a', encoding='utf-8', newline='\\n') as stream:\n"
        "    stream.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if os.environ.get('FAIL_BUILD') and sys.argv[1] == 'build':\n"
        "    sys.exit(7)\n"
        "if os.environ.get('FAIL_CHECK') and sys.argv[1] == 'run':\n"
        "    sys.exit(8)\n"
        "if sys.argv[1] == 'build':\n"
        "    output = pathlib.Path(sys.argv[sys.argv.index('--out-dir') + 1])\n"
        """    import io, tarfile, zipfile
    fault = os.environ.get("ARCHIVE_FAULT")
    prefix = "sample_package-1.2.3"
    metadata = b"Name: sample-package\\nVersion: 1.2.3\\n"
    if fault != "missing-wheel":
        wheel = prefix if fault != "filename" else "sample_package-1.2.4"
        with zipfile.ZipFile(output / (wheel + "-py3-none-any.whl"), "w") as archive:
            body = metadata
            if fault == "name":
                body = body.replace(b"sample-package", b"other")
            if fault == "version":
                body = body.replace(b"1.2.3", b"1.2.4")
            if fault == "duplicate":
                body += b"Version: 1.2.3\\n"
            archive.writestr(prefix + ".dist-info/METADATA", body)
            if fault == "ambiguous":
                archive.writestr("other-1.2.3.dist-info/METADATA", body)
    if fault != "missing-source":
        with tarfile.open(output / (prefix + ".tar.gz"), "w:gz") as archive:
            body = metadata if fault != "source" else metadata.replace(b"1.2.3", b"1.2.4")
            member = tarfile.TarInfo(prefix + "/PKG-INFO")
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    if fault == "extra":
        (output / "local.txt").write_text("retain")
""",
        encoding="utf-8",
        newline="\n",
    )
    fake_uv.chmod(0o755)
    env = dict(
        os.environ,
        PYTHON=sys.executable,
        UV=str(fake_uv),
        CALLS=str(tmp_path / "calls"),
    )
    return project, tmp_path / "fresh output", env


def run_build(case, tag="v1.2.3", **changes):
    project, output, env = case
    return subprocess.run(
        ["bash", str(BUILD), str(project), str(output), tag],
        text=True,
        encoding="utf-8",
        capture_output=True,
        env=dict(env, **changes),
        check=False,
    )


def test_builds_then_checks_both_distributions(release_case):
    """Expect build then strict Twine validation, with no upload invocation."""
    project, output, env = release_case
    result = run_build(release_case)
    assert result.returncode == 0, result.stderr
    calls = [
        json.loads(line)
        for line in Path(env["CALLS"]).read_text(encoding="utf-8").splitlines()
    ]
    assert calls == [
        ["build", "--no-sources", "--out-dir", str(output), str(project)],
        [
            "run",
            "--no-project",
            "--with",
            "twine",
            "python",
            "-m",
            "twine",
            "check",
            "--strict",
            f"{output}/sample_package-1.2.3-py3-none-any.whl",
            f"{output}/sample_package-1.2.3.tar.gz",
        ],
    ]


@pytest.mark.parametrize("tag", ["v1.2.4", "1.2.3", "main", "v1.2.3; false"])
def test_wrong_tag_prevents_build(release_case, tag):
    assert run_build(release_case, tag).returncode != 0
    assert not Path(release_case[2]["CALLS"]).exists()
    assert not release_case[1].exists()


def test_stale_output_prevents_build_without_deleting_data(release_case):
    output = release_case[1]
    output.mkdir()
    previous = output / "previous.whl"
    previous.write_text("retained", encoding="utf-8", newline="\n")
    assert run_build(release_case).returncode != 0
    assert previous.read_text(encoding="utf-8") == "retained"
    assert not Path(release_case[2]["CALLS"]).exists()


def test_build_failure_stops_before_metadata_check(release_case):
    result = run_build(release_case, FAIL_BUILD="1")
    assert result.returncode == 7
    calls = Path(release_case[2]["CALLS"]).read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1


def test_missing_arguments_has_usage():
    result = subprocess.run(
        ["bash", str(BUILD)],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Usage:" in result.stderr


def test_metadata_check_failure_is_propagated(release_case):
    """A failed strict check returns failure while retaining built artifacts."""
    result = run_build(release_case, FAIL_CHECK="1")
    assert result.returncode == 8
    assert len(list(release_case[1].glob("*.whl"))) == 1
    assert len(list(release_case[1].glob("*.tar.gz"))) == 1
    assert (
        len(Path(release_case[2]["CALLS"]).read_text(encoding="utf-8").splitlines())
        == 2
    )


def test_existing_empty_output_is_allowed(release_case):
    release_case[1].mkdir()
    result = run_build(release_case)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "fault",
    [
        "missing-wheel",
        "missing-source",
        "filename",
        "name",
        "version",
        "duplicate",
        "ambiguous",
        "source",
        "extra",
    ],
)
def test_build_rejects_inconsistent_outputs_even_when_twine_passes(release_case, fault):
    result = run_build(release_case, ARCHIVE_FAULT=fault)
    assert result.returncode == 1
    assert "Release validation failed" in result.stderr
    assert "Traceback" not in result.stderr
    if fault == "extra":
        assert (release_case[1] / "local.txt").read_text() == "retain"
