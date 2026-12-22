# ABOUTME: Rolling per-algorithm report renderer (workspace-hub#3431): mandatory
# ABOUTME: Inputs/Outputs, failed-run separation, exact-HF-revision pinning, ledger eligibility.
"""Rolling algorithm report (one per algorithm).

Renders a single HTML report per algorithm summarizing its latest + historical
runs. Implements the #3431 report contract:

- **Mandatory Inputs + Outputs sections**, plus ONLY the optional sections a run
  actually declares (no empty optional scaffolding).
- **Failed runs are clearly separated** from succeeded runs.
- **Every displayed run links to an EXACT Hugging Face revision.** A finalized
  (``pinned``) report REJECTS a moving ref (``main``, ``HEAD``, a branch/tag, a
  short sha); a ``main``/moving ref fails. A draft (unpinned) report tolerates a
  not-yet-pinned revision and is banner-marked ``DRAFT``. This matches the #3433
  Gate B/D lifecycle: drafted UNPINNED, finalized PINNED to an exact revision.
- **Eligibility comes from a SOURCE-REPO ledger** (``publications.jsonl``), NOT
  Hugging Face visibility. A run is displayed iff it is published in the ledger; a
  run's HF ``visible`` flag is deliberately ignored.
- **Output is HTML-safe**: every interpolated value is escaped, so injected markup
  (e.g. ``<script>``) can never survive into the rendered page.

Stdlib-only (``html``, ``re``) plus :mod:`output_contract` for its error type.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
import html
import re

from assetutilities.workflow_api.output_contract import (
    FAILURE_FORBIDDEN_SURFACES,
    OutputContractError,
    assert_surface_allowed,
)

# A run's terminal statuses this report distinguishes.
_SUCCEEDED = "succeeded"
_REPRODUCIBLE_FAILURE = "reproducible_failure"

# Mandatory sections always rendered for every displayed run.
MANDATORY_SECTIONS = ("inputs", "outputs")

# An EXACT git/HF revision: a full 40-char lowercase hex commit sha. A moving ref
# (branch/tag/HEAD/short sha) is NOT exact and fails a finalized report.
_EXACT_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")


def is_exact_revision(revision: Any) -> bool:
    """True iff ``revision`` is an exact (full 40-hex) commit sha.

    A moving ref -- ``main``, ``HEAD``, ``refs/heads/*``, a tag like ``v1.0.0``, or a
    truncated sha -- is NOT exact and returns ``False``.
    """
    return isinstance(revision, str) and bool(_EXACT_REVISION_RE.fullmatch(revision))


def _publications(ledger: Iterable[dict[str, Any]] | None) -> dict:
    """Index accepted publications once, keeping the evidence behind each ID."""
    published = {}
    for entry in ledger or ():
        if not isinstance(entry, dict):
            raise OutputContractError("each ledger entry must be a dict")
        run_id = entry.get("run_id")
        if not run_id:
            continue
        # Older records can carry either marker. When both exist they must agree.
        if entry.get("published", entry.get("state") == "published") is not True:
            continue
        if entry.get("state", "published") != "published":
            continue
        if entry.get("disposition") == "rejected":
            continue
        if run_id in published and published[run_id] != entry:
            raise OutputContractError("conflicting publications for one run")
        published[run_id] = entry
    return published


def eligible_run_ids(ledger: Iterable[dict[str, Any]] | None) -> set:
    """Return explicitly published IDs from the source ledger, ignoring HF visibility."""
    return set(_publications(ledger))


def _esc(value: Any) -> str:
    """HTML-escape any interpolated value (never trust caller-supplied text)."""
    return html.escape("" if value is None else str(value), quote=True)


def _render_kv_section(title: str, items: Any) -> str:
    rows = []
    for item in items or ():
        name = _esc(item.get("name") if isinstance(item, dict) else item)
        value = _esc(item.get("value") if isinstance(item, dict) else "")
        rows.append(f"<li><span class='k'>{name}</span>: <span class='v'>{value}</span></li>")
    body = "\n".join(rows) if rows else "<li class='empty'>(none)</li>"
    return f"<section class='{_esc(title.lower())}'><h4>{_esc(title)}</h4><ul>{body}</ul></section>"


def _render_optional_sections(optional: dict[str, Any] | None) -> str:
    """Render ONLY the optional sections a run actually declares (non-empty)."""
    if optional is None:
        return ""
    if not isinstance(optional, dict):
        raise OutputContractError("run optional sections must be a dict")
    if not optional:
        return ""
    parts = []
    for name, content in optional.items():
        if content in (None, "", [], {}):
            continue  # only-applicable: skip empty optional sections
        # The generic formatter has no derivation or review checks.
        if name in FAILURE_FORBIDDEN_SURFACES:
            raise OutputContractError(f"{name} requires verified evidence outside optional sections")
        parts.append(
            f"<section class='optional optional-{_esc(name)}'>"
            f"<h4>{_esc(name)}</h4><div class='v'>{_esc(content)}</div></section>"
        )
    return "\n".join(parts)


def _render_run(run: dict[str, Any], *, pinned: bool, latest: bool) -> str:
    run_id = _esc(run.get("run_id"))
    status = run.get("status")
    revision = run.get("hf_revision")

    if pinned and not is_exact_revision(revision):
        raise OutputContractError(
            f"finalized (pinned) report requires an EXACT HF revision for run "
            f"{run.get('run_id')!r}; a moving ref {revision!r} fails"
        )

    if status not in (_SUCCEEDED, _REPRODUCIBLE_FAILURE):
        raise OutputContractError("expected a successful run or a reproducible failure")
    raw_optional = run.get("optional")
    if raw_optional is not None and not isinstance(raw_optional, dict):
        raise OutputContractError("run optional sections must be a dict")
    is_failed = status == _REPRODUCIBLE_FAILURE
    if is_failed:
        for surface in raw_optional or ():
            assert_surface_allowed(status, surface)
    css = "run failed-run" if is_failed else "run succeeded-run"
    if latest:
        css += " latest"
    status_label = _esc(status)
    rev_label = _esc(revision) if revision else "(unpinned)"
    rev_html = (
        f"<a class='hf-revision' href='hf://revision/{rev_label}'>{rev_label}</a>"
        if revision else "<span class='hf-revision unpinned'>(unpinned)</span>"
    )

    inputs = _render_kv_section("Inputs", run.get("inputs"))
    outputs = _render_kv_section("Outputs", run.get("outputs"))
    optional = _render_optional_sections(run.get("optional"))
    return (
        f"<article class='{css}' data-run-id='{run_id}'>"
        f"<header><h3>Run {run_id}</h3>"
        f"<span class='status'>{status_label}</span> "
        f"<span class='revision'>{rev_html}</span></header>"
        f"{inputs}{outputs}{optional}</article>"
    )


def render_report(
    *,
    algorithm: str,
    runs: Iterable[dict[str, Any]] | None,
    ledger: Iterable[dict[str, Any]] | None,
    pinned: bool = False,
    title: str | None = None,
) -> str:
    """Render the rolling HTML report for one algorithm.

    ``runs`` is ordered latest-first. Only runs published in the source-repo
    ``ledger`` are displayed (HF visibility ignored). Failed runs are separated into
    their own section. When ``pinned`` (finalized), every displayed run MUST link to
    an EXACT HF revision or :class:`OutputContractError` is raised; otherwise the
    report is banner-marked ``DRAFT (unpinned)``.
    """
    publications = _publications(ledger)

    succeeded, failed = [], []
    seen_run_ids = set()
    first = True
    for run in runs or ():
        if not isinstance(run, dict):
            raise OutputContractError("each run entry must be a dict")
        run_id = run.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise OutputContractError("each run entry must have a nonempty string run_id")
        if run_id in seen_run_ids:
            raise OutputContractError(f"duplicate run_id {run_id!r} in report runs")
        seen_run_ids.add(run_id)
        raw_optional = run.get("optional")
        if raw_optional is not None and not isinstance(raw_optional, dict):
            raise OutputContractError("run optional sections must be a dict")
        publication = publications.get(run_id)
        if publication is None:
            continue
        if publication.get("terminal_status", run.get("status")) != run.get("status"):
            raise OutputContractError("run status differs from the accepted publication")
        for source in (publication, run):
            if source.get("algorithm_id", algorithm) != algorithm:
                raise OutputContractError("run does not belong to the report algorithm")
        if (
            pinned and "hf_revision" in publication
            and publication["hf_revision"] != run.get("hf_revision")
        ):
            raise OutputContractError("run revision differs from the accepted publication")
        rendered = _render_run(run, pinned=pinned, latest=first)
        first = False
        if run.get("status") == _REPRODUCIBLE_FAILURE:
            failed.append(rendered)
        else:
            succeeded.append(rendered)

    banner = "FINAL (pinned)" if pinned else "DRAFT (unpinned)"
    heading = _esc(title or f"Rolling report: {algorithm}")

    succeeded_html = (
        "<section class='successful-runs'><h2>Successful runs (latest first)</h2>"
        + ("\n".join(succeeded) if succeeded else "<p class='empty'>(no successful runs)</p>")
        + "</section>"
    )
    failed_html = (
        "<section class='failed-runs'><h2>Failed runs (separated)</h2>"
        + ("\n".join(failed) if failed else "<p class='empty'>(no failed runs)</p>")
        + "</section>"
    )

    return (
        f"<main class='algorithm-report' data-algorithm='{_esc(algorithm)}'>"
        f"<header><h1>{heading}</h1>"
        f"<div class='lifecycle-banner'>{_esc(banner)}</div></header>"
        f"{succeeded_html}{failed_html}</main>"
    )
