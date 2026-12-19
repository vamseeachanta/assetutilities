"""Put the workflow registry and its examples into the wheel (#256).

All other settings are in pyproject.toml. The files stay in ``docs`` and
``examples``, where people and other tools read them; package data cannot reach
them there. ``assetutilities.workflow_api.runner`` reads the copy.
"""

import shutil
from pathlib import Path, PurePosixPath

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent
REGISTRY = "docs/registry/workflows.yaml"
EXAMPLES = "examples/workflows"


def workflow_files(root: Path) -> list:
    """Return the registry and the example files, without results of earlier runs."""
    examples = root / EXAMPLES
    lines = (examples / ".gitignore").read_text(encoding="utf-8").splitlines()
    generated = [x.rstrip("/") for x in lines if x and not x.startswith("#")]
    files = [REGISTRY]
    for path in sorted(examples.rglob("*")):
        name = PurePosixPath(path.relative_to(examples).as_posix())
        parts = [name, *list(name.parents)[:-1]]
        if path.is_file() and not any(p.match(g) for p in parts for g in generated):
            files.append(f"{EXAMPLES}/{name}")
    return files


class BuildWithWorkflows(build_py):
    def run(self):
        super().run()
        if getattr(self, "editable_mode", False):
            return  # an editable install reads the files of the checkout
        target = Path(self.build_lib) / "assetutilities" / "workflow_api" / "_data"
        for name in workflow_files(ROOT):
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target / name)


if __name__ == "__main__":
    setup(cmdclass={"build_py": BuildWithWorkflows})
