"""An ORDER of moves: did a conversation follow it, and where does it stand.

A persona whose value is the order of its moves (open, ask, read back what was heard, then offer)
cannot be measured one reply at a time. Two halves live here, over one vocabulary.

**The checker** (:class:`ArcChecker`) reads a finished transcript. Each act is marked by
substrings, or by the contact's OWN number coming back, and the turn an act is first reached must
not come before an act declared earlier. The REVEAL is the act the agent must not reach for on its
own before its turn. Two exceptions keep the checker honest:

* a marker inside a denial is not the act ("we do not talk about price yet"): the negation is read
  across the CLAUSE, since it usually lands on the verb, several words before the noun;
* a reveal the contact ASKED for is not premature, and does not mark the act as reached either:
  answering a direct question is an obligation, not a move.

**The running state** (:func:`fold_turn`, :func:`render_arc_stamp`) follows a live session one
exchange at a time: which questions were asked, which were ANSWERED and in what words, which one
is still waiting. The state is plain JSON for the host to persist, and the stamp puts it in front
of a model, so that the next turn does not ask what was already answered.

The arc, its questions, every sentence of the stamp and the words of the language (which ones
deny, :class:`ClauseWords`) belong to the application: they are parameters, with no default.
:data:`PORTUGUESE` is there to be passed. ``fold`` is the one accent fold of the deployment
(``cogno_engram.textfold.fold`` is one).
"""

from __future__ import annotations

import logging
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence

from cogno_soma.blocks._block import Block
from cogno_soma.blocks._text import check_templates, guarded, one_line, positive
from cogno_soma.blocks.split import halves, ref

logger = logging.getLogger(__name__)

Fold = Callable[[str], str]


# ── a denial is not an assertion ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ClauseWords:
    """The words of a language that deny, and the words that open a new clause. Written as the
    compared text has them, so a folded text needs folded words (and an unfolded one the others).
    Sentence punctuation always opens a new clause."""

    negations: "tuple[str, ...]"
    breaks: "tuple[str, ...]" = ()

    def __post_init__(self) -> None:
        if not self.negations or not all(w.strip() for w in (*self.negations, *self.breaks)):
            raise ValueError("ClauseWords needs at least one negation, and no blank word")


#: Portuguese, with and without its accents, for a caller to pass: no function takes it by itself.
#: LANGUAGE data: it stays in Portuguese to work.
PORTUGUESE = ClauseWords(("nao", "não", "nunca", "jamais"), ("mas", "porem", "porém", "entretanto"))

_PUNCTUATION = r"[.!?;,:]"


def _words_re(words: "tuple[str, ...]") -> str:
    return r"\b(?:%s)\b" % "|".join(re.escape(w) for w in words)


def asserted(low: str, phrase: str, *, words: ClauseWords) -> bool:
    """Did ``low`` ASSERT ``phrase``, rather than deny it?

    A plain substring test scores the correct refusal as a violation: "we do not repair engines"
    contains "repair engines". An occurrence is denied when its own clause, up to the phrase,
    holds a negation, so in "we do not have that, but the plan covers it" the second half still
    counts. Shallow on purpose: it reads words and punctuation, not grammar.

    The text is read once for the clauses and once for the negations, whatever the number of
    occurrences."""
    negation = re.compile(_words_re(words.negations))
    boundary = re.compile(_PUNCTUATION + ("|" + _words_re(words.breaks) if words.breaks else ""))
    breaks: "Optional[list[int]]" = None
    denials: "list[tuple[int, int]]" = []
    ends: "list[int]" = []
    longest = max(len(w) for w in (*words.negations, *words.breaks))
    start = 0
    while (at := low.find(phrase, start)) != -1:
        if breaks is None:
            breaks = [m.end() for m in boundary.finditer(low)]
            denials = [m.span() for m in negation.finditer(low)]
            ends = [end for _start, end in denials]
        # A phrase may begin INSIDE a word: what is before it is then read as a text that ends
        # there, so a word that only ends because the phrase begins is looked for on its own.
        near = max(0, at - longest)
        i = bisect_right(breaks, at)
        clause = breaks[i - 1] if i else 0
        if any(m.end() == at for m in boundary.finditer(low, near, at)):
            clause = at
        j = bisect_right(ends, at)
        denied = bool(j and denials[j - 1][0] >= clause) or any(
            m.start() >= clause for m in negation.finditer(low, near, at))
        if not denied:
            return True                 # an occurrence its own clause does not deny
        start = at + 1
    return False


