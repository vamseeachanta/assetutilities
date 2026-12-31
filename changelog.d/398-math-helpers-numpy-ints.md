### Math helpers: NumPy fixed-width integers no longer wrap

- `math_helpers` computes with the floats returned by its input checks, so NumPy `int8`,
  `uint16` and `int32` inputs give the closed-form result instead of a wrapped one: for
  example `pipe_moment_of_inertia(int32(273), int32(13))` returns 8.99513e7 mm4, not
  -1.20877e8 (#398). Endpoint lookups of the interpolators now return a Python `float`.
