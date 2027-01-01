# ABOUTME: Typed ResultEnvelope + determinism/provenance helpers for the
# ABOUTME: deterministic workflow API (workspace-hub#3282). Stdlib-only, no Pydantic.
"""ResultEnvelope and determinism helpers.

The ``ResultEnvelope`` is the typed contract the whole deterministic-workflow
epic (workspace-hub#3281) exposes. It is a plain stdlib :func:`dataclasses.dataclass`
(NOT Pydantic) so the shared library carries no hard third-party dependency;
serialization is via explicit :meth:`ResultEnvelope.to_dict` /
:meth:`ResultEnvelope.from_dict`.

Determinism fields are COMPUTED, never hardcoded:

- ``input_hash`` -- sha256 over the caller cfg with volatile top-level keys pruned.
- ``result_hash`` -- for ``kind: files`` payloads, a content hash keyed by sorted
  result-relative path (temporary-root-independent AND content-sensitive).
- ``reproducible`` -- ``None`` unless an opt-in double-run verification is requested.
- ``provenance.code_version`` -- ``{package_version, git_sha}``, parameterized by
  package so each adopting repo stamps its OWN version (workspace-hub#3287).
"""

from __future__ import annotations

from collections.abc import Callable
import dataclasses
import datetime
import hashlib
import importlib.metadata
import json
import os
import subprocess
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PurePath

# Volatile top-level cfg keys excluded from input_hash: they carry absolute
# paths, resolved folders, timestamps, and per-run scaffolding that would make
# the hash location-/time-dependent without reflecting a real input change.
VOLATILE_TOP_KEYS = {"Analysis", "default", "cfg_array"}


def _sha256_hexdigest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _git_sha_or_none() -> str | None:
    """Best-effort ``git rev-parse HEAD`` for the package source tree.

    Returns ``None`` when git is unavailable, times out, or the source is not a
    checkout (e.g. installed from a wheel). Any other error is raised.
    """
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=here,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if out.returncode == 0:
            sha = out.stdout.strip()
            return sha or None
    except (OSError, subprocess.SubprocessError):  # no git binary, or it timed out
        return None
    return None


def code_version(package_name: str = "assetutilities") -> dict:
    """Return ``{package_version, git_sha}`` for ``package_name``.

    Parameterized so each adopting repo stamps its own version
    (workspace-hub#3287): a hardcoded "assetutilities" would make an assethold
    or digitalmodel envelope report the wrong package version. Both keys are
    always present; ``git_sha`` may be ``None``.
    """
    try:
        pkg_version = importlib.metadata.version(package_name)
    except importlib.metadata.PackageNotFoundError:
        pkg_version = None
    return {"package_version": pkg_version, "git_sha": _git_sha_or_none()}


def make_provenance(
    input_hash_value: str | None,
    *,
    package_name: str = "assetutilities",
    standard_revisions: list | None = None,
    data_as_of: str | None = None,
) -> dict:
    """Assemble the ``provenance`` block for an envelope."""
    return {
        "code_version": code_version(package_name),
        "standard_revisions": list(standard_revisions or []),
        "data_as_of": data_as_of,
        "input_hash": input_hash_value,
    }


def canonical_input(cfg: dict) -> str:
    """Canonical JSON of the caller cfg with volatile top-level keys pruned."""
    pruned = {k: v for k, v in cfg.items() if k not in VOLATILE_TOP_KEYS}
    return json.dumps(pruned, sort_keys=True, default=str)


def input_hash(cfg: dict) -> str:
    """Content hash of the non-volatile input cfg."""
    return _sha256_hexdigest(canonical_input(cfg))


