### Follow-up to #426 (after-merge read): file arguments must be paths

- `DefaultInputFile`, `default_yaml` in a custom file and the update input file must be text paths or `os.PathLike`. Any other value, such as `True`, a NumPy integer, NaN, a duration, a date, a masked entry or bytes, raises a `ValueError` naming the field. Before this change `open(True)` treated the value as descriptor 1 and closed the host's standard output, and `0` read standard input.
