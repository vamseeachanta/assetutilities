"""Comparison helpers for tests.

pytest is imported only when a helper that needs it is called, so this module
imports in a normal install without the ``test`` extra (#254).
"""

from collections.abc import Mapping, Sequence
from numbers import Number

import deepdiff
import numpy as np

from assetutilities.calculations._checks import require_finite, require_non_negative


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
    """Return an object that equals a result matching ``expected`` within tolerance.

    ``expected`` may nest mappings, lists, tuples and NumPy arrays to any depth.
    A result matches only when it has the same structure: a mapping with the
    same keys, a sequence of the same length, or an array of the same shape.
    Tolerances apply to finite real leaves, including NumPy integers. NaN
    matches NaN only with ``nan_ok=True``. Masked entries never match.
    Booleans match only Booleans. Other data such as text and ``None`` use
    exact equality and cannot stand in for numbers.

    ``rel`` and ``abs`` are ``None`` or finite numbers of zero or more.
    ``nan_ok`` is ``True`` or ``False``. Anything else raises ``ValueError``.
    """
    if rel is not None:
        require_non_negative("rel", rel)
    if abs is not None:
        require_non_negative("abs", abs)
    if not isinstance(nan_ok, bool):
        raise ValueError(f"nan_ok must be True or False, got {nan_ok!r}")
    return _approx(expected, rel, abs, nan_ok)


def _approx(expected, rel, abs, nan_ok):
    if isinstance(expected, Mapping):
        return ApproxNestedMapping(expected, rel, abs, nan_ok)
    if isinstance(expected, np.ndarray):
        return _ApproxArray(expected, rel, abs, nan_ok)
    if _is_sequence(expected):
        return _ApproxSequence(expected, rel, abs, nan_ok)
    return _ApproxLeaf(expected, rel, abs, nan_ok)


def _is_sequence(value):
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


def _is_container(value):
    return isinstance(value, (Mapping, np.ndarray)) or _is_sequence(value)


def _is_bool(value):
    return isinstance(value, (bool, np.bool_))


class _ApproxBase:
    # Make NumPy defer to our __eq__ instead of comparing element by element.
    __array_ufunc__ = None
    __array_priority__ = 100
    __hash__ = None

    def __ne__(self, actual):
        return not self == actual


class _ApproxLeaf(_ApproxBase):
    """Apply numeric tolerances only to real scalar pairs, never to Booleans."""

    def __init__(self, expected, rel, abs, nan_ok):
        # Do tolerance arithmetic with Python integers to avoid NumPy wraparound.
        # In particular, never unbox a duration as its integer tick count.
        if isinstance(expected, np.generic) and expected.dtype.kind in "iuf":
            expected = expected.item()
        self.expected = expected
        self._approx = _pytest().approx(expected, rel=rel, abs=abs, nan_ok=nan_ok)

    def __eq__(self, actual):
        if _is_container(actual):
            return False
        if _is_bool(actual) != _is_bool(self.expected):
            return False
        if _is_bool(self.expected):
            return bool(actual == self.expected)
        if isinstance(self.expected, Number) or isinstance(actual, Number):
            for value in (self.expected, actual):
                if isinstance(value, (float, np.floating)) and np.isnan(value):
                    continue  # pytest.approx applies nan_ok
                try:
                    require_finite("leaf", value)
                except ValueError:
                    return False
            if isinstance(actual, np.generic):
                actual = actual.item()
        return bool(actual == self._approx)

    def __repr__(self):
        return repr(self._approx)


class _ApproxSequence(_ApproxBase):
    """A list or tuple: same length, then compare element by element."""

    def __init__(self, expected, rel, abs, nan_ok):
        self.expected = [_approx(item, rel, abs, nan_ok) for item in expected]

    def __eq__(self, actual):
        if isinstance(actual, np.ndarray):
            if actual.ndim == 0:
                return False
        elif not _is_sequence(actual):
            return False
        if len(actual) != len(self.expected):
            return False
        return all(expected == item for expected, item in zip(self.expected, actual))

    def __repr__(self):
        return repr(self.expected)


class _ApproxArray(_ApproxBase):
    """Match an array or non-text sequence of the same shape, preserving leaf types."""

    def __init__(self, expected, rel, abs, nan_ok):
        self.expected = expected
        self.options = dict(rel=rel, abs=abs, nan_ok=nan_ok)

    def __eq__(self, actual):
        if np.ma.is_masked(self.expected) or np.ma.is_masked(actual):
            return False
        if isinstance(actual, np.ndarray):
            if actual.shape != self.expected.shape:
                return False
            if actual.ndim == 0:
                return _ApproxLeaf(self.expected[()], **self.options) == actual[()]
        elif isinstance(actual, Mapping) or not _is_sequence(actual) or self.expected.ndim == 0:
            return False
        elif len(actual) == 0:
            # An empty list has shape (0,), with no evidence of trailing axes.
            return self.expected.shape == (0,)
        elif len(actual) != len(self.expected):
            return False

        # Compare the original items lazily. np.asarray([True, 0.0]) would
        # erase the Boolean before the scalar comparison can check it.
        return all(
            _approx(expected, **self.options) == item
            for expected, item in zip(self.expected, actual)
        )

    def __repr__(self):
        return repr(_pytest().approx(self.expected, **self.options))


class ApproxNestedMapping(dict):
    """Use dictionary equality for keys and the nested comparison for values."""

    __array_ufunc__ = None  # A NumPy result cannot match a mapping element by element.

    def __init__(self, expected, rel=None, abs=None, nan_ok=False):
        super().__init__(
            (key, _approx(value, rel, abs, nan_ok)) for key, value in expected.items()
        )
