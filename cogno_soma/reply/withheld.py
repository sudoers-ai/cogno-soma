"""What the judge contested and no read confirms does not leave in the reply.

When the correction loop ends on a rejection, the voice writes one more reply from the executor's
data and the critique, and that reply goes out: nobody judges it again. This rule reads it once
more, without a model. A sentence that states a VALUE the last critique cites, and that no
successful read of the turn holds, is withheld, and one sentence of the application's says that
something could not be confirmed.

* **A value is a value however it is written.** "noventa e cinco reais" is the 95 of the critique, "às
  duas da tarde" its 14h and "sexta" its Friday (``_in_digits``). A number the critique cites is
  contested under any unit, and a NAME it cites is contested when nothing the turn has says it.
* **A number confirms only a number of its kind.** The 10 of "5/10", of "10:00", of "10 days" or of
  "room 10" does not make a price of $ 10 true.
* **The critique is read for its set of values, never for its meaning.** Telling an endorsement
  from an objection is not something a deterministic rule reads safely. A value the critique cites
  and a read holds STAYS, whatever the critique says about it.
* **A total stays when the arithmetic comes out**, over values written with the SAME unit: the sum
  of ALL the parts the reply lists and the turn holds, repeats included, or of all the ones that were
  read, in a sentence that says it is a total. A sum of some of the parts is no total, and when a
  total goes, a sum the reply made of some of its parts goes with it. The parts a read holds stay.
  An amount the reply lists times the units of time it lists ("$ 80 an hour, 3 hours") counts too. A
  room number and a day are no price, whatever they add up to, and neither is a number with no unit.
* **A sentence goes whole or stays whole**, and it only ends where that is sure (``_passages``): the
  dot of a title, or a line that goes on in the next, ends none.
* **An enumeration goes whole.** "Cancelled:" and the hours under it are one statement: with one of
  the hours gone the others would say less than the truth, and with the first line gone they would
  say the opposite.
* **A sentence shares the fate of the one it refers to** (``_references``). "It is on Friday", "Nesse
  dia não abrimos", "We meet there", the answer to a question: each would speak of something else once
  the other is gone. So does a sentence whose correction, condition or denial is withheld ("..., but
  only for $ 95", "That day there is no class at 14h").
* **What the application declared stays too**: the price in the persona's configuration, the clock.
  ``known_names`` are the names the application vouches for.
* **What the contact wrote is no source of a value the judge refused.** They may say "$ 10" where the
  read says "$ 60", and the judge had both in view. With no critique to go by nobody has refused the
  value, and one the contact GAVE then stays: the amount they said they paid, their own telephone. Never against a read:
  where one has an amount, theirs is no source of another, and neither is it of a price where the
  application declares prices. A value they only ASKED about ("is it
  $ 95?") was not given.
* **A link, and a key money is sent to, are never confirmed on the contact's word**: an e-mail address, a
  telephone, a document or account number or a random key, where any sentence of the reply speaks of a payment.
* **A link is a link wherever it is**: between quotes, in brackets, in JSON, in emphasis, with or
  without its scheme. EVERY link nothing the turn has holds is contested, and so is every payment key,
  whatever the critique cites: the judge that names the right one says nothing of the other. An e-mail
  address that is no payment key is contested when the critique cites an address of its site.
* For the rest, a rejection that cites no value (a matter of style, a rule) withholds nothing.
* **When nobody can say what was contested, every value no read holds is.** That is a judge that did
  not answer or could not be understood, a rejection with no reason, and a turn with no verdict at
  all. The outcome is then :data:`OUTCOME_UNJUDGED`. ``trust_unjudged`` lets a turn with no verdict
  go out as it is, for an application that does not ask for one on every turn.

**What it does not see.** The denial of a read ("there is no class" over a read that has one) and data of
ANOTHER person that a read of the turn holds: both have a source. A name when there is no critique. A length
of time a read has ("7 hours") holds the hour "7h", because ``hour_twins`` says they may be one.

**When the check cannot be made** (a reader that raises, more text than ``max_chars``), nothing says
the contested reply is true, so the whole of it is withheld and the outcome is
:data:`OUTCOME_UNCHECKED`. ``ship_unchecked`` sends it instead.

The record on ``ctx.metadata`` is an outcome and a count, never text. Run it once the voice has
written, after the rules that may replace the reply.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

from cogno_anima import metakeys as mk
from cogno_anima.verdict import VERDICT_BOOLEAN

from cogno_soma.pipeline import LEDGER_REPAIRS, LEDGER_VERDICT_READ
from cogno_soma.reply._in_digits import (announced_prices, day_names, days_of, hours_meant,
                                         in_digits, visible, without_other_kinds)
from cogno_soma.reply._name_words import NOT_A_NAME
from cogno_soma.reply._passages import ABBREVIATIONS, passages, plain, without_numbering
from cogno_soma.reply._references import asks, with_what_goes
from cogno_soma.reply.protocols import (Executions, RecordNet, count_net, judge_exhausted,
                                        positive_int)
from cogno_soma.reply.provenance import BARE_NUMBER, ValueKey, ValueReader, declared_texts

logger = logging.getLogger(__name__)

__all__ = ["EXHAUSTION_RETENTION_KEY", "OUTCOME_NOTHING", "OUTCOME_UNCHECKED", "OUTCOME_UNJUDGED",
           "OUTCOME_WITHHELD", "VALID_RETENTION_OUTCOMES", "WithholdingSpec",
           "retention_trace_section", "withheld_this_turn", "withhold_rejected_claims"]

#: ``ctx.metadata``: ``{"outcome": <one of VALID_RETENTION_OUTCOMES>, "withheld": <count, None when
#: the check did not run>}``.
EXHAUSTION_RETENTION_KEY = "_exhaustion_retention"

OUTCOME_WITHHELD = "rejected_claim_withheld"
OUTCOME_NOTHING = "nothing_withheld"
#: The reply could not be checked, and the whole of it was withheld.
OUTCOME_UNCHECKED = "unchecked_reply_withheld"
#: Values no read holds were withheld from a reply that has no verdict to go by.
OUTCOME_UNJUDGED = "unjudged_value_withheld"
VALID_RETENTION_OUTCOMES = (OUTCOME_WITHHELD, OUTCOME_NOTHING, OUTCOME_UNCHECKED, OUTCOME_UNJUDGED)

# A link, with or without its scheme, wherever it is written: between quotes, in JSON, in emphasis.
# An ending that is not one of these, or is also a word ("me", "it"), needs a path, or "www.", to make a link.
_IN_A_LINK = r"[^\s)>\]<{}|\\^\"'`“”‘’«»]"
_URL = re.compile(
    rf"(?<![^\W_])(?:https?://|www\.(?=\w)){_IN_A_LINK}+"
    r"|(?<![^\W_])(?<![@.-])(?:[a-z\d](?:[a-z\d-]{0,62})\.)+(?:"
    r"(?:com|org|net|edu|gov|io|app|dev|info|biz|shop|store|xyz|cloud|website|tech|bank|example|test|br|pt|mx|ar|uk)(?![\w@-]|\.\w)"
    rf"(?:[/?#]{_IN_A_LINK}*)?|[a-z]{{2,24}}/{_IN_A_LINK}+)", re.IGNORECASE)
_SCHEME = re.compile(r"^(?:https?://)?(?:www\.)?")
_LOCAL_PART = re.compile(r"[\w.+-]")
_DOMAIN = re.compile(r"[\w-]+\.[\w.-]+\b")

# A sentence that says it adds up. Portuguese, English and Spanish, without accents.
_A_TOTAL = re.compile(r"\b(?:tota(?:l|is|les|ls|liza\w*)|soma\w*|sum\w*|suma\w*|juntos?|juntas?|together|"
                      r"altogether|(?:in|ao|en)\s+(?:all|todo|total)|tudo|add\w*\s+up)\b|=")
_A_WORD = re.compile(r"[^\W\d_]{2,}")
_TOKEN = re.compile(r"\S+")
# An abbreviation, where a dot says it is one ("Av. Azul"). "Max" is a name with no dot after it.
_ABBREVIATED = re.compile(r"([^\W\d_]{2,})\.(?=\s*\S)")
# A field of a machine's text that is two to four words in small letters (``"teacher": "ana lemos"``), or one
# word where the name of the field says who or what it is: ``"color": "rosa"`` names nobody.
_WORDS = r"[^\W\d_]+(?:[ '-][^\W\d_]+){1,3}"
_BETWEEN_NAMES = frozenset("de da do dos das del la las los e y".split())
_WHO = (r"(?:\w*(?:name|nome|nombre|title|titulo|título|teacher|prof\w*|instru\w+|student|alun[oa]s?|alumn[oa]s?|client\w*|customer|contact\w*|contato|"
        r"person|pessoa|persona|owner|respons\w+|host|author|autora?|user|usu[aá]ri[oa]|who|quem|quien|class|turma|clase|group|grupo|workshop|oficina|taller))")
_A_FIELD = re.compile(
    rf"""["']({_WORDS})["'](?!\s*:)|[:=|]\s*({_WORDS})\s*(?=[|,;\n}}\]]|$)|^({_WORDS})$"""
    rf"""|\b{_WHO}["']?\s*[:=]\s*["']?([^\W\d_]+)(?=["']?\s*(?:[|,;\n}}\]]|$))""", re.MULTILINE | re.IGNORECASE)
