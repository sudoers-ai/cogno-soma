"""Whether a turn begins a new VISIT of the contact.

"Has this contact been away long enough to count as coming back?" cannot be answered from the turn
alone: it takes a stamp the previous turn left. This module owns the stamp, :data:`VISIT_AT_KEY` in
the state the host saves per session, and the predicate that reads it. The host writes the stamp at
the end of each turn the contact took part in.

``ttl`` has no default. A deployment has one length of visit, and everything that expires with it (a
checklist, a position in a workflow) has to be given the same number.
"""

from __future__ import annotations

from typing import Any, Mapping

from cogno_soma.dialogue._reading import positive_seconds, seconds

__all__ = ["VISIT_AT_KEY", "new_visit", "stamp_unreadable"]

#: The key of the session's state under which the host stamps the time (epoch seconds) of each turn.
VISIT_AT_KEY = "visit_at"


def stamp_unreadable(state: Any) -> bool:
    """Is the stamp THERE and yet no instant? (A bool, a text, NaN, an infinity.)

    :func:`new_visit` reads such a stamp as "no stamp" and answers ``True``, the safe side for
    whatever a visit starts. Something that must stay quiet when it cannot tell asks for both:
    ``not stamp_unreadable(state) and new_visit(state, now, ttl=ttl)``.

    ``False`` when there is no stamp at all: that is a new contact, not a damaged state. Zero and a
    negative number are instants, long past."""
    if not isinstance(state, Mapping) or VISIT_AT_KEY not in state:
        return False
    return _instant(state[VISIT_AT_KEY]) is None


def new_visit(state: Any, now: Any, *, ttl: float) -> bool:
    """Does ``now`` begin a new visit of the session in ``state``?

    ``True`` when the session has no readable stamp, or when more than ``ttl`` seconds went by since
    the last one. ``False`` within ``ttl``, and always ``False`` without a clock (``None``, zero, a
    negative or a non-finite ``now``): a visit is a span of real time, and there is none to measure.

    ``ValueError`` when ``ttl`` is not a finite number above zero."""
    gap = positive_seconds(ttl, "ttl")
    clock = seconds(now)
    if not clock:
        return False
    last = _instant(state.get(VISIT_AT_KEY)) if isinstance(state, Mapping) else None
    return last is None or clock - last > gap


def _instant(value: Any) -> "float | None":
    """A stored instant as a float, or ``None`` when it is none. Unlike :func:`seconds` it keeps
    zero and the negative numbers apart from "unreadable"."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        found = float(value)
    except OverflowError:
        return None
    return found if found - found == 0 else None      # NaN and the infinities are not equal to 0
