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
    "docs/sub_hardware/compute_server/README.md": [
        "src/presentation.md",
        "src/plots/index.md",
    ],
}

# Docs whose links #414 changed: repointed at existing files, or dead link removed.
# Doc -> number of its links repointed by #414 (git_advanced.md had two images).
REPOINTED_LINK_DOCS = {
    "docs/sub_git/git_advanced.md": 2,
    "docs/sub_plantuml/puml/plantuml_simple.md": 1,
    "docs/sub_ci-cd/windows.md": 1,
}
DEAD_LINK_DOCS = [
    "docs/modules/ai/agents/ai_agents_go_by.md",
    "docs/sub_python/installation_miniconda.md",
]

FRAGMENT = "changelog.d/413-doc-audit-links.md"
_WORDS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
]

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


def test_fragment_counts_match_the_fix() -> None:
    """The public changelog fragment states the counts these lists hold (#414 read)."""
    text = (ROOT / FRAGMENT).read_text(encoding="utf-8").lower()
    fixed = len(REPOINTED_LINK_DOCS) + len(DEAD_LINK_DOCS)
    mentions = sum(len(v) for v in STALE_MENTIONS.values())
    expected = [
        f"{_WORDS[fixed]} live docs fixed",
        f"{_WORDS[sum(REPOINTED_LINK_DOCS.values())]} links in "
        f"{_WORDS[len(REPOINTED_LINK_DOCS)]} docs now point at files that exist",
        f"{_WORDS[len(DEAD_LINK_DOCS)]} dead links are removed",
        f"{_WORDS[mentions]} stale path mentions removed from {_WORDS[len(STALE_MENTIONS)]} docs",
    ]
    assert [e for e in expected if e not in text] == []
    assert set(REPOINTED_LINK_DOCS) | set(DEAD_LINK_DOCS) <= set(LIVE_DOCS)


@pytest.mark.parametrize("doc", ["tech-debt-audit.md", "design/engine-registry-pattern.md"])
def test_docs_identify_registered_section_writers(doc):
    from assetutilities.common import reportgen
    from assetutilities.common.reportgen.writers import ReportWriterRegistry

    text = (ROOT / "docs" / doc).read_text(encoding="utf-8")
    assert "reportgen/__init__.py" in text
    for name in ("SectionMarkdownWriter", "SectionDocxWriter"):
        assert ReportWriterRegistry.get_writer(name) is getattr(reportgen, name)
        assert name in text
    assert "not imported anywhere" not in text
    assert "Delete `common/reportgen/section_writers.py`" not in text
