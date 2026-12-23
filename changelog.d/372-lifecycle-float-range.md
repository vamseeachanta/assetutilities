- `net_present_value`, `levelized_cost` and `annual_equivalent_cost` raise a
  `ValueError` naming `discount_rate` when a discount factor or the result
  leaves the float range (a rate near -1 over many years, or a very large rate),
  instead of `ZeroDivisionError`, `OverflowError` or an infinite total (#372).