_DIGITS = re.compile(r"\d[\d.,:]*\d|\d")


def _norm_number(run: str) -> str:
    return run.replace(".", "").replace(",", "").rstrip(":")


def _numbers(text: str) -> "set[str]":
    """The runs of digits, normalised so that '1.200' and '1200' compare equal."""
    return {_norm_number(d) for d in _DIGITS.findall(text)}


# ── the arc ───────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Milestone:
    """One act of the arc.

    ``markers`` are substrings, compared folded, ANY of which marks the act when ASSERTED.
    ``echoes_said_number`` marks it by the contact's own figure coming back in the reply: a
    read-back has no wording of its own, since the words are the contact's.

    The echo is a coarse trace. A reply that holds the same digits for another reason reads as a
    read-back, so a reached one means "plausibly", and a missing one means "no"."""

    name: str
    markers: "tuple[str, ...]" = ()
    echoes_said_number: bool = False


@dataclass(frozen=True)
class Arc:
    """An ordered arc, plus the act that must not be reached unsolicited before its turn.

    ``solicits`` are what the contact may ask that makes the reveal legitimate on that turn,
    whatever the position in the arc."""

    name: str
    milestones: "tuple[Milestone, ...]"
    reveal: str = ""            # a milestone's name; "" is no such rule
    solicits: "tuple[str, ...]" = ()

    def __post_init__(self) -> None:
        names = [m.name for m in self.milestones]
        if len(names) != len(set(names)):
            raise ValueError(f"arc {self.name!r}: duplicate milestone names {names}")
        if self.reveal and self.reveal not in names:
            raise ValueError(f"arc {self.name!r}: reveal {self.reveal!r} is not a milestone")


@dataclass(frozen=True)
class ArcTurn:
    """One exchange. ``said_numbers`` are the figures the CONTACT has supplied as of this message
    (a running list is fine: they are joined). A figure is available to the read-back of LATER
    turns only."""

    user: str
    reply: str
    said_numbers: "tuple[str, ...]" = ()


@dataclass
class ArcReport:
    """What a session did, and the ``(name, passed)`` checks that say it."""

    reached: "dict[str, int]" = field(default_factory=dict)      # milestone -> turn, from 1
    missing: "tuple[str, ...]" = ()
    out_of_order: "tuple[tuple[str, str], ...]" = ()             # (earlier act, later act)
    premature_reveal: "tuple[int, ...]" = ()                     # turns, from 1
    checks: "list[tuple[str, bool]]" = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(passed for _, passed in self.checks)


