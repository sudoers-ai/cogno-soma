""""Now", said over an action that is held for later.

A held send may carry the time it is scheduled for. When the contact answers "manda agora", the
schedule is what they are changing, and the word must do one thing and never another: take the
scheduled time off the proposal, which is then shown again without it. It is not a yes to the
schedule (:func:`overrides_the_schedule`, read by :mod:`cogno_soma.holds.decision`).

Two functions do it, over the two places a held call lives:

* :func:`reschedule_held_to_now`: the stored rows of a proposal an earlier turn left open. Copies.
* :func:`drop_held_when`: the calls THIS turn has just held, before the judge reads them, so that a
  new request does not inherit the time of an old one. In place.

**One call, or none.** "Now" is about the one scheduled call the message names, or about the only one
there is. With two of them and no name, nothing changes and :func:`asks_which_now` says to ask.

**Two readings of the same word, each erring towards the safe side.**

* To CHANGE the proposal, doubt does nothing. Any number, any part of the day, any day, "again",
  "too", a negation, a condition or a wait anywhere in the message is a veto. Over stored rows every
  word has to be one of a yes, of the order or of what is held: "manda agora o relatório" is another
  request.
* To RELEASE it, doubt holds it back: any "agora" but the one of "agora sim", and any "já", keeps an
  action that is scheduled from going out at the time they are taking away.

Only the argument a tool DECLARES as its schedule (``CallFacts.schedule_when``) is ever touched. The
word lists are Portuguese: they are language data and stay in it.
"""

from __future__ import annotations

import re
from typing import Any, Collection, Iterable, Optional, Sequence

from cogno_soma.holds._reading import (AFFIRMATIVE_WORDS, NEGATIVE_WORDS, OBJECT_LINKS,
                                       YES_COMPANIONS, call_parts, has_held_back_mark, has_number,
                                       has_question_mark, plain, points_elsewhere, raw_parts)
from cogno_soma.holds.facts import CallFacts, Fold

__all__ = ["asks_immediate", "asks_now", "asks_which_now", "drop_held_when", "held_names",
           "names_a_time_or_day", "overrides_the_schedule", "reschedule_held_to_now",
           "scheduled_only", "schedules_later"]

# Every pattern here is read on a text with case and accents out (``plain``).

#: "agora", "imediatamente", "neste momento". Not "já", which also means "before".
_NOW_RE = re.compile(r"\b(?:agora|imediatamente|neste\s+momento|nesse\s+momento)\b")
#: The forms of "agora" that ask for nothing now: negated ("agora não"), hedged ("por agora", "a
#: partir de agora"), a yes to what was shown ("agora sim"), "now that" and "a moment ago".
_NOT_NOW_RE = re.compile(
    r"\bagora\s+nao\b|\bnao\s+agora\b|\bpor\s+agora\b|\bate\s+agora\b"
    r"|\ba\s+partir\s+de\s+agora\b|\bagora\s+sim\b|\bagora\s+que\b"
    r"|\bagora\s+(?:ha\s+)?pouco\b")
#: What keeps a scheduled action from being released, "agora sim" aside.
_NOW_OR_ALREADY_RE = re.compile(_NOW_RE.pattern + r"|\bja\b")
_NOW_YES_RE = re.compile(r"\bagora\s+sim\b")
#: Where the request ends and the content begins. An "agora" after it belongs to the text to send.
_CONTENT_START_RE = re.compile(r"[:«“\"\n]|\bque\b")
#: A now-word beside a verb of sending. "Agora me fala o preço" has none: that "agora" is a "so".
_SEND_NOW_RE = re.compile(
    r"\b(?:envi|mand|dispar|avis|notific)\w*\s+(?:\w+\s+){0,2}?"
    r"(?:agora|imediatamente|neste\s+momento|nesse\s+momento)\b"
    r"|\b(?:agora|imediatamente)\s+(?:mesmo\s+)?(?:envi|mand|dispar|avis|notific)\w*")
#: The forms that ORDER a send. "Mando" and "mandou" tell of one.
_SEND_ORDERS = frozenset({
    "envia", "envie", "enviem", "enviar", "manda", "mande", "mandem", "mandar", "dispara", "dispare",
    "disparar", "avisa", "avise", "avisar", "notifica", "notifique", "notificar"})
