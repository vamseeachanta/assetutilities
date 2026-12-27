### Engineering input and output corrections

- YAML overrides keep aliased cases independent. Readers reject duplicate keys and malformed streams. Placeholders prefer mapping keys, sequence comparisons respect order and repetition, and invalid indices fail.
- OrcaFlex fragments and ASCII records stay separate. OrcaFlex rejects overlapping paths, Excel validates sheet assignments before writing, and JSON serialization errors preserve existing files. CSV to Word keeps padded identifiers and literal NA values.
- Unit conversions reject NumPy durations. The deprecated casing snapshot corrects C110 minimum tensile strength from 828 to 793 MPa and assigns C110 to group 2 and P110 to group 3. The six API 5L records cite their historical source.
