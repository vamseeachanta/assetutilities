"""Tag checks use literal metadata and independent string concatenation."""

import importlib.util
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def validator():
    spec = importlib.util.spec_from_file_location(
        "validate_release", ROOT / "scripts/release/validate_release.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("version", ["1.2.3", "1.2.3rc1", "1.2.3.post1"])
def test_exact_tag_and_version(validator, tmp_path, version):
    """For each literal version, expected tag is the literal 'v' plus version."""
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
    assert validator.validate(tmp_path, "v" + version, tmp_path / "dist") == version


@pytest.mark.parametrize(
    "metadata",
    [
        "[project]\ndynamic = ['version']\n",
        "[project]\nversion = ''\n",
        "[project]\nversion = 123\n",
        "[project]\nversion = '1.2.3'\ndynamic = ['version']\n",
        "[project]\nversion = [\n",
        "[build-system]\nrequires = []\n",
        'project = "invalid"\n',
    ],
)
def test_invalid_or_dynamic_metadata_rejected(validator, tmp_path, metadata):
    (tmp_path / "pyproject.toml").write_text(metadata)
    with pytest.raises(ValueError):
        validator.validate(tmp_path, "v1.2.3", tmp_path / "dist")


def test_output_file_rejected(validator, tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    output = tmp_path / "dist"
    output.write_text("retained")
    with pytest.raises(ValueError):
        validator.validate(tmp_path, "v1.2.3", output)
    assert output.read_text() == "retained"


def test_missing_metadata_rejected(validator, tmp_path):
    with pytest.raises(ValueError):
        validator.validate(tmp_path, "v1.2.3", tmp_path / "dist")


# --- Built distribution checks (--built), refs #383 -------------------------

NAME = "demo_pkg"
VERSION = "1.2.3"
PREFIX = f"{NAME}-{VERSION}"
METADATA = f"Metadata-Version: 2.1\nName: demo-pkg\nVersion: {VERSION}\n\n".encode()


def _project(tmp_path, name="demo-pkg"):
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{VERSION}"\n'
    )
    output = tmp_path / "dist"
    output.mkdir()
    return output


def _wheel(output, members=None):
    if members is None:
        members = {f"{PREFIX}.dist-info/METADATA": METADATA}
    with zipfile.ZipFile(output / f"{PREFIX}-py3-none-any.whl", "w") as archive:
        archive.writestr(f"{NAME}/__init__.py", b"")
        for member, data in members.items():
            archive.writestr(member, data)


def _sdist(output, members=None):
    if members is None:
        members = {f"{PREFIX}/PKG-INFO": METADATA}
    with tarfile.open(output / f"{PREFIX}.tar.gz", "w:gz") as archive:
        for member, data in members.items():
            info = tarfile.TarInfo(member)
            if data is None:
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            elif isinstance(data, tuple):  # (link type, target)
                info.type, info.linkname = data
                archive.addfile(info)
            else:
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))


def _validate(validator, tmp_path):
    return validator.validate(tmp_path, "v" + VERSION, tmp_path / "dist", built=True)


def test_built_release_accepted(validator, tmp_path):
    output = _project(tmp_path, name="Demo.Pkg")  # normalized to demo_pkg
    _wheel(output)
    _sdist(output)
    (output / ".gitignore").write_text("*\n")
    assert _validate(validator, tmp_path) == VERSION


@pytest.mark.parametrize("missing", ["wheel", "sdist"])
def test_built_release_needs_wheel_and_sdist(validator, tmp_path, missing):
    output = _project(tmp_path)
    if missing != "wheel":
        _wheel(output)
    if missing != "sdist":
        _sdist(output)
    with pytest.raises(ValueError, match="both a wheel and a source"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize("stray", ["notes.txt", "other_pkg-1.2.3-py3-none-any.whl"])
def test_built_release_rejects_stray_file(validator, tmp_path, stray):
    output = _project(tmp_path)
    _wheel(output)
    _sdist(output)
    (output / stray).write_text("x")
    with pytest.raises(ValueError, match="unexpected release file"):
        _validate(validator, tmp_path)


def test_built_release_rejects_symlink_entry(validator, tmp_path):
    output = _project(tmp_path)
    _wheel(output)
    _sdist(output)
    (output / "link").symlink_to(output / f"{PREFIX}.tar.gz")
    with pytest.raises(ValueError, match="unexpected entry"):
        _validate(validator, tmp_path)


def test_built_release_requires_project_name(validator, tmp_path):
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{VERSION}"\n')
    (tmp_path / "dist").mkdir()
    with pytest.raises(ValueError, match="project.name"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize(
    "metadata",
    [
        METADATA.replace(VERSION.encode(), b"1.2.4"),
        METADATA.replace(b"demo-pkg", b"other-pkg"),
        b"Name: demo-pkg\n" + METADATA,
        b"Name: demo-pkg\n\n",
    ],
    ids=["version", "name", "two-names", "no-version"],
)
@pytest.mark.parametrize("archive", ["wheel", "sdist"])
def test_built_release_rejects_mismatched_metadata(validator, tmp_path, metadata, archive):
    output = _project(tmp_path)
    if archive == "wheel":
        _wheel(output, {f"{PREFIX}.dist-info/METADATA": metadata})
        _sdist(output)
    else:
        _wheel(output)
        _sdist(output, {f"{PREFIX}/PKG-INFO": metadata})
    with pytest.raises(ValueError, match="metadata does not match"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize(
    "members",
    [
        {},
        {f"{NAME}-9.9.9.dist-info/METADATA": METADATA},
        {
            f"{PREFIX}.dist-info/METADATA": METADATA,
            "other-1.0.dist-info/METADATA": METADATA,
        },
    ],
    ids=["none", "wrong-version", "two"],
)
def test_built_wheel_needs_one_matching_metadata(validator, tmp_path, members):
    output = _project(tmp_path)
    _wheel(output, members)
    _sdist(output)
    with pytest.raises(ValueError, match="METADATA"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize(
    "members",
    [
        {},
        {f"{PREFIX}/sub/PKG-INFO": METADATA},
        {f"{PREFIX}/PKG-INFO": None},
        {f"{PREFIX}/PKG-INFO": (tarfile.SYMTYPE, "setup.py")},
    ],
    ids=["none", "nested", "directory", "symlink"],
)
def test_built_sdist_needs_one_regular_pkg_info(validator, tmp_path, members):
    output = _project(tmp_path)
    _wheel(output)
    _sdist(output, members)
    with pytest.raises(ValueError, match="PKG-INFO"):
        _validate(validator, tmp_path)


def test_built_sdist_rejects_duplicate_pkg_info(validator, tmp_path):
    output = _project(tmp_path)
    _wheel(output)
    path = output / f"{PREFIX}.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for _ in range(2):
            info = tarfile.TarInfo(f"{PREFIX}/PKG-INFO")
            info.size = len(METADATA)
            archive.addfile(info, io.BytesIO(METADATA))
    with pytest.raises(ValueError, match="one regular root PKG-INFO"):
        _validate(validator, tmp_path)


def test_main_reports_corrupt_wheel(validator, tmp_path, monkeypatch, capsys):
    output = _project(tmp_path)
    (output / f"{PREFIX}-py3-none-any.whl").write_bytes(b"not a zip")
    _sdist(output)
    monkeypatch.setattr(
        "sys.argv",
        ["validate_release.py", str(tmp_path), "v" + VERSION, str(output), "--built"],
    )
    assert validator.main() == 1
    assert "Release validation failed" in capsys.readouterr().err
