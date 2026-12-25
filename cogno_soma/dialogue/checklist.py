"""What an agent still has to find out from a contact, as a CHECKLIST with per-contact state.

Prose in a prompt ("on first contact, find out which plan they have") can only be injected and hoped
for. A checklist can be *pending*: the host knows WHICH item is missing, says only that, and goes on
saying it until the contact answers.

**How an item closes.** No tool call and no report from the model. The markers of an item match the
AGENT'S reply: a reply that carries one asked the question, which ARMS the item. The contact's next
message answers it, which CLOSES it. The detection is a heuristic, and every rule here makes it miss
in one direction, towards asking again: an item closed by a message that was no answer is a fact
nobody said, and nothing later can recover from it.

What therefore closes nothing:

* a bare acknowledgement ("ok", an emoji, an empty turn);
* a request for somebody else ("put me through to ...", :meth:`Checklist.advance`,
  ``explicit_request``);
* a message after a reply that asked nothing, when the only marker in that reply is the SUBJECT of
  the checklist (:meth:`Checklist.topic_markers`).

**Passes.** A finished checklist is the record of one visit. When the contact comes back it starts
over, and so does an unfinished one left alone for too long (:meth:`Checklist.restarts_now`, the one
definition of "does this turn start over"). ``cycle`` counts the passes.

**What is stored.** The number of the turn that answered, never the answer. An item whose owner set
:data:`KEEP_ANSWER_KEY` to the JSON ``true`` also keeps the contact's words, cut, until the
permission is withdrawn or the next pass begins.

:class:`Checklist` holds what belongs to the deployment: the fold and the limits, all required. The
state is a plain dict that survives JSON, and the caller persists it. No I/O, no model and no clock:
``now`` is an argument.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Collection, Iterable, Optional

from cogno_anima.security.prompt_guard import defang_structure

from cogno_soma.dialogue._reading import (Fold, count, positive_int, positive_seconds,
                                          required_names, seconds, text)

__all__ = ["BARE_ACKS", "GENERIC_WORDS", "KEEP_ANSWER_KEY", "LAST_REPLY_BY_PERSONA_KEY",
           "MIN_ANSWER_MARKER_CHARS", "MIN_MARKER_CHARS", "Checklist", "ChecklistItem",
           "is_new_session", "non_boolean_keep_answers", "one_line", "remember_reply",
           "remembered_reply", "render_block"]

logger = logging.getLogger(__name__)

#: The key of an item, as its owner declares it, that lets the contact's own words be stored as the
#: answer. Only the JSON ``true`` turns it on: ``1`` and ``"true"`` do not. A switch that opens a
#: store of personal data is not flipped by a slip of typing. :func:`non_boolean_keep_answers` lets
#: a form refuse such a value when it is saved, instead of having it ignored later.
KEEP_ANSWER_KEY = "keep_answer"

#: Where a session keeps, per persona, the last reply that persona sent (:func:`remember_reply`). In
#: a session with several agents "the last reply" and "the last reply of THIS one" are different
#: sentences, and an item is armed by the question of its own agent.
LAST_REPLY_BY_PERSONA_KEY = "last_reply_by_persona"

#: The shortest word a fallback marker is built from. Shorter ones are generic by length alone.
MIN_MARKER_CHARS = 5

#: The shortest marker that counts when it is matched against the CONTACT'S words
#: (:meth:`Checklist.handoff_answer`). A marker matches as a SUBSTRING, and a two-letter one is
#: inside half the words of a sentence. In the agent's reply the same marker only arms the item.
MIN_ANSWER_MARKER_CHARS = 5

#: Portuguese words that pass :data:`MIN_MARKER_CHARS` and still identify no question. Folded.
GENERIC_WORDS: "frozenset[str]" = frozenset({
    "pessoa", "cliente", "contato", "sobre", "quais", "quando", "estao", "ainda", "antes",
    "depois"})

#: Portuguese acknowledgements, folded. Only words that cannot be the answer to anything: a real
#: answer taken for one costs a second question, and one of these taken for an answer closes an item
#: with nothing.
BARE_ACKS: "frozenset[str]" = frozenset({
    "sim", "ok", "okay", "blz", "beleza", "certo", "claro", "isso", "nao", "uhum", "aham",
    "obrigado", "obrigada", "vlw", "valeu", "bom", "boa", "perfeito", "entendi", "ta"})


@dataclass(frozen=True)
class ChecklistItem:
    """One thing to find out. ``markers`` match the AGENT'S reply; ``keep_answer`` is
    :data:`KEEP_ANSWER_KEY`."""

    id: str
    ask: str
    markers: "tuple[str, ...]" = ()
    keep_answer: bool = False


def is_new_session(*, turn: Any) -> bool:
    """Is this the FIRST turn of a conversation? ``SessionRunner`` counts the turns inside the state
    it is given, so a session the store has never seen arrives as turn 1 and no later turn of it
    can. ``0`` is a caller that has no turn number, which is no evidence of anything."""
    return count(turn) == 1


def non_boolean_keep_answers(raw: Any) -> "tuple[str, ...]":
    """The ids, in one declared list, whose :data:`KEEP_ANSWER_KEY` is there and is no boolean.

    :meth:`Checklist.parse_items` reads such a value as OFF, the safe side while a turn runs and a
    silent one while a form is saved. Only the SHAPE of that key is judged here."""
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(text(entry.get("id")) or "?" for entry in raw
                 if isinstance(entry, dict) and KEEP_ANSWER_KEY in entry
                 and not isinstance(entry[KEEP_ANSWER_KEY], bool))


def remembered_reply(book: Any, persona_id: str) -> Optional[str]:
    """That persona's last reply out of :data:`LAST_REPLY_BY_PERSONA_KEY`.

    ``None`` is "there is no such map", and the caller does what it did before it kept one. ``""``
    is a map that says this persona has not spoken yet, and it arms nothing."""
    if not isinstance(book, dict):
        return None
    found = book.get(str(persona_id))
    return found if isinstance(found, str) else ""


def remember_reply(book: Any, persona_id: str, reply: str, *, limit: int) -> "dict[str, str]":
    """A copy of the map with this persona's reply on record, the oldest out past ``limit``.

    ``ValueError`` when ``limit`` is not an ``int`` of 1 or more."""
    limit = positive_int(limit, "limit")
    who = str(persona_id)
    out = {key: value for key, value in book.items()
           if isinstance(key, str) and isinstance(value, str) and key != who} \
        if isinstance(book, dict) else {}
    out[who] = text(reply)
    while len(out) > limit:
        out.pop(next(iter(out)))
    return out


def one_line(ask: str) -> str:
    """A question as one line of a prompt: its line breaks are spaces, and the markers, the fences
    and the headers that ``cogno-anima`` reserves are defused."""
    return defang_structure(" ".join(ask.split()))


def render_block(pending: "Iterable[ChecklistItem]", *, opening: str,
                 guard: "Callable[[str], str]" = one_line) -> str:
    """The section of a prompt that says what is still missing, or ``""`` when nothing is.

    ``opening`` is the host's own text, heading included: how hard the rule is and what else the
    agent may ask are product decisions. The questions follow it, one per line.

    ``guard`` is what each question goes through first. With the default a question cannot open a
    section, or a fence, of the prompt it is rendered into. ``guard=str`` writes it as it was typed:
    unsafe where the questions are written by somebody who may not write the prompt."""
    lines = [f"- {guard(item.ask)}" for item in pending]
    return "\n".join([opening, *lines]) if lines else ""


@dataclass(frozen=True)
class Checklist:
    """The checklists of one deployment. Every limit is required, and none has a value of ours.

    ``fold``
        How words are compared. It has to strip accents and take ``punctuation=True``.
    ``max_items``, ``max_markers``, ``max_ask_chars``, ``max_key_chars``
        What :meth:`parse_items` accepts from a declared list: items, markers per item, the length
        of a question, and the length of an id or a marker. A question over it is cut. An id or a
        marker over it is dropped: half a marker matches more than the whole.
    ``max_answer_chars``
        How much of an answer is kept, for an item that keeps it.
    ``expires_after``
        Seconds an untouched checklist stays alive. ``None`` is a checklist that never expires.
    ``ride_turns``
        Turns one pass may be asked for, before the host stops asking (:meth:`within_budget`).
    ``budgets``
        Passes that may spend all their turns and close nothing, before the asking stops for good.
    ``bare_acks``, ``generic_words``
        The two word lists, folded. Portuguese by default; a deployment in another language brings
        its own.

    ``ValueError`` for a limit that is not a whole number of 1 or more, or an ``expires_after`` that
    is neither ``None`` nor a finite number above zero, or a word list that is no collection of
    texts."""

    fold: Fold
    max_items: int
    max_markers: int
    max_ask_chars: int
    max_key_chars: int
    max_answer_chars: int
    expires_after: Optional[float]
    ride_turns: int
    budgets: int
    bare_acks: "Collection[str]" = BARE_ACKS
    generic_words: "Collection[str]" = GENERIC_WORDS

    def __post_init__(self) -> None:
        for limit in ("max_items", "max_markers", "max_ask_chars", "max_key_chars",
                      "max_answer_chars", "ride_turns", "budgets"):
            positive_int(getattr(self, limit), limit)
        if self.expires_after is not None:
            positive_seconds(self.expires_after, "expires_after")
        object.__setattr__(self, "bare_acks", required_names(self.bare_acks, "bare_acks"))
        object.__setattr__(self, "generic_words",
                           required_names(self.generic_words, "generic_words"))

    # ── what is declared ───────────────────────────────────────────────────────────────────

    def parse_items(self, raw: Any, *, role_keys: "Iterable[str]" = ()
                    ) -> "tuple[ChecklistItem, ...]":
        """A declared checklist, read tolerantly: a malformed row costs its owner the checklist, and
        never the contact a reply.

        ``raw`` is a flat list ``[{"id": ..., "ask": ..., "markers": [...]}]``, for everybody, or a
        dict of such lists by role. ``role_keys`` are the keys to try on that dict, in order. The
        host owns which roles there are and which one reads another's list; a reader none of whose
        keys is there has no checklist."""
        if isinstance(raw, dict):
            raw = next((raw[key] for key in role_keys if key in raw), ())
        if not isinstance(raw, (list, tuple)):
            return ()
        out: "dict[str, ChecklistItem]" = {}
        for entry in raw:
            if len(out) >= self.max_items:
                break
            if not isinstance(entry, dict):
                continue
            item_id = text(entry.get("id")).strip()
            ask = text(entry.get("ask")).strip()[:self.max_ask_chars]
            if not item_id or not ask or item_id in out or len(item_id) > self.max_key_chars:
                continue
            out[item_id] = ChecklistItem(id=item_id, ask=ask,
                                         markers=self._declared_markers(entry.get("markers")),
                                         keep_answer=entry.get(KEEP_ANSWER_KEY) is True)
        return tuple(out.values())

    def _declared_markers(self, raw: Any) -> "tuple[str, ...]":
        """The markers of one item, folded. One with no letter and no digit is dropped: folded, it
        is a space, which is in every reply."""
        out: "list[str]" = []
        for marker in raw if isinstance(raw, (list, tuple)) else ():
            if len(out) == self.max_markers:
                break
            if isinstance(marker, str) and len(marker) <= self.max_key_chars:
                folded = self._fold(marker)
                if folded.strip():
                    out.append(folded)
        return tuple(out)

    def default_markers(self, ask: str) -> "tuple[str, ...]":
        """Markers for an item declared without any: the three longest words of its question.

        Crude on purpose. It detects a reply that echoes the question and misses one that rewords
        it. It is there so that such an item closes sometimes instead of never."""
        words = [word for word in self._fold(ask).split()
                 if len(word) >= MIN_MARKER_CHARS and word not in self.generic_words]
        return tuple(sorted(words, key=len, reverse=True)[:3])

    def items_with_markers(self, items: "Iterable[ChecklistItem]") -> "tuple[ChecklistItem, ...]":
        """Every item with markers: the declared ones kept, the missing ones from
        :meth:`default_markers`."""
        return tuple(item if item.markers else
                     ChecklistItem(item.id, item.ask, self.default_markers(item.ask),
                                   keep_answer=item.keep_answer)
                     for item in items)

    def topic_markers(self, items: "Iterable[ChecklistItem]") -> "frozenset[str]":
        """The folded markers that identify NO ONE item: the SUBJECT of the checklist.

        A marker says "this item was asked" only while it belongs to the question of this item. One
        that also occurs in the question of ANOTHER item is what the whole list is about, and every
        reply on the subject carries it, the ones that ask nothing included. It does not take part
        in a match; an item with other markers still arms on those.

        The test is on the declared questions, so a subject word that no other question holds is
        not seen, and a list of one item has nothing to compare with."""
        items = tuple(items)
        asks = [self._fold(item.ask) for item in items]
        return frozenset(
            folded for pos, item in enumerate(items) for folded in map(self._fold, item.markers)
            if folded and any(folded in ask for other, ask in enumerate(asks) if other != pos))

    # ── the state ──────────────────────────────────────────────────────────────────────────

    def read_state(self, raw: Any) -> "dict[str, Any]":
        """A well-formed state out of whatever was stored. Every field a caller may read is here:

        * ``asked``, ``answered``: item id to turn number. A value that is no count reads as ``0``,
          "on a turn nobody knows", so a text left there by mistake reaches no reader.
        * ``pending``: the id of the armed item, or ``None``.
        * ``values``: item id to the contact's words, cut, for the items that keep them.
        * ``rode``: turns of this pass. ``spent``: passes that used all of theirs and closed nothing.
        * ``last_turn``, ``seen_at``: the turn and the instant of the last :meth:`advance`; ``0`` is
          "unknown", which never counts as old.
        * ``cycle``: which pass this is, from 1."""
        src = raw if isinstance(raw, dict) else {}
        asked, answered, values = src.get("asked"), src.get("answered"), src.get("values")
        pending = src.get("pending")
        return {
            "asked": self._turns(asked),
            "answered": self._turns(answered),
            "pending": pending if isinstance(pending, str) and pending else None,
            "values": {text(key): value[:self.max_answer_chars] for key, value in values.items()
                       if isinstance(value, str) and value} if isinstance(values, dict) else {},
            "rode": count(src.get("rode")),
            "last_turn": count(src.get("last_turn")),
            "cycle": count(src.get("cycle")) or 1,
            "seen_at": seconds(src.get("seen_at")),
            "spent": count(src.get("spent")),
        }

    @staticmethod
    def _turns(raw: Any) -> "dict[str, int]":
        return {text(key): count(value) for key, value in raw.items()} \
            if isinstance(raw, dict) else {}

    def state_for(self, record: Any, persona_id: str, *, key: str) -> "Optional[dict[str, Any]]":
        """This persona's state out of the record the host keeps per contact, under ``record[key]``,
        or ``None`` when there is none. Keyed by persona because the checklist is: having answered
        one agent's questions says nothing about another's."""
        book = record.get(key) if isinstance(record, dict) else None
        found = book.get(persona_id) if isinstance(book, dict) else None
        return self.read_state(found) if isinstance(found, dict) else None

    def pending_items(self, items: "Iterable[ChecklistItem]", state: Any
                      ) -> "tuple[ChecklistItem, ...]":
        """The items still to find out, which is all a prompt should name: being asked again for
        what one already said reads as not having been heard."""
        answered = self.read_state(state)["answered"]
        return tuple(item for item in items if item.id not in answered)

    def is_complete(self, items: "Iterable[ChecklistItem]", state: Any) -> bool:
        """Every declared item answered. An empty checklist is ABSENT, not complete."""
        items = tuple(items)
        return bool(items) and not self.pending_items(items, state)

    def cycle_of(self, state: Any) -> int:
        """Which pass the contact is on, from 1."""
        return int(self.read_state(state)["cycle"])

    def within_budget(self, state: Any) -> bool:
        """May the host go on asking? Turns left in this pass, and passes left at all.

        One answer for "is the block still in the prompt" and for "has the checklist given up", so
        that the two cannot disagree. A pass that spends its turns and closes nothing is evidence
        about the MARKERS, not about the contact, and more asking does not repair it."""
        st = self.read_state(state)
        return bool(st["spent"] < self.budgets and st["rode"] < self.ride_turns)

    def completed_result(self, items: "Iterable[ChecklistItem]", state: Any
                         ) -> "tuple[dict[str, Any], ...]":
        """What the checklist found out, as data, for whoever asked for it: one row per answered
        item, in the declared order, with ``id``, ``ask`` and ``answered_turn``.

        The turn number is a REFERENCE to the message, which stays where it is under the retention
        that governs it. ``value``, the contact's own words, is there only for an item that keeps
        its answer NOW: the permission governs the read as well as the write, so withdrawing it
        stops the citation before the stored text is gone. No words, no key."""
        st = self.read_state(state)
        rows: "list[dict[str, Any]]" = []
        for item in items:
            if item.id not in st["answered"]:
                continue
            row: "dict[str, Any]" = {"id": item.id, "ask": item.ask,
                                     "answered_turn": st["answered"][item.id]}
            value = st["values"].get(item.id, "").strip()
            if item.keep_answer is True and value:
                row["value"] = value
            rows.append(row)
        return tuple(rows)

    # ── does this turn start over? ─────────────────────────────────────────────────────────

    def is_reentry(self, items: "Iterable[ChecklistItem]", state: Any, *, turn: Any) -> bool:
        """Did the contact come BACK to a checklist that is finished?

        One half of :meth:`restarts_now`, never the whole. It asks for a finished checklist, because
        starting an unfinished one over throws away answers already given, and then for evidence of
        a return: a new session, or a turn that is not the one after the last. A caller with no turn
        number, or a state that was never advanced under one, is no evidence."""
        st = self.read_state(state)
        if not self.is_complete(items, st):
            return False
        now = count(turn)
        return now == 1 or (now > 0 and st["last_turn"] > 0 and now != st["last_turn"] + 1)

    def is_stale(self, state: Any, *, now: Any) -> bool:
        """Has this checklist been left alone for more than ``expires_after`` seconds?

        The other half of :meth:`restarts_now`. It sees what the turn counter cannot: a contact who
        vanishes for a day and comes back in the same session arrives on the next turn number.

        ``False`` whenever the age is not known: no clock (``None``, or a ``now`` that is no
        instant), a state never stamped, a clock that went backwards. Starting over on no evidence
        asks again somebody who already answered."""
        clock, seen_at = seconds(now), self.read_state(state)["seen_at"]
        return bool(self.expires_after is not None and clock and seen_at
                    and clock - seen_at > self.expires_after)

    def restarts_now(self, items: "Iterable[ChecklistItem]", state: Any, *, turn: Any,
                     now: Any) -> bool:
        """**Does THIS turn start the checklist over?** The one definition, and what
        :meth:`advance` asks: the contact came back to a finished one, or it was left alone for too
        long. The two disagree on ordinary turns, so neither is the rule by itself."""
        return self.is_reentry(items, state, turn=turn) or self.is_stale(state, now=now)

    def _new_cycle(self, items: "tuple[ChecklistItem, ...]", st: "dict[str, Any]"
                   ) -> "dict[str, Any]":
        """The state a new pass begins with: nothing asked, nothing answered, nobody's words kept.

        ``spent`` is what survives, because it counts across passes. A pass that FINISHED clears it:
        the markers work. One that used all its turns and did not finish adds one. One that ended
        early says nothing about the markers and leaves it as it was."""
        spent = 0 if self.is_complete(items, st) else st["spent"] + (not self.within_budget(st))
        return {"asked": {}, "answered": {}, "pending": None, "rode": 0, "values": {},
                "last_turn": st["last_turn"], "cycle": st["cycle"] + 1, "spent": spent,
                "seen_at": st["seen_at"]}

    # ── one turn ───────────────────────────────────────────────────────────────────────────

    def advance(self, items: "Iterable[ChecklistItem]", state: Any, *, contact_message: str,
                agent_reply: str, turn: int, now: Optional[float],
                explicit_request: "Optional[Callable[[str], Any]]",
                handoff: bool = False) -> "dict[str, Any]":
        """The state after one turn. Call it at the START of the turn, once.

        ``agent_reply`` is the reply this persona sent on the PREVIOUS turn and ``contact_message``
        is what arrived now: a question and its answer. The reply arms the item with the LONGEST
        marker in it, and then the message closes the armed item. Feed it what was SENT, never the
        reply being composed: a turn may run twice, and the contact reads one of the two.

        ``turn`` is the number of this turn, or ``0`` when the caller has none. The call is
        idempotent per turn number, so a repeated run of the same turn changes nothing.

        ``now`` is the caller's clock in epoch seconds, or ``None``. Without one nothing expires and
        the stamp already there stays.

        ``explicit_request`` says whether a message asks for somebody ELSE. Such a message answers
        nothing, however much it says, so the item stays armed; one that both answers and asks to be
        transferred counts as the request. Hand in the predicate the routing uses. Anything truthy
        is a request, and so is a failure of the predicate. ``None`` is a deployment without the
        rule, where such a message CLOSES the item it does not answer.

        ``handoff=True`` marks the first turn of an agent the conversation was just handed to. It
        has asked nothing yet, so the message is read as a possible first answer
        (:meth:`handoff_answer`).

        On a turn that starts over (:meth:`restarts_now`) nothing is armed and nothing closes: the
        reply belongs to the pass that ended, and the message is a greeting."""
        items = tuple(items)
        st = self.read_state(state)
        number = count(turn)
        if number and st["last_turn"] == number:
            return st
        restarted = self.restarts_now(items, st, turn=number, now=now)
        if restarted:
            st = self._new_cycle(items, st)
        st["last_turn"] = number
        st["seen_at"] = seconds(now) or st["seen_at"]
        st["rode"] += 1
        if not restarted:
            self._arm(items, st, text(agent_reply), number)
            self._close(items, st, text(contact_message), number, explicit_request,
                        handoff is True)
        # A permission withdrawn takes effect on the next turn, not on the next answer: what is not
        # both declared and kept is dropped here, on every turn.
        kept = {item.id for item in items if item.keep_answer is True}
        st["values"] = {key: value for key, value in st["values"].items() if key in kept}
        return st

    def _arm(self, items: "tuple[ChecklistItem, ...]", st: "dict[str, Any]", reply: str,
             turn: int) -> None:
        armed = self._best_match(items, st, self._fold(reply), at_least=1)
        if armed is not None:
            st["asked"].setdefault(armed, turn)
            st["pending"] = armed        # the newest question wins over one still open

    def _close(self, items: "tuple[ChecklistItem, ...]", st: "dict[str, Any]", message: str,
               turn: int, explicit_request: "Optional[Callable[[str], Any]]",
               handoff: bool) -> None:
        said = " ".join(message.split())
        if self.is_bare_ack(said) or self._asks_for_somebody_else(said, explicit_request):
            return
        if handoff and not st["pending"]:
            first = self.handoff_answer(items, st, said)
            if first:
                st["asked"].setdefault(first, turn)
                st["pending"] = first
        closed = st["pending"]
        if closed and closed not in st["answered"]:
            st["answered"][closed] = turn
            st["values"][closed] = said[:self.max_answer_chars]     # `advance` drops it if not kept
            st["pending"] = None

    @staticmethod
    def _asks_for_somebody_else(said: str,
                                explicit_request: "Optional[Callable[[str], Any]]") -> bool:
        if explicit_request is None:
            return False
        try:
            return bool(explicit_request(said))
        except Exception as exc:      # noqa: BLE001 - asking once more is the side to fail on
            logger.warning("checklist_request_unread error=%s", type(exc).__name__)
            return True

    def is_bare_ack(self, said: str) -> bool:
        """A message with nothing in it to close an item with: no word at all, or at most two words
        and both of them acknowledgements."""
        words = self._fold(said).split()
        return len(words) <= 2 and all(word in self.bare_acks for word in words)

    def handoff_answer(self, items: "Iterable[ChecklistItem]", state: Any, said: str
                       ) -> Optional[str]:
        """The pending item that the contact's FIRST message to an agent just handed the
        conversation answers, or ``None``, which is the ordinary case.

        That agent has asked nothing in this session, so there is no question to close. The message
        is matched against the markers itself, and is no answer when it is a bare acknowledgement,
        holds a question mark, or matches only the subject of the checklist or a marker shorter than
        :data:`MIN_ANSWER_MARKER_CHARS`. At most one item: a first message is one answer."""
        if self.is_bare_ack(said) or "?" in said:
            return None
        return self._best_match(tuple(items), self.read_state(state), self._fold(said),
                                at_least=MIN_ANSWER_MARKER_CHARS)

    def _best_match(self, items: "tuple[ChecklistItem, ...]", st: "dict[str, Any]", folded: str,
                    *, at_least: int) -> Optional[str]:
        """The unanswered item with the longest marker inside ``folded``; the first declared one on
        a tie. The subject of the checklist, and a marker with nothing in it, match nothing."""
        if not folded.strip():
            return None
        subject = self.topic_markers(items)
        best, longest = None, 0
        for item in items:
            if item.id in st["answered"]:
                continue
            for marker in map(self._fold, item.markers):
                if (len(marker) > longest and len(marker) >= at_least and marker.strip()
                        and marker not in subject and marker in folded):
                    best, longest = item.id, len(marker)
        return best

    def _fold(self, value: str) -> str:
        return self.fold(text(value), punctuation=True)
