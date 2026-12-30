"""Independent arithmetic shared by PR smoke tests and nightly HTML readback."""

import math

import pytest


def check_pipeline(result):
    """Repo pipeline_dnv.burst_pressure_capacity algebra, synthetic inputs.

    D=1 m, t=0.01 m, fy=100 Pa, fu=230 Pa, alpha_U=alpha_fab=1.
    fcb=min(100,230/1.15)=100 Pa; Pb=2*0.01/1*100=2 Pa.
    With both gamma inputs 1, pressures 1 and 3 Pa give U=0.5 and 1.5.
    These are arithmetic checks, not a validation of DNV code compliance.
    With unit resistance factors, moment capacity=pi/4 Nm, pressure capacity
    =2 Pa and axial capacity=pi N. For each applied component 0.1, combined
    U=(0.1/(pi/4))**2 + 0.1/2 + 0.1/pi. Equal normal stresses 5 Pa and zero
    shear give von Mises stress sqrt(25-25+25)=5 Pa.
    """
    assert result["engineering_acceptance"] == "NOT_EVALUATED"
    assert result["comparison_standard"] == "DNV-OS-F101 (October 2013), Section 5"
    for item in [result, result["burst"], *result["containment"], result["local_buckling"]]:
        assert item["reference_status"] == "assumed"
    assert result["burst"]["reference"] == "D202"
    assert result["burst"]["engineering_acceptance"] == "NOT_EVALUATED"
    assert "library-simplified" in result["burst"]["basis"]
    assert {row["reference"] for row in result["containment"]} == {"D201"}
    assert result["local_buckling"]["reference"] == "D605"
    for row in [*result["containment"], result["local_buckling"]]:
        assert row["engineering_acceptance"] == "NOT_EVALUATED"
        assert "library-simplified" in row["basis"]
    assert result["local_buckling"]["screening_status"] == "PASS"
    assert [row["screening_status"] for row in result["containment"]] == ["PASS", "FAIL"]
    assert result["burst_Pa"][0] == pytest.approx(2)
    assert [r["utilization"] for r in result["containment"]] == pytest.approx(
        [0.5, 1.5]
    )
    assert result["von_mises_Pa"] == pytest.approx(5)
    expected_combined = (0.1 / (math.pi / 4)) ** 2 + 0.1 / 2 + 0.1 / math.pi
    assert result["local_buckling"]["utilization"] == pytest.approx(expected_combined)


def check_fatigue(result):
    """Repo scr_sn_fatigue_life and fatigue_damage_tdz, synthetic S-N inputs.

    A=8000 MPa**2 cycles, m=2, amplitude=10 MPa: N=8000/(2*10)^2=20.
    At KC=10 the implemented soil factor is unity. Two cycles at range 20
    give D=2/20=0.1. No material curve or fatigue acceptance is asserted.
    """
    assert result["life_cycles"][0] == pytest.approx(20)
    assert result["damage"][0] == pytest.approx(0.1)
    assert str(result["damage"][1]).startswith("NOT_EVALUATED:")


def check_units(result):
    """SI milli prefix: 500 mm=0.5 m; 2 m*0.5 m=1 m**2 (exact algebra).

    Conversion is delegated to the registry; no rounded factor is embedded.
    """
    assert result["outputs"]["area"]["magnitude"] == pytest.approx(1)
    operations = [p["operation"] for p in result["outputs"]["area"]["provenance"]]
    assert "converted" in operations and "multiply" in operations


def check_additional_calculations(riser, well, cost):
    """Repo function algebra with synthetic inputs (not published design data).

    Strouhal: f=St*U/D=0.25*2/0.5=1 Hz; Vr=2/(1*0.5)=4.
    Wellhead: N=8000/20**2=20; life=20/2=10 years; damage=2/20=0.1.
    NPV at r=0.1: 100+110/1.1=200; output PV=10+11/1.1=20;
    levelized cost=200/20=10 currency units per output unit.
    """
    displacement = riser["crossflow_psd_amplitude"]
    assert displacement["status"] == "NOT_EVALUATED"
    assert displacement["value"] is None
    assert "#318" in displacement["reason"]
    assert riser["frequency_Hz"] == pytest.approx(1)
    assert riser["reduced_velocity"] == pytest.approx(4)
    assert well == pytest.approx({"life_years": 10, "damage": 0.1, "life_cycles": 20})
    assert cost["npv"] == pytest.approx(200)
    assert cost["levelized"] == pytest.approx(10)
