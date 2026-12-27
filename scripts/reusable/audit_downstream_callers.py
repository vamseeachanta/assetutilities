#!/usr/bin/env python3
"""Audit static Python callers and possible local copies in local Git repositories.

Example: python scripts/reusable/audit_downstream_callers.py callers.yaml

callers.yaml:
  symbols:
    - assetutilities.common.yml_utilities.ymlInput
    - assetutilities.common.data.ReadData.superseded_xlsx_to_df_by_keyword_search
  consumers:
    - path: ../digitalmodel
      revision: bbcc38728f33ef1da278bd6e321013fccde2c21d
      source: src

Paths are relative to the YAML file. Use full commit IDs for reproducible input.
Source is an optional import root relative to the repository (default .).
Scans tracked .py and .pyi files without importing code, fetching or checking out.
Writes Markdown to stdout. Static evidence only: dynamic imports, wildcard exports,
control flow and runtime dispatch need separate review. List each public import
path for a symbol when its provider lives outside the scanned source.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import io
import keyword
import os
from pathlib import Path, PurePosixPath
import re
import subprocess

import yaml


class ManifestLoader(yaml.SafeLoader):
    """Reject duplicate keys instead of silently replacing an audit target."""

    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value):
            raise ValueError("duplicate YAML key")
        return mapping


def manifest(path):
    if not path.is_file():
        raise ValueError(f"missing or non-regular manifest: {path}")
    config = yaml.load(path.read_text(encoding="utf-8"), Loader=ManifestLoader)
    if not isinstance(config, dict) or set(config) != {"symbols", "consumers"}:
        raise ValueError("expected symbols and consumers")
    for key in config:
        if not isinstance(config[key], list) or not config[key]:
            raise ValueError(f"{key} must be a non-empty list")
    for symbol in config["symbols"]:
        if (
            not isinstance(symbol, str)
            or "." not in symbol
            or any(
                not part.isidentifier() or keyword.iskeyword(part)
                for part in symbol.split(".")
            )
        ):
            raise ValueError(f"expected a qualified Python symbol, got {symbol!r}")
    return sorted(set(config["symbols"])), config["consumers"]


# Disable inherited repository selection, replacement objects and implicit network
# access in partial clones. Read blob IDs directly, bypassing checkout filters.
GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
GIT_ENV.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")


def git(repo, *args, data=None):
    result = subprocess.run(
        ["git", "-C", repo, *args],
        input=data,
        env=GIT_ENV,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}"
        )
    return result.stdout


def snapshot(base, entry):
    if not isinstance(entry, dict) or set(entry) - {"path", "revision", "source"}:
        raise ValueError("expected consumer path, revision and optional source")
    path, rev, source = (
        entry.get("path"),
        entry.get("revision"),
        entry.get("source", "."),
    )
    if not isinstance(path, str) or not path.strip():
        raise ValueError("missing consumer path")
    if not path.isprintable():
        raise ValueError("unsafe consumer path")
    repo = (base / path).resolve()
    if not (repo / ".git").exists() or git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError(f"path must be a Git checkout root: {path}")
    if (
        not isinstance(rev, str)
        or not re.fullmatch(r"[\w][\w./-]*", rev)
        or ".." in rev
    ):
        raise ValueError(f"invalid revision: {rev!r}")
    if (
        not isinstance(source, str)
        or not source
        or (
            source != "."
            and any(not re.fullmatch(r"[\w-]+", part) for part in source.split("/"))
        )
    ):
        raise ValueError(f"invalid source directory: {source!r}")
    try:
        commit = git(
            repo, "rev-parse", "--verify", "--end-of-options", rev + "^{commit}"
        )
    except ValueError as exc:
        raise ValueError(f"cannot resolve revision {rev!r} in {path}") from exc
    commit = commit.decode().strip()
    if re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", rev) and commit != rev.lower():
        raise ValueError(f"ambiguous commit revision: {rev}")
    return repo, commit, source


def python_files(repo, commit, source):
    tree = git(repo, "ls-tree", "-rz", commit, "--", source)
    blobs = []
    for record in tree.split(b"\0")[:-1]:
        header, name = record.split(b"\t", 1)
        if not name.endswith((b".py", b".pyi")):
            continue
        mode, _, oid = header.split()
        path = name.decode()
        if not mode.startswith(b"100") or not path.isprintable():
            raise ValueError(f"unsafe Python source: {path!r}")
        blobs.append((oid, path))
    if not blobs:
        raise ValueError(f"no Python files in source {source!r} at {commit}")

    # Amortize Git startup without buffering an entire repository in memory.
    for offset in range(0, len(blobs), 64):
        batch = blobs[offset : offset + 64]
        request = b"".join(oid + b"\n" for oid, _ in batch)
        data = io.BytesIO(git(repo, "cat-file", "--batch", data=request))
        for oid, path in batch:
            header = data.readline().split()
            if header[:2] != [oid, b"blob"]:
                raise ValueError(f"missing local source blob for {path}")
            content = data.read(int(header[2]))
            if data.read(1) != b"\n":
                raise ValueError(f"incomplete source blob for {path}")
            try:
                yield path, ast.parse(content, filename=path)
            except SyntaxError as exc:
                raise ValueError(f"{path}:{exc.lineno}: {exc.msg}") from exc


def qualified(node, names=None):
    """Follow simple aliases and instances such as reader = Reader()."""
    if isinstance(node, ast.Name):
        return node.id if names is None else names.get(node.id)
    if isinstance(node, ast.Attribute):
        parent = qualified(node.value, names)
        if parent:
            return f"{parent}.{node.attr}"
    if isinstance(node, ast.Call):
        func = qualified(node.func, names)
        if func:
            return func + "()"
    return None


class Scan(ast.NodeVisitor):
    """Collect symbolic references first so module traversal order never matters."""

    def __init__(self, path, source, tree, leaves):
        module = PurePosixPath(path).relative_to(source).with_suffix("")
        self.package = module.name == "__init__"
        self.module = ".".join(module.parent.parts if self.package else module.parts)
        self.public = set()
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets
            ):
                self.public.update(
                    n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant)
                )
        self.leaves = leaves
        self.refs = []
        self.names = self.globals = {}
        self.visit(tree)

    def bind(self, node, local, target, kind):
        self.names[local] = target
        if target and not target.endswith("()"):
            if self.names is self.globals and (self.package or local in self.public):
                kind = "re-export"
            self.refs.append((node.lineno, kind, target, local))

    def visit_Import(self, node):
        for item in node.names:
            local = item.asname or item.name.split(".")[0]
            self.bind(
                item if hasattr(item, "lineno") else node, local, item.name, "import"
            )
            if not item.asname:
                self.names[local] = local

    def visit_ImportFrom(self, node):
        parts = []
        if node.level:
            parts = self.module.split(".")
            up = node.level - int(self.package)
            if up:
                parts = parts[:-up]
        if node.module:
            parts.append(node.module)
        for item in node.names:
            if item.name == "*":
                self.refs.append(
                    (node.lineno, "wildcard (review)", ".".join(parts), "*")
                )
                continue
            target = ".".join([*parts, item.name])
            self.bind(
                item if hasattr(item, "lineno") else node,
                item.asname or item.name,
                target,
                "import",
            )

    def visit_Assign(self, node):
        self.visit(node.value)
        target = qualified(node.value, self.names)
        for name in node.targets:
            if isinstance(name, ast.Name):
                self.bind(name, name.id, target, "alias")

    def visit_AnnAssign(self, node):
        if node.value:
            self.visit(node.value)
            if isinstance(node.target, ast.Name):
                self.bind(
                    node, node.target.id, qualified(node.value, self.names), "alias"
                )

    def visit_FunctionDef(self, node):
        if node.name in self.leaves:
            self.refs.append(
                (node.lineno, "possible copy (review)", node.name, node.name)
            )
        for decorator in node.decorator_list:
            self.visit(decorator)
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                self.visit(base)
        else:
            self.visit(node.args)
        self.names[node.name] = None
        self.visit_scope(node.body, getattr(node, "args", None))

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        self.visit(node.args)
        self.visit_scope([node.body], node.args)

    def visit_scope(self, body, arguments):
        outer = self.names
        self.names = outer.copy()
        if arguments:
            for arg in ast.iter_child_nodes(arguments):
                if isinstance(arg, ast.arg):
                    self.names[arg.arg] = None
        for statement in body:
            self.visit(statement)
        self.names = outer

    def visit_Call(self, node):
        target = qualified(node.func, self.names)
        if target:
            self.refs.append((node.lineno, "call", target, qualified(node.func)))
        self.generic_visit(node)


def resolve(target, bindings):
    """Expand imported module attributes and re-export chains, stopping at cycles."""
    seen = set()
    while True:
        # Keep a call result distinct from its function. Only treat a constructor
        # as a possible owner when the caller accesses an attribute on its result.
        parts = target.replace("().", ".").split(".")
        for end in range(len(parts), 0, -1):
            key = ".".join(parts[:end])
            if key in bindings:
                if key in seen:
                    return None
                seen.add(key)
                target = ".".join([bindings[key], *parts[end:]])
                break
        else:
            return ".".join(parts)


def findings(files, source, symbols):
    leaves = defaultdict(list)
    prefixes = defaultdict(list)
    for symbol in symbols:
        parts = symbol.split(".")
        leaves[parts[-1]].append(symbol)
        for end in range(1, len(parts) + 1):
            prefixes[".".join(parts[:end])].append(symbol)
    bindings = {}
    references = []
    for path, tree in files:
        scan = Scan(path, source, tree, leaves)
        references.extend((path, *ref) for ref in scan.refs)
        for name, target in scan.globals.items():
            key = f"{scan.module}.{name}"
            if target and key != target:
                bindings[key] = target

    rows = set()
    for path, line, kind, target, local in references:
        if kind == "possible copy (review)":
            matches = leaves[target]
        else:
            resolved = resolve(target, bindings)
            matches = prefixes.get(resolved, ())
            if kind == "call":
                matches = [s for s in matches if s == resolved]
        for symbol in matches:
            rows.add((path, line, symbol, kind, local))
    return sorted(rows)


def code(value):
    return "`" + value.replace("`", "&#96;").replace("|", "\\|") + "`"


def report(path):
    symbols, consumers = manifest(path)
    lines = [
        "# Downstream callers",
        "",
        "Same-name definitions need review. No behavioral equivalence is implied.",
    ]
    for entry in consumers:
        repo, commit, source = snapshot(path.parent, entry)
        rows = findings(python_files(repo, commit, source), source, symbols)
        lines.extend(
            [
                "",
                f"## {code(repo.name)} at {code(commit)} (source {code(source)})",
                "",
                "| Symbol | Evidence | Location | Local name |",
                "| --- | --- | --- | --- |",
            ]
        )
        for file, line, symbol, kind, local in rows:
            lines.append(
                f"| {code(symbol)} | {kind} | {code(f'{file}:{line}')} | {code(local)} |"
            )
        for symbol in sorted(set(symbols) - {row[2] for row in rows}):
            lines.append(f"| {code(symbol)} | no static matches | — | — |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("manifest", type=Path, help="callers.yaml")
    args = parser.parse_args()
    try:
        print(report(args.manifest))
    except (OSError, ValueError, SyntaxError, RecursionError, yaml.YAMLError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
