"""What the application declares about its tools and its words, as this package asks for it."""

from __future__ import annotations

from typing import Any, Callable, Iterable, Optional, Protocol, Sequence, runtime_checkable

__all__ = ["CallFacts", "ClockReading", "ClockSpans", "FOUND", "Fold", "IN_DOUBT", "NOT_FOUND",
           "NameResult", "SearchName", "Tokenizer"]

#: A text folded for comparison: case AND accents out. ``cogno_engram.textfold.fold`` is one, and
#: ``str.lower`` is not: with the accents left in, "não" is another word than "nao" and "terceira" may
#: not be the ordinal you listed. :mod:`cogno_soma.holds.immediacy` takes the accents out again before
#: it looks for a refusal, so there a fold that keeps them hides none.
Fold = Callable[[str], str]

#: The words AND the numbers of a text, folded the way your deployment compares names. It has to
#: return something for every word it is given: a word it drops is a word nobody reads.
Tokenizer = Callable[[str], Iterable[str]]


@runtime_checkable
class CallFacts(Protocol):
    """What the application's manifests DECLARE about a tool, by the tool's name.

    Every method answers with the name of an argument, or ``""`` when the tool declares none. A
    name is never guessed from the tool's own name: a tool that sends a text to a person and does
    not say so is read as one that sends nothing."""

    #: The name of the argument that carries the CONTEXT of a message, beside its text. A yes never
    #: repeats it: whoever it names is not whom the call is for.
    about: str

    def delivered_text(self, tool: str) -> str:
        """The argument with the text ``tool`` delivers to a person."""

    def third_party(self, tool: str) -> bool:
        """Is the reader of that text somebody other than the contact?"""

    def recipient_name(self, tool: str) -> str:
        """The argument with the NAME of the person ``tool`` delivers to. No other argument of the call
        can then be named by a yes."""

    def composed_when(self, tool: str) -> str:
        """The argument that, when true, makes ``tool`` compose its text at the send."""

    def schedule_when(self, tool: str) -> str:
        """The argument with the time ``tool`` is scheduled for."""


class ClockReading(Protocol):
    """One time of day as written. ``ambiguous``: the 12-hour reading is possible too."""

    @property
    def hour(self) -> int: ...

    @property
    def minute(self) -> int: ...

    @property
    def ambiguous(self) -> bool: ...


#: Every explicit time of day in a text, as ``(start, end, reading)``. The span covers the number
#: with its "h" and its minutes, never the preposition before it.
#: ``cogno_anima.explicit_values.clock_time_spans`` (cogno-anima 0.1.15 or later) is one.
ClockSpans = Callable[[str], "Iterable[tuple[int, int, ClockReading]]"]


# ── finding something by its name ─────────────────────────────────────────────────────────────

#: The ``outcome`` of a name search: one entry for certain; more than one, or only a similar one;
#: nothing.
FOUND, IN_DOUBT, NOT_FOUND = "sure", "ask", "none"


class NameResult(Protocol):
    """What a name search answers. ``chosen`` has the ``id`` of the entry when ``outcome`` is
    :data:`FOUND`."""

    @property
    def outcome(self) -> str: ...

    @property
    def chosen(self) -> "Optional[Any]": ...

    @property
    def options(self) -> "Sequence[Any]": ...


class SearchName(Protocol):
    """How your deployment finds something BY ITS NAME: the accents it ignores, the part of a name it
    takes for the whole, the misspellings it forgives. ``entries`` are ``(id, label)`` and ``said`` is
    what the contact typed.

    This package has no such rule. Where it takes a ``search_name`` and gets ``None``, only a name
    typed exactly as it is listed counts, and nothing is suggested."""

    def __call__(self, query: str, entries: "Sequence[tuple[str, str]]", *,
                 said: str = "") -> NameResult: ...
