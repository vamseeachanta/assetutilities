# Riser and pipeline calculations before the move

Digitalmodel already covers parts of the calculation set. Its pipeline
checks, default lock-in band and fatigue curve near the knee give different
answers. Keep those methods separate.

The inventory compares [assetutilities e4712de](https://github.com/vamseeachanta/assetutilities/tree/e4712de8df4b3258f8267df001b639efaf9c8cf3/src/assetutilities/calculations)
with [digitalmodel d28bf0239](https://github.com/vamseeachanta/digitalmodel/tree/d28bf0239fae441a7765cf08872ff8d55380aed7/src/digitalmodel)
before migration. Each heading gives the old file under `src/assetutilities/calculations`
and destination under `src/digitalmodel`. Function names stay the same.
Other digitalmodel paths are also relative to `src/digitalmodel`.

Differences are digitalmodel minus assetutilities on the stated synthetic
inputs in Python 3.12. Zero applies only to the example. "Partial" identifies
a shared calculation with a different interface or range. "No" means no
equivalent calculation was found. Where no like-for-like result exists, the difference is marked
**not established**.
These observations describe compatibility. They do not qualify a method.

## Migration verification

The 52 original signatures include 51 calculations and one withdrawn
entry point. In a paired checkout, the original and transferred functions
gave identical results or the same refusal in 54 comparisons. Inputs came
from `scripts/audits/input_sweep.py` plus two cases omitted by that audit.
The frequency case uses 1 Hz, 0 and 1 psi internal and external pressure,
1 in², 2 ft and π² lbf. The withdrawn function takes six unit inputs and
raises `NotImplementedError`. The destination tests use hand calculations
and existing assertions in `tests/modules/calculations/test_sn_curve.py`
and `test_pipeline_dnv_arithmetic.py` as independent checks.

Deploy digitalmodel first. The old paths load it on demand and issue a
deprecation warning. The JSON adapter and older Python callers keep their
original units, argument names and defaults. The pinned source used for CI
and the gallery is listed in `.github/actions/calculation-source/action.yml`.

## drilling_riser.py → drilling_riser/screening.py

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `gardner_bottom_tension` | No, submerged weight less BOP | not established |
| `gardner_top_tension` | No, signed segment sum from the bottom | not established |
| `kim_natural_frequency_with_pressure` | No, pressure adjustment using weight divided by π² | not established |
| `grant_faired_drag_coefficient` | No | not established |
| `jacobsen_suppression_damage_ratio` | No | not established |
| `dsouza_flex_riser_effective_weight` | Partial, `subsea/catenary_riser/effective_weight.py` · `EffectiveWeightCalculator.calculate` | Dry weight 3938.054877994654 less buoyancy 1974.343720625548 in consistent force/length units. Δ 0 |
| `vandiver_lock_in_velocity` | Yes, `wind/vortex.py` · `critical_speed` | 1 Hz, diameter 2 ft, St 0.2 give 10 ft/s. Δ 0 |
| `miller_mud_column_pressure` | Yes, `well/drilling/dual_gradient.py` · `DualGradientScreen.bhp_conventional` | 10 ppg at 1000 ft gives 520 psi. Δ 0 |
| `imas_scr_response_amplification` | No | not established |
| `berner_riser_effective_tension` | Partial, `drilling_riser/stackup.py` · `effective_tension` omits offset | 10 − 2 × 3 + 1 lbf gives 5 lbf. Δ 0 after adding offset to the full-depth result |

### Pressure adjustment evidence (#325)

The likely match for the abbreviated Kim reference is
[Kim and Hibbard, OTC-2192-MS (1975)](https://doi.org/10.4043/2192-MS).
Its public abstract describes wave forces, particle velocities and hydrodynamic
coefficients. It does not establish the pressure correction for a suspended
riser. The full paper has not been verified. Treat the function name as a
legacy identifier and the normalization as unqualified.

For the implemented units, pressure difference (psi) times area (in²) gives
a force (lbf). Dividing by total weight (lbf) over π² gives a dimensionless
ratio. Multiplying that denominator by length (ft) would leave inverse feet
inside a sum with unity. This dimensional check cannot establish the π² factor.

The input sweep now covers the migration example above. At 3 psi internal
pressure the net force is −2 lbf against a reference force of 1 lbf, so the
radicand is negative and the call must raise. The regression in
`tests/modules/calculations/test_drilling_riser_functions.py` also compares
two lengths at fixed total weight to distinguish the two expressions.

#### Compression at the rounding boundary

The compatibility call now decides the sign of the radicand from the
input decimals. It preserves the engine's floating-point reference force
`W / π²` in lbf and compares its round-trip decimal value with the
pressure difference times area, using exact fractions of the input
decimals as in #341. The engine still validates the inputs first and
supplies every result that this comparison confirms. This guard applies
to the assetutilities import path only.

With 1 Hz in vacuum, π² lbf total weight, 2 ft length and 3 in² area,
binary subtraction and multiplication can move the force to either side
of the 1 lbf reference. The checks in
`tests/modules/calculations/test_drilling_riser_functions.py` separate them.

| Internal / external pressure (psi) | Decimal compression (lbf) | Paired engine | Compatibility call |
|---|---|---|---|
| 0.3333333333333333 / 0 | 0.9999999999999999 | 0 Hz | 0.00000001 Hz |
| 0.33333333333333337 / 0 | 1.00000000000000011 | 0 Hz | ValueError |
| 1024.3383333333334 / 1024.005 | 1.0000000000002 | 4.77e-7 Hz | ValueError |
| 2445.0650333333333 / 2444.7317 | 0.9999999999999 | ValueError | 3.16e-7 Hz |

Exact cancellation still gives zero. This check tests arithmetic only.

#### Independent comparison

The public [Kim and Hibbard abstract and introduction](https://onepetro.org/OTCONF/proceedings-abstract/75OTC/75OTC/OTC-2192-MS/46264)
concern wave measurements on a model structure. No equation there
supports either proposed normalization. A separate model illustrates
why matching dimensions alone is insufficient.
[Irvine, *Natural Frequencies of Beams Subjected to a Uniform Axial Load*,
revision C (2011), equation 2](https://citeseerx.ist.psu.edu/document?doi=d919d617975ee9700203efd70493747ea3d08dbc&repid=rep1&type=pdf#page=2)
gives a first-mode reference force of π²EI/L² for a uniform beam pinned
at both ends. For a synthetic stiffness of 16/π² lbf ft² and length of
2 ft, this gives 4 lbf. At 1 lbf compression the squared frequency ratio
is 3/4. The legacy screen with weight π² lbf gives zero. The beam model
has different assumptions and cannot validate the suspended-riser method.

## drilling_riser_integrity.py → drilling_riser/integrity.py

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `riser_effective_tension` | Yes, `drilling_riser/stackup.py` · `effective_tension` | 10 kN top, 200 N/m, 10 m down a 20 m string. 4 kN total at fraction 0.5 gives 8 kN. Δ 0 |
| `riser_collapse_pressure` | Yes, `code_checks/dnv_os_f101.py` · `elastic_collapse_pressure` | 200 GPa, 0.020 m wall, 0.5 m OD, ν 0.3. Δ 0 Pa |
| `minimum_top_tension` | Partial, `drilling_riser/stackup.py` · `top_tension_required` takes total weight | (200 N/m × 10 m + 1000 N) × 1.25 gives 3750 N. Δ 0 |
| `tensile_utilization` | Partial, `subsea/pipeline/calculations/stress_calculations.py` · `calculate_utilization` | 1 MN over 0.01 m² × 400 MPa, zero moment, pressure factor 1. Δ 0 |
| `bending_moment_from_offset` | No scalar offset screen found | not established |
| `combined_loading_utilization` | Yes, `subsea/pipeline/calculations/stress_calculations.py` · `calculate_utilization`, method1 | 1/4 axial + 1/2 bending, pressure factor 1. Δ 0 |
| `annual_fatigue_damage` | No direct count/endurance interface. `fatigue/damage.py` · `miner_damage` needs a curve | not established |

## pipeline_dnv.py → subsea/pipeline/simplified_checks.py

The common pipe has OD 0.5 m, wall 0.020 m, yield 400 MPa, ultimate
500 MPa and internal pressure 10 MPa against zero external pressure.
The old burst screen uses OD and a 0.85 fabrication multiplier. The
digitalmodel pressure method uses OD less wall and a 2/√3 multiplier.
Both apply 0.96 to strength. Neither the simplified screen nor the arrest
coefficient establishes code compliance.

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `burst_pressure_capacity` | Different, `subsea/pipeline/pipeline_pressure.py` · `dnv_burst_resistance` | 26.112 → 36.950417228 MPa. Δ +10.838417228 MPa |
| `pressure_containment_check` | Different, `subsea/pipeline/pipeline_pressure.py` · `dnv_pressure_containment_check` | Defaults (1.05 vs 1.138) give 0.462431066 → 0.354177327. Δ −0.108253739. With 1.138 both sides, 0.501187194 → 0.354177327. Δ −0.147009867 |
| `local_buckling_combined_loading` | Different, `code_checks/dnv_os_f101.py` · `local_buckling_lcc` | Zero moment and axial force, factors 1.15 and 1.138, digitalmodel capacities from `plastic_moment_capacity`, `plastic_axial_capacity`, `pressure_containment_resistance`. Linear vs squared pressure term. 0.408968750 → 0.115606959. Δ −0.293361791 |
| `von_mises_equivalent_stress` | Yes, `structural/structural_analysis/panel_buckling.py` · `StiffenedPanelBucklingAnalyzer._von_mises` | 3 MPa each normal stress, zero shear. Δ 0 Pa |
| `buckle_arrest_capacity` | No. `subsea/pipeline/pipeline_pressure.py` · `api_arrestor_limit` concerns pressure. The old result is force | not established |

## riser_array.py → subsea/riser/array.py

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `equivalent_diameter` | No area-equivalent bundle screen | not established |
| `de_equivalencing_factor` | No | not established |
| `hydrodynamic_shadow_factor` | No matching exponential fit | not established |
| `check_minimum_spacing` | No strict decimal spacing multiplier | not established |

## riser_dynamics.py → subsea/riser/dynamics.py

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `tow_out_catenary_tension` | No angle-input equivalent. `subsea/catenary_riser/simple_catenary.py` · `SimpleCatenaryAnalyzer.analyze_riser` takes tension or geometry | not established |
| `hydrodynamic_damping_ratio` | No matching drag linearisation | not established |
| `viv_fatigue_correction_factor` | No | not established |
| `norton_drag_coefficient` | No matching two-plateau fit | not established |
| `vandiver_added_mass_coefficient` | Partial, `subsea/viv_analysis/models.py` · `ADDED_MASS_COEFFICIENTS["infinite_fluid"]` is a constant | Circular cylinder, unbounded fluid, 1.0. Δ 0 |
| `smith_residual_collapse_factor` | Different, `subsea/pipeline/pipeline_pressure.py` · `api_ovality_reduction_factor` | With nominal diameter the mean, diameter spread 1% of nominal gives inputs 0.01 and 0.005. 0.98 → 0.909090909. Δ −0.070909091 |
| `crossflow_psd_amplitude` | Withdrawn in assetutilities #318. Retain the exception | Displacement not established |

## riser_viv.py → subsea/viv_analysis/riser.py

Paths in this table start at `src/digitalmodel/subsea/viv_analysis` unless
marked with a leading `../`. The air comparison uses the citation metadata
fixture from `tests/subsea/viv_analysis/conftest.py`.

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `drag_coefficient_smooth_cylinder` | No matching drag crisis and recovery fit | not established |
| `drag_coefficient_bundle` | No matching pitch correction | not established |
| `strouhal_frequency` | Yes, `vortex_shedding.py` · `VortexSheddingAnalyzer.shedding_frequency` | 2 m/s, 0.5 m, St 0.2 give 0.8 Hz. Δ 0 |
| `reduced_velocity` | Yes, `screening.py` · `VIVScreening.reduced_velocity`, different rounding | 0.04 m/s, 0.1 Hz, 0.1 m. 4 → 3.999999999999999. Δ −8.88e−16 |
| `viv_lock_in` | Yes, `screening.py` · `VIVScreening.check_lock_in` with explicit bounds 4 and 8 | At 3 and 9, false → true under digitalmodel defaults [3,16]. At 4 and 8 both true |
| `viv_amplitude_response` | No matching Gaussian envelope | not established |
| `sn_d_curve_cycles` | Partial, `fatigue.py` · `VIVFatigueCalculator.calculate_allowable_cycles` and `../pipeline/free_span/_bilinear_sn.py` · `BilinearSNCurve.get_allowable_cycles` | Air at 100 MPa, Δ 0. At 52.65 MPa, 9984661.209 → 9995508.054 cycles, Δ +10846.845 from the shorter-life cap. Seawater with protection at 100 MPa, Δ −1.16e−10 cycles, at 30 MPa, Δ 0 |
| `viv_fatigue_damage` | Partial, `fatigue.py` · `VIVFatigueCalculator.calculate_damage` | Air, 1 Hz for 1 million s. At 100 MPa, Δ 0. At 52.65 MPa, 0.100153624 → 0.100044940. Δ −0.000108684 |
| `effective_tension` | Yes, `../../riser/effective_tension.py` · `Pipe.effective_tension_n`, different summation | 100 kN, internal 20 MPa, external 1 MPa, OD 0.12 m, wall 0.010 m, ID computed as OD − 2t. Δ 0 N |
| `riser_natural_frequency` | Partial, `frequency_calculator.py` · `FrequencyCalculator.calculate_natural_frequency` | First pinned mode, length 10 m, OD 0.5 m, wall 0.020 m, E 207 GPa, density 7850 kg/m³, no added mass. Δ −1.78e−15 Hz |

## scr_fatigue.py → subsea/catenary_riser/scr_fatigue.py

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `keulegan_carpenter_number` | Yes, `wave_loads/coefficients.py` · `keulegan_carpenter` | 1 m/s, 3 s, 0.5 m give 6. Δ 0 |
| `soil_interaction_fatigue_factor` | No | not established |
| `fatigue_damage_tdz` | No matching KC-weighted sum | not established |
| `scr_sn_fatigue_life` | Yes, `structural/fatigue/sn_curves.py` · `PowerLawSNCurve.get_allowable_cycles` after doubling amplitude | Amplitude 2, A 640, m 3 give 10 cycles. Δ 0 |
| `allen_viv_amplitude_ratio` | No matching ramp | not established |
| `brooks_viv_screening` | No matching onset and amplitude | not established |

## tlp_well_system.py → subsea/riser/tlp.py (riser functions only)

| Function | Already in digitalmodel | Comparison |
|---|---|---|
| `riser_tensioner_stroke` | Partial, `subsea/riser/ttr_screening.py` · `screen_ttr` | 100 m riser, zero heave, 5 m offset. Δ 0 m. The old function also handles heave |
| `riser_interference_check` | Partial, `subsea/riser/trajectory_clearance.py` · `minimum_surface_gap` | Parallel axes 0.4 m apart, diameters 0.2 and 0.4 m. 0.1 → 0.09999999999999998 m. Δ −2.78e−17 m. Only the old function compares against a required gap |
| `critical_damping_ratio` | Partial, `marine_ops/marine_analysis/hydrodynamic_coefficients/coefficients.py` · `CoefficientDatabase.calculate_critical_damping_ratio` | Damping 2 N s/m, stiffness 4 N/m, mass 1 kg give 0.5. Δ 0 |

The tendon, platform set-down and wellhead functions have separate subjects.
They remain in assetutilities along with casing, shared S-N utilities and
the `riser_viv_mcp.mcp_tool` JSON adapter. The adapter calls the three VIV
functions above. It adds no independent engineering calculation.

### Withdrawn cross-flow calculation (#318)

The six-argument compatibility call preserves the paired engine's
`NoReturn` diagnostic. When the engine is absent, lacks the symbol or
exposes the older numeric signature, the standalone wheel raises
`NotImplementedError` locally. Installing another package cannot supply
the missing damping model or force spectrum. The dimensionless A/D
correlation in the VIV screen is a separate quantity.
