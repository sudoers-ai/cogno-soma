"""What a turn does with the action an earlier turn left held.

The confirmation gate held a call, the contact was asked, and now there is a message. It releases
the call, keeps it open or drops it:

* :data:`HOLD_RELEASE`: the message is the yes to THIS call. Execute it.
* :data:`HOLD_CARRY`: the message is about something else. The proposal stays open, so the contact
  may ask a side question and still say yes afterwards.
* :data:`HOLD_DROP`: the proposal is dead. It was refused, answered with another value, or is too
  old. :func:`hold_drop_reason` says which.

**What a yes is.** A word of the lexicon somewhere in a sentence is not one ("manda" opens a new
request as often as it answers an old one). Every word of the message has to be accounted for:

* a bare yes (:func:`is_bare_affirmative`): only affirmatives and the words that come with them, at
  most :data:`BARE_MAX_WORDS`;
* or a whole message of a closed set (:data:`WHOLE_YES_PHRASES`), for the English and Spanish forms
  that are other words in Portuguese;
* or a yes that names what is held (:func:`restates_the_hold`): an affirmative first, a verb that
  goes ahead with that kind of call, and an object that is the held one.

**A word of a yes may belong to another request.** "Confirma com a Ana" and "a Ana confirma" have
somebody else confirm, "manda para a Ana" is a yes only to a send or a charge that goes to her, "manda por
email" is another way and "ok, já já" is later. None of them releases (:mod:`cogno_soma.holds._clause`).

One word outside those and the call is carried. So is a message with a question mark, with a mark of
doubt (:data:`DOUBT_EMOJI`), with a number the held call does not have, or with a letter the lexicons
cannot read. A mark that refuses (:data:`NEGATIVE_EMOJI`) refuses, whatever the words beside it.

**What is held, and what is only beside it.** A yes may repeat the name, the time and the values of the
held call. The name is read from ONE argument, the one a tool declares: a person named in the context of
a message, or in another argument, is somebody else. A time or a value is the call's own when an argument
IS one; written in the text it delivers, it counts only for a call that has none.

**What releases, by construction.** The one path to :data:`HOLD_RELEASE` asks for every host fact as
a literal boolean (``fresh`` and ``reproposed`` ``True``, the others ``False``), for held rows with
a tool and a mapping of arguments, and for the yes above. An unknown fact, a rule that raises and an
unreadable row all carry: nothing is executed and the contact is asked again. The row leaves a log
line, because a yes to it can never release.

**A yes written before the proposal was shown answers something else.** A turn takes seconds, and the
"ok" that was on its way is read over a proposal its author had not seen. Two instants tell
(:func:`written_unread`), and the fact goes in as ``unread``: such a yes is held back, and the proposal is
shown again. :func:`hold_kept_reason` says why a yes did not release.

The lexicons are Portuguese, with the English and Spanish answers people give in a Portuguese
conversation. They are language data and stay in it.

No clock, no store, no environment: how old a hold may get is the caller's, and comes in as
``fresh``. What was shown to whom is kept in :mod:`cogno_soma.holds.proposals`.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Callable, Collection, Mapping, Optional, Sequence

from cogno_anima import metakeys as mk

from cogno_soma.holds import _clause as cl
from cogno_soma.holds._reading import (AFFIRMATIVE_WORDS, DIRECTIONS, DOUBT_EMOJI, NEGATIVE_EMOJI,
                                       NEGATIVE_WORDS, OBJECT_LINKS, THIS, TYPED_WORD_RE, YES_COMPANIONS,
                                       call_parts, has_held_back_mark, has_number,
                                       has_question_mark, has_refusal_mark, has_unread_letter,
                                       held_rows, instant, is_count, plain, points_elsewhere, raw_parts,
                                       refusal_words, shown_with_a_warning, split, words_of)
from cogno_soma.holds.facts import CallFacts, ClockReading, ClockSpans, Fold, Tokenizer
from cogno_soma.holds.immediacy import overrides_the_schedule

__all__ = [
    "ACTION_VERBS", "AFFIRMATIVE_EMOJI", "AFFIRMATIVE_WORDS", "BARE_MAX_WORDS", "CANCEL", "CHARGE",
    "DOUBT_EMOJI", "DROP_COUNTER_HOUR", "DROP_COUNTER_NUMBER", "DROP_NEGATIVE", "DROP_NO_HOLD", "DROP_STALE",
    "HELD_TURNS_KEY", "HELD_UNDELIVERED_KEY", "HOLD_CARRY", "HOLD_DROP", "HOLD_DROP_REASONS",
    "HOLD_KEPT_REASONS", "HOLD_RELEASE", "HoldRules", "KEPT_NOT_DELIVERED", "KEPT_NOT_SHOWN",
    "KEPT_UNKNOWN_FACT", "KEPT_UNREADABLE_ROW", "KEPT_WRITTEN_BEFORE", "KINDS", "MAX_READ_CHARS",
    "NEGATION_ADVERBS", "NEGATIVE_EMOJI",
    "NEGATIVE_WORDS", "RECORD", "REMOVE", "REPROPOSED_TURN_KEY", "RESTATED_MAX_WORDS", "SEND",
    "WHOLE_NO_PHRASES", "WHOLE_YES_PHRASES", "clear_hold", "clock_hours", "confirm_stamp",
    "decide_hold", "has_affirmative", "held_tool_names", "hold_drop_reason", "hold_kept_reason",
    "hold_refused", "is_bare_affirmative", "is_bare_answer", "is_decision", "is_negative",
    "is_whole_message", "live_hold",
    "names_another_number", "names_another_time", "only_closed_words", "restates_the_hold",
    "says_yes_somewhere", "says_yes_to", "whole_message_words", "without_own_mention",
    "without_the_clock", "written_unread"]

logger = logging.getLogger(__name__)

# ── the lexicons ──────────────────────────────────────────────────────────────────────────────

#: An emoji sent alone confirms too.
AFFIRMATIVE_EMOJI = ("👍", "✅", "🆗", "👌", "🙏", "✔️", "☑️")
#: The adverbs that turn a sentence round ("ok, mas não quero"). The verbs of
#: :data:`NEGATIVE_WORDS` are not here: "sim, pode cancelar" says yes to a held cancellation.
NEGATION_ADVERBS = frozenset({"não", "nao", "nunca", "jamais"})

#: The English and Spanish answers, as a WHOLE message only. "no" is also the Portuguese "em + o"
#: ("pode marcar no sábado") and "si" a pronoun ("guarde para si"), so neither can be a word of the
#: lexicons above. A form outside the sets ("no, don't send it") is carried: nothing goes out.
WHOLE_NO_PHRASES = frozenset({"no", "no gracias", "no thanks"})
WHOLE_YES_PHRASES = frozenset({"sí", "si", "yes", "yes go ahead", "sí adelante", "si adelante"})

#: "pode <verb>" with nothing after it: the go-ahead that names no object. The verbs are a closed
#: set and never "any infinitive": "pode esquecer", "pode esperar" and "pode deixar" have the same
#: form and mean no. They are generic, so they go ahead with whatever is held.
_GO_AHEAD_BEFORE = frozenset({"pode"})
_THANKS = frozenset({"obrigado", "obrigada"})
_GO_AHEAD_VERBS = frozenset({"mandar", "enviar", "seguir", "prosseguir", "continuar", "confirmar",
                             "fazer"})

#: Words that say something else even when a held name has them: a doubt or a change, a day or a part
#: of it, a number. "Sim, sexta" over a held "Turma de Sexta" is another day. They count as the name
#: only when the message says ALL of it.
_NEVER_A_NAME = frozenset({
    "no", "nem", "sem", "se", "mas", "porém", "talvez", "acho", "quase", "exceto", "menos", "espera",
    "espere", "peraí", "aguarda", "aguarde", "segura", "calma", "deixa", "deixe",
    "cancele", "desmarque", "antes", "depois", "ainda", "outro",
    "outra", "outros", "outras", "errado", "errada", "troca", "troque", "trocar", "muda", "mude",
    "mudar",
    "hoje", "amanhã", "ontem", "segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo",
    "semana", "mês", "dia", "feriado", "cedo", "tarde", "noite", "manhã", "madrugada", "janeiro",
    "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
    "novembro", "dezembro",
    "um", "uma", "dois", "duas", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez",
    "onze", "doze", "treze", "catorze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito",
    "dezenove", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta",
    "noventa", "cem", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos",
    "setecentos", "oitocentos", "novecentos", "mil", "meia", "metade", "dobro"})

#: A name that opens with one of these is somebody that belongs to another: "Mãe da Ana" is not Ana. Folded,
#: in the languages a record is described in.
_SOMEBODYS = frozenset("""
    mae pai filho filha irmao irma avo tio tia primo prima neto neta sobrinho sobrinha esposo esposa marido mulher
    namorado namorada noivo noiva sogro sogra genro nora cunhado cunhada padrasto madrasta enteado enteada padrinho
    madrinha amigo amiga vizinho vizinha responsavel mother father mom dad son daughter brother sister wife husband
    madre padre hijo hija hermano hermana abuelo abuela""".split())

#: How many words a bare yes may have.
BARE_MAX_WORDS = 4
#: How many words a yes that restates the held object may have. The closed words are the guard;
#: this bounds a message long enough to be something else.
RESTATED_MAX_WORDS = 12
#: How much of a message, and of one held argument, is read for a time of day. A longer message is
#: never a yes.
MAX_READ_CHARS = 4096

# ── the kinds of held call ────────────────────────────────────────────────────────────────────

SEND, RECORD, REMOVE, CANCEL, CHARGE = "send", "record", "remove", "cancel", "charge"
KINDS = frozenset({SEND, RECORD, REMOVE, CANCEL, CHARGE})
#: The kinds that go to somebody. Over any other, "manda para a Ana" is a new request.
_DELIVERS = frozenset({SEND, CHARGE})

#: The verbs that NAME an action, and the kind of held call each one goes ahead with. None of them
#: is a yes by the text alone: "pode gerar", said over a held message, is about something else.
ACTION_VERBS: "Mapping[str, str]" = {
    "registrar": RECORD, "lançar": RECORD, "apagar": REMOVE, "cancelar": CANCEL, "desmarcar": CANCEL,
    "gerar": CHARGE}

# ── the answers, and the keys of the session state ────────────────────────────────────────────

HOLD_RELEASE = "release"
HOLD_CARRY = "carry"
HOLD_DROP = "drop"

DROP_NO_HOLD = "no_hold"                # nothing was held
DROP_STALE = "stale"                    # past the caller's clock, or past ``max_turns``
DROP_NEGATIVE = "negative"              # the contact refused it
DROP_COUNTER_HOUR = "counter_hour"      # an answer with a time the held call does not have
DROP_COUNTER_NUMBER = "counter_number"  # a yes with a value no held argument has
#: Closed, one per branch that drops.
HOLD_DROP_REASONS = frozenset({DROP_NO_HOLD, DROP_STALE, DROP_NEGATIVE, DROP_COUNTER_HOUR,
                               DROP_COUNTER_NUMBER})

KEPT_NOT_DELIVERED = "not_delivered"    # the reply that showed the proposal never arrived
KEPT_WRITTEN_BEFORE = "written_before"  # the yes was written before the proposal was read
KEPT_NOT_SHOWN = "not_reproposed"       # the last thing read from you did not show the proposal
KEPT_UNKNOWN_FACT = "unknown_fact"      # a fact that is no boolean
KEPT_UNREADABLE_ROW = "unreadable_row"  # a held row nobody could run
#: Closed, one per branch that holds a YES back. The proposal stays, and is shown again.
HOLD_KEPT_REASONS = frozenset({KEPT_NOT_DELIVERED, KEPT_WRITTEN_BEFORE, KEPT_NOT_SHOWN, KEPT_UNKNOWN_FACT,
                               KEPT_UNREADABLE_ROW})

#: State: how many turns the hold has survived. Absent is zero.
HELD_TURNS_KEY = "held_turns"
#: State: the number of the turn whose reply last showed the proposal
#: (:mod:`cogno_soma.holds.reproposal`).
REPROPOSED_TURN_KEY = "held_reproposed_turn"
#: State: the reply that carried the proposal never reached the contact. Whoever delivers writes it. While it is there
#: no yes releases, whatever ``reproposed`` says, and :func:`cogno_soma.holds.reproposal.stamp` takes it out.
HELD_UNDELIVERED_KEY = "held_undelivered"


@dataclass(frozen=True)
class HoldRules:
    """What one deployment declares, once, for every reading of a held call.

    ``facts`` and ``clock_spans`` are described in :mod:`cogno_soma.holds.facts`. ``tokens`` splits a
    text into the words names are compared by; ``fold`` folds a text for comparison.

    ``max_turns`` is how many turns a proposal nobody answered may stay open. It has no default: a
    hold with no end is committed one day by an "ok" that belongs to another conversation.

    ``tool_kinds`` names the kind (:data:`KINDS`) of the tools that :data:`ACTION_VERBS` are for. A
    tool that sends a text to a person is :data:`SEND` by its own declaration and is not listed. A
    tool in neither is released by a yes that names no action, and by no action verb.

    ``send_imperatives`` ("envie", "manda") and ``message_nouns`` ("mensagem", "aviso") are the forms
    your agent's own proposals use for sending; they are read only when ONE message is held. The name of a
    channel ("email") is a noun only if every one of your sends goes by it: "manda o email" over a send
    that goes another way asks for a change.

    ``object_args`` maps a tool to the argument that names what its call is for, and wins over
    ``facts.recipient_name``. A tool in neither is named by its only text argument. With two of them
    ("user" and "description") none names it, because "sim, a Ana" may be the wrong one, and the bare yes
    is what releases it. Over a send or a charge, "para a Ana" is read only when the recipient is
    DECLARED, by ``facts.recipient_name`` or here: so what you declare here for a charge has to be whom it
    goes to, and never its description."""

    facts: CallFacts
    clock_spans: ClockSpans
    tokens: Tokenizer
    fold: Fold
    max_turns: int
    tool_kinds: "Mapping[str, str]"
    send_imperatives: "Collection[str]"
    message_nouns: "Collection[str]"
    object_args: "Mapping[str, str]" = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not is_count(self.max_turns):
            raise ValueError("max_turns must be a whole number of turns, zero or more")
        if not set(self.tool_kinds.values()) <= KINDS:
            raise ValueError("tool_kinds names a kind that is not one of KINDS")
        if isinstance(self.send_imperatives, str) or isinstance(self.message_nouns, str):
            raise ValueError("send_imperatives and message_nouns are collections of words")

    def folded(self, words: "Collection[str]") -> "frozenset[str]":
        return frozenset(t for w in words for t in split(w, self.tokens))

    @cached_property
    def _yes(self) -> "frozenset[str]":
        return self.folded(AFFIRMATIVE_WORDS)

    @cached_property
    def _filler(self) -> "frozenset[str]":
        return self.folded(YES_COMPANIONS) | OBJECT_LINKS

    @cached_property
    def _imperatives(self) -> "frozenset[str]":
        return self.folded(self.send_imperatives)

    @cached_property
    def _nouns(self) -> "frozenset[str]":
        return self.folded(self.message_nouns)

    @cached_property
    def _never_a_name(self) -> "frozenset[str]":
        return self.folded(_NEVER_A_NAME | NEGATIVE_WORDS | NEGATION_ADVERBS) | self._yes | self._filler

    @cached_property
    def _go_before(self) -> "frozenset[str]":
        return self.folded(_GO_AHEAD_BEFORE)

    @cached_property
    def _go_verbs(self) -> "frozenset[str]":
        return self.folded(_GO_AHEAD_VERBS)

    @cached_property
    def _parts(self) -> "dict[str, str]":
        """The part each word of the lists plays in a sentence (:mod:`cogno_soma.holds._clause`). What is
        not here is only beside the yes."""
        parts = {"e": cl.JOINS, "agora": cl.NOW, "já": cl.NOW, "ser": cl.IS, "tá": cl.IS, "ta": cl.IS}
        for part, words in ((cl.LINK, OBJECT_LINKS), (cl.THAT, THIS), (cl.DIRECTION, DIRECTIONS),
                            (cl.MOVES, cl.MOVING_WORDS), (cl.AGREES, cl.AGREEING_WORDS),
                            (cl.CONFIRMS, cl.CONFIRMING_WORDS), (cl.SENDS, cl.SENDING_WORDS),
                            (cl.GO, _GO_AHEAD_BEFORE)):
            parts.update(dict.fromkeys(words, part))
        return {t: part for word, part in parts.items() for t in split(word, self.tokens)}

    @cached_property
    def _action_verbs(self) -> "dict[str, str]":
        return {t: kind for verb, kind in ACTION_VERBS.items() for t in split(verb, self.tokens)}

    def kind_of(self, tool: str) -> str:
        """The kind of a held tool: what it declares, else ``tool_kinds``, else ``""``."""
        return SEND if self.facts.delivered_text(tool) else self.tool_kinds.get(tool, "")

    def target_of(self, tool: str) -> str:
        """The argument with whom or where a call goes to, or ``""``: the recipient the tool declares, else
        its ``object_args``. Only a send and a charge go to somebody."""
        if self.kind_of(tool) not in _DELIVERS:
            return ""
        return self.facts.recipient_name(tool) or self.object_args.get(tool, "")


# ── reading a message ─────────────────────────────────────────────────────────────────────────

_ASCII_QUESTION = "?"
_DIGIT_RE = re.compile(r"\d")
#: A number as a person types it and as an argument carries it: digits joined by the separators of a
#: date, an amount or a version. Compared whole; "27/11" is not "27-11".
_NUMBER_RE = re.compile(r"\d+(?:[./:,\-]\d+)*")
#: What a percent is written with. "90%" is no 90, whatever is held: the sign is part of the number.
_PERCENT = "%\uff05\u066a\u2030"
_PERCENT_RE = re.compile(rf"[{_PERCENT}]")
_VALUE_RE = re.compile(rf"({_NUMBER_RE.pattern})(\s*[{_PERCENT}])?")
#: A sign or a separator glued to the front of a number ("-50" and ".5" are not 50 and 5), and a mark that
#: makes it an estimate: "~90", "> 90", "90+".
_SIGNED_RE = re.compile(r"(?<!\w)[-\u2212+.,*/^]\d|[~\u223c\u2248\u00b1<>\u2264\u2265\u2260]\s*\d"
                        r"|\d\s*[+~*^\u223c\u2248\u00b1]|\d[-\u2212/](?!\d)")


def whole_message_words(text: str) -> "Optional[str]":
    """The words of ``text``, lower-cased and joined by one space, punctuation out, or ``None``
    when it cannot be read as one whole answer: it asks, it has a mark that refuses or doubts, it has a
    number, or it has a letter the lexicons do not read. Never raises."""
    raw = str(text or "")
    if (has_question_mark(raw) or has_held_back_mark(raw) or has_number(raw)
            or has_unread_letter(raw)):
        return None
    return " ".join(words_of(raw))


def is_whole_message(text: str, phrases: "Collection[str]") -> bool:
    """Is ``text`` exactly one of ``phrases``, case and punctuation ignored?"""
    return whole_message_words(text) in phrases


def _is_whole_refusal(text: str) -> bool:
    # Wider than :func:`is_whole_message` on purpose: beside a "no", a letter or a mark nobody can
    # read is no reason to keep the proposal open.
    return (_ASCII_QUESTION not in text and not _DIGIT_RE.search(text)
            and " ".join(words_of(text)) in WHOLE_NO_PHRASES)


def has_affirmative(text: str) -> bool:
    """Is SOME word of ``text`` an affirmative, with no negation adverb and no mark that refuses in it?
    It says nothing about the rest of the message, so it is never a confirmation by itself."""
    raw = str(text or "")
    if is_whole_message(raw, WHOLE_YES_PHRASES):
        return True
    if refusal_words(raw) & NEGATION_ADVERBS or has_refusal_mark(raw):
        return False
    return any(e in raw for e in AFFIRMATIVE_EMOJI) or bool(set(words_of(raw)) & AFFIRMATIVE_WORDS)


def is_negative(text: str) -> bool:
    """Is there a refusal in ``text``: a word of :data:`NEGATIVE_WORDS`, an emoji of
    :data:`NEGATIVE_EMOJI`, or a whole message of :data:`WHOLE_NO_PHRASES`?"""
    raw = str(text or "")
    return (has_refusal_mark(raw) or _is_whole_refusal(raw)
            or bool(refusal_words(raw) & NEGATIVE_WORDS))


#: "Qual parte você não conseguiu conferir?": over a proposal shown with a warning, this "não" is the one of the
#: warning itself. Portuguese alone: the "no" and the "not" of the other two refuse only as a whole message.
_NOT_CHECKED_RE = re.compile(r"\bn[aã]o\s+(?:consegui(?:u|ram)?|deu\s+p(?:a)?ra|p[oô]de|foi\s+poss[ií]vel)\s+"
                             r"(?:conferir|checar|verificar|confirmar|ver)\b", re.IGNORECASE)
_IS_ASKED_RE = re.compile(r"\?|^\W*(?:e\s+)?(?:qual|quais|que|o\s+que|oq|por\s*qu[eê]|pq|como)\b", re.IGNORECASE)


def _without_the_warnings_no(text: str, held: "Sequence[Any]") -> str:
    """``text`` without the "não" of a question about the warning, when what is held was shown with one, and else
    ``text`` itself. Any other "não" in it still refuses, and a question never releases."""
    if not shown_with_a_warning(held) or not _IS_ASKED_RE.search(text):
        return text
    return _NOT_CHECKED_RE.sub(" ", text)


def is_decision(text: str) -> bool:
    """Is there a yes or a no in ``text``? For routing a reply to the executor, never for a release."""
    return has_affirmative(text) or is_negative(text)


def says_yes_somewhere(text: str) -> bool:
    """:func:`has_affirmative`, with no question mark and no mark of doubt. The PRECONDITION of a reader
    that closes the message with a word list of its own. Never a confirmation."""
    raw = str(text or "")
    return has_affirmative(raw) and not has_question_mark(raw) and not has_held_back_mark(raw)


def only_closed_words(text: str, lexicon: "Collection[str]", *,
                      also: "Optional[Callable[[str], bool]]" = None, max_words: int = 0) -> bool:
    """Is every word of ``text`` in ``lexicon``, or accepted by ``also``, and is nothing else in it?

    ``False`` for a message that asks, that has a negation adverb or a mark that refuses or doubts,
    that has a letter the lexicons do not read, or that has more than ``max_words`` words (zero: no
    bound on the count). A message with no word at all is closed when it has an affirmative emoji.
    Numbers are the caller's to refuse. An ``also`` that raises refuses."""
    raw = str(text or "")
    if (has_question_mark(raw) or has_held_back_mark(raw) or has_unread_letter(raw)
            or refusal_words(raw) & NEGATION_ADVERBS):
        return False
    words = words_of(raw)
    if not words:
        return any(e in raw for e in AFFIRMATIVE_EMOJI)
    if max_words and len(words) > max_words:
        return False
    try:
        return all(w in lexicon or (also is not None and bool(also(w))) for w in words)
    except Exception:      # noqa: BLE001 — a word nobody could read is not a closed one
        return False


