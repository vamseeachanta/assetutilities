# ABOUTME: Tests for the counts and the configuration file of DataValidator.
# ABOUTME: Blank cells are missing data and must not count as wrong types too.

import numpy as np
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


@pytest.mark.parametrize(
    "count,score,valid,label",
    [
        (1499, 100, True, "14.99%"),
        (1500, 100, True, "15.0%"),
        (1501, 80, True, "15.01%"),
        (2999, 80, True, "29.99%"),
        (3000, 80, True, "30.0%"),
        (3001, 60, False, "30.01%"),
    ],
)
def test_missing_fraction_before_formatting(count, score, valid, label):
    # One blank in 10,000 rows is 0.01 percentage point.
    frame = pd.DataFrame({"a": [None] * count + [1] * (10000 - count)})
    validator = DataValidator()
    result = validator.validate_dataframe(frame)
    assert result["valid"] is valid
    assert result["quality_score"] == score
    assert result["missing_data"] == {"a": count / 10000}
    assert label in validator.generate_report(result)


def test_missing_mean_uses_cell_counts_and_report_sorts_by_raw_fraction(tmp_path):
    validator = DataValidator()
    frame = pd.DataFrame(
        {
            "low": [None] * 2999 + [1] * 7001,
            "high": [None] * 3001 + [1] * 6999,
        }
    )
    result = validator.validate_dataframe(frame)
    assert result["valid"]  # 6000 of 20000 cells, exactly 30%
    report = validator.generate_report(result)
    assert report.index("high") < report.index("low")
    target = tmp_path / "validation.html"
    validator.generate_interactive_report(result, target)
    html = target.read_text(encoding="utf-8")
    assert "30.01%" in html and "29.99%" in html


def test_missing_mean_at_exact_limit_with_different_columns():
    # Binary (0.1 + 0.2) / 2 is just above 0.15. Three blanks in 20 are not.
    frame = pd.DataFrame({"a": [None] + [1] * 9, "b": [None] * 2 + [1] * 8})
    assert DataValidator().validate_dataframe(frame)["quality_score"] == 100


@pytest.mark.parametrize("field", ["depth", "value"])
def test_duplicate_headers_fail_before_per_column_checks(field):
    df = pd.DataFrame([[None, v] for v in [None, 2, 3, 4]], columns=[field, field])
    result = DataValidator().validate_dataframe(df)
    assert result["valid"] is False
    assert "duplicate" in result["issues"][0].lower()


@pytest.mark.parametrize("values", [["bad", "?"], [True, False], [float("inf"), "-inf"]])
def test_required_numeric_field_needs_a_finite_measurement(values):
    df = pd.DataFrame({"value": values})
    result = DataValidator().validate_dataframe(df, required_fields=["value"])
    assert result["valid"] is False
    assert result["type_issues"] == ["value: 2 non-numeric values"]


def test_mixed_numeric_field_counts_boolean_but_accepts_numeric_text():
    df = pd.DataFrame({"value": [False, "1.25", "bad"]})
    result = DataValidator().validate_dataframe(df, required_fields=["value"])
    assert result["valid"] is True
    assert result["type_issues"] == ["value: 2 non-numeric values"]


def test_unique_constraint_fails_even_with_high_score():
    df = pd.DataFrame({"id": [1, 1]})
    result = DataValidator().validate_dataframe(df, unique_field="id")
    assert result["quality_score"] == 98
    assert result["valid"] is False


def test_scalar_numeric_field_checks_the_whole_name(tmp_path):
    path = tmp_path / "rules.yml"
    path.write_text("validation:\n  numeric_fields: depth\n")
    result = DataValidator(path).validate_dataframe(pd.DataFrame({"depth": ["bad"]}))
    assert result["type_issues"] == ["depth: 1 non-numeric values"]


@pytest.mark.parametrize("fields", ["null", "[depth, 1]", "{depth: true}"])
def test_invalid_numeric_configuration_fails_validation(tmp_path, fields):
    path = tmp_path / "rules.yml"
    path.write_text(f"validation:\n  numeric_fields: {fields}\n")
    result = DataValidator(path).validate_dataframe(pd.DataFrame({"depth": ["bad"]}))
    assert result["valid"] is False
    assert "numeric_fields" in result["issues"][0]


@pytest.mark.parametrize(
    "values",
    [
        pd.to_datetime(["2026-01-01", "2026-01-02"]),
        pd.to_timedelta([1, 2], unit="ns"),
        [1 + 2j, 3 + 0j],
        pd.Series([np.ma.masked, np.bool_(False)], dtype=object),
    ],
)
def test_non_measurements_cannot_satisfy_required_depth(values):
    validator = DataValidator()
    validator.config = {"validation": {"numeric_fields": "depth"}}
    result = validator.validate_dataframe(
        pd.DataFrame({"depth": values}), required_fields=["depth"]
    )
    assert result["valid"] is False
    assert result["type_issues"] == ["depth: 2 non-numeric values"]
    assert result["quality_score"] == 95


def test_categorical_numeric_text_and_missing_categories_are_scored():
    validator = DataValidator()
    for values, valid, score in [
        (["42", "42"], True, 100),
        ([None, np.nan], False, 60),
        ([np.int32(42), np.int32(42)], True, 100),
    ]:
        df = pd.DataFrame({"value": pd.Series(values, dtype="category")})
        result = validator.validate_dataframe(df, required_fields=["value"])
        assert result["valid"] is valid
        assert result["quality_score"] == score
        assert "type_issues" not in result


def test_mixed_objects_count_invalid_measurements_separately_from_blanks():
    values = [np.int32(42), "1.25", np.timedelta64(1, "ns"), 2j, "bad", None]
    df = pd.DataFrame({"value": pd.Series(values, dtype=object)})
    result = DataValidator().validate_dataframe(df, required_fields=["value"])
    assert result["type_issues"] == ["value: 3 non-numeric values"]
    assert result["missing_data"] == {"value": 1 / 6}
    assert result["valid"] is True
