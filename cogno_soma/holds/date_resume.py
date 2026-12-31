"""The date that answers "which day did you mean?", put back in the request it belongs to.

Past midnight "amanhã" has two readings, so the date tool asks which day instead of guessing. The
contact answers with a date and nothing else, and what was to be scheduled is one turn behind.

* The turn that ASKED leaves the contact's own request in the session, with where in it the bare
  "amanhã" was typed (:func:`pending_record`), or the "mañana" of Spanish. It is born only when the word
  is there exactly once: two of them leave no single place for the answer. The "mañana" that is the
  morning ("por la mañana") is not the word.
* The next turn runs that request with the answer in the word's place (:func:`resumed_request`), when
  the message is short, is a date and nothing that asks, and names exactly one day. Any other message
  runs as it was written.

The record lives one turn, because a session state is written anew by each of them. A live hold wins:
the short message is then the answer to it.

It has NO clock: it keeps no time, and :func:`resumed_request` runs it however long ago the question
was. If a session of yours can be answered days later, leave the state out when it is older than your
bound (:func:`cogno_soma.holds.clock.inside`).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable, Iterable, Mapping, Optional

from cogno_soma.holds._reading import has_question_mark, is_count, one_line
from cogno_soma.holds.carry import hold_is_live

__all__ = ["DATE_RESUME_STATE_KEY", "DATE_RESUME_TRACE_KEY", "MAX_ANSWER_WORDS", "MAX_REQUEST_CHARS",
           "is_midnight_ambiguity_ask", "pending_record", "resumed_request", "trace_section"]

#: Session state: ``{"text": the request, "span": [start, end]}``.
DATE_RESUME_STATE_KEY = "_date_resume"
#: ``ctx.metadata``: ``True`` on the turn that ran the earlier request.
DATE_RESUME_TRACE_KEY = "_date_resume_trace"
#: A longer request is not kept. The question is still asked.
MAX_REQUEST_CHARS = 1000
#: A longer message carries a request of its own.
MAX_ANSWER_WORDS = 8

#: "amanhã" and "mañana" as they are typed. Only the word, so "pra amanhã" becomes "pra <the date>". After
#: an article or "cada", "esta", "esa", "mañana" is the morning. "pasado mañana" is another day: it is no
#: place for the answer, and beside a "mañana" it makes two days.
_TOMORROW_WORD_RE = re.compile(r"\b(?:(?P<morning>(?:la|una|cada|esta|esa)\s+ma[\u00f1n]ana)"
                               r"|(?P<day_after>pasado\s+ma[\u00f1n]ana)"
                               r"|amanh[\u00e3a]n?|ma[\u00f1n]ana)\b", re.IGNORECASE)


def is_midnight_ambiguity_ask(ex: Any, *, tool: str, is_bare_tomorrow: "Callable[[str], bool]") -> bool:
    """Did this execution of ``tool``, your date tool, fail over a bare "amanhã"?

    The structure says so and the result's text is never read: outside the ambiguous hours the
    expression resolves, so a failure over it is the question. ``is_bare_tomorrow`` is the same test
    your tool applies. The expression is the call's ``expression`` argument, or its ``args_text`` for a
    record that keeps no arguments. Never raises."""
    try:
        if getattr(ex, "tool", None) != tool or getattr(ex, "ok", False):
            return False
        args = getattr(ex, "arguments", None)
        said = args.get("expression") if isinstance(args, Mapping) else None
        if said is None:
            said = getattr(ex, "args_text", None)
        return bool(is_bare_tomorrow(str(said or "")))
    except Exception:      # noqa: BLE001 — a record nobody can read asked nothing
        return False


def pending_record(executions: "Optional[Iterable[Any]]", user_input: Any, *, tool: str,
                   is_bare_tomorrow: "Callable[[str], bool]") -> "dict[str, Any]":
    """What the turn that asked leaves in the state, or ``{}``. ``user_input`` is the contact's text as
    written, never a rewrite of it: the span indexes it."""
    if not isinstance(user_input, str) or len(user_input) > MAX_REQUEST_CHARS:
        return {}
    if not any(is_midnight_ambiguity_ask(ex, tool=tool, is_bare_tomorrow=is_bare_tomorrow)
               for ex in executions or ()):
        return {}
    found = [m for m in _TOMORROW_WORD_RE.finditer(user_input) if not m["morning"]]
    if len(found) != 1 or found[0]["day_after"]:
        return {}
    return {"text": user_input, "span": list(found[0].span())}


def _record(state: "Optional[Mapping[str, Any]]") -> "Optional[tuple[str, int, int]]":
    """``(text, start, end)`` of the record, checked: it comes from a store."""
    rec = state.get(DATE_RESUME_STATE_KEY) if isinstance(state, Mapping) else None
    if not isinstance(rec, Mapping):
        return None
    text, span = rec.get("text"), rec.get("span")
    if not isinstance(text, str) or len(text) > MAX_REQUEST_CHARS:
        return None
    if not isinstance(span, (list, tuple)) or len(span) != 2 or not all(map(is_count, span)):
        return None
    start, end = span
    return (text, start, end) if start < end <= len(text) else None


def resumed_request(state: "Optional[Mapping[str, Any]]", text: Any, *, today: date, proactive: bool,
                    is_bare_tomorrow: "Callable[[str], bool]",
                    date_mentions: "Callable[[str, date], Iterable[Any]]") -> str:
    """The earlier request with this answer in the place of its "amanhã", or ``""``. Never raises.

    ``today`` is the contact's day. ``date_mentions(text, today)`` gives the days a text names. Only
    ``proactive=False`` reads the record: on a turn the agent opened, the text is not an answer."""
    record = _record(state)
    if proactive is not False or record is None or hold_is_live(state):
        return ""
    answer = str(text or "")
    if has_question_mark(answer) or not 1 <= len(answer.split()) <= MAX_ANSWER_WORDS:
        return ""
    try:
        if is_bare_tomorrow(answer) or len(set(date_mentions(answer, today))) != 1:
            return ""
    except Exception:      # noqa: BLE001 — an answer nobody can read resumes nothing
        return ""
    request, start, end = record
    return request[:start] + one_line(answer) + request[end:]


def trace_section(raw: Any) -> "dict[str, Any]":
    """The trace block of :data:`DATE_RESUME_TRACE_KEY`: a boolean, never the request."""
    return {"represented": True} if raw is True else {}
