"""Reading and rewriting the plain dict ``SessionRunner.state`` exports, without a runner.

A host persists that dict and, between turns, has questions to ask it: what was the last reply,
how many turns are behind us, which lines did the contact write. It also has a few writes to make
on it: a reply a gate replaced after the turn, a message delivered outside of any turn. Doing
that by hand means one more copy of the dict's shape per question, and every copy answers a
missing or damaged state in its own way.

The shape is ``SessionRunner``'s, so its readers live here. ``state`` is always the RUNNER's own
dict (what ``.state`` returned and ``state=`` takes back), never a larger record the host keeps
it inside.

**Readers never raise and never write.** ``None``, an empty dict and a dict of another shape all
read as "nothing there". The answers are detached from the state: changing one changes nothing. A
caller that has to tell "nothing there" from "there, and unreadable" asks
:func:`turn_number` with ``strict=True``, the one read that raises.

**Writers return a new state**, with the caller's object untouched. The one exception is
:func:`replace_last_reply`, which edits the row in place, because the state it corrects is the one
the turn just produced and is about to be saved.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Optional

from cogno_anima import metakeys as mk

from cogno_soma.session import CONTEXT_WINDOW_EXCHANGES

#: The two keys that ARE the conversation: the recent exchanges and the last rewrites. The rest
#: of the state (the carry, the turn counter) says where the session stands, not what was said.
_CONVERSATION_KEYS = ("transcript", "history")


def _rows(state: Any) -> "list[Any]":
    """The transcript as stored, or ``[]`` when there is none to read."""
    rows = state.get("transcript") if isinstance(state, Mapping) else None
    return list(rows) if isinstance(rows, (list, tuple)) else []


def _seconds(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def transcript_rows(state: "Optional[Mapping[str, Any]]") -> "list[tuple[str, str, float]]":
    """The transcript as ``(user text, reply, epoch seconds)`` rows, oldest first.

    One row out per row in, in place: the last row is always the last exchange. A missing half,
    or a row that is no sequence, is an empty text, never a row skipped, so an unreadable last
    exchange is not answered with the one before it. A missing or unreadable instant is ``0.0``,
    which the runner reads as older than any window."""
    out: "list[tuple[str, str, float]]" = []
    for row in _rows(state):
        cells = list(row) if isinstance(row, (list, tuple)) else []
        out.append((str(cells[0] or "") if cells else "",
                    str(cells[1] or "") if len(cells) > 1 else "",
                    _seconds(cells[2]) if len(cells) > 2 else 0.0))
    return out


def contact_lines(state: "Optional[Mapping[str, Any]]") -> "tuple[str, ...]":
    """What the CONTACT wrote in the earlier turns: the first cell of each row, blanks left out.

    By POSITION: the reply is never read, and nothing is decided on a prefix, so a reply that
    holds ``User: 14h`` is still a reply. A cell that is not text is not something the contact
    wrote, and a transcript that is not a list holds no line."""
    rows = state.get("transcript") if isinstance(state, Mapping) else None
    return tuple(row[0] for row in (rows if isinstance(rows, list) else [])
                 if isinstance(row, (list, tuple)) and row
                 and isinstance(row[0], str) and row[0].strip())


def last_reply(state: "Optional[Mapping[str, Any]]") -> Optional[str]:
    """The agent's reply in the last exchange, or ``None`` when there is none or it is not text.

    ``""`` is a different answer from ``None``: the last exchange is on record and nothing was
    said in it (a turn that ended without a voiced reply)."""
    rows = _rows(state)
    last = rows[-1] if rows else None
    if not isinstance(last, (list, tuple)) or len(last) < 2 or not isinstance(last[1], str):
        return None
    return last[1]


def turn_number(state: "Optional[Mapping[str, Any]]", *, strict: bool = False) -> Optional[int]:
    """The number of the last turn this state holds, or ``None`` when it cannot be read.

    A count is a non-negative ``int``. Anything else (a bool, a text, a negative number) is not a
    turn anybody ran, and ``None`` is not zero: zero is a session that has not started.

    ``None`` has two causes. ABSENT is no state at all, or a state with no counter. UNREADABLE is a
    counter that is there and is no count, or a state that is no dict. They are not the same news to
    a caller that numbers the NEXT turn: ``(turn_number(state) or 0) + 1`` starts a running session
    again when the counter was unreadable. ``strict=True`` keeps ``None`` for the first and raises
    ``ValueError`` on the second. The error names the type it found and never the value."""
    raw = state.get("turn_number") if isinstance(state, Mapping) else None
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    if strict:
        if raw is not None:
            raise ValueError(f"turn_number is not a count of turns (type {type(raw).__name__})")
        if state is not None and not isinstance(state, Mapping):
            raise ValueError(f"the state is not a dict (type {type(state).__name__})")
    return None


def id_state(state: "Optional[Mapping[str, Any]]") -> "dict[str, Any]":
    """What the ID stage left for the next turn (goal continuity, the frustration streak), or
    ``{}``. It travels inside the carry, under ``mk.ID_STATE``. A deep copy: the goal in it is a dict
    of its own."""
    carry = state.get("carry") if isinstance(state, dict) else None
    held = carry.get(mk.ID_STATE) if isinstance(carry, dict) else None
    return deepcopy(held) if isinstance(held, dict) else {}


def replace_last_reply(state: "Optional[Mapping[str, Any]]", said: str, shipped: str) -> bool:
    """Record what the contact READ when it is not what the voice SAID: the reply of the last
    exchange becomes ``shipped``, IN PLACE. ``True`` when it did.

    Only a last reply that equals ``said`` is touched. The caller holds the text the voice wrote,
    and a row that says something else belongs to another turn. The rows of a live ``.state`` are
    lists; a row that is not one is left alone."""
    rows = state.get("transcript") if isinstance(state, Mapping) else None
    if not isinstance(rows, list) or not rows:
        return False
    last = rows[-1]
    if not isinstance(last, list) or len(last) < 2 or last[1] != said:
        return False
    last[1] = shipped
    return True


def without_conversation(state: "Optional[Mapping[str, Any]]") -> "Optional[dict[str, Any]]":
    """A copy of ``state`` with no line of its conversation, for a turn whose answer somebody else
    reads. The carry and the counter stay, so the session goes on where it was;
    :func:`with_conversation` puts the lines back before the save. No state gives ``None``, which
    is what ``SessionRunner(state=)`` takes for a session that has not started."""
    if not isinstance(state, Mapping):
        return None
    return {key: value for key, value in state.items() if key not in _CONVERSATION_KEYS}


def with_conversation(state: "Optional[Mapping[str, Any]]",
                      earlier: "Optional[Mapping[str, Any]]") -> "Optional[dict[str, Any]]":
    """A copy of ``state`` with the lines of ``earlier`` in front of its own, cut to the last
    ``CONTEXT_WINDOW_EXCHANGES`` the way the runner cuts them. Everything else is ``state``'s.
    With nothing to read in ``earlier`` the lines are ``state``'s alone."""
    if not isinstance(state, Mapping):
        return None
    if not isinstance(earlier, Mapping):
        return dict(state)

    def lines(holder: "Mapping[str, Any]", key: str) -> "list[Any]":
        held = holder.get(key)
        return list(held) if isinstance(held, (list, tuple)) else []

    joined = {key: (lines(earlier, key) + lines(state, key))[-CONTEXT_WINDOW_EXCHANGES:]
              for key in _CONVERSATION_KEYS}
    return {**state, **joined}


