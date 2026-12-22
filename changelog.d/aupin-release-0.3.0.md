### Release 0.3.0: consumer pins resolve again

- Version 0.3.0 in `pyproject.toml`, both `__version__` strings, the `__main__` docstring and the
  root entry of `uv.lock`. It is the first release without the yanked `wkhtmltopdf` dependency
  (#278); consumers pinned to `v0.2.1` could no longer resolve their locks.
- `tests/hygiene/test_release_metadata.py` checks that the version agrees in all five places and
  that `wkhtmltopdf` is not declared or locked.
