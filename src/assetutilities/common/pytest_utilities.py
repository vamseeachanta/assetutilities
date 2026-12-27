"""Comparison helpers for tests.

pytest is imported only when a helper that needs it is called, so this module
imports in a normal install without the ``test`` extra (#254).
"""

from collections.abc import Mapping

import deepdiff


def _pytest():
    try:
        import pytest
    except ImportError as exc:
        raise ImportError(
            "assetutilities.common.pytest_utilities needs pytest for this helper; "
            "install assetutilities[test]"
        ) from exc
    return pytest


def pytest_deepdiff_nested_dict(
    obtained_result, expected_result, ignore_order=True, significant_digits=6
):
    # https://github.com/pytest-dev/pytest/issues/3164
    # Working only if used directly in a test function but not outside
    # Options must be keywords: deepdiff 8 added _original_type as the third
    # positional parameter, so positional options bind to the wrong names.
    assert not deepdiff.DeepDiff(
        obtained_result,
        expected_result,
        ignore_order=ignore_order,
        report_repetition=True,
        significant_digits=significant_digits,
    )


def pytest_approx_float_dict(expected, rel=None, abs=None, nan_ok=False):
    if isinstance(expected, Mapping):
        return ApproxNestedMapping(expected, rel, abs, nan_ok)
    return _pytest().approx(expected, rel=rel, abs=abs, nan_ok=nan_ok)


class ApproxNestedMapping(dict):
    """Use dictionary equality for keys and pytest tolerances for leaf values."""

    def __init__(self, expected, rel=None, abs=None, nan_ok=False):
        super().__init__(
            (key, pytest_approx_float_dict(value, rel, abs, nan_ok))
            for key, value in expected.items()
        )