def is_bare_affirmative(text: str) -> bool:
    """A yes and NOTHING else: "sim", "ok, obrigado", "pode mandar", "sim, por favor", an emoji.

    Every word is an affirmative or a word that comes with one, there are at most
    :data:`BARE_MAX_WORDS`, and at least one IS an affirmative. One go-ahead verb may close the
    message after "pode". Any number refuses: it is a value, and the held call has its own. So does a
    thank-you with no word of a yes in it, whatever its emoji ("obrigada 🙏"), and a yes that is put off
    or tied to something else ("ok, já já", "ok por agora": :mod:`cogno_soma.holds._clause`)."""
    raw = str(text or "")
    if has_number(raw):
        return False
    words = words_of(raw)
    go_ahead = (words[-1] if len(words) >= 2 and words[-2] in _GO_AHEAD_BEFORE
                and words[-1] in _GO_AHEAD_VERBS else "")
    if not only_closed_words(raw, AFFIRMATIVE_WORDS | YES_COMPANIONS | {go_ahead},
                             max_words=BARE_MAX_WORDS) or cl.ties_another_thing(raw):
        return False
    return (any(w in AFFIRMATIVE_WORDS for w in words)
            or any(e in raw for e in AFFIRMATIVE_EMOJI) and not _THANKS.intersection(words))


