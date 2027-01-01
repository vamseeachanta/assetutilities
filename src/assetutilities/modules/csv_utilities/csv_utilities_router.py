"""Standalone CSV normalization, retaining the legacy txt_file input alias."""

import codecs
import csv
import re
import sys
from functools import partial
from io import StringIO
from itertools import chain
from numbers import Integral
from pathlib import Path
from threading import Lock

import numpy as np
import pandas as pd
import yaml

from assetutilities.calculations import _checks


# Python 3.12 stores the CSV field limit in a C long, narrower than sys.maxsize
# on 64-bit Windows. Use its native range even when a field spans many lines.
_MAX_FIELD_SIZE = np.iinfo("l").max
_CSV_LIMIT_LOCK = Lock()


def _decoded_lines(stream, encoding):
    """Yield lines from a binary input and a validated, canonical text codec.

    A buffered text reader could decode invalid bytes in a later record before
    returning the header. Keep buffering below the decoder for limited reads.
    """
    if encoding in {"utf-8", "utf-8-sig", "ascii", "iso8859-1"}:
        # CR and LF are unambiguous bytes in these encodings. Split bare CRs
        # too, and keep a single decoder so only the first BOM is special.
        lines = (line for block in stream for line in block.splitlines(keepends=True))
        yield from codecs.iterdecode(lines, encoding)
        return

    # Other codecs can embed either byte in a character. Feed the incremental
    # decoder only until a decoded line ending, preserving both halves of CRLF
    # in multiline fields. Outside quotes a separate LF is a blank line.
    line = []
    for text in codecs.iterdecode(iter(partial(stream.read, 1), b""), encoding):
        for char in text:
            line.append(char)
            if char in "\r\n":
                yield "".join(line)
                line.clear()
    if line:
        yield "".join(line)


def _read_csv(source, encoding, delimiter, nrows):
    """Read a nonblank local str or Path with a named text encoding.

    nrows is a nonnegative Python or NumPy integer, excluding booleans and
    durations. A null delimiter means comma. Single characters and the whitespace
    separator honor CSV quoting. Other regex separators split stripped lines.
    """
    if not isinstance(source, (str, Path)) or not str(source).strip() or "\x00" in str(source):
        raise ValueError("input_file must be a nonblank path")
    if not isinstance(encoding, str) or not encoding.strip() or "\x00" in encoding:
        raise ValueError("encoding must name a text encoding")
    try:
        "".encode(encoding)  # Reject binary transforms registered as codecs.
        codec = codecs.lookup(encoding)
    except LookupError as exc:
        raise ValueError(f"encoding must name a text encoding: {encoding}") from exc
    if delimiter is None:
        delimiter = ","
    if not isinstance(delimiter, str) or not delimiter or any(c in delimiter for c in "\r\n\x00"):
        raise ValueError("delimiter must be a character or a separator pattern")
    _checks.require_non_negative("nrows", nrows)
    if not isinstance(nrows, Integral):
        raise ValueError("nrows must be a nonnegative integer")
    nrows = int(nrows)

    whitespace = delimiter == r"\s+"
    pattern = None
    if len(delimiter) > 1 and not whitespace:
        try:
            pattern = re.compile(delimiter)
        except re.error as exc:
            raise ValueError(f"delimiter is an invalid pattern: {exc}") from exc

    def checked_lines(stream):
        quoted = False
        for number, line in enumerate(stream, 1):
            if "\x00" in line:
                raise ValueError(f"NUL in CSV line {number}")
            if number == 1:
                line = line.removeprefix("\ufeff")
            if whitespace:
                # Match csv.reader: a quote opens only at a field boundary.
                # A literal inch mark in 12" cannot shield the next tab.
                chars = list(line)
                field_start = not quoted
                i = 0
                while i < len(chars):
                    char = chars[i]
                    if quoted:
                        if char == '"':
                            if line.startswith('""', i):
                                i += 1
                            else:
                                quoted = False
                    elif char in " \t":
                        chars[i] = " "
                        field_start = True
                    else:
                        quoted = field_start and char == '"'
                        field_start = False
                    i += 1
                line = "".join(chars)
                if not quoted:
                    line = line.rstrip(" \t\r\n")
            yield line

    # Consume each record once. A quoted multiline field takes its continuation
    # lines directly from the iterator, bypassing the blank-record filter.
    rows = []
    limited = nrows != sys.maxsize
    with pd.io.common.get_handle(
        source, "rb" if limited else "r", encoding=encoding,
        compression="infer", is_text=not limited,
    ) as handle:
        stream = _decoded_lines(handle.handle, codec.name) if limited else handle.handle
        lines = checked_lines(stream)
        for line in lines:
            if pattern is not None:
                if not line.strip():
                    continue
                row = pattern.split(line.strip())
            else:
                if not line.strip(" \t\r\n") and delimiter not in line:
                    continue
                reader = csv.reader(
                    chain((line,), lines), delimiter=" " if whitespace else delimiter,
                    skipinitialspace=whitespace, strict=True,
                )
                # The field limit belongs to the process, not the reader. Only
                # raise it while parsing one record and restore it even on errors.
                with _CSV_LIMIT_LOCK:
                    previous = csv.field_size_limit(_MAX_FIELD_SIZE)
                    try:
                        row = next(reader)
                    except csv.Error as exc:
                        raise pd.errors.ParserError(str(exc)) from exc
                    finally:
                        csv.field_size_limit(previous)
            if rows and len(row) != len(rows[0]):
                raise ValueError(
                    f"Expected {len(rows[0])} fields, got {len(row)} at data row {len(rows)}"
                )
            rows.append(row)
            if len(rows) - 1 == nrows:
                break

    if not rows:
        raise pd.errors.EmptyDataError("No columns to parse from file")
    # Keep pandas' naming of missing and duplicate headers without reopening the
    # source or interpreting any of the validated text fields a second time.
    header = StringIO()
    csv.writer(header, quoting=csv.QUOTE_ALL).writerow(rows.pop(0))
    header.seek(0)
    return pd.DataFrame.from_records(rows, columns=pd.read_csv(header, nrows=0).columns)


class CSVUtilitiesRouter:
    def router(self, cfg):
        """Normalize a configured local CSV path into the configured results directory.

        The input path may use the legacy txt_file key. Omit nrows for all data
        records and encoding for the UTF-8 then Latin-1 fallback.
        """
        options = cfg["csv_utilities"]
        input_file = options.get("input_file") or options.get("txt_file")
        if not input_file:
            raise ValueError("csv_utilities requires input_file (or txt_file)")
        source = Path(input_file)
        analysis = cfg["Analysis"]
        if not source.is_absolute():
            source = Path(analysis.get("analysis_root_folder", ".")) / source
        delimiter = options.get("delimiter", ",")
        encoding = options.get("encoding", "utf-8")
        nrows = options.get("nrows", sys.maxsize)
        try:
            frame = _read_csv(source, encoding, delimiter, nrows)
        except UnicodeDecodeError:
            if options.get("encoding"):
                raise
            # Issue #91 implementation plan (2026-07-06): UTF-8 then Latin-1.
            encoding = "latin-1"
            frame = _read_csv(source, encoding, delimiter, nrows)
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
