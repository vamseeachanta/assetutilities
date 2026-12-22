### Release 0.2.2: consumer pins resolve again

- Version 0.2.2 in `pyproject.toml`, both `__version__` strings, the `__main__` docstring and the
  root entry of `uv.lock`. It is the first release without the yanked `wkhtmltopdf` dependency
  (#278); consumers pinned to `v0.2.1` could no longer resolve their locks. 0.3.0 stays reserved
  for the removal of `constants/_legacy_steel_grades.py` (its `REMOVAL_VERSION`).
- `tests/hygiene/test_release_metadata.py` checks that the version agrees in all five places and
  that `wkhtmltopdf` is not declared or locked.
