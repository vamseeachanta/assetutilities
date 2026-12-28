"""Comparison helpers for tests.

pytest is imported only when a helper that needs it is called, so this module
imports in a normal install without the ``test`` extra (#254).
"""

from collections.abc import Mapping, Sequence

import deepdiff
import numpy as np

from assetutilities.calculations._checks import require_non_negative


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
    Tolerances apply to the scalar leaves through ``pytest.approx``; a Boolean
    leaf matches only a Boolean, and a number only a non-Boolean.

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
    """A scalar leaf: refuse containers, then use pytest's tolerance."""

    def __init__(self, expected, rel, abs, nan_ok):
        self.expected = expected
        self._approx = _pytest().approx(expected, rel=rel, abs=abs, nan_ok=nan_ok)

    def __eq__(self, actual):
        if _is_container(actual):
            return False
        if _is_bool(actual) != _is_bool(self.expected):
            return False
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
        return all(item == expected for item, expected in zip(actual, self.expected))

    def __repr__(self):
        return repr(self.expected)


class _ApproxArray(_ApproxBase):
    """A NumPy array: same shape, then pytest's element-wise tolerance."""

    def __init__(self, expected, rel, abs, nan_ok):
        self.expected = expected
        self._approx = _pytest().approx(expected, rel=rel, abs=abs, nan_ok=nan_ok)

    def __eq__(self, actual):
        if isinstance(actual, Mapping) or not (
            isinstance(actual, np.ndarray) or _is_sequence(actual)
        ):
            return False
        try:
            shape = np.shape(actual)
        except ValueError:  # ragged nesting has no shape
            return False
        if shape != self.expected.shape:
            return False
        return bool(np.asarray(actual) == self._approx)

    def __repr__(self):
        return repr(self._approx)


class ApproxNestedMapping(dict):
    """Use dictionary equality for keys and the nested comparison for values."""

    def __init__(self, expected, rel=None, abs=None, nan_ok=False):
        super().__init__(
            (key, _approx(value, rel, abs, nan_ok)) for key, value in expected.items()
        )
