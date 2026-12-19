# ABOUTME: Burst, collapse and pipe-body yield against published API casing ratings (#276).
# ABOUTME: 22 sizes and grades, at least three in each of the four collapse regimes.
"""Comparators, as printed in two public manufacturer catalogues:

- ``VA``: voestalpine Tubulars, "Proprietary Grades", edition 2022/01, appendix
  "Performance properties - casing according API TR 5C3 and API RP 5C1", pp. 52-58.
  Footnote: "Values are from API TR 5C3 (1st edition)".
  https://www.voestalpine.com/tubulars/static/sites/tubulars/.downloads/Proprietary_Grades_Catalog.pdf
- ``NS``: Nippon Steel, "ERW Casing", P004en, April 2019, "Performance Properties
  and Dimension", pp. 19-27, rows of the API 5CT grades.
  https://www.nipponsteel.com/product/catalog_download/pdf/P004en.pdf

The API table numbers are not given in either catalogue.

Grade yield strengths: H-40 40,000, J-55 and K-55 55,000, L-80 80,000, P-110 110,000
and Q-125 125,000 psi. Tables round pressures to 10 psi and pipe-body yield to
1,000 lbf. Burst and yield must agree within that rounding. Collapse must agree within
10 psi: the tables use collapse factors rounded as tabulated (A = 3.071, B = 0.0667 at 80,000 psi).
"""

import pytest

from assetutilities.calculations.casing_pipe import (
    COLLAPSE_REGIMES,
    CasingPipeProperties,
    axial_tensile_yield_strength,
    burst_pressure_rating,
    collapse_pressure_rating,
    collapse_regime,
)

# regime, OD in, lb/ft, wall in, yield psi, collapse psi, burst psi, body yield 1,000 lbf, source
RATINGS = [
    ("yield", 5.5, 23.0, 0.415, 80_000, 11160, 10560, 530, "VA"),
    ("yield", 5.0, 23.2, 0.478, 80_000, 13830, 13380, 543, "VA"),
    ("yield", 5.0, 24.1, 0.500, 110_000, 19800, 19250, 778, "VA"),
    ("yield", 5.0, 24.1, 0.500, 125_000, 22500, 21880, 884, "VA"),
    ("plastic", 4.5, 9.5, 0.205, 40_000, 2760, 3190, 111, "NS"),
    ("plastic", 6.625, 24.0, 0.352, 55_000, 4560, 5110, 382, "VA"),
    ("plastic", 7.0, 35.0, 0.498, 80_000, 10180, 9960, 814, "VA"),
    ("plastic", 9.625, 40.0, 0.395, 55_000, 2570, 3950, 630, "NS"),
    ("plastic", 9.625, 53.5, 0.545, 80_000, 6620, 7930, 1244, "NS"),
    ("plastic", 7.0, 32.0, 0.453, 110_000, 10780, 12460, 1025, "VA"),
    ("plastic", 7.0, 38.0, 0.540, 125_000, 16740, 16880, 1370, "VA"),
    ("transitional", 7.0, 17.0, 0.231, 40_000, 1420, 2310, 196, "NS"),
    ("transitional", 9.625, 32.3, 0.312, 40_000, 1380, 2270, 365, "NS"),
    ("transitional", 10.75, 40.5, 0.350, 55_000, 1590, 3130, 629, "NS"),
    ("transitional", 13.375, 68.0, 0.480, 55_000, 1950, 3450, 1069, "NS"),
    ("transitional", 20.0, 133.0, 0.635, 55_000, 1500, 3060, 2125, "NS"),
    ("transitional", 9.625, 40.0, 0.395, 80_000, 3090, 5750, 916, "NS"),
    ("transitional", 13.375, 72.0, 0.514, 80_000, 2670, 5380, 1661, "NS"),
    ("elastic", 18.625, 87.5, 0.435, 40_000, 630, 1630, 994, "NS"),
    ("elastic", 18.625, 87.5, 0.435, 55_000, 630, 2250, 1367, "NS"),
    ("elastic", 20.0, 94.0, 0.438, 40_000, 520, 1530, 1077, "NS"),
    ("elastic", 20.0, 94.0, 0.438, 55_000, 520, 2110, 1480, "NS"),
]


@pytest.mark.parametrize(
    "regime, od, ppf, wall, yp, collapse, burst, body_yield, source",
    RATINGS,
    ids=[f"{r[1]:g}in-{r[2]:g}ppf-{r[4] // 1000}ksi-{r[0]}" for r in RATINGS],
)
def test_published_rating(regime, od, ppf, wall, yp, collapse, burst, body_yield, source):
    pipe = CasingPipeProperties(od_in=od, wall_thickness_in=wall, yield_strength_psi=yp)
    assert collapse_regime(pipe) == regime
    assert collapse_pressure_rating(pipe) == pytest.approx(collapse, abs=10)
    assert burst_pressure_rating(pipe) == pytest.approx(burst, abs=5)
    assert axial_tensile_yield_strength(pipe) / 1000 == pytest.approx(body_yield, abs=0.5)


def test_every_collapse_regime_is_covered():
    assert {r[0] for r in RATINGS} == set(COLLAPSE_REGIMES)
