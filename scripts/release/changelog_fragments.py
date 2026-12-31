#!/usr/bin/env python3
"""Changelog fragments: one small file per change, folded into CHANGELOG.md at release.

Every pull request used to add its entry at the top of ``## [Unreleased]`` in
CHANGELOG.md, so each merge put the other open pull requests in conflict. A change
now adds ``changelog.d/<issue>-<short-name>.md`` instead. Two fragments never touch
the same lines, so they never conflict.

Usage (standard library only)::

    python scripts/release/changelog_fragments.py check
    python scripts/release/changelog_fragments.py fold            # into [Unreleased]
    python scripts/release/changelog_fragments.py fold --version 0.3.0 --date 2027-01-15
    python scripts/release/changelog_fragments.py fold --dry-run  # print, change nothing

A fragment is the entry as it will read under ``## [Unreleased]``: an optional
``### Title`` line (this changelog's style), then one or more Markdown list items.

``fold`` inserts the fragments, sorted by file name, directly under the target
heading, above the entries already there, and deletes the folded files.
``--version`` opens a ``## [VERSION] - DATE`` section that takes the fragments and
everything listed under ``[Unreleased]``, and leaves ``[Unreleased]`` empty.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNRELEASED = "## [Unreleased]"
# Files in changelog.d that are not fragments.
NOT_FRAGMENTS = {"README.md"}
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.md$")
# Numeric core and prerelease identifiers forbid leading zeros. Build IDs allow them.
NUMBER = r"(?:0|[1-9][0-9]*)"
PRERELEASE = rf"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
VERSION = re.compile(
    rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-{PRERELEASE}(?:\.{PRERELEASE})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


# A heading may sit inside a list item or block quote at any depth and indentation
# (GFM 5.1, 5.2), so strip every container marker and all indentation before looking
# for one. Code blocks are not exempt: a heading-shaped line is refused wherever it is,
# so no nesting of containers and fences can hide a heading from the check.
CONTAINER = re.compile(r">|[-+*](?=[ \t]|$)|[0-9]{1,9}[.)](?=[ \t]|$)")
ATX = re.compile(r"#{1,6}(?:[ \t]|$)")
SETEXT = re.compile(r"(?:=+|-+)[ \t]*")
# GFM 4.6: an <h1>..<h6> start or end tag opens an HTML block, and inside a paragraph
# GitHub still renders it as raw HTML, so the tag is refused anywhere on a line.
HTML_HEADING = re.compile(r"</?h[1-6](?=[ \t\v\f/>]|$)", re.IGNORECASE)


def _block_content(line: str) -> str:
    """Strip containers from one Markdown line, preserving a Setext underline."""
    while True:
        line = line.lstrip(" \t")
        # Even a single '-' after a quote marker can underline a paragraph.
        if SETEXT.fullmatch(line):
            return line
        match = CONTAINER.match(line)
        if not match:
            return line
        line = line[match.end():]


class FragmentError(ValueError):
    """A fragment or the changelog cannot be folded as it stands."""


@dataclass(frozen=True)
class Fragment:
    path: Path
    text: str


def fragment_paths(directory: Path) -> list[Path]:
    """Every fragment file, sorted by name. A missing directory holds none."""
    if not directory.is_dir():
        return []
    paths = []
    for path in sorted(directory.iterdir(), key=lambda p: p.name):
        if path.is_dir():
            raise FragmentError(f"{path.name}: keep fragments directly in changelog.d (replace '/' with '-')")
        if path.is_file() and path.name not in NOT_FRAGMENTS and not path.name.startswith("."):
            paths.append(path)
    return paths


def read_fragment(path: Path) -> Fragment:
    """Validate a UTF-8 Markdown fragment path, accepting LF, CRLF and CR."""
    if not NAME.match(path.name):
        raise FragmentError(f"{path.name}: name a fragment <issue>-<short-name>.md (letters, digits, '.', '_', '-')")
    try:
        # Universal newlines give validation and folding the same logical lines.
        text = path.read_text(encoding="utf-8").strip("\n")
    except UnicodeDecodeError as exc:
        raise FragmentError(f"{path.name}: not UTF-8 ({exc.reason})") from exc
    if not text.strip():
        raise FragmentError(f"{path.name}: empty")
    lines = text.split("\n")
    # An optional '### Title' line, then the list items.
    first = 1 if lines[0].startswith("### ") and lines[0][4:].strip() else 0
    while first < len(lines) and first and not lines[first].strip():
        first += 1
    if first >= len(lines) or not lines[first].startswith("- "):
        raise FragmentError(f"{path.name}: start with a list item ('- module (#N): ...'), "
                            "optionally after one '### Title' line")
    if first and HTML_HEADING.search(lines[0]):
        raise FragmentError(f"{path.name}:1: no further headings; fold places the entry under its section")
    for number, line in enumerate(lines[first:], first + 1):
        if line.startswith(("<<<<<<<", ">>>>>>>", "=======")):
            raise FragmentError(f"{path.name}:{number}: conflict marker")
        content = _block_content(line)
        previous = lines[number - 2] if number > first + 1 else ""
        # GFM 2.1: only spaces and tabs make a line blank (U+00A0 does not).
        underlined = previous.strip(" \t") and SETEXT.fullmatch(content)
        if ATX.match(content) or underlined or HTML_HEADING.search(line):
            raise FragmentError(f"{path.name}:{number}: no further headings; fold places the entry under its section")
    return Fragment(path, text)


def read_fragments(directory: Path) -> list[Fragment]:
    """Validate every fragment; report all problems at once."""
    fragments, errors = [], []
    for path in fragment_paths(directory):
        try:
            fragments.append(read_fragment(path))
        except FragmentError as exc:
            errors.append(str(exc))
    if errors:
        raise FragmentError("\n".join(errors))
    return fragments


def fold_text(changelog: str, fragments: list[Fragment], version: str | None = None,
              date: str | None = None) -> str:
    """Return the changelog with the fragments placed under the target heading."""
    lines = changelog.split("\n")
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == UNRELEASED)
    except StopIteration:
        raise FragmentError(f"CHANGELOG.md has no '{UNRELEASED}' heading") from None
    body = [f.text for f in fragments]
    head, rest = lines[: start + 1], lines[start + 1:]
    if date is not None:
        try:
            parsed = _dt.date.fromisoformat(date)
        except ValueError:
            raise FragmentError(f"invalid calendar date {date!r}, expected YYYY-MM-DD") from None
        if parsed.isoformat() != date:
            raise FragmentError(f"date {date!r} is not YYYY-MM-DD")
    if version is not None:
        if not VERSION.fullmatch(version):
            raise FragmentError(f"version {version!r} is not MAJOR.MINOR.PATCH")
        heading = f"## [{version}] - {date or _dt.date.today().isoformat()}"
        if any(line.strip().startswith(f"## [{version}]") for line in lines):
            raise FragmentError(f"CHANGELOG.md already has a section for {version}")
        head = head + ["", heading]
    while rest and not rest[0].strip():
        rest = rest[1:]
    blocks = "\n\n".join(body)
    middle = ["", blocks, ""] if blocks else [""]
    if version is not None and not blocks and (not rest or rest[0].startswith("## ")):
        middle = ["", "- No notable changes.", ""]
    return "\n".join(head + middle + rest)


def fold(changelog: Path, directory: Path, version: str | None = None, date: str | None = None,
         dry_run: bool = False) -> str:
    """Fold the fragments into ``changelog``; delete them unless ``dry_run``."""
    fragments = read_fragments(directory)
    text = fold_text(changelog.read_text(encoding="utf-8"), fragments, version, date)
    if not dry_run:
        changelog.write_text(text, encoding="utf-8")
        for fragment in fragments:
            fragment.path.unlink()
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="validate every fragment")
    folder = sub.add_parser("fold", help="fold the fragments into CHANGELOG.md and delete them")
    folder.add_argument("--version", help="open a release section MAJOR.MINOR.PATCH for the entries")
    folder.add_argument("--date", help="release date, YYYY-MM-DD (default: today)")
    folder.add_argument("--dry-run", action="store_true", help="print the result; change no file")
    args = parser.parse_args(argv)
    directory, changelog = args.root / "changelog.d", args.root / "CHANGELOG.md"
    try:
        if args.command == "check":
            count = len(read_fragments(directory))
            print(f"{count} changelog fragment(s) valid")
            return 0
        count = len(fragment_paths(directory))
        text = fold(changelog, directory, args.version, args.date, args.dry_run)
    except FragmentError as exc:
        print(exc, file=sys.stderr)
        return 1
    if args.dry_run:
        sys.stdout.write(text)
    else:
        print(f"folded {count} fragment(s) into {changelog.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
