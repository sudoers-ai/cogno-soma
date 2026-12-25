"""The one type of this package: a text that knows which half of it the host wrote."""

from __future__ import annotations


class Block(str):
    """A context block that knows which of its text the host wrote and which it only carries.

    As a ``str`` it IS the whole block, so whatever reads it as text sees one text. ``notes`` is
    the host's half, for ``mk.EGO_CONTEXT``; ``data`` is what other people wrote, for
    ``mk.EGO_CONTEXT_UNTRUSTED``. Either may be empty.

    There is ONE class. A host that wraps this package re-exports it and never defines a second
    one with the same shape: ``isinstance`` would answer no, and the split would file the whole
    block as the host's own text."""

    notes: str
    data: str

    def __new__(cls, whole: str, *, notes: str = "", data: str = "") -> "Block":
        obj = super().__new__(cls, whole)
        obj.notes = notes
        obj.data = data
        return obj
