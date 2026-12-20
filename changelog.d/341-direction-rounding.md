### Calculation boundaries and rounding (#341)

- Preserve strict spacing, lock-in, load and missing-data thresholds. Report values on the correct side of a limit.
- Use the shorter fatigue life where two S–N segments disagree at the knee. Accumulate small damage contributions independently of bin order.
- Refuse ambiguous interpolation tables and out-of-range queries. Explicit linear extrapolation warns. Integration grids must run in one direction.
- Limit casing collapse to the tool's 40,000–125,000 psi strength range and temperature derating to 400 °F. The combined pipeline screen rejects net external pressure.