#: "Já" right after an order is now ("manda já"). "Já pode" and "já mandou" are not, and "já já" is in a
#: while.
_ORDER_ALREADY_RE = re.compile(rf"\b(?:{'|'.join(sorted(_SEND_ORDERS))})\s+ja\b(?!\s+ja\b)")
#: The words of an answer that is nothing but the order, beside those of a yes.
_ANSWER_WORDS = (_SEND_ORDERS | OBJECT_LINKS | frozenset(map(plain, AFFIRMATIVE_WORDS | YES_COMPANIONS))
                 | {"imediatamente", "neste", "nesse", "momento", "melhor"})
_GREETING_RE = re.compile(r"\bbo[am]\s+(?:dia|tarde|noite)\b")
#: A part of the day, a day, a repeat, or an hour written out. A digit is looked for apart.
_TIME_OR_DAY_RE = re.compile(
    r"\b(?:manha|tarde|noite|madrugada|cedo)\b"
    r"|\b(?:hoje|amanha|ontem|segunda|terca|quarta|quinta|sexta|sabado|domingo"
    r"|semana|mes|proxim[oa]s?|feriado|dias?)\b"
    r"|\b(?:de\s+novo|outra\s+vez|novamente|repete|repita|tambem)\b"
    r"|\b(?:as|pras|pelas|das)\s+(?:uma|duas|dois|tres|quatro|cinco|seis|sete|oito|nove|dez"
    r"|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte)\b")
#: A refusal, a condition or a wait.
_HELD_BACK_RE = re.compile(
    r"\b(?:nunca|nem|sem|se|quando|caso|ate|evit\w*|cancel\w*|esper\w*|aguard\w*|segur\w*"
    r"|deix\w*|ainda|daqui|logo|outr[oa]s?|" + "|".join(sorted(map(plain, NEGATIVE_WORDS))) + r")\b")
#: A verb that schedules, the opposite of "now".
_SCHEDULE_LATER_RE = re.compile(
    r"\bagend\w*|\bprogram\w*|\bdeixa[r]?\s+marcad\w*|\bmais\s+tarde\b|\bdepois\b")
_WORD_RE = re.compile(r"[^\W_]+|\ue000")
#: Stands where a held name was taken out. A private-use character: nobody types it.
_NAME_MARK = "\ue000"


def _text(value: Any) -> str:
    return plain(str(value or "")).replace(_NAME_MARK, " ")


def _request_part(low: str) -> str:
    """The message without the forms that ask for nothing now, up to where the content begins."""
    return _CONTENT_START_RE.split(_NOT_NOW_RE.sub(" ", low), maxsplit=1)[0]


def _says_now(head: str) -> bool:
    return bool(_NOW_RE.search(head) or _ORDER_ALREADY_RE.search(head))


def asks_now(text: Any) -> bool:
    """Is there a now-word in the request part of ``text``? By itself it orders nothing."""
    return bool(_NOW_RE.search(_request_part(_text(text))))


def schedules_later(text: Any) -> bool:
    """Is there a word that schedules for later ("agende", "programe", "mais tarde", "depois")?"""
    return bool(_SCHEDULE_LATER_RE.search(_text(text)))


def _name_re(name: Any, fold: Fold) -> "Optional[re.Pattern[str]]":
    """``name`` as whole words, or ``None`` for one that is nothing BUT a time, a day or a word that holds
    back (a room called "Sexta", a target called "15"): with it out, "agora às 15" would read as "now"."""
    n = _text(fold(str(name or "")))
    left = _HELD_BACK_RE.sub(" ", _NOW_RE.sub(" ", _TIME_OR_DAY_RE.sub(" ", " ".join(n.split()))))
    if not re.search(r"[^\W\d_]", left):
        return None
    return re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, n.split())) + r"(?!\w)")


def _without_names(low: str, names: "Iterable[Any]", fold: Fold) -> str:
    """``low`` with a mark where each of ``names`` was, the longest first."""
    for name in sorted({str(n or "") for n in names}, key=len, reverse=True):
        found = _name_re(name, fold)
        low = found.sub(f" {_NAME_MARK} ", low) if found else low
    return low


def names_a_time_or_day(text: Any, names: "Iterable[Any]" = (), *, fold: Fold) -> bool:
    """Is a time or a day written ANYWHERE in ``text``, greetings aside? ``names`` are the held
    recipients, taken out first: a room called "Plantão Manhã" is not a part of the day. A text that
    cannot be read has one."""
    try:
        raw = str(text or "")
        low = _GREETING_RE.sub(" ", _without_names(_text(fold(raw)), tuple(names or ()), fold))
        return has_number(low) or bool(_TIME_OR_DAY_RE.search(low))
    except Exception:      # noqa: BLE001 — in doubt there is one, and nothing is dropped
        return True


