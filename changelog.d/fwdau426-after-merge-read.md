### Follow-up to #426 (after-merge read)

- Empty, blank or comment-only custom YAML counts as an empty mapping, so defaults and argument overrides still apply. Custom input that is not YAML text, or whose top level is not a mapping, is refused with a `ValueError` naming `CustomInputs` or the file.
- CSV transforms convert retained numeric text before scaling, so a column kept as text because a filtered-out row held `-` now gives 150 x 1,000 + 0 = 150,000. A retained value that is not a number raises a `ValueError` naming the column and row. `scale` and `shift` are checked with `require_finite`.