def without_own_mention(text: str, *, names: "Collection[str]") -> str:
    """``text`` without the mention of the AGENT itself: an "@" and one of ``names``, as a whole word, and
    the blanks before it.

    ``names`` are the ones your channel writes after the "@" for this agent in this conversation, a handle or
    a number. An "@" inside an address or a link is no mention, and neither is a name with no "@" or the
    mention of somebody else. A text with nothing but the mention comes back as it is, and so does one with
    none: a message is never left empty."""
    raw, given = str(text or ""), [names] if isinstance(names, str) else names
    own = sorted({str(n or "").strip().lstrip("@") for n in given} - {""}, key=len, reverse=True)
    if not own:
        return raw
    left, at = "", 0
    for m in re.finditer(rf"(?<![\w@/])@\+?(?:{'|'.join(map(re.escape, own))})(?![\w@])", raw, re.IGNORECASE):
        left, at = left + raw[at:m.start()].rstrip(" \t"), m.end()
    return (left + raw[at:]).strip() or raw if at else raw


def is_bare_answer(text: str, *, names: "Collection[str]" = ()) -> bool:
    """A yes or a no and NOTHING else: a bare yes, or one word of :data:`NEGATIVE_WORDS` or a phrase of
    :data:`WHOLE_NO_PHRASES` as the whole message. "não, manda às 11h" is a request, and is not one.

    In a group the answer comes with the agent's mention ("@bento sim"): with ``names``
    (:func:`without_own_mention`) it is the same bare answer. Hand :func:`decide_hold` the text without the
    mention when this says yes, or the name of the agent is one more word in it, and nothing is released."""
    said = without_own_mention(text, names=names)
    if is_whole_message(said, WHOLE_NO_PHRASES | NEGATIVE_WORDS):
        return True
    return not _PERCENT_RE.search(said) and (
        is_bare_affirmative(said) or is_whole_message(said, WHOLE_YES_PHRASES))


