- The CI test selector now picks up every top-level file pytest collects
  (`tests/test_*.py` and `tests/*_test.py`, including `test_.py` and
  `_test.py`). A full-scope run used to skip `tests/*_test.py` (#382).
