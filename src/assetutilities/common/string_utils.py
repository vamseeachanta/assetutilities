# ABOUTME: String parsing and manipulation utilities.
# ABOUTME: Extracted from common/data.py FromString class.
from __future__ import annotations

from collections.abc import Mapping
from numbers import Integral
from typing import Any, Optional

from assetutilities.calculations._checks import require_finite, require_in_range


class FromString:
    def using_regex(self, ref_text: str, string: str) -> Optional[str]:
        import re

        result = re.findall(ref_text, string, re.IGNORECASE)
        if len(result) > 0:
            return result[0]
        return None

    def convert_fraction_to_float(self, frac_str: str) -> float:
        try:
            return float(frac_str)
        except ValueError:
            num, denom = frac_str.split("/")
            leading, _, numerator = num.strip().rpartition(" ")
            leading = leading.strip()
            whole = float(leading) if leading else 0.0
            frac = float(numerator) / float(denom)
            # Test the text, not the value: "-0 1/2" is -0.5 but -0.0 < 0 is False.
            return whole - frac if leading.startswith("-") else whole + frac

    def remove_strings(self, text: Optional[str], string_array: list[str]) -> Optional[str]:
        for string_index in range(0, len(string_array)):
            string_to_be_removed = string_array[string_index]
            if text is not None:
                text = self.remove_string(text, string_to_be_removed)
        return text

    def remove_string(self, text: str, string_to_be_removed: str) -> str:
        new_string = text.replace(string_to_be_removed, "")
        return new_string

    def get_value_by_delimiter(self, cfg: dict[str, Any]) -> Any:
        """Read a one-based Python or NumPy integer column from delimited text.

        Supply a mapping with text, delimiter, column and data_type. A
        space splits on whitespace. Other nonempty delimiters split literally.
        The column must be between 1 and the field count, inclusive.
        Use float for finite ASCII decimal or scientific notation and
        str or string for unconverted text.
        """
        if not isinstance(cfg, Mapping) or not isinstance(cfg.get("text"), str):
            raise ValueError("text must be a string")
        delimiter = cfg.get("delimiter")
        if not isinstance(delimiter, str) or not delimiter:
            raise ValueError("delimiter must be a nonempty string")
        data_type = cfg.get("data_type")
        if not isinstance(data_type, str) or data_type not in (
            "float",
            "str",
            "string",
        ):
            raise ValueError("data_type must be float, str or string")
        fields = cfg["text"].split(None if delimiter == " " else delimiter)
        column = cfg.get("column")
        require_in_range("column", column, 1, len(fields))
        if not isinstance(column, Integral):
            raise ValueError(f"column must be an integer from 1 to {len(fields)}")
        result = fields[int(column) - 1]
        if data_type == "float":
            # float preserves small decimals but also accepts Python digit
            # separators and Unicode digits that are outside the file syntax.
            if not result.isascii() or "_" in result:
                raise ValueError("field must contain an ASCII decimal number")
            try:
                value = float(result)
            except ValueError as exc:
                raise ValueError("field must contain a number") from exc
            return require_finite("field", value)
        return result

    def remove_next_line_values(self, text: str) -> str:
        return text.replace("\n", "")
