"""Check a v-prefixed release tag against static project metadata.

Requires Python 3.11 or later for tomllib; this does not change the package's
runtime Python requirement. The exact v-prefix convention is repository policy.
Metadata basis: PyPA pyproject.toml specification, name/version section,
online edition retrieved 2026-10-20. See docs/sub_release/pypi.md for sources.
"""

import argparse
from email.parser import BytesHeaderParser
import posixpath
import re
import stat
import sys
import tarfile
from pathlib import Path
import zipfile

import tomllib

# PEP 508 distribution name grammar.
_VALID_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WINDOWS_ILLEGAL_TRANS = str.maketrans(':<>|"?*', "_______")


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


def _is_regular_zip_member(info: zipfile.ZipInfo) -> bool:
    """Require a regular file when Unix file-type bits are set; allow permission-only modes."""
    if info.is_dir():
        return False
    file_type = stat.S_IFMT(info.external_attr >> 16)
    return file_type in (0, stat.S_IFREG)


def _strip_root_and_drive(member_name: str) -> tuple[bool, str]:
    """Normalize separators and strip leading slashes or a Windows drive prefix."""
    unified = member_name.replace("\\", "/")
    tail = unified.lstrip("/")
    has_root = len(tail) != len(unified)
    has_drive = bool(_WINDOWS_DRIVE_RE.match(tail))
    if has_drive:
        tail = tail[2:].lstrip("/")
    return has_root or has_drive, tail


def _zip_name_variants(member_name: str) -> tuple[tuple[str, ...], ...]:
    """Casefolded path segments of a zip member under POSIX and Windows path rules."""
    _, tail = _strip_root_and_drive(member_name)
    normalized = posixpath.normpath(tail)
    posix_parts = tuple(
        cleaned
        for part in normalized.split("/")
        if part not in ("", ".")
        and (cleaned := part.rstrip(" .").casefold())
    )
    win_parts = tuple(
        cleaned
        for raw in tail.split("/")
        if raw not in ("", ".", "..")
        and (cleaned := raw.translate(_WINDOWS_ILLEGAL_TRANS).rstrip(" .").casefold())
    )
    return posix_parts, win_parts


def _is_dist_info_metadata(member_name: str) -> bool:
    """Match wheel .dist-info/METADATA members under POSIX and Windows path rules."""
    return any(
        len(parts) >= 2 and parts[-2].endswith(".dist-info") and parts[-1] == "metadata"
        for parts in _zip_name_variants(member_name)
    )


def _blocks_metadata_path(info: zipfile.ZipInfo, expected: tuple[str, str]) -> bool:
    """True if extraction would make the METADATA parent a file or METADATA a directory."""
    for name in (info.filename, info.orig_filename):
        for parts in _zip_name_variants(name):
            if parts == expected[:1] and not name.endswith(("/", "\\")):
                return True
            if len(parts) > 2 and parts[:2] == expected:
                return True
    return False


_SDIST_UNSAFE_CHARS = re.compile(r'[\\:<>|"?*\x00-\x1f]')


def _name_key(member_name: str) -> str:
    """Compare names the way case-insensitive filesystems might (upper, then casefold)."""
    return member_name.upper().casefold()


def _root_pkg_info(archive: tarfile.TarFile, prefix: str, source: Path) -> tarfile.TarInfo:
    """Return the one root PKG-INFO after checking every sdist member.

    The root prefix entry, if present, must be a directory (PyPA sdist format), and
    every other member must be a regular file or a directory under prefix/, with plain
    slash-separated segments. With no links, no parent or empty segments and no
    backslash, colon or trailing dot/space, no other member can reach the
    canonical path on extraction; only a case variant could, so names are also
    compared case-insensitively.
    """
    canonical = f"{prefix}/PKG-INFO"
    found = []
    for member in archive:
        parts = member.name.split("/")
        if (
            not (member.isfile() or member.isdir())
            or parts[0] != prefix
            or (len(parts) == 1 and not member.isdir())
            or _SDIST_UNSAFE_CHARS.search(member.name)
            or any(part in ("", ".", "..") or part != part.rstrip(" .") for part in parts)
        ):
            raise ValueError(
                f"{source.name} member {member.name!r} could alias PKG-INFO: "
                f"only plain files and directories under a {prefix}/ root directory are allowed"
            )
        key = _name_key(member.name)
        if key.startswith(_name_key(canonical) + "/"):
            raise ValueError(f"{source.name} member {member.name!r} would make PKG-INFO a directory")
        if key == _name_key(canonical):
            found.append(member)
    if len(found) != 1 or found[0].name != canonical or not found[0].isfile():
        raise ValueError(f"{source.name} needs one regular root PKG-INFO file")
    return found[0]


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
        expected_metadata = f"{prefix}.dist-info/METADATA"
        expected_parts = (f"{prefix}.dist-info".casefold(), "metadata")
        with zipfile.ZipFile(wheel) as archive:
            for info in archive.infolist():
                if any(_strip_root_and_drive(n)[0] for n in (info.filename, info.orig_filename)):
                    raise ValueError(
                        f"{wheel.name} member {info.orig_filename!r} is rooted or drive-qualified "
                        "and could block extracting METADATA"
                    )
            if any(_blocks_metadata_path(info, expected_parts) for info in archive.infolist()):
                raise ValueError(f"{wheel.name} has a member that blocks extracting METADATA")
            members = [
                info
                for info in archive.infolist()
                if _is_dist_info_metadata(info.filename)
                or _is_dist_info_metadata(info.orig_filename)
            ]
            if (
                len(members) != 1
                or members[0].orig_filename != expected_metadata
                or members[0].filename != expected_metadata
                or not _is_regular_zip_member(members[0])
            ):
                raise ValueError(f"{wheel.name} needs one matching regular METADATA file")
            _check_metadata(archive.read(members[0]), name, version, wheel)
    with tarfile.open(source, "r:gz") as archive:
        with archive.extractfile(_root_pkg_info(archive, prefix, source)) as stream:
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
            or version != version.strip()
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
