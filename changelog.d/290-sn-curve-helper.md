### S-N curves: one helper for every single- and two-slope curve

- `calculations.sn_curve.sn_cycles_to_failure` gives cycles to failure on a one- or two-slope
  curve (DNV-RP-C203, October 2011, section 2.4.3, equation (2.4.1)). `scr_fatigue.fatigue_damage_tdz`,
  `scr_fatigue.scr_sn_fatigue_life`, `tlp_well_system.wellhead_fatigue_accumulation`,
  `wellhead_fatigue.sn_cycles_to_failure` and the `riser_viv` D-curve all call it (#290).
  Results for valid inputs are unchanged; tests pin the values computed before the change.
- **Behaviour change.** A zero, negative or non-finite stress range, or a non-positive A or m,
  raises `ValueError` naming the argument. A zero stress range raised `ZeroDivisionError` and a
  negative one gave negative damage.
- The DNV-RP-C203 D-curve rows (Tables 2-1 and 2-2) agree with digitalmodel
  `fatigue/c203_sn_tables.py` on main of 19 Dec 2026. Two test fixtures were labelled as published
  curves they are not (an SCR fixture as the D-curve in seawater with cathodic protection, a TLP
  fixture as API X); both are now labelled synthetic.
