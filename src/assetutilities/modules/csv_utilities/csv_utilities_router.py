"""Standalone CSV normalization, retaining the legacy txt_file input alias."""

import csv
from itertools import islice
from pathlib import Path

import pandas as pd
import yaml


def _read_csv(source, encoding, delimiter, nrows):
    # Inspect logical records, including quoted newlines, before pandas can
    # infer an index from surplus fields or truncate a field at NUL.
    def checked_lines(stream):
        for number, line in enumerate(stream, 1):
            if "\x00" in line:
                raise ValueError(f"NUL in CSV line {number}")
            yield line.removeprefix("\ufeff") if number == 1 else line

    with pd.io.common.get_handle(source, "r", encoding=encoding, compression="infer") as handle:
        reader = csv.reader(checked_lines(handle.handle), delimiter=delimiter)
        rows = (row for row in reader if row)
        width = None
        for index, row in enumerate(islice(rows, None if nrows is None else nrows + 1)):
            if width is None:
                width = len(row)
            elif len(row) != width:
                raise ValueError(f"Expected {width} fields, got {len(row)} at data row {index}")
    return pd.read_csv(
        source, encoding=encoding, delimiter=delimiter, nrows=nrows,
        dtype=str, keep_default_na=False,
    )


class CSVUtilitiesRouter:
    def router(self, cfg):
        options = cfg["csv_utilities"]
        input_file = options.get("input_file") or options.get("txt_file")
        if not input_file:
            raise ValueError("csv_utilities requires input_file (or txt_file)")
        source = Path(input_file)
        analysis = cfg["Analysis"]
        if not source.is_absolute():
            source = Path(analysis.get("analysis_root_folder", ".")) / source
        delimiter = options.get("delimiter", ",")
        encoding = options.get("encoding") or "utf-8"
        try:
            frame = _read_csv(source, encoding, delimiter, options.get("nrows"))
        except UnicodeDecodeError:
            if options.get("encoding"):
                raise
            # Issue #91 implementation plan (2026-07-06): UTF-8 then Latin-1.
            encoding = "latin-1"
            frame = _read_csv(source, encoding, delimiter, options.get("nrows"))
        folder = Path(analysis["result_folder"])
        folder.mkdir(parents=True, exist_ok=True)
        normalized = folder / f"{source.stem}_normalized.csv"
        summary_file = folder / f"{source.stem}_summary.yml"
        summary = {
            "input_file": source.as_posix(),
            "encoding_used": encoding,
            "delimiter": delimiter,
            "n_rows": len(frame),
            "n_columns": len(frame.columns),
            "columns": frame.columns.tolist(),
        }
        metadata = yaml.safe_dump(summary, sort_keys=False).encode("utf-8")
        if normalized.exists() or summary_file.exists():
            # An unchanged CLI rerun can reuse the pair without rewriting it.
            if not (
                summary_file.is_file()
                and summary_file.read_bytes() == metadata
                and normalized.is_file()
                and normalized.read_bytes()
                == frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
            ):
                raise FileExistsError(f"CSV output collision: {normalized} or {summary_file}")
        else:
            frame.to_csv(normalized, mode="x", index=False, encoding="utf-8", lineterminator="\n")
            with summary_file.open("xb") as stream:
                stream.write(metadata)
        options["results"] = {
            "normalized": normalized.as_posix(),
            "summary": summary_file.as_posix(),
        }
        return cfg
