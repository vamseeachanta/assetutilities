#!/usr/bin/env python3
"""Summarize recorded trial evidence; never execute or install a plugin."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

# Source: trial epic, "Success criteria (the go/no-go gate)":
# https://github.com/vamseeachanta/assetutilities/issues/81
CRITERIA = (
    "install_clean",
    "advisory_value",
    "plan_work",
    "compound_capture",
    "rollout_recommendation",
)
STATUSES = ("PASS", "FAIL", "NOT_EVALUATED")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_keys(value, keys):
    require(isinstance(value, dict), "expected an object")
    require(set(value) == set(keys), "missing or unknown fields")


def require_text(value):
    require(isinstance(value, str) and bool(value.strip()), "expected nonempty text")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("non-finite JSON number")


def verify_evidence(evidence, root):
    """Require the original evidence bytes to remain available locally."""
    require(isinstance(evidence, list), "evidence must be an array")
    seen = set()
    for item in evidence:
        require_keys(item, ("path", "sha256"))
        relative = item["path"]
        require_text(relative)
        path = PurePosixPath(relative)
        require(
            not path.is_absolute()
            and not PureWindowsPath(relative).drive
            and "\\" not in relative
            and all(part not in {"", ".", ".."} for part in relative.split("/")),
            "evidence paths must be relative without traversal",
        )
        # FIPS 180-4, section 6.2.2: SHA-256 produces 256 bits, hence 64 hex digits.
        # https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.180-4.pdf
        require(
            isinstance(item["sha256"], str)
            and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None,
            "expected a lowercase SHA-256 digest",
        )
        artifact = (root / relative).resolve()
        require(root in artifact.parents, "evidence path escapes root")
        require(artifact.is_file(), "evidence must be a regular file")
        with artifact.open("rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode), "evidence must be a regular file")
            require(info.st_size > 0, "empty evidence file")
            file_id = (info.st_dev, info.st_ino)
            require(file_id not in seen, "duplicate evidence file")
            seen.add(file_id)
            digest = hashlib.sha256()
            # A 64 KiB buffer bounds memory while streaming large evidence files.
            # This is an implementation choice, not an acceptance threshold.
            for block in iter(lambda: stream.read(65536), b""):
                digest.update(block)
        if digest.hexdigest() != item["sha256"]:
            raise ValueError("evidence digest mismatch")


def verify_plugin(plugin, repo):
    """Read the committed plugin manifest, independent of local edits or tags."""
    require(
        repo is not None and repo.is_dir(),
        "passing observations require an existing --plugin-repo directory",
    )
    revision = plugin["revision"]
    manifest = "plugins/compound-engineering/.claude-plugin/plugin.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Forbid all transports, including fallback fetching from a partial clone.
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")

    def git(*args):
        result = subprocess.run(
            ["git", "--no-replace-objects", *args],
            cwd=repo,
            env=env,
            capture_output=True,
        )
        require(result.returncode == 0, "plugin commit or manifest unavailable locally")
        return result.stdout

    inside_git_dir = git("rev-parse", "--is-inside-git-dir").strip() == b"true"
    is_bare = git("rev-parse", "--is-bare-repository").strip() == b"true"
    if is_bare:
        # Every directory inside a bare repository reports an empty prefix,
        # so only identity with the Git directory itself proves the root.
        raw = git("rev-parse", "--absolute-git-dir")
        # Git ends the path with exactly one LF; a final LF in the name stays.
        git_dir = Path(os.fsdecode(raw.removesuffix(b"\n")))
        require(git_dir.samefile(repo), "supply the plugin repository root")
    else:
        # An empty prefix is also reported outside a configured core.worktree,
        # so require that the work tree's top level is this exact directory.
        require(
            not inside_git_dir
            and git("rev-parse", "--is-inside-work-tree").strip() == b"true",
            "supply the plugin repository root",
        )
        top = Path(os.fsdecode(git("rev-parse", "--show-toplevel").removesuffix(b"\n")))
        require(top.samefile(repo), "supply the plugin repository root")
    # Reject branches or tags named like a 40-hex commit ID and annotated tag OIDs.
    require(
        git("cat-file", "-t", revision).strip() == b"commit"
        and git("rev-parse", "--verify", f"{revision}^{{commit}}").strip()
        == revision.encode("ascii"),
        "expected a plugin commit",
    )
    # Git stores a symlink's destination as a blob too. Inspect the tree mode
    # before reading JSON, without consulting or changing the working tree.
    entries = [
        item
        for item in git("ls-tree", "-z", revision, "--", manifest).split(b"\0")
        if item
    ]
    require(len(entries) == 1, "expected a regular plugin manifest")
    header, sep, entry_path = entries[0].partition(b"\t")
    parts = header.split(b" ")
    require(
        sep == b"\t"
        and entry_path == manifest.encode("ascii")
        and len(parts) == 3
        and parts[0] in {b"100644", b"100755"}
        and parts[1] == b"blob",
        "expected a regular plugin manifest",
    )
    data = json.loads(
        git("cat-file", "blob", parts[2].decode("ascii")),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )
    require(
        isinstance(data, dict)
        and data.get("name") == "compound-engineering"
        and data.get("version") == plugin["version"],
        "plugin name or version does not match the committed manifest",
    )


def evaluate(record, root, plugin_repo=None):
    """Summarize observations without conferring adoption authority."""
    require_keys(record, ("schema_version", "plugin", "criteria"))
    # Version of this local record format; unrelated to the plugin release.
    require(
        isinstance(record["schema_version"], int)
        and not isinstance(record["schema_version"], bool)
        and record["schema_version"] == 1,
        "unsupported schema version",
    )
    require_keys(record["plugin"], ("version", "revision"))
    require_text(record["plugin"]["version"])
    revision = record["plugin"]["revision"]
    # This record format supports full SHA-1 Git IDs (40 hex digits) only.
    # Git's "Object names" documents SHA-1 and SHA-256 (64 hex digits):
    # https://git-scm.com/docs/hash-function-transition#_object_names
    require(
        revision is None
        or (isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision)),
        "plugin revision must be a full lowercase Git commit ID or null",
    )
    require_keys(record["criteria"], CRITERIA)
    root = root.resolve()
    require(root.is_dir(), "evidence root must be a directory")
    counts = {status: 0 for status in STATUSES}
    for name in CRITERIA:
        criterion = record["criteria"][name]
        require_keys(criterion, ("status", "reason", "evidence"))
        require(criterion["status"] in STATUSES, "unknown criterion status")
        require_text(criterion["reason"])
        if criterion["status"] != "NOT_EVALUATED" and not criterion["evidence"]:
            raise ValueError("observed criteria require evidence")
        if criterion["status"] == "PASS":
            require(
                revision is not None, "passing observations require a pinned revision"
            )
        verify_evidence(criterion["evidence"], root)
        counts[criterion["status"]] += 1
    if counts["PASS"]:
        verify_plugin(record["plugin"], plugin_repo)
    ready = counts["PASS"] == len(CRITERIA)
    disposition = "ready_for_review" if ready else "defer"
    if counts["FAIL"]:
        disposition = "do_not_roll_out"
    return {
        "disposition": disposition,
        "ready_for_maintainer_review": ready,
        "counts": counts,
        "plugin": record["plugin"],
        "criteria": record["criteria"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--root", required=True, type=Path, help="Local evidence root")
    parser.add_argument(
        "--plugin-repo",
        type=Path,
        help="Local plugin source repository, required for any PASS",
    )
    args = parser.parse_args(argv)
    try:
        record = json.loads(
            args.record.read_text(encoding="utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
        report = evaluate(record, args.root, args.plugin_repo)
    except (OSError, RuntimeError):
        print(
            "invalid trial record: record or evidence unavailable or unresolvable",
            file=sys.stderr,
        )
        return 2
    except ValueError as exc:
        print(f"invalid trial record: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ready_for_maintainer_review"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
