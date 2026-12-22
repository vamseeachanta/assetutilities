- Casing yield strength (direct, from a grade object or in `collapse_factors`)
  and the derating temperature refuse booleans and strings with a `ValueError`;
  `True` was read as 1 psi or 1 °F (#373).
