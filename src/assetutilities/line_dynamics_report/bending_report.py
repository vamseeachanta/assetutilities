"""Reduce line-dynamics responses into bending-report rows and extrema.

Direction conventions (workbook labels C6, D6 and G6), all in degrees:

* Wave direction (C6) and current direction (G6) are "going-to" directions,
  measured clockwise from north.
* Relative wave heading (D6) is measured counterclockwise from the
  connection (vessel heading) reference.

No angle is normalized beyond what the workbook formulas do; see
``reduce_dynamics_row``.

Workbook errors are raised as ``ValueError``. Where the workbook would show
an Excel error value, the message names it (for example ``#VALUE!``).
"""

import math
import re
from dataclasses import dataclass, replace
from typing import Optional, Tuple, Union

from assetutilities.calculations import _checks


Scalar = Union[float, str]
FILENAME_VALUE_CHARACTERS = 4
REPORT_STEP_CHARACTERS = 6
EXCEL_VALUE_ERROR = "#VALUE!"
# Plain decimal text that Excel's implicit text-to-number coercion accepts:
# optional surrounding spaces and sign, ASCII digits, one decimal point and an
# optional exponent. Python float() is more lenient (underscores, "inf",
# "nan", non-ASCII digits, tabs), so it is never applied to unchecked text.
# Locale-dependent forms (thousands separators, currency, percent, dates and
# times) are rejected rather than guessed.
_EXCEL_NUMBER_TEXT = re.compile(r" *[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)? *")


def excel_int_of_text(text: str) -> int:
    """Excel INT applied to text: coerce strictly, then floor toward -inf.

    Raises ValueError naming #VALUE! where Excel would return that error,
    e.g. for the four-character token ``08_5``.
    """
    if not _EXCEL_NUMBER_TEXT.fullmatch(text):
        raise ValueError(f"{EXCEL_VALUE_ERROR}: INT cannot coerce text {text!r}")
    return math.floor(float(text))


@dataclass(frozen=True)
class DirectionConvention:
    """Angle defaults are formula literals; see the module docstring for the
    C6/D6/G6 direction conventions. No external standard is cited."""

    full_turn_deg: float = 360.0
    north_offset_deg: float = 90.0
    straight_angle_deg: float = 180.0


@dataclass(frozen=True)
class ReportAllowables:
    """Workbook-labelled criteria; provenance is not stated in the workbook."""

    moonpool_minimum_bend_radius_m: float
    layspan_minimum_bend_radius_m: float
    moonpool_clearance_criterion_m: str
    tulip_contact_load_kn: float

    def summary_values(self) -> Tuple[Scalar, ...]:
        """Allowable row H:AA; blank direct references become numeric zero."""
        for name in ("moonpool_minimum_bend_radius_m", "layspan_minimum_bend_radius_m",
                     "tulip_contact_load_kn"):
            _checks.require_non_negative(name, getattr(self, name))
        return (
            "/", "/", "/", "/", "/", "/",
            self.moonpool_minimum_bend_radius_m,
            self.layspan_minimum_bend_radius_m,
            self.moonpool_clearance_criterion_m,
            self.tulip_contact_load_kn, "/", "/",
        ) + (0.0,) * 8


@dataclass(frozen=True)
class DynamicsRow:
    """Raw inputs in m, s, degrees, m/s and kN; factor is dimensionless.

    The filename contains the Hs and Tp tokens used by the workbook; the raw
    numeric Hmax and WavePeriod columns are deliberately not substituted.
    Supply all values in workbook units; convert before constructing inputs.
    """

    case_filename: str
    vessel_heading_deg: float
    wave_direction_deg: float
    reference_current_speed_m_per_s: float
    current_factor_dimensionless: float
    reference_current_direction_deg: float
    upper_tension_max_kn: float
    upper_tension_min_kn: float
    connection_tension_max_kn: float
    connection_tension_min_kn: float
    connection_declination_max_deg: float
    connection_declination_min_deg: float
    moonpool_minimum_bend_radius_m: float
    layspan_minimum_bend_radius_m: float
    moonpool_clearance_m: float
    contact_load_kn: float
    layspan_tension_max_kn: float
    layspan_tension_min_kn: float


@dataclass(frozen=True)
class ReportMetadata:
    """Caller-supplied title template and dimensionless report text.

    The template receives prefix, step and current_description fields. A None
    prefix omits the title. The sheet name supplies CELL(filename) context.
    """

    sheet_name: str
    current_description: str
    title_template: str
    title_prefix: Optional[str] = None


@dataclass(frozen=True)
class ReportRow:
    """Output units match DynamicsRow; wave_height_text_m stays text as in LEFT."""

    wave_period_s: int
    wave_direction_clockwise_from_north_deg: float
    wave_heading_relative_to_connection_deg: float
    wave_height_text_m: str
    surface_current_speed_m_per_s: float
    current_direction_clockwise_from_north_deg: float
    upper_tension_max_kn: float
    upper_tension_min_kn: float
    connection_tension_max_kn: float
    connection_tension_min_kn: float
    connection_angle_max_deg: float
    connection_angle_min_deg: float
    moonpool_minimum_bend_radius_m: float
    layspan_minimum_bend_radius_m: float
    moonpool_clearance_m: float
    contact_load_kn: float
    layspan_tension_max_kn: float
    layspan_tension_min_kn: float

    def response_values(self) -> Tuple[float, ...]:
        """The twelve response columns used in the report extrema."""
        return (
            self.upper_tension_max_kn, self.upper_tension_min_kn,
            self.connection_tension_max_kn, self.connection_tension_min_kn,
            self.connection_angle_max_deg, self.connection_angle_min_deg,
            self.moonpool_minimum_bend_radius_m, self.layspan_minimum_bend_radius_m,
            self.moonpool_clearance_m, self.contact_load_kn,
            self.layspan_tension_max_kn, self.layspan_tension_min_kn,
        )