def _words_of_names(names: "Iterable[Any]", fold: Fold) -> "set[str]":
    """The words of ``names`` that can stand for one of them."""
    return {w for n in names for w in _WORD_RE.findall(_text(fold(str(n or ""))))} - _ANSWER_WORDS


def _only_the_order(low: str, names: "Collection[str]", nouns: "Collection[str]" = ()) -> bool:
    """Is every word of ``low`` one of a yes, of the order, of ``names`` or of ``nouns``? "Para" points
    at a name, and "pra" also at the now-word: "para agora" and "para a mensagem" may be the order to
    stop. "Por" is only that of "por favor": "agora por e-mail" is another channel."""
    said = _WORD_RE.findall(_GREETING_RE.sub(" ", low))
    if any(w == "por" and after != "favor" for w, after in zip(said, [*said[1:], ""])):
        return False
    direct = [w for w, after in zip(said, [*said[1:], ""])
              if not (w in ("pra", "pro") and _NOW_RE.match(after))]
    known = {_NAME_MARK, *names}
    return (all(w in _ANSWER_WORDS or w in known or w in nouns for w in said)
            and not points_elsewhere(direct, known))


def _schedules(calls: "Iterable[Any]", facts: CallFacts) -> "list[str]":
    """Per call, the argument with its scheduled time, or ``""``. Raises what ``facts`` raises."""
    out = []
    for call in calls:
        tool, args = call_parts(call)
        name = str(facts.schedule_when(tool) or "")
        out.append(name if args.get(name) not in (None, "") else "")
    return out


