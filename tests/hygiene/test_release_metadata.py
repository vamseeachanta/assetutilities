"""Release metadata: one version everywhere, and no yanked wkhtmltopdf dependency.

Consumers (digitalmodel, worldenergydata) pin a release tag of this repository.
assetutilities 0.2.0 / v0.2.1 declared ``wkhtmltopdf>=0.2,<1.0``; 0.2 is the only
release and it is yanked on PyPI, so consumer locks stopped resolving (#278).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.9/3.10
    tomllib = None


def _project_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    assert match, "pyproject.toml has no [project].version"
    return match.group(1)


def _dunder_version(path: Path) -> str:
    match = re.search(r'^__version__ = "([^"]+)"', path.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"{path} has no __version__"
    return match.group(1)


def test_version_is_the_same_in_every_place_releasing_md_lists():
    version = _project_version()
    src = ROOT / "src" / "assetutilities"
    assert _dunder_version(src / "__init__.py") == version
    assert _dunder_version(src / "devtools" / "__init__.py") == version
    main_doc = (src / "__main__.py").read_text(encoding="utf-8")
    assert re.search(rf"^- assetutilities v{re.escape(version)}\r?$", main_doc, re.MULTILINE)
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    root_entry = re.search(r'^name = "assetutilities"\r?\nversion = "([^"]+)"', lock, re.MULTILINE)
    assert root_entry and root_entry.group(1) == version


def _declared_requirements() -> list[str]:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    if tomllib is not None:
        project = tomllib.loads(text)["project"]
        reqs = list(project.get("dependencies", []))
        for extra in project.get("optional-dependencies", {}).values():
            reqs.extend(extra)
        return reqs
    return re.findall(r'^\s*"([^"]+)",?\s*$', text, re.MULTILINE)


def test_wkhtmltopdf_is_not_a_dependency():
    names = [re.split(r"[\s<>=!~;\[]", r, maxsplit=1)[0].lower() for r in _declared_requirements()]
    assert "wkhtmltopdf" not in names
    for name in ("requirements.txt",):
        path = ROOT / name
        if path.exists():
            assert "wkhtmltopdf" not in path.read_text(encoding="utf-8").lower()


def test_wkhtmltopdf_is_not_in_the_lock():
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert 'name = "wkhtmltopdf"' not in lock