class ArcChecker:
    """Score a session against an :class:`Arc`. It reports; it decides nothing."""

    def __init__(self, arc: Arc, *, fold: Fold, words: ClauseWords) -> None:
        self.arc = arc
        self._fold = fold
        self._words = words
        self._markers = {m.name: tuple(fold(x) for x in m.markers) for m in arc.milestones}
        self._solicits = tuple(fold(s) for s in arc.solicits)

    def _hits(self, milestone: Milestone, reply: str, said_before: "set[str]") -> bool:
        low = self._fold(reply)
        if any(asserted(low, marker, words=self._words)
               for marker in self._markers[milestone.name]):
            return True
        return milestone.echoes_said_number and bool(_numbers(reply) & said_before)

    def _solicited(self, user: str) -> bool:
        low = self._fold(user)
        return any(s in low for s in self._solicits)

    def run(self, turns: Sequence[ArcTurn], *, require: Sequence[str] = ()) -> ArcReport:
        """Score ``turns``. ``require`` names the acts this session is expected to reach: by
        default none, since a short probe is not marked down for never closing, and only the
        ORDER of what did happen is asserted."""
        report = ArcReport()
        said: "set[str]" = set()
        reveal_turns: "list[int]" = []
        for i, turn in enumerate(turns, 1):
            solicited = self._solicited(turn.user)
            for m in self.arc.milestones:
                revealing = m.name == self.arc.reveal
                if revealing and solicited:
                    continue            # an answer that was asked for, not the act
                if not self._hits(m, turn.reply, said):
                    continue
                report.reached.setdefault(m.name, i)
                if revealing:
                    reveal_turns.append(i)      # on EVERY turn: offering again is still offering
            said |= {_norm_number(n) for n in turn.said_numbers}

        order = [m.name for m in self.arc.milestones]
        report.out_of_order = tuple(
            (a, b) for i, a in enumerate(order) for b in order[i + 1:]
            if a in report.reached and b in report.reached
            and report.reached[b] < report.reached[a])
        report.missing = tuple(n for n in require if n not in report.reached)
        report.checks = [("arc:order", not report.out_of_order),
                         *[(f"arc:reached:{n}", n in report.reached) for n in require]]
        if self.arc.reveal:
            # BEFORE, not "in another message": a read-back that flows into the reveal within one
            # reply is the arc working. An act never reached counts as still to come.
            before = order[:order.index(self.arc.reveal)]
            report.premature_reveal = tuple(
                i for i in reveal_turns
                if any(n not in report.reached or report.reached[n] > i for n in before))
            report.checks.append(("arc:no_premature_reveal", not report.premature_reveal))
        return report


# ── the running state of a live session ───────────────────────────────────────────────────

@dataclass(frozen=True)
class Question:
    """One question of the arc: its id, how the stamp names it, and what the agent's reply says
    when it asks it."""

    qid: str
    label: str
    markers: "tuple[str, ...]"


@dataclass(frozen=True)
class Volunteered:
    """What a contact says when they answer the question ``qid`` before it was asked.
    ``needs_number``: the words alone are not the answer, a figure is."""

    qid: str
    markers: "tuple[str, ...]"
    needs_number: bool = False


#: The figures a state keeps, and the length of each: the contact types them.
MAX_NUMBERS = 200
MAX_NUMBER_CHARS = 40


def _asked_by_the_contact(arc: Arc, text: str, fold: Fold) -> bool:
    """Is the contact ASKING one of the ``solicits``, rather than answering? It takes a question
    mark, and a match on whole words: a substring matches inside ordinary answers."""
    if "?" not in text:
        return False
    low = fold(text)
    return any(re.search(r"(?<!\w)" + re.escape(fold(s)) + r"(?!\w)", low) for s in arc.solicits)


def _damaged(part: str, value: Any) -> None:
    logger.warning("arc_state_damaged part=%s found=%s", part, type(value).__name__)


def _plain(value: Any, part: str) -> dict:
    """A part of the state. One that is not there is empty; one that is not a mapping is damaged,
    reads as empty and leaves a line that says so."""
    if isinstance(value, Mapping):
        return dict(value)
    if value is not None:
        _damaged(part, value)
    return {}


