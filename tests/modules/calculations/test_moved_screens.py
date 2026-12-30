"""Public paths and deprecation messages for issue 347."""

from importlib import import_module, reload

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
            # The compatibility guard checks a rounded zero after delegating
            # to this exact function. Ordinary values must pass through intact.
            args = (0.5, 1000.0, 2000.0, 10.0, 5000.0, 500000.0)
            assert public(*args) == getattr(target, name)(*args)
            public = public.__wrapped__
        assert public is getattr(target, name)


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
            public = getattr(well, name)
        if name == "riser_tensioner_stroke":
            assert public(5, 1, 3) == 0  # 4 m vertical leg, 3 m offset
            public = getattr(public, "__wrapped__", public)
        assert public is getattr(tlp, name)
    assert well.tendon_effective_tension(5, -3) == 8


def test_already_positive_down_stroke_passes_through(monkeypatch):
    from assetutilities.calculations import tlp_well_system as well
    from digitalmodel.subsea.riser import tlp

    def positive_down(length, delta_vert, delta_horiz):
        return ((length - delta_vert) ** 2 + delta_horiz**2) ** 0.5 - length

    monkeypatch.setattr(tlp, "riser_tensioner_stroke", positive_down)
    with pytest.warns(DeprecationWarning, match="moved to"):
        assert well.riser_tensioner_stroke is positive_down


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