# How many amounts, and how many units of time, a product is tried with.
_FACTORS_MAX = 12
# The arithmetic of a derivation: the default precision, and no trap. A result out of range is not
# a number, and equals no total.
_ARITHMETIC = Context(prec=28, traps=[])


class _TooLong(Exception):
    """More text than the rule may read."""


@dataclass(frozen=True)
class WithholdingSpec:
    """What the application brings.

    * ``reader``: how the deployment reads a value;
    * ``executions``: every tool call of the turn;
    * ``note_after_reads``: the sentence added under what is left, when some read ran this turn;
    * ``note_without_reads``: the whole reply when no read ran and nothing is left. With no read
      and something left, nothing is added: the sentence would hint at a lookup nobody made;
    * ``max_chars``: the reply, the critique and the read results together, in characters;
    * ``ship_unchecked``: send a contested reply that could NOT be checked. It lets out, unverified,
      the figures a judge has just rejected. Only ``True`` turns it on;
    * ``trust_unjudged``: leave a reply alone when the turn has NO verdict. It lets out every value
      an application with a failing judge never checked. Only ``True`` turns it on, and a judge that
      was asked and did not answer is not covered by it.

    Neither note may be blank, or a withheld reply would end the turn in silence."""

    reader: ValueReader
    executions: Executions
    note_after_reads: str
    note_without_reads: str
    max_chars: int
    ship_unchecked: bool = False
    trust_unjudged: bool = False

    def __post_init__(self) -> None:
        positive_int("max_chars", self.max_chars)
        for name in ("note_after_reads", "note_without_reads"):
            text = getattr(self, name)
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{name} must be a sentence")

    def note(self, evidence: str) -> str:
        return self.note_after_reads if evidence.strip() else self.note_without_reads