# ── the hour ──────────────────────────────────────────────────────────────────────────────────

#: A time as people write it: "14:00", "14h", "14h30", "às 10". Narrow on purpose: a bare number is a
#: price, a quantity or an age.
_CLOCK_RE = re.compile(r"\b(\d{1,2})\s*(?:[:h]\s*\d{2}\b|h\b)|\b(?:às|as)\s+(\d{1,2})\b")
#: The framing of a time: the preposition before it and the part of the day after it.
_CLOCK_PREPOSITION_RE = re.compile(r"\b(?:às|as|das|dàs|até|ate|pelas|pras|at|around|ao|à)\s*$")
_CLOCK_PERIOD_RE = re.compile(r"\s*(?:d[ae]\s+(?:tarde|noite|manhã|manha|madrugada)"
                              r"|(?:of|in)\s+the\s+(?:afternoon|evening|night|morning))\b")
#: The minute said after a whole hour: "às 3 e meia", "às 15 30". Closed.
_SPOKEN_MINUTES = {"meia": 30, "quinze": 15, "dez": 10, "vinte": 20, "quarenta e cinco": 45,
                   "15": 15, "30": 30}
_SPOKEN_MINUTE_RE = re.compile(r"\s+(?:e\s+(quarenta\s+e\s+cinco|meia|quinze|dez|vinte|15|30)"
                               r"|([0-5]\d))\b(?![:/.,]\d)")


def clock_hours(text: str) -> "set[int]":
    """The hours written in ``text``, as numbers and without the minutes."""
    return {int(a or b) for a, b in _CLOCK_RE.findall(str(text or "").lower())}


def _readings(t: ClockReading, minute: int) -> "frozenset[tuple[int, int]]":
    if t.ambiguous:
        return frozenset({(t.hour, minute), ((t.hour + 12) % 24, minute)})
    return frozenset({(t.hour, minute)})


