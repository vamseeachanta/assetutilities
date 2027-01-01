# AssetUtilities workflow registry schema (`schema_version: 2`)

> This file is the schema of record for this registry. It follows the cross-repository schema
> agreed in workspace-hub#3295 (that repository is retired). It documents the
> `result:` descriptor owned by workspace-hub#3282 and the invocation/resolver contract.

`docs/registry/workflows.yaml` declares `schema_version: 2` — one documented **additive
superset** (no v3 bump). Adding optional/reserved fields is backward-compatible, so rows
that omit them still validate.

## Resolver contract

A registry resolver reads the top-level `invocation:` key and performs
**`{input}`-only** substitution — it never substitutes `{pkg}`.
Therefore `invocation` MUST embed the literal package name.

## Top-level keys

| Key | Required | Notes |
|---|---|---|
| `schema_version` | yes | integer literal `2`. |
| `invocation` | yes | `"uv run python -m assetutilities {input}"` exactly. Embeds the literal package name; `{input}`-only substitution. |
| `repo`, `issue` | no | legacy/optional metadata. |
| `workflows` | yes | list of workflow rows. |

## Workflow row fields

| Field | Required | Notes |
|---|---|---|
| `id` | yes | unique workflow id. |
| `basename` | yes | engine dispatch key. |
| `input` | yes | example input path (preserved per workspace-hub#3284 discovery). |
| `outputs` | yes | **documentary** CLI-path filenames — see "Result location" below. |
| `test` | yes | the runnable example command. |
| `runtime` | recommended | `fast`/`offline`/… ; `requires-license` carries the license-gate (workspace-hub#3284). |
| `version`/`status`/`latest` | optional | Workflow versioning triple (absent ⇒ `1`/`stable`/latest). |
| `result` | optional | **#3282-owned** result-location descriptor (below). |
| `request_schema`/`response_schema` | reserved | structured (untyped) slots **reserved by workspace-hub#3295**; no `str` invariant; not populated here. |

## Result location (`result:` descriptor — workspace-hub#3282)

```yaml
result:
  kind: files          # "files" (default) | "in_memory"
  key: <cfg key>       # for kind: in_memory — cfg[key] is the payload
  outputs: [...]       # for kind: files — DOCUMENTARY count/reference only
```

- **`kind: files`** (default) — `run_workflow` discovers the **actually emitted** files by
  **globbing the injected embed root** (`<root_folder>/results/`), NOT by matching the row's
  `outputs:` names. The embed-path `file_name` is **cfg-derived** (e.g. `data_exploration` →
  `data_exploration_FST1.csv`), so the real emitted names differ from the registry's CLI-path
  `outputs:` (`input_FST*.csv`). The `save_cfg` cfg-dump `<file_name>.yml` is excluded from the
  emitted-file list and the content hash. `outputs:` degrades to an expected-count cross-check.
  Files that a handler writes elsewhere under the embed root are listed too, for example
  `../combined_doc.dat`. At least one file must be emitted. An empty file has a
  digest and counts as an output. If no files are emitted, `run_workflow` returns
  an error envelope with `result_hash` and `reproducible` both unset (`None`).
- **`kind: in_memory`** — `file_management` and `yaml_utilities` return `cfg[key]`.
  The result hash distinguishes dates, datetimes and times from their ISO text,
  and binary values from their hexadecimal text. For example, an unquoted YAML
  date, the same date in quotes and a mapping such as
  `{"__date__": "2026-01-01"}` produce distinct hashes, even inside a list.
  The encoder escapes keys beginning with `__` at every depth.
  Paths, exact decimals and pandas timestamps also have distinct type tags.
  DataFrames contribute their row and column labels in order, axis names,
  axis and column types, and every cell, including rows omitted from display.
  Each level of a row or column `MultiIndex` contributes its own dtype.
  For any categorical column or level, the hash includes all categories in
  order (even unused ones), their data type and the `ordered` flag.
  A pandas `Interval` contributes both endpoints and which ends are closed.
  A `Period` contributes its ordinal and frequency, so periods with the same
  start and different lengths remain distinct. A pandas
  `Timedelta` contributes its exact integer count and time unit. A column or
  index of missing durations still retains its unit.
  `result_hash` accepts NumPy arrays and scalars without object fields. It hashes
  named fields in selection order, ignoring padding and unselected columns.
  Each field contributes its name, shape, data type and C-order contents.
  A recorded NaN is data. A masked entry in any selected field or an unsupported
  object prevents verification.

`run_workflow(id)` makes the input paths of the example absolute before the run. The keys that
hold them are listed in `INPUT_PATHS` in `assetutilities.workflow_api.runner`. A new workflow
with input files needs an entry there. The wheel contains a copy of the registry and the
examples (`setup.py`), so ids work in an installed package too. `gitpython` is the exception:
its example inspects the repository around it.

## Determinism / provenance fields (disclaimer)

Use an explicit value and unit pair for quantities in run identities and
structured artifacts. For example, write `{"value": 50, "unit": "MPa*m^0.5"}`.
The canonicalizer rejects bare quantities even with nested groups, fractional
powers or spaces around operators. Temperature intervals written with
`delta_degree_Celsius`, `Δ°C` or `Δ°F` also require a pair.
For ambiguous slash-separated text, the canonicalizer looks up the names
in the shared unit registry. Bare `1/s` requires a pair such as
`{"value": 50, "unit": "1/s"}`, while `2026/results.csv` stays a relative path.
Compact timestamps such as `20260101T123000`, quarter labels such as `2026 Q1`,
filenames such as `2026 report.pdf` and words separated only by spaces remain text.

Public artifact projection requires a public redistribution flag and a
license identifier. `UNLICENSED`, `N/A`, `TBD`, `NONE` and `NOASSERTION`
yield an `ambiguous_license` exclusion even with that flag. The check ignores
case and surrounding whitespace in the identifier.

The envelope determinism fields (`input_hash`, `result_hash`, `reproducible`,
`provenance.code_version`) are computed by `assetutilities.workflow_api` (#3282) at runtime —
they are NOT registry fields. The golden-determinism harness + volatile-field spec are
workspace-hub#3283 (deferred to Wave 2).