def _quantity(key: ValueKey, reader: ValueReader) -> "Optional[tuple[str, Decimal]]":
    """``(unit, how many)`` of a value that can be added to another one with that unit. A date and a
    clock time are not quantities, and "14h" may be a clock time."""
    if key[0] not in ("money", "pct", "unit") or not isinstance(key[1], Decimal):
        return None
    if not key[1].is_finite() or list(reader.hour_twins(key)):
        return None
    return (f"unit:{key[2]}" if key[0] == "unit" else str(key[0])), key[1]


class _Totals:
    """What the values the reply ``listed`` and the ones that were ``read`` add up to. Built once per
    reply.

    ``listed`` has, passage by passage, every value in the order it is written, repeats included, and
    whether the turn holds it. A total is the sum of ALL the parts since the last total, or since the
    start, or of the ones that follow it. A sum of some of them is not one: "$ 80, $ 40 and $ 80" is $ 200,
    and never $ 120. Neither is a sum with a part nobody read.

    A price said twice may be two parts, or one that is said again. It counts as many times as one
    passage says it ("$ 80 + $ 40 + $ 80") or one source has it (``seen``). Said more often than that
    nothing is known, unless the sentence of the total writes its parts again.

    The sum of ALL the read ones is a total only where the sentence calls it one: the two prices of
    a list also add up to something."""

    def __init__(self, listed: "Sequence[Sequence[tuple[ValueKey, bool]]]", read: "Sequence[ValueKey]",
                 seen: "Mapping[ValueKey, int]", reader: ValueReader) -> None:
        self._reader = reader
        self._listed: "list[tuple[str, Decimal, bool, int]]" = [
            (*quantity, held, at) for at, passage in enumerate(listed) for key, held in passage
            if (quantity := _quantity(key, reader)) is not None]
        self._factors = [key for passage in listed for key, held in passage if held]
        self._read = [quantity for key in read if (quantity := _quantity(key, reader)) is not None]
        self._times: "Counter[tuple[str, Decimal]]" = Counter()
        for key, times in seen.items():
            if (quantity := _quantity(key, reader)) is not None:
                self._times[quantity] = max(self._times[quantity], times)
        for (unit, number, _, _), times in Counter(self._listed).items():
            self._times[unit, number] = max(self._times[unit, number], times)
        self._totals: "Optional[frozenset[tuple[str, Decimal]]]" = None
        self._read_total: "frozenset[tuple[str, Decimal]]" = frozenset()
        self._unread: "set[tuple[str, Decimal]]" = set()               # neither a part nor a total
        self._said_again: "set[str]" = set()                          # units with a part said more often than known

    def derives(self, key: ValueKey, sentence: str) -> bool:
        target = _quantity(key, self._reader)
        if target is None:
            return False
        if self._totals is None:
            with localcontext(_ARITHMETIC):
                units = {unit for unit, *_ in self._listed}
                self._totals = frozenset(t for t in (*(sums for unit in units for sums in self._sums(unit)),
                                                     *self._products()) if t[1].is_finite())
                parts = {unit: [n for u, n in self._read if u == unit] for unit, _ in self._read}
                self._read_total = frozenset((unit, sum(ns, Decimal(0))) for unit, ns in parts.items() if len(ns) > 1)
        return target in self._totals or (
            target in self._read_total and _A_TOTAL.search(plain(sentence)) is not None
            and target[0] not in self._said_again
            and not any(unit == target[0] and number != target[1] for unit, number in self._unread))

    def _sums(self, unit: str) -> "Iterable[tuple[str, Decimal]]":
        """The totals the reply writes, of one unit, that come out."""
        listed = [(number, held, at) for u, number, held, at in self._listed if u == unit]
        own: "dict[int, Counter[Decimal]]" = {}
        for number, held, at in listed:
            if held:
                own.setdefault(at, Counter())[number] += 1
        since, all_of_them = _Parts(unit, self._times), _Parts(unit, self._times)
        for i, (number, held, at) in enumerate(listed):
            restated = own.get(at, Counter())
            if held:
                all_of_them.add(number)
                if number != since.total(restated):                   # else a total the turn holds too
                    since.add(number)
                continue
            after = _Parts(unit, self._times)
            for follows, a_part, _ in listed[i + 1:] if since.empty else ():
                if not a_part:
                    break
                after.add(follows)
            if number in (since.total(restated), all_of_them.total(restated), after.total(restated)):
                yield unit, number
                since = _Parts(unit, self._times)
            else:
                since.known = all_of_them.known = False
                self._unread.add((unit, number))
        if all_of_them.again:
            self._said_again.add(unit)

    def _products(self) -> "Iterable[tuple[str, Decimal]]":
        distinct = list(dict.fromkeys(self._factors))
        amounts = [quantity[1] for key in distinct if key[0] == "money"
                   and (quantity := _quantity(key, self._reader)) is not None][:_FACTORS_MAX]
        times = [key[1] for key in distinct if key[0] == "unit" and isinstance(key[1], Decimal)][:_FACTORS_MAX]
        for amount in amounts:
            for i, time in enumerate(times):
                yield "money", amount * time
                for other in times[i + 1:]:
                    yield "money", amount * time * other


