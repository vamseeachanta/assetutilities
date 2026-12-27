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
    """Return every static target of a name chain, following aliases and instances.

    ``names`` maps each local name to a tuple of possible targets, None for a local
    value. Without ``names`` the single spelled-out chain is returned.
    """
    if isinstance(node, ast.Name):
        if names is None:
            return [node.id]
        return [t for t in names.get(node.id, ()) if t]
    if isinstance(node, ast.Attribute):
        return [f"{p}.{node.attr}" for p in qualified(node.value, names)]
    if isinstance(node, ast.Call):
        return [f + "()" for f in qualified(node.func, names)]
    if isinstance(node, ast.NamedExpr):
        return [node.target.id] if names is None else qualified(node.value, names)
    return []


class Frame:
    """A function or module scope: its current names, every binding it ever made
    and the deferred bodies (functions, lambdas, generators) that run later
    against those bindings, each as (callback, parameters)."""

    def __init__(self, names):
        self.names = names
        self.history = defaultdict(set)
        for name, targets in names.items():
            self.history[name].update(targets)
        self.pending = []


class Scan(ast.NodeVisitor):
    """Collect symbolic references first so module traversal order never matters.

    Statements run in order. A function, lambda or generator body runs later, so
    it is scanned after its defining scope ends, and each free name may hold any
    value its defining function or module scope ever bound. Methods and
    comprehension bodies skip the class namespace. A public module name is
    recorded as its own target so local callers match the public path.
    """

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
        self.comprehensions = 0
        self.refs = []
        self.frame = Frame({})
        self.names = self.globals = self.frame.names
        self.history = self.frame.history
        self.run(self.frame, tree.body)

    def run(self, frame, body):
        saved = self.frame, self.names, self.history
        self.frame, self.names, self.history = frame, frame.names, frame.history
        if callable(body):
            body()
        else:
            for statement in body:
                self.visit(statement)
        while frame.pending:
            callback, arguments = frame.pending.pop(0)
            inner = Frame({k: tuple(v) for k, v in frame.history.items()})
            if arguments:
                for arg in [
                    *arguments.posonlyargs,
                    *arguments.args,
                    *arguments.kwonlyargs,
                    arguments.vararg,
                    arguments.kwarg,
                ]:
                    if arg:
                        inner.names[arg.arg] = (None,)
                        inner.history[arg.arg] = {None}
            self.run(inner, callback)
        self.frame, self.names, self.history = saved

    def assign(self, local, targets):
        self.names[local] = tuple(targets)
        self.history[local].update(targets)

    def bind(self, node, local, targets, kind):
        targets = list(targets) or [None]
        self.assign(local, targets)
        public = self.names is self.globals and (self.package or local in self.public)
        exported = False
        for target in targets:
            if target and not target.endswith("()"):
                if public:
                    kind, exported = "re-export", True
                self.refs.append((node.lineno, kind, target, local))
        own = f"{self.module}.{local}" if self.module else local
        if exported and own not in targets:
            # Keep the provider last: findings() binds the public path to it.
            self.assign(local, [own, *targets])
            self.refs.append((node.lineno, kind, own, local))

    def store(self, target, value):
        """Bind an assignment target, pairing literal tuples element by element.

        ``value`` is the assigned expression, or None when it is unknown.
        """
        if isinstance(target, ast.Name):
            names = qualified(value, self.names) if value is not None else []
            self.bind(target, target.id, names, "alias")
        elif isinstance(target, ast.Starred):
            self.store(target.value, None)
        elif isinstance(target, (ast.Tuple, ast.List)):
            paired = (
                isinstance(value, (ast.Tuple, ast.List))
                and len(value.elts) == len(target.elts)
                and not any(
                    isinstance(e, ast.Starred) for e in [*value.elts, *target.elts]
                )
            )
            for index, element in enumerate(target.elts):
                self.store(element, value.elts[index] if paired else None)
        else:
            self.visit(target)

    def visit_Import(self, node):
        for item in node.names:
            local = item.asname or item.name.split(".")[0]
            self.bind(
                item if hasattr(item, "lineno") else node, local, [item.name], "import"
            )
            if not item.asname:
                self.assign(local, [local])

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
                [target],
                "import",
            )

    def visit_Assign(self, node):
        self.visit(node.value)
        # Targets run after the value, left to right: obj(...).attr = value calls.
        for target in node.targets:
            self.store(target, node.value)

    def visit_NamedExpr(self, node):
        self.visit(node.value)
        targets = qualified(node.value, self.names)
        self.bind(node.target, node.target.id, targets, "alias")
        if self.names is not self.frame.names and self.comprehensions:
            # Inside a comprehension it binds the enclosing function or module.
            saved, self.names = self.names, self.frame.names
            self.assign(node.target.id, targets or [None])
            self.names = saved

    def visit_AnnAssign(self, node):
        self.visit(node.annotation)
        if node.value:
            self.visit(node.value)
        if isinstance(node.target, ast.Name):
            if node.value:
                self.bind(
                    node, node.target.id, qualified(node.value, self.names), "alias"
                )
        else:
            self.visit(node.target)

    def visit_FunctionDef(self, node):
        if node.name in self.leaves:
            self.refs.append(
                (node.lineno, "possible copy (review)", node.name, node.name)
            )
        for decorator in node.decorator_list:
            self.visit(decorator)
        if isinstance(node, ast.ClassDef):
            for base in [*node.bases, *node.keywords]:
                self.visit(base)
            # A class body runs now and sees its function or module scope,
            # never an enclosing class body. The class name binds afterwards.
            saved = self.names, self.history
            self.names, self.history = self.frame.names.copy(), defaultdict(set)
            for statement in node.body:
                self.visit(statement)
            self.names, self.history = saved
            self.assign(node.name, [None])
        else:
            # Defaults and annotations, including the return one, run now.
            self.visit(node.args)
            if node.returns:
                self.visit(node.returns)
            self.assign(node.name, [None])
            self.frame.pending.append((node.body, node.args))

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        self.visit(node.args)
        self.frame.pending.append(([ast.Expr(node.body)], node.args))

    def comprehension(self, node):
        """Scan a comprehension after its first iterable.

        It runs in its own scope that sees the function or module scope, never a
        class body. Its loop targets are local values.
        """
        saved = self.names
        self.names = self.frame.names.copy()
        self.comprehensions += 1
        for index, generator in enumerate(node.generators):
            if index:
                self.visit(generator.iter)
            self.store(generator.target, None)
            for condition in generator.ifs:
                self.visit(condition)
        for part in ("elt", "key", "value"):
            if hasattr(node, part):
                self.visit(getattr(node, part))
        self.comprehensions -= 1
        self.names = saved

    def visit_ListComp(self, node):
        # The first iterable runs now, in the current scope.
        self.visit(node.generators[0].iter)
        self.comprehension(node)

    visit_SetComp = visit_DictComp = visit_ListComp

    def visit_GeneratorExp(self, node):
        # Only the first iterable runs now; the body runs when consumed.
        self.visit(node.generators[0].iter)
        self.frame.pending.append((lambda: self.comprehension(node), None))

    def visit_Call(self, node):
        local = "".join(qualified(node.func))
        for target in qualified(node.func, self.names):
            self.refs.append((node.lineno, "call", target, local))
        self.generic_visit(node)


def resolve(target, bindings):
    """Return each name a target takes along its re-export chain, stopping at cycles.

    A caller of a public re-export matches both the public path and the provider.
    """
    seen = set()
    # Keep a call result distinct from its function. Only treat a constructor
    # as a possible owner when the caller accesses an attribute on its result.
    chain = [target.replace("().", ".")]
    while True:
        parts = chain[-1].split(".")
        for end in range(len(parts), 0, -1):
            key = ".".join(parts[:end])
            if key in bindings:
                if key in seen:
                    return chain
                seen.add(key)
                chain.append(
                    ".".join([bindings[key], *parts[end:]]).replace("().", ".")
                )
                break
        else:
            return chain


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
        for name, targets in scan.globals.items():
            key = f"{scan.module}.{name}"
            target = targets[-1] if targets else None
            if target and key != target:
                bindings[key] = target

    rows = set()
    for path, line, kind, target, local in references:
        if kind == "possible copy (review)":
            matches = leaves[target]
        else:
            matches = {
                symbol
                for name in resolve(target, bindings)
                for symbol in prefixes.get(name, ())
                if kind != "call" or symbol == name
            }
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
