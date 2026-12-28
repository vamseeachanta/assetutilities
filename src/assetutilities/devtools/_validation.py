"""Shared checks for devtools arguments."""


def _blank(path_text):
    # Windows resolves a whitespace-only name to the current directory, so a
    # blank name must be refused before any path is built from it.
    return not isinstance(path_text, str) or not path_text.strip()
