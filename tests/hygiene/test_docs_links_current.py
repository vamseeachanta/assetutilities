"""Live docs named in the doc_audit of issue #413 keep working links and paths.

Relative Markdown links and images must resolve to a tracked file, and the
backticked repo paths flagged as stale must not return. Links to pages that
the docs build creates (the gallery) are listed in ``BUILT_TARGETS``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

LIVE_DOCS = [
    "docs/sub_git/git_advanced.md",
    "docs/sub_plantuml/puml/plantuml_simple.md",
    "docs/modules/ai/agents/ai_agents_go_by.md",
    "docs/sub_ci-cd/windows.md",
    "docs/sub_python/installation_miniconda.md",
    "docs/sub_hardware/compute_specs.md",
]

# Created by `scripts/build_gallery.py --out site/gallery`, not tracked.
BUILT_TARGETS = {"../gallery/", "gallery/"}

STALE_MENTIONS = {
    "docs/HTML_REPORTING_STANDARDS.md": ["modules/reporting/examples/"],
    "docs/sub_hardware/compute_server/README.md": ["src/presentation.md", "src/plots/index.md"],
}

REMOVED_DOCS = ["docs/sub_hardware/CPU_specs.md", "docs/AI_AGENT_ORCHESTRATION.md"]

_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def _relative_targets(text: str) -> list[str]:
    out = []
    for target in _LINK.findall(text):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        out.append(target.split("#", 1)[0])
    return [t for t in out if t]


@pytest.mark.parametrize("doc", LIVE_DOCS)
def test_relative_links_resolve(doc: str) -> None:
    path = ROOT / doc
    broken = [
        t
        for t in _relative_targets(path.read_text(encoding="utf-8"))
        if t not in BUILT_TARGETS and not (path.parent / t.replace("\\", "/")).exists()
    ]
    assert broken == [], f"{doc}: broken relative links {broken}"


@pytest.mark.parametrize("doc,stale", sorted(STALE_MENTIONS.items()))
def test_stale_paths_gone(doc: str, stale: list[str]) -> None:
    text = (ROOT / doc).read_text(encoding="utf-8")
    assert [s for s in stale if s in text] == []


def test_merged_and_retired_docs_not_linked() -> None:
    assert [d for d in REMOVED_DOCS if (ROOT / d).exists()] == []
    names = [Path(d).name for d in REMOVED_DOCS]
    hits = []
    for md in (ROOT / "docs").rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        hits += [f"{md.relative_to(ROOT)} -> {n}" for n in names if n in text]
    assert hits == []
