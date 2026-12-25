"""Asking the contact whether it helped, and reading the answer.

A short question is appended BY CODE to the reply that closes a conversation, and the contact's next
message, when it is nothing but an answer, is recorded without running a turn. This module decides
when to ask, reads the answer, and keeps the day's ledger in the session's state. The I/O is the
host's: the question's words, the store the answer goes to, the two switches.

**When it asks** (:meth:`ClosingQuestion.should_ask`), all of:

* the turn CLOSES something: a social goodbye after a completed goal, or a turn that just committed
  a write. A turn that only answered a read does not: there are many of those in a conversation;
* the contact's day is resolved without a human, by the rule the host's own indicator uses;
* nobody asked this contact in the last ``cap_seconds``;
* the reply does not already end with a question, nothing is held for confirmation, the contact wrote
  first, and the persona is not one of the ``admin_ids`` (whose turns are not the service that is
  being measured).

Anything that cannot be read is a reason not to ask.

**Where a measure comes from** (:func:`day_satisfaction`), in a fixed order: a REACTION on the
agent's message, else the answer to the question, else what the model read in the contact's words.
The third is computed by the reader and never stored as if the contact had said it.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Collection, Mapping, Optional, Sequence

from cogno_soma.dialogue._reading import (Fold, positive_int, positive_seconds, required_names,
                                          seconds, text)

__all__ = ["NEGATIVE", "NO_SOURCE", "POSITIVE", "QUESTION", "REACTION", "SENTIMENT", "SOURCES",
           "STATE_KEY", "ClosingQuestion", "DayTurn", "Outcomes", "day_satisfaction", "emoji_form",
           "enabled", "ends_with_a_question", "question_for"]

logger = logging.getLogger(__name__)

#: The key this module owns in the state the host saves per session. Absent: never switched on.
STATE_KEY = "_satisfaction"

#: Where a measure came from, a closed alphabet. ``""`` is "nothing measured".
REACTION = "reaction"
QUESTION = "question"
SENTIMENT = "sentiment"
NO_SOURCE = ""
SOURCES: "tuple[str, ...]" = (REACTION, QUESTION, SENTIMENT, NO_SOURCE)

#: The closed lexicon of an answer (pt, en, es), folded. The WHOLE message has to be one of these:
#: "yes, but..." is a turn.
POSITIVE: "frozenset[str]" = frozenset({
    "\N{THUMBS UP SIGN}", "sim", "ajudou", "sim ajudou", "ajudou sim",
    "yes", "it helped", "helped", "yes it helped",
    "si", "me ayudo", "ayudo", "si me ayudo"})
NEGATIVE: "frozenset[str]" = frozenset({
    "\N{THUMBS DOWN SIGN}", "nao", "nao ajudou", "nao me ajudou",
    "no", "it did not help", "didn't help", "did not help", "no it didn't",
    "no me ayudo", "no ayudo"})

_EMOJI_DRESS = re.compile("[\U0001F3FB-\U0001F3FF\ufe0f]")
_OPENING = ".!,;:…¡¿"
_CLOSING = ".!,;:…"


def enabled(*, deployment: Any, tenant: Any) -> bool:
    """Both switches on. Each is a value the host already read, and only the literal ``True`` is on:
    a text such as ``"false"`` in a tenant's settings turns nothing on."""
    return deployment is True and tenant is True


def emoji_form(value: str) -> str:
    """The text without emoji skin tones and variation selectors, so that one emoji has one
    spelling. Read a reaction through it too, or it counts on one path and not on the other."""
    return _EMOJI_DRESS.sub("", text(value))


def question_for(language: str, questions: "Mapping[str, str]", *, fallback: str) -> str:
    """The question in the language family of the reply (``pt-BR`` reads ``pt``), else the one of
    ``fallback``. The words are the host's; ``KeyError`` when ``fallback`` has none."""
    family = text(language).split("-", 1)[0].lower()
    return questions[family] if family in questions else questions[fallback]


def ends_with_a_question(reply: str) -> bool:
    """Does the reply already ask something at its end? Two questions in one message get one "yes",
    and nobody knows to which."""
    return text(reply).rstrip().rstrip("\"'”»)").endswith("?")


@dataclass(frozen=True)
class DayTurn:
    """One turn of the contact's day, in order: was it a task, and how did it end."""

    order: int
    task: bool
    outcome: str


@dataclass(frozen=True)
class Outcomes:
    """How the host classifies a finished turn. The same functions its indicators use, so that "we
    asked because it was resolved" and "we counted it resolved" are one rule.

    ``committed`` is the outcome of a turn that committed a write. ``turn_outcome`` and
    ``is_task_turn`` read the host's own record of a turn. ``day_resolved`` says, of the
    :class:`DayTurn` rows of one day, whether it was resolved without a human."""

    committed: str
    turn_outcome: "Callable[[Any], str]"
    is_task_turn: "Callable[[Any], bool]"
    day_resolved: "Callable[[Sequence[DayTurn]], bool]"