def _spoken_minute(low: str, end: int, t: ClockReading) -> "tuple[int, int]":
    """``(the minute of ``t``, where its text ends)``, with the spoken minute that follows it. Only a
    whole hour takes one."""
    m = _SPOKEN_MINUTE_RE.match(low, end) if t.minute == 0 else None
    if m is None:
        return t.minute, end
    said = m.group(1)
    return (_SPOKEN_MINUTES[" ".join(said.split())] if said else int(m.group(2))), m.end()


def without_the_clock(text: str, *, clock_spans: ClockSpans) -> str:
    """``text``, lower-cased, with every time of day blanked out, its preposition and its part of
    the day with it: "sim, às 3 da tarde" leaves only the yes.

    A text longer than :data:`MAX_READ_CHARS` comes back with its times in: it is no short answer."""
    raw = str(text or "")
    low = raw.lower()
    if len(raw) > MAX_READ_CHARS or len(low) != len(raw):
        return low
    chars = list(low)
    for start, end, t in clock_spans(raw):
        before = _CLOCK_PREPOSITION_RE.search(low, 0, start)
        end = _spoken_minute(low, end, t)[1]
        after = _CLOCK_PERIOD_RE.match(low, end)
        first, last = before.start() if before else start, after.end() if after else end
        chars[first:last] = " " * (last - first)
    return "".join(chars)


def names_another_time(text: str, held: "Sequence[Any]", *, clock_spans: ClockSpans) -> bool:
    """Does the message name a time of day the held call does not have?

    "pode ser às 10" has an affirmative in it, and over a held 14:00 it asks for another hour. The
    comparison is against the held arguments, so "sim, às 14h" still confirms by restating. Hour AND
    minute: "15h30" is not a held 15:00.

    The 12-hour ambiguity counts on the contact's side only: "às 3" confirms a held 15:00, and a "2h"
    written inside a held text is never read as 14:00. A time the reader of ``clock_spans`` misses
    is still looked for by its hour (:func:`clock_hours`).

    A day named by a word ("pode ser amanhã") is not a time. It is no word of a yes either, so it
    carries."""
    raw = str(text or "")[:MAX_READ_CHARS]
    low = raw.lower() if len(raw.lower()) == len(raw) else raw
    said = {_readings(t, _spoken_minute(low, end, t)[0]) for _start, end, t in clock_spans(raw)}
    leftover = clock_hours(without_the_clock(raw, clock_spans=clock_spans))
    proposed = {(t.hour, t.minute) for call in held or () for value in call_parts(call)[1].values()
                for _start, _end, t in clock_spans(str(value)[:MAX_READ_CHARS])}
    return (any(not readings & proposed for readings in said)
            or bool(leftover - {hour for hour, _minute in proposed}))


# ── the other numbers ─────────────────────────────────────────────────────────────────────────

def _held_numbers(held: "Sequence[Any]") -> "set[str]":
    """Every number written in the arguments of the held calls."""
    return {n for call in held or () for value in call_parts(call)[1].values()
            for n in _NUMBER_RE.findall(str(value))}


def _digit_groups(numbers: "Collection[str]") -> "set[int]":
    """The values written in number tokens: "27/11" is {27, 11} and "09/07" is {9, 7}."""
    out: "set[int]" = set()
    for number in numbers:
        for run in re.findall(r"\d+", number):
            try:
                out.add(int(run))
            except ValueError:      # thousands of digits: not a value anybody compares
                continue
    return out


def names_another_number(text: str, held: "Sequence[Any]") -> bool:
    """Does the message ANSWER the proposal with a value the held call does not have?

    "ok 27/11" over a held 12/11 asks for another date, and a proposal left open would be sent with
    the old one by the next "sim". Three conditions: one of the digit groups is in no held argument;
    the message has no "?"; and it opens with an affirmative or has no word at all. A message that
    opens with anything else is about something else.

    Another spelling of a value the hold has ("09/07" for ``2026-07-09``) is not this. Hand the text
    in with its times already out (:func:`without_the_clock`): the hour has its own rule."""
    raw = str(text or "")
    said = _NUMBER_RE.findall(raw)
    if _ASCII_QUESTION in raw:
        return False
    words = words_of(raw)
    if words and words[0] not in AFFIRMATIVE_WORDS:
        return False
    return bool(_digit_groups(said) - _digit_groups(_held_numbers(held)))


# ── the yes to what is held ───────────────────────────────────────────────────────────────────

_LETTER_RE = re.compile(r"[^\W\d_]")
#: The letters of an instant written as one word: "2031-03-04T14:00Z".
_INSTANT_LETTERS_RE = re.compile(r"(?<=\d)T(?=\d)|(?<=\d)Z$")
#: "Sim, é a Ana" says who it is and "sim, e a Ana" adds somebody. Folded they are one word, so the verb is
#: read by its other form.
_IS_RE = re.compile(r"(?<![^\W_])é(?![^\W_])", re.IGNORECASE)


def _is_a_value(value: Any) -> bool:
    """Is an argument a number or, with no letter in it, a date or a time? Not a text that has one."""
    if isinstance(value, str):
        return not _LETTER_RE.search(_INSTANT_LETTERS_RE.sub("", value))
    return isinstance(value, (int, float))


def _own(call: Any, rules: HoldRules, has: "Callable[[str], bool]") -> "list[str]":
    """The texts whose times or numbers (``has``) are the held call's own: its schedule and the
    arguments that ARE a value. When none has one, every argument but the context. An amount is 150
    whatever the description says."""
    tool, args = call_parts(call)
    text_arg, when = rules.facts.delivered_text(tool), rules.facts.schedule_when(tool)
    mine = {k: v for k, v in args.items() if k != rules.facts.about}
    values = [str(v) for k, v in mine.items()
              if k != text_arg and (k == when or _is_a_value(v))]
    return [v for v in values if has(v)] or [str(v) for v in mine.values()]


def _time_in_doubt(text: str, held: "Sequence[Any]", rules: HoldRules) -> bool:
    """Is a time of ``text`` not the held call's own? "Sim, às 10" over a message scheduled for 14:00
    whose text says "às 10" may be either. With more than one call, it has to be that of each that has
    a time."""
    def has_time(value: str) -> bool:
        return any(True for _ in rules.clock_spans(value[:MAX_READ_CHARS]))
    rows = [{"arguments": dict(enumerate(_own(call, rules, has_time)))} for call in held]
    timed = [row for row in rows if any(map(has_time, row["arguments"].values()))]
    return any(names_another_time(text, [row], clock_spans=rules.clock_spans) for row in timed or [{}])


def _without_the_held_numbers(text: str, held: "Sequence[Any]", rules: HoldRules) -> str:
    """``text`` without its numbers when EVERY one of them is, whole and exactly, a number of EACH held
    call (:func:`_own`). If one is not, none is taken out: a value restated in another spelling is a
    second question, never a release."""
    said = {number + sign.strip() for number, sign in _VALUE_RE.findall(text)}
    if not held or _SIGNED_RE.search(text) or not all(
            said <= {n for own in _own(call, rules, has_number)
                     for number, sign in _VALUE_RE.findall(own) for n in (number, number + sign.strip())}
            for call in held):
        return text
    return _VALUE_RE.sub(" ", text)


