"""Tag checks use literal metadata and independent string concatenation."""

import importlib.util
import io
import json
import os
import stat
import tarfile
import tomllib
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
        "[project]\nversion = nan\n",
        "[project]\nname = 'demo-pkg'\n",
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
        archive.writestr(_zip_member(f"{NAME}/__init__.py"), b"")
        for member, data in members.items():
            if isinstance(member, str):
                member = _zip_member(member)
            archive.writestr(member, data)


def _sdist(output, members=None):
    if members is None:
        members = {f"{PREFIX}/PKG-INFO": METADATA}
    with tarfile.open(output / f"{PREFIX}.tar.gz", "w:gz") as archive:
        pairs = members.items() if isinstance(members, dict) else members
        for member, data in pairs:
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


OTHER = METADATA.replace(b"demo-pkg", b"other-pkg")


@pytest.mark.parametrize(
    "members",
    [
        # Each case lets extraction replace the checked PKG-INFO.
        [
            (f"{PREFIX}/PKG-INFO", METADATA),
            (f"{PREFIX}/alias", (tarfile.SYMTYPE, ".")),
            (f"{PREFIX}/alias/PKG-INFO", OTHER),
        ],
        [
            (f"{PREFIX}/PKG-INFO", METADATA),
            (f"{PREFIX}/alias", (tarfile.LNKTYPE, f"{PREFIX}/PKG-INFO")),
            (f"{PREFIX}/alias", OTHER),
        ],
        [(f"{PREFIX}/PKG-INFO", METADATA), (f"{PREFIX}/sub/../PKG-INFO", OTHER)],
        [(f"{PREFIX}/PKG-INFO", METADATA), (f"{PREFIX}/./PKG-INFO", OTHER)],
        [(f"{PREFIX}/PKG-INFO", METADATA), (f"{PREFIX}//PKG-INFO", OTHER)],
        [(f"{PREFIX}/PKG-INFO", METADATA), (f"{PREFIX}/sub\\..\\PKG-INFO", OTHER)],
        [(f"{PREFIX}/PKG-INFO", METADATA), ("other-1.0/setup.py", b"")],
        [(f"{PREFIX}/PKG-INFO", METADATA), (f"/{PREFIX}/setup.py", b"")],
        [(f"{PREFIX}/PKG-INFO", METADATA), (f"{PREFIX}/pipe", (tarfile.FIFOTYPE, ""))],
        [(PREFIX, b""), (f"{PREFIX}/PKG-INFO", METADATA)],
    ],
    ids=[
        "symlink-alias",
        "hardlink-alias",
        "parent-segment",
        "dot-segment",
        "empty-segment",
        "backslash",
        "outside-root",
        "absolute",
        "fifo",
        "root-is-file",
    ],
)
def test_built_sdist_rejects_unsafe_members(validator, tmp_path, members):
    output = _project(tmp_path)
    _wheel(output)
    _sdist(output, members)
    with pytest.raises(ValueError, match=PREFIX):
        _validate(validator, tmp_path)


@pytest.mark.parametrize("root_entry", [True, False], ids=["root-dir", "no-root-entry"])
def test_built_sdist_ordinary_members_pass(validator, tmp_path, root_entry):
    members = [(PREFIX, None)] if root_entry else []
    members += [
        (f"{PREFIX}/src", None),
        (f"{PREFIX}/src/demo pkg~(1).py", b""),
        (f"{PREFIX}/PKG-INFO", METADATA),
    ]
    output = _project(tmp_path)
    _wheel(output)
    _sdist(output, members)
    assert _validate(validator, tmp_path) == VERSION
    target = tmp_path / "extracted"
    with tarfile.open(output / f"{PREFIX}.tar.gz") as archive:
        archive.extractall(target, filter="data")
    assert (target / PREFIX / "PKG-INFO").read_bytes() == METADATA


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


# --- Input checks before any build or archive read, refs #383 ---------------


@pytest.mark.parametrize(
    "version", ["1.2.3 ", " 1.2.3", "1.2\t3", "1/2.3", "..", "1\\2", "../1.2.3"]
)
def test_padded_or_path_like_version_rejected(validator, tmp_path, version):
    """The version becomes part of output file names, so it must be one plain segment."""
    # json.dumps gives a valid TOML basic string; a raw "1\2" would be a TOML
    # syntax error and pass without reaching the version check.
    text = f"[project]\nversion = {json.dumps(version)}\n"
    assert tomllib.loads(text)["project"]["version"] == version
    (tmp_path / "pyproject.toml").write_text(text)
    with pytest.raises(ValueError, match="project.version"):
        validator.validate(tmp_path, "v" + version, tmp_path / "dist")


