"""Public paths and deprecation messages for issue 347."""

from importlib import import_module, reload
from inspect import signature

import pytest


@pytest.mark.parametrize(
    "old,new,count",
    [
        ("drilling_riser", "drilling_riser.screening", 10),
        ("drilling_riser_integrity", "drilling_riser.integrity", 7),
        ("pipeline_dnv", "subsea.pipeline.simplified_checks", 5),
        ("riser_array", "subsea.riser.array", 4),
        ("riser_dynamics", "subsea.riser.dynamics", 7),
        ("riser_viv", "subsea.viv_analysis.riser", 10),
        ("scr_fatigue", "subsea.catenary_riser.scr_fatigue", 6),
    ],
)
def test_old_import_warns_and_exports_original_functions(old, new, count):
    module = import_module(f"assetutilities.calculations.{old}")
    target = import_module(f"digitalmodel.{new}")
    with pytest.warns(DeprecationWarning, match=f"moved to digitalmodel.{new}"):
        reload(module)
    assert len(module.__all__) == count
    for name in module.__all__:
        public = getattr(module, name)
        if name == "kim_natural_frequency_with_pressure":
            # For newer engines an explicit mode selects their model.
            args = (0.5, 1000.0, 2000.0, 10.0, 5000.0, 500000.0)
            if "mode_number" in signature(getattr(target, name)).parameters:
                assert public(*args, mode_number=1) == getattr(target, name)(*args)
            else:
                assert public(*args) == getattr(target, name)(*args)
            public = public.__wrapped__
        assert public is getattr(target, name)


@pytest.mark.parametrize(
    "args, expected",
    [
        ((0.01, 304.8, 0, 100, 5000, 490332.5), 0.0),
        ((0.05, 600, 0, 100, 5000, 500000), 0.04803078),
    ],
)
def test_taut_string_pressure_uses_engine_tension_and_mode(monkeypatch, args, expected):
    from assetutilities.calculations import drilling_riser
    from digitalmodel.drilling_riser import screening

    # digitalmodel #5901 (8a4a7892). T = 4 f² L W / (g n²), in lbf.
    # In the first case T and compression both equal 30,480 lbf.
    def taut_string(f, internal, external, area, length, weight, mode_number=1):
        tension = 4 * f**2 * length * weight / ((9.80665 / 0.3048) * mode_number**2)
        radicand = 1 - (internal - external) * area / tension
        return 0.0 if abs(radicand) <= 1e-12 else f * radicand**0.5

    monkeypatch.setattr(screening, "kim_natural_frequency_with_pressure", taut_string)
    public = drilling_riser.kim_natural_frequency_with_pressure
    assert public(*args, 1) == pytest.approx(expected)
    assert public(*args, mode_number=1) == pytest.approx(expected)
    assert public.__wrapped__ is taut_string


def test_omitting_mode_preserves_legacy_pressure(monkeypatch):
    from assetutilities.calculations import drilling_riser
    from digitalmodel.drilling_riser import screening

    # digitalmodel #5901 uses 124323.98 lbf for mode 1 in this example.
    def taut_string(f, internal, external, area, length, weight, mode_number=1):
        return 0.09672910125123356

    monkeypatch.setattr(screening, "kim_natural_frequency_with_pressure", taut_string)
    pressure = drilling_riser.kim_natural_frequency_with_pressure
    args = (0.1, 400, 0, 20, 1000, 100000)
    # #325, docs/audits/riser-pipeline-347.md: 8000 lbf against 100000/pi².
    assert pressure(*args) == pytest.approx(0.04587282942144)
    assert pressure(*args, mode_number=1) == pytest.approx(0.09672910125123)
    with pytest.raises(ValueError, match="riser_length_ft"):
        pressure(0.1, 400, 0, 20, 0, 100000)


def test_only_riser_functions_moved_from_tlp():
    from assetutilities.calculations import tlp_well_system as well
    from digitalmodel.subsea.riser import tlp

    for name in (
        "riser_tensioner_stroke",
        "riser_interference_check",
        "critical_damping_ratio",
    ):
        with pytest.warns(
            DeprecationWarning, match="moved to digitalmodel.subsea.riser.tlp"
        ):
            assert getattr(well, name) is getattr(tlp, name)
    assert well.tendon_effective_tension(5, -3) == 8


def test_module_imports_do_not_require_the_downstream_engine():
    import subprocess
    import sys

    code = """
import sys
sys.modules["digitalmodel"] = None
from assetutilities.calculations import (
    drilling_riser, drilling_riser_integrity, pipeline_dnv, riser_array,
    riser_dynamics, riser_viv, riser_viv_mcp, scr_fatigue, tlp_well_system,
)
assert tlp_well_system.platform_set_down(5, 3) == 1
try:
    riser_viv.viv_lock_in
except ImportError as exc:
    assert "digitalmodel.subsea.viv_analysis.riser" in str(exc)
else:
    raise AssertionError("Missing engine was not reported")
"""
    subprocess.run([sys.executable, "-c", code], check=True)
