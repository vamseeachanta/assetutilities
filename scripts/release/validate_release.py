"""Check a v-prefixed release tag against static project metadata.

Requires Python 3.11 or later for tomllib; this does not change the package's
runtime Python requirement. The exact v-prefix convention is repository policy.
Metadata basis: PyPA pyproject.toml specification, name/version section,
online edition retrieved 2026-10-20. See docs/sub_release/pypi.md for sources.
"""

import argparse
from email.parser import BytesHeaderParser
import re
import stat
import sys
import tarfile
from pathlib import Path
import zipfile

import tomllib

# PEP 508 distribution name grammar (PyPA "Names and normalization").
_VALID_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
# Windows ntpath.splitroot takes any first character before a colon at index 1
# as a drive ("1:x" gives "1:"), and zipfile drops that drive on extraction.
_DRIVE_RE = re.compile(r"^.:", re.DOTALL)


def _path_key(name: str) -> str:
    """Fold a "/" path as a case-insensitive Windows file system would.

    Each segment drops the text from its first ":" (on NTFS, "PKG-INFO::$DATA"
    names a stream of PKG-INFO; ":" is reserved in Windows names), then
    trailing dots and spaces (Windows drops them on create), and is compared
    by ``upper().casefold()``. "METADATA." and "PKG-INFO::$DATA" thus match
    the canonical names. The fold is coarser than any one file system
    (dotless i upper-cases to I), so it may refuse more names, never fewer.
    """
    return "/".join(
        part.split(":", 1)[0].rstrip(". ").upper().casefold()
        for part in name.split("/")
    )


def _distribution_name(name: str) -> str:
    """Use the normalized name shared by wheel and source filenames."""
    return re.sub(r"[-_.]+", "_", name).lower()


def _check_metadata(data: bytes, name: str, version: str, archive: Path) -> None:
    headers = BytesHeaderParser().parsebytes(data)
    names = headers.get_all("Name", [])
    if (
        len(names) != 1
        or _distribution_name(names[0]) != name
        or headers.get_all("Version") != [version]
    ):
        raise ValueError(f"{archive.name} metadata does not match the release")


def _check_sdist_member(member: tarfile.TarInfo, prefix: str, source: Path) -> None:
    """Keep sdist members inside one root folder, with no links or path tricks.

    A link, or a name with "..", "." or a backslash, can redirect a later
    member onto PKG-INFO when the archive is extracted, so the checked
    metadata would not be what an installer reads. A case or trailing-dot
    variant of root PKG-INFO, an NTFS stream name of it, or a member under
    it, can replace or block it on Windows and macOS.
    """
    parts = member.name.split("/")
    if not (member.isfile() or member.isdir()):
        raise ValueError(
            f"{source.name} member {member.name!r} is a link or special file"
        )
    if (
        parts[0] != prefix
        or "\\" in member.name
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise ValueError(f"{source.name} member {member.name!r} is outside {prefix}/")
    if len(parts) == 1 and not member.isdir():
        raise ValueError(f"{source.name} root {prefix} is not a directory")
    if (
        len(parts) > 1
        and _path_key(parts[1]) == _path_key("PKG-INFO")
        and parts[1:] != ["PKG-INFO"]
    ):
        raise ValueError(
            f"{source.name} member {member.name!r} would collide with root PKG-INFO"
        )


def _check_wheel_member(info: zipfile.ZipInfo, prefix: str, wheel: Path) -> None:
    """Keep wheel members relative and away from the checked METADATA path.

    A rooted, drive-qualified or dotted name, a case or trailing-dot variant
    of METADATA (compared by ``_path_key``), a member under METADATA or a
    file named like its .dist-info folder can make
    an installer read, or fail to extract, other metadata than was checked.
    Both the stored name and the name zipfile reports are checked.
    """
    metadata = f"{prefix}.dist-info/METADATA"
    metadata_key = _path_key(metadata)
    parent_key = _path_key(f"{prefix}.dist-info")
    for name in {info.filename, info.orig_filename}:
        stem = name[:-1] if info.is_dir() else name
        folded = _path_key(stem)
        if (
            "\\" in name
            or _DRIVE_RE.match(name)
            or any(part in ("", ".", "..") for part in stem.split("/"))
            or (folded == metadata_key and stem != metadata)
            or folded.startswith(metadata_key + "/")
            or (folded == parent_key and not info.is_dir())
        ):
            raise ValueError(f"{wheel.name} wheel member {name!r} is unsafe")
    if info.filename == metadata and (
        info.is_dir()
        or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
    ):
        raise ValueError(f"{wheel.name} METADATA must be a regular file")


def _check_distributions(output: Path, name: str, version: str) -> None:
    """Inspect exactly the files that the publisher will receive, without extraction."""
    prefix = f"{name}-{version}"
    source = output / f"{prefix}.tar.gz"
    wheels = []
    for path in output.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError("unexpected entry in release output")
        if path == source or path.name == ".gitignore":  # uv creates this hidden file
            continue
        if not (path.name.startswith(prefix + "-") and path.suffix == ".whl"):
            raise ValueError(f"unexpected release file {path.name}")
        wheels.append(path)
    if not wheels or not source.is_file():
        raise ValueError("release requires both a wheel and a source distribution")

    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            for info in archive.infolist():
                _check_wheel_member(info, prefix, wheel)
            members = [
                n for n in archive.namelist() if n.endswith(".dist-info/METADATA")
            ]
            if members != [f"{prefix}.dist-info/METADATA"]:
                raise ValueError(f"{wheel.name} needs one matching METADATA file")
            _check_metadata(archive.read(members[0]), name, version, wheel)
    with tarfile.open(source, "r:gz") as archive:
        for member in archive:
            _check_sdist_member(member, prefix, source)
        members = [m for m in archive if m.name == f"{prefix}/PKG-INFO"]
        if len(members) != 1 or not members[0].isfile():
            raise ValueError(f"{source.name} needs one regular root PKG-INFO file")
        with archive.extractfile(members[0]) as stream:
            _check_metadata(stream.read(), name, version, source)


def validate(project: Path, tag: str, output: Path, *, built: bool = False) -> str:
    """Reject inconsistent metadata and stale outputs without changing files."""
    try:
        with (project / "pyproject.toml").open("rb") as stream:
            metadata = tomllib.load(stream)["project"]
        version = metadata.get("version")
        if (
            not isinstance(version, str)
            or not version.strip()
            or re.search(r"[\s/\\]", version)
            or ".." in version
            or "version" in metadata.get("dynamic", [])
        ):
            raise ValueError("a static, nonempty project.version is required")
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as error:
        raise ValueError("cannot read a static project.version") from error
    if tag != f"v{version}":
        raise ValueError("release tag must equal v followed by project.version")
    if output.is_symlink():
        raise ValueError("output must not be a symbolic link")
    if built:
        name = metadata.get("name")
        if not isinstance(name, str) or not _VALID_NAME_RE.fullmatch(name):
            raise ValueError("a valid project.name is required for distribution checks")
        if not output.is_dir():
            raise ValueError("output must be an existing directory for distribution checks")
        _check_distributions(output, _distribution_name(name), version)
    elif output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError(
            "output must be a new or empty directory; retain old artifacts"
        )
    return version


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("tag")
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--built", action="store_true", help="verify completed distributions"
    )
    args = parser.parse_args()
    try:
        version = validate(args.project, args.tag, args.output, built=args.built)
    except (
        OSError,
        ValueError,
        EOFError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as error:
        print(f"Release validation failed: {error}", file=sys.stderr)
        return 1
    print(f"Validated release {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
