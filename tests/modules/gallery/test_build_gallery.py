"""Gallery contracts and independent arithmetic on synthetic examples."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath

import pytest

from tests.gallery_checks import (
    check_additional_calculations,
    check_fatigue,
    check_pipeline,
    check_units,
)

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/build_gallery.py"
BUILD_ENV = {"SOURCE_DATE_EPOCH": "0", "GITHUB_SHA": "a" * 40}
PAGES = {
    "index",
    "pipeline_dnv",
    "scr_fatigue",
    "units_traceability",
    "workflow_envelope",
    "visualization_templates",
    "riser_viv",
    "wellhead_fatigue",
    "lifecycle_cost",
}


@pytest.fixture(scope="module")
def gallery():
    spec = importlib.util.spec_from_file_location("gallery", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Results(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.active = False
        self.value = ""
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.active = dict(attrs).get("id") == "results"

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.value += data


def write_utf8(path, text):
    with path.open("w", encoding="utf-8", newline="\n") as output:
        output.write(text)


def source_status(root):
    """Capture Git state and tracked or untracked nonignored source bytes."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    status = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=root, env=env
    )
    diff = subprocess.check_output(["git", "diff", "--binary"], cwd=root, env=env)
    head = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "HEAD"],
        cwd=root,
        env=env,
        check=False,
        capture_output=True,
    ).stdout
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        env=env,
    ).split(b"\0")
    fingerprints = []
    for name in sorted(set(names) - {b""}):
        path = root / os.fsdecode(name)
        data = None
        if path.is_symlink():
            data = os.fsencode(os.readlink(path))
        elif path.is_file():
            data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest() if data is not None else None
        fingerprints.append((name, digest))
    return status, diff, head, fingerprints


@pytest.fixture(
    scope="module",
    # The CLI build and two source snapshots took up to 7.46 s on GitHub.
    params=["in-process", pytest.param("cli", marks=pytest.mark.slow)],
)
def built(request, tmp_path_factory):
    if request.param == "in-process":
        out, _ = request.getfixturevalue("rendered_gallery")
        return out

    out = tmp_path_factory.mktemp("gallery")
    before = source_status(ROOT)
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    env.update(BUILD_ENV)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", str(out)],
        cwd=out,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr
    assert source_status(ROOT) == before
    return out


def payload(out, name):
    return json.loads(Results((out / f"{name}.html").read_text(encoding="utf-8")).value)


def test_complete_self_contained_gallery(built, gallery):
    assert {p.stem for p in built.glob("*.html")} == PAGES
    for page in built.glob("*.html"):
        html = page.read_text(encoding="utf-8")
        for marker in ("Provenance", "Caveats", "Input echo", "Code references"):
            assert marker in html, (page.name, marker)
        assert "1970-01-01" in html
        assert "a" * 40 in html
        gallery.check_self_contained(html)
    for name in ("pipeline_dnv", "scr_fatigue"):
        html = (built / f"{name}.html").read_text(encoding="utf-8")
        assert "screening_status" in html
        assert "PASS" in html and "FAIL" in html
        assert "NOT_EVALUATED" in html


@pytest.mark.parametrize(
    "html",
    [
        '<script SRC="https://example.org/a.js"></script>',
        "<link href='//example.org/a.css' rel='stylesheet'>",
        '<img src="https://example.org/a.png">',
        '<script src="local.js"></script>',
        '<iframe src="https://example.org"></iframe>',
        '<style>@import "https://example.org/a.css";</style>',
        "cdn.plot.ly",
        "plotly-latest",
    ],
)
def test_external_dependencies_rejected(gallery, html):
    with pytest.raises(ValueError):
        gallery.check_self_contained(html)


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("caveats", "", "Every page requires caveats"),
        ("caveats", " \t", "Every page requires caveats"),
        ("references", [], "Every page requires code references"),
        ("inputs", {}, "Every page requires input echo"),
    ],
)
def test_missing_evidence_rejected(gallery, field, value, message):
    args = {
        "title": "Example",
        "inputs": {"synthetic": True},
        "results": {},
        "caveats": "Synthetic only",
        "references": [gallery.pipeline.burst_pressure_capacity],
    }
    args[field] = value
    with pytest.raises(ValueError, match=f"^{message}$"):
        gallery.render_page(gallery.Page(**args), {"git_sha": "unknown"})


