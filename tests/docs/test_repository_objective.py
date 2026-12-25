"""The repository Objective section (#415) appears word for word in AGENTS.md and README.md."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

OBJECTIVE = """## Objective

Shared plumbing (units, file I/O, helpers), so the engines do not duplicate code.

- Serves: Fast, clean flow
- Measure: Duplicate helpers removed; repositories importing it.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.
"""


@pytest.mark.parametrize("name", ["AGENTS.md", "README.md"])
def test_objective_section_is_verbatim_and_near_the_top(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert OBJECTIVE in text
    assert text.count("## Objective") == 1
    # Near the top: no more than one level-2 section comes before it.
    assert text[: text.index(OBJECTIVE)].count("\n## ") <= 1