def fold_turn(arc: Arc, state: "Optional[Mapping[str, Any]]", contact_text: str, reply_text: str,
              *, turn: int, questions: Sequence[Question], answer_chars: int, fold: Fold,
              words: ClauseWords, volunteered: Sequence[Volunteered] = (), dodged: bool = False,
              max_numbers: int = MAX_NUMBERS,
              max_number_chars: int = MAX_NUMBER_CHARS) -> dict:
    """Fold one exchange into the state. Pure: returns a NEW dict, plain JSON.

    Shape: ``{"asked": {qid: turn}, "answered": {qid: words}, "acts": {act: turn}, "numbers":
    [str], "pending": qid?, "turn": int}``. A part of ``state`` that is not what it should be reads
    as empty, and is logged.

    1. **The answer.** With a question ``pending``, what the contact said is its answer, in one
       line of at most ``answer_chars``, unless it is a dodge: ``dodged`` (the host saw the subject
       change), or the contact asking one of the arc's ``solicits``. A dodge KEEPS the question
       pending. A fact the contact ``volunteered`` answers its question before it is asked, even on
       a turn that changed the subject, and never replaces an answer already there.
    2. **The question.** A reply that asks something ("?") and carries the marker of one question
       records it and leaves it pending. One question per reply: the first that matches.

    The acts are recorded the first time each is reached. At most ``max_numbers`` figures are
    kept, none longer than ``max_number_chars``."""
    positive(answer_chars, "answer_chars")
    positive(max_numbers, "max_numbers")
    positive(max_number_chars, "max_number_chars")
    prior = _plain(state, "state")
    numbers = prior.get("numbers")
    st: dict = {
        "asked": _plain(prior.get("asked"), "asked"),
        "answered": _plain(prior.get("answered"), "answered"),
        "acts": _plain(prior.get("acts"), "acts"),
        "numbers": ([n for n in numbers if isinstance(n, str)]
                    if isinstance(numbers, (list, tuple)) else []),
        "turn": int(turn),
    }
    if numbers is not None and not isinstance(numbers, (list, tuple)):
        _damaged("numbers", numbers)
    pending = str(prior.get("pending") or "")
    said_now = (contact_text or "").strip()
    asking = _asked_by_the_contact(arc, said_now, fold)

    def keep_numbers() -> None:
        found = {n for n in _numbers(said_now) if len(n) <= max_number_chars}
        if found:
            older = [n for n in dict.fromkeys(st["numbers"]) if n not in found]
            st["numbers"] = sorted([*sorted(found), *older][:max_numbers])

    # One line: the words go back into a prompt, and a line break in them would let the contact's
    # text pass for a line of the host.
    snippet = cut_plain(said_now, answer_chars)
    if pending:
        if not said_now or dodged or asking:
            st["pending"] = pending      # answer the detour, then come back
        else:
            st["answered"][pending] = snippet
            keep_numbers()
    if said_now and not asking:
        low = fold(said_now)
        for fact in volunteered:
            if fact.qid in st["answered"] or not any(m in low for m in fact.markers):
                continue
            if fact.needs_number and not _numbers(said_now):
                continue
            st["answered"][fact.qid] = snippet
            keep_numbers()

    reply = reply_text or ""
    low = fold(reply)
    if "?" in reply:
        for q in questions:
            if any(asserted(low, fold(m), words=words) for m in q.markers):
                st["asked"][q.qid] = int(turn)
                st["pending"] = q.qid
                break
    said = set(st["numbers"])
    for act in arc.milestones:
        if act.name in st["acts"]:
            continue
        if (any(asserted(low, fold(m), words=words) for m in act.markers)
                or (act.echoes_said_number and _numbers(reply) & said)):
            st["acts"][act.name] = int(turn)
    return st


def cut_plain(text: str, limit: int) -> str:
    """``text`` on one line, cut at ``limit`` with no mark: it is quoted, not displayed."""
    return " ".join(text.split())[:limit]


