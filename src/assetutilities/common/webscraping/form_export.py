"""Shared form and CSV handling for the two well export clients."""

import csv
from collections.abc import Mapping
from io import StringIO
from numbers import Integral
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
from loguru import logger

from assetutilities.calculations._checks import require_positive


def request_data(cfg, item, step):
    """Copy a form step and replace its well field with the item's identifier.

    The input_box must name a field in the template (defaulting to the
    legacy API field). Accept positive integers and ASCII digit strings,
    preserving leading zeroes in identifiers supplied as text.
    """
    data = cfg["form_data"][step].copy()
    box = item.get("input_box")
    if not isinstance(box, Mapping) or "value" not in box:
        raise ValueError("input_box must specify a well value")
    field = box.get("label", "ASPxFormLayout1$ASPxTextBoxAPI")
    if not isinstance(field, str) or not field.strip() or field not in data:
        raise ValueError("input_box.label must name a field in the form template")
    value = box["value"]
    if isinstance(value, str):
        if not value.isascii() or not value.isdecimal() or not value.strip("0"):
            raise ValueError("input_box.value must contain a positive well number")
    else:
        require_positive("input_box.value", value)
        if not isinstance(value, Integral):
            raise ValueError("input_box.value must be an integer or digit string")
    data[field] = str(value)
    return data


def parse_export(body, item):
    """Accept rectangular UTF-8 CSV bytes with named columns and data.

    A blank or missing cell is allowed. At least one nonblank text or
    finite numeric value must remain outside the well identifier column.
    The item gives the output label and, when saving, the destination directory.
    Invalid responses return None before any file is opened for writing.
    """
    try:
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
        if not header or any(
            not name.strip() or name.startswith("Unnamed:") for name in header
        ):
            raise ValueError("expected named columns")
        if any(len(row) != len(header) for row in rows):
            raise ValueError("record width differs from header")
        source.seek(0)
        frame = pd.read_csv(source)
        # A well identifier alone cannot replace an observation. pandas
        # leaves whitespace-padded missing tokens and infinities in the frame.
        missing = {"", "nan", "na", "null", "none", "inf", "infinity"}
        if not any(
            str(cell).strip().casefold().lstrip("+-") not in missing
            for col in frame
            if col.strip().casefold() != "well"
            for cell in frame[col].dropna()
        ):
            raise ValueError("expected at least one observation")
    except (ValueError, csv.Error) as exc:
        logger.error("Invalid CSV export for {}: {}", item["label"], exc)
        return None

    if item.get("save_csv", True):
        path = Path(item["output_dir"]) / f"{item['label']}.csv"
        temp = NamedTemporaryFile(dir=path.parent, delete=False)
        pending = Path(temp.name)
        try:
            with temp:
                temp.write(body)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    return frame