@dataclass(frozen=True)
class ClosingQuestion:
    """The closing question of one deployment. Every field is required.

    ``cap_seconds`` is the shortest time between two questions to the same session. ``max_day_turns``
    bounds the ledger of a day. ``admin_ids`` are the personas whose turns are never measured.

    ``state`` is, everywhere below, the dict the host saves per session. ``ValueError`` for a limit
    that is not above zero, and for ``admin_ids`` that are no collection of names."""

    fold: Fold
    outcomes: Outcomes
    admin_ids: "Collection[str]"
    cap_seconds: float
    max_day_turns: int

    def __post_init__(self) -> None:
        positive_seconds(self.cap_seconds, "cap_seconds")
        positive_int(self.max_day_turns, "max_day_turns")
        object.__setattr__(self, "admin_ids", frozenset(
            name.strip().upper() for name in required_names(self.admin_ids, "admin_ids")))

    # ── the answer ─────────────────────────────────────────────────────────────────────────

    def answer_of(self, message: str) -> Optional[int]:
        """``+1`` or ``-1`` when the WHOLE message is an answer of the lexicon, else ``None``."""
        folded = self._fold(message)
        if folded in POSITIVE:
            return 1
        return -1 if folded in NEGATIVE else None

    def _fold(self, message: str) -> str:
        """The deployment's fold, the punctuation at the two ends off, a comma inside read as a
        space. Not ``punctuation=True``: the lexicon holds an emoji and an apostrophe."""
        folded = self.fold(emoji_form(message), apostrophes=True)
        start, end = 0, len(folded)
        while end and (folded[end - 1].isspace() or folded[end - 1] in _CLOSING):
            end -= 1
        while start < end and (folded[start].isspace() or folded[start] in _OPENING):
            start += 1
        return " ".join(folded[start:end].replace(",", " ").split())

    def pending_answer(self, state: Any, *, day: date, message: str
                       ) -> "Optional[tuple[dict[str, Any], int]]":
        """``(the pending question, the answer)`` when one was asked TODAY and this message answers
        it. ``None`` is an ordinary turn, and :meth:`after_turn` then drops the question: only the
        NEXT message answers it."""
        pending = self._entry(state, day)["pending"]
        value = self.answer_of(message) if pending else None
        return None if value is None else (dict(pending), value)

    def consume(self, state: Any, *, day: date) -> "dict[str, Any]":
        """The entry for :data:`STATE_KEY` once the question was answered. The day's turns and the
        cap stay."""
        return {**self._entry(state, day), "pending": None}

    @staticmethod
    def drop_pending(state: Any) -> "dict[str, Any]":
        """A copy of the state in which no question is pending, and nothing else has changed.

        For whatever is said to the contact OUTSIDE a turn: an alert, a reminder, a colleague's
        message. The "yes" that follows answers that, and must not be recorded as satisfaction."""
        new = dict(state) if isinstance(state, Mapping) else {}
        entry = new.get(STATE_KEY)
        if isinstance(entry, Mapping) and entry.get("pending"):
            new[STATE_KEY] = {**entry, "pending": None}
        return new

    # ── the question ───────────────────────────────────────────────────────────────────────

    def should_ask(self, ctx: Any, state: Any, *, day: date, now: Any, reply: str, proactive: Any,
                   persona_id: Any, awaiting_confirmation: Any, this_outcome: str = "",
                   ask_after_a_full_ledger: bool = False,
                   ask_for_an_unnamed_persona: bool = False) -> bool:
        """Does this turn's reply get the question? See the module. The switches are the caller's
        (:func:`enabled`), and so is the text.

        ``this_outcome`` is ``outcomes.turn_outcome`` of THIS turn. When it is
        ``outcomes.committed`` the turn closes a task, and the day is read with this turn in it,
        since :meth:`after_turn` has not written it yet. Left out, only a goodbye asks.

        ``proactive`` and ``awaiting_confirmation`` have to be the literal ``False``: anything else
        is a turn that may be waiting for a "yes" of another kind.

        It never raises: a failure to read is a turn that does not ask, and a WARNING. Two refusals
        can be switched off, each by its name:

        * ``ask_after_a_full_ledger``: a day with ``max_day_turns`` turns on record may have lost
          its first ones, and with them the turn a person took over;
        * ``ask_for_an_unnamed_persona``: with no ``persona_id`` nobody can say that this is not one
          of the ``admin_ids``."""
        try:
            if proactive is not False or awaiting_confirmation is not False:
                return False
            if not text(reply).strip() or ends_with_a_question(reply):
                return False
            if getattr(getattr(ctx, "ego_result", None), "pending_confirmation", None):
                return False
            closes_a_task = bool(this_outcome) and this_outcome == self.outcomes.committed
            if not closes_a_task and not self._says_goodbye(ctx):
                return False
            who = text(persona_id).strip().upper()
            if who in self.admin_ids or (not who and ask_for_an_unnamed_persona is not True):
                return False
            entry = self._entry(state, day)
            if not self._cap_is_over(entry["asked_at"], now):
                return False
            turns = entry["turns"]
            if len(turns) >= self.max_day_turns and ask_after_a_full_ledger is not True:
                return False
            rows = [DayTurn(order=n, task=bool(task), outcome=text(outcome))
                    for n, (task, outcome) in enumerate(turns)]
            if closes_a_task:
                rows.append(DayTurn(order=len(rows), task=True, outcome=self.outcomes.committed))
            return self.outcomes.day_resolved(rows) is True
        except Exception as exc:      # noqa: BLE001 - the reply is written: it goes out unchanged
            logger.warning("closing_question_unread error=%s", type(exc).__name__)
            return False

    @staticmethod
    def _says_goodbye(ctx: Any) -> bool:
        intent = getattr(getattr(ctx, "intent", None), "intent_class", "")
        status = getattr(getattr(ctx, "id_result", None), "goal_status", "")
        return bool(intent == "SOCIAL" and status == "COMPLETED")

    def _cap_is_over(self, asked_at: Any, now: Any) -> bool:
        """Never asked, or asked ``cap_seconds`` ago or more. A stamp that is there and is no
        instant, or no clock, is "cannot tell", so no."""
        clock = seconds(now)
        if not clock:
            return False
        return asked_at is None or (seconds(asked_at) > 0
                                    and clock - seconds(asked_at) >= self.cap_seconds)

    def after_turn(self, state: Any, *, day: date, record: Any, asked: bool, now: Any,
                   turn_n: int) -> "dict[str, Any]":
        """The entry for :data:`STATE_KEY` after this turn: its outcome in the day's ledger, and the
        question pending when it was just ``asked``, or dropped when it was not.

        ``record`` is what ``outcomes`` reads. A stamp of the last question that cannot be read
        becomes ``now``, so that the cap runs again from here instead of holding for ever.

        ``ValueError`` when the question was asked and ``now`` is no instant: a question with no
        stamp would be asked again on the next turn."""
        clock = seconds(now)
        if asked and not clock:
            raise ValueError("now: the instant of a question that was asked, in epoch seconds")
        entry = self._entry(state, day)
        turns = [*entry["turns"], [bool(self.outcomes.is_task_turn(record)),
                                   self.outcomes.turn_outcome(record)]]
        entry["turns"] = turns[-self.max_day_turns:]
        entry["pending"] = {"day": day.isoformat(), "turn_n": int(turn_n)} if asked else None
        unreadable = entry["asked_at"] is not None and not seconds(entry["asked_at"])
        if asked or (unreadable and clock):
            entry["asked_at"] = clock
        return entry

    @staticmethod
    def _entry(state: Any, day: date) -> "dict[str, Any]":
        """This session's record for ``day``. A new day keeps only ``asked_at``, because the cap is
        a span of time and not a date, and starts its turns afresh."""
        raw = state.get(STATE_KEY) if isinstance(state, Mapping) else None
        raw = raw if isinstance(raw, Mapping) else {}
        entry: "dict[str, Any]" = {"day": day.isoformat(), "turns": [], "pending": None,
                                   "asked_at": raw.get("asked_at")}
        if raw.get("day") == entry["day"]:
            turns, pending = raw.get("turns"), raw.get("pending")
            if isinstance(turns, list):
                entry["turns"] = [list(turn) for turn in turns
                                  if isinstance(turn, (list, tuple)) and len(turn) == 2]
            entry["pending"] = pending if isinstance(pending, Mapping) else None
        return entry


def day_satisfaction(*, reactions: "Sequence[int]", answers: "Sequence[int]",
                     valences: "Sequence[float]", negative_at_most: float,
                     positive_at_least: float) -> "tuple[str, Optional[int]]":
    """``(source, value)`` for one contact on one day: a reaction, else an answer to the question,
    else the sentiment of the day's turns, else ``("", None)``. Of several measures of one source,
    the LAST: the contact's latest word.

    The sentiment is ``-1`` when any turn is at ``negative_at_most`` or under, else ``+1`` when any
    is at ``positive_at_least`` or over, else ``0``. A valence that is no finite number was not
    measured, and takes no part."""
    if reactions:
        return REACTION, reactions[-1]
    if answers:
        return QUESTION, answers[-1]
    read = [value for value in valences if isinstance(value, float) and math.isfinite(value)
            or isinstance(value, int)]
    if not read:
        return NO_SOURCE, None
    if any(value <= negative_at_most for value in read):
        return SENTIMENT, -1
    return SENTIMENT, int(any(value >= positive_at_least for value in read))