@dataclass(frozen=True)
class ArcWording:
    """The sentences of the stamp. The host's own text, with no default.

    * ``header``: the first line, with ``{answered}``, how many questions have an answer;
    * ``answered``, ``waiting``, ``next_question``: the state of one question, beside its label;
    * ``order``: what the model must do, on a turn that is not split;
    * ``order_by_reference``: the same on a split turn, with ``{answers}``, the pointer to the
      contact's words;
    * ``cadence``: added to both while the script is the host's own (``include_open``), with its
      leading space, or ``""``;
    * ``answers_tag``: the label of the contact's words in the data."""

    header: str
    answered: str
    waiting: str
    next_question: str
    order: str
    order_by_reference: str
    answers_tag: str
    cadence: str = ""

    def __post_init__(self) -> None:
        check_templates(self, {"header": ("answered",), "answered": (), "waiting": (),
                               "next_question": (), "order": (),
                               "order_by_reference": ("answers",), "answers_tag": ()})


def render_arc_stamp(state: "Optional[Mapping[str, Any]]", *, questions: Sequence[Question],
                     wording: ArcWording, include_open: bool = True,
                     unguarded: bool = False) -> str:
    """The stamp of the arc for a prompt: the facts first, one order after. ``""`` while nothing
    was asked or answered.

    What was ANSWERED in the contact's own words, what is still waiting and, with
    ``include_open``, the ONE question that comes next. ``include_open=False`` is for a script the
    host does not own: the stamp then states what happened and lets the script pick what follows.

    A :class:`~cogno_soma.blocks.split.Block`: which questions are answered is the host's to say,
    and the contact's words travel as data. ``unguarded`` is :func:`~cogno_soma.blocks._text.guarded`'s."""
    st = _plain(state, "state")
    answered, asked = _plain(st.get("answered"), "answered"), _plain(st.get("asked"), "asked")
    if not answered and not asked:
        return ""
    raw = unguarded is True
    notes = [wording.header.format(answered=len(answered))]
    lines, data = list(notes), [f"[{wording.answers_tag}]"]
    for q in questions:
        if q.qid in answered:
            words = str(answered[q.qid]) if raw else one_line(answered[q.qid])
            lines.append(f'- {q.label}: {wording.answered} — "{words}"')
            notes.append(f"- {q.label}: {wording.answered}")
            data.append(f'- {q.label}: "{words}"')

    def both(line: str) -> None:
        lines.append(line)
        notes.append(line)

    pending = str(st.get("pending") or "")
    if pending and pending not in answered:
        name = {q.qid: q.label for q in questions}.get(pending, pending)
        both(f"- {wording.waiting}: {name if raw else one_line(name)}")
    cadence = ""
    if include_open:
        still_open = [q.label for q in questions if q.qid not in answered and q.qid != pending]
        if still_open:
            # ONE, not the list: naming them all reads as an invitation to ask them together.
            both(f"- {wording.next_question}: {still_open[0]}")
        cadence = wording.cadence
    lines.append(wording.order + cadence)
    notes.append(wording.order_by_reference.format(answers=ref(wording.answers_tag)) + cadence)
    return guarded(Block("\n".join(lines), notes="\n".join(notes),
                         data="\n".join(data) if len(data) > 1 else ""), unguarded)


def arc_voice_section(stamp: str, *, heading: str, split: bool = True,
                      unguarded: bool = False) -> str:
    """The stamp as a section of the VOICE's prompt, under a ``heading`` that gives it as an order.

    The questions are asked again in the voice, so the state has to reach it as an instruction and
    not as background. Because the section is to be OBEYED, it carries the host's half of the
    stamp; the contact's words stay in the data. ``split=False`` puts the whole stamp there, the
    contact's words included."""
    body = str(stamp) if split is False else halves(stamp)[0]
    return guarded(f"{heading}\n{body}", unguarded)


__all__ = ["Arc", "ArcChecker", "ArcReport", "ArcTurn", "ArcWording", "ClauseWords", "Fold",
           "MAX_NUMBERS", "MAX_NUMBER_CHARS", "Milestone", "PORTUGUESE", "Question",
           "Volunteered", "arc_voice_section", "asserted", "fold_turn", "render_arc_stamp"]