def scheduled_only(calls: "Iterable[Any]", *, facts: CallFacts) -> bool:
    """Is EVERY held call scheduled for later, and is there one? In doubt, no."""
    try:
        schedules = _schedules(calls or (), facts)
        return bool(schedules) and all(schedules)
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

    It has a now-word, bound to a send or in a message that is nothing but the answer ("claro, agora"),
    and none of the vetoes: a question mark, a mark that refuses or doubts, a word that schedules, a
    time or a day anywhere (``names`` aside), a refusal, a condition or a wait.

    ``has_written_clock`` is your own reading of a time in the message, one veto more.
    ``ego_confirmed`` says the turn is the replay of a confirmed call, which nothing re-decides. Only
    ``False`` lets either pass. In doubt, the answer is no."""
    try:
        if has_written_clock is not False or ego_confirmed is not False:
            return False
        raw, names = str(text or ""), tuple(names or ())
        low = _without_names(_text(fold(raw)), names, fold)
        head = _request_part(low)
        return (not has_question_mark(raw) and not has_held_back_mark(raw)
                and not _SCHEDULE_LATER_RE.search(low)
                and not names_a_time_or_day(raw, names, fold=fold)
                and not _HELD_BACK_RE.search(head) and _says_now(head)
                and bool(_SEND_NOW_RE.search(head) or _ORDER_ALREADY_RE.search(head)
                         or _only_the_order(head, _words_of_names(names, fold))))
    except Exception:      # noqa: BLE001 — see the docstring
        return False


def overrides_the_schedule(text: str, held: "Sequence[Any]", *, facts: CallFacts, fold: Fold) -> bool:
    """Is there a now-word in this answer, over held calls of which ONE or more are scheduled for later?
    The hold decision carries it instead of releasing the old time.

    Read wide, because here a doubt keeps the action from going out: "já" counts, and so does a word
    that is part of a held name. Only "agora sim" does not. What ``facts`` or ``fold`` raise goes to the
    caller, which releases nothing."""
    if not any(_schedules(held, facts)):
        return False
    return bool(_NOW_OR_ALREADY_RE.search(_NOW_YES_RE.sub(" ", _text(fold(text)))))


def _meant(rows: "list[Any]", text: Any, schedules: "list[str]", facts: CallFacts,
           fold: Fold) -> "list[int]":
    """The scheduled rows a "now" is about: of the ones the message names, or of all of them when it
    names none. A part of a name that more than one name has leaves every row in doubt."""
    names = [held_names([row], facts=facts) for row in rows]
    low, named = _text(fold(str(text or ""))), set()
    for name in sorted({n for row in names for n in row}, key=len, reverse=True):
        found = _name_re(name, fold)
        if found and found.search(low):
            named |= {i for i, row in enumerate(names) if name in row}
            low = found.sub(f" {_NAME_MARK} ", low)
    words = [_words_of_names(row, fold) for row in names]
    part = set(_WORD_RE.findall(_request_part(low))) & set().union(*words)
    if part:
        owners = [i for i, of_row in enumerate(words) if part <= of_row]
        if len({tuple(names[i]) for i in owners}) != 1:
            return list(range(len(rows)))
        named |= set(owners)
    return [i for i in (sorted(named) or range(len(rows))) if schedules[i]]


def _asked_now(rows: "list[Any]", text: Any, has_written_clock: bool, ego_confirmed: bool,
               facts: CallFacts, fold: Fold,
               nouns: "Optional[Iterable[str]]") -> "list[tuple[int, str]]":
    """``(the row, its schedule argument)`` of each row the message asks to happen now: one to change,
    or more than one to ask about. With ``nouns``, only a message that is nothing but the order."""
    try:
        schedules = _schedules(rows, facts)
        names = held_names(rows, facts=facts)
        if not any(schedules) or not asks_immediate(
                text, has_written_clock=has_written_clock, ego_confirmed=ego_confirmed,
                names=[*names, *(nouns or ())], fold=fold):
            return []
        if nouns is not None and not _only_the_order(
                _without_names(_text(fold(str(text or ""))), names, fold),
                _words_of_names(names, fold), _words_of_names(nouns, fold)):
            return []
        return [(i, schedules[i]) for i in _meant(rows, text, schedules, facts, fold)]
    except Exception:      # noqa: BLE001 — in doubt the schedule stays
        return []


def asks_which_now(held: "Iterable[Any]", text: Any, *, has_written_clock: bool, ego_confirmed: bool,
                   facts: CallFacts, fold: Fold, nouns: "Iterable[str]" = ()) -> bool:
    """Does the message ask for now, and not say WHICH of the held rows? Then
    :func:`reschedule_held_to_now` changed nothing. Ask, and have the answer say both ("manda agora a da
    Sala Azul"): nothing keeps the word for the next turn."""
    return len(_asked_now(list(held or ()), text, has_written_clock, ego_confirmed, facts, fold,
                          nouns)) > 1


def reschedule_held_to_now(held: "Iterable[Any]", text: Any, *, has_written_clock: bool,
                           ego_confirmed: bool, facts: CallFacts, fold: Fold,
                           nouns: "Iterable[str]" = ()) -> "tuple[list[Any], list[str]]":
    """``(the held rows, the tools that lost their scheduled time)``, when the message is the order to
    do ONE of the scheduled rows now (:func:`asks_immediate`); else the rows as they are and ``[]``.

    Every word of the message is read. ``nouns`` are the ones your proposals use for what is held
    ("mensagem", "aviso"): with none of them, "manda agora a mensagem" changes nothing.

    The row is copied and never changed. Show the proposal again after it: without its time it is
    another proposal, and nobody has said yes to it."""
    rows = list(held or ())
    asked = _asked_now(rows, text, has_written_clock, ego_confirmed, facts, fold, nouns)
    if len(asked) != 1 or not isinstance(row := rows[asked[0][0]], dict):
        return rows, []
    (at, name), args = asked[0], row["arguments"]
    rows[at] = {**row, "arguments": {k: v for k, v in args.items() if k != name}}
    return rows, [str(row["tool"])]


def drop_held_when(calls: "Iterable[Any]", text: Any, *, has_written_clock: bool,
                   ego_confirmed: bool, facts: CallFacts, fold: Fold) -> "list[str]":
    """The same for the call objects this turn has just held: the scheduled time is deleted from the
    ``arguments`` of the one the message asks for now, in place. Returns its tool, for a log line.

    The message is the request that made the calls, so it may say more than the order."""
    rows = list(calls or ())
    asked = _asked_now(rows, text, has_written_clock, ego_confirmed, facts, fold, None)
    args = raw_parts(rows[asked[0][0]])[1] if len(asked) == 1 else None
    if not isinstance(args, dict):
        return []
    args.pop(asked[0][1], None)
    return [call_parts(rows[asked[0][0]])[0]]
