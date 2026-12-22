- `lifecycle_cost` refuses a boolean, None or string discount rate or NPV with
  a `ValueError` naming it; `True` was read as a 100 % rate (#371).