class _Parts:
    """Parts of one unit, added up."""

    def __init__(self, unit: str, times: "Mapping[tuple[str, Decimal], int]") -> None:
        self._unit, self._times = unit, times
        self._said: "Counter[Decimal]" = Counter()
        self._sum, self._counted, self.again = Decimal(0), 0, False
        self.known = True                                             # no part among them that nobody read

    @property
    def empty(self) -> bool:
        return not self._said

    def add(self, number: Decimal) -> None:
        self._said[number] += 1
        if self._said[number] <= self._times.get((self._unit, number), 0):
            self._sum += number
            self._counted += 1
        else:
            self.again = True

    def total(self, restated: "Mapping[Decimal, int]") -> "Optional[Decimal]":
        """Their sum, and ``None`` when it is not known. ``restated``: what the sentence of the total
        lists itself."""
        if not self.known or self._counted < 2 or self.again and any(
                restated.get(number, 0) != min(times, self._times.get((self._unit, number), 0))
                for number, times in self._said.items()):
            return None
        return self._sum


def _read_evidence(ctx: Any, executions: Executions) -> str:
    """The text of every SUCCESSFUL READ of the turn. A write, and a call that failed, confirm no
    value."""
    results = (str(getattr(call, "result", "") or "") for call in executions(ctx)
               if getattr(call, "ok", None) is True
               and getattr(call, "side_effect", False) is not True
               and getattr(call, "tool_mutating", None) is not True)
    return "\n".join(dict.fromkeys(r for r in results if r))         # the same read twice is one read


def _email_at(text: str, at: int, start: int) -> "Optional[tuple[int, int]]":
    """The span of the e-mail address around the ``@`` at ``at`` (-1 when there is none), not
    reaching before ``start``. It begins at the first word boundary of the run of characters
    before the ``@``."""
    begin = at
    while begin > start and _LOCAL_PART.match(text, begin - 1):
        begin -= 1
    while begin < at and not _boundary(text, begin):
        begin += 1
    domain = _DOMAIN.match(text, at + 1) if begin < at else None
    return (begin, domain.end()) if domain else None


def _word(text: str, i: int) -> bool:
    return 0 <= i < len(text) and (text[i].isalnum() or text[i] == "_")


def _boundary(text: str, i: int) -> bool:
    return _word(text, i - 1) != _word(text, i)


def _one_address(written: str) -> str:
    """One address however it is written: no scheme, no "www.", no mark at its end."""
    folded = written.lower().replace("&amp;", "&").rstrip(".,;:!?…*_~/")
    return _SCHEME.sub("", folded)


def _is_link(address: str) -> bool:
    return "@" not in address or "/" in address


def _host(address: str) -> str:
    return re.split(r"[/?#]", address.rpartition("@")[2], maxsplit=1)[0]


def _addresses(text: str) -> "set[str]":
    """Every e-mail address and link of ``text``, as :func:`_one_address` writes it, from left to
    right and without overlap. One pass: a pattern that looks for the local part first reads a long
    run of letters again from each of them."""
    text = visible(text).replace("\\/", "/")                              # JSON may escape a slash
    out: "set[str]" = set()
    pos = 0
    link = _URL.search(text)
    at = text.find("@")
    mail = _email_at(text, at, pos)
    while link is not None or at >= 0:
        if at >= 0 and mail is None:                  # an "@" of no address
            at = text.find("@", at + 1)
            mail = _email_at(text, at, pos)
            continue
        if mail is None or (link is not None and link.start() < mail[0]):
            assert link is not None
            begin, pos = link.span()
        else:
            begin, pos = mail
        out.add(_one_address(text[begin:pos]))
        if link is not None and link.start() < pos:
            link = _URL.search(text, pos)
        if mail is not None and mail[0] < pos:
            at = text.find("@", max(pos, at))
            mail = _email_at(text, at, pos)
    return out