@pytest.mark.parametrize("target_exists", [True, False])
def test_symlinked_output_rejected(validator, tmp_path, target_exists):
    """A link, even a dangling one, would send the build to another directory."""
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    target = tmp_path / "elsewhere"
    if target_exists:
        target.mkdir()
    output = tmp_path / "dist"
    output.symlink_to(target, target_is_directory=True)
    for built in (False, True):
        with pytest.raises(ValueError, match="symbolic link"):
            validator.validate(tmp_path, "v1.2.3", output, built=built)
    assert target.exists() == target_exists


@pytest.mark.parametrize(
    "name", ["", " ", "demo pkg", "../demo", "demo/pkg", "-demo", "demo.", "demo\n"]
)
def test_built_release_rejects_invalid_project_name(validator, tmp_path, name):
    # json.dumps gives a valid TOML basic string for these names.
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = {json.dumps(name)}\nversion = "{VERSION}"\n'
    )
    (tmp_path / "dist").mkdir()
    with pytest.raises(ValueError, match="valid project.name"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize("name", ["a", "A1", "demo-pkg", "Demo.Pkg", "demo__pkg"])
def test_built_release_accepts_pep508_project_name(validator, tmp_path, name):
    output = _project(tmp_path, name=name)
    normalized = validator._distribution_name(name)
    prefix = f"{normalized}-{VERSION}"
    metadata = METADATA.replace(b"demo-pkg", name.encode())
    with zipfile.ZipFile(output / f"{prefix}-py3-none-any.whl", "w") as archive:
        archive.writestr(f"{prefix}.dist-info/METADATA", metadata)
    with tarfile.open(output / f"{prefix}.tar.gz", "w:gz") as archive:
        info = tarfile.TarInfo(f"{prefix}/PKG-INFO")
        info.size = len(metadata)
        archive.addfile(info, io.BytesIO(metadata))
    assert _validate(validator, tmp_path) == VERSION


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_built_release_needs_output_directory(validator, tmp_path, kind):
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "demo-pkg"\nversion = "{VERSION}"\n'
    )
    if kind == "file":
        (tmp_path / "dist").write_text("retained")
    with pytest.raises(ValueError, match="existing directory"):
        _validate(validator, tmp_path)


def _zip_member(name, mode=None):
    # ZipInfo turns os.sep into "/" on Windows; keep the spelling under test.
    info = zipfile.ZipInfo(name)
    info.filename = info.orig_filename = name
    if mode is not None:
        info.external_attr = mode << 16
    return info


def _stored_names(output):
    with zipfile.ZipFile(output / f"{PREFIX}-py3-none-any.whl") as archive:
        return {info.orig_filename for info in archive.infolist()}