def append_exchange(state: "Optional[Mapping[str, Any]]", user: str, reply: str,
                    at: float) -> "tuple[dict[str, Any], int]":
    """``(new state, its turn number)`` with one more exchange, as a turn would have left it.

    For words the contact reads outside of a turn: a message delivered on somebody's behalf has
    ``user=""``. The counter moves with the row, so the next real turn does not take the same
    number, and the transcript keeps its last ``CONTEXT_WINDOW_EXCHANGES`` rows. ``at`` is the
    instant, in epoch seconds, that the runner's window measures.

    Unlike the readers it RAISES on a state it cannot read (a counter that is no number, a
    transcript that is neither a list nor a tuple): appending to it would save a new session over a
    damaged one. Within a transcript, a row that is no sequence is left out."""
    new: "dict[str, Any]" = dict(state or {})
    held = new.get("transcript")
    if held is not None and not isinstance(held, (list, tuple)):
        raise TypeError(f"the transcript is not a list of rows (type {type(held).__name__})")
    rows = [list(row) for row in (held or ()) if isinstance(row, (list, tuple))]
    rows.append([user, reply, float(at)])
    number = int(new.get("turn_number") or 0) + 1
    new["transcript"] = rows[-CONTEXT_WINDOW_EXCHANGES:]
    new["turn_number"] = number
    return new, number
