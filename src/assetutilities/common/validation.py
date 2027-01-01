"""
Data Validator Template

Reusable data validation class with quality scoring and interactive reporting.
Based on digitalmodel pattern (commit 47b64945).

Usage:
    validator = DataValidator(config_path="config/validation.yaml")
    results = validator.validate_dataframe(df, required_fields=["id"])
    validator.generate_interactive_report(results, Path("report.html"))
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import yaml
from plotly.subplots import make_subplots
from loguru import logger

from assetutilities.calculations._checks import require_finite


def _missing_label(fraction: float) -> str:
    """Increase precision only where one decimal would hide a threshold crossing."""
    label = f"{fraction:.1%}"
    for limit in (0.15, 0.30):
        if fraction != limit and label == f"{limit:.1%}":
            for digits in range(2, 18):
                label = f"{fraction:.{digits}%}"
                if label != f"{limit:.{digits}%}":
                    break
    return label


class DataValidator:
    """Validates data with quality scoring and interactive reporting."""

    def __init__(self, config_path: Optional[Path] = None):
        """
        Initialize data validator.

        Args:
            config_path: Optional path to YAML configuration file
        """
        self.config = self._load_config(config_path) if config_path else {}

    def _load_config(self, config_path: Path) -> Dict[str, Any]:
        """
        Load validation configuration from YAML.

        Args:
            config_path: Path to YAML config file

        Returns:
            Configuration dictionary
        """
        try:
            with open(config_path, "r") as f:
                config = yaml.safe_load(f) or {}
            logger.info(f"Loaded validation config from {config_path}")
            return config
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            return {}

    def validate_dataframe(
        self,
        df: pd.DataFrame,
        required_fields: Optional[List[str]] = None,
        unique_field: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validate a DataFrame and return quality metrics.

        Args:
            df: DataFrame to validate
            required_fields: List of required field names
            unique_field: Field that should be unique (e.g., 'id')

        Returns:
            Dictionary with validation results:
            {
                'valid': bool,
                'total_rows': int,
                'total_columns': int,
                'issues': List[str],
                'quality_score': float,
                'missing_data': Dict[str, float],
                'type_issues': List[str]
            }
        """
        results = {
            "valid": True,
            "total_rows": len(df),
            "total_columns": len(df.columns),
            "issues": [],
            "quality_score": 100.0,
        }

        # Check for empty DataFrame
        if df.empty:
            results["valid"] = False
            results["issues"].append("DataFrame is empty")
            results["quality_score"] = 0.0
            return results

        if not df.columns.is_unique:
            results["valid"] = False
            results["issues"].append("Duplicate column names")
            results["quality_score"] = 0.0
            return results

        # Check required fields
        if required_fields:
            missing_fields = set(required_fields) - set(df.columns)
            if missing_fields:
                results["valid"] = False
                results["issues"].append(f"Missing required fields: {missing_fields}")
                results["quality_score"] -= 20

        # Check for missing data
        counts = self._missing_counts(df)
        if counts:
            results["missing_data"] = {col: n / len(df) for col, n in counts.items()}
            # The mean covers columns with blanks. Compare integer counts
            # so e.g. (0.1 + 0.2) / 2 stays exactly on the 15% boundary.
            missing = sum(counts.values())
            cells = len(df) * len(counts)
            results["average_missing"] = missing / cells
            if 100 * missing > 30 * cells:
                results["issues"].append("High missing data")
                results["quality_score"] -= 40
                results["valid"] = False
            elif 100 * missing > 15 * cells:
                results["issues"].append("Moderate missing data")
                results["quality_score"] -= 20

        # Check for duplicates
        if unique_field and unique_field in df.columns:
            duplicates = df[unique_field].duplicated().sum()
            if duplicates > 0:
                results["valid"] = False
                results["issues"].append(
                    f"{duplicates} duplicate {unique_field} values"
                )
                results["quality_score"] -= min(20, duplicates * 2)

        # Check data types
        numeric_fields = self.config.get("validation", {}).get(
            "numeric_fields", ["year", "count", "amount", "value", "quantity"]
        )
        if isinstance(numeric_fields, str):
            numeric_fields = [numeric_fields]
        if not isinstance(numeric_fields, list) or not all(
            isinstance(name, str) and name.strip() for name in numeric_fields
        ):
            results["valid"] = False
            results["issues"].append("numeric_fields must be a name or list of names")
            results["quality_score"] = 0.0
            return results

        type_issues, unusable = self._check_data_types(df, numeric_fields)
        if unusable.intersection(required_fields or []):
            results["valid"] = False
        if type_issues:
            results["type_issues"] = type_issues
            results["issues"].extend(type_issues)
            results["quality_score"] -= min(15, len(type_issues) * 5)

        # Ensure quality score doesn't go below 0
        results["quality_score"] = max(0.0, results["quality_score"])

        # Overall validation status
        if results["quality_score"] < 60:
            results["valid"] = False

        return results

    def _check_missing_data(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        Calculate percentage of missing data per column.

        Args:
            df: DataFrame to check

        Returns:
            Dictionary mapping column names to missing data percentage
        """
        return {col: n / len(df) for col, n in self._missing_counts(df).items()}

    @staticmethod
    def _missing_counts(df: pd.DataFrame) -> Dict[str, int]:
        return {col: int(n) for col, n in df.isna().sum().items() if n > 0}

    @staticmethod
    def _check_data_types(
        df: pd.DataFrame, numeric_fields: List[str]
    ) -> tuple[List[str], set[str]]:
        """Check named numeric columns for finite reals or numeric text.

        Blanks are scored separately. Only strings may be parsed as numbers,
        since pandas also converts dates and durations to integer time units.
        """
        issues = []
        unusable = set()
        for field in numeric_fields:
            if field in df.columns:
                values = df[field].dropna()
                if values.dtype.kind in "iuf":
                    non_numeric = int((~np.isfinite(values)).sum())
                else:
                    # Inspect original scalars, including categorical values.
                    # Mapping directly on categories can yield a categorical mask.
                    non_numeric = 0
                    for value in values:
                        if isinstance(value, str):
                            value = pd.to_numeric(value, errors="coerce")
                        try:
                            require_finite(field, value)
                        except (ValueError, OverflowError):
                            non_numeric += 1
                if non_numeric == len(values):
                    unusable.add(field)
                if non_numeric > 0:
                    issues.append(f"{field}: {non_numeric} non-numeric values")

        return issues, unusable

    def generate_report(self, validation_results: Dict[str, Any]) -> str:
        """
        Generate human-readable validation report.

        Args:
            validation_results: Results from validate_dataframe()

        Returns:
            Formatted report string
        """
        report = []
        report.append("=" * 60)
        report.append("DATA VALIDATION REPORT")
        report.append("=" * 60)

        report.append(
            f"\nOverall Status: {'✓ PASS' if validation_results['valid'] else '✗ FAIL'}"
        )
        report.append(f"Quality Score: {validation_results['quality_score']:.1f}/100.0")

        report.append("\nDataset Size:")
        report.append(f"  - Rows: {validation_results['total_rows']}")
        report.append(f"  - Columns: {validation_results['total_columns']}")

        if validation_results.get("missing_data"):
            report.append("\nMissing Data:")
            if "average_missing" in validation_results:
                average = _missing_label(validation_results["average_missing"])
                report.append(f"  Mean across columns with blanks: {average}")
            for col, pct in sorted(
                validation_results["missing_data"].items(),
                key=lambda x: x[1],
                reverse=True,
            ):
                report.append(f"  - {col}: {_missing_label(pct)}")

        if validation_results["issues"]:
            report.append(f"\nIssues Found ({len(validation_results['issues'])}):")
            for i, issue in enumerate(validation_results["issues"], 1):
                report.append(f"  {i}. {issue}")

        report.append("\n" + "=" * 60)

        return "\n".join(report)

    def generate_interactive_report(
        self, validation_results: Dict[str, Any], output_path: Path
    ) -> None:
        """
        Generate interactive HTML validation report with Plotly visualizations.

        Args:
            validation_results: Results from validate_dataframe()
            output_path: Path to save HTML report
        """
        # Create subplots
        fig = make_subplots(
            rows=2,
            cols=2,
            subplot_titles=(
                "Quality Score",
                "Missing Data by Column",
                "Data Type Issues",
                "Validation Summary",
            ),
            specs=[
                [{"type": "indicator"}, {"type": "bar"}],
                [{"type": "bar"}, {"type": "table"}],
            ],
        )

        # 1. Quality Score Gauge
        fig.add_trace(
            go.Indicator(
                mode="gauge+number+delta",
                value=validation_results["quality_score"],
                delta={"reference": 80},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {
                        "color": self._get_quality_color(
                            validation_results["quality_score"]
                        )
                    },
                    "steps": [
                        {"range": [0, 60], "color": "lightgray"},
                        {"range": [60, 80], "color": "gray"},
                        {"range": [80, 100], "color": "lightgreen"},
                    ],
                    "threshold": {
                        "line": {"color": "red", "width": 4},
                        "thickness": 0.75,
                        "value": 80,
                    },
                },
                title={"text": "Quality Score"},
            ),
            row=1,
            col=1,
        )

        # 2. Missing Data Bar Chart
        if validation_results.get("missing_data"):
            missing_data = validation_results["missing_data"]
            fig.add_trace(
                go.Bar(
                    x=list(missing_data.keys()),
                    y=[v * 100 for v in missing_data.values()],
                    name="Missing %",
                    marker_color="indianred",
                    customdata=[_missing_label(v) for v in missing_data.values()],
                    hovertemplate="%{x}<br>Missing: %{customdata}<extra></extra>",
                ),
                row=1,
                col=2,
            )

        # 3. Data Type Issues
        if validation_results.get("type_issues"):
            type_issues = validation_results["type_issues"]
            issue_counts = {}
            for issue in type_issues:
                # The count follows the last colon; a column name may hold one too.
                field, _, count_text = issue.rpartition(":")
                count = int(count_text.split()[0])
                issue_counts[field] = count

            fig.add_trace(
                go.Bar(
                    x=list(issue_counts.keys()),
                    y=list(issue_counts.values()),
                    name="Type Issues",
                    marker_color="orange",
                    hovertemplate="%{x}<br>Issues: %{y}<extra></extra>",
                ),
                row=2,
                col=1,
            )

        # 4. Summary Table
        summary_data = {
            "Metric": [
                "Total Rows",
                "Total Columns",
                "Quality Score",
                "Issues Found",
                "Status",
            ],
            "Value": [
                str(validation_results["total_rows"]),
                str(validation_results["total_columns"]),
                f"{validation_results['quality_score']:.1f}/100",
                str(len(validation_results["issues"])),
                "✓ PASS" if validation_results["valid"] else "✗ FAIL",
            ],
        }

        if "average_missing" in validation_results:
            summary_data["Metric"].append("Mean missing in columns with blanks")
            summary_data["Value"].append(_missing_label(validation_results["average_missing"]))

        fig.add_trace(
            go.Table(
                header=dict(
                    values=list(summary_data.keys()),
                    fill_color="paleturquoise",
                    align="left",
                    font=dict(size=12, color="black"),
                ),
                cells=dict(
                    values=list(summary_data.values()),
                    fill_color="lavender",
                    align="left",
                    font=dict(size=11),
                ),
            ),
            row=2,
            col=2,
        )

        # Update layout
        fig.update_layout(
            title_text="Data Validation Report",
            height=800,
            showlegend=False,
            template="plotly_white",
        )

        # Update axes
        fig.update_xaxes(title_text="Column", row=1, col=2)
        fig.update_yaxes(title_text="Missing %", row=1, col=2)
        fig.update_xaxes(title_text="Field", row=2, col=1)
        fig.update_yaxes(title_text="Issue Count", row=2, col=1)

        # Save as HTML
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.write_html(output_path, include_plotlyjs=True)
        logger.info(f"Interactive validation report saved to {output_path}")

    def _get_quality_color(self, score: float) -> str:
        """
        Get color for quality score gauge.

        Args:
            score: Quality score (0-100)

        Returns:
            Color name for gauge
        """
        if score >= 80:
            return "green"
        elif score >= 60:
            return "yellow"
        else:
            return "red"
