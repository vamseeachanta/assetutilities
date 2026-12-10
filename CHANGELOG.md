# Changelog

All notable changes to the AssetUtilities project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

<!-- New entries go under [Unreleased]; cutting a release is described in docs/releasing.md -->

## [Unreleased]

### Constants and calculations — steel-grade data removed (#225)

assetutilities is generic and no longer ships SMYS/SMTS or steel-grade tables;
its copies disagreed (X65 448 vs 450 MPa, X70 482 vs 483 MPa, X65 SMTS 530 vs
535 MPa). Strengths are now caller inputs, or come from a table the caller owns.

- `constants.materials.get_steel_grade(name, table=None)`: new `table` argument
  (caller-owned mapping of name to `SteelGrade`). Omitting it is deprecated.
- `calculations.casing_pipe`: `CasingPipeProperties` and
  `wall_thickness_for_design_pressure` accept `yield_strength_psi`; `grade` is
  optional and may be any object exposing `yield_strength_psi`.
- Deprecated (DeprecationWarning, same values as before, removed in 0.3.0):
  `constants.FY_*`, `constants.materials.STEEL_GRADES`,
  `constants.casing_grades.CASING_GRADES`, `calculations.pipeline_dnv.MATERIAL_GRADES`,
  `calculations.casing_pipe.PipeGrade`. The deprecated dict names now return a
  fresh copy on each access.
- `tests/unit/test_no_steel_grade_literals.py` fails on any new grade literal in
  the package.

## [0.2.0] - tag `v0.2.0` (pending)

First git-tagged release. Consumers (digitalmodel, worldenergydata) pin this tag
instead of a branch or an untagged commit. The `0.1.1` version string was carried
by many different `main` commits and is not tagged; the minor bump also covers the
behavior change below.

### Units

- Output templates match complete Pint dimensionality using dimension names such
  as `pressure` and `length`. Unit-name keys such as `pascal` and `psi`, and partial
  names, no longer select templates; unmatched quantities use the default format.
  Empty or whitespace-only template names now raise `ValueError` on registration.
