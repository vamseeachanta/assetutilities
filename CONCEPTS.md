# Test selection

- **Scope** describes how broadly CI runs tests for a change. A `skip`
  scope still runs the smoke tests. A path's own scope can differ from the
  scope of the complete change.
- **Target** is a test file or directory passed to pytest. Several paths
  can select the same target.
- **Contract route** maps an exact path or prefix to tests outside the
  usual module lookup. More than one prefix can match.

See [diagnosing a missing selection reason](docs/solutions/test-target-reasons.md).