def _critique(meta: "Mapping[str, Any]") -> "Optional[str]":
    """The reason of a rejection the judge GAVE. ``None`` when there is none to go by: no verdict,
    one that could not be read or asked for (the last row of ``mk.JUDGE_ATTEMPTS`` says so), or a
    rejection with no reason."""
    if not judge_exhausted(meta):
        return None
    ledger = meta.get(mk.JUDGE_ATTEMPTS)
    last = ledger[-1] if isinstance(ledger, list) and ledger else None
    if isinstance(last, Mapping):
        repairs = last.get(LEDGER_REPAIRS)
        if (last.get(LEDGER_VERDICT_READ, VERDICT_BOOLEAN) != VERDICT_BOOLEAN
                or any(str(mark).endswith(":critique")
                       for mark in (repairs if isinstance(repairs, list) else ()))):
            return None
    rejection = meta.get(mk.VOICE_CORRECTION)
    reason = rejection.get("reason") if isinstance(rejection, Mapping) else None
    return reason if isinstance(reason, str) and reason.strip() else None


def _given(said: str) -> str:
    """What a text of the contact states, without what it asks."""
    return "\n".join(passage for passage, _ in passages(said) if not asks(passage))


def _written(text: str) -> str:
    """``text`` as the values in it are compared."""
    return in_digits(without_numbering(text))


def _numbers(keys: "Iterable[ValueKey]", *, twelve: bool = True) -> "set[Decimal]":
    """The number of each of these values, whatever its unit: the day of a date, the hour of a clock
    time, and, with ``twelve``, that hour as a clock of twelve hours shows it."""
    out: "set[Decimal]" = set()
    for key in keys:
        value = key[1]
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or value != value:
            continue                                                       # no number, or not one
        number = Decimal(value)
        out.add(number.copy_abs())
        if twelve and (key[0] == "time" or key[-1] == "h") and 12 < number < 24:
            out.add(number - 12)
    return out


def _hour_or(key: ValueKey) -> str:
    """The kind of a value, for one text to speak against another. "14h" is an hour as "14:00" is."""
    return "time" if key[0] == "unit" and key[2] == "h" else f"unit:{key[2]}" if key[0] == "unit" else str(key[0])


# A sentence that says what something costs, and not what somebody paid.
_A_PRICE = re.compile(r"\b(?:cust\w+|cuesta\w*|cost\w*|precos?|precios?|pric\w+|valor(?:es)?|taxas?|tarifas?|fees?|sai por|sale por|fica por)\b")
# Where a reply speaks of a payment, and what money is sent to: a random key, an IBAN, or five digits or more
# with the marks of a telephone, a document or an account. Letters and digits are what is compared.
_A_PAYMENT = re.compile(
    r"\b(?:pix|chaves?|claves?|iban|cbu|cvu|alias|swift|pague\w*|pagar|pagamentos?|pagos?|pay|payments?|bank\w*|bancari[oa]s?|account|agencia|conta|cuenta|transf\w+|"
    r"deposit\w*|wire|favorecido|beneficiari[oa]|beneficiary)\b")
_A_KEY = re.compile(
    r"(?<![\w-])(?<![$€])(?<![$€]\s)(?:[0-9a-f]{8}(?:-?[0-9a-f]{4}){3}-?[0-9a-f]{12}|[a-z]{2}\d{2}(?:\s?[a-z\d]{4}){3,7}(?:\s?[a-z\d]{1,3})?|"
    r"\+?\(?\d(?:[().\s/-]{0,2}\d){4,24})(?![\w-])", re.IGNORECASE)

# A telephone as one is written, and no date and no amount: eight digits or more, the last four or more together.
_A_TELEPHONE = re.compile(r"\+?(?=(?:\D{0,2}\d){8,15}$)[\d() -]*\d{3,5}[ -]?\d{4}")


def _of_a_name(field: str) -> "list[str]":
    """The words of a field, unless one of them is no part of a name: "a cor rosa" is a colour."""
    folded = plain(field)
    return [] if NOT_A_NAME.difference(_BETWEEN_NAMES).intersection(folded.split()) else _A_WORD.findall(folded)


def _payment_key(written: str) -> str:
    return re.sub(r"[^a-z\d]", "", written.lower())


def _day_and_hour(keys: "Iterable[ValueKey]") -> "set[Decimal]":
    """The day, the month and the year of the dates, and the hour and the minutes of the times."""
    return {Decimal(int(part)) for key in keys if key[0] in ("date", "time") for part in key[1:] if part is not None}


class _Read:
    """The values, the days, the addresses and the words of some texts."""

    def __init__(self, texts: "Iterable[tuple[str, bool]]", reader: ValueReader, *,
                 twelve: bool = True) -> None:
        self._reader = reader
        written = self._written = [(_written(text), machine) for text, machine in texts]
        self._sources = [reader.source_from_text("text", text, machine=machine)
                         for text, machine in written]
        keys = self.keys = [key for source in self._sources for key in source.keys]
        self.numbers = _numbers([*keys, *(key for text, machine in written if machine
                                          for key in reader.bare_numbers(text))], twelve=twelve)
        self.days = days_of(keys).union(*(day_names(text) for text, _ in written))
        self.addresses: "set[str]" = set().union(*(_addresses(text) for text, _ in texts))
        # What a name may be read from: a word with a capital, or one that is a field of its own. The
        # "rosa" of "a cor rosa" says nothing of somebody called Rosa.
        self.names = {word for text, _ in texts for word in _capitals(text)}.union(
            word for text, machine in texts if machine for field in _A_FIELD.finditer(text)
            for word in _of_a_name(" ".join(filter(None, field.groups()))))

    def holds(self, literal: str, key: ValueKey) -> bool:
        return any(self._reader.holds(source, literal, key) for source in self._sources)

    def times(self) -> "dict[ValueKey, int]":
        """How often the text that says each value most says it."""
        out: "dict[ValueKey, int]" = {}
        for text, machine in self._written:
            numbers = BARE_NUMBER.findall(without_other_kinds(text)) if machine else []
            said = Counter([*self._reader.grammar.value_keys(text), *(
                self._reader.grammar.value_keys("\n".join(map(self._reader.as_money, numbers))) if numbers else ())])
            out.update((key, times) for key, times in said.items() if times > out.get(key, 0))
        return out


