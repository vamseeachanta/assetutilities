"""riser_viv refuses negative and NaN input and keeps zero where it is physical (#289)."""

import math

import pytest

from assetutilities.calculations.riser_viv import (
    reduced_velocity,
    strouhal_frequency,
    viv_amplitude_response,
    viv_fatigue_damage,
)

NAN = float("nan")


@pytest.mark.parametrize("bad", [-0.1, NAN])
@pytest.mark.parametrize(
    "call, name",
    [
        (lambda v: strouhal_frequency(v, 0.5), "U"),
        (lambda v: strouhal_frequency(1.0, 0.5, v), "St"),
        (lambda v: reduced_velocity(v, 0.4, 0.5), "U"),
        (lambda v: viv_amplitude_response(6.0, v), "Ks"),
        (lambda v: viv_amplitude_response(1.0, v), "Ks"),  # outside lock-in
        (
            lambda v: viv_fatigue_damage([50e6, v], [1e5, 1e5], environment="air"),
            r"stress_ranges\[1\]",
        ),
        (
            lambda v: viv_fatigue_damage([50e6, 50e6], [1e5, v], environment="air"),
            r"cycle_counts\[1\]",
        ),
    ],
)
def test_negative_or_nan_is_refused_by_name(call, name, bad):
    with pytest.raises(ValueError, match=f"^{name} must be zero or positive"):
        call(bad)


def test_zero_is_kept_where_it_is_physical():
    assert strouhal_frequency(0.0, 0.5) == 0.0
    assert reduced_velocity(0.0, 0.4, 0.5) == 0.0
    # Resonance (Vr = 6) without damping: the peak 1.29 of the module's formula.
    assert viv_amplitude_response(6.0, 0.0) == pytest.approx(1.29)
    assert viv_fatigue_damage([0.0, 80e6], [1e5, 0.0], environment="air") == 0.0


def test_zero_entries_do_not_change_the_damage():
    # N = 10^12.164 / 100^3 = 1.45881e6 cycles at 100 MPa in air (Table 2-1).
    damage = viv_fatigue_damage([100e6, 0.0], [1e5, 1e5], environment="air")
    assert damage == pytest.approx(1e5 / 10 ** (12.164 - 3 * math.log10(100)))
    assert damage == pytest.approx(0.068549, rel=1e-4)
