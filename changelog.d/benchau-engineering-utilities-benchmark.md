### Scored engineering utilities benchmark

- `benchmarks/engineering_utilities/` holds 100 scored cases covering unit conversions (`constants.conversions`,
  `units.domains.metocean`, `units.domains.energy`, the `unit_convert` MCP tool), the S-N curve helper
  (`calculations.sn_curve`, DNV-RP-C203 D curve) and the `math_helpers` interpolation, integration and
  pipe section functions. Expected values come from NIST SP 811, NIST Handbook 44, DNV-RP-C203, EIA and Eurostat,
  or from a closed form shown in each case. Run it with `python benchmarks/engineering_utilities/run.py`;
  `tests/benchmarks/test_bench_engineering_utilities.py` runs it under pytest. All 100 pass: the 10 cases that
  first failed found #398, #399, #400 and #401, now fixed on main.
- The runner fails a case whose `expected` mapping is empty or missing, scores a Boolean expectation only against a
  Boolean result (so `0.0` no longer passes `false`), and names a case that has no text id.
