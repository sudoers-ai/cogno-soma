""""Now", said over an action that is held for later.

A held send may carry the time it is scheduled for. When the contact answers "manda agora", the
schedule is what they are changing, and the word must do one thing and never another: take the
scheduled time off the proposal, which is then shown again without it. It is not a yes to the
schedule (:func:`overrides_the_schedule`, read by :mod:`cogno_soma.holds.decision`).

Two functions do it, over the two places a held call lives:

* :func:`reschedule_held_to_now`: the stored rows of a proposal an earlier turn left open. Copies.
* :func:`drop_held_when`: the calls THIS turn has just held, before the judge reads them, so that a
  new request does not inherit the time of an old one. In place.

Both ask the same question (:func:`asks_immediate`), and it errs towards doing nothing. A veto too many
leaves the schedule in the proposal, where the contact reads it. A veto too few sends at the wrong
time. So any number, any part of the day, any day, "again", "too", a negation, a condition or a wait
anywhere in the message is a veto.

Only the argument a tool DECLARES as its schedule (``CallFacts.schedule_when``) is ever touched. The
word lists are Portuguese: they are language data and stay in it.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Sequence

from cogno_soma.holds._reading import call_parts, has_number, has_question_mark, raw_parts
from cogno_soma.holds.facts import CallFacts, Fold

__all__ = ["asks_immediate", "asks_now", "drop_held_when", "held_names", "names_a_time_or_day",
           "overrides_the_schedule", "reschedule_held_to_now", "scheduled_only", "schedules_later"]

#: "agora", "imediatamente", "neste momento". Not "já", which also means "before".
_NOW_RE = re.compile(r"\b(?:agora|imediatamente|neste\s+momento|nesse\s+momento)\b")
#: The forms of "agora" that ask for nothing now: negated ("agora não"), hedged ("por agora", "a
#: partir de agora"), a yes to what was shown ("agora sim"), "now that" and "a moment ago".
_NOT_NOW_RE = re.compile(
    r"\bagora\s+n[ãa]o\b|\bn[ãa]o\s+agora\b|\bpor\s+agora\b|\bat[ée]\s+agora\b"
    r"|\ba\s+partir\s+de\s+agora\b|\bagora\s+sim\b|\bagora\s+que\b"
    r"|\bagora\s+(?:h[áa]\s+)?pouco\b")
#: Where the request ends and the content begins. An "agora" after it belongs to the text to send.
_CONTENT_START_RE = re.compile(r"[:«“\"\n]|\bque\b")
#: A now-word beside a verb of sending. "Agora me fala o preço" has none: that "agora" is a "so".
_SEND_NOW_RE = re.compile(
    r"\b(?:envi|mand|dispar|avis|notific)\w*\s+(?:\w+\s+){0,2}?"
    r"(?:agora|imediatamente|neste\s+momento|nesse\s+momento)\b"
    r"|\b(?:agora|imediatamente)\s+(?:mesmo\s+)?(?:envi|mand|dispar|avis|notific)\w*")
#: Or the whole message is the answer "now". Closed, and short.
_NOW_ANSWER_WORDS = frozenset({
    "agora", "imediatamente", "neste", "nesse", "momento", "mesmo", "sim", "ok", "pode", "isso",
    "beleza", "blz", "por", "favor", "então", "entao", "manda", "mande", "mandar", "envia", "envie",
    "enviar", "dispara", "dispare", "disparar", "melhor"})
_NOW_ANSWER_MAX_WORDS = 5
_WORD_RE = re.compile(r"[a-zà-ÿ]+")
_GREETING_RE = re.compile(r"\bbo[am]\s+(?:dia|tarde|noite)\b")
#: A time or a day, read wide on the folded text: a digit, a part of the day, a day, a repeat, or an
#: hour written out.
_TIME_OR_DAY_RE = re.compile(
    r"\d"
    r"|\b(?:manha|tarde|noite|madrugada|cedo|meio[\s-]+dia|meia[\s-]+noite)\b"
    r"|\b(?:hoje|amanha|ontem|segunda|terca|quarta|quinta|sexta|sabado|domingo"
    r"|semana|mes|proxim[oa]s?|feriado|dias?)\b"
    r"|\b(?:de\s+novo|outra\s+vez|novamente|repete|repita|tambem)\b"
    r"|\b(?:as|pras|pelas|das)\s+(?:uma|duas|dois|tres|quatro|cinco|seis|sete|oito|nove|dez"
    r"|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte)\b")
#: A negation, a condition or a wait, on the folded request.
_HELD_BACK_RE = re.compile(
    r"\b(?:nao|nunca|nem|sem|se|quando|caso|ate|evit\w*|cancel\w*|esper\w*|aguard\w*|segur\w*"
    r"|pare|parem|deix\w*|ainda|daqui|logo|outr[oa]s?)\b")
#: A verb that schedules, the opposite of "now".
_SCHEDULE_LATER_RE = re.compile(
    r"\bagend\w*|\bprogram\w*|\bdeixa[r]?\s+marcad\w*|\bmais\s+tarde\b|\bdepois\b")


def _request_part(text: Any) -> str:
    """The lower-cased message without the forms that ask for nothing now, up to where the content
    begins."""
    return _CONTENT_START_RE.split(_NOT_NOW_RE.sub(" ", str(text or "").lower()), maxsplit=1)[0]


def asks_now(text: Any) -> bool:
    """Is there a now-word in the request part of ``text``? By itself it orders nothing."""
    return bool(_NOW_RE.search(_request_part(text)))


def schedules_later(text: Any) -> bool:
    """Is there a word that schedules for later ("agende", "programe", "mais tarde", "depois")?"""
    return bool(_SCHEDULE_LATER_RE.search(str(text or "").lower()))


def _blank_names(folded: str, names: "Iterable[Any]", fold: Fold) -> str:
    """``folded`` without the names, each as whole words. A name that is nothing BUT a time or a day (a
    room called "Sexta", a target called "15") stays: with it out, "agora às 15" would read as "now"."""
    for name in names:
        n = " ".join(fold(str(name or "")).split())
        if re.search(r"[^\W\d_]", _TIME_OR_DAY_RE.sub(" ", n)):
            folded = re.sub(rf"(?<!\w){re.escape(n)}(?!\w)", " ", folded)
    return folded


def names_a_time_or_day(text: Any, names: "Iterable[Any]" = (), *, fold: Fold) -> bool:
    """Is a time or a day written ANYWHERE in ``text``, greetings aside? ``names`` are the held
    recipients, taken out first: a room called "Plantão Manhã" is not a part of the day. A text that
    cannot be read has one."""
    try:
        raw = str(text or "")
        low = _GREETING_RE.sub(" ", _blank_names(" ".join(fold(raw).split()), tuple(names or ()), fold))
        return has_number(low) or bool(_TIME_OR_DAY_RE.search(low))
    except Exception:      # noqa: BLE001 — in doubt there is one, and nothing is dropped
        return True


def _binds_to_a_send(text: Any, fold: Fold) -> bool:
    """Is the now-word of the request the time of a SEND, with nothing that holds it back?"""
    head = _request_part(text)
    if _HELD_BACK_RE.search(fold(head)):
        return False
    words = _WORD_RE.findall(head)
    if 0 < len(words) <= _NOW_ANSWER_MAX_WORDS and _NOW_ANSWER_WORDS.issuperset(words):
        return True
    return bool(_SEND_NOW_RE.search(head))


def _schedule_arguments(calls: "Iterable[Any]", facts: CallFacts) -> "list[str]":
    """Per call, the argument with its scheduled time, or ``[]`` when ANY call carries none. Raises
    what ``facts`` raises."""
    out = []
    for call in calls:
        tool, args = call_parts(call)
        name = str(facts.schedule_when(tool) or "")
        if not name or args.get(name) in (None, ""):
            return []
        out.append(name)
    return out


def scheduled_only(calls: "Iterable[Any]", *, facts: CallFacts) -> bool:
    """Is EVERY held call scheduled for later? With one that is not ("send it now, and again
    tomorrow"), there is no "the scheduled send" to bring forward. In doubt, no."""
    try:
        return bool(_schedule_arguments(calls or (), facts))
    except Exception:      # noqa: BLE001 — see the docstring
        return False


def held_names(calls: "Iterable[Any]", *, facts: CallFacts) -> "list[str]":
    """The text arguments of the held calls that are not the schedule, the delivered text or its
    context: whom or where they are for."""
    out: "list[str]" = []
    for call in calls or ():
        tool, args = call_parts(call)
        skip = {facts.schedule_when(tool), facts.delivered_text(tool), facts.about}
        out.extend(v for k, v in args.items() if k not in skip and isinstance(v, str))
    return out


def asks_immediate(text: Any, *, has_written_clock: bool, ego_confirmed: bool,
                   names: "Iterable[Any]" = (), fold: Fold) -> bool:
    """Does the message order the held action to happen NOW?

    It has a now-word, bound to a send or standing as the whole answer, and none of the vetoes: a
    question mark, a word that schedules, a time or a day anywhere (``names`` aside), a negation, a
    condition or a wait.

    ``has_written_clock`` is your own reading of a time in the message, one veto more.
    ``ego_confirmed`` says the turn is the replay of a confirmed call, which nothing re-decides. Only
    ``False`` lets either pass. In doubt, the answer is no."""
    try:
        if has_written_clock is not False or ego_confirmed is not False:
            return False
        raw = str(text or "")
        return (not has_question_mark(raw) and not schedules_later(raw)
                and not names_a_time_or_day(raw, names, fold=fold)
                and asks_now(raw) and _binds_to_a_send(raw, fold))
    except Exception:      # noqa: BLE001 — see the docstring
        return False


def overrides_the_schedule(text: str, held: "Sequence[Any]", *, facts: CallFacts, fold: Fold) -> bool:
    """Does this answer ask for now, over a held call that is all scheduled for later? The hold
    decision carries it instead of releasing the old time.

    The names are taken out more freely here than in :func:`asks_immediate`: there a doubt keeps the
    schedule, and here it would commit it. For the same reason what ``facts`` or ``fold`` raise goes
    to the caller, which releases nothing."""
    if not _schedule_arguments(held, facts):
        return False
    low = fold(text)
    for name in held_names(held, facts=facts):
        folded = fold(name)
        if len(folded) >= 2:
            low = low.replace(folded, " ")
    return ("?" not in text and not schedules_later(text) and asks_now(text)
            and not _TIME_OR_DAY_RE.search(_GREETING_RE.sub(" ", low))
            and _binds_to_a_send(text, fold))


def reschedule_held_to_now(held: "Iterable[Any]", text: Any, *, has_written_clock: bool,
                           ego_confirmed: bool, facts: CallFacts,
                           fold: Fold) -> "tuple[list[Any], list[str]]":
    """``(the held rows without their scheduled time, the tools that lost one)`` when the message asks
    for now (:func:`asks_immediate`); else the rows as they are and ``[]``.

    The rows are copied and never changed. Show the proposal again after it: without its time it is
    another proposal, and nobody has said yes to it."""
    rows = list(held or ())
    names = _times_to_drop(rows, text, has_written_clock, ego_confirmed, facts, fold)
    if not names or not all(isinstance(row, dict) for row in rows):
        return rows, []
    out = [{**row, "arguments": {k: v for k, v in row["arguments"].items() if k != name}}
           for row, name in zip(rows, names)]
    return out, sorted({str(row["tool"]) for row in rows})


def drop_held_when(calls: "Iterable[Any]", text: Any, *, has_written_clock: bool,
                   ego_confirmed: bool, facts: CallFacts, fold: Fold) -> "list[str]":
    """:func:`reschedule_held_to_now` for the call objects this turn has just held: the scheduled
    time is deleted from their ``arguments``, in place. Returns the tools that lost one, for a log
    line. All of them lose it or none does."""
    rows = list(calls or ())
    names = _times_to_drop(rows, text, has_written_clock, ego_confirmed, facts, fold)
    arguments = [raw_parts(row)[1] for row in rows]
    if not names or not all(isinstance(args, dict) for args in arguments):
        return []
    for args, name in zip(arguments, names):
        args.pop(name, None)
    return sorted({call_parts(row)[0] for row in rows})


def _times_to_drop(rows: "list[Any]", text: Any, has_written_clock: bool, ego_confirmed: bool,
                   facts: CallFacts, fold: Fold) -> "list[str]":
    """Per row, the argument to take out, or ``[]`` when the message does not bring them forward."""
    try:
        names = _schedule_arguments(rows, facts)
        return names if names and asks_immediate(
            text, has_written_clock=has_written_clock, ego_confirmed=ego_confirmed,
            names=held_names(rows, facts=facts), fold=fold) else []
    except Exception:      # noqa: BLE001 — in doubt the schedule stays
        return []