class _Known(_Read):
    """What the turn has to say a value is true: the reads, what the application declared, and, with
    no critique, what the contact ``gave`` that no read speaks against."""

    def __init__(self, texts: "Sequence[tuple[str, bool]]", reader: ValueReader, *,
                 gave: "Sequence[str]" = (), evidence: str = "") -> None:
        super().__init__(texts, reader, twelve=False)
        self.numbers |= _day_and_hour(self.keys)
        self._declares_a_price = any(key[0] == "money" for source in self._sources[1:] for key in source.keys)
        self.payment_keys = {_payment_key(key) for text, _ in self._written for key in _A_KEY.findall(text)}
        self._telephones: "dict[str, list[str]]" = {}
        for key in self.payment_keys:
            if len(key) >= 10 and key.isdigit():
                self._telephones.setdefault(key[-10:], []).append(key)
        self._their_telephones: "set[str]" = set()
        self.mail_given: "set[str]" = set()
        self._gave: "Optional[_Read]" = None
        if gave:
            said, found = _Read([(text, True) for text in gave], reader, twelve=False), _Read([(evidence, True)], reader)
            self._gave, self._read_kinds = said, {_hour_or(key) for key in found.keys}
            stands = [key for key in said.keys if _hour_or(key) not in self._read_kinds]
            against = [key for key in said.keys if _hour_or(key) in self._read_kinds]
            self.numbers |= (said.numbers - _numbers(against)) | _day_and_hour(stands)
            self.days |= {day for day in said.days if day[0] not in {kind for kind, _ in found.days}}
            self.mail_given = {address for address in said.addresses if not _is_link(address)}
            self._their_telephones = {_payment_key(key) for text, _ in said._written for key in _A_KEY.findall(text)
                                      if _A_TELEPHONE.fullmatch(key)}

    def has_key(self, written: str, at_least: int = 0) -> bool:
        """A telephone may be written with its country code or without."""
        key = _payment_key(written)
        return len(key) >= at_least and (key in self.payment_keys or any(
            key.endswith(one) or one.endswith(key) for one in self._telephones.get(key[-10:], ())))

    def is_their_telephone(self, written: str) -> bool:
        """The contact's own, as they gave it. Whatever a read has, it is no amount that speaks against it."""
        key = _payment_key(written)
        return _A_TELEPHONE.fullmatch(written) is not None and (key in self._their_telephones or len(key) >= 10 and any(
            len(one) >= 10 and (key.endswith(one) or one.endswith(key)) for one in self._their_telephones))

    def holds(self, literal: str, key: ValueKey) -> bool:
        return super().holds(literal, key) or (
            self._gave is not None and _hour_or(key) not in self._read_kinds and self._gave.holds(literal, key))

    def denies_the_price(self, key: ValueKey) -> bool:
        """Does the application declare prices, and not this one? The contact gave it, and no more."""
        return key[0] == "money" and self._declares_a_price and not super().holds("", key)

    def says(self, literal: str, key: ValueKey, *, bare: bool,
             meant: "Callable[[int], tuple[int, ...]]" = hours_meant("")) -> bool:
        """``bare``: the value is a number that does not say of what ("on the 5th"), and a number of
        any kind will do. A price is held by an amount, and never by a day or an hour. An hour is held by
        one its sentence may mean (:func:`~cogno_soma.reply._in_digits.hours_meant`)."""
        if bare and _numbers([key]) & self.numbers:
            return True
        clock = key if key[0] == "time" else next((
            twin for twin in (self._reader.hour_twins(key) if key[0] == "unit" else ()) if twin[0] == "time"), None)
        if clock is None:
            return self.holds(literal, key)
        hours = meant(int(clock[1]))
        if key[0] != "time" and int(clock[1]) in hours:                  # "2h" is the hour of a clock
            return self.holds(literal, key)
        return any(self.holds(literal, ("time", hour, clock[2])) for hour in hours)


class _Cited(_Read):
    """What the critique cites. With no critique, everything."""

    def __init__(self, critique: "Optional[str]", reader: ValueReader) -> None:
        super().__init__([(critique or "", True)], reader)
        self.everything = critique is None
        said = _prose(critique or "")
        self.hosts = {_host(address) for address in self.addresses}
        self.named = _capitals(said)
        # "Av." is no name, and "Max" is one: a word with no dot after it is not short for another.
        whole = {plain(word) for word in _A_WORD.findall(_ABBREVIATED.sub(" ", said))}
        self.words = {word for word in map(plain, _A_WORD.findall(said)) if word in whole or word not in ABBREVIATIONS}

    def says(self, literal: str, key: ValueKey) -> bool:
        return (self.everything or self.holds(literal, key)          # a value with no number too
                or bool(_numbers([key]) & self.numbers))


