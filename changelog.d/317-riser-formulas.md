### Riser formulas: results in the stated units

- `riser_viv.riser_natural_frequency` now returns the pinned-pinned Euler-Bernoulli beam
  frequency `(pi / 2) (n / L)**2 sqrt(EI / m)` in Hz. The former `(n / 2L) sqrt(EI / m)` was in
  m/s. **Results change**: n = 1, L = 100 m, EI = 1e8 N·m², m = 200 kg/m gave 3.5355, now
  0.11107 Hz; the frequency now scales with n² and 1/L². L, EI and m must be positive and
  finite, and n a whole number >= 1; otherwise `ValueError` names the argument (#317).
- `riser_dynamics.tow_out_catenary_tension` now returns the horizontal tension of an
  inextensible catenary that touches down tangentially, `w d cos(theta) / (1 - cos(theta))`.
  The former `w d / tan(theta)` took the suspended length equal to the depth. **Results
  change** at every angle below 90°: w = 1000 N/m, d = 1000 m, 30° gave 1.732e6 N, now
  6.464e6 N; 45° is 2.414 times the former value. NaN, infinite and missing inputs now raise
  `ValueError` (#326).
- `riser_dynamics.crossflow_psd_amplitude` now raises `NotImplementedError` on every call.
  Its expression was a velocity (m/s), not a displacement, and no source establishes the
  intended formula (#318).
