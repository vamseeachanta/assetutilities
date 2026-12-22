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
from pathlib import Path, PurePosixPath
import zipfile

import tomllib

# PEP 508 distribution name grammar.
_VALID_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")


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


def _is_root_pkg_info(member_name: str) -> bool:
    """Match root or top-level PKG-INFO members, including parent-directory aliases."""
    normalized = posixpath.normpath(member_name)
    parts = PurePosixPath(normalized).parts
    if not parts or parts[-1] != "PKG-INFO":
        return False
    return len(parts) <= 2 or ".." in parts or normalized.startswith("/")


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
            members = [
                info
                for info in archive.infolist()
                if posixpath.normpath(info.filename).endswith(".dist-info/METADATA")
            ]
            if (
                len(members) != 1
                or members[0].filename != f"{prefix}.dist-info/METADATA"
                or not _is_regular_zip_member(members[0])
            ):
                raise ValueError(f"{wheel.name} needs one matching regular METADATA file")
            _check_metadata(archive.read(members[0]), name, version, wheel)
    with tarfile.open(source, "r:gz") as archive:
        members = [m for m in archive if _is_root_pkg_info(m.name)]
        if (
            len(members) != 1
            or members[0].name != f"{prefix}/PKG-INFO"
            or not members[0].isfile()
        ):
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
