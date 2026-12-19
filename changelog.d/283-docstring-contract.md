### Calculations: docstring contract for units and references

- `tests/unit/test_calculation_docstring_contract.py` walks the public functions of
  `assetutilities.calculations` and `assetutilities.constants` and fails when a docstring
  gives no unit for a numeric argument or the return value, or no reference line (#283).
  The 84 functions that fail today are listed in
  `tests/unit/calculation_docstring_contract_allowlist.txt`; the list only shrinks.
