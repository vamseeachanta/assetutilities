"""Publish file output only after the writer closes successfully."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def atomic_open(destination, mode="w", **kwargs):
    """Stage beside the destination so replacement stays on one filesystem."""
    path = Path(destination)
    # A private directory keeps staging private while open applies the usual
    # creation permissions (including the umask) to new files.
    with TemporaryDirectory(dir=path.parent) as staging:
        temporary = Path(staging) / "output"
        with temporary.open(mode, **kwargs) as stream:
            yield stream
        if path.is_file():
            temporary.chmod(path.stat().st_mode & 0o777)
        temporary.replace(path)
