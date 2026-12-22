# Compare two synthetic runs

From the repository root, run the offline example for [#311](https://github.com/vamseeachanta/assetutilities/issues/311).

```sh
uv run python -m examples.algorithm_runs.insight_record_example
```

The JSON separates the input facts, a derived insight and a decision brief.
The inputs below are invented. Each revision consists of the indicated letter
repeated 40 times. No repository, report or dataset exists at these fixture pins.

| Run | Algorithm | Metric | Value | Dataset | Revision |
|---|---|---|---|---|---|
| baseline | alpha v1 | alpha/extent v1 | 0 m | synthetic/alpha | a |
| candidate | alpha v1 | alpha/extent v1 | 2 m | synthetic/alpha | b |

Both fixtures use schema v1 and the same environment. The candidate minus the
baseline gives **2 m**. Reversing the order gives −2 m and changes the insight
ID. Zero is a measurement. A missing observation cannot stand in for it.

Each fact carries its observation, definition, dataset revision and source
report path and commit. The example takes a separate mapping of accepted run
IDs to fixture digests. Changing a fact after that mapping was built invalidates
the comparison. The local `workflow_api.metrics` checks require a successful
run, valid quality, the owning algorithm and a registered definition. The
example also verifies the observation ID, run binding, validation and replay
flags, and the definition digest. Failures belong in run health only.

To see an incompatible pair, call `fixtures(schema_version="v2")` and pass its
rows and mapping to `compare(*rows, accepted)`. The insight lists the changed
field and omits the difference. Changes in algorithm version, environment,
definition version and units have the same effect. The example rejects
comparisons across algorithms or metrics.

The brief links to the insight by ID and always returns `no_decision`. The
timestamp is fixed fixture data. No person has reviewed the result. The two
values establish neither cause nor confidence in an engineering action.

## Review the evidence offline

The example can also render an HTML section. It recomputes the comparison
from the accepted facts and refuses any change to the insight or review.
The section links to the exact JSON record embedded in the page.

```python
from examples.algorithm_runs.insight_record_example import compare, fixtures, render_comparison

rows, accepted = fixtures()
section = render_comparison(compare(*rows, accepted), accepted)
```

The publication ledger records the terminal status from the accepted run.
The rolling report checks that status, the algorithm and the final revision
against the ledger when those fields are present. Older entries without a
status can still support display. A reproducible failure can carry diagnostics
and run health, but cannot publish metric observations. The generic optional
sections reject `metric_observations`, `insights` and `decision_briefs` even
for successes because that formatter cannot verify their derivation or review.
Only the offline example above renders a comparison.

## Publication boundary

The example creates its own synthetic acceptance mapping. A matching digest
can detect a changed fixture, but cannot verify a real publication. A live
consumer must resolve each accepted record against the publication ledger,
exact dataset revision and owning report commit, then obtain human review.
Neither pilot has supplied those verified inputs to this example. It performs
no network access, uploads or report changes.
