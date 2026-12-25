"""The short answer to "which of these did you mean?".

A request named somebody the records know by more than one name. The host asks which, holds nothing,
and the contact answers "o 12" or "a segunda". Without a record that answer is read alone, and
nobody knows what it chooses from.

**The turn that asked** leaves three things in the session (:func:`asked_stamp`,
:func:`choice_record`): the contact's own request, where in it the doubtful name was typed, and the
CLOSED list of names the question showed. No proposal, no call, no tool.

**The next turn** reads it (:func:`pending_choice`) and one of three things happens:

* the message picks ONE name (:func:`chosen`): the original request runs again with that name in the
  place of what was typed (:func:`represented`), through every gate it would have passed anyway;
* the message is an answer that picks nobody, or several (:func:`asks_again`): ask again;
* anything else is a new message, and runs as one.

**Only a message that is nothing but the answer picks.** Every word has to be a word of a listed name,
an ordinal, a number, an affirmative or one of a CLOSED list of little words that introduce it ("a", "é",
"na"). One word outside that may be asking for something else, and running the old request would throw it
away. "N é a 2" is a no, and "no, a 2" is one too.

**A label that is no option picks nobody.** "Turma b" and "turma a" with no such Turma are asked again: a
letter after a name is a label, never a little word.

**A name and a place that disagree pick nobody.** "a 2" and "sim, a 2" over "Sala 2" and "Sala 1" are the
first by its name and the second by its place, so it is asked again. A number is compared whole, and is a
place only when no listed name has it: "turma 2" is not "Turma 12", wherever that one is in the list.

A record is read for at most :data:`MAX_TURNS` turns inside the caller's clock, and one that cannot be
read is no record.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property
from typing import Any, Callable, Mapping, Optional, Sequence, Union

from cogno_soma.holds._reading import (TYPED_WORD_RE, closed_names, found_by_name, has_held_back_mark,
                                       has_question_mark, instant, is_count, plain, split, typed_words)
from cogno_soma.holds.clock import NoClock, inside
from cogno_soma.holds.decision import AFFIRMATIVE_WORDS, NEGATION_ADVERBS
from cogno_soma.holds.facts import NOT_FOUND, Fold, SearchName, Tokenizer

__all__ = ["AGAIN", "ANSWERS", "ANSWER_KEY", "ASKED_KEY", "CHOSEN", "ChoiceWords", "MAX_TEXT_CHARS",
           "MAX_TURNS", "OTHER", "STATE_KEY", "TRACE_KEY", "asked_stamp", "asks_again", "carry_choice",
           "choice_record", "chosen", "pending_ask", "pending_choice", "represented",
           "stamp_pending_ask", "trace_entry"]

#: Session state: what the question left for the next turns.
STATE_KEY = "_recipient_choice"
#: ``ctx.metadata`` of the turn that ASKED: ``{"text", "span": [start, end], "names"}``.
ASKED_KEY = "_recipient_choice_asked"
#: ``ctx.metadata`` of the turn that READ the record: ``{"offered": n, "outcome": one of ANSWERS}``.
ANSWER_KEY = "_recipient_choice_answer"
#: The trace block's name.
TRACE_KEY = "recipient_choice"

CHOSEN, AGAIN, OTHER = "chosen", "again", "other"
ANSWERS = frozenset({CHOSEN, AGAIN, OTHER})

#: The answer, and one more when it did not pick.
MAX_TURNS = 2
#: A longer request is not kept. The question is still asked.
MAX_TEXT_CHARS = 1000
#: What the scope guard renders of one pending request.
_ASK_MAX_CHARS = 160

#: The little words that introduce an answer, with case and accents out: "a 2", "é a Sala 1", "na segunda",
#: "la 2". Closed, and singular: "as 2" is both of them, "às 2" is an hour, and "n" is a no.
_LITTLE = frozenset({"a", "o", "e", "eh", "na", "no", "da", "do", "ah", "la", "el", "es"})
#: Those that already have their article in them: "na a 2" is no answer.
_IN_THE = frozenset({"na", "no", "da", "do"})
#: Those that may stand before a comma: "é, a 2".
_STAND_ALONE = frozenset({"e", "eh", "ah"})
#: What may be written between a little word and what it introduces: a space, an opening quote.
_TIGHT_RE = re.compile(r"[\s\"'«“‘(\[*_#]*")


@dataclass(frozen=True)
class ChoiceWords:
    """The words of an answer: how your deployment splits a name (``tokens``) and folds a text
    (``fold``), and the ``ordinals`` it reads, folded, each with its place from zero ("primeira":
    0)."""

    tokens: Tokenizer
    fold: Fold
    ordinals: "Mapping[str, int]"

    def __post_init__(self) -> None:
        if not all(isinstance(w, str) and w and is_count(i) for w, i in self.ordinals.items()):
            raise ValueError("ordinals maps each word to its place, counted from zero")

    @cached_property
    def _ordinal_re(self) -> "re.Pattern[str]":
        return re.compile(r"(?<![\w.])(" + "|".join(map(re.escape, self.ordinals)) + r")(?![\w.])")

    def _read(self, words: "Any") -> "frozenset[str]":
        return frozenset(t for w in words for t in split(w, self.tokens))

    @cached_property
    def _closed(self) -> "frozenset[str]":
        return self._read(self.ordinals) | self._yes

    @cached_property
    def _yes(self) -> "frozenset[str]":
        return self._read(AFFIRMATIVE_WORDS)

    @cached_property
    def _negations(self) -> "frozenset[str]":
        return self._read(NEGATION_ADVERBS)


def asked_stamp(text: Any, start: int, end: int, names: "Optional[Sequence[str]]", *,
                max_names: int) -> "Optional[dict[str, Any]]":
    """What the turn that asked stamps under :data:`ASKED_KEY`: the request, the place of the name in
    it (``text[start:end]``) and the names shown. ``None`` when a short answer could not be read
    against it. ``max_names`` is how many names your question lists at most."""
    listed = closed_names(list(names or ()), max_names=max_names)
    if (not isinstance(text, str) or not listed or len(text) > MAX_TEXT_CHARS
            or not is_count(start) or not is_count(end) or not start < end <= len(text)):
        return None
    return {"text": text, "span": [start, end], "names": listed}


def _asked(raw: Any, max_names: int) -> "Optional[dict[str, Any]]":
    if not isinstance(raw, Mapping):
        return None
    span, names = raw.get("span"), raw.get("names")
    if not isinstance(span, (list, tuple)) or len(span) != 2 or not isinstance(names, (list, tuple)):
        return None
    return asked_stamp(raw.get("text"), span[0], span[1], names, max_names=max_names)


def choice_record(asked: Any, *, now: float, max_names: int) -> "Optional[dict[str, Any]]":
    """The session record for the next turn, from what the turn stamped, or ``None``."""
    stamp, at = _asked(asked, max_names), instant(now)
    return None if stamp is None or at is None else {**stamp, "at": at, "turns": 0}


def pending_choice(state: "Optional[Mapping[str, Any]]", *, now: float, ttl_s: "Union[float, NoClock]",
                   max_names: int) -> "Optional[dict[str, Any]]":
    """The record of the state, checked field by field, or ``None``: it comes from a store. One read
    :data:`MAX_TURNS` times is over, and so is one outside the clock
    (:func:`cogno_soma.holds.clock.inside`)."""
    rec = state.get(STATE_KEY) if isinstance(state, Mapping) else None
    stamp = _asked(rec, max_names)
    if stamp is None or not isinstance(rec, Mapping):
        return None
    at, turns = instant(rec.get("at")), rec.get("turns")
    if (at is None or not inside(at, now=now, ttl_s=ttl_s)
            or not is_count(turns) or turns >= MAX_TURNS):
        return None
    return {**stamp, "at": at, "turns": turns}


def carry_choice(rec: "Optional[Mapping[str, Any]]", *, consumed: bool) -> "Optional[dict[str, Any]]":
    """The record for the next state, from a turn that read it and did not pick, or ``None``.
    ``consumed`` says the executor ran on this turn; only ``False`` keeps the record."""
    turns = (rec or {}).get("turns")
    if not rec or consumed is not False or not is_count(turns) or turns + 1 >= MAX_TURNS:
        return None
    return {**rec, "turns": turns + 1}


def _typed(text: str, names: "Sequence[str]", words: ChoiceWords) -> "tuple[list[str], list[bool], list[bool]]":
    """``(the words of ``text``, which of them only introduce another, which are a label)``.

    A label is one letter right after a word of a name: "turma b". So the "a" of "turma a" is one, and that
    of "a turma" introduces. "No" is also a no, so it introduces only a name: "no Grupo Azul", and not "no 2"
    nor "no, a 2"."""
    found = [(word, plain(m.group()), m) for m in TYPED_WORD_RE.finditer(text)
             if (word := " ".join(split(m.group(), words.tokens)))]
    of_names = {w for n in names for w in typed_words(n, words.tokens) if len(w) > 1 and w.isalpha()}
    little, label = [], []
    for i, (_word, raw, m) in enumerate(found):
        before, after = found[i - 1] if i else None, found[i + 1] if i + 1 < len(found) else None
        tied = before is not None and before[0] in of_names and not text[before[2].end():m.start()].strip(" -.\"'")
        label.append(len(raw) == 1 and raw.isalpha() and tied)
        introduces = raw in _LITTLE and not tied and after is not None
        if introduces and after is not None and raw not in _STAND_ALONE:
            introduces = bool(_TIGHT_RE.fullmatch(text, m.end(), after[2].start()))
            introduces = introduces and not (raw in _IN_THE and after[1] in _LITTLE)
            introduces = introduces and (raw != "no" or after[0] in of_names)
        little.append(introduces)
    return [word for word, _raw, _m in found], little, label


def _only_the_answer(text: str, names: "Sequence[str]", words: ChoiceWords) -> bool:
    """Is ``text`` nothing but an answer to the question? It may still be the answer that picks nobody."""
    typed, little, label = _typed(text, names, words)
    if (has_question_mark(text) or has_held_back_mark(text)
            or words._negations.intersection(typed)):
        return False
    closed = words._closed | words._read(names)
    said = [w in closed or w.isdigit() for w in typed]
    return any(said) and all(map(any, zip(said, little, label)))


def _points_at(text: str, name: str, listed: "Sequence[str]", words: ChoiceWords) -> bool:
    """Does every word of the message point at ``name``, and at no other listed one?

    A search answers with the best match, and a word it did not use may say another option. So each word
    that is no affirmative and does not only introduce another is one of the name, and together they are of
    no other, unless the name is there whole. A number or an ordinal of the name that stands alone has to be
    its place too, when the list has that place, and so has the one of a name with no other word ("A 1"). One
    that is not of the name can only be the mark of the list before the whole name ("3 - Runo Teske")."""
    typed, little, _label = _typed(text, listed, words)
    own = typed_words(name, words.tokens)
    others = [set(typed_words(n, words.tokens)) for n in listed if n != name]
    size, place = len(own), listed.index(name)

    def counts(word: str) -> bool:
        return word.isdigit() or word in words.ordinals

    def alone(word: str) -> bool:
        return counts(word) or word in _LITTLE

    pairs = {pair for pair in zip(own, own[1:]) if not all(map(alone, pair))}

    def beside_the_name(i: int) -> bool:
        """Is the word said right before or after another of the name, as the name has them?"""
        return tuple(typed[i:i + 2]) in pairs or i > 0 and tuple(typed[i - 1:i + 1]) in pairs

    at = -1 if all(map(alone, own)) and any(map(counts, own)) else next(
        (i for i in reversed(range(len(typed))) if typed[i:i + size] == own), -1)      # "a A": the last is the name
    of_it = set()
    for i, word in enumerate(typed):
        if at <= i < at + size and at >= 0:
            continue
        if counts(word):
            its_place = words.ordinals.get(word, -1)            # -1: a number that is no place
            if word in own:
                if not beside_the_name(i) and its_place not in (-1, place) and its_place < len(listed):
                    return False
            elif not i < at or its_place != place or any(word in other for other in others):
                return False
        elif word not in own or (len(word) <= 2 and not beside_the_name(i)):
            if word in words._yes or little[i]:
                continue
            return False
        of_it.add(word)
    return at >= 0 or bool(of_it) and not any(of_it <= other for other in others)


def chosen(text: str, names: "Sequence[str]", *, words: ChoiceWords, max_names: int,
           min_names: int = 2, search_name: "Optional[SearchName]" = None) -> str:
    """The ONE listed name this message picks, or ``""``. Never raises.

    First by name, with your ``search_name`` (:class:`~cogno_soma.holds.facts.SearchName`); with
    ``None``, only a name typed exactly as it was listed is found. A search in doubt picks nobody, and
    so does a message with a word or a number of another option. When no name is found, by an ordinal, if the
    message is just the ordinal: "a segunda" picks, "manda na segunda" is a weekday and does not. Any
    word of a listed name in it picks nobody then: "a 2" over "Sala A" and "Sala B" may be either.
    ``min_names=1`` accepts a list of one."""
    try:
        listed = closed_names(list(names or ()), max_names=max_names, min_names=min_names)
        said = str(text or "")
        if not listed or not _only_the_answer(said, listed, words):
            return ""
        outcome, name = found_by_name(said, [(n, n) for n in listed], query=said,
                                      search_name=search_name)
        if outcome != NOT_FOUND:
            return name if name and _points_at(said, name, listed, words) else ""
        typed, little, _label = _typed(said, listed, words)
        if words._read(listed).intersection(typed):
            return ""
        bare = all(w in words.ordinals or introduces or (len(w) <= 2 and w in words._yes)      # "ok, a 2"
                   for w, introduces in zip(typed, little))
        places = ({words.ordinals[m] for m in words._ordinal_re.findall(words.fold(said))}
                  if bare else set())
        if len(places) == 1 and max(places) < len(listed):
            return listed[places.pop()]
    except Exception:      # noqa: BLE001 — an answer nobody can read picks nobody
        pass
    return ""


def asks_again(text: str, names: "Sequence[str]", *, words: ChoiceWords, max_names: int,
               search_name: "Optional[SearchName]" = None) -> bool:
    """Is the message nothing but an answer, and does it pick nobody or several? Ask again."""
    try:
        listed = closed_names(list(names or ()), max_names=max_names)
        said = str(text or "")
        return (bool(listed) and _only_the_answer(said, listed, words)
                and not chosen(said, listed, words=words, max_names=max_names,
                               search_name=search_name))
    except Exception:      # noqa: BLE001 — see chosen
        return False


def represented(rec: "Optional[Mapping[str, Any]]", name: str, *, name_form: "Callable[[str], str]",
                max_names: int) -> str:
    """The original request with ``name`` in the place of what was typed, or ``""``.

    ``name`` has to be one of the record's own. ``name_form`` gives it the form a prompt may carry a
    name in: the person it names chose it, and here it enters a text the whole turn reads as the
    contact's. It is required for that reason, and one that raises or returns nothing represents
    nothing."""
    stamp = _asked(rec, max_names)
    if stamp is None or name not in stamp["names"]:
        return ""
    try:
        shown = name_form(name)
    except Exception:      # noqa: BLE001 — see the docstring
        return ""
    start, end = stamp["span"]
    return stamp["text"][:start] + shown + stamp["text"][end:] if isinstance(shown, str) and shown else ""


def pending_ask(rec: "Optional[Mapping[str, Any]]", *, question: str, shown: "Callable[[str], str]",
                max_names: int) -> str:
    """One line for the scope guard: ``question``, in your words, and as many of the listed names as
    fit (at least the first). ``shown`` gives each name the form a prompt may carry."""
    names = [f"«{shown(n)}»" for n in closed_names((rec or {}).get("names"), max_names=max_names)]
    while names:
        line = f"{question}: {'; '.join(names)}"
        if len(line) <= _ASK_MAX_CHARS or len(names) == 1:
            return line[:_ASK_MAX_CHARS]
        names.pop()
    return ""


def stamp_pending_ask(rec: "Optional[Mapping[str, Any]]", stamp_into: "Optional[dict[str, Any]]", *,
                      question: str, shown: "Callable[[str], str]", max_names: int,
                      stamp: "Callable[[str, Optional[dict[str, Any]]], str]") -> str:
    """:func:`pending_ask`, handed to ``stamp``, your one writer of ``mk.SCOPE_PENDING_REQUEST``.
    With no record the line is empty, and ``stamp`` must leave the key absent."""
    return stamp(pending_ask(rec, question=question, shown=shown, max_names=max_names), stamp_into)


def trace_entry(ctx: Any, *, max_names: int) -> "Optional[dict[str, Any]]":
    """What the trace keeps of this rule: counts and a closed word, never a name nor the request.
    ``None`` when it did not act on the turn."""
    meta = getattr(ctx, "metadata", None)
    if not isinstance(meta, Mapping):
        return None
    entry: "dict[str, Any]" = {}
    asked, answer = meta.get(ASKED_KEY), meta.get(ANSWER_KEY)
    names = closed_names(asked.get("names"), max_names=max_names) if isinstance(asked, Mapping) else []
    if names:
        entry["asked"] = len(names)
    if (isinstance(answer, Mapping) and answer.get("outcome") in ANSWERS
            and is_count(answer.get("offered"))):
        entry.update(offered=answer["offered"], outcome=answer["outcome"])
    return entry or None
