"""Generic python package

Usage:
------



Contact:
--------

More information is available at:

- https://pypi.org/project/assetutilities/
- https://github.com/vamseeachanta/assetutilities


Version:
--------

- assetutilities v0.3.0
"""

from __future__ import annotations

import sys
from typing import Optional

USAGE = "usage: python -m assetutilities INPUT.yml [--key value] [--key subkey=value]"


def main(argv: Optional[list[str]] = None) -> None:
    """Run the workflow of an input file; ``argv`` defaults to the command line."""
    from assetutilities.common.cli_parser import parse_hybrid_arguments
    from assetutilities.engine import engine

    inputfile, overrides = parse_hybrid_arguments(
        argv=sys.argv[1:] if argv is None else argv
    )
    if inputfile is None:
        raise SystemExit(USAGE)
    engine(inputfile, overrides=overrides)


# Worker processes of a workflow import this module again and must not rerun it.
if __name__ == "__main__":
    main()