def _name_of(call: Any, rules: HoldRules) -> "list[str]":
    """The words of the ONE argument that names what the held call is for, or none
    (:attr:`HoldRules.object_args`). Never those of the text it delivers, nor of its context: they can
    name somebody else. A single word with a digit in it is an id."""
    tool, args = call_parts(call)
    declared = rules.object_args.get(tool) or rules.facts.recipient_name(tool)
    skip = {rules.facts.delivered_text(tool), rules.facts.schedule_when(tool), rules.facts.about}
    names = [args.get(declared)] if declared else [
        v for k, v in args.items() if k not in skip and isinstance(v, str) and _LETTER_RE.search(v)
        and not (has_number(v) and len(v.split()) == 1)]
    return split(names[0], rules.tokens) if len(names) == 1 and isinstance(names[0], str) else []


def _goes_to_its_name(call: Any, rules: HoldRules) -> bool:
    """Is the argument that names the held call (:func:`_name_of`) DECLARED as whom or where it goes to? A
    call named by its only text argument may be for that or about it, and nobody said which."""
    tool = call_parts(call)[0]
    target = rules.target_of(tool)
    return bool(target) and target == (rules.object_args.get(tool) or target)


#: Stands where the WHOLE held name was said. A private-use character: nobody types it.
_WHOLE = "\ue000"


def _said_short(text: str, name: "list[str]", names: "Collection[str]", rules: HoldRules) -> str:
    """``text`` with ``name``, when it is there WHOLE, cut to :data:`_WHOLE`: a part of it ("Sala 12",
    "Turma de Sexta") is then no number and no day of the message."""
    typed = [(w, m) for m in TYPED_WORD_RE.finditer(text) for w in split(m.group(), rules.tokens)]
    said = [w for w, _m in typed]
    at = next((i for i in range(len(said)) if said[i:i + len(name)] == name), -1)
    if not names or at < 0 or rules.folded(NEGATIVE_WORDS | NEGATION_ADVERBS) & set(name):
        return text
    return f"{text[:typed[at][1].start()]}{_WHOLE}{text[typed[at + len(name) - 1][1].end():]}"


#: The go-ahead in a sentence of its own, after the whole name: "sim, Ana Reis. Pode enviar". With nothing
#: between the two, "a Ana Reis pode enviar" may have her do it.
_THEN_GO_RE = re.compile(rf"{_WHOLE}[^\S\n]*[.,;:!\n\u2026\u2013\u2014-][\s.,;:!\u2026\u2013\u2014-]*pode\s+([^\W\d_]+)"
                         r"(?:\W+(?:por\s+favor|obrigad[oa]))?\W*$", re.IGNORECASE)
#: The marks written against the name, on either side: the "." of "Ana Reis. Confirmo".
_GLUED_RE = re.compile(rf"(?<={_WHOLE})[^\w\s]+|[^\w\s]+(?={_WHOLE})")


def _without_the_go_ahead(said: str, kind: str, rules: HoldRules, *, to_somebody: bool) -> str:
    """``said`` without a go-ahead that closes it after the whole name, when its verb is the one of what is held:
    of sending, over what goes to that name, or the one of its own kind. What is left has to be the yes."""
    found = _THEN_GO_RE.search(said)
    verbs = split(found.group(1), rules.tokens) if found else []
    goes = to_somebody and set(verbs) <= rules.folded(cl.SENDING_WORDS) or all(
        rules._action_verbs.get(verb) == kind for verb in verbs)
    return said[:found.start() + 1] if found and verbs and goes else said


def _words_said(text: str, rules: HoldRules) -> "list[str]":
    """The words of ``text``, :data:`_WHOLE` being one. The marks written against it go out with it: a tokenizer
    that splits at the spaces would read a "." left alone as a word."""
    pieces = [split(piece, rules.tokens) for piece in _GLUED_RE.sub("", text).split(_WHOLE)]
    return pieces[0] + [w for piece in pieces[1:] for w in (_WHOLE, *piece)]


def _first_of(name: "list[str]", names: "Collection[str]") -> str:
    """The word a held name is known by: the first of its words that is one of ``names``. Not the "o" of
    "O Clube", nor the "3" of "3 Amigos"."""
    return next((w for w in name if w in names), "")


def _names_somebody_else(words: "list[str]", name: "list[str]", names: "Collection[str]") -> bool:
    """Is a word of the held name said without the first one? "Ana" is not "Mãe da Ana", and "a Reis" is not
    "Ana Reis". What is said has to open with the first word of the name and go on in its order; a word in
    the middle may be left out."""
    first, at = _first_of(name, names), -1            # at: where in the name the words said so far are
    for word in words:
        if word in names and word != _WHOLE:
            if at < 0 or word not in name[at + 1:]:
                if word != first:
                    return True
                at = -1
            at = name.index(word, at + 1)
        elif at < 0 or word not in name[at + 1:]:
            at = -1
    return False


def _restates(raw: str, held: "Sequence[Any]", rules: HoldRules, *, values: bool) -> bool:
    """:func:`restates_the_hold`. With ``values``, the numbers of the held call may be said too."""
    if (has_question_mark(raw) or has_held_back_mark(raw) or refusal_words(raw) & NEGATION_ADVERBS
            or _WHOLE in raw or not all(split(w, rules.tokens) for w in TYPED_WORD_RE.findall(raw))
            or len(split(_NUMBER_RE.sub(" ", raw), rules.tokens)) > RESTATED_MAX_WORDS):
        return False
    calls = [call_parts(c) for c in held or ()]
    if not calls or not all(tool for tool, _args in calls):
        return False
    kinds = {rules.kind_of(tool) for tool, _args in calls}
    sends, delivers = len(calls) == 1 and kinds == {SEND}, _all_deliver(held, rules)
    if cl.ties_another_thing(raw, delivers=delivers):
        return False
    imperatives, nouns = (rules._imperatives, rules._nouns) if sends else (frozenset(), frozenset())
    name = _name_of(held[0], rules) if len(calls) == 1 else []
    names = {w for w in name if w.isalpha()} - rules._never_a_name
    names -= nouns - {_first_of(name, names)}
    to_somebody = _goes_to_its_name(held[0], rules)
    said = _said_short(raw, name, names, rules)
    if len(calls) == 1:
        said = _without_the_go_ahead(said, rules.kind_of(calls[0][0]), rules, to_somebody=to_somebody)
    if values:
        said = _without_the_held_numbers(said, held, rules)
    if _PERCENT_RE.search(said):
        return False
    words = _words_said(_IS_RE.sub("ser", unicodedata.normalize("NFC", said)), rules)
    names |= {_WHOLE} & set(words)
    if (not words or words[0] not in rules._yes | imperatives
            or points_elsewhere(words, names)):
        return False
    # A record goes to nobody and is named by its description: any word of "aula da Ana" says which one it is.
    described = kinds == {RECORD} and plain(_first_of(name, names)) not in _SOMEBODYS
    if not described and _names_somebody_else(words, name, names):
        return False
    named, parts = False, []
    for before, word in zip(["", *words], words):
        part = rules._parts.get(word, cl.BESIDE)
        after_go = before in rules._go_before
        if after_go and word in rules._action_verbs:
            if kinds != {rules._action_verbs[word]}:
                return False                    # "pode gerar" over a held message
            named, part = True, cl.ACTS
        elif (after_go and word in rules._go_verbs) or word in imperatives:
            named, part = True, cl.SENDS if word in imperatives else part
        elif word in rules._yes or word in rules._filler:
            pass
        elif word in names or word in nouns:
            named, part = True, cl.NAME if word in names else cl.NOUN
        else:
            return False                        # a word the held call does not have
        parts.append(part)
    return named and not cl.asks_another_thing(parts, delivers=delivers, to_somebody=to_somebody)


