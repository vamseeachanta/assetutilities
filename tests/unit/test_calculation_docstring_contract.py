# ABOUTME: Docstring contract for calculations/ and constants/: a unit for every numeric
# ABOUTME: argument and return value, and a reference line, per the AGENTS.md objective (#283).
"""Every public calculation states its units and the reference it implements.

The AGENTS.md objective says every calculation states its units, its valid
range and the reference it implements. This test checks the first and last
of those for the public functions and public methods of
``assetutilities.calculations`` and ``assetutilities.constants`` (modules
whose name starts with ``_`` are private and are not walked).

What counts as stated:

- **Unit of an argument.** Its entry under ``Args:`` (or ``Parameters``)
  names a unit: an SI or US customary symbol or word, alone or compound
  (``psi``, ``kg/m³``, ``m²/s``, ``Pa·s``, ``degrees Celsius``), or says the
  value has none (``dimensionless``, ``unitless``, ``(-)``, ``ratio``,
  ``fraction``, ``count``, ``number of``). Only numeric arguments are
  checked: ``float``, ``int``, numeric sequences and arrays, and arguments
  without an annotation. Strings, booleans, mappings and objects carry no unit.
- **Unit of the return value.** The text under ``Returns:``, or the summary
  line when there is no ``Returns:`` section at all, names a unit in the same
  way. An empty ``Returns:`` section fails; it does not fall back to the summary.
  Only numeric return annotations (and none) are checked.
- **Reference.** The docstring has a nonempty section headed ``Reference``,
  ``References``, ``Ref``, ``Source`` or ``Standard``. Inside an argument
  description a reference block ends at a section heading or a new parameter
  aligned with the previous entry. Align the names on the left, or align
  their colons and start the name to the left of the reference heading.
  Parameters can themselves be named ``source`` or ``reference``.
  A bare reference heading with a NumPy underline or a colon at column zero
  starts a separate section. Reference text cannot supply an argument or
  return unit. A docstring can also cite a
  standard (``API``, ``DNV``, ``ISO``, ``ASME``, ``BS``, ``NORSOK`` and the
  others in ``_STANDARD``) or an author and year (``Achenbach, 1968``).

Functions that fail today are listed in
``calculation_docstring_contract_allowlist.txt`` with the issue number.
The list only shrinks: a function that is not on it must pass, and a function
on it that now passes must be taken off.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
import typing
from pathlib import Path

import numpy as np
import pytest

import assetutilities.calculations
import assetutilities.constants

PACKAGES = (assetutilities.calculations, assetutilities.constants)
ALLOWLIST = Path(__file__).with_name("calculation_docstring_contract_allowlist.txt")

# Unit words and symbols. A compound such as kg/m³ or Pa·s is a unit when
# every part, after removing exponents, is in this set. "in" (inch) and "t"
# (tonne) are accepted only inside a compound, because both are common words.
_UNIT_PARTS = {
    # length
    "m",
    "mm",
    "cm",
    "km",
    "µm",
    "um",
    "ft",
    "inch",
    "inches",
    "yd",
    "mi",
    "nmi",
    "metre",
    "metres",
    "meter",
    "meters",
    "foot",
    "feet",
    "millimetre",
    "millimetres",
    # time and frequency
    "s",
    "sec",
    "second",
    "seconds",
    "min",
    "minute",
    "minutes",
    "h",
    "hr",
    "hour",
    "hours",
    "day",
    "days",
    "year",
    "years",
    "yr",
    "Hz",
    "rpm",
    # angle and temperature
    "rad",
    "radian",
    "radians",
    "deg",
    "degree",
    "degrees",
    "°",
    "°C",
    "°F",
    "degC",
    "degF",
    "K",
    "Celsius",
    "Fahrenheit",
    "Kelvin",
    # pressure, stress and force
    "Pa",
    "kPa",
    "MPa",
    "GPa",
    "psi",
    "psia",
    "psig",
    "ksi",
    "bar",
    "atm",
    "dbar",
    "N",
    "kN",
    "MN",
    "lbf",
    "kip",
    "kips",
    "newton",
    "newtons",
    "pascal",
    "pascals",
    # mass, energy, power
    "kg",
    "g",
    "tonne",
    "tonnes",
    "te",
    "lb",
    "lbs",
    "lbm",
    "kilogram",
    "kilograms",
    "J",
    "kJ",
    "MJ",
    "W",
    "kW",
    "MW",
    "Nm",
    "Btu",
    # volume and concentration
    "m3",
    "bbl",
    "gal",
    "L",
    "ppg",
    "ppt",
    "ppm",
    "psu",
    # money and counts
    "USD",
    "EUR",
    "GBP",
    "$",
    "%",
    "percent",
    "cycle",
    "cycles",
    "knot",
    "knots",
}
_COMPOUND_ONLY = {"in", "t"}
_NO_UNIT = re.compile(
    r"dimensionless|unitless|non-?dimensional|\(-\)|\[-\]|\bratio\b|\bfraction\b"
    r"|\bcount\b|\bnumber of\b",
    re.IGNORECASE,
)
_TOKEN = re.compile(r"[^\s,;:()\[\]{}=]+")
_EXPONENT = re.compile(r"(\^?-?[0-9]+|[²³⁻¹])+$")

_REFERENCE_HEADING = re.compile(
    r"\s*(?:references?|ref\.?|sources?|standards?)\s*(?::(.*))?", re.IGNORECASE
)
_STANDARD = re.compile(
    r"\b(API|DNV|DNVGL|ISO|ASME|BS|EN|NORSOK|ABS|IEC|ASTM|AISC|NACE|ITTC|NIST|OCIMF"
    r"|CFR|UNESCO|IES|PD)\b[\s-]*[A-Z0-9]"
)
_AUTHOR_YEAR = re.compile(
    r"\b[A-Z][A-Za-z'\-]+(?:(?:,\s*|\s+and\s+|\s*&\s*)[A-Z][A-Za-z'\-]+)*"
    r"(?:\s+et\s+al\.?)?,?\s*\(?(?:18|19|20)\d{2}[a-z]?\)?"
)

_SECTION = re.compile(
    r"^\s*(Args|Arguments|Parameters|Returns?|Yields|Raises|Notes?|Examples?|"
    r"Attributes|See Also|Warnings?)\s*:?\s*$"
)
_ARGUMENT = re.compile(r"^\s*\*{0,2}(?P<name>\w+)\s*(?:\([^)]*\))?\s*:")
_NUMERIC = (float, int)


def _is_unit_token(token: str) -> bool:
    token = token.strip(".'\"`")
    if not token:
        return False
    parts = [p for p in re.split(r"[/·*]", token) if p]
    if not parts:
        return False
    compound = len(parts) > 1
    for part in parts:
        base = _EXPONENT.sub("", part) or part
        if base in _UNIT_PARTS:
            continue
        if compound and base in _COMPOUND_ONLY:
            continue
        if compound and base == "1":  # 1/s
            continue
        return False
    return True


def states_unit(text: str) -> bool:
    """True when ``text`` names a unit or says the value has none."""
    if _NO_UNIT.search(text):
        return True
    return any(_is_unit_token(tok) for tok in _TOKEN.findall(text))


def states_reference(doc: str, sections: dict[str, list[str]] | None = None) -> bool:
    """True for a nonempty reference section, a standard or an author-year."""
    if sections is None:
        sections = _sections(doc)
    return bool(
        any(line.strip() for line in sections.get("references", []))
        or _STANDARD.search(doc)
        or _AUTHOR_YEAR.search(doc)
    )


def _sections(
    doc: str, signature: inspect.Signature = inspect.Signature()
) -> dict[str, list[str]]:
    """Split cleaned Google or NumPy text, optionally with an inspected signature.

    Empty text gives an empty summary. Non-text input or a signature of
    any type other than ``inspect.Signature`` raises ``TypeError``.
    """
    if not isinstance(signature, inspect.Signature):
        raise TypeError("signature must be an inspect.Signature")
    parameters = signature.parameters
    out: dict[str, list[str]] = {"summary": []}
    current = "summary"
    in_args = False
    entry_indent = entry_end = None
    reference_indent = 0
    lines = str.splitlines(doc)  # require text even for an empty input
    for i, line in enumerate(lines):
        if set(line.strip()) == {"-"}:  # NumPy underline
            continue
        # A section heading ends even a nested reference, at any indent.
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        underlined = bool(nxt) and set(nxt) == {"-"}
        match = _SECTION.match(line)
        if match and (line.rstrip().endswith(":") or underlined):
            name = match.group(1).lower()
            current = {
                "arguments": "args",
                "parameters": "args",
                "return": "returns",
                "yields": "returns",
            }.get(name, name)
            out.setdefault(current, [])
            in_args = current == "args"
            entry_indent = entry_end = None
            continue

        indent = len(line) - len(line.lstrip())
        reference = _REFERENCE_HEADING.fullmatch(line)
        if reference and not (reference[1] or "").strip():
            if underlined or (indent == 0 and line.rstrip().endswith(":")):
                in_args = False

        if in_args and (entry := _ARGUMENT.match(line)):
            name = entry["name"]
            key = f"arg:{name}"
            # A citation can name a later parameter. Resume at an aligned
            # row, ignoring even a matching colon inside the citation.
            at_entry = (
                current != "references"
                or indent == entry_indent
                or (indent < reference_indent and entry.end() == entry_end)
            )
            inferred = not parameters and (entry_indent is None or indent <= entry_indent)
            if at_entry and key not in out and (name in parameters or inferred):
                current = key
                entry_indent, entry_end = indent, entry.end()
                out[current] = [line[entry.end() :]]
                continue
        if reference:
            current = "references"
            reference_indent = indent
            out.setdefault(current, []).append(reference.group(1) or "")
            continue
        if current.startswith("arg:") and line.strip() and indent <= entry_indent:
            current = "args"
        out[current].append(line)
    return out


def _is_numeric(annotation) -> bool:
    """Numeric scalars, sequences and arrays, and no annotation at all."""
    if annotation is inspect.Parameter.empty:
        return True
    if annotation in (None, type(None)):
        return False
    if isinstance(annotation, str):
        return bool(
            re.search(r"\b(float|int|ndarray|ArrayLike)\b", annotation)
        ) and not re.search(r"\b(str|bool|dict|Mapping)\b", annotation)
    if annotation is bool:
        return False
    if annotation in _NUMERIC:
        return True
    name = getattr(annotation, "__name__", "")
    if name in ("ndarray", "Series", "floating", "integer"):
        return True
    args = typing.get_args(annotation)
    if args:
        meaningful = [a for a in args if a not in (type(None), Ellipsis)]
        return any(_is_numeric(a) for a in meaningful)
    return False


def check(func) -> list[str]:
    """Check an inspectable callable with a nonblank text docstring."""
    doc = inspect.getdoc(func) or ""
    if not doc:
        return ["no docstring"]
    problems: list[str] = []
    signature = inspect.signature(func)
    sections = _sections(doc, signature)
    try:
        hints = typing.get_type_hints(func)
    except (TypeError, ValueError, NameError):
        hints = {}
    for name, param in signature.parameters.items():
        if name in ("self", "cls") or param.kind in (
            param.VAR_POSITIONAL,
            param.VAR_KEYWORD,
        ):
            continue
        if not _is_numeric(hints.get(name, param.annotation)):
            continue
        text = " ".join(sections.get(f"arg:{name}", []))
        if not states_unit(text):
            problems.append(f"{name}: no unit")
    returns = hints.get("return", signature.return_annotation)
    if returns is not None and _is_numeric(returns):
        # The summary stands in only when there is no Returns section at all.
        lines = sections["returns"] if "returns" in sections else sections["summary"][:1]
        text = " ".join(lines)
        if not states_unit(text):
            problems.append("return: no unit")
    if not states_reference(doc, sections):
        problems.append("no reference line")
    return problems


def public_callables():
    """Yield (key, callable) for each public function and public method."""
    for package in PACKAGES:
        for info in pkgutil.iter_modules(package.__path__):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{package.__name__}.{info.name}")
            # Keep checking transferred functions under their public import paths.
            exports = (
                getattr(module, "__all__", ())
                if package is assetutilities.calculations else ()
            )
            for name in sorted(set(vars(module)).union(exports)):
                obj = getattr(module, name)
                defined_here = getattr(obj, "__module__", None) == module.__name__
                if name.startswith("_") or not (defined_here or name in exports):
                    continue
                if inspect.isfunction(obj):
                    yield f"{module.__name__}:{name}", obj
                elif inspect.isclass(obj):
                    for attr, member in sorted(vars(obj).items()):
                        if attr.startswith("_"):
                            continue
                        if isinstance(member, (staticmethod, classmethod)):
                            member = member.__func__
                        if inspect.isfunction(member):
                            yield f"{module.__name__}:{name}.{attr}", member


def read_allowlist() -> set[str]:
    entries = set()
    for line in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        key = line.split("#", 1)[0].strip()
        if key:
            entries.add(key)
    return entries


FAILURES = {key: check(func) for key, func in public_callables()}
FAILURES = {key: problems for key, problems in FAILURES.items() if problems}


def test_walk_finds_the_public_functions():
    keys = {key for key, _ in public_callables()}
    assert "assetutilities.constants.seawater:seawater_density" in keys
    assert (
        "assetutilities.calculations.riser_viv:drag_coefficient_smooth_cylinder" in keys
    )
    assert not any(":_" in key or "._" in key.split(":")[1] for key in keys)


def test_every_failing_function_is_on_the_allowlist():
    new = sorted(set(FAILURES) - read_allowlist())
    assert not new, (
        "These functions do not state a unit or a reference (#283). Add them to "
        "the docstring; do not add them to the allow-list:\n"
        + "\n".join(f"  {key}  # {'; '.join(FAILURES[key])}" for key in new)
    )


def test_allowlist_only_shrinks():
    keys = {key for key, _ in public_callables()}
    allowed = read_allowlist()
    missing = sorted(allowed - keys)
    fixed = sorted(allowed & keys - set(FAILURES))
    assert not missing, f"Allow-list names functions that do not exist: {missing}"
    assert not fixed, (
        f"These functions now pass; remove them from {ALLOWLIST.name}: {fixed}"
    )


# --- The checker itself: each rule must be able to fail. ----------------------


def _complete(diameter: float, grade: str) -> float:
    """Return the drag force per unit length in N/m.

    Args:
        diameter: Outside diameter, m.
        grade: Material grade name.

    Returns:
        Drag force per unit length, N/m.

    Reference: Morison et al. (1950).
    """


def _no_arg_unit(diameter: float) -> float:
    """Return the force.

    Args:
        diameter: Outside diameter of the pipe.

    Returns:
        Force in kN.

    Reference: DNV-RP-C205.
    """


def _no_return_unit(diameter: float) -> float:
    """Return the force.

    Args:
        diameter: Outside diameter in inches.

    Returns:
        The force on the pipe.

    Source: API RP 2A.
    """


def _no_reference(ratio: float) -> float:
    """Return a stress in MPa.

    Args:
        ratio: Diameter to thickness ratio.
    """


def _numpy_style(depth, salinity_ppt):
    """Pressure at depth.

    Parameters
    ----------
    depth : float
        Water depth, m.
    salinity_ppt : float
        Salinity in parts per thousand, ppt.

    Returns
    -------
    float
        Pressure in kPa (UNESCO 1983).
    """


@pytest.mark.parametrize(
    ("func", "expected"),
    [
        (_complete, []),
        (_no_arg_unit, ["diameter: no unit"]),
        (_no_return_unit, ["return: no unit"]),
        (_no_reference, ["no reference line"]),
        (_numpy_style, []),
    ],
)
def test_checker_rules(func, expected):
    assert check(func) == expected


@pytest.mark.parametrize("heading", ["Reference", "Source"])
def test_reference_units_do_not_supply_return_unit(monkeypatch, heading):
    doc = _no_return_unit.__doc__.replace(
        "Source: API RP 2A.", f"{heading}: derived from pressure (Pa) times area (m²)."
    )
    monkeypatch.setattr(_no_return_unit, "__doc__", doc)
    assert check(_no_return_unit) == ["return: no unit"]


@pytest.mark.parametrize(
    "text",
    [
        "Standard deviation of stress in MPa.",
        "Reference stress in MPa.",
        "Return a stress in MPa.\n\n    Reference:",
    ],
)
def test_prose_and_empty_headings_are_not_references(monkeypatch, text):
    doc = _no_reference.__doc__.replace("Return a stress in MPa.", text)
    monkeypatch.setattr(_no_reference, "__doc__", doc)
    assert check(_no_reference) == ["no reference line"]


def _pressure_force(pressure: float, area: float) -> float:
    """Compute force from pressure in Pa.

    Args:
        pressure: Pressure in Pa.
        area: Area in m².

    Returns:
    Source: Force balance.
    """


def test_indented_reference_heading_does_not_supply_return_unit(monkeypatch):
    doc = (
        "Return the force.\n\nArgs:\n    diameter: Outside diameter in inches.\n\n"
        "Returns:\n    The force.\n\n    References:\n"
        "        Morison et al. (1950), pressure in Pa.\n"
    )
    monkeypatch.setattr(_no_return_unit, "__doc__", doc)
    assert check(_no_return_unit) == ["return: no unit"]


def test_empty_returns_section_does_not_fall_back_to_summary():
    assert check(_pressure_force) == ["return: no unit"]


@pytest.mark.parametrize(
    "section",
    [
        "    Returns:\n        The pressure.",
        "    Returns\n    -------\n        The pressure.",
        "    Returns:",
    ],
    ids=["google", "numpy", "empty"],
)
def test_indented_returns_ends_nested_reference(section):
    def func(depth_m: float) -> float:
        pass

    func.__doc__ = (
        "Compute pressure at depth in m.\n\nParameters\n----------\n"
        "depth_m : float\n    Water depth in m.\n"
        "    References:\n        Memo 12.\n\n" + section
    )
    assert check(func) == ["return: no unit"]


@pytest.mark.parametrize(
    "entry",
    [
        "    source: Source pressure in Pa.",
        "    reference:\n        Reference pressure in Pa.",
        "    standard (float): Standard pressure in Pa.",
    ],
)
def test_argument_named_like_a_heading_stays_an_argument(monkeypatch, entry):
    name = entry.split(":")[0].split("(")[0].strip()

    def func(value: float) -> float:
        pass

    func.__doc__ = (
        f"Return a force in N.\n\nArgs:\n{entry}\n\nReturns:\n    Force, N.\n\n"
        "Reference: DNV-RP-C205.\n"
    )
    func.__signature__ = inspect.Signature(
        [inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD,
                           annotation=float)],
        return_annotation=float,
    )
    func.__annotations__ = {name: float, "return": float}
    assert check(func) == []


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("    References\n    ----------\n    Memo 12.\n", []),
        ("References:\n    Memo 12.\n", []),
        ("    References:\n        Memo 12.\n", []),
    ],
)
def test_reference_headings_after_arguments(tail, expected):
    def func(depth: float) -> None:
        pass

    func.__doc__ = "Pressure.\n\nParameters\n----------\ndepth : float\n    m.\n\n" + tail
    assert check(func) == expected


@pytest.mark.parametrize(
    "doc",
    [
        # NumPy: heading inside the description of depth (second reader, round 3).
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n\n"
        "    References:\n        Morison et al. (1950), pressure in Pa.\n",
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n"
        "    Source: Morison et al. (1950), pressure in Pa.\n",
        # Google: the same heading below an entry at four spaces.
        "Pressure.\n\nArgs:\n    depth: Water depth.\n\n"
        "        References:\n            Morison et al. (1950), pressure in Pa.\n",
        # Cited text at the heading's own indent or shallower (second reader, round 4).
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n\n"
        "    References:\n    Morison et al. (1950), pressure in Pa.\n",
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n\n"
        "    References:\n\n    Morison et al. (1950), pressure in Pa.\n",
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n\n"
        "    Reference:\n    Morison et al. (1950), pressure in Pa.\n",
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n\n"
        "    References:\n   Morison et al. (1950), pressure in Pa.\n",
        "Pressure.\n\nArgs:\n    depth: Water depth.\n\n"
        "        References:\n        Morison et al. (1950), pressure in Pa.\n",
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n"
        "    Source: Morison et al. (1950), measured\n    pressure in Pa.\n",
        # Fail-safe: a unit written after the block is read as reference text.
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth.\n"
        "    References:\n        Morison et al. (1950).\n    Measured in m.\n",
    ],
)
def test_indented_reference_inside_argument_supplies_no_unit(doc):
    def func(depth: float) -> None:
        pass

    func.__doc__ = doc
    assert check(func) == ["depth: no unit"]
    assert any("Morison" in line for line in _sections(inspect.getdoc(func))["references"])


def test_aligned_parameter_colons_keep_citation_units_out_of_the_rate(monkeypatch):
    from assetutilities.calculations.lifecycle_cost import net_present_value

    doc = (
        "Compute net present value.\n\nParameters\n----------\n"
        "        costs : sequence of float\n            Cash flows in USD.\n"
        "discount_rate : float\n    Annual discount rate.\n"
        "    References:\n        Budget (2025), costs in USD.\n\n"
        "Returns\n-------\n    Net present value in USD.\n"
    )
    monkeypatch.setattr(net_present_value, "__doc__", doc)
    assert check(net_present_value) == ["discount_rate: no unit"]

    with_unit = doc.replace("rate.", "rate as a fraction.")
    monkeypatch.setattr(net_present_value, "__doc__", with_unit)
    assert check(net_present_value) == []


@pytest.mark.parametrize(
    ("after", "citation"),
    [
        ("Present value in USD.", "Budget memo."),
        ("Annual discount rate.", "Budget memo."),
        (
            "Annual discount rate.",
            "Budget memo.\n                  discount_rate: Costs in USD.",
        ),
        (
            "Present value in USD.",
            "Budget memo.\n                  discount_rate: Costs in USD.",
        ),
    ],
    ids=["after-npv", "after-rate", "repeated-name-in-citation", "name-before-rate"],
)
def test_aligned_arguments_after_a_reference_keep_their_own_units(
    monkeypatch, after, citation
):
    from assetutilities.calculations.lifecycle_cost import annual_equivalent_cost

    doc = (
        "Compute the annual cost.\n\nParameters\n----------\n"
        "          npv : float\n              Present value in USD.\n"
        "discount_rate : float\n              Annual discount rate.\n"
        "   life_years : int\n              Service life in years.\n\n"
        "Returns\n-------\nfloat\n    Annual cost in USD/year.\n"
    )
    reference = f"\n              References:\n                  {citation}"
    doc = doc.replace(after, after + reference)
    monkeypatch.setattr(annual_equivalent_cost, "__doc__", doc)
    assert check(annual_equivalent_cost) == ["discount_rate: no unit"]

    with_unit = doc.replace("rate.", "rate as a fraction.")
    monkeypatch.setattr(annual_equivalent_cost, "__doc__", with_unit)
    assert check(annual_equivalent_cost) == []


@pytest.mark.parametrize("indent", [7, 12], ids=["shallow", "deep"])
@pytest.mark.parametrize(
    ("first", "later", "unit"),
    [
        ("costs: Cash flows in USD.", "discount_rate", "fraction"),
        # In the deeper case the two colons line up despite the indentation.
        ("discount_rate: Annual rate as a fraction.", "costs", "USD"),
    ],
)
def test_google_citation_cannot_document_a_later_argument(
    monkeypatch, first, later, unit, indent
):
    from assetutilities.calculations.lifecycle_cost import net_present_value

    doc = (
        "Return the net present value in USD.\n\nArgs:\n"
        f"    {first}\n"
        "        Source: Budget memo.\n"
        f"{' ' * indent}{later}: Costs in USD.\n"
    )
    for entry in ("", f"    {later}: Annual estimate.\n"):
        monkeypatch.setattr(net_present_value, "__doc__", doc + entry)
        assert check(net_present_value) == [f"{later}: no unit"]

    doc = doc.replace("Costs in USD.", "See appendix.")
    doc += f"    {later}: Annual estimate ({unit}).\n"
    monkeypatch.setattr(net_present_value, "__doc__", doc)
    assert check(net_present_value) == []


def test_arguments_after_an_indented_reference_are_still_read():
    def func(depth: float, source: float) -> None:
        pass

    func.__doc__ = (
        "Pressure.\n\nParameters\n----------\ndepth : float\n    Water depth in m.\n\n"
        "    References:\n        Morison et al. (1950).\n"
        "source : float\n    Source pressure in Pa.\n"
    )
    assert check(func) == []
    func.__doc__ = func.__doc__.replace("in Pa.", "level.")
    assert check(func) == ["source: no unit"]


def test_numpy_argument_named_source_stays_an_argument():
    def func(source):
        """Return a force in N.

        Parameters
        ----------
        source : float
            Source pressure in Pa.

        References
        ----------
        Morison et al. (1950).
        """

    assert check(func) == []
    assert _sections(inspect.getdoc(func))["references"] == ["", "Morison et al. (1950)."]


@pytest.mark.parametrize(
    "doc",
    [
        None,
        "",
        "   ",
        float("nan"),
        True,
        np.int32(3),
        np.timedelta64(1, "s"),
        np.datetime64("2026-01-01"),
        1 + 2j,
        b"Return a force in N.",
    ],
    ids=repr,
)
def test_non_text_docstrings_are_refused(doc):
    def func(value: float) -> float:
        pass

    func.__doc__ = doc
    assert check(func) == ["no docstring"]


def test_sections_distinguishes_empty_text_from_empty_bytes():
    assert _sections("") == {"summary": []}
    with pytest.raises(TypeError):
        _sections(b"")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Density in kg/m³", True),
        ("Kinematic viscosity, m²/s", True),
        ("Dynamic viscosity in Pa·s", True),
        ("Temperature in degrees Celsius", True),
        ("Burst rating, psi.", True),
        ("Drag coefficient Cd (dimensionless).", True),
        ("Stiffness, lb/in", True),
        ("Outside diameter in the water", False),
        ("The value at t", False),
        ("Reynolds number (U * D / nu)", False),
    ],
)
def test_states_unit(text, expected):
    assert states_unit(text) is expected
