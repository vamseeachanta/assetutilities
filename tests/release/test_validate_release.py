"""Tag checks use literal metadata and independent string concatenation."""

import importlib.util
import io
import stat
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


def _write_project(project: Path, *, name: str = "sample-package", version: str = "1.2.3"):
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{version}"\n',
        encoding="utf-8",
    )


def _build_valid_distributions(output: Path, *, prefix: str = "sample_package-1.2.3"):
    output.mkdir(exist_ok=True)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    wheel = output / f"{prefix}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(f"{prefix}.dist-info/METADATA", metadata)
    sdist = output / f"{prefix}.tar.gz"
    with tarfile.open(sdist, "w:gz") as archive:
        member = tarfile.TarInfo(f"{prefix}/PKG-INFO")
        member.size = len(metadata)
        archive.addfile(member, io.BytesIO(metadata))
    return wheel, sdist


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
        "[project]\nversion = ' 1.2.3 '\n",
        "[project]\nversion = '1.2.3/evil'\n",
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


def test_whitespace_padded_version_rejected_even_when_tag_matches(validator, tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = " 1.2.3 "\n')
    with pytest.raises(ValueError, match="static project.version"):
        validator.validate(tmp_path, "v 1.2.3 ", tmp_path / "dist")


@pytest.mark.parametrize("bad_version", ["1.2.3/evil", "1.2.3\\evil", "1.2.3..4"])
def test_path_like_version_rejected_even_when_tag_matches(validator, tmp_path, bad_version):
    (tmp_path / "pyproject.toml").write_text(f"[project]\nversion = '{bad_version}'\n")
    with pytest.raises(ValueError, match="static project.version"):
        validator.validate(tmp_path, f"v{bad_version}", tmp_path / "dist")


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


def test_symlink_output_rejected_for_live_and_dangling_links(validator, tmp_path):
    _write_project(tmp_path)
    target = tmp_path / "real-empty"
    target.mkdir()
    live_link = tmp_path / "dist-live"
    live_link.symlink_to(target)
    dangling_link = tmp_path / "dist-dangling"
    dangling_link.symlink_to(tmp_path / "missing-target")

    with pytest.raises(ValueError, match="symlink|symbolic"):
        validator.validate(tmp_path, "v1.2.3", live_link)
    with pytest.raises(ValueError, match="symlink|symbolic"):
        validator.validate(tmp_path, "v1.2.3", dangling_link)

    _build_valid_distributions(target)
    with pytest.raises(ValueError, match="symlink|symbolic"):
        validator.validate(tmp_path, "v1.2.3", live_link, built=True)


@pytest.mark.parametrize("bad_name", ["../evil", "bad name", "-leading", "trailing-", "a/b"])
def test_invalid_project_name_rejected_in_built_mode(validator, tmp_path, bad_name):
    _write_project(tmp_path, name=bad_name)
    output = tmp_path / "dist"
    output.mkdir()
    with pytest.raises(ValueError, match="project.name"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def test_wheel_symlink_metadata_rejected(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    with zipfile.ZipFile(wheel, "w") as archive:
        info = zipfile.ZipInfo("sample_package-1.2.3.dist-info/METADATA")
        info.create_system = 3  # Unix
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, b"Name: sample-package\nVersion: 1.2.3\n")
    with pytest.raises(ValueError, match="METADATA"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def test_valid_built_distributions_pass(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _build_valid_distributions(output)
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"


def test_sdist_extra_root_pkg_info_rejected(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    rogue = b"Name: other-pkg\nVersion: 9.9.9\n"
    with tarfile.open(sdist, "w:gz") as archive:
        for member_name, body in (
            ("sample_package-1.2.3/PKG-INFO", metadata),
            ("other_pkg-9.9.9/PKG-INFO", rogue),
        ):
            member = tarfile.TarInfo(member_name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    with pytest.raises(ValueError, match="PKG-INFO"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


@pytest.mark.parametrize(
    "mode",
    [
        stat.S_IFLNK | 0o777,
        stat.S_IFIFO | 0o644,
        stat.S_IFDIR | 0o755,
        stat.S_IFCHR | 0o600,
    ],
)
def test_wheel_non_regular_metadata_rejected(validator, tmp_path, mode):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    with zipfile.ZipFile(wheel, "w") as archive:
        info = zipfile.ZipInfo("sample_package-1.2.3.dist-info/METADATA")
        info.create_system = 3  # Unix
        info.external_attr = mode << 16
        archive.writestr(info, b"Name: sample-package\nVersion: 1.2.3\n")
    with pytest.raises(ValueError, match="METADATA"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


@pytest.mark.parametrize("mode", [0, 0o644, stat.S_IFREG | 0o644])
def test_wheel_regular_or_permission_only_metadata_accepted(validator, tmp_path, mode):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    with zipfile.ZipFile(wheel, "w") as archive:
        info = zipfile.ZipInfo("sample_package-1.2.3.dist-info/METADATA")
        info.create_system = 3  # Unix
        info.external_attr = mode << 16
        archive.writestr(info, b"Name: sample-package\nVersion: 1.2.3\n")
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"


@pytest.mark.parametrize(
    "rogue_name",
    [
        "other_pkg-9.9.9/PKG-INFO",
        "PKG-INFO",
        "./PKG-INFO",
        "/PKG-INFO",
        "sample_package-1.2.3/foo/../PKG-INFO",
        "sample_package-1.2.3/./PKG-INFO",
        "sample_package-1.2.3/../../PKG-INFO",
        "sample_package-1.2.3/pkg-info",
        r"sample_package-1.2.3\PKG-INFO",
        "SAMPLE_PACKAGE-1.2.3/PKG-INFO",
        r"sample_package-1.2.3\pkg-info",
        "sample_package-1.2.3/PKG-INFO.",
        r"C:\sample_package-1.2.3\PKG-INFO",
        r"sample_package-1.2.3\foo\..\pkg-info",
        "//sample_package-1.2.3/PKG-INFO",
        "///sample_package-1.2.3/PKG-INFO",
        r"\\sample_package-1.2.3\PKG-INFO",
        "sample_package-1.2.3/PKG-\u0131NFO",  # dotless i upper-cases to I
    ],
)
def test_sdist_conflicting_root_or_alias_pkg_info_rejected(validator, tmp_path, rogue_name):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    rogue = b"Name: other-pkg\nVersion: 9.9.9\n"
    with tarfile.open(sdist, "w:gz") as archive:
        for member_name, body in (
            ("sample_package-1.2.3/PKG-INFO", metadata),
            (rogue_name, rogue),
        ):
            member = tarfile.TarInfo(member_name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    with pytest.raises(ValueError, match="PKG-INFO"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


@pytest.mark.parametrize(
    "sole_name",
    [
        "sample_package-1.2.3/pkg-info",
        r"sample_package-1.2.3\PKG-INFO",
    ],
)
def test_sdist_non_canonical_sole_pkg_info_rejected(validator, tmp_path, sole_name):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    with tarfile.open(sdist, "w:gz") as archive:
        member = tarfile.TarInfo(sole_name)
        member.size = len(metadata)
        archive.addfile(member, io.BytesIO(metadata))
    with pytest.raises(ValueError, match="PKG-INFO"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


@pytest.mark.parametrize(
    "rogue_name",
    [
        "sample_package-1.2.3.dist-info/metadata",
        "SAMPLE_PACKAGE-1.2.3.DIST-INFO/METADATA",
        r"sample_package-1.2.3.dist-info\METADATA",
        r"sample_package-1.2.3.dist-info\metadata",
        "sample_package-1.2.3.dist-info/METADATA.",
        "sample_package-1.2.3.dist-info/foo/../metadata",
        "sample_package-1.2.3.dist-info/../METADATA",
        "other_pkg-9.9.9.dist-info/metadata",
        "//sample_package-1.2.3.dist-info/METADATA",
        r"\\sample_package-1.2.3.dist-info\METADATA",
    ],
)
def test_wheel_conflicting_or_aliased_metadata_rejected(validator, tmp_path, rogue_name):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    rogue = b"Name: other-pkg\nVersion: 9.9.9\n"
    with zipfile.ZipFile(wheel, "a") as archive:
        archive.writestr(rogue_name, rogue)
    with pytest.raises(ValueError, match="METADATA"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


@pytest.mark.parametrize(
    "sole_name",
    [
        b"sample_package-1.2.3.dist-info/metadata",
        b"sample_package-1.2.3.dist-info\\METADATA",
    ],
)
def test_wheel_non_canonical_sole_metadata_rejected(validator, tmp_path, sole_name):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    path = b"sample_package-1.2.3.dist-info/METADATA"
    data = wheel.read_bytes()
    assert len(sole_name) == len(path)
    assert data.count(path) == 2
    wheel.write_bytes(data.replace(path, sole_name))
    with pytest.raises(ValueError, match="METADATA"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def test_wheel_windows_sanitized_backslash_sole_metadata_rejected(
    validator, tmp_path, monkeypatch
):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    path = b"sample_package-1.2.3.dist-info/METADATA"
    data = wheel.read_bytes()
    assert data.count(path) == 2
    wheel.write_bytes(data.replace(path, path.replace(b"/", b"\\")))

    orig_init = zipfile.ZipInfo.__init__

    def _win_zipinfo_init(self, filename="NoName", *args, **kwargs):
        orig_init(self, filename, *args, **kwargs)
        self.filename = self.filename.replace("\\", "/")

    monkeypatch.setattr(zipfile.ZipInfo, "__init__", _win_zipinfo_init)
    with pytest.raises(ValueError, match="METADATA"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def test_wheel_legitimate_non_metadata_files_allowed(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    with zipfile.ZipFile(wheel, "a") as archive:
        archive.writestr("sample_package/__init__.py", b"")
        archive.writestr("sample_package/metadata", b"Name: ignored\nVersion: 0.0.0\n")
        archive.writestr("sample_package-1.2.3.dist-info/WHEEL", b"Wheel-Version: 1.0\n")
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"


@pytest.mark.parametrize(
    "nested_name",
    [
        "sample_package-1.2.3/sample_package.egg-info/PKG-INFO",
        "sample_package-1.2.3/src/sample_package.egg-info/PKG-INFO",
    ],
)
def test_sdist_legitimate_nested_pkg_info_allowed(validator, tmp_path, nested_name):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    nested = b"Name: sample-package\nVersion: 1.2.3\n"
    with tarfile.open(sdist, "w:gz") as archive:
        for member_name, body in (
            ("sample_package-1.2.3/PKG-INFO", metadata),
            (nested_name, nested),
        ):
            member = tarfile.TarInfo(member_name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"


def _link(name, kind, target):
    member = tarfile.TarInfo(name)
    member.type = kind
    member.linkname = target
    return member


@pytest.mark.parametrize(
    ("extra", "rogue_name"),
    [
        # r4 #1: a directory symlink aliases the root, so a later write lands on PKG-INFO.
        (
            [_link("sample_package-1.2.3/alias", tarfile.SYMTYPE, ".")],
            "sample_package-1.2.3/alias/PKG-INFO",
        ),
        # r4 #1: a hard link to PKG-INFO, then a regular file written through it.
        (
            [_link("sample_package-1.2.3/alias", tarfile.LNKTYPE, "sample_package-1.2.3/PKG-INFO")],
            "sample_package-1.2.3/alias",
        ),
        # r4 #2: on POSIX "a\b" is one segment, so ".." returns to the root.
        ([], r"sample_package-1.2.3/a\b/../PKG-INFO"),
    ],
)
def test_sdist_link_or_parent_alias_cannot_overwrite_pkg_info(
    validator, tmp_path, extra, rogue_name
):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    rogue = b"Name: other-pkg\nVersion: 9.9.9\n"
    with tarfile.open(sdist, "w:gz") as archive:
        member = tarfile.TarInfo("sample_package-1.2.3/PKG-INFO")
        member.size = len(metadata)
        archive.addfile(member, io.BytesIO(metadata))
        for link in extra:
            archive.addfile(link)
        member = tarfile.TarInfo(rogue_name)
        member.size = len(rogue)
        archive.addfile(member, io.BytesIO(rogue))
    with pytest.raises(ValueError, match="sdist|PKG-INFO|link"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def _write_sdist_with_root(sdist, root_type):
    """Rewrite sdist; root_type is "dir", "implicit" (no root entry) or "file"."""
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    with tarfile.open(sdist, "w:gz") as archive:
        if root_type == "file":
            # r5 #1: a new TarInfo defaults to an empty regular file.
            archive.addfile(tarfile.TarInfo("sample_package-1.2.3"))
        names = ("sample_package-1.2.3/src",)
        if root_type == "dir":
            names = ("sample_package-1.2.3",) + names
        for name in names:
            directory = tarfile.TarInfo(name)
            directory.type = tarfile.DIRTYPE
            archive.addfile(directory)
        for name in (
            "sample_package-1.2.3/PKG-INFO",
            "sample_package-1.2.3/src/my module~v2 (copy).py",
        ):
            member = tarfile.TarInfo(name)
            member.size = len(metadata)
            archive.addfile(member, io.BytesIO(metadata))


@pytest.mark.parametrize("root_type", ["dir", "implicit"])
def test_sdist_with_directories_and_ordinary_files_passes(validator, tmp_path, root_type):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    _write_sdist_with_root(sdist, root_type)
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"
    # The accepted archive also unpacks to the verified root PKG-INFO.
    with tarfile.open(sdist) as archive:
        archive.extractall(tmp_path / "unpacked", filter="data")
    assert (tmp_path / "unpacked" / "sample_package-1.2.3" / "PKG-INFO").is_file()


def test_sdist_root_that_is_a_regular_file_fails(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    _write_sdist_with_root(sdist, "file")
    with pytest.raises(ValueError, match="root"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


# r6 #1: a child of the root PKG-INFO makes extraction create PKG-INFO as a directory.
@pytest.mark.parametrize(
    "child_name",
    ["sample_package-1.2.3/PKG-INFO/notes.txt", "sample_package-1.2.3/pkg-info/notes.txt"],
)
@pytest.mark.parametrize("child_first", [True, False])
def test_sdist_child_under_root_pkg_info_rejected(
    validator, tmp_path, child_name, child_first
):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    with tarfile.open(sdist, "w:gz") as archive:
        child = tarfile.TarInfo(child_name)
        if child_first:
            archive.addfile(child)
        member = tarfile.TarInfo("sample_package-1.2.3/PKG-INFO")
        member.size = len(metadata)
        archive.addfile(member, io.BytesIO(metadata))
        if not child_first:
            archive.addfile(child)
    with pytest.raises(ValueError, match="PKG-INFO"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def _rewrite_wheel(wheel, extra_names, *, extra_first=True):
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    with zipfile.ZipFile(wheel, "w") as archive:
        if not extra_first:
            archive.writestr("sample_package-1.2.3.dist-info/METADATA", metadata)
        for extra in extra_names:
            archive.writestr(extra, b"")
        if extra_first:
            archive.writestr("sample_package-1.2.3.dist-info/METADATA", metadata)


# r6 #2: a file at the METADATA parent, or a child under METADATA, blocks extraction.
@pytest.mark.parametrize(
    "extra",
    [
        "sample_package-1.2.3.dist-info/METADATA/notes.txt",
        "sample_package-1.2.3.dist-info/metadata/notes.txt",
        "sample_package-1.2.3.dist-info",
        "SAMPLE_PACKAGE-1.2.3.DIST-INFO",
        "sample_package-1.2.3.dist-info.",
        # r7 #1: Windows extraction drops the whole UNC share, so these land on the parent.
        "//host/share/sample_package-1.2.3.dist-info",
        "//host/share/sample_package-1.2.3.dist-info/METADATA/notes.txt",
    ],
)
@pytest.mark.parametrize("extra_first", [True, False])
def test_wheel_conflict_on_metadata_path_rejected(validator, tmp_path, extra, extra_first):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    _rewrite_wheel(wheel, [extra], extra_first=extra_first)
    with pytest.raises(ValueError, match="METADATA"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


# r7 #1: any rooted or drive-qualified wheel member is rejected, wherever it points.
@pytest.mark.parametrize(
    "extra",
    ["/docs/notes.txt", r"\\host\share\notes.txt", "C:notes.txt", "C:/notes.txt"],
)
def test_wheel_rooted_or_drive_member_rejected(validator, tmp_path, extra):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    _rewrite_wheel(wheel, [extra])
    with pytest.raises(ValueError, match="rooted or drive"):
        validator.validate(tmp_path, "v1.2.3", output, built=True)


def test_wheel_explicit_parent_directory_and_sibling_pass(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    wheel, _ = _build_valid_distributions(output)
    _rewrite_wheel(
        wheel,
        ["sample_package-1.2.3.dist-info/", "sample_package-1.2.3.dist-info/licenses/LICENSE"],
    )
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(tmp_path / "unpacked")
    assert (tmp_path / "unpacked" / "sample_package-1.2.3.dist-info" / "METADATA").is_file()


def test_sdist_child_under_src_still_extracts(validator, tmp_path):
    _write_project(tmp_path)
    output = tmp_path / "dist"
    _, sdist = _build_valid_distributions(output)
    metadata = b"Name: sample-package\nVersion: 1.2.3\n"
    with tarfile.open(sdist, "w:gz") as archive:
        archive.addfile(tarfile.TarInfo("sample_package-1.2.3/src/notes.txt"))
        member = tarfile.TarInfo("sample_package-1.2.3/PKG-INFO")
        member.size = len(metadata)
        archive.addfile(member, io.BytesIO(metadata))
    assert validator.validate(tmp_path, "v1.2.3", output, built=True) == "1.2.3"
    with tarfile.open(sdist) as archive:
        archive.extractall(tmp_path / "unpacked", filter="data")
    assert (tmp_path / "unpacked" / "sample_package-1.2.3" / "PKG-INFO").is_file()