def _encode_result(value: object) -> object:
    """Encode JSON data, YAML scalars, paths, decimals, NumPy and pandas results.

    Recorded missing values and temporal data are valid results. Reject masked
    NumPy entries, object arrays and values without a supported representation.
    Reserve keys starting with exactly two underscores for type tags. Escape
    every user key beginning with two or more, including already escaped keys.
    """
    if isinstance(value, dict):
        return {
            ("_" + k if isinstance(k, str) and k.startswith("__") else k): _encode_result(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_encode_result(item) for item in value]
    if type(value) in (datetime.date, datetime.datetime, datetime.time):
        return {f"__{type(value).__name__}__": value.isoformat()}
    if type(value) is bytes:
        return {"__bytes__": value.hex()}
    if isinstance(value, PurePath):
        return {"__path__": value.as_posix()}
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if type(value).__module__.startswith("pandas."):
        import pandas as pd

        if value is pd.NaT or value is pd.NA:
            return {"__missing__": str(value)}
        if isinstance(value, pd.Timestamp):
            return {"__timestamp__": value.isoformat()}
        if isinstance(value, pd.Timedelta):
            # asm8 preserves the original integer ticks and their resolution.
            return {"__timedelta__": _encode_result(value.asm8)}
        if isinstance(value, pd.Interval):
            return {"__interval__": _encode_result((value.left, value.right, value.closed))}
        if isinstance(value, pd.Period):
            return {"__period__": [value.ordinal, value.freqstr]}
        if isinstance(value, pd.DataFrame):
            # A MultiIndex reports "object" even for ordered categorical levels.
            types = list(value.dtypes)
            for axis in (value.index, value.columns):
                types.extend(axis.dtypes if isinstance(axis, pd.MultiIndex) else [axis.dtype])
            dtypes = []
            for dtype in types:
                if isinstance(dtype, pd.CategoricalDtype):
                    dtypes.append({
                        "ordered": bool(dtype.ordered),
                        "categories_dtype": str(dtype.categories.dtype),
                        "categories": _encode_result(dtype.categories.tolist()),
                    })
                else:
                    dtypes.append(str(dtype))
            # A mapping can drop duplicate columns and to_dict converts NA to None.
            return {
                "__dataframe__": [_encode_result(col.tolist()) for _, col in value.items()],
                "dtypes": dtypes,
                "index": _encode_result((list(value.index.names), value.index.tolist())),
                "columns": _encode_result((list(value.columns.names), value.columns.tolist())),
            }

    # Keep plain JSON workflows independent of NumPy.
    if hasattr(value, "__array_interface__"):
        import numpy as np

        if not isinstance(value, (np.ndarray, np.generic)) or value.dtype.hasobject:
            raise TypeError("result must be a non-object NumPy array or scalar")
        array = np.asanyarray(value)
        if array.dtype.names is not None:
            # Views retain the original offsets and may hide columns. Visit
            # fields in logical order, carrying each field's mask with it.
            return {
                "__fields__": [(name, _encode_result(array[name])) for name in array.dtype.names],
                "shape": array.shape,
            }
        if np.ma.getmask(array).any():
            raise ValueError("result array has masked entries; fill or drop them first")
        return {
            "__ndarray__": hashlib.sha256(np.asarray(array).tobytes(order="C")).hexdigest(),
            "shape": array.shape,
            "dtype": array.dtype.str,
        }
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise TypeError(f"unsupported result type: {type(value).__name__}")


def _nonblank_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _file_entry(record) -> tuple[str, str]:
    """Return ``(path, sha256)`` for one output record, refusing missing evidence."""
    if not isinstance(record, dict):
        raise ValueError(f"file output must be a mapping, got {type(record).__name__}")
    path = record["relative_path"] if "relative_path" in record else record.get("basename")
    if not _nonblank_text(path):
        raise ValueError(f"file output needs a nonblank relative_path or basename, got {path!r}")
    digest = record.get("sha256")
    if not _nonblank_text(digest):
        raise ValueError(f"file output {path!r} needs a nonblank sha256 digest, got {digest!r}")
    return path, digest


def result_hash(payload: dict) -> str:
    """Hash a result dict containing files or supported in-memory data.

    For ``kind == "files"`` the canonical form is
    ``sorted((relative_path, sha256))`` over the per-file content digests already
    computed by ``extract_result``. The ``outputs`` list or tuple must contain
    at least one record. Legacy records without ``relative_path``
    use ``basename``. The temporary root is excluded, while a directory-only
    move or a changed output byte changes the hash. A file record whose path
    or ``sha256`` is missing, not text or blank raises ``ValueError``: missing
    content evidence must never hash to a value a rerun can match. For any
    other ``kind`` the payload itself is hashed. See :func:`_encode_result`
    for supported non-JSON values.
    """
    if not isinstance(payload, dict):
        raise ValueError("result payload must be a dict")
    if payload.get("kind") == "files":
        outputs = payload.get("outputs")
        if not isinstance(outputs, (list, tuple)) or not outputs:
            raise ValueError("file outputs must contain at least one emitted file")
        canon = {
            "kind": "files",
            "files": sorted(_file_entry(f) for f in outputs),
        }
    else:
        canon = _encode_result(payload)
    return _sha256_hexdigest(json.dumps(canon, sort_keys=True))


def compute_reproducible(rerun_fn: Callable[[], str], first_hash: str, verify: bool) -> bool | None:
    """Opt-in determinism check.

    ``verify=False`` returns ``None`` ("not checked") -- an honest default, never
    a fabricated ``True``. ``verify=True`` runs ``rerun_fn`` (a fresh embed run in
    its OWN root_folder) and compares the measured content hashes.
    """
    if not verify:
        return None
    second_hash = rerun_fn()
    return (
        all(isinstance(h, str) and h.strip() for h in (first_hash, second_hash))
        and second_hash == first_hash
    )


@dataclass
class ResultEnvelope:
    """Typed, side-effect-free result of an in-process workflow run."""

    workflow_id: str
    status: str  # "ok" | "error"
    result: dict
    provenance: dict
    determinism: dict
    confidence: dict | None = None
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ResultEnvelope":
        return cls(
            workflow_id=data["workflow_id"],
            status=data["status"],
            result=data.get("result", {}),
            provenance=data.get("provenance", {}),
            determinism=data.get("determinism", {}),
            confidence=data.get("confidence"),
            warnings=list(data.get("warnings", [])),
        )


def utc_now_iso() -> str:
    """Timestamp helper for ``provenance.data_as_of`` (UTC, second precision)."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