@pytest.mark.parametrize(
    "mode",
    [stat.S_IFDIR | 0o755, stat.S_IFLNK | 0o777, stat.S_IFIFO | 0o644],
    ids=["directory", "symlink", "fifo"],
)
def test_built_wheel_metadata_must_be_regular(validator, tmp_path, mode):
    output = _project(tmp_path)
    _sdist(output)
    with zipfile.ZipFile(output / f"{PREFIX}-py3-none-any.whl", "w") as archive:
        archive.writestr(_zip_member(f"{PREFIX}.dist-info/METADATA", mode), METADATA)
    with pytest.raises(ValueError, match="regular file"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize(
    "name",
    [
        "/abs.txt",
        "//host/share/x.txt",
        "C:x.txt",
        "C:/x.txt",
        f"{NAME}\\x.txt",
        "../x.txt",
        f"{NAME}/../x.txt",
        f"./{NAME}/x.txt",
        f"{NAME}//x.txt",
        f"{PREFIX}.dist-info/METADATA/notes.txt",
        f"{PREFIX}.dist-info",
        f"{PREFIX}.dist-info/metadata",
        f"{PREFIX.upper()}.DIST-INFO/METADATA",
    ],
)
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_built_wheel_rejects_unsafe_members(validator, tmp_path, name, before):
    other = {name: b"x"}
    canonical = {f"{PREFIX}.dist-info/METADATA": METADATA}
    output = _project(tmp_path)
    _wheel(output, {**other, **canonical} if before else {**canonical, **other})
    assert name in _stored_names(output)
    _sdist(output)
    with pytest.raises(ValueError, match="wheel member"):
        _validate(validator, tmp_path)


@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_built_wheel_rejects_backslash_with_windows_separator(
    validator, tmp_path, monkeypatch, before
):
    name = f"{NAME}\\x.txt"
    canonical = {f"{PREFIX}.dist-info/METADATA": METADATA}
    output = _project(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "sep", "\\")  # what ZipInfo sees on Windows
        members = {name: b"x", **canonical} if before else {**canonical, name: b"x"}
        _wheel(output, members)
    assert name in _stored_names(output)
    _sdist(output)
    with pytest.raises(ValueError, match="wheel member"):
        _validate(validator, tmp_path)


def test_built_wheel_ordinary_members_pass(validator, tmp_path):
    output = _project(tmp_path)
    _wheel(
        output,
        {
            _zip_member(f"{PREFIX}.dist-info/", stat.S_IFDIR | 0o755): b"",
            f"{PREFIX}.dist-info/licenses/LICENSE": b"MIT",
            f"{NAME}/demo pkg~(1).py": b"",
            _zip_member(f"{PREFIX}.dist-info/METADATA", stat.S_IFREG | 0o644): METADATA,
        },
    )
    _sdist(output)
    assert _validate(validator, tmp_path) == VERSION
    target = tmp_path / "extracted"
    with zipfile.ZipFile(output / f"{PREFIX}-py3-none-any.whl") as archive:
        archive.extractall(target)
    assert (target / f"{PREFIX}.dist-info" / "METADATA").read_bytes() == METADATA


@pytest.mark.parametrize(
    "name",
    [
        f"{PREFIX}/pkg-info",
        f"{PREFIX}/PKG-\u0131NFO",  # dotless i upper-cases to I
        f"{PREFIX}/PKG-INFO.",  # Windows drops a trailing dot or space
        f"{PREFIX}/PKG-INFO ",
        f"{PREFIX}/PKG-INFO/notes.txt",
        f"{PREFIX}/pkg-info/notes.txt",
        # NTFS opens the main stream of PKG-INFO for these (#383 follow-up).
        f"{PREFIX}/PKG-INFO::$DATA",
        f"{PREFIX}/PKG-INFO.::$DATA",
        f"{PREFIX}/pkg-info::$data",
        f"{PREFIX}/PKG-INFO:extra",
    ],
)
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_built_sdist_rejects_pkg_info_variants(validator, tmp_path, name, before):
    """A variant of root PKG-INFO, or a child under it, blocks or replaces it."""
    other = [(name, OTHER)]
    canonical = [(f"{PREFIX}/PKG-INFO", METADATA)]
    output = _project(tmp_path)
    _wheel(output)
    _sdist(output, other + canonical if before else canonical + other)
    with pytest.raises(ValueError, match="PKG-INFO"):
        _validate(validator, tmp_path)


def test_built_wheel_colon_inside_name_passes(validator, tmp_path):
    """Only a colon at index 1 is a drive; later colons are not refused."""
    output = _project(tmp_path)
    _wheel(
        output,
        {f"{NAME}/a:b.py": b"", f"{PREFIX}.dist-info/METADATA": METADATA},
    )
    _sdist(output)
    assert _validate(validator, tmp_path) == VERSION


@pytest.mark.parametrize("name", ["PKG-INFO", "pkg-info::$DATA", ":", "", "/", "..."])
def test_path_key_unusual_names(validator, name):
    """The key is a str for every str; stream text after ":" is dropped."""
    key = validator._path_key(name)
    assert isinstance(key, str)
    assert ":" not in key


def test_built_sdist_nested_pkg_info_passes(validator, tmp_path):
    output = _project(tmp_path)
    _wheel(output)
    _sdist(
        output,
        [
            (f"{PREFIX}/PKG-INFO", METADATA),
            (f"{PREFIX}/src/demo_pkg.egg-info/PKG-INFO", METADATA),
            (f"{PREFIX}/docs/pkg-info.txt", b""),
        ],
    )
    assert _validate(validator, tmp_path) == VERSION


@pytest.mark.parametrize(
    "name",
    [
        f"{PREFIX}.dist-info/METADATA.",
        f"{PREFIX}.dist-info/METADATA ",
        f"{PREFIX}.dist-info./METADATA",
        f"{PREFIX}.dist-info.",
        f"{PREFIX}.d\u0131st-info/METADATA",
        f"{PREFIX}.dist-info/METADATA./notes.txt",
        # Windows ntpath takes any first character before ":" as a drive.
        f"1:{PREFIX}.dist-info",
        f"1:/{PREFIX}.dist-info/METADATA/notes.txt",
        f"\u00e9:{PREFIX}.dist-info",
        f"_:/{PREFIX}.dist-info/METADATA./notes.txt",
        # NTFS stream name of METADATA.
        f"{PREFIX}.dist-info/METADATA::$DATA",
    ],
)
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_built_wheel_rejects_metadata_name_variants(validator, tmp_path, name, before):
    """Windows drops trailing dots and spaces, so these reach METADATA there."""
    other = {name: b"x"}
    canonical = {f"{PREFIX}.dist-info/METADATA": METADATA}
    output = _project(tmp_path)
    _wheel(output, {**other, **canonical} if before else {**canonical, **other})
    assert name in _stored_names(output)
    _sdist(output)
    with pytest.raises(ValueError, match="wheel member"):
        _validate(validator, tmp_path)
