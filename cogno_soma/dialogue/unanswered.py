"""How a turn ended when it did nothing for the person, and when one more alert about it is too many.

A turn that completes is not always one that helped: it may have refused, sent the person somewhere else,
given up, said nothing, or told them to go and find somebody of the staff. An application that wants to
hear about those has to say which is which, and then not ring ten times for one of them.

* :func:`classify` puts how the turn ended (:class:`TurnEnd`) beside what the application knows about it,
  and gives one of :data:`KINDS`, or ``None`` when the turn did something for the person.
* :func:`case_ref`, :func:`untold_ref` and :func:`day_ref` are the keys of a ledger the application
  keeps, :func:`why_hold_back` reads it before an alert goes out, and :func:`day_sum` counts a day.

**The keys are stored.** A line of yesterday has to be read tomorrow, so neither they nor the words of
:data:`KINDS` change. The person is in them as the digest the application gives, never as a contact.

**Booked first, told after.** The application writes the line of its own alert, then reads the ledger with
that line in it. Of two that see each other the first booked goes out, so that one of them always does.

What belongs to the application comes in: its stop reasons (:class:`StopFamilies`), whether the message
was a piece of work, whether the reply asks for somebody of the staff, how often an alert may repeat and how
many an hour may have. Pure: no store, no clock and no log, and no sentence a person reads.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Collection, Optional

from cogno_soma.dialogue._reading import Fold, positive_int, required_names, single_words
from cogno_soma.dialogue._reading import text as as_text
from cogno_soma.dialogue.sent_elsewhere import sends_elsewhere

__all__ = ["AGAIN", "CAP", "DEFLECTED", "GAVE_UP", "KINDS", "REFUSED", "SILENCE", "TEAM_NEEDED", "DaySum",
           "Line", "StopFamilies", "TurnEnd", "case_ref", "classify", "day_ref", "day_sum", "untold_ref",
           "why_hold_back"]

#: The five ways of ending with no useful answer. STORED: the first part of a :func:`case_ref` is one of them.
REFUSED, DEFLECTED, GAVE_UP, SILENCE, TEAM_NEEDED = KINDS = (
    "refused", "deflected", "gave_up", "silence", "team_needed")


# ── how the turn ended ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class TurnEnd:
    """What a finished turn left, as the application reads it off its own reply.

    ``text`` is what the person gets, and it is not in the repr. ``stop`` is the stop reason.
    ``did_something``: an action was committed, or a confirmation is asked for. ``refused_by_shape``: an
    answer was written and its shape had it replaced by the refusal, while the turn says that it
    completed; only the literal ``True`` counts. ``handed_over``: the turn asked for another agent.
    ``others``: the names of the other agents, by name and with no default: ``()`` when there is none."""

    text: str = field(repr=False)
    stop: str = ""
    did_something: bool = False
    refused_by_shape: bool = False
    handed_over: bool = False
    others: "Collection[str]" = field(kw_only=True)


@dataclass(frozen=True)
class StopFamilies:
    """The stop reasons of the application, told apart. Every field is required, an empty set is an answer,
    and ``ValueError`` for one that is no collection of names. A reason of no family is an ordinary turn.

    * ``nothing``: there is nothing to tell (the company is closed, an emoji was acknowledged).
    * ``own_answer``: the application answered with a text of its own.
    * ``mute``: a group hears nothing of it.
    * ``refusal``: the subject is not one we help with.
    * ``gave_up``: we tried, and there is no result.
    * ``calls_a_person``: somebody of the staff is called, which cannot be done in a group."""

    nothing: "Collection[str]"
    own_answer: "Collection[str]"
    mute: "Collection[str]"
    refusal: "Collection[str]"
    gave_up: "Collection[str]"
    calls_a_person: "Collection[str]"

    def __post_init__(self) -> None:
        for family in fields(self):
            object.__setattr__(self, family.name,
                               required_names(getattr(self, family.name), family.name))


def classify(end: TurnEnd, *, looks_like_work: bool, asks_for_a_person: bool, in_group: bool,
             stops: StopFamilies, fold: Fold, group_words: "Collection[str]", failed: bool = False,
             own_answer: bool = False) -> "Optional[str]":
    """One of :data:`KINDS`, or ``None`` when the turn did something for the person. **The order is the
    rule**: what was done comes first, and an answer of the application's own is useful unless it is one that
    sends them to the staff, or one that says it could not be done now.

    ``looks_like_work``: the message asked for something. Only then is the reply read with
    :func:`~cogno_soma.dialogue.sent_elsewhere.sends_elsewhere`, which takes ``fold`` and
    ``group_words``. ``asks_for_a_person``: the reply tells them to talk to the staff. ``in_group``: the
    turn was in a group. ``failed``: the reply says that the application could not do its part now.
    ``own_answer``: what the person reads is a text of the application, whatever the stop says."""
    room = single_words(group_words, "group_words", fold=fold)
    if end.did_something:
        return None
    stop = as_text(end.stop)
    if stop in stops.nothing:
        return None
    if asks_for_a_person:
        return TEAM_NEEDED
    if failed:
        return GAVE_UP
    if stop in stops.own_answer or own_answer:
        return None
    if not (isinstance(end.text, str) and end.text.strip()) or (in_group and stop in stops.mute):
        return SILENCE
    if stop in stops.refusal or end.refused_by_shape is True:
        return REFUSED
    # In private a stop that a group hears nothing of has a sentence: a limit was reached, and nothing was done.
    if stop in stops.gave_up or stop in stops.mute or (in_group and stop in stops.calls_a_person):
        return GAVE_UP
    if end.handed_over or (looks_like_work and sends_elsewhere(end.text, end.others, fold=fold,
                                                               group_words=room)):
        return DEFLECTED
    return None


# ── the ledger ─────────────────────────────────────────────────────────────────────────────

#: Why a case is written down and not told: told a moment ago, or too many alerts in the hour.
AGAIN, CAP = "again", "cap"
_DAY = "day"
_HOUR = dt.timedelta(hours=1)


@dataclass(frozen=True)
class Line:
    """One line of the ledger, as these rules read it: its key, its number (a line booked later has a higher
    one), when it was booked, who it is about (not in the repr) and the day it is of.

    The number and the hour have no default: with no number no line is before another, and with no hour a line
    holds nothing back. ``at=None`` is a line whose hour nobody knows. :func:`day_sum` reads the last two."""

    ref: str
    id: int
    at: "Optional[dt.datetime]"
    contact: str = field(default="", repr=False)
    day: str = ""


def case_ref(kind: str, digest: str, now: dt.datetime, every_minutes: int) -> str:
    """The key of one alert: the kind, the digest of who it is about (never the contact) and the window of
    ``every_minutes`` that ``now`` is in. STORED.

    ``ValueError`` for what would make a key that :func:`why_hold_back` does not know as an alert, or one that
    many people share: a ``kind`` out of :data:`KINDS`, a ``digest`` that is empty or has a colon in it, and an
    ``every_minutes`` that is no ``int`` of 1 or more. No part of the digest is in the error."""
    if kind not in KINDS:
        raise ValueError(f"kind: one of {', '.join(KINDS)}")
    if not isinstance(digest, str) or not digest or ":" in digest:
        raise ValueError("digest: the digest of a person, with no colon in it")
    return f"{kind}:{digest}:{int(now.timestamp()) // (positive_int(every_minutes, 'every_minutes') * 60)}"


def untold_ref(ref: str, reason: str) -> str:
    """The key of a case that nobody is told about: the ``ref`` it would have had, and why. It is not a
    booking: it takes no window, and what is done to the alert it repeats does not touch it. STORED."""
    return f"{ref}:{reason}"


def day_ref(day: str) -> str:
    """The key of the summary of ``day``, which is no case. STORED."""
    return f"{_DAY}:{day}"


def _booking(ref: str) -> "Optional[tuple[str, str]]":
    """The kind and the digest of a line that books an alert, or ``None`` for any other line."""
    parts = ref.split(":")
    return (parts[0], parts[1]) if len(parts) == 3 and parts[0] in KINDS else None


def why_hold_back(lines: "Iterable[Line]", mine: str, *, now: dt.datetime, every_minutes: int,
                  per_hour: int) -> str:
    """:data:`AGAIN`, :data:`CAP`, or ``""`` when the alert booked as ``mine`` is to be sent.

    A window has edges, and the same person at 10:59 and 11:01 is ONE alert: what counts is how long ago
    the other one was booked, on either side of ``now``, and not the window it fell in. ``per_hour`` is how
    many alerts any hour may have, of every person and every kind together. ``ValueError`` for either limit
    that is no ``int`` of 1 or more: NaN and an infinity would hold nothing back.

    The hours of ``lines`` and ``now`` have all a time zone, or none has."""
    repeats = dt.timedelta(minutes=positive_int(every_minutes, "every_minutes"))
    most = positive_int(per_hour, "per_hour")
    booked = [(line, line.at) for line in lines if line.at is not None and _booking(line.ref)]
    my_id = next((line.id for line, _ in booked if line.ref == mine), None)
    earlier = [(line, at) for line, at in booked
               if line.ref != mine and (my_id is None or line.id < my_id)]
    if any(_booking(line.ref) == _booking(mine) and abs(now - at) < repeats
           for line, at in earlier):
        return AGAIN
    return CAP if sum(abs(now - at) < _HOUR for _, at in earlier) >= most else ""


@dataclass(frozen=True)
class DaySum:
    """A day: the messages with no useful answer, the people who wrote them, and how many of each kind."""

    messages: int
    people: int
    by_kind: "Mapping[str, int]"


def day_sum(lines: "Iterable[Line]", day: str) -> DaySum:
    """The cases of ``day``, told or not. The line of a day's own summary is not a case."""
    cases: "list[tuple[Any, str]]" = [(line.ref.split(":", 1)[0], line.contact) for line in lines
                                      if line.day == day]
    cases = [case for case in cases if case[0] in KINDS]
    return DaySum(len(cases), len({contact for _, contact in cases}),
                  {kind: sum(case[0] == kind for case in cases) for kind in KINDS})
