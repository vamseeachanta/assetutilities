"""Shared form and CSV handling for the two well export clients."""

from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
from loguru import logger


def request_data(cfg, item, step):
    data = cfg["form_data"][step].copy()
    box = item.get("input_box")
    if box:
        # Older well configurations supply only the value.
        field = box.get("label", "ASPxFormLayout1$ASPxTextBoxAPI")
        data[field] = str(box["value"])
    return data


def parse_export(body, item):
    """Parse before writing, then replace in the destination directory."""
    try:
        if body.lstrip().removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
            raise ValueError("received markup instead of CSV")
        frame = pd.read_csv(BytesIO(body))
        if frame.empty or any(
            not name.strip() or name.startswith("Unnamed:") for name in frame.columns
        ):
            raise ValueError("expected rows and named columns")
    except ValueError as exc:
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
