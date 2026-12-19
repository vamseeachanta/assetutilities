### Calculations: units and references for the pipeline, casing and life cycle cost functions

- 15 functions in `lifecycle_cost`, `lifecycle_cost_mcp`, `pipeline_dnv`, `casing_pipe` and
  `casing_pipe_mcp` now state the unit of every numeric argument and of the result, and a
  reference line, and are off the docstring-contract allow-list (#283). Docstrings only;
  no numerical change.
- `pipeline_dnv.buckle_arrest_capacity` (no source, #192) and
  `polynomial.Polynomial.evaluate_polynomial` (empty stub, #331) stay on the list.
