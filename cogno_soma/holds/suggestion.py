"""The short answer to "nobody has that name, did you mean X?".

A message was about to be held and its recipient fits nobody in the directory. The reply says so, says
which names come close, and asks for the right one. The contact answers "Prof X", "yes", "that one".
Nothing was held, so without a record that answer is read alone: a new message with no request in it.

**The turn that refused** leaves four things in the session (:func:`refused_stamp`, :func:`refused_record`):
the contact's own request, where in it the name was typed (``None`` when they typed none), the names the
reply suggested, and the refused call, whole. Nothing is held, and no yes releases anything.

**The next turn** reads it, ONCE (:func:`pending_refused`). :func:`picked` says whom the message names:

* a yes, or a word that points ("esse mesmo", "é ela"), is the ONE name that was suggested;
* with several suggested, an answer that picks one of them (:func:`cogno_soma.holds.choice.chosen`);
* a name, with nothing beside it but the little words of an answer ("sim, a Prof X", "não, é o Rui"), read
  by YOUR name search over the people the contact may write to;
* anything else names nobody, and the message runs as a new one.

**An answer that leaves a doubt names nobody.** It costs the contact one message more, and the other mistake is a
message to somebody they did not choose. What leaves one:

* a name inside a no: "não pode ser a X", "a X não", and "não é a X" with no comma, which may be "não, é a X";
* a name that is called, thanked or spoken about: "obrigado, X", "a X confirma"; and, of an X nobody suggested,
  "isso, X" and "oi, é a X";
* a little word of the answer that is also in the registered name of somebody else: "claro" and a Rui Claro, "é
  essa pessoa" and an Otto Pessoa;
* a name nobody suggested that may be the suggested one's, said another way: "a Val", of a Valquiria, with a Val Ramos
  on file, and "o Luiz", of a Luis. After a no, or with one more word of it, it is not: "não, é a Val", "a Val Ramos".
  But "não, é o Luiz" may only spell again the "Luiz Prado" they typed first;
* somebody nobody suggested who is there to do it, or who is somebody's: "para a X avisar", "a secretária dela";
* two people, though one of them is refused: "é a X, não o Y", "não, ela e a X".

**Then :func:`answer` says what becomes of the refused message.** Its text was written for the name that
nobody has, and may say so:

=====================  =================================================================================
:data:`HELD_AGAIN`     the text is proved to name nobody, or only the person who was picked
                       (:mod:`cogno_soma.reply.addressee`): the call, whole, with that person in it
:data:`WRITTEN_AGAIN`  it is not proved, and the contact had typed a name: their request, with the
                       registered name in its place, for the executor to write from
:data:`NOT_SURE`       it is not proved, and the request has no place for a name: say so, and ask for
                       the message in the contact's words
=====================  =================================================================================

A held call goes through the confirmation gate like any other, and only the yes to THAT proposal sends it.
On a turn that answered a refusal every call, whoever wrote it, is asked to :func:`may_propose` before it is
shown.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Any, Callable, Collection, Iterable, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

from cogno_soma.holds._clause import CONFIRMING_WORDS, MOVING_WORDS, SENDING_WORDS, ties_another_thing
from cogno_soma.holds._reading import (AFFIRMATIVE_WORDS, DIRECTIONS, PERSONA_ID_RE, THIS, TOOL_NAME_RE,
                                       TYPED_WORD_RE, YES_COMPANIONS, call_parts, closed_names, found_by_name,
                                       has_held_back_mark, has_question_mark, instant, is_count, one_line,
                                       persona_of, plain)
from cogno_soma.holds.choice import ChoiceWords, asks_again, chosen
from cogno_soma.holds.clock import NoClock, inside
from cogno_soma.holds.decision import (NEGATION_ADVERBS, WHOLE_YES_PHRASES, is_bare_affirmative,
                                       is_whole_message)
from cogno_soma.holds.facts import FOUND, NOT_FOUND, CallFacts, SearchName
from cogno_soma.reply._name_words import TITLES
from cogno_soma.reply._notice_words import NAMES_TOO, PARTICLES, is_nobodys
from cogno_soma.reply.addressee import ANOTHER, PROVED, WhoIsWho, _is_like, addressee_of

__all__ = ["ANSWER_KEY", "ASKED_KEY", "Answer", "HELD_AGAIN", "MAX_CALL_CHARS", "MAX_TEXT_CHARS",
           "MAX_TURNS", "NOT_SURE", "OTHER", "OUTCOMES", "STATE_KEY", "TRACE_KEY", "WRITTEN_AGAIN", "answer",
           "asked_again", "call_again", "may_propose", "pending_refused", "picked", "picks_nobody",
           "refused_record", "refused_stamp", "trace_entry", "who_is_who"]

#: Session state: what the refusal left for the next turn.
STATE_KEY = "_refused_message"
#: ``ctx.metadata`` of the turn that REFUSED: ``{"text", "span": [start, end] or None, "names", "call"}``.
ASKED_KEY = "_refused_message_asked"
#: ``ctx.metadata`` of the turn that READ the record: one of :data:`OUTCOMES`.
ANSWER_KEY = "_refused_message_answer"
#: The trace block's name.
TRACE_KEY = "refused_message"

HELD_AGAIN, WRITTEN_AGAIN, NOT_SURE, OTHER = "held_again", "written_again", "not_sure", "other"
#: ``OTHER``: the message named nobody.
OUTCOMES = frozenset({HELD_AGAIN, WRITTEN_AGAIN, NOT_SURE, OTHER})

#: The answer, and one more when you asked again which of several (:func:`asked_again`).
MAX_TURNS = 2
#: A longer request, or a longer call, is not kept: the state is stored, and the reply still asks. Nor is a longer
#: message a short answer.
MAX_TEXT_CHARS = 4000
MAX_CALL_CHARS = 4000

#: The part each word of an answer plays in it, folded: "bom dia, é a professora X" is ``hello , is the title X``. A
#: word of two lists plays the part of the last one.
_PART = {plain(word): part for part, words in (
    ("yes", AFFIRMATIVE_WORDS | YES_COMPANIONS | {"si", "mesma", "gentileza", "ah", "ai", "bom"}),
    ("does", AFFIRMATIVE_WORDS & (CONFIRMING_WORDS | MOVING_WORDS)
             | SENDING_WORDS | {"pode", "envia", "envie", "mande"}),
    ("tell", {"avisa", "avise", "avisar"}),
    ("title", TITLES),
    ("she", {"ele", "ela", "ella", "him", "her"}),
    ("this", THIS | {"ese", "esa", "that"}),
    ("name", {"nome", "name"}),
    ("one", {"pessoa", "dela", "dele", "one", "it"}),
    ("to", DIRECTIONS | {"to"}),
    ("the", {"a", "o", "the"}),
    ("is", {"e", "eh", "era", "es", "is", "s", "ser"}),
    ("meant", {"quis", "dizer"}),
    ("me", {"eu"}),
    ("now", {"agora", "já"}),
    ("slip", {"ops", "corrigindo"}),
    ("sorry", {"desculpa", "desculpe", "errei", "opa"}),
    ("thanks", {"obrigado", "obrigada"}),
    ("hello", {"bom dia", "boa tarde", "boa noite", "oi", "ola", "boa", "dia", "tarde", "noite"}),
    ("no", NEGATION_ADVERBS)) for word in words}
#: A please that ends an answer.
_PLEASE = frozenset({"por", "favor"})
#: What points at the one who was suggested: "esse mesmo", "é ela", "isso aí", "that one".
_POINTERS = frozenset(word for word, part in _PART.items() if part in ("she", "this")) | {"isso"}
#: What may stand around a name or a pointer. Not "de": "a da Ana" is a thing of Ana's.
_AROUND = frozenset(word for word, part in _PART.items() if part != "no")
#: The words that stand before any name: "a Ina" is no more the "A Ina Modas" on file than it is another Ina.
_BEFORE_ANY = frozenset("a o e the".split())
#: The words of an answer that call nobody, though a name on file has them, but where a name comes (:func:`_called`).
#: With a Kevin Sim, a Turma A and a Turma Pro there, "sim", "é a Ina" and "manda pro Rui" call none of them, and
#: "o Sim", "manda pra A" and "isso, Pro" may. Any other word may be who is meant wherever it stands: "pessoa",
#: "claro", "ella".
_NOBODYS = TITLES - NAMES_TOO | {"bom dia", "boa tarde", "boa noite"} | frozenset(
    "a o e the is s nome name sim isso ok okay yes nao por to para pra pro ao aos".split())
#: The parts that a name comes after, and the ones that stand there with no name: "para o Rui", "avisa e manda".
_BEFORE_A_NAME = {"the": (), "to": ("the",),
                  **dict.fromkeys(("title", "tell", "meant", "name", "name is", "one is"), ("the", "is"))}
#: A word of an answer. A greeting is one: "bom dia" is no word of "Centro Dia".
_WORD_RE = re.compile(r"(?:bom\s+dia|boa\s+(?:tarde|noite))(?![^\W_])|[^\W_]+", re.IGNORECASE)
#: What parts no two words: a colon introduces ("o nome: Ana"), and the others only dress one ("*não* é a Ana").
_DRESS = frozenset(":*_~@`´'\"“”‘’«»")
#: What leaves in doubt whom an answer picks, read in the parts of its words. X is the name, or the pronoun when there
#: is none.
_DOUBT_RE = re.compile(r"""
    .\ no\b | ^no\b(?!\ ,)                                  # a no with no mark after it: "não pode ser a X"
  | \b(?:hello|thanks)\ (?:,\ )?X                            # X is called: "obrigado, X"
  | \b(?:hello|thanks|sorry)\ (?:(?:to|the)\ )+X             # …or thanked: "obrigado à X"
  | \bme\ (?:,\ )?(?:(?:to|the)\ )*X                         # "eu, a X"
  | (?<!does\ )(?<!tell\ )\bnow\ (?:,\ |is\ )?(?:(?:to|the)\ )*X  # "agora a X", and not "manda agora para a X"
  | ^(?!.*\b(?:is|to|tell|meant|name)\ (?:the\ )?X)         # nothing introduces X ("é a X", "manda para X"), and it…
     .*X\ (?:(?:,\ )?hello|(?:yes\ )*(?:now|does|tell))     # …is greeted, or does something: "a X já", "a X confirma"
  | X\ (?:yes\ )*(?:to|meant)                               # "a X quis dizer"
  | X\ (?:yes\ )*me\b(?!\ (?:sorry|meant))                  # "a X eu", and not "a X, eu errei"
  | X\ (?:yes\ )*the(?!\ (?:title|name|one))                # "a X o avisa", and not "é a X a professora"
  | X\ (?:yes\ )*is(?!\ (?:the\ )?(?:name|one|yes)\b)       # "a X e ela", and not "X é o nome"
  | \b(?:she|this|one|title|me)\ (?:(?:yes|now)\ )*(?:does|tell)    # somebody else does something: "ela avisa a X"
  | \b(?:she|this|one|title)\ meant | \bis\ title            # "ela quis dizer a X", "é professora, a X"
    """, re.VERBOSE)
#: Somebody who was NOT suggested has to be said: after a word that introduces them ("é a X", "manda para X"), or
#: alone but for a no or a slip ("não, X", "ops, X"). "Isso, X" may say yes to one and call the other.
_SAID_RE = re.compile(r"""
    ^(?!.*\bnow\ (?:does|tell)\b.*X)                         # "agora avisa a X" asks for one more thing
     (?!.*\b(?:she|this)\b.*\ (?:to|does|tell)\ (?:the\ )?X)   # "é ela, avisa a X" speaks of two
     (?!(?=.*\bhello\b).*\bis\ (?:the\ )?X)                   # "oi, é a X" may be who is writing
     .*\b(?:is|the|tell|(?:to|meant|name)(?:\ ,)?)\ X          # "é, X" is a yes, and "quis dizer... X" is X
  | ^(?:no\ ,\ )?(?:slip\ (?:,\ )?)*X$
    """, re.VERBOSE)
#: With no accent it is "é", or "and": "sim e o Rui" is two people. After a no it can only be the first, "não, e o Rui",
#: unless somebody is there before it: "não, ela e o Rui". "O nome dela e Ana" has nobody there.
_AND_RE = re.compile(r"(?<![^\W_])[eE](?![^\W_]|[\u0300-\u036f])")
_SOMEBODY = frozenset(word for word, part in _PART.items() if part in ("she", "this", "title", "me")) | {"pessoa"}
#: Right after a name, these make it no answer to "whom is it for?": what somebody would do ("para a Ana avisar"), and
#: whose they are ("a secretária dela").
_NOT_FOR_THEM = frozenset("avisar mandar enviar confirmar aceitar dela dele".split())
#: What follows one of these is a thing of somebody's: "é da Ana".
_OF = frozenset("da do das dos".split())
#: The no that a name may come after: "não, é o Rui". "Nunca o Rui" names nobody.
_NO = "nao"
#: The one that names nobody with a person's name right after it, "no Rui". In "no Grupo Azul" it is "in the".
_NO_OR_IN_THE = "no"


# ── the record ────────────────────────────────────────────────────────────────────────────────

def _call(raw: Any) -> "Optional[dict[str, Any]]":
    tool, args = call_parts(raw)
    try:
        size = len(json.dumps(args, ensure_ascii=False))
    except (TypeError, ValueError, RecursionError):
        return None
    if not TOOL_NAME_RE.fullmatch(tool) or not args or size > MAX_CALL_CHARS:
        return None
    return {"tool": tool, "arguments": args}


def _words_of(text: str) -> "list[str]":
    return [plain(m.group()) for m in TYPED_WORD_RE.finditer(text)]


def _typed_again(text: str, start: int, end: int) -> bool:
    """Are the words of this place somewhere else in the text too? "The teacher is off, tell the teacher"."""
    said = _words_of(text[start:end])
    return any(said == part[i:i + len(said)] for part in (_words_of(text[:start]), _words_of(text[end:]))
               for i in range(len(part)))


def refused_stamp(text: Any, place: "Optional[Sequence[int]]", names: "Optional[Sequence[str]]", call: Any,
                  *, max_names: int, acted: bool = False) -> "Optional[dict[str, Any]]":
    """What the turn that refused stamps under :data:`ASKED_KEY`, or ``None`` when there is nothing to keep.

    ``text`` is the contact's request, and ``place`` where in it the name was typed (``(start, end)``), or
    ``None`` when they typed none. A place that cannot be read is no record. Words typed twice have no place:
    one of the two may not be the recipient. ``names`` are the ones the reply suggested, which may be none.
    ``call`` is the refused call. Give it only when ONE message was refused: an answer names one person.
    ``acted`` says that the turn also DID something. The request may run again (:data:`WRITTEN_AGAIN`), and
    that would be done twice: nothing is kept."""
    kept = None if acted else _call(call)
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS or kept is None:
        return None
    span = None
    if place is not None:
        if not isinstance(place, (list, tuple)) or len(place) != 2 or not all(map(is_count, place)):
            return None
        if not place[0] < place[1] <= len(text):
            return None
        if not _typed_again(text, *place):
            span = [place[0], place[1]]
    return {"text": text, "span": span, "names": closed_names(names, max_names=max_names, min_names=1),
            "call": kept}


def _stamped(raw: Any, max_names: int) -> "Optional[dict[str, Any]]":
    return refused_stamp(raw.get("text"), raw.get("span"), raw.get("names"), raw.get("call"),
                         max_names=max_names) if isinstance(raw, Mapping) else None


def refused_record(stamp: Any, *, persona_id: str, exempt_personas: "Collection[str]", now: float,
                   max_names: int) -> "Optional[dict[str, Any]]":
    """The session record for the next turn, from what the turn stamped, or ``None``. A persona of
    ``exempt_personas`` leaves none."""
    kept, persona, at = _stamped(stamp, max_names), persona_of(persona_id, exempt_personas), instant(now)
    return {**kept, "persona": persona, "at": at, "turns": 0} if kept and persona and at is not None else None


def pending_refused(state: "Optional[Mapping[str, Any]]", *, now: float, ttl_s: "Union[float, NoClock]",
                    max_names: int) -> "Optional[dict[str, Any]]":
    """The record of the state, checked field by field and inside the clock, or ``None``. Do not carry it
    over a turn: an answer is the NEXT message. Read none on a turn your agent opened, with a live proposal
    (its yes is the proposal's), or when something else asked a question since."""
    rec: Any = state.get(STATE_KEY) if isinstance(state, Mapping) else None
    kept = _stamped(rec, max_names)
    if kept is None or not inside(rec.get("at"), now=now, ttl_s=ttl_s):
        return None
    persona, turns = rec.get("persona"), rec.get("turns")
    if not isinstance(persona, str) or not PERSONA_ID_RE.fullmatch(persona):
        return None
    if not is_count(turns) or turns >= MAX_TURNS:
        return None
    return {**kept, "persona": persona, "at": instant(rec.get("at")), "turns": turns}


def asked_again(rec: "Optional[Mapping[str, Any]]") -> "Optional[dict[str, Any]]":
    """The record for the next state when you asked "which of them?" again (:func:`picks_nobody`), or
    ``None``."""
    kept = dict(rec or {})
    turns = kept.get("turns")
    return {**kept, "turns": turns + 1} if is_count(turns) and turns + 1 < MAX_TURNS else None


# ── whom the message names ────────────────────────────────────────────────────────────────────

def picked(text: Any, rec: "Optional[Mapping[str, Any]]", *, people: "Optional[Iterable[str]]",
           words: ChoiceWords, max_names: int, search_name: "Optional[SearchName]" = None,
           alike: "Optional[Callable[[str, str], bool]]" = None) -> str:
    """The registered name of the ONE person this message answers the refusal with, or ``""``. Never raises.

    ``people`` are the registered names the contact may write to, and ``None`` when nobody could read them:
    then only the suggested ones count. ``search_name`` has to answer as your SEND does: a near miss is not
    found. A number alone may be the one of a name ("o 28"), but not where it may be counting the suggested ones:
    "1" is no "Room 1" that nobody spoke of. ``alike(a, b)`` says that two words, folded, may be one name misspelt, as
    for :func:`who_is_who`: "o Luiz" may be the Luis Prado you suggested, with a Luiz Moreira on file. With none, only a
    piece of a name is seen, "Val" of "Valquiria".

    An answer that leaves a doubt names nobody (the docstring of this module), and neither does one longer than
    :data:`MAX_TEXT_CHARS`. What this cannot see: a little word that is the name of somebody who is NOT in ``people``
    ("é a Ella" is "it is her" then). "Sim, é o Rui", of a Rui nobody suggested, is that Rui: who is introduced is
    who is chosen. An answer that is a registered name, word for word, is that person: "Kevin Sim". A title alone is
    nobody's name: "isso, a professora" is a yes. After the no of Spanish and of English a name is not read: "no, es
    Rui" names nobody. And a nickname that ``alike`` does not know, and that is neither the start of the name nor four
    letters of its end: "a Bia" is the Bia on file, though you suggested a Beatriz."""
    try:
        raw = unicodedata.normalize("NFC", str(text or ""))                             # "não" with its accent apart
        if not rec or len(raw) > MAX_TEXT_CHARS:
            return ""
        names, typed = list(rec["names"]), _typed(raw)
        yes = is_bare_affirmative(raw) or is_whole_message(raw, WHOLE_YES_PHRASES)
        if not yes and (has_question_mark(raw) or has_held_back_mark(raw) or ties_another_thing(raw)
                        or next((one.word for one in typed if one.word not in _AROUND), "") in _OF
                        or any(one.word == _NO_OR_IN_THE and not is_nobodys(other.word)
                               for one, other in zip(typed, typed[1:]))):
            return ""
        reach = list(dict.fromkeys(map(one_line, people or ())))
        on_file = {name: _on_file(name) for name in (*names, *reach)}
        if yes:
            name = names[0] if len(names) == 1 else ""
        else:
            name = (chosen(raw, names, words=words, max_names=max_names, search_name=search_name)
                    or _named(raw, typed, names, reach, on_file, search_name))
        if not name or _names_another(typed, name, on_file, words.ordinals):
            return ""
        said = _parts(typed, on_file[name].pairs)
        if _DOUBT_RE.search(said) or name not in names and not (
                _SAID_RE.search(said) and _is_somebody_else(typed, name, rec, on_file, alike)):
            return ""
        return name
    except Exception:      # noqa: BLE001 — an answer nobody can read names nobody
        return ""


#: Two words side by side, and whether a mark parts them.
_Pair = Tuple[str, bool, str]


class _Word(NamedTuple):
    """A word of an answer or of a name, folded: where it is, and whether a mark parts it from the one before."""

    word: str
    start: int
    end: int
    apart: bool


def _typed(raw: str) -> "list[_Word]":
    out: "list[_Word]" = []
    for m in _WORD_RE.finditer(raw):
        gap = raw[out[-1].end:m.start()] if out else ""
        apart = gap != "-" and (len(f".{gap}.".splitlines()) > 1 or any(                              # "Turma-A"
            not (ch.isspace() or ch in _DRESS or unicodedata.category(ch) in ("Cf", "Mn")) for ch in gap))
        of_a_title = gap.strip() == "." and out[-1].word in TITLES                                    # "Prof. Ana"
        out.append(_Word(plain(one_line(m.group())), m.start(), m.end(), apart and not of_a_title))
    return out


def _pairs(words: "Sequence[_Word]") -> "set[_Pair]":
    """The words that stand side by side, and whether a mark parts them. A title is its first letter: "Prof. Ana" and
    "a professora Ana"."""
    return {(one.word[0] if one.word in TITLES else one.word, other.apart, other.word)
            for one, other in zip(words, words[1:]) if one.word not in _BEFORE_ANY}


class _Name(NamedTuple):
    """A registered name: its words, and the ones that stand side by side."""

    words: "list[str]"
    pairs: "set[_Pair]"


def _on_file(name: str) -> _Name:
    """``name`` as an answer may say it. A mark of the name may be left out ("Turma 1 - A", "a turma 1 A"), and one of
    the answer is meant: "é a Dalva, claro" is no Dalva Claro."""
    words = _typed(unicodedata.normalize("NFC", name))
    pairs = _pairs(words)
    return _Name([one.word for one in words], pairs | {(one, False, other) for one, _, other in pairs})


def _of_the_name(typed: "Sequence[_Word]", i: int, own: "set[_Pair]") -> bool:
    """Is ``typed[i]`` of the name whose pairs are ``own``? A little word is when it stands beside another word of it."""
    part = _PART.get(typed[i].word)
    return part is None or part != "no" and bool(_pairs(typed[max(i - 1, 0):i + 2]) & own)


def _parts(typed: "Sequence[_Word]", own: "set[_Pair]") -> str:
    """The part each word plays in the answer (:data:`_PART`), with X for the name whose pairs are ``own``, and a
    comma where a mark parts two of them."""
    parts: "list[str]" = []
    while typed and typed[-1].word in _PLEASE:                                                # "X, por favor" is X
        typed = typed[:-1]
    for i, one in enumerate(typed):
        part = _PART.get(one.word, "X")
        if _of_the_name(typed, i, own) or parts[-1:] == ["X"] and one.word in ("mesmo", "mesma"):
            part = "X"
        parts += [","] * one.apart + [part]
    if "X" not in parts:                                                                     # it only points: "é ela"
        parts = [{"she": "X", "this": "yes"}.get(part, part) for part in parts]
    return re.sub(r"(?:title )*X(?: (?:, )?X)*", "X", " ".join(parts))


def _called(typed: "Sequence[_Word]") -> "set[str]":
    """The words that stand where a name does: after a part of :data:`_BEFORE_A_NAME` ("o Sim", "avisa Sim", "o nome é
    Sim"), and an article or a direction that leads to nothing ("manda pra A", "isso, Pro"). A title is no name."""
    parts = [_PART.get(one.word, "X") for one in typed]
    out: "set[str]" = set()
    for i, (one, part) in enumerate(zip(typed, parts)):
        before = [] if one.apart else parts[max(i - 2, 0):i]
        if part not in ("title", "name") and (
                any(part not in _BEFORE_A_NAME.get(" ".join(said), (part,)) for said in (before, before[-1:]))
                or part in ("the", "to") and all(after.apart for after in typed[i + 1:i + 2])):
            out.add(one.word)
    return out


def _names_another(typed: "Sequence[_Word]", name: str, on_file: "Mapping[str, _Name]",
                   ordinals: "Collection[str]") -> bool:
    """May the answer name somebody else who is on file, and not ``name``? A word of theirs in it may be the little
    word, or be them, and nothing says which: "claro", "é essa pessoa", "isso, o Pessoa". One that calls nobody does
    it after another word of theirs, whatever parts the two ("Turma - A", "o Rui, sim" and a Rui Sim), and before one
    when nothing more was named: "a prof Ana" may be the "Prof. Ana" on file, and "a prof Ana Lima" may not."""
    said, own = {one.word for one in typed}, on_file[name]
    named = said.difference(_PART)
    may_be = said.difference(own.words, _NOBODYS - _called(typed), ordinals)
    beside = {(one, False, other) for one, _, other in _pairs(typed)} - own.pairs
    after = {pair for pair in beside if pair[2] in _PART}
    return any(may_be.intersection(theirs.words)
               or theirs.pairs & (beside if named.issubset(theirs.words) else after)
               for one, theirs in on_file.items() if one != name)


def _is_somebody_else(typed: "Sequence[_Word]", name: str, rec: "Mapping[str, Any]", on_file: "Mapping[str, _Name]",
                      alike: "Optional[Callable[[str, str], bool]]") -> bool:
    """Is ``name``, that nobody suggested, plainly none of the ones ``rec`` says were, and whom the message is for? "A
    Val" may be the Valquiria who was suggested, and a Val Ramos on file; "a Val Ramos" is the second. A no says that the
    suggested one is not meant, unless what follows is what they had typed first."""
    said = {i for i in range(len(typed)) if _of_the_name(typed, i, on_file[name].pairs)}
    for i, one in enumerate(typed):
        if one.word in _NOT_FOR_THEM and not one.apart and i not in said:
            if next((j for j in reversed(range(i)) if j in said or _PART.get(typed[j].word) not in ("yes", "now")),
                    None) in said:
                return False
    words, first = {typed[i].word for i in said}, rec["text"][slice(*rec["span"])] if rec.get("span") else ""
    if typed[0].word == _NO and not words.issubset(_words_of(first)):
        return True
    return not any(all(_may_say(word, on_file[near].words, alike) for word in words) for near in rec["names"])


def _may_say(word: str, words: "Sequence[str]", alike: "Optional[Callable[[str, str], bool]]") -> bool:
    """May ``word`` be one of ``words``, the ones of a name, said another way: "Val" of "Valquiria", or "Valquiria" of
    "Val"? A number is only itself."""
    same = alike or (lambda one, other: False)
    return word in words or not word.isdecimal() and any(
        _is_like(word, own, same) or _is_like(own, word, same)
        for own in words if own not in _PART and own not in PARTICLES and not own.isdecimal())


def _may_be_and(raw: str, typed: "Sequence[_Word]", own: "set[_Pair]") -> bool:
    """May an "e" of the answer be "and", and the answer two people (:data:`_AND_RE`)?"""
    ands = [i for i, one in enumerate(typed) if _AND_RE.match(raw, one.start)]
    if typed[0].word != _NO:
        return bool(ands)
    somebody = next((i for i, one in enumerate(typed) if i and (one.word in _SOMEBODY or one.word not in _PART)), None)
    return somebody is not None and any(i > somebody and not _of_the_name(typed, i, own) for i in ands)


def _named(raw: str, typed: "list[_Word]", names: "list[str]", people: "list[str]",
           on_file: "Mapping[str, _Name]", search_name: "Optional[SearchName]") -> str:
    """The person a name in ``raw`` stands for, or the one suggested that it points at. ``typed`` are its words, and
    ``on_file`` has those of each registered name."""
    denied = [one.word for one in typed[:1]] == [_NO]
    said = typed[1:] if denied else typed
    on_pairs = {pair for one in on_file.values() for pair in one.pairs}

    def bare(kept: "set[_Pair]") -> "list[_Word]":
        """``said`` with no little word at its two ends, but one of a pair that is ``kept``."""
        start, end = 0, len(said)
        while start < end and said[start].word in _AROUND and not _pairs(said[start:start + 2]) & kept:
            start += 1
        while start < end and said[end - 1].word in _AROUND and not _pairs(said[max(end - 2, 0):end]) & kept:
            end -= 1
        return said[start:end]

    # No article ends an answer: the one of "Turma A" is of the name.
    runs = [bare({pair for pair in on_pairs if _PART.get(pair[2]) in ("the", "to", "is")}), bare(on_pairs)]
    if not runs[0] and len(names) == 1 and not denied and _POINTERS.intersection(one.word for one in said):
        return names[0]
    if runs[0] and all(one.word.isdecimal() and int(one.word) <= len(names) for one in runs[0]):              # "1"
        people = []
    if [one.word for one in said] in [theirs.words for theirs in on_file.values()]:      # a name, word for word
        runs = [said]

    def says_only(name: str) -> bool:
        """Is every word said one of ``name``, as the search reads it, or one that goes around a name? The best
        match may leave out a word that asks for something else: "a irmã da Ana", "a Ana já sabe"."""
        own = _AROUND.union(on_file[name].words)
        return all(one.word in own or found_by_name(raw[one.start:one.end], [(name, name)],
                                                    query=raw[one.start:one.end], search_name=search_name)[0] == FOUND
                   for one in said)

    for run in runs[:1] + [run for run in runs[1:] if run != runs[0]]:
        if not run:
            continue
        start, end = run[0].start, run[-1].end
        query = raw[start:end + (raw[end:end + 1] == ")" and "(" in raw[start:end])]        # "Ana Lima (Math)"
        found, near = found_by_name(query, [(n, n) for n in names], query=query, search_name=search_name)
        of_all, name = found_by_name(query, [(n, n) for n in people], query=query, search_name=search_name)
        if found != NOT_FOUND:
            # "Não, a X" says no to X; and a name that is somebody else's, exactly, is not the suggested one.
            if near and not denied and not (of_all == FOUND and name != near) and says_only(near):
                return near
        elif name and not _may_be_and(raw, typed, on_file[name].pairs) and says_only(name):
            return name
    return ""


def picks_nobody(text: Any, rec: "Optional[Mapping[str, Any]]", *, words: ChoiceWords, max_names: int,
                 search_name: "Optional[SearchName]" = None) -> bool:
    """Is a message that :func:`picked` nobody nothing but an answer to SEVERAL suggested names ("sim")? Ask
    again which."""
    return asks_again(text, (rec or {}).get("names", ()), words=words, max_names=max_names, search_name=search_name)


# ── what becomes of the refused message ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class Answer:
    """What the turn does with the refused message, now that ``who.person`` was picked. ``text`` is the
    request the turn runs with, and ``call`` the call to hold, only for :data:`HELD_AGAIN`."""

    outcome: str
    who: WhoIsWho
    text: str
    call: "Optional[dict[str, Any]]" = None


def _texts(tool: str, args: "Mapping[str, Any]", facts: CallFacts) -> "dict[str, Any]":
    """The arguments that may say whom a message is for: all but its recipient and its time."""
    apart = {facts.recipient_name(tool), facts.schedule_when(tool)}
    return {name: value for name, value in args.items() if name not in apart}


def who_is_who(rec: "Mapping[str, Any]", name: str, *, facts: CallFacts, others: "Optional[Sequence[str]]",
               alike: "Callable[[str, str], bool]", signed_by: "Sequence[str]" = (),
               companies: "Sequence[str]" = ()) -> WhoIsWho:
    """The names the refused message is read against, with ``name`` as whom it is for now."""
    tool, args = call_parts(rec["call"])
    typed = rec["text"][slice(*rec["span"])] if rec["span"] else ""
    return WhoIsWho(person=name, refused=(str(args.get(facts.recipient_name(tool)) or ""), typed),
                    others=others, alike=alike, signed_by=signed_by, companies=companies)


def answer(rec: "Mapping[str, Any]", who: WhoIsWho, *, facts: CallFacts, name_form: "Callable[[str], str]",
           said: str = "") -> "Optional[Answer]":
    """What becomes of the refused message for ``who.person`` (:func:`who_is_who`), or ``None`` when it cannot
    be given to anybody: its tool declares no recipient, or ``name_form`` gives no name.

    ``name_form`` gives a registered name the form a prompt may carry it in: the person it names chose it, and
    here it enters a text the whole turn reads as the contact's. The CALL has the registered name as it is,
    which your send finds. A text that is composed at the send (``facts.composed_when``) is not there to be
    proved.

    ``said`` is the contact's answer. A request with no place for the name comes after it, each on its own
    line, as two messages sent in a row are: what reads the turn has to see where the recipient came from. The
    answer is first because a dictated text goes to the end of its request."""
    tool, args = call_parts(rec["call"])
    recipient, composed = facts.recipient_name(tool), facts.composed_when(tool)
    text, span = rec["text"], rec["span"]
    if not recipient or not who.person:
        return None
    if span is not None:
        try:
            shown = name_form(who.person)
        except Exception:      # noqa: BLE001 — a name with no form enters no text
            shown = ""
        if not isinstance(shown, str) or not shown:
            return None
        text = text[:span[0]] + shown + text[span[1]:]
    elif said:
        text = f"{said}\n{text}"
    if not args.get(composed) and addressee_of(
            _texts(tool, args, facts), who, delivered=facts.delivered_text(tool)) in PROVED:
        return Answer(HELD_AGAIN, who, text, {"tool": tool, "arguments": {**args, recipient: who.person}})
    return Answer(NOT_SURE if span is None else WRITTEN_AGAIN, who, text)


def call_again(rec: "Mapping[str, Any]", ans: "Optional[Answer]", *, persona_id: str,
               offered: "Optional[Collection[str]]") -> "Optional[dict[str, Any]]":
    """The call of ``ans`` when THIS turn may hold it: the persona is the one that was refused, and the tool
    is on the turn's table (an unknown table is no table). Else ``None``, and the executor reads the
    request."""
    if ans is None or ans.call is None or rec.get("persona") != persona_of(persona_id, ()):
        return None
    return dict(ans.call) if ans.call["tool"] in tuple(offered or ()) else None


def may_propose(call: Any, ans: Answer, *, facts: CallFacts) -> bool:
    """May the turn that answered the refusal propose ``call``, read as it will be shown: after everything
    your application changes in a held text?

    The stored call has to be proved here too, because something may have changed its text since. A text
    written now, for a request that names the person, may speak of others, and the conversation still has
    the first name in it: it is refused when it speaks to somebody who is not its recipient, or has that
    name (:data:`~cogno_soma.reply.addressee.ANOTHER`). When the two are plainly two people, or the message
    was refused for a role, a name nobody here knows may be the first one's nickname, and this text has to be
    proved too. A call that goes to no person is not this rule's, and one whose recipient is no text is refused:
    nobody can say whom to read it for."""
    tool, args = call_parts(call)
    person = args.get(facts.recipient_name(tool)) or ""
    if not isinstance(person, str):
        return False
    if not person.strip():
        return True
    others = ans.who.others
    who = replace(ans.who, person=person, others=None if others is None else (*others, ans.who.person))
    read = addressee_of(_texts(tool, args, facts), who, delivered=facts.delivered_text(tool))
    return read in PROVED or read != ANOTHER and ans.outcome != HELD_AGAIN and who.may_be_misspelt


def trace_entry(ctx: Any) -> "Optional[dict[str, Any]]":
    """What the trace keeps of this rule: a count and a closed word, never a name nor a text. ``None`` when
    it did not act on the turn."""
    meta = getattr(ctx, "metadata", None)
    if not isinstance(meta, Mapping):
        return None
    entry: "dict[str, Any]" = {}
    asked, outcome = meta.get(ASKED_KEY), meta.get(ANSWER_KEY)
    if isinstance(asked, Mapping) and isinstance(asked.get("names"), (list, tuple)):
        entry["suggested"] = len(asked["names"])
    if isinstance(outcome, str) and outcome in OUTCOMES:
        entry["outcome"] = outcome
    return entry or None
