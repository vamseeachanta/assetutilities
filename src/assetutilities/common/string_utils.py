# ABOUTME: String parsing and manipulation utilities.
# ABOUTME: Extracted from common/data.py FromString class.
from __future__ import annotations

from numbers import Integral
from typing import Any, Optional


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

        delimiter = cfg["delimiter"]
        fields = cfg["text"].split(None if delimiter == " " else delimiter)
        column = cfg["column"]
        if (
            isinstance(column, bool)
            or not isinstance(column, Integral)
            or not 1 <= column <= len(fields)
        ):
            raise ValueError(f"column must be an integer from 1 to {len(fields)}")
        result = fields[int(column) - 1]
        return float(result) if cfg["data_type"] == "float" else result

    def remove_next_line_values(self, text: str) -> str:
        return text.replace("\n", "")
