"""Publish file output only after the writer closes successfully."""

import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from assetutilities.common._validation import _blank


@contextmanager
def atomic_open(destination, mode="w", **kwargs):
    """Stage beside a new or writable file at a nonblank UTF-8 path or PathLike.

    Use 'w' or 'w+' with optional text encoding and newline strings, or
    'wb' for binary output. Existing files stay intact until the writer closes.
    """
    path = Path(destination)
    str(path).encode("utf-8")  # Reject lone surrogates even on byte-based filesystems.
    if _blank(path.name):
        raise ValueError("destination must name a file")
    if _blank(mode) or mode not in ("w", "w+", "wb"):
        raise ValueError("mode must be w, w+ or wb")
    for key, value in kwargs.items():
        if key not in ("encoding", "newline") or not isinstance(value, str):
            raise ValueError(f"expected a text encoding or newline, got {key}={value!r}")

    if path.is_file():
        # Rename checks the parent directory. Ask the OS for the original
        # writer's file access too, without O_TRUNC or O_CREAT.
        os.close(os.open(path, os.O_WRONLY))

    # Keep staging private while open applies the usual creation mask.
    with TemporaryDirectory(dir=path.parent) as staging:
        temporary = Path(staging) / "output"
        with temporary.open(mode, **kwargs) as stream:
            yield stream
        if path.is_file():
            temporary.chmod(path.stat().st_mode & 0o777)
        temporary.replace(path)
