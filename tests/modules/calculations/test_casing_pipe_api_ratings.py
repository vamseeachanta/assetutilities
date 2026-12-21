# ABOUTME: Burst, collapse and pipe-body yield against published API casing ratings (#276).
# ABOUTME: 22 sizes and grades, at least three in each of the four collapse regimes.
"""API Bulletin 5C2, 21st edition (October 1999), Table 1.

Each row gives the grade and printed page pair in 5C2. Look up the OD and
nominal weight on the left page for collapse and body yield (columns 12–13)
and use the same row on the right for plain-end burst (column 14).
The tolerances are half the printed increments of 10 psi and 1,000 lbf.

Each row also cites a printed page in one of two public catalogues.

- ``VA`` is voestalpine Tubulars, Proprietary Grades, edition 2022/01,
  casing appendix (API TR 5C3, 1st edition). L-80 and Q-125 correspond
  to the L80-1 and Q125-1 rows.
  https://www.voestalpine.com/tubulars/static/sites/tubulars/.downloads/Proprietary_Grades_Catalog.pdf
- ``NS`` is Nippon Steel, ERW Casing, P004en, April 2019, API grade rows.
  https://www.nipponsteel.com/product/catalog_download/pdf/P004en.pdf

For these 22 cases the catalogues agree with 5C2 except for two NS
transitional collapse pressures. Both are checked separately below.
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
    ("yield", 5.5, 23.0, 0.415, 80_000, 11160, 10560, 530, "L-80 pp. 6-7, VA 54"),
    ("yield", 5.0, 23.2, 0.478, 80_000, 13830, 13380, 543, "L-80 pp. 4-5, VA 54"),
    ("yield", 5.0, 24.1, 0.500, 110_000, 19800, 19250, 778, "P-110 pp. 4-5, VA 54"),
    ("yield", 5.0, 24.1, 0.500, 125_000, 22500, 21880, 884, "Q-125 pp. 4-5, VA 54"),
    ("plastic", 4.5, 9.5, 0.205, 40_000, 2760, 3190, 111, "H-40 pp. 2-3, NS 19"),
    ("plastic", 6.625, 24.0, 0.352, 55_000, 4560, 5110, 382, "J-55 pp. 6-7, VA 56"),
    ("plastic", 7.0, 35.0, 0.498, 80_000, 10180, 9960, 814, "L-80 pp. 10-11, VA 58"),
    ("plastic", 9.625, 40.0, 0.395, 55_000, 2570, 3950, 630, "J-55 pp. 16-17, NS 23"),
    ("plastic", 9.625, 53.5, 0.545, 80_000, 6620, 7930, 1244, "L-80 pp. 16-17, NS 23"),
    ("plastic", 7.0, 32.0, 0.453, 110_000, 10780, 12460, 1025, "P-110 pp. 10-11, VA 58"),
    ("plastic", 7.0, 38.0, 0.540, 125_000, 16740, 16880, 1370, "Q-125 pp. 12-13, VA 58"),
    ("transitional", 7.0, 17.0, 0.231, 40_000, 1420, 2310, 196, "H-40 pp. 8-9, NS 21"),
    ("transitional", 9.625, 32.3, 0.312, 40_000, 1370, 2270, 365, "H-40 pp. 16-17, NS 23"),
    ("transitional", 10.75, 40.5, 0.350, 55_000, 1580, 3130, 629, "J-55 pp. 18-19, NS 24"),
    ("transitional", 13.375, 68.0, 0.480, 55_000, 1950, 3450, 1069, "J-55 pp. 22-23, NS 25"),
    ("transitional", 20.0, 133.0, 0.635, 55_000, 1500, 3060, 2125, "J-55 pp. 26-27, NS 26"),
    ("transitional", 9.625, 40.0, 0.395, 80_000, 3090, 5750, 916, "L-80 pp. 16-17, NS 23"),
    ("transitional", 13.375, 72.0, 0.514, 80_000, 2670, 5380, 1661, "L-80 pp. 22-23, NS 25"),
    ("elastic", 18.625, 87.5, 0.435, 40_000, 630, 1630, 994, "H-40 pp. 24-25, NS 26"),
    ("elastic", 18.625, 87.5, 0.435, 55_000, 630, 2250, 1367, "J-55 pp. 24-25, NS 26"),
    ("elastic", 20.0, 94.0, 0.438, 40_000, 520, 1530, 1077, "H-40 pp. 24-25, NS 26"),
    ("elastic", 20.0, 94.0, 0.438, 55_000, 520, 2110, 1480, "J-55 pp. 26-27, NS 26"),
]


@pytest.mark.parametrize(
    "regime, od, ppf, wall, yp, collapse, burst, body_yield, source",
    RATINGS,
    ids=[f"{r[1]:g}in-{r[2]:g}ppf-{r[4] // 1000}ksi-{r[0]}" for r in RATINGS],
)
def test_published_rating(regime, od, ppf, wall, yp, collapse, burst, body_yield, source):
    pipe = CasingPipeProperties(od_in=od, wall_thickness_in=wall, yield_strength_psi=yp)
    assert collapse_regime(pipe) == regime, source
    assert collapse_pressure_rating(pipe) == pytest.approx(collapse, abs=5), source
    assert burst_pressure_rating(pipe) == pytest.approx(burst, abs=5), source
    assert axial_tensile_yield_strength(pipe) / 1000 == pytest.approx(body_yield, abs=0.5), source


@pytest.mark.parametrize(
    "od, wall, yp, collapse",
    [
        (9.625, 0.312, 40_000, 1380),  # NS p. 23, 32.30 lb/ft, H-40
        (10.75, 0.350, 55_000, 1590),  # NS p. 24, 40.50 lb/ft, J-55
    ],
)
def test_nippon_steel_transitional_collapse(od, wall, yp, collapse):
    """NS prints one 10 psi increment above 5C2 for these two rows."""
    pipe = CasingPipeProperties(od_in=od, wall_thickness_in=wall, yield_strength_psi=yp)
    assert collapse_pressure_rating(pipe) == pytest.approx(collapse, abs=10)


def test_every_collapse_regime_is_covered():
    assert {r[0] for r in RATINGS} == set(COLLAPSE_REGIMES)
