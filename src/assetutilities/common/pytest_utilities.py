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
        significant_digits=significant_digits,
    )


def pytest_approx_float_dict(expected, rel=None, abs=None, nan_ok=False):
    # https://stackoverflow.com/questions/56046524/check-if-python-dictionaries-are-equal-allowing-small-difference-for-floats
    pytest = _pytest()
    if isinstance(expected, Mapping):
        return _approx_nested_mapping_class()(expected, rel, abs, nan_ok)
    return pytest.approx(expected, rel, abs, nan_ok)


_APPROX_NESTED_MAPPING = None


def _approx_nested_mapping_class():
    """ApproxNestedMapping, built on pytest's ApproxMapping at first use."""
    global _APPROX_NESTED_MAPPING
    if _APPROX_NESTED_MAPPING is None:
        _pytest()
        from _pytest.python_api import ApproxMapping

        class ApproxNestedMapping(ApproxMapping):
            def _yield_comparisons(self, actual):
                for k in self.expected.keys():
                    if isinstance(actual[k], type(self.expected)):
                        gen = ApproxNestedMapping(
                            self.expected[k], rel=self.rel, abs=self.abs, nan_ok=self.nan_ok
                        )._yield_comparisons(actual[k])
                        yield from gen
                    else:
                        yield actual[k], self.expected[k]

            def _check_type(self):
                for _key, value in self.expected.items():
                    if not isinstance(value, type(self.expected)):
                        super()._check_type()

        _APPROX_NESTED_MAPPING = ApproxNestedMapping
    return _APPROX_NESTED_MAPPING


def __getattr__(name):
    if name == "ApproxNestedMapping":
        return _approx_nested_mapping_class()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
