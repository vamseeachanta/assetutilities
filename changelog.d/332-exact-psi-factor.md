### Pressure conversions use the exact psi factor; negative depth refused

- `constants.conversions` computes the psi factor from the exact definitions
  (0.45359237 kg, 9.80665 m/s², 0.0254 m): 1 psi = 6894.757293168361 Pa, 1 MPa = 145.03773773 psi.
  **Results change** by 4.2e-8 relative in `psi_to_mpa`, `mpa_to_psi`, `kpa_to_psi` and
  `psi_to_kpa`: `mpa_to_psi(1.0)` gave 145.0377438, now 145.0377377; `psi_to_mpa(5000.0)` gave
  34.47378502, now 34.47378647 MPa (#332).
- `depth_to_pressure_kpa` raises `ValueError` naming `depth_m` for a negative, NaN, infinite or
  missing depth; results for depths of zero or more do not change (#333).