@dataclass(frozen=True)
class BendingReport:
    """Reduced rows and summary columns H:AA in workbook units.

    The S8 label says kNm, but S is copied from raw minimum tension (kN).
    This discrepancy is preserved and documented rather than converted.
    """

    step_label: str
    title: Optional[str]
    rows: Tuple[ReportRow, ...]
    maxima: Tuple[float, ...]
    minima: Tuple[float, ...]
    allowables: Tuple[Scalar, ...]


def reduce_dynamics_row(
    raw: DynamicsRow, convention: DirectionConvention = DirectionConvention(),
) -> ReportRow:
    """Compute one repeated report row, without Excel or file access.

    Source: tests/modules/excel_utilities/excel_to_image.xlsx, all report
    sheets. No standard or clause is cited in the workbook. Filename parsing
    reproduces INT(LEFT(TEXTAFTER(...,"Tp"),4)) and LEFT(TEXTAFTER(...,"Hs"),4).
    Wave direction is not normalized; current adds one turn only when negative.
    The Tp token is coerced strictly (see ``excel_int_of_text``); text Excel
    INT rejects, such as ``08_5``, raises ValueError naming #VALUE!. Valid
    zero and negative periods keep INT's floor behavior (``-1.2`` gives -2).
    """
    def token_after(delimiter: str) -> str:
        if delimiter not in raw.case_filename:
            raise ValueError(f"Missing filename token: {delimiter}")
        return raw.case_filename.split(delimiter, 1)[1][:FILENAME_VALUE_CHARACTERS]

    # The workbook uses signed current, tension, clearance and angle readings.
    # Validate the entire row before a comparison or extremum can hide a NaN.
    # Use checked Python floats so fixed-width inputs cannot wrap in arithmetic.
    checked = {}
    for name, value in vars(raw).items():
        if name == "case_filename":
            continue
        if name in ("current_factor_dimensionless", "contact_load_kn",
                    "moonpool_minimum_bend_radius_m", "layspan_minimum_bend_radius_m"):
            checked[name] = _checks.require_non_negative(name, value)
        else:
            checked[name] = _checks.require_finite(name, value)
    raw = replace(raw, **checked)
    convention = DirectionConvention(
        _checks.require_positive("full_turn_deg", convention.full_turn_deg),
        _checks.require_finite("north_offset_deg", convention.north_offset_deg),
        _checks.require_positive("straight_angle_deg", convention.straight_angle_deg),
    )
    for maximum, minimum in (
        ("upper_tension_max_kn", "upper_tension_min_kn"),
        ("connection_tension_max_kn", "connection_tension_min_kn"),
        ("connection_declination_max_deg", "connection_declination_min_deg"),
        ("layspan_tension_max_kn", "layspan_tension_min_kn"),
    ):
        if checked[maximum] < checked[minimum]:
            raise ValueError(f"{maximum} must be at least {minimum}")

    current_speed = raw.reference_current_speed_m_per_s * raw.current_factor_dimensionless
    current_direction = convention.north_offset_deg - raw.reference_current_direction_deg
    if current_speed > 0:
        if current_direction < 0:
            current_direction += convention.full_turn_deg
    else:
        current_direction = 0.0
    return ReportRow(
        excel_int_of_text(token_after("Tp")),
        convention.full_turn_deg - raw.wave_direction_deg + convention.north_offset_deg,
        raw.wave_direction_deg - raw.vessel_heading_deg,
        token_after("Hs"), current_speed, current_direction,
        raw.upper_tension_max_kn, raw.upper_tension_min_kn,
        raw.connection_tension_max_kn, raw.connection_tension_min_kn,
        convention.straight_angle_deg - raw.connection_declination_min_deg,
        convention.straight_angle_deg - raw.connection_declination_max_deg,
        raw.moonpool_minimum_bend_radius_m, raw.layspan_minimum_bend_radius_m,
        raw.moonpool_clearance_m, raw.contact_load_kn,
        raw.layspan_tension_max_kn, raw.layspan_tension_min_kn,
    )


def calculate_bending_report(
    raw_rows: Tuple[DynamicsRow, ...], metadata: ReportMetadata,
    allowables: ReportAllowables,
    convention: DirectionConvention = DirectionConvention(),
) -> BendingReport:
    """Apply the one shared row calculation and reduce the response columns.

    Source: tests/modules/excel_utilities/excel_to_image.xlsx. All sixteen
    report sheets have identical normalized formulas. No standard or clause
    is cited in the workbook. Empty helper columns produce zero extrema.
    Sheet context is explicit rather than depending on Excel CELL(filename).
    """
    if "_" not in metadata.sheet_name:
        raise ValueError("Report sheet name needs an underscore for the step label")
    step = metadata.sheet_name.split("_", 1)[1][:REPORT_STEP_CHARACTERS]
    title = None if metadata.title_prefix is None else (
        metadata.title_template.format(
            prefix=metadata.title_prefix, step=step,
            current_description=metadata.current_description,
        )
    )
    rows = tuple(reduce_dynamics_row(raw, convention) for raw in raw_rows)
    columns = tuple(zip(*(row.response_values() for row in rows)))
    maxima = tuple(max(column) for column in columns) if rows else (0.0,) * 12
    minima = tuple(min(column) for column in columns) if rows else (0.0,) * 12
    return BendingReport(
        step, title, rows, maxima + (0.0,) * 8, minima + (0.0,) * 8,
        allowables.summary_values(),
    )
