- Generated numeric contract tests now require the rejected argument at the start of a
  `ValueError` message without `.field`, so a refusal that names another argument first no
  longer passes (follow-up to #420).
