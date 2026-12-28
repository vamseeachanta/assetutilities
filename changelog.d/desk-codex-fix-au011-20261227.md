### Engineering input and output corrections

- YAML overrides keep aliased cases independent. Readers reject repeated keys, including merge keys. Configuration streams accept mapping documents and skip empty ones. Placeholders prefer mapping keys, sequence comparisons respect order and repetition, and sequence indices accept Python and NumPy integers or signed decimal integer strings.
- OrcaFlex fragments and ASCII records stay separate. OrcaFlex rejects overlapping paths, Excel checks every frame and sheet title before opening the workbook, and JSON serialization errors preserve existing files. CSV to Word keeps padded identifiers and literal NA values.
- Unit conversions reject NumPy durations, masked values and booleans mixed into numeric sequences. The deprecated casing snapshot corrects C110 minimum tensile strength from 828 to 793 MPa and assigns C110 to group 2 and P110 to group 3. The six API 5L records cite their historical source.
