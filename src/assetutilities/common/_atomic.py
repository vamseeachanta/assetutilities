"""Stage file output on the destination filesystem until the writer closes."""

from contextlib import contextmanager
from pathlib import Path
from shutil import copymode
from tempfile import TemporaryDirectory


@contextmanager
def staged_output(destination):
    """Replace the destination only after a successful write and close."""
    target = Path(destination).resolve()
    with TemporaryDirectory(dir=target.parent) as directory:
        pending = Path(directory) / target.name
        yield pending
        if target.exists():
            copymode(target, pending)
        pending.replace(target)
