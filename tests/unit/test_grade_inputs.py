# ABOUTME: Tests for the caller-supplied grade API (issue #225) and its deprecation shims.
# ABOUTME: Strengths come in as inputs or a caller-owned table; legacy names warn at the caller.
import warnings

import pytest

from assetutilities.calculations import casing_pipe, pipeline_dnv
from assetutilities.calculations.casing_pipe import (
    CasingPipeProperties,
    burst_pressure_rating,
    wall_thickness_for_design_pressure,
)
from assetutilities.constants import _legacy_steel_grades as legacy
from assetutilities.constants import casing_grades, materials
from assetutilities.constants.materials import SteelGrade, get_steel_grade

# A caller-owned table, as a downstream package would build from its own
# materials source. Values are test inputs only.
CALLER_TABLE = {
    "LP-1": SteelGrade("LP-1", smys_pa=360e6, smus_pa=460e6, reference="caller"),
}


class _CallerGrade:
    """Any object exposing yield_strength_psi works as a casing grade."""

    yield_strength_psi = 80_000.0


# ---------------------------------------------------------------------------
# Supported API: no warnings
# ---------------------------------------------------------------------------

class TestCallerSuppliedTable:
    def test_lookup_in_caller_table_does_not_warn(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            grade = get_steel_grade("LP-1", CALLER_TABLE)
        assert grade.smys_pa == 360e6

    def test_table_keyword(self):
        assert get_steel_grade("LP-1", table=CALLER_TABLE) is CALLER_TABLE["LP-1"]

    def test_unknown_name_in_caller_table_returns_none(self):
        assert get_steel_grade("X52", CALLER_TABLE) is None

    def test_pipeline_functions_take_strengths_from_caller(self):
        g = CALLER_TABLE["LP-1"]
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            p_b = pipeline_dnv.burst_pressure_capacity(0.2191, 0.0127, g.smys_pa, g.smus_pa)
        assert p_b > 0


class TestCasingYieldInput:
    def test_explicit_yield_does_not_warn(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            pipe = CasingPipeProperties(od_in=7.0, wall_thickness_in=0.3, yield_strength_psi=80_000)
            t = wall_thickness_for_design_pressure(7.0, 5000.0, yield_strength_psi=80_000)
        assert pipe.yield_strength_psi == 80_000.0
        assert t > 0

    def test_caller_grade_object_does_not_warn(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            pipe = CasingPipeProperties(7.0, 0.3, _CallerGrade())
            t = wall_thickness_for_design_pressure(7.0, 5000.0, _CallerGrade())
        assert pipe.yield_strength_psi == 80_000.0
        assert t == wall_thickness_for_design_pressure(7.0, 5000.0, yield_strength_psi=80_000)

    def test_explicit_yield_wins_over_grade(self):
        pipe = CasingPipeProperties(7.0, 0.3, _CallerGrade(), yield_strength_psi=55_000)
        assert pipe.yield_strength_psi == 55_000.0

    def test_missing_yield_raises(self):
        with pytest.raises(TypeError, match="yield_strength_psi"):
            CasingPipeProperties(od_in=7.0, wall_thickness_in=0.3)
        with pytest.raises(TypeError, match="yield_strength_psi"):
            wall_thickness_for_design_pressure(7.0, 5000.0)

    def test_grade_without_yield_attribute_raises(self):
        with pytest.raises(TypeError, match="yield_strength_psi"):
            CasingPipeProperties(7.0, 0.3, "N80")

    @pytest.mark.parametrize("bad", [0, -1.0, float("nan"), float("inf")])
    def test_non_positive_or_non_finite_yield_raises(self, bad):
        with pytest.raises(ValueError):
            CasingPipeProperties(7.0, 0.3, yield_strength_psi=bad)


# ---------------------------------------------------------------------------
# Deprecation path: warns at the caller's line, unchanged values, safe copies
# ---------------------------------------------------------------------------

def _single_deprecation(record):
    dep = [w for w in record if issubclass(w.category, DeprecationWarning)]
    assert len(dep) >= 1
    msg = str(dep[0].message)
    assert "#225" in msg and legacy.REMOVAL_VERSION in msg
    assert dep[0].filename == __file__, f"warning points at {dep[0].filename}"
    return dep[0]


class TestDeprecationShims:
    def test_fy_constant(self):
        import assetutilities.constants as constants

        with pytest.warns(DeprecationWarning) as rec:
            value = constants.FY_X52
        _single_deprecation(rec)
        assert value == 358e6

    def test_from_import_of_fy_constant(self):
        with pytest.warns(DeprecationWarning):
            from assetutilities.constants import FY_A36
        assert FY_A36 == 250e6

    def test_unknown_constant_still_raises(self):
        import assetutilities.constants as constants

        with pytest.raises(AttributeError):
            constants.FY_X99
        with pytest.raises(ImportError):
            from assetutilities.constants import NOT_A_CONSTANT  # noqa: F401

    def test_get_steel_grade_without_table(self):
        with pytest.warns(DeprecationWarning) as rec:
            grade = get_steel_grade("API 5L X52")
        _single_deprecation(rec)
        assert grade.smys_pa == 358e6

    def test_steel_grades_returns_independent_copy(self):
        with pytest.warns(DeprecationWarning) as rec:
            first = materials.STEEL_GRADES
        _single_deprecation(rec)
        first.clear()
        with pytest.deprecated_call():
            assert "API 5L X52" in materials.STEEL_GRADES

    def test_casing_grades(self):
        with pytest.warns(DeprecationWarning) as rec:
            grades = casing_grades.CASING_GRADES
        _single_deprecation(rec)
        assert grades["N80"].smys_mpa == 552

    def test_material_grades_returns_independent_copy(self):
        with pytest.warns(DeprecationWarning) as rec:
            grades = pipeline_dnv.MATERIAL_GRADES
        _single_deprecation(rec)
        grades["X65"]["f_y"] = 0.0
        with pytest.deprecated_call():
            assert pipeline_dnv.MATERIAL_GRADES["X65"]["f_y"] == 450e6

    def test_pipe_grade_import_and_use(self):
        with pytest.warns(DeprecationWarning) as rec:
            PipeGrade = casing_pipe.PipeGrade
        _single_deprecation(rec)
        with pytest.warns(DeprecationWarning) as rec:
            pipe = CasingPipeProperties(9.625, 0.472, PipeGrade.N80)
        _single_deprecation(rec)
        with pytest.warns(DeprecationWarning) as rec:
            t = wall_thickness_for_design_pressure(9.625, 6865.0, PipeGrade.N80)
        _single_deprecation(rec)
        assert pipe.yield_strength_psi == 80_000.0
        assert burst_pressure_rating(pipe) == pytest.approx(6865.4545, rel=1e-4)
        assert t == pytest.approx(0.472, rel=1e-3)

    def test_pipe_grade_keeps_legacy_aliases(self):
        with pytest.deprecated_call():
            PipeGrade = casing_pipe.PipeGrade
        assert PipeGrade.K55 is PipeGrade.J55
        assert PipeGrade.N80.value == 80_000

    def test_unknown_module_attributes_still_raise(self):
        for module in (materials, casing_grades, pipeline_dnv, casing_pipe):
            with pytest.raises(AttributeError):
                getattr(module, "NOT_A_NAME")


@pytest.mark.parametrize("field", ["smys_pa", "smus_pa"])
@pytest.mark.parametrize("bad", [float("inf"), float("nan"), 0, -1, True])
def test_invalid_specified_strength(field, bad):
    values = {"smys_pa": 360e6, "smus_pa": 460e6, field: bad}
    with pytest.raises(ValueError, match=field):
        SteelGrade("G", reference="caller", **values)


def test_only_ultimate_strength_can_be_unpublished():
    assert SteelGrade("G", 360e6, None, "caller").smus_pa is None
    with pytest.raises(ValueError, match="smys_pa"):
        SteelGrade("G", None, 460e6, "caller")


@pytest.mark.parametrize("field", ["smys_pa", "smus_pa"])
def test_duration_is_not_a_strength(field):
    import numpy as np

    values = {"smys_pa": np.int32(360_000_000), "smus_pa": np.int32(460_000_000)}
    SteelGrade("G", reference="caller", **values)
    values[field] = np.timedelta64(2, "ns")
    with pytest.raises(ValueError, match=field):
        SteelGrade("G", reference="caller", **values)
