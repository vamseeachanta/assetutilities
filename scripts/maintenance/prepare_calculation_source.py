"""Export CI's pinned calculation sources from a shared digitalmodel checkout."""

import argparse
import io
from pathlib import Path
import re
import subprocess
import tarfile

import yaml

ACTION = Path(".github/actions/calculation-source/action.yml")
DEFAULT_OUTPUT = Path(".cache/digitalmodel")


def pinned_revision() -> str:
    action = yaml.safe_load(ACTION.read_text(encoding="utf-8"))
    pins = [
        step["with"]["ref"]
        for step in action["runs"]["steps"]
        if step.get("with", {}).get("repository") == "vamseeachanta/digitalmodel"
    ]
    if len(pins) != 1 or not re.fullmatch(r"[0-9a-f]{40}", str(pins[0])):
        raise ValueError(f"expected one full digitalmodel commit in {ACTION}")
    return pins[0]


def prepare(source: Path, output: Path) -> str:
    """Copy only tracked source and metadata, ignoring the working tree and index."""
    revision = pinned_revision()
    if output.exists() or output.is_symlink():
        raise ValueError(f"{output} already exists. Choose a fresh --output directory")
    result = subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "archive",
            "--format=tar",
            revision,
            "pyproject.toml",
            "src/digitalmodel",
        ],
        stdout=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            f"cannot export digitalmodel at {revision}. Check the checkout path "
            "and fetch the pinned revision if missing"
        )
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        if not archive.getmember("src/digitalmodel/__init__.py").isfile():
            raise ValueError("missing digitalmodel package")
        output.mkdir(parents=True)
        archive.extractall(output, filter="data")
    (output / "REVISION").write_text(revision + "\n", encoding="ascii")
    return revision


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Existing digitalmodel repository")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="New directory (default .cache/digitalmodel)",
    )
    args = parser.parse_args()
    try:
        revision = prepare(args.source, args.output)
    except (KeyError, OSError, ValueError, tarfile.TarError, yaml.YAMLError) as error:
        parser.error(f"cannot prepare digitalmodel sources: {error}")
    print(f"Prepared digitalmodel {revision} in {args.output}")


if __name__ == "__main__":
    main()