def restates_the_hold(text: str, held: "Sequence[Any]", *, rules: HoldRules) -> bool:
    """A yes that NAMES what is held: "sim, pode mandar a mensagem ao <the held recipient>".

    Not when those words are another request (:mod:`cogno_soma.holds._clause`).

    An affirmative first (or the imperative of sending, over one held message), and every other word
    a word of a yes, a verb that goes ahead with what is held, a link, a noun of a message when one is
    held, or a word of the name of what is held (:attr:`HoldRules.object_args`). At least one is a verb
    or an object: without it this is the bare yes. An action verb after "pode" has to be of the kind of
    EVERY held call. The object, and the imperative, exist only with ONE call held.

    "Para", "pra" and "ao" point at that name and at nothing else: "sim, para a mensagem" stops it. A name is
    said from its first word: "a Ana" is not "Mãe da Ana".

    A number the held name does not have refuses here; :func:`says_yes_to` reads the values of the call.
    Never raises: what cannot be read is not restated."""
    try:
        return _restates(str(text or ""), held, rules, values=False)
    except Exception:      # noqa: BLE001 — see the docstring
        return False


def _all_deliver(held: "Sequence[Any]", rules: HoldRules) -> bool:
    return {rules.kind_of(call_parts(call)[0]) for call in held} <= _DELIVERS


def says_yes_to(text: str, held: "Sequence[Any]", *, rules: HoldRules) -> bool:
    """Is ``text`` THE yes to what is held? With nothing held, only the bare forms can be.

    The numbers of the held call are read out first, whole and exact ("ok 12/11" over a held 12/11, and not
    "90%" nor "~90" over a held 90).
    What is left has to be a bare yes, a whole message of :data:`WHOLE_YES_PHRASES`, or a yes that
    names what is held. Take the times out before asking (:func:`without_the_clock`), after
    :func:`names_another_time` said there is no other. Never raises."""
    try:
        raw = str(text or "")
        said = _without_the_held_numbers(raw, held, rules)
        if _PERCENT_RE.search(said) or held and cl.ties_another_thing(raw, delivers=_all_deliver(held, rules)):
            return False
        return (is_bare_affirmative(said) or is_whole_message(said, WHOLE_YES_PHRASES)
                or _restates(raw, held, rules, values=True))
    except Exception:      # noqa: BLE001 — what cannot be read is not a yes
        return False


def _goes_ahead_with_the_refusal_verb(text: str, held: "Sequence[Any]", rules: HoldRules) -> bool:
    """Is this message, which HAS a refusal word, the go-ahead to what is held? "sim, pode cancelar"
    with a cancellation held is.

    Only when no refusal emoji is there, no other time is named, and the whole is the yes to what is
    held. A refusal word is one of a yes only as the action verb right after "pode"
    (:func:`restates_the_hold`). Anything else is the refusal."""
    try:
        return (not names_another_time(text, held, clock_spans=rules.clock_spans)
                and says_yes_to(without_the_clock(text, clock_spans=rules.clock_spans), held,
                                rules=rules))
    except Exception:      # noqa: BLE001 — an unreadable message with a refusal word refuses
        return False


# ── the decision ──────────────────────────────────────────────────────────────────────────────

def _holds_something(state: "Mapping[str, Any]") -> bool:
    return state.get("awaiting_confirmation") is True and bool(held_rows(state))


def live_hold(state: "Optional[Mapping[str, Any]]", *, fresh: bool, max_turns: int) -> bool:
    """Is there a proposal this turn could still answer? ``fresh`` is your clock's word, and only
    ``True`` is it. A turn count that cannot be read is past the bound."""
    if not isinstance(state, Mapping) or not _holds_something(state) or fresh is not True:
        return False
    turns = state.get(HELD_TURNS_KEY)
    return turns is None or (is_count(turns) and turns <= max_turns)


def written_unread(*, made: Any, read_until: Any) -> bool:
    """Was the message written before its author had the proposal in front of them?

    ``made`` is when the proposal was made, and ``read_until`` until when the author had read the conversation
    as they wrote (:meth:`cogno_soma.holds.proposals.ShownProposals.read_by`), on one clock. An instant that is
    missing, or is no finite number, is not "they had read it": the answer is ``True``. The same instant is
    ``False``. Give the answer to :func:`decide_hold` as ``unread``."""
    since, until = instant(made), instant(read_until)
    return since is None or until is None or until < since


def _unreadable(held: "Sequence[Any]") -> str:
    """The CLASS of what the first unreadable row has in the place of its tool or its arguments, or
    ``""``. A row with no arguments is one: nobody knows what it would do. A call that takes none has an
    empty mapping."""
    for tool, args in map(raw_parts, held):
        if not isinstance(tool, str) or not tool.strip():
            return type(tool).__name__
        if not isinstance(args, Mapping):
            return type(args).__name__
    return ""


def _held_back(state: "Mapping[str, Any]", *, proactive: bool, asks_persona: bool, other_target: bool,
               reproposed: bool, unread: bool) -> str:
    """Why a yes would not release with these facts, a value of :data:`HOLD_KEPT_REASONS`, or ``""`` when each
    one of them is the literal that releases."""
    if state.get(HELD_UNDELIVERED_KEY):
        return KEPT_NOT_DELIVERED
    if unread is True:
        return KEPT_WRITTEN_BEFORE
    if reproposed is False:
        return KEPT_NOT_SHOWN
    known = (proactive is False and asks_persona is False and other_target is False and unread is False
             and reproposed is True)
    return "" if known else KEPT_UNKNOWN_FACT


def _step(state: "Optional[Mapping[str, Any]]", text: str, *, rules: HoldRules, fresh: bool,
          proactive: bool, asks_persona: bool, other_target: bool,
          reproposed: bool, unread: bool) -> "tuple[str, str]":
    """THE decision, once: ``(verdict, reason)``. The order of the rules is written here and nowhere
    else, so a reason can never describe a branch the verdict did not take. The reason of a carry is the one
    of a yes that was held back."""
    if not isinstance(state, Mapping) or not _holds_something(state):
        return HOLD_DROP, DROP_NO_HOLD
    if not live_hold(state, fresh=fresh, max_turns=rules.max_turns):
        return HOLD_DROP, DROP_STALE
    # On a turn the agent opened the text is the application's own: it answers nothing. A request for
    # another persona is not an answer either, however many affirmatives it has.
    if proactive or asks_persona:
        return HOLD_CARRY, ""
    said, held = text if isinstance(text, str) else "", held_rows(state)
    if is_negative(_without_the_warnings_no(said, held)) and not _goes_ahead_with_the_refusal_verb(said, held, rules):
        return HOLD_DROP, DROP_NEGATIVE
    try:
        return _answer(said, held, rules, other_target=other_target, held_back=_held_back(
            state, proactive=proactive, asks_persona=asks_persona, other_target=other_target,
            reproposed=reproposed, unread=unread))
    except Exception:      # noqa: BLE001 — a rule that raises releases nothing and refuses nothing
        return HOLD_CARRY, ""


