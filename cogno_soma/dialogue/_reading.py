"""Reading a value somebody else wrote: one type out, whatever came in, and never an exception.

A state comes back from a store that an older release, another process or a bad migration may have
written. Every module of this package reads such values through the functions below, so that a
damaged one means the same thing in all of them.
"""

from __future__ import annotations

import math
import re
from typing import Any, Collection, Iterable, Protocol


class Fold(Protocol):
    """The fold a deployment compares words with: lower case, no accents.

    ``punctuation=True`` turns every character that is neither a letter, a digit nor a space into a
    space, and ``apostrophes=True`` writes the typographic apostrophe as ``'``.
    ``cogno_engram.textfold.fold`` has this shape. It is a parameter everywhere, because two folds in
    one deployment disagree about the same word."""

    def __call__(self, text: str, *, punctuation: bool = False,
                 apostrophes: bool = False) -> str: ...


def count(value: Any) -> int:
    """A stored count: a non-negative ``int``. Anything else, a bool included, is ``0``."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def seconds(value: Any) -> float:
    """An instant in epoch seconds, or ``0.0`` for "unknown": a bool, a text, zero, a negative
    number, NaN, an infinity or an integer no float can hold."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    try:
        found = float(value)
    except OverflowError:
        return 0.0
    return found if math.isfinite(found) and found > 0 else 0.0


def text(value: Any) -> str:
    """``str(value)``, or ``""`` for nothing and for a value that cannot be written out."""
    if isinstance(value, str):
        return value
    try:
        return str(value or "")
    except Exception:      # noqa: BLE001 - an integer of thousands of digits, a broken __str__
        return ""


def names(value: Any) -> "frozenset[str]":
    """The names of a set that GRANTS something, so whatever cannot be read grants nothing: a value
    that is no collection is the empty set, and an item that is no text is left out. A single text is
    not a collection. Read as one, ``"ADMIN"`` would make ``"A"`` a member."""
    if isinstance(value, str) or not isinstance(value, Iterable):
        return frozenset()
    return frozenset(item for item in value if isinstance(item, str))


def required_names(value: Any, what: str) -> "frozenset[str]":
    """The names of a set the host CONFIGURES, or of one that refuses something, where an unread
    name would let it through. ``ValueError`` for a value that is no collection, for a single text
    and for an item that is no text. An empty collection is an answer, and is taken."""
    if (isinstance(value, str) or not isinstance(value, Collection)
            or any(not isinstance(item, str) for item in value)):
        raise ValueError(f"{what}: a collection of names (got a {type(value).__name__})")
    return frozenset(value)


_WORD = re.compile(r"[^\W_]+")


def single_words(value: Any, what: str, *, fold: Fold) -> "frozenset[str]":
    """The words of a vocabulary a host CONFIGURES, folded. ``ValueError`` as in
    :func:`required_names`, and for an item that is not ONE word: a rule that compares word by word
    would never find it, and nobody would be told."""
    found = [_WORD.findall(fold(item)) for item in required_names(value, what)]
    if any(len(words) != 1 for words in found):
        raise ValueError(f"{what}: one word each")
    return frozenset(words[0] for words in found)


def positive_int(value: Any, what: str) -> int:
    """``value`` when it is an ``int`` of 1 or more, else ``ValueError``. For a limit a host
    configures: zero, NaN and "no limit by accident" are refused where they are written."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{what}: an int of 1 or more (got a {type(value).__name__})")
    return value


def positive_seconds(value: Any, what: str) -> float:
    """``value`` as a float when it is a finite number above zero, else ``ValueError``."""
    found = seconds(value)
    if not found:
        raise ValueError(f"{what}: a finite number of seconds above zero (got a "
                         f"{type(value).__name__})")
    return found
