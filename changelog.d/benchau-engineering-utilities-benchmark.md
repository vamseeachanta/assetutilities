### Scored engineering utilities benchmark

- `benchmarks/engineering_utilities/` holds 100 scored cases covering unit conversions (`constants.conversions`,
  `units.domains.metocean`, `units.domains.energy`, the `unit_convert` MCP tool), the S-N curve helper
  (`calculations.sn_curve`, DNV-RP-C203 D curve) and the `math_helpers` interpolation, integration and
  pipe section functions. Expected values come from NIST SP 811, NIST Handbook 44, DNV-RP-C203, EIA and Eurostat,
  or from a closed form shown in each case. Run it with `python benchmarks/engineering_utilities/run.py`;
  `tests/benchmarks/test_bench_engineering_utilities.py` runs it under pytest. All 100 pass: the 10 cases that
  first failed found #398, #399, #400 and #401, now fixed on main.
- Each case needs a nonblank text ID and either a non-empty `expected` mapping or a required exception.
  Boolean expectations require Boolean results. Tolerances must be finite, non-negative real numbers.
- The runner reads YAML 1.2, rejects duplicate keys and merges, and treats clock times as text.
- `linspace` and `sin_linspace` require finite real endpoints and a nonnegative integer
  sample count. Fractional and Boolean counts fail the case before integration.
- Omit `renamed_from` or supply a list of nonblank text IDs. A blank or null field exits with
  status 2 before the runner selects or scores any case.
