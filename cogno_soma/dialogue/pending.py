"""What the scope guard is told about the turn before this one.

The guard reads the SENTENCE of the contact and never the conversation, so it refuses a proper name
sent in answer to "what is the full name?", or "bring me the October ones" after a list. It still
decides. What changes is what it has in front of it: the lines under ``mk.SCOPE_PENDING_REQUEST``,
which ``cogno-anima`` renders first in the guard's prompt. This module writes two kinds of line, and
says when a turn is a short continuation, one of the candidates of
:mod:`cogno_soma.dialogue.continuation`.

* :class:`PendingAsks` — a tool that FAILED was asking the contact for something. The host declares
  which tools, and in what words. Those words are the only ones that reach the prompt: the text of a
  tool's error quotes the contact, and is never read.
* :class:`ShortContinuation` — a short message right after a genuine exchange continues it. Two lines
  carry the contact's previous request and the end of the agent's reply, cut and guarded.

The lines share one cap, which belongs to ``cogno-anima``: it renders the first few and the rest do
not appear. So the ORDER of the stamps is the priority between them, and :func:`mark_dropped`
records how many did not fit. Every function that stamps leaves the key ABSENT when it has nothing to
say, and the guard's prompt is then the one it always had.

The reading of a damaged state is "nothing was asked", the answer under which the guard decides as
it would have.
"""

from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass
from typing import Any, Collection, Iterable, Mapping, MutableMapping, Optional

from cogno_anima import metakeys as mk
from cogno_anima.security.prompt_guard import defang_structure

from cogno_soma.dialogue._reading import positive_int, required_names
from cogno_soma.session_state import transcript_rows

__all__ = ["PENDING_ASK_STATE_KEY", "SCOPE_PENDING_DROPPED_KEY", "PendingAsks",
           "ShortContinuation", "mark_dropped"]

logger = logging.getLogger(__name__)

#: In the state the host saves: what THIS turn asked, for the NEXT one to read. It lives one turn. A
#: host that rebuilds its state every turn, and writes this key only when there is something in it,
#: has that for free. Carried further it says that a question is open after it was answered.
PENDING_ASK_STATE_KEY = "_scope_pending_ask"

#: ``ctx.metadata``: how many lines did not fit. Absent when all of them did.
SCOPE_PENDING_DROPPED_KEY = "_scope_pending_dropped"

_SLOT = "{text}"

#: The apostrophe and what looks like one. A frame may not quote with it: people write it inside their
#: words, and it is what every other mark is turned into.
_APOSTROPHES = frozenset("'\u2018\u2019\u201a\u201b\u2032\uff07")


def _flat(value: str) -> str:
    return " ".join(value.split())


def _marks(frame: str) -> "frozenset[str]":
    """The characters a frame quotes ``{text}`` with: any sign that touches it, and a quotation mark
    or a bracket with only spaces in between."""
    before, after = frame.split(_SLOT)
    touching = {before[-1:], after[:1]}
    beyond = {before.rstrip()[-1:], after.lstrip()[:1]}
    return frozenset(
        {mark for mark in touching if mark and not mark.isalnum() and not mark.isspace()}
        | {mark for mark in beyond
           if mark and (mark in "\"'`" or unicodedata.category(mark) in ("Pi", "Pf", "Ps", "Pe"))})


def _inert(quoted: str, marks: "frozenset[str]") -> str:
    return "".join("'" if char in marks else char for char in quoted)


def _stamped(stamp_into: "Mapping[str, Any]") -> "list[Any]":
    """The lines already on the turn, as the list they are read as."""
    raw = stamp_into.get(mk.SCOPE_PENDING_REQUEST)
    if isinstance(raw, (list, tuple)):
        return list(raw)
    return [raw] if raw else []


