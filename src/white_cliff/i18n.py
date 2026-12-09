"""The cleared English strings. White Cliff is English only."""

from __future__ import annotations

from white_cliff.lexicon import STRINGS
from white_cliff.strings import EN


def phrase(ident: str) -> str:
    """The cleared string for this id."""
    return STRINGS[ident]


def ui(key: str) -> str:
    return EN[key]
