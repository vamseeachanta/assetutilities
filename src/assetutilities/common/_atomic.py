"""Publish file output only after the writer closes successfully."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def atomic_open(destination, mode="w", **kwargs):
    """Stage beside the destination so replacement stays on one filesystem."""
    path = Path(destination)
    stream = NamedTemporaryFile(mode, dir=path.parent, delete=False, **kwargs)
    temporary = Path(stream.name)
    try:
        with stream:
            yield stream
        if path.is_file():
            temporary.chmod(path.stat().st_mode & 0o777)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