@dataclass(frozen=True)
class PendingAsks:
    """The tools whose FAILURE is a question to the contact.

    ``asked_by_tool`` maps a tool to what it asked for, in a closed phrase ("the full name of the
    colleague to notify"). The rule for adding one: when this tool fails, is the contact the one who
    can repair it? A tool that also fails for other reasons will say, on those turns, that something
    was asked that was not.

    ``max_asks`` is how many cross a turn. ``ValueError`` when it is not an ``int`` of 1 or more, or
    when a phrase is empty."""

    asked_by_tool: "Mapping[str, str]"
    max_asks: int

    def __post_init__(self) -> None:
        positive_int(self.max_asks, "max_asks")
        catalog = {tool: _flat(phrase) for tool, phrase in self.asked_by_tool.items()}
        if not all(catalog.values()):
            raise ValueError("asked_by_tool: a tool with nothing to ask for")
        object.__setattr__(self, "asked_by_tool", catalog)

    def from_executions(self, executions: "Optional[Iterable[Any]]") -> "tuple[str, ...]":
        """What this turn left unanswered: the phrase of each declared tool whose LAST call failed.

        The last and not "any": a call that failed and then succeeded asked nothing. ``executions``
        are the turn's records in the order they ran, whoever ran them, and only ``tool`` and ``ok``
        are read. ``ok`` has to be the literal ``False``: a record that does not say is not a
        question. In the order of first appearance, no phrase twice. Never raises."""
        last: "dict[str, bool]" = {}
        try:
            for record in executions or ():
                tool = getattr(record, "tool", None)
                if isinstance(tool, str) and tool in self.asked_by_tool:
                    last[tool] = getattr(record, "ok", None) is False
        except Exception as exc:      # noqa: BLE001 - this closes a turn that already ran
            logger.debug("pending_ask_unread error=%s", type(exc).__name__)
            return ()
        asks = dict.fromkeys(self.asked_by_tool[tool] for tool, failed in last.items() if failed)
        return tuple(asks)[:self.max_asks]

    def read(self, state: Any) -> "tuple[str, ...]":
        """What the PREVIOUS turn asked, out of the state the host saved.

        Only a phrase this catalog holds today comes out. The state is a stored row, an older
        release may have written it, and whatever leaves here goes into the guard's prompt."""
        raw = state.get(PENDING_ASK_STATE_KEY) if isinstance(state, Mapping) else None
        known = frozenset(self.asked_by_tool.values())
        found = (_flat(item) for item in (raw if isinstance(raw, (list, tuple)) else [raw])
                 if isinstance(item, str))
        return tuple(dict.fromkeys(ask for ask in found if ask in known))[:self.max_asks]

    def stamp(self, state: Any, stamp_into: "Optional[MutableMapping[str, Any]]"
              ) -> "tuple[str, ...]":
        """:meth:`read`, written to the turn's metadata as the FIRST lines. Returns what it wrote."""
        asks = self.read(state)
        if asks and stamp_into is not None:
            stamp_into[mk.SCOPE_PENDING_REQUEST] = list(asks)
        return asks