def _answer(text: str, held: "list[Any]", rules: HoldRules, *, held_back: str,
            other_target: bool) -> "tuple[str, str]":
    """The rest of :func:`_step`, over a live hold and a message that is no refusal."""
    if names_another_time(text, held, clock_spans=rules.clock_spans):
        return HOLD_DROP, DROP_COUNTER_HOUR
    # The message is about somebody else, or its time is only beside the call. It neither releases nor
    # refuses.
    if other_target or _time_in_doubt(text, held, rules):
        return HOLD_CARRY, ""
    # A time still in the message is one the held call has, so it is read out: "sim, às 14h".
    said = without_the_clock(text[:MAX_READ_CHARS], clock_spans=rules.clock_spans)
    if names_another_number(said, held):
        return HOLD_DROP, DROP_COUNTER_NUMBER
    # "Claro, agora" with an action scheduled for later is not a yes to the schedule.
    if overrides_the_schedule(text, held, facts=rules.facts, fold=rules.fold):
        return HOLD_CARRY, ""
    if len(text) > MAX_READ_CHARS or not says_yes_to(said, held, rules=rules):
        return HOLD_CARRY, ""
    if held_back:
        return HOLD_CARRY, held_back
    if unreadable := _unreadable(held):
        logger.warning("hold_row_unreadable found=%s tools=%s", unreadable, held_tool_names(held))
        return HOLD_CARRY, KEPT_UNREADABLE_ROW
    return HOLD_RELEASE, ""


def decide_hold(state: "Optional[Mapping[str, Any]]", text: str, *, rules: HoldRules, fresh: bool,
                proactive: bool, asks_persona: bool, other_target: bool, reproposed: bool,
                unread: bool) -> str:
    """:data:`HOLD_RELEASE`, :data:`HOLD_CARRY` or :data:`HOLD_DROP`, for this message over this
    session state (``awaiting_confirmation``, ``held`` and :data:`HELD_TURNS_KEY`). Pure; never raises.

    With several calls held, one plain yes releases ALL of them: the proposal it answers has to show each one.

    The six facts are yours to know, and none has a default, because forgetting one would answer it:

    * ``fresh``: the hold is inside your clock;
    * ``proactive``: the agent opened this turn, so ``text`` is not the contact's;
    * ``asks_persona``: the contact asked for another persona;
    * ``other_target``: the contact named somebody the held call is not for;
    * ``reproposed``: the last thing the contact read from you showed this proposal
      (:func:`cogno_soma.holds.reproposal.shown`). ``False`` holds the yes back: show the proposal
      again, and the next yes commits it;
    * ``unread``: the message was written before its author had read the proposal
      (:func:`written_unread`). ``True`` holds the yes back in the same way. Any other message is read as
      always: a refusal still drops, and a question is about something else. An application that cannot tell the
      two instants says ``False``, and a yes that was already on its way then releases what its author had not seen.

    A release needs ``fresh`` and ``reproposed`` to be ``True`` and the others ``False``. A value
    that is not a boolean never releases. Neither does a state that says the proposal was not delivered
    (:data:`HELD_UNDELIVERED_KEY`), whatever you say of it. When a fact is expensive to know, ask first with the value
    that would release, and again with the real one only if the answer was a release."""
    return _step(state, text, rules=rules, fresh=fresh, proactive=proactive, asks_persona=asks_persona,
                 other_target=other_target, reproposed=reproposed, unread=unread)[0]


def hold_drop_reason(state: "Optional[Mapping[str, Any]]", text: str, *, rules: HoldRules,
                     fresh: bool, proactive: bool, asks_persona: bool, other_target: bool,
                     reproposed: bool, unread: bool) -> str:
    """WHY :func:`decide_hold` drops, a value of :data:`HOLD_DROP_REASONS`, or ``""`` when it does
    not. The same call, never a second reading. It carries no text, so it can be logged."""
    verdict, reason = _step(state, text, rules=rules, fresh=fresh, proactive=proactive, asks_persona=asks_persona,
                            other_target=other_target, reproposed=reproposed, unread=unread)
    return reason if verdict == HOLD_DROP else ""


def hold_kept_reason(state: "Optional[Mapping[str, Any]]", text: str, *, rules: HoldRules,
                     fresh: bool, proactive: bool, asks_persona: bool, other_target: bool,
                     reproposed: bool, unread: bool) -> str:
    """WHY :func:`decide_hold` keeps the proposal open over a YES to it, a value of
    :data:`HOLD_KEPT_REASONS`, or ``""`` when the message is no such yes, or released it. A message about
    another person, or for another persona, is no yes to this call. The same call, and no text in it."""
    verdict, reason = _step(state, text, rules=rules, fresh=fresh, proactive=proactive, asks_persona=asks_persona,
                            other_target=other_target, reproposed=reproposed, unread=unread)
    return reason if verdict == HOLD_CARRY else ""


def hold_refused(state: "Optional[Mapping[str, Any]]", text: str, *, rules: HoldRules, fresh: bool,
                 proactive: bool, asks_persona: bool) -> bool:
    """Did the contact REFUSE a live proposal on this turn? Of the ways a hold is dropped, the one
    that is a decision of theirs about what they were looking at."""
    return _step(state, text, rules=rules, fresh=fresh, proactive=proactive,
                 asks_persona=asks_persona, other_target=False,
                 reproposed=False, unread=False)[1] == DROP_NEGATIVE


# ── what a turn leaves behind ─────────────────────────────────────────────────────────────────

def clear_hold(state: "Mapping[str, Any]") -> "dict[str, Any]":
    """A copy of ``state`` with the proposal consumed. Save it on EVERY exit of a turn that released
    a hold, the failed ones too: a state that still holds a call that ran would run it again."""
    out = {k: v for k, v in state.items()
           if k not in (HELD_TURNS_KEY, REPROPOSED_TURN_KEY, HELD_UNDELIVERED_KEY)}
    return {**out, "awaiting_confirmation": False, "held": []}


def confirm_stamp(held: "Sequence[Any]") -> "dict[str, Any]":
    """The metadata of the turn that executes a released hold: the held calls, and their tools.

    ``mk.EGO_CONFIRMED`` gets the NAMES, never ``True``. ``True`` opens the gate to every tool for the
    whole turn, and a turn may run the executor more than once: a second attempt would repeat the
    write, or make one the contact never saw. A row without a readable tool, or without a mapping of
    arguments, is left out of both."""
    rows = [row for row in held or () if isinstance(row, Mapping) and not _unreadable([row])]
    return {mk.EGO_CONFIRMED: sorted({str(row["tool"]) for row in rows}),
            mk.EGO_CONFIRMED_CALLS: rows}


_LOG_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


def held_tool_names(held: Any) -> str:
    """The held tools' names for a log line: sorted, comma-joined, plain identifiers only, ``-``
    when there is none. Never an argument: the arguments are the contact's data."""
    names = {tool for call in (held if isinstance(held, (list, tuple)) else ())
             if isinstance(tool := raw_parts(call)[0], str) and _LOG_NAME_RE.fullmatch(tool)}
    return ",".join(sorted(names)) or "-"
