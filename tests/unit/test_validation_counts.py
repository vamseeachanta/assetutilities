# ABOUTME: Tests for the counts and the configuration file of DataValidator.
# ABOUTME: Blank cells are missing data and must not count as wrong types too.

import pandas as pd
import pytest
from assetutilities.common.validation import DataValidator


def test_blank_cells_are_not_counted_as_text():
    frame = pd.DataFrame({"year": [2020, None, "unknown", 2022], "name": list("abcd")})
    result = DataValidator().validate_dataframe(frame)
    assert result["type_issues"] == ["year: 1 non-numeric values"]
    assert result["missing_data"] == {"year": 0.25}


def test_a_numeric_column_with_blanks_has_no_type_issue():
    frame = pd.DataFrame({"year": [2020, None], "name": ["a", "b"]})
    assert "type_issues" not in DataValidator().validate_dataframe(frame)


@pytest.mark.parametrize("text", ["", "# only a comment\n"])
def test_an_empty_configuration_file_gives_the_defaults(tmp_path, text):
    (tmp_path / "rules.yml").write_text(text)
    validator = DataValidator(tmp_path / "rules.yml")
    frame = pd.DataFrame({"year": ["x"]})
    issues = validator.validate_dataframe(frame)["type_issues"]
    assert issues == ["year: 1 non-numeric values"]


def test_an_unreadable_configuration_is_reported(tmp_path, caplog):
    assert DataValidator(tmp_path / "absent.yml").config == {}
    assert "Failed to load config" in caplog.text


def test_interactive_report_accepts_a_column_name_with_a_colon(tmp_path):
    (tmp_path / "rules.yml").write_text(
        "validation:\n  numeric_fields: ['depth: m']\n", encoding="utf-8"
    )
    validator = DataValidator(tmp_path / "rules.yml")
    frame = pd.DataFrame({"depth: m": ["x", "y", 3], "other": [None, 1, 2]})
    results = validator.validate_dataframe(frame)
    assert results["type_issues"] == ["depth: m: 2 non-numeric values"]
    target = tmp_path / "report.html"
    validator.generate_interactive_report(results, target)
    assert "depth: m" in target.read_text(encoding="utf-8")