@dataclass(frozen=True)
class ShortContinuation:
    """A short message that goes on with the exchange just before it. Every field but the last is
    required.

    ``roles``
        Who :meth:`applies` covers. It is what makes lifting a block of the guard admissible, so it
        never holds a role that a stranger gets.
    ``max_words``, ``max_chars``
        How short. Both have to hold: words are counted by the spaces between them, and a script
        that writes without spaces, or a text with none, is one word of any length. ``max_chars=None``
        counts the words alone.
    ``request_frame``, ``reply_frame``
        The two sentences the guard reads, each with ``{text}`` once, where the contact's previous
        request and the end of the agent's last reply go. The words are the host's.
    ``max_request_chars``, ``max_reply_chars``
        How much of each is quoted: the START of the request and the END of the reply. The guard's
        prompt cuts a whole line at its own length, so frame and text have to fit in it.
    ``escape_quotes``
        The marks that a frame puts around ``{text}`` are written as ``'`` inside the quoted words,
        so that a contact cannot close the quotation and go on in the sentence of the frame. A frame
        that quotes with an apostrophe would be closed by that very ``'``, and by any "don't": it is
        refused. ``False`` leaves the marks, and takes any frame.

    ``state`` is the RUNNER's own dict, what ``SessionRunner.state`` returned. ``ValueError`` for a
    limit that is not an ``int`` of 1 or more, a frame without its ``{text}`` or that quotes with an
    apostrophe, or ``roles`` that are no collection of names."""

    roles: "Collection[str]"
    max_words: int
    max_chars: Optional[int]
    request_frame: str
    reply_frame: str
    max_request_chars: int
    max_reply_chars: int
    escape_quotes: bool = True

    def __post_init__(self) -> None:
        for limit in ("max_words", "max_request_chars", "max_reply_chars"):
            positive_int(getattr(self, limit), limit)
        if self.max_chars is not None:
            positive_int(self.max_chars, "max_chars")
        for frame in ("request_frame", "reply_frame"):
            if getattr(self, frame).count(_SLOT) != 1:
                raise ValueError(f"{frame}: a sentence with {_SLOT} in it, once")
            if self.escape_quotes is not False and _marks(getattr(self, frame)) & _APOSTROPHES:
                raise ValueError(f"{frame}: quotes {_SLOT} with an apostrophe, which closes too soon")
        object.__setattr__(self, "roles", frozenset(
            name.strip().upper() for name in required_names(self.roles, "roles")))

    def applies(self, role: Any, text: Any, state: Any) -> bool:
        """Is this message a short continuation, from somebody ``roles`` covers?

        All of: a role in the set, a message of 1 to ``max_words`` words and no more than
        ``max_chars`` characters, and a GENUINE exchange just before it, with both halves there. A
        row with no line of the contact's is a message the agent opened with or delivered for
        somebody else, and what follows is no continuation of the agent's own thread.

        Never raises. ``False`` is the answer for whatever is missing or unreadable, a role included:
        the guard then decides alone. Whether the turn is the contact's at all is the caller's to
        know."""
        if not isinstance(role, str) or not isinstance(text, str):
            return False
        if not role.strip() or role.strip().upper() not in self.roles:
            return False
        if self.max_chars is not None and len(text.strip()) > self.max_chars:
            return False
        return 1 <= len(text.split()) <= self.max_words and self._last_exchange(state) is not None

    def context(self, state: Any) -> "tuple[str, ...]":
        """The two lines about the previous exchange, or ``()`` when there is no genuine one.

        Each quoted text is one line, cut, and guarded: it opens no section and no fence of the
        prompt it goes into."""
        exchange = self._last_exchange(state)
        if exchange is None:
            return ()
        request, reply = exchange
        return (self._frame(self.request_frame, _flat(request)[:self.max_request_chars]),
                self._frame(self.reply_frame, _flat(reply)[-self.max_reply_chars:]))

    def stamp(self, state: Any, stamp_into: "Optional[MutableMapping[str, Any]]"
              ) -> "tuple[str, ...]":
        """:meth:`context`, added to the turn's metadata AFTER the lines already there. A line that
        is there is not repeated. Returns the two lines."""
        lines = self.context(state)
        if lines and stamp_into is not None:
            before = _stamped(stamp_into)
            stamp_into[mk.SCOPE_PENDING_REQUEST] = before + [line for line in lines
                                                             if line not in before]
        return lines

    @property
    def openings(self) -> "tuple[str, str]":
        """How each of the two lines begins, up to the quoted text."""
        return (self.request_frame.split(_SLOT)[0], self.reply_frame.split(_SLOT)[0])

    def is_context_line(self, line: Any) -> bool:
        """Is this one of the two lines of :meth:`context`, and not something that was asked?"""
        return isinstance(line, str) and line.startswith(self.openings)

    def _frame(self, frame: str, quoted: str) -> str:
        marks = _marks(frame) if self.escape_quotes is not False else frozenset()
        # Before the guard, which then reads the header that an apostrophe in place of a mark may
        # write; and after it, because it writes "(" where a tag had "<", and in a frame of
        # parentheses its own would close the quotation.
        return frame.replace(_SLOT, _inert(defang_structure(_inert(quoted, marks)), marks))

    @staticmethod
    def _last_exchange(state: Any) -> "Optional[tuple[str, str]]":
        try:
            rows = transcript_rows(state)
            request, reply = rows[-1][:2] if rows else ("", "")
        except Exception as exc:      # noqa: BLE001 - a stored row never costs a turn
            logger.debug("previous_exchange_unread error=%s", type(exc).__name__)
            return None
        return (request, reply) if request.strip() and reply.strip() else None


def mark_dropped(stamp_into: "Optional[MutableMapping[str, Any]]", *, shown: int) -> int:
    """Record how many of the turn's lines will NOT be rendered, and return that number.

    ``shown`` is how many ``cogno-anima`` renders. Call it once, after the last stamp. It removes
    nothing: the renderer is the only one that cuts, and a second one would audit another list. A
    line counts as it does there: a text with something in it, once."""
    if stamp_into is None:
        return 0
    lines = {_flat(line) for line in _stamped(stamp_into) if isinstance(line, str)} - {""}
    dropped = max(0, len(lines) - positive_int(shown, "shown"))
    if dropped:
        stamp_into[SCOPE_PENDING_DROPPED_KEY] = dropped
    return dropped
