"""Live docs named in the doc_audit of issue #413 keep working links and paths.

Relative Markdown links and images must resolve to a tracked file, and the
backticked repo paths flagged as stale must not return. Links to pages that
the docs build creates (the gallery) are listed in ``BUILT_TARGETS``.
"""

from __future__ import annotations

import re
import shutil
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
# Doc -> {repointed target: number of links to it}. Issue #413 lists each link by
# line: git_advanced.md lines 7 and 10, plantuml_simple.md lines 7 and 16 (both now
# ``../plantuml.md``), windows.md line 11. 2 + 2 + 1 = 5 links in three docs.
REPOINTED_LINKS = {
    "docs/sub_git/git_advanced.md": {
        "../modules/git_utilities/image.png": 1,
        "../modules/git_utilities/image-1.png": 1,
    },
    "docs/sub_plantuml/puml/plantuml_simple.md": {"../plantuml.md": 2},
    "docs/sub_ci-cd/windows.md": {"task_scheduler_1.png": 1},
}
REPOINTED_LINK_DOCS = {doc: sum(t.values()) for doc, t in REPOINTED_LINKS.items()}
DEAD_LINK_DOCS = [
    "docs/modules/ai/agents/ai_agents_go_by.md",
    "docs/sub_python/installation_miniconda.md",
]
# Gallery links #413 reported and #414 kept: doc -> its link to the built gallery.
GALLERY_LINKS = {
    "docs/api/gallery-guide.md": "../gallery/",
    "docs/api/index.md": "gallery/",
}

FRAGMENT = "changelog.d/413-doc-audit-links.md"
# The fragment's title line; the release fold copies the fragment into CHANGELOG.md
# verbatim and deletes the file (scripts/release/changelog_fragments.py, ``fold``).
ENTRY_TITLE = "### Docs: broken links and stale paths fixed (doc_audit)"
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


@pytest.mark.parametrize("doc,targets", sorted(REPOINTED_LINKS.items()))
def test_repointed_link_counts(doc: str, targets: dict[str, int]) -> None:
    found = _relative_targets((ROOT / doc).read_text(encoding="utf-8"))
    assert {t: found.count(t) for t in targets} == targets


@pytest.mark.parametrize("doc,target", sorted(GALLERY_LINKS.items()))
def test_gallery_links_kept(doc: str, target: str) -> None:
    # Both are HTML anchors, so the Markdown link pattern does not see them.
    assert target in BUILT_TARGETS
    assert f'<a href="{target}">' in (ROOT / doc).read_text(encoding="utf-8")


def _entry_texts(root: Path) -> list[str]:
    """Return every copy of the #413 entry under ``root``, lower-cased.

    Domain: ``root`` is a ``pathlib.Path`` to a checkout. The entry is read from the
    fragment while it exists and from ``CHANGELOG.md`` after the release fold: the
    block from ``ENTRY_TITLE`` to the next heading, kept only if it cites ``(#413)``.
    Absent files give no copies; anything else raises ``TypeError``.
    """
    if not isinstance(root, Path):
        raise TypeError(f"root must be a pathlib.Path, got {type(root).__name__}")
    texts = []
    fragment = root / FRAGMENT
    if fragment.is_file():
        texts.append(fragment.read_text(encoding="utf-8"))
    changelog = root / "CHANGELOG.md"
    if changelog.is_file():
        lines = changelog.read_text(encoding="utf-8").split("\n")
        for i, line in enumerate(lines):
            if line.strip() != ENTRY_TITLE:
                continue
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("#")), len(lines))
            block = "\n".join(lines[i:end])
            if "(#413)" in block:
                texts.append(block)
    return [t.lower() for t in texts]


def _expected_phrases() -> list[str]:
    fixed = len(REPOINTED_LINK_DOCS) + len(DEAD_LINK_DOCS)
    mentions = sum(len(v) for v in STALE_MENTIONS.values())
    return [
        f"{_WORDS[fixed]} live docs fixed",
        f"{_WORDS[sum(REPOINTED_LINK_DOCS.values())]} links in "
        f"{_WORDS[len(REPOINTED_LINK_DOCS)]} docs now point at files that exist",
        f"{_WORDS[len(DEAD_LINK_DOCS)]} dead links are removed",
        f"the {_WORDS[len(GALLERY_LINKS)]} gallery links stay",
        f"{_WORDS[mentions]} stale path mentions removed from {_WORDS[len(STALE_MENTIONS)]} docs",
    ]


def _check_entry(root: Path) -> None:
    texts = _entry_texts(root)
    assert texts, f"#413 entry is in neither {FRAGMENT} nor CHANGELOG.md"
    for text in texts:
        assert [e for e in _expected_phrases() if e not in text] == []


def test_fragment_counts_match_the_fix() -> None:
    """The public changelog entry states the counts these lists hold (#414 read)."""
    _check_entry(ROOT)
    assert set(REPOINTED_LINK_DOCS) | set(DEAD_LINK_DOCS) <= set(LIVE_DOCS)


def _release_fold(tmp_path: Path) -> Path:
    """Copy the fragment and CHANGELOG.md to ``tmp_path`` and run the versioned fold."""
    import subprocess
    import sys

    shutil.copytree(ROOT / "changelog.d", tmp_path / "changelog.d")
    shutil.copy(ROOT / "CHANGELOG.md", tmp_path / "CHANGELOG.md")
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/release/changelog_fragments.py"), "--root",
         str(tmp_path), "fold", "--version", "99.0.0", "--date", "2027-01-15"],
        check=True, capture_output=True,
    )
    return tmp_path


def test_entry_counts_checked_after_release_fold(tmp_path: Path) -> None:
    root = _release_fold(tmp_path)
    assert not (root / FRAGMENT).exists()
    _check_entry(root)


def test_entry_missing_everywhere_fails(tmp_path: Path) -> None:
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="neither"):
        _check_entry(tmp_path)


def test_entry_wrong_count_in_changelog_fails(tmp_path: Path) -> None:
    root = _release_fold(tmp_path)
    changelog = root / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    changelog.write_text(text.replace("the two gallery links", "the nine gallery links"), encoding="utf-8")
    with pytest.raises(AssertionError):
        _check_entry(root)


@pytest.mark.parametrize("root", [str(ROOT), None, 413, float("nan"), b"."])
def test_entry_texts_refuses_non_path(root) -> None:
    with pytest.raises(TypeError, match="pathlib.Path"):
        _entry_texts(root)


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