def _prose(text: str) -> str:
    """``text`` without its links and its e-mail addresses, whose words name nobody."""
    return _URL.sub(" ", _TOKEN.sub(lambda token: " " if "@" in token[0] else token[0], text))


def _capitals(text: str) -> "dict[str, bool]":
    """The words written with a capital, and whether one of them is where a capital has to mean
    something: not at the start of a sentence, a line or a quote, nor in a word all in capitals."""
    out: "dict[str, bool]" = {}
    for found in _A_WORD.finditer(text):
        word = found.group(0)
        if not word[0].isupper():
            continue
        before = text[max(0, found.start() - 8):found.start()].rstrip("\"'“‘«([*_ \t")
        name = before[-1:] not in ".!?…:;-•\n" and not word.isupper()       # "" is in any text
        out[plain(word)] = out.get(plain(word), False) or name
    return out


def _lower(texts: "Iterable[str]") -> "set[str]":
    return {plain(word) for text in texts for word in _A_WORD.findall(text) if word[0].islower()}


def _names(cited: _Cited, known: _Known, reply: str, others: "list[str]") -> "Callable[[str], bool]":
    """Does a passage name what the critique names, and nothing the turn has says? A name is a word
    with a capital, in the reply or in the critique, that no text of the turn writes without one
    when all that shows it is the start of a sentence.

    A name that is also a common word ("Rosa") still goes out in two cases. It opens its sentence in the
    reply, and either the critique writes it in small letters, or the critique opens with it too and the
    turn has the word in small letters. Or, anywhere in the sentence, a field of a read has it among two to
    four words in small letters (``"color": "rosa escuro"``)."""
    in_reply, small_here, small_there = _capitals(_prose(reply)), _lower([reply]), _lower(others)
    contested = {word for word in cited.words - known.names - NOT_A_NAME if (
        in_reply.get(word) and word not in small_here
        or cited.named.get(word)
        or word in cited.named and word in in_reply and word not in small_here | small_there)}
    return lambda passage: any(plain(word) in contested for word in _A_WORD.findall(_prose(passage)))


def _screen(reply: str, critique: "Optional[str]", evidence: str,
            declared: "list[tuple[str, bool]]", gave: "list[str]", known_names: "Iterable[str]",
            reader: ValueReader) -> "tuple[str, int]":
    """``(what is left of the reply, how many passages the check withheld)``. With no critique,
    every value is contested."""
    cited = _Cited(critique, reader)
    known = _Known([(evidence, True), *declared, *((name, False) for name in known_names)], reader,
                   gave=gave, evidence=evidence)
    names = _names(cited, known, reply, [critique or "", evidence, *(text for text, _ in declared)])
    parts = passages(reply)                    # what stays keeps the white space after it
    texts = [passage for passage, _ in parts]
    listed = [[(key, known.says("", key, bare=False)) for key in reader.grammar.value_keys(_written(text))] for text in texts]
    pays = _A_PAYMENT.search(plain(reply)) is not None       # "Use 11 97000-1111. É a nossa chave Pix."
    totals = _Totals(listed, reader.grammar.value_keys(_written(evidence)), known.times(), reader)

    def contested(at: int) -> bool:
        passage = texts[at]
        # A long number that is known whole is no amount, and neither are its pieces.
        written = _written(passage)
        costs = _A_PRICE.search(plain(passage)) is not None
        amounts = " ".join(literal for literal, key in reader.values(written) if key[0] == "money")
        written = _A_KEY.sub(lambda key: " " if known.has_key(key[0], 8) or not (pays or costs or key[0] in amounts)
                             and known.is_their_telephone(key[0]) else key[0], written)
        meant = hours_meant(passage)
        stated, prices = reader.values(written), announced_prices(written)
        priced = cited.everything and costs
        with_a_unit, rest = {key for _, key in stated}, written
        for literal, key in sorted(stated, key=lambda value: len(value[0]), reverse=True):
            if key[0] in ("date", "time", "unit"):
                rest = rest.replace(literal, " ")                  # its digits are no values of their own
        if pays:
            rest = _A_KEY.sub(lambda key: " " if known.has_key(key[0]) else key[0], rest)
        for literal, key in [*stated, *reader.machine_values(rest)]:
            bare = key not in with_a_unit and literal not in prices
            if (cited.says(literal, key) and (not known.says(literal, key, bare=bare, meant=meant)
                                              or priced and known.denies_the_price(key))
                    and (bare or not totals.derives(key, passage))):
                return True
        for literal, key in stated:
            rest = rest.replace(literal, " ")
        if pays and _A_KEY.search(rest):                      # one nobody read
            return True
        return (any(cited.everything or day in cited.days
                    for day in day_names(written, certain=cited.everything) - known.days)
                or any(_is_link(address) or pays or (cited.everything or _host(address) in cited.hosts)
                       and address not in known.mail_given
                       for address in _addresses(passage) - known.addresses)
                or names(passage))

    rejected = [contested(at) for at in range(len(texts))]
    gone = with_what_goes(texts, rejected)
    # A total that goes leaves no sum of some of its parts behind, to be read as the total.
    unread = [[quantity for key, held in values if not held and (quantity := _quantity(key, reader)) is not None] for values in listed]
    taken = [total for text, values, out in zip(texts, unread, gone) if out and _A_TOTAL.search(plain(text)) for total in values]
    left_over = [not out and any(unit == of and part < total for unit, part in values for of, total in taken)
                 for values, out in zip(unread, gone)]
    if any(left_over):
        rejected = [no or partial for no, partial in zip(rejected, left_over)]
        gone = with_what_goes(texts, rejected)
    kept = "".join(passage + space for (passage, space), out in zip(parts, gone) if not out)
    return kept.strip(), sum(rejected)


