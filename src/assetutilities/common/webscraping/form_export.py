"""Shared form and CSV handling for the two well export clients."""

import csv
import re
from collections.abc import Mapping
from io import StringIO
from numbers import Integral
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from loguru import logger

from assetutilities.calculations._checks import require_positive

_API_FIELD = "ASPxFormLayout1$ASPxTextBoxAPI"
_EXPORT_EVENT = {
    "__EVENTTARGET": "ASPxFormLayout2$btnCsvExport",
    "__EVENTARGUMENT": "Click",
}
_WELL_NUMBER = re.compile(r"0*[1-9][0-9]*")
_IDENTIFIER = re.compile(r"(?:api|well|apiwell)(?:id|number|no)?")
_WELL_NAME = {"wellname", "wellnamesuffix", "wellsuffix"}
_MISSING = {
    "",
    "nan",
    "na",
    "n/a",
    "#n/a",
    "#n/a n/a",
    "#na",
    "<na>",
    "null",
    "none",
    "inf",
    "infinity",
    "1.#ind",
    "1.#qnan",
}


def request_data(cfg, item, step):
    """Copy the first_request or second_request template from form_data.

    The item's input_box must select a field (defaulting to the legacy API
    field) and a positive integer or ASCII digit string. Only the supplied
    CSV export event may rely on the first request's selection via viewstate.
    """
    if not isinstance(step, str) or step not in ("first_request", "second_request"):
        raise ValueError("step must be first_request or second_request")
    forms = cfg.get("form_data") if isinstance(cfg, Mapping) else None
    if not isinstance(forms, Mapping) or not isinstance(forms.get(step), Mapping):
        raise ValueError("form_data must contain a mapping for the requested step")
    data = dict(forms[step])
    box = item.get("input_box") if isinstance(item, Mapping) else None
    if not isinstance(box, Mapping) or "value" not in box:
        raise ValueError("input_box must specify a well value")
    field = box.get("label", _API_FIELD)
    if not isinstance(field, str) or not field.strip():
        raise ValueError("input_box.label must name a field in the form template")
    value = box["value"]
    if isinstance(value, str):
        if not _WELL_NUMBER.fullmatch(value):
            raise ValueError("input_box.value must contain a positive well number")
    else:
        require_positive("input_box.value", value)
        if not isinstance(value, Integral):
            raise ValueError("input_box.value must be an integer or digit string")
    if field in data:
        data[field] = str(value)
    elif not (
        step == "second_request"
        and data == _EXPORT_EVENT
        and isinstance(forms.get("first_request"), Mapping)
        and field in forms["first_request"]
    ):
        raise ValueError("input_box.label must name a field in the form template")
    return data


def parse_export(body, item):
    """Accept rectangular UTF-8, comma-separated bytes with named columns.

    Allow a trailing comma when the final field is empty in every record.
    Require data outside well/API numbers, well names and suffixes. Return
    these identifiers as text and parse decimals with round-trip precision.
    Headers containing semicolons, tabs or pipes are ambiguous. If an
    input_box is supplied, each returned ID must match its positive integer
    or ASCII digit string exactly, including leading zeroes. The item names
    a file label, a boolean save_csv flag (default True) and, when saving,
    a destination directory. Invalid responses or settings return None.
    """
    if not isinstance(item, Mapping):
        return None
    label = item.get("label")
    try:
        if not isinstance(label, str) or not label.strip() or Path(label).name != label:
            raise ValueError("expected a file label")
        save = item.get("save_csv", True)
        if not isinstance(save, bool):
            raise ValueError("save_csv must be a boolean")
        directory = item.get("output_dir")
        if save and (
            not isinstance(directory, (str, Path)) or not str(directory).strip()
        ):
            raise ValueError("expected an output directory")
        requested = None
        field = _API_FIELD
        if "input_box" in item:
            box = item["input_box"]
            if not isinstance(box, Mapping):
                raise ValueError("expected an input_box mapping")
            field = box.get("label", _API_FIELD)
            if not isinstance(field, str) or not field.strip():
                raise ValueError("expected a well field name")
            value = box.get("value")
            if not isinstance(value, str):
                require_positive("input_box.value", value)
                if not isinstance(value, Integral):
                    raise ValueError("expected an integer well number")
            requested = str(value)
            if not _WELL_NUMBER.fullmatch(requested):
                raise ValueError("expected a positive well number")

        if not isinstance(body, bytes) or b"\x00" in body:
            raise ValueError("expected CSV bytes without NUL characters")
        text = body.decode("utf-8-sig")
        if text.lstrip().removeprefix("\ufeff").lstrip().startswith("<"):
            raise ValueError("received markup instead of CSV")
        # pandas pads short records and can treat extra fields as an index.
        # Check logical records first so quoted commas and newlines stay intact.
        source = StringIO(text, newline="")
        rows = (row for row in csv.reader(source, strict=True) if row)
        header = next(rows, [])
        trailing_comma = header[-1:] == [""]
        if trailing_comma:
            header.pop()
        if not header or any(
            not name.strip() or name.startswith("Unnamed:") for name in header
        ):
            raise ValueError("expected named columns")
        # A different separator can hide an ID in what looks like one field.
        if any(re.search(r"[;|\t]", name) for name in header):
            raise ValueError("expected comma-separated headers")
        # Use positions so duplicate headers cannot hide an identifier.
        identifiers = set()
        text_columns = {}
        for i, name in enumerate(header):
            key = re.sub(r"[\s_.#-]", "", name.casefold())
            if (
                name.strip().casefold() == field.strip().casefold()
                or _IDENTIFIER.fullmatch(key)
            ):
                identifiers.add(i)
            if i in identifiers or key in _WELL_NAME:
                text_columns[i] = str
        observed = False
        for row in rows:
            if trailing_comma and row.pop() != "":
                raise ValueError("expected an empty trailing field")
            if len(row) != len(header):
                raise ValueError("record width differs from header")
            for i, cell in enumerate(row):
                value = cell.strip()
                if i in identifiers:
                    if requested is not None and value != requested:
                        raise ValueError(
                            "returned well differs from the requested well"
                        )
                elif i not in text_columns and (
                    value.casefold().lstrip("+-") not in _MISSING
                ):
                    observed = True
        if not observed:
            raise ValueError("expected at least one observation")
        source.seek(0)
        frame = pd.read_csv(
            source,
            dtype=text_columns,
            float_precision="round_trip",
            usecols=range(len(header)) if trailing_comma else None,
        )
    except (ValueError, csv.Error) as exc:
        logger.error("Invalid CSV export for {}: {}", label, exc)
        return None

    if save:
        path = Path(directory) / f"{label}.csv"
        # A private staging directory lets new files respect the caller's umask.
        with TemporaryDirectory(dir=path.parent) as staging:
            pending = Path(staging) / path.name
            pending.write_bytes(body)
            if path.is_file():
                pending.chmod(path.stat().st_mode & 0o777)
            pending.replace(path)
    return frame