def test_no_caveats_cli_fails(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", str(tmp_path), "--_selftest-no-caveats"],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "requires caveats" in result.stderr
    assert not list(tmp_path.glob("*.html"))


def test_pipeline_discloses_simplified_expressions(built):
    html = (built / "pipeline_dnv.html").read_text(encoding="utf-8")
    guide = (ROOT / "docs/api/gallery-guide.md").read_text(encoding="utf-8")
    from assetutilities.calculations import pipeline_dnv

    for text in (html, guide, pipeline_dnv.__doc__):
        assert "assumed" in text.lower()
        assert all(clause in text for clause in ("D201", "D202", "D605"))
    for text in (html, guide):
        assert "library-simplified" in text
        assert "equation comparisons are assumed" in text
        assert "burst and combined-loading" in text
    for row in payload(built, "pipeline_dnv")["containment"]:
        assert "library-simplified burst" in row["basis"]


def test_code_links_use_posix_paths(gallery, monkeypatch):
    class WindowsSourcePath(PureWindowsPath):
        def resolve(self):
            return self

    monkeypatch.setattr(gallery, "Path", WindowsSourcePath)
    monkeypatch.setattr(gallery, "ROOT", PureWindowsPath("."))
    monkeypatch.setattr(
        gallery.inspect, "getsourcefile", lambda _: "src/calculations/example.py"
    )
    evidence = {"repository": "example/library", "git_sha": "a" * 40}
    html = gallery.code_links([gallery.lifecycle_cost.net_present_value], evidence)
    assert "/src/calculations/example.py#L" in html
    assert "\\" not in html


def test_workflow_input_echo_is_utf8(gallery, monkeypatch, tmp_path):
    import yaml

    from assetutilities.workflow_api import runner

    original_read = Path.read_text

    def locale_read(path, encoding=None, errors=None):
        return original_read(path, encoding=encoding or "cp1252", errors=errors)

    row = runner.resolve_registry_row("visualization").copy()
    expected = runner.resolve_example_path(row["input"]).read_text(encoding="utf-8")
    expected += "\n# Synthetic label: · ×\n"
    row["input"] = "registered-input.yml"
    write_utf8(tmp_path / row["input"], expected)
    registry = tmp_path / "docs/registry/workflows.yaml"
    registry.parent.mkdir(parents=True)
    write_utf8(registry, yaml.safe_dump({"workflows": [row]}))
    monkeypatch.setattr(runner, "_repo_root", lambda: tmp_path)
    monkeypatch.setattr(Path, "read_text", locale_read)
    echo = gallery.workflow_page().inputs["yaml"]
    assert echo == expected
    assert yaml.safe_load(echo) == runner.build_cfg(row, None)


@pytest.fixture(scope="module")
def rendered_gallery(gallery, tmp_path_factory):
    """Share one in-process build across the page and file encoding checks."""
    out = tmp_path_factory.mktemp("rendered-gallery")
    original_open = Path.open
    writes = []

    def record_open(path, *args, **kwargs):
        if path.parent == out and path.suffix == ".html":
            writes.append(kwargs)
        return original_open(path, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        for key, value in BUILD_ENV.items():
            patch.setenv(key, value)
        patch.setattr(Path, "open", record_open)
        gallery.build(out)
    return out, writes


def test_gallery_writes_utf8_and_lf(rendered_gallery):
    out, writes = rendered_gallery
    assert len(writes) == len(PAGES)
    assert all(w.get("encoding") == "utf-8" for w in writes)
    assert all(w.get("newline") == "\n" for w in writes)
    for page in out.glob("*.html"):
        data = page.read_bytes()
        assert b"\r" not in data
        assert "·" in data.decode("utf-8")


def test_source_status_detects_untracked_output(tmp_path):
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    subprocess.run(["git", "init", "-q", str(tmp_path)], env=env, check=True)
    before = source_status(tmp_path)
    write_utf8(tmp_path / "unexpected.txt", "synthetic output")
    assert source_status(tmp_path) != before
    assert b"?? unexpected.txt" in source_status(tmp_path)[0]


def test_source_status_detects_changes_to_an_already_dirty_file(tmp_path):
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    subprocess.run(["git", "init", "-q", str(tmp_path)], env=env, check=True)
    source = tmp_path / "source.txt"
    write_utf8(source, "initial")
    subprocess.run(["git", "add", "source.txt"], cwd=tmp_path, env=env, check=True)
    write_utf8(source, "first edit")
    before = source_status(tmp_path)
    write_utf8(source, "second edit")
    assert source_status(tmp_path) != before


def test_source_status_detects_changes_to_an_existing_untracked_file(tmp_path):
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    subprocess.run(["git", "init", "-q", str(tmp_path)], env=env, check=True)
    source = tmp_path / "unexpected.txt"
    write_utf8(source, "initial")
    before = source_status(tmp_path)
    write_utf8(source, "changed")
    assert source_status(tmp_path) != before


def test_git_output_ignores_inherited_bindings(gallery, monkeypatch):
    expected = gallery.git_output("rev-parse", "HEAD")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        monkeypatch.setenv(key, "missing-git-directory")
    assert gallery.git_output("rev-parse", "HEAD") == expected


def test_cli_clears_bindings_for_workflow_provenance(gallery, monkeypatch, tmp_path):
    expected = gallery.git_output("rev-parse", "HEAD")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        monkeypatch.setenv(key, "missing-git-directory")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--out", str(tmp_path)])
    gallery.main()
    result = payload(tmp_path, "workflow_envelope")
    assert result["provenance"]["code_version"]["git_sha"] == expected


def test_lifecycle_cost_designation(gallery):
    guide = (ROOT / "docs/api/gallery-guide.md").read_text(encoding="utf-8")
    for text in (gallery.cost_page().method, guide):
        assert "ISO 15663-2:2001" in text
        assert "BS 15663-2 (2001)" not in text


def test_low_kc_damage_requires_qualified_soil_coefficient(built):
    result = payload(built, "scr_fatigue")
    assert result["damage"][0] == pytest.approx(0.1)
    assert str(result["damage"][1]).startswith("NOT_EVALUATED:")


def test_pipeline_hand_calculation(built):
    check_pipeline(payload(built, "pipeline_dnv"))


def test_fatigue_hand_calculation(built):
    check_fatigue(payload(built, "scr_fatigue"))


def test_units_hand_calculation(built):
    check_units(payload(built, "units_traceability"))


def test_workflow_is_real_and_unchecked(built):
    result = payload(built, "workflow_envelope")
    assert result["status"] == "ok"
    assert result["determinism"]["reproducible"] is None
    assert len(result["provenance"]["input_hash"]) == 64
    outputs = result["result"]["outputs"]
    assert outputs and all(o["size"] > 0 and len(o["sha256"]) == 64 for o in outputs)
    assert all(
        set(o) == {"basename", "relative_path", "sha256", "size"} for o in outputs
    )
    assert all(o["relative_path"].startswith("Plot/") for o in outputs)


def test_workflow_error_fails_closed(gallery, monkeypatch):
    from assetutilities.workflow_api.envelope import ResultEnvelope

    monkeypatch.setattr(
        gallery,
        "run_workflow",
        lambda **_: ResultEnvelope(
            workflow_id="visualization",
            status="error",
            result={},
            provenance={},
            determinism={},
            warnings=["Synthetic error"],
        ),
    )
    with pytest.raises(ValueError, match="workflow"):
        gallery.workflow_page()


def test_additional_calculations_by_hand(built):
    check_additional_calculations(
        payload(built, "riser_viv"),
        payload(built, "wellhead_fatigue"),
        payload(built, "lifecycle_cost"),
    )


def test_template_gallery_has_embedded_images(built):
    html = (built / "visualization_templates.html").read_text(encoding="utf-8")
    assert html.count("data:image/png;base64,") >= 3
    assert "Plotly.newPlot" in html


def test_ci_build_order():
    """Build HTML after MkDocs (which clears its destination), before upload."""
    import yaml

    for filename, job in (("pages.yml", "build"), ("docs.yml", "docs")):
        config = yaml.safe_load(
            (ROOT / ".github/workflows" / filename).read_text(encoding="utf-8")
        )
        events = config.get("on", config.get(True))
        for event in ("push", "pull_request"):
            if event in events:
                assert "scripts/build_gallery.py" in events[event]["paths"]
        steps = config["jobs"][job]["steps"]
        docs = next(i for i, s in enumerate(steps) if s.get("name") == "Build docs")
        build = next(
            i for i, s in enumerate(steps) if "build_gallery.py" in s.get("run", "")
        )
        assert docs < build
        if filename == "pages.yml":
            upload = next(
                i
                for i, s in enumerate(steps)
                if "upload-pages-artifact" in s.get("uses", "")
            )
            assert build < upload


def test_gallery_points_to_moved_calculation(gallery):
    evidence = {"repository": "example/library", "git_sha": "a" * 40}
    html = gallery.code_links([gallery.riser_viv.strouhal_frequency], evidence)
    assert "vamseeachanta/digitalmodel/blob/" in html
    assert "/src/digitalmodel/subsea/viv_analysis/riser.py#L" in html


@pytest.mark.parametrize("exported", [False, True])
def test_engine_links_use_the_source_revision(gallery, tmp_path, exported):
    # A different engine checkout has the same names at different lines.
    path = "src/digitalmodel/subsea/pipeline/simplified_checks.py"
    source = tmp_path / path
    source.parent.mkdir(parents=True)
    write_utf8(
        source,
        "\n\ndef von_mises_equivalent_stress(): pass\n\ndef buckle_arrest_capacity(): pass\n",
    )

    def git(*args):
        return gallery.git_output("-C", str(tmp_path), *args)

    spec = importlib.util.spec_from_file_location(
        "digitalmodel.subsea.pipeline.simplified_checks", source
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    refs = [module.von_mises_equivalent_stress, module.buckle_arrest_capacity]
    evidence = {"repository": "example/library", "git_sha": "a" * 40}
    if exported:
        revision = "b" * 40
        write_utf8(tmp_path / "REVISION", revision + "\n")
    else:
        git("init", "-q")
        commit = ("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-q")
        git(*commit, "--allow-empty", "-m", "Initial")
        # An untracked source has no diff against HEAD, but no line link either.
        assert "#L" not in gallery.code_links(refs, evidence)
        git("add", path)
        git(*commit, "-m", "Example")
        revision = git("rev-parse", "HEAD")

    html = gallery.code_links(refs, evidence)
    for line in (3, 5):
        assert f"/digitalmodel/blob/{revision}/{path}#L{line}'" in html

    if exported:
        write_utf8(tmp_path / "REVISION", "unknown")
    else:
        write_utf8(source, "\n" + source.read_text(encoding="utf-8"))
        assert "#L" not in gallery.code_links(refs, evidence)
        git("add", path)  # No unstaged diff remains, but HEAD still has the old lines.
    assert "#L" not in gallery.code_links(refs, evidence)


def test_viv_gallery_cites_the_implementation(gallery):
    method = gallery.riser_page().method
    assert "digitalmodel.subsea.viv_analysis.riser" in method
    assert "Strouhal (1878)" in method
    assert "riser_viv.py" not in method
