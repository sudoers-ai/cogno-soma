"""What the rules of this package receive from the application.

Shapes only. Any object that answers these calls fits, a module included: nothing has to inherit
from anything here.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Iterable, List, Mapping, Optional, Protocol, Tuple

from cogno_anima import metakeys as mk

logger = logging.getLogger(__name__)

__all__ = ["CallFacts", "Executions", "Fold", "RecordNet", "SearchName", "WordDiff", "WordOp",
           "count_net", "judge_exhausted", "positive_int"]

#: Every tool call of the turn: the surviving attempt, the discarded ones, and a persona consulted
#: half way. One function for the whole host, because two unions disagree about one turn.
Executions = Callable[[Any], Iterable[Any]]

#: Counts a rule that changed the reply: ``record_net(ctx, name)``. Bind your registry to
#: :func:`cogno_soma.nets.record_net` once and pass the result.
RecordNet = Callable[[Any, str], None]

#: One difference between two word lists, as ``difflib`` writes it: ``(tag, i1, i2, j1, j2)``.
WordOp = Tuple[str, int, int, int, int]

#: ``(ratio, the differences)`` between two word lists. ``SequenceMatcher(a=a, b=b,
#: autojunk=False)`` answers both: ``ratio()``, and ``get_opcodes()`` without the ``equal`` ones.
WordDiff = Callable[[List[str], List[str]], Tuple[float, List[WordOp]]]


class Fold(Protocol):
    """The one comparison fold of the application: lower case, no accents. The keywords are steps
    a caller asks for by name (``cogno_engram.textfold.fold`` has this signature)."""

    def __call__(self, text: Optional[str], *, punctuation: bool = ...,
                 collapse_whitespace: bool = ..., strip: bool = ...) -> str: ...


class CallFacts(Protocol):
    """What a tool DECLARES about the text it delivers. An undeclared tool answers ``""`` and
    ``False``, and then no rule here touches its arguments."""

    def delivered_text(self, tool: str) -> str:
        """The argument that holds the text a person will read, or ``""``."""

    def third_party(self, tool: str) -> bool:
        """Is that person somebody other than who asked?"""

    def recipient_name(self, tool: str) -> str:
        """The argument that holds the name of that person, or ``""``."""


class SearchName(Protocol):
    """The application's own search by name: ``search_name(query, [(id, label), ...], said="")``.
    The answer has ``chosen``, one option or ``None``, and ``options``, the ones that come close.
    No rule here has a notion of "close" of its own: without this, only an equal name counts."""

    def __call__(self, query: str, options: "List[Tuple[str, str]]", *, said: str = ...) -> Any: ...


def judge_exhausted(meta: Any) -> bool:
    """Did the correction loop end on a REJECTION? ``approved`` has to be the literal ``False``:
    a turn the judge did not read has no verdict, and a verdict that cannot be read is not one."""
    verdict = meta.get(mk.JUDGE_VERDICT) if isinstance(meta, Mapping) else None
    return isinstance(verdict, Mapping) and verdict.get("approved") is False


def count_net(record_net: Optional[RecordNet], ctx: Any, name: str) -> None:
    """Call the application's counter, if it gave one. A counter never costs a turn its reply."""
    if record_net is None:
        return
    try:
        record_net(ctx, name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("net_counter_failed error=%s", type(exc).__name__)


def positive_int(name: str, value: Any) -> int:
    """``value``, or a ``ValueError`` that names the field and never the value. A ceiling of zero,
    a negative one, ``True`` and a float are configuration errors, not "no ceiling"."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value
