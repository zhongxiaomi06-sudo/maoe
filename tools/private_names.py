"""Check synthetic trial output against the local redaction list."""

from pathlib import Path


def contains_private_name(text):
    path = Path.home() / ".maoe-independent/private-names.txt"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return False
    return any(line.strip() in text for line in lines if line.strip())
