"""A yes releases only what the contact has just read.

A proposal stays open while the contact asks something else. Two turns later the last thing on their
screen is another answer, and their "ok" is to that. So the state records which turn's reply SHOWED
the proposal last, and a yes releases it only when that was the last turn (:func:`shown`, the
``reproposed`` of :func:`~cogno_soma.holds.decision.decide_hold`). A turn that carries the proposal
shows it again, on a line of its own below the reply.

The order of a turn that carries a proposal:

1. the step computes the line, puts it in ``ctx.metadata[LINE_KEY]`` and marks the new state
   (:func:`stamp`), expecting its own reply to go out;
2. :func:`drop_confirmation_question` cuts the voice's own question about the same proposal, so the
   contact is asked once;
3. whoever delivers calls :func:`settle` when every other rule has run: it returns the line to put
   below the reply (:func:`place`), or, when the reply that goes out is another one, takes the mark
   back. It takes it back too when the reply asks something ELSE: nobody knows which of the two a "sim"
   answers. An unmarked proposal is shown again before it is executed, which is the safe side;
4. a message said outside a turn calls :func:`forget`.

**A proposal shown with a warning keeps it.** When the check of a text did not approve it, and you show it all
the same, the proposal says which part to look at. Mark its rows (:func:`mark_warned`) when you save them, and
the line that shows it again is the one with the warning (:func:`line_of`). Nothing is marked unless you do it.

The wording of the line is yours, and nothing here writes it.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Collection, Iterable, Mapping, MutableMapping, Optional, Sequence

from cogno_soma.holds._reading import (WARNED_KEY, call_parts, held_rows, is_count, questions_in,
                                       shown_with_a_warning)
from cogno_soma.holds.after_failure import strip_trailing_confirmation_asks
from cogno_soma.holds.decision import HELD_UNDELIVERED_KEY, REPROPOSED_TURN_KEY
from cogno_soma.holds.facts import CallFacts, Fold

__all__ = ["ADDED", "BLOCK", "LINE_KEY", "LINE_OUTCOMES", "REASONS", "SKIPPED", "TRACE_KEY", "UNMARKED", "WARNED_KEY",
           "asks_something_else", "delivered", "drop_confirmation_question", "forget", "formed_arguments", "line_of",
           "mark_warned", "names_something",
           "note", "place", "settle", "shown", "shown_again", "shown_with_a_warning", "stamp", "trace_section"]

logger = logging.getLogger(__name__)

#: ``ctx.metadata``: the line this turn owes the contact.
LINE_KEY = "_reproposal_line"
#: ``ctx.metadata``: what the turn did, for the trace. ``BLOCK`` is the block's name.
TRACE_KEY = "_hold_reproposal"
BLOCK = "hold_reproposal"

ADDED, SKIPPED = "added", "skipped"
#: The proposal was shown beside another question, so a yes does not release it: show it again alone.
UNMARKED = "unmarked"
#: Why a turn that carried a proposal did not show it. Closed.
REASONS = ("proactive",          # the agent opened the turn
           "persona_request",    # the contact asked for another persona
           "unnamed",            # the line would not name what is held
           "swapped",            # the reply that went out is not the step's
           "handoff")            # the turn ended by handing the conversation to a person
LINE_OUTCOMES = frozenset({ADDED, UNMARKED, *(f"{SKIPPED}:{reason}" for reason in REASONS)})


# ── the mark ──────────────────────────────────────────────────────────────────────────────────

def shown(state: "Optional[Mapping[str, Any]]", *, turn: "Optional[int]") -> bool:
    """Did the reply of ``turn``, the last turn the conversation counts, show the held proposal? Exact:
    a mark from an earlier turn is not one, and neither is a number that cannot be read."""
    mark = state.get(REPROPOSED_TURN_KEY) if isinstance(state, Mapping) else None
    return is_count(mark) and is_count(turn) and mark == turn


def stamp(new_state: "MutableMapping[str, Any]", *, turn: "Optional[int]") -> bool:
    """Mark in ``new_state`` that the reply of ``turn``, this one, shows the proposal, and take out the mark of an
    earlier one that never arrived (:data:`~cogno_soma.holds.decision.HELD_UNDELIVERED_KEY`). ``False``, and
    nothing written, when the number cannot be read."""
    if not is_count(turn):
        return False
    new_state[REPROPOSED_TURN_KEY] = turn
    new_state.pop(HELD_UNDELIVERED_KEY, None)
    return True


def forget(state: "Optional[Mapping[str, Any]]") -> "Optional[dict[str, Any]]":
    """A copy of the state without the mark, or ``None`` when it has none. For what the contact read
    AFTER the proposal without a recorded turn. The proposal stays; the next yes shows it again."""
    if not isinstance(state, Mapping) or REPROPOSED_TURN_KEY not in state:
        return None
    return {k: v for k, v in state.items() if k != REPROPOSED_TURN_KEY}


# ── the line ──────────────────────────────────────────────────────────────────────────────────

def formed_arguments(tool: str, args: Any, *, facts: CallFacts, shown: "Callable[[Any], str]",
                     inline: "Callable[[Any, str], str]") -> "dict[str, Any]":
    """The arguments of a held call as the line may show them: the recipient through ``shown`` (the form
    of a name) and the delivered text through ``inline(text, tool)`` (one bounded line of data, or
    nothing when it must not be repeated). Every other argument passes as it is, so your sentence has
    to be one that already shows them. What the two raise is raised."""
    out = dict(args) if isinstance(args, Mapping) else {}
    who, what = facts.recipient_name(tool), facts.delivered_text(tool)
    if who and who in out:
        out[who] = shown(out[who])
    if what and what in out:
        out[what] = inline(out[what], tool)
    return out


def names_something(what: str, *, unnamed: str) -> bool:
    """Does the sentence NAME what is held? ``unnamed`` is what your sentence says when it cannot ("this
    action"): a yes to that is not a yes to the call, so do not show the line."""
    said = str(what or "").strip()
    return bool(said) and said != unnamed


def mark_warned(rows: "Optional[Iterable[Any]]") -> "list[Any]":
    """The held rows, each one saying that its proposal was shown with a warning (:data:`WARNED_KEY`). Copies: save
    these. The mark goes where the row goes, a carried hold and the calls a yes confirms among them."""
    return [{**row, WARNED_KEY: True} if isinstance(row, Mapping) else row for row in rows or ()]


def line_of(held: Any, *, line: str, warned: str) -> str:
    """The line that shows what is ``held`` again: ``warned`` when its proposal was shown with a warning
    (:func:`shown_with_a_warning`), and else ``line``. With several held, one marked row is enough. A marked
    proposal with no ``warned`` line has none: the plain one would show it as if somebody had checked it."""
    return warned if shown_with_a_warning(held) else line


def place(reply: str, line: str) -> str:
    """The reply with the line below it, in a paragraph of its own. With no line, ``reply`` itself."""
    if not line:
        return reply
    body = str(reply or "").rstrip()
    return f"{body}\n\n{line}" if body else line


_WORDS = re.compile(r"[^\W\d_]+")
#: The voice's question may name nobody and still be about the proposal: it asks to GO ON, or points at
#: the pending object ("essa mensagem"). Read folded.
_CONTINUES_THE_PENDING = re.compile(
    r"\b(?:prosseguir|seguir|continuar)\b"
    r"|\b(?:essa|esta|esse|este)\s+(?:notificacao|mensagem|recado|envio|agendamento|marcacao)\b")


def _names_the_hold(question: str, line: str, fold: Fold, own_words: "Collection[str]",
                    openings: "Collection[str]" = ()) -> bool:
    """Does ``question`` have one of the proper nouns of ``line``: its capitalised words, folded, two
    letters or more, minus ``own_words``? The one of ``openings`` that the line starts with is not read."""
    yours = [openings] if isinstance(openings, str) else openings
    told = line[len(max((o for o in yours if o and line.startswith(o)), key=len, default="")):]
    names = {fold(w) for w in _WORDS.findall(told) if w[:1].isupper()}
    names = {n for n in names if len(n) >= 2 and n not in own_words}
    return not names.isdisjoint(fold(w) for w in _WORDS.findall(question))


def drop_confirmation_question(ctx: Any, *, fold: Fold, own_words: "Collection[str]",
                               openings: "Collection[str]" = ()) -> bool:
    """On a turn that shows the line, cut from the END of the voiced reply the confirmation question the
    VOICE wrote about the same proposal. ``True`` when it did.

    It is about the proposal when it names what the line names, or asks to go on with what is pending.
    Any other stays: it is an offer of the voice's own, about something else. ``own_words`` are the
    capitalised words of your line that are no name ("Ainda", "Posso"), folded. ``openings`` are the fixed
    beginnings of your lines, the one of the warning among them: a word there is yours, and the same word in what
    is held is read. A reply that is nothing
    but the question stays too: an empty one reads as one nobody voiced. Never raises."""
    try:
        meta, sr = getattr(ctx, "metadata", None), getattr(ctx, "superego_result", None)
        line = str(meta.get(LINE_KEY) or "") if isinstance(meta, Mapping) else ""
        if not line or sr is None:
            return False
        before = str(getattr(sr, "response", "") or "")
        after = strip_trailing_confirmation_asks(before)
        cut = before[len(after):]
        if not after.strip() or not (
                _names_the_hold(cut, line, fold, own_words, openings)
                or _CONTINUES_THE_PENDING.search(fold(cut))):
            return False
        sr.response = after
    except Exception as exc:      # noqa: BLE001 — the reply stays as it was
        logger.warning("hold_reproposal_question_drop_failed error=%s", type(exc).__name__)
        return False
    note(ctx, question_dropped=True)
    logger.info("hold_reproposal_question_dropped")
    return True


def delivered(reply: str, ctx: Any) -> str:
    """The reply with the line the turn owes, for a caller with no rule after the step (a bench, a
    command line). Any other caller uses :func:`settle`."""
    meta = getattr(ctx, "metadata", None)
    line = meta.get(LINE_KEY) if isinstance(meta, Mapping) else ""
    return place(reply, line if isinstance(line, str) else "")


def asks_something_else(reply: str, *, held: "Sequence[Any]", line: str) -> bool:
    """Is there a question in ``reply`` beside the one about the held proposal?

    With a ``line``, the line asks about the proposal and any question of the reply is another. With none,
    the reply itself is the proposal, and may ask once. A question inside the text that is held is part of
    that text, when the reply has it as it is. In doubt there is another: the proposal is then shown again
    alone, which costs one message."""
    said = str(reply or "")
    for call in held:
        for value in call_parts(call)[1].values():
            if isinstance(value, str) and questions_in(value):
                own = r"\s+".join(map(re.escape, value.split()))
                said = re.sub(rf"(^|[\"'«“‘:>*_\n])(\s*){own}", r"\1\2", said, count=1)
    return questions_in(said) > (0 if line else 1)


def settle(ctx: Any, reply: str, *, step_reply: str, voiced: bool,
           new_state: "MutableMapping[str, Any]", handoff_refused: bool) -> str:
    """At the end of a turn: the line to put below ``reply``, the text that goes out, or ``""``; and
    ``new_state`` left saying the truth about what the contact read.

    The mark and the line stay only when ``reply`` IS the step's (``step_reply``), somebody wrote it
    (``voiced``), and the turn did not end in a handoff. Otherwise the contact did not read the
    proposal, and the mark is taken back, also on the turn that created the hold. ``handoff_refused``
    says a handoff was asked for and nobody took the conversation: with the step's own reply delivered,
    that is no handoff.

    A reply that asks something else (:func:`asks_something_else`) keeps the line and loses the mark: their
    next "sim" may be to that question, so it shows the proposal again and does not release it. Never
    raises: in doubt there is no line and no mark."""
    try:
        meta = getattr(ctx, "metadata", None)
        line = meta.pop(LINE_KEY, "") if isinstance(meta, dict) else ""
        line = line if isinstance(line, str) else ""
        if not line and REPROPOSED_TURN_KEY not in new_state:
            return ""
        swapped = reply != step_reply or voiced is not True
        handoff = (getattr(ctx, "stop_reason", None) == "human_handoff"
                   or bool(getattr(ctx, "needs_handoff", False)))
        if handoff and (swapped or handoff_refused is not True):
            reason = "handoff"
        else:
            reason = "swapped" if swapped else ""
        beside = not reason and asks_something_else(reply, held=held_rows(new_state), line=line)
        outcome = f"{SKIPPED}:{reason}" if reason else UNMARKED if beside else ADDED
        if outcome != ADDED:
            new_state.pop(REPROPOSED_TURN_KEY, None)
        if line:
            note(ctx, line=outcome)
        if line or outcome != ADDED:
            logger.info("hold_reproposal outcome=%s", outcome)
        return "" if reason else line
    except Exception as exc:      # noqa: BLE001 — see the docstring
        logger.warning("hold_reproposal_failed error=%s", type(exc).__name__)
        new_state.pop(REPROPOSED_TURN_KEY, None)
        return ""


# ── the trace ─────────────────────────────────────────────────────────────────────────────────

def note(ctx: Any, **fields: Any) -> None:
    """Add ``fields`` to this turn's :data:`TRACE_KEY`."""
    meta = getattr(ctx, "metadata", None)
    if isinstance(meta, dict):
        old = meta.get(TRACE_KEY)
        meta[TRACE_KEY] = {**(old if isinstance(old, Mapping) else {}), **fields}


def shown_again(ctx: Any) -> bool:
    """Did this turn end by showing the held proposal again, in place of a reply? Whoever does that notes
    ``shown_again=True``."""
    meta = getattr(ctx, "metadata", None)
    raw = meta.get(TRACE_KEY) if isinstance(meta, Mapping) else None
    return isinstance(raw, Mapping) and raw.get("shown_again") is True


def trace_section(raw: Any) -> "dict[str, Any]":
    """The trace block of :data:`TRACE_KEY`: ``line`` (one of :data:`LINE_OUTCOMES`) and the booleans
    ``yes_held_back`` (a yes that did not release, because the proposal was not in front),
    ``shown_again`` and ``question_dropped``. Never a text."""
    if not isinstance(raw, Mapping):
        return {}
    line = raw.get("line")
    out: "dict[str, Any]" = {"line": line} if isinstance(line, str) and line in LINE_OUTCOMES else {}
    out.update({k: True for k in ("yes_held_back", "shown_again", "question_dropped")
                if raw.get(k) is True})
    return out
