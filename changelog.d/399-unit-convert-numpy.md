### unit_convert MCP tool: NumPy scalars accepted

- The `unit_convert` MCP tool accepts any finite real number for `value`, NumPy integer and
  float scalars included: `np.int64(5)` and `np.float32(5.0)` psi now convert to
  0.0344738 MPa instead of being refused as "not a finite number" (#399). Booleans,
  strings and other non-real values are still refused, and the message now names the type.