def withhold_rejected_claims(ctx: Any, spec: WithholdingSpec, *, already_replaced: bool,
                             contact: str, session: "Sequence[str]" = (),
                             known_names: "Sequence[str]" = (),
                             record_net: Optional[RecordNet] = None) -> bool:
    """Apply the rule to ``ctx.superego_result.response``. ``True`` when the reply changed.

    A turn the judge approved (``mk.JUDGE_VERDICT``, a literal ``True``) is left alone. On a
    rejection the critique is read (``mk.VOICE_CORRECTION``). ``already_replaced=True`` says another
    rule wrote the reply that is there, and leaves it alone.

    ``contact`` is what the contact wrote this turn, ``""`` when the agent opened it, and ``session``
    what they wrote before (:func:`~cogno_soma.reply.provenance.session_contact_lines`). Never what
    the assistant answered. They are read only when there is no critique. ``known_names`` are names no
    result has to confirm: the contact's, the persona's, the company's. Without them a greeting by
    name goes when the critique uses the name.
    Never raises."""
    meta = getattr(ctx, "metadata", None)
    result = getattr(ctx, "superego_result", None)
    if result is None or getattr(result, "blocked", False) or not isinstance(meta, dict):
        return False
    reply = str(getattr(result, "response", "") or "")
    if not reply.strip() or already_replaced is True:
        return False
    verdict = meta.get(mk.JUDGE_VERDICT)
    approved = verdict.get("approved") if isinstance(verdict, Mapping) else None
    if approved is True or (approved is not False and spec.trust_unjudged is True):
        return False
    critique = _critique(meta)
    outcome = OUTCOME_UNJUDGED if critique is None else OUTCOME_WITHHELD

    evidence = ""
    try:
        evidence = _read_evidence(ctx, spec.executions)
        if len(reply) + len(critique or "") + len(evidence) > spec.max_chars:
            raise _TooLong
        reader, scan = spec.reader, spec.reader.scan()
        declared = [(scan.take(text, reader.limits.source)[0], machine) for _, text, machine
                    in declared_texts(ctx, contact="", reader=reader)]
        gave = [scan.take(_given(line), reader.limits.source)[0] for line in (contact, *session)] if critique is None else []
        kept, withheld = _screen(reply, critique, evidence, declared, gave, known_names, reader)
    except Exception as exc:  # noqa: BLE001 - the turn goes on, and the contested reply does not
        logger.warning("withheld_check_failed error=%s", type(exc).__name__)
        if spec.ship_unchecked is True:
            return False
        result.response = spec.note(evidence)
        meta[EXHAUSTION_RETENTION_KEY] = {"outcome": OUTCOME_UNCHECKED, "withheld": None}
        count_net(record_net, ctx, OUTCOME_UNCHECKED)
        return True

    if not withheld:
        meta[EXHAUSTION_RETENTION_KEY] = {"outcome": OUTCOME_NOTHING, "withheld": 0}
        return False
    if not kept:
        result.response = spec.note(evidence)
    elif evidence.strip():
        result.response = f"{kept}\n\n{spec.note_after_reads}"
    else:
        result.response = kept
    meta[EXHAUSTION_RETENTION_KEY] = {"outcome": outcome, "withheld": withheld}
    count_net(record_net, ctx, outcome)
    logger.warning("rejected_claim_withheld withheld=%d judged=%s", withheld, critique is not None)
    return True


def retention_trace_section(raw: Any) -> "dict[str, Any]":
    """The record as it may be stored: ``{}`` when the rule did not run on this turn. ``withheld`` is
    ``None`` when nobody counted, which is not zero."""
    if not isinstance(raw, Mapping) or raw.get("outcome") not in VALID_RETENTION_OUTCOMES:
        return {}
    count = raw.get("withheld")
    valid = isinstance(count, int) and not isinstance(count, bool) and count >= 0
    return {"outcome": raw["outcome"], "withheld": count if valid else None}


def withheld_this_turn(meta: Any) -> bool:
    """Did this rule take something out of the reply? The outcome says it, unless the count beside it
    is zero. A record with no outcome says no."""
    section = retention_trace_section(meta.get(EXHAUSTION_RETENTION_KEY)
                                      if isinstance(meta, Mapping) else None)
    return (section.get("outcome") == OUTCOME_UNCHECKED
            or (section.get("outcome") in (OUTCOME_WITHHELD, OUTCOME_UNJUDGED)
                and section["withheld"] != 0))
