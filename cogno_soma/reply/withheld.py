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
  "room 10" does not make a price of $ 10 true. A day, an hour, a telephone and a random key are ONE thing: the 7 of "7/8" is no
  "7 places left", and "dia 20" is held by a day and never by "20 places". The 9 of "das 9 às 18h" is held by the 09:00 of a read.
  A telephone a read holds takes nothing beside it: the price and the day before "(11 97000-1111)" need their own source.
  A number the turn has in WORDS says what it counts, and holds that count and no other: "três encontros" is no "sala 3".
* **The critique is read for its set of values, never for its meaning.** Telling an endorsement
  from an objection is not something a deterministic rule reads safely. A value the critique cites
  and a read holds STAYS, whatever the critique says about it.
* **A total stays when the arithmetic comes out**, over values written with the SAME unit: the sum
  of ALL the parts the reply lists and the turn holds, repeats included, or of all the ones that were
  read, in a sentence that says it is a total. A sum of some of the parts is no total, and when a
  total goes, a sum the reply made of some of its parts goes with it. A total goes with any part that goes: it would say
  how much that part was. The parts a read holds stay, and so does a total a read holds.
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
* **What the contact wrote is no source of a value.** They may say "$ 10" where the read says "$ 60", and "I was told it is
  $ 10" where nothing was read. Their own telephone stays, with no critique to go by: it is theirs to give. With
  ``trust_the_contact``, and no critique, so does any value they GAVE: the amount they said they paid, the day they asked for.
  Never against a read: where one has an amount, theirs is no source of another, and neither is it of a price where the
  application declares prices. A value they only ASKED about ("is it
  $ 95?") was not given.
* **A link, and a key money is sent to, are never confirmed on the contact's word**: an e-mail address, a
  telephone, a document or account number or a random key, where any sentence of the reply speaks of a payment.
* **A link is a link wherever it is**: between quotes, in brackets, in JSON, in emphasis, with or
  without its scheme. EVERY link nothing the turn has holds is contested, and so is every payment key,
  whatever the critique cites: the judge that names the right one says nothing of the other. An e-mail
  address that is no payment key is contested when the critique cites an address of its site. A write holds no value, but the
  link it answered with, and was not given, is one the turn has: the room it has just made.
* For the rest, a rejection that cites no value (a matter of style, a rule) withholds nothing.
* **When nobody can say what was contested, every value no read holds is.** That is a judge that did
  not answer or could not be understood, a rejection with no reason, and a turn with no verdict at
  all. The outcome is then :data:`OUTCOME_UNJUDGED`. ``trust_unjudged`` lets a turn with no verdict
  go out as it is, for an application that does not ask for one on every turn.

**The passes of a turn.** You may run the pipeline more than once for one reply: a model that failed, a claim that
was not true, a reply that repeated the last one. The contact reads the text of ONE pass, and the judge may have
refused a value in another. So the rule runs once more over the turn, on the reply your repairs leave
(:func:`withhold_what_another_pass_refused`): what the judge refused in any pass leaves the text that goes, whichever
pass wrote it, judged or not. A verdict nobody could read refuses what its own pass wrote, and nothing else.

**What it does not see.** The denial of a read ("there is no class" over a read that has one) and data of
ANOTHER person that a read of the turn holds: both have a source. A name when there is no critique. A length
of time a read has ("7 hours") holds the hour "7h", because ``hour_twins`` says they may be one.

**When the check cannot be made** (a reader that raises, more text than ``max_chars``), nothing says
the contested reply is true, so the whole of it is withheld and the outcome is
:data:`OUTCOME_UNCHECKED`. ``ship_unchecked`` sends it instead.

The record on ``ctx.metadata`` is an outcome and a count, never text. Run it once the voice has
written, after the rules that may replace the reply. A reply that a rule of yours only took a sentence OUT of was
not replaced: what is left is the voice's, and is read.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from typing import Any, Callable, Collection, Iterable, Mapping, Optional, Sequence

from cogno_anima import metakeys as mk
from cogno_anima.verdict import VERDICT_BOOLEAN

from cogno_soma.blocks.split import context_text
from cogno_soma.pipeline import LEDGER_REPAIRS, LEDGER_VERDICT_READ
from cogno_soma.reply._in_digits import (A_TIME_FIELD, announced_prices, day_names, days_of, hours_meant,
                                         in_digits, visible, what_it_counts, without_other_kinds)
from cogno_soma.reply._name_words import NOT_A_NAME
from cogno_soma.reply._passages import ABBREVIATIONS, passages, plain, without_numbering
from cogno_soma.reply._references import asks, with_what_goes
from cogno_soma.reply._whose_words import put_together, whose_words
from cogno_soma.reply.protocols import (Executions, RecordNet, count_net, judge_exhausted,
                                        positive_int)
from cogno_soma.reply.provenance import BARE_NUMBER, ValueKey, ValueReader, _args_text, declared_texts

logger = logging.getLogger(__name__)

__all__ = ["EXHAUSTION_RETENTION_KEY", "OUTCOME_NOTHING", "OUTCOME_UNCHECKED", "OUTCOME_UNJUDGED",
           "OUTCOME_WITHHELD", "VALID_RETENTION_OUTCOMES", "WithholdingSpec", "nothing_was_left",
           "retention_trace_section", "withheld_this_turn", "withhold_rejected_claims",
           "withhold_what_another_pass_refused"]

#: ``ctx.metadata``: ``{"outcome": <one of VALID_RETENTION_OUTCOMES>, "withheld": <count, None when
#: the check did not run>}``, and ``"nothing_left": True`` when no answer of the voice's was left
#: (:func:`nothing_was_left`).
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
      was asked and did not answer is not covered by it;
    * ``trust_the_contact``: with no critique to go by, a value the contact GAVE stays where no read has another one of its kind: the
      amount they said they paid, the day they asked for. Nobody checked it, and "I was told it is $ 10" gives a price. Their own
      telephone stays without this. Only ``True`` turns it on;
    * ``trust_context_links``: a link that only your own context has (``mk.EGO_CONTEXT``) stays while the judge refused no
      address. Those lines may repeat what the contact wrote, and nothing here can tell. Only ``True`` turns it on;
    * ``says_nothing``: does a text say nothing of its own ("Good morning!", "Anything else?")? It is
      asked of what is left: :func:`~cogno_soma.reply.cuts.only_courtesy` with your words. Left out, only a
      reply with nothing in it says nothing;
    * ``nothing_left``: your sentence for a question that was not answered, which is then the whole reply,
      with a read or without. Left out, it is the note of the two that applies;
    * ``not_done``: your sentence for an action that did not happen. It is only read when a rule of yours had cut
      a claim out of the reply and nothing else of the voice's is left (:func:`withhold_what_another_pass_refused`).

    Neither note may be blank, or a withheld reply would end the turn in silence."""

    reader: ValueReader
    executions: Executions
    note_after_reads: str
    note_without_reads: str
    max_chars: int
    ship_unchecked: bool = False
    trust_unjudged: bool = False
    trust_the_contact: bool = False
    trust_context_links: bool = False
    says_nothing: "Optional[Callable[[str], bool]]" = None
    nothing_left: str = ""
    not_done: str = ""

    def __post_init__(self) -> None:
        positive_int("max_chars", self.max_chars)
        for name in ("note_after_reads", "note_without_reads", "nothing_left", "not_done"):
            text = getattr(self, name)
            left_out = name in ("nothing_left", "not_done") and text == ""
            if not isinstance(text, str) or not text.strip() and not left_out:
                raise ValueError(f"{name} must be a sentence")

    def note(self, evidence: str) -> str:
        return self.note_after_reads if evidence.strip() else self.note_without_reads

    def links_of_the_context(self, meta: "Mapping[str, Any]", critiques: "Sequence[Optional[str]]") -> "set[str]":
        """The links of your context that hold one here. None when nobody can say what was refused, or when it was an address."""
        if self.trust_context_links is not True or any(one is None or _addresses(one) for one in critiques):
            return set()
        return {address for address in _addresses(str(meta.get(mk.EGO_CONTEXT) or "")) if _is_link(address)}

    def leaves_nothing(self, text: str) -> bool:
        """Does ``text``, what is left of the voice's words, answer nobody?"""
        return not text.strip() or self.says_nothing is not None and self.says_nothing(text) is True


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
                parts: "dict[str, list[Decimal]]" = {}
                for unit, number in self._read:
                    parts.setdefault(unit, []).append(number)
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


def _parts_said(at: int, amounts: "Sequence[Sequence[tuple[str, Decimal, bool]]]") -> "list[int]":
    """The passages with the parts of the total that the passage ``at`` says and no read holds: the amounts of its unit right before it
    or right after it, the side that has two of them first. One is a part too: "3x de R$ 40. O total é R$ 120."."""
    units = {unit for unit, _, held in amounts[at] if not held}
    beside: "list[int]" = []
    for step in (-1, 1):
        run, one = [], at + step
        while 0 <= one < len(amounts) and any(unit in units for unit, *_ in amounts[one]):
            run.append(one)
            one += step
        if sum(unit in units for one in run for unit, *_ in amounts[one]) > 1:
            return run
        beside = beside or run
    return beside


def _read_evidence(ctx: Any, executions: Executions) -> str:
    """The text of every SUCCESSFUL READ of the turn. A write, and a call that failed, confirm no
    value."""
    results = (str(getattr(call, "result", "") or "") for call in executions(ctx)
               if getattr(call, "ok", None) is True
               and getattr(call, "side_effect", False) is not True
               and getattr(call, "tool_mutating", None) is not True)
    return "\n".join(dict.fromkeys(r for r in results if r))         # the same read twice is one read


def _given_back(ctx: Any, executions: Executions) -> "set[str]":
    """The addresses that a call of the turn that worked answered with, and that were not in what it was given: the link of the room
    that a write has just made. An address the write was given is nobody's word but the one who gave it."""
    return set().union(*(_addresses(str(getattr(call, "result", "") or "")) - _addresses(_args_text(getattr(call, "arguments", None)))
                         for call in executions(ctx) if getattr(call, "ok", None) is True))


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


def _was_read(row: "Mapping[str, Any]") -> bool:
    """Is this row of ``mk.JUDGE_ATTEMPTS`` a verdict the judge GAVE, with a reason that could be read? What
    stands for the reason of any other one is no word of the judge's."""
    repairs = row.get(LEDGER_REPAIRS)
    return row.get(LEDGER_VERDICT_READ, VERDICT_BOOLEAN) == VERDICT_BOOLEAN and not any(
        str(mark).endswith(":critique") for mark in (repairs if isinstance(repairs, list) else ()))


def _critique(meta: "Mapping[str, Any]") -> "Optional[str]":
    """The reason of a rejection the judge GAVE. ``None`` when there is none to go by: no verdict,
    one that could not be read or asked for (the last row of ``mk.JUDGE_ATTEMPTS`` says so), or a
    rejection with no reason."""
    if not judge_exhausted(meta):
        return None
    ledger = meta.get(mk.JUDGE_ATTEMPTS)
    last = ledger[-1] if isinstance(ledger, list) and ledger else None
    if isinstance(last, Mapping) and not _was_read(last):
        return None
    rejection = meta.get(mk.VOICE_CORRECTION)
    reason = rejection.get("reason") if isinstance(rejection, Mapping) else None
    return reason if isinstance(reason, str) and reason.strip() else None


def _given(said: str) -> str:
    """What a text of the contact states, without what it asks."""
    return "\n".join(passage for passage, _ in passages(said) if not asks(passage))


def _written(text: str, counted: "Optional[set[tuple[int, str]]]" = None) -> str:
    """``text`` as the values in it are compared."""
    return in_digits(without_numbering(text), counted)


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
        if twelve and (key[0] == "time" or key[-1] == "h") and (number == 0 or 12 < number < 24):
            out.add(abs(number - 12))
    return out


def _hour_or(key: ValueKey) -> str:
    """The kind of a value, for one text to speak against another. "14h" is an hour as "14:00" is."""
    return "time" if key[0] == "unit" and key[2] == "h" else f"unit:{key[2]}" if key[0] == "unit" else str(key[0])


# A sentence that says what something costs, and not what somebody paid.
_A_PRICE = re.compile(r"\b(?:cust\w+|cuesta\w*|cost\w*|precos?|precios?|pric\w+|valor(?:es)?|taxas?|tarifas?|fees?|sai por|sale por|fica por)\b")
# Where a reply speaks of a payment, and what money is sent to: a random key, an IBAN, or five digits or more
# with the marks of a telephone, a document or an account, in ONE sentence of one line: neither the hour in the line below nor
# the "7" that starts the next sentence is a piece of it. Letters and digits are what is compared.
_A_PAYMENT = re.compile(
    r"\b(?:pix|chaves?|claves?|iban|cbu|cvu|alias|swift|pague\w*|pagar|pagamentos?|pagos?|pay|payments?|bank\w*|bancari[oa]s?|account|agencia|conta|cuenta|transf\w+|"
    r"deposit\w*|wire|favorecido|beneficiari[oa]|beneficiary)\b")
_A_KEY = re.compile(
    r"(?<![\w-])(?<![$€])(?<![$€]\s)(?:[0-9a-f]{8}(?:-?[0-9a-f]{4}){3}-?[0-9a-f]{12}|[a-z]{2}\d{2}(?:[^\S\n]?[a-z\d]{4}){3,7}(?:[^\S\n]?[a-z\d]{1,3})?|"
    r"\+?\(?\d(?:(?:[()/-]|\.(?!\s)|[^\S\n]){0,2}\d){4,24})(?![\w-])", re.IGNORECASE)

# …and an order to send money, with the rest of its sentence, where a key may be: "Envie o valor para 11 9…", "You can send the fee
# to ana@…", "Paga la clase a …". "Vou mandar o valor para …" and "I will send it to …" tell nobody to. Without accents.
_SEND = (r"(?:\b(?:envi[ae]|mand[ae]|remeta|passe|faca|efetue|realize|acerte|haga|haz|gir[ae]|pase)|"
         r"(?:(?:^|[.!?:;,\n)][^\S\n]{0,3})|\b(?:pode[sm]?|puede[sn]?|e so|es solo|solo|basta|deve|debe[sn]?|precisa|favor|favor de|and|"
         r"please|just|you (?:can|may|must|should|need to|have to))\s)(?:enviar|mandar|passar|fazer|efetuar|realizar|acertar|hacer|girar|"
         r"send|make|transfer))\s")
_THE_MONEY = (r"(?:\b(?:valor|dinheiro|quantia|sinal|parcela|mensalidade|taxa|reais|money|amount|fee|dollars|dinero|monto|importe|cuota|"
              r"sena|pesos|dolares|euros)\b|[$€£])")
_SENDS_MONEY = re.compile(
    rf"(?:{_SEND}[^.!?,;\n]{{0,20}}?{_THE_MONEY}|\b(?:paga|quite|quitar|abon(?:e|a|ar))\s)((?:[^.!?,;\n]|[.,](?=\w)){{0,100}})")

# A telephone as one is written, and no date and no amount: eight digits or more, the last four or more together.
_A_TELEPHONE = re.compile(r"\+?(?=(?:\D{0,2}\d){8,15}$)[\d() -]*\d{3,5}[ -]?\d{4}")
# The code of a country, before a telephone: "+55 (".
_A_COUNTRY = re.compile(r"\+\d{1,3}\D{0,2}")
# "$ 60-80": two prices, and no date.
_PRICES_JOINED = re.compile(r"((?:r\$|us\$|[$€])\s?)(\d[\d.,]*)-(\d[\d.,]*)(?![\d/:-])", re.IGNORECASE)
# Digits that are the pieces of one thing ("2031-000123", "23-09"), and an amount, which is not one.
_JOINED = re.compile(r"(?<![\d.,])\d+(?:[./,:-]\d+)+")
_AN_AMOUNT = re.compile(r"\d+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?")
# A day of the month on its own: "dia 23", "day 23", "the 23rd". The 3 of "15 days\n3 months" is none.
_A_DAY = re.compile(r"(?<!\d[^\S\n])\b(?:dias?|d[ií]as?|days?)[^\S\n]+(\d{1,2})(?![\d%/:-]|[.,]\d)|"
                    r"(?<![\d.,/])(\d{1,2})(?:st|nd|rd|th)\b", re.IGNORECASE)
# ...as a field says it, and an hour: ``"day": 23``, ``due_day=23``, ``"hour": 9``. ``"days": 23`` is a length of time.
_A_DAY_FIELD, _AN_HOUR_FIELD = (re.compile(rf"(?:{name})[\"']?\s*[:=]\s*[\"']?(\d{{1,2}})(?![\d%/:-]|[.,]\d)", re.IGNORECASE)
                                for name in ("dia|d[ií]a|day", "hora|hour"))
# ...and in a row: each one of "dias 5, 6 e 7" and of ``"days": [5, 6, 7]``, and the 5 of "de 5 a 10/5".
_COUNTS_NOTHING = r"(?![\d%/:]|[.,]\d|[^\S\n]+(?:[^\W\d_]{3,}s|people)\b)"                   # "das 9 às 18h", and not "9 turmas"
_NTH = rf"(?:0?[1-9]|[12]\d|3[01]){_COUNTS_NOTHING}"
_AND_ON = r"(?:[^\S\n]*(?:,|[-–])[^\S\n]*|[^\S\n]+(?:e|y|and|ao?|al|to|às|as|at[eé]|hasta)[^\S\n]+)"
_DAYS_IN_A_ROW = re.compile(
    rf"\b(?:dias|d[ií]as|days)(?:[^\S\n]+{_NTH}(?:{_AND_ON}{_NTH}){{1,12}}|[\"']?\s*[:=]\s*\[[\d\s,\"']{{1,200}}\])|"
    rf"\b(?:de|do|del|desde|from|between|entre|the)[^\S\n]+{_NTH}(?={_AND_ON}\d{{1,2}}/\d{{1,2}}(?![\d/]))", re.IGNORECASE)
# An hour with nothing written on it: the 9 of "das 9 às 18h" and of "a turma das 9", both of "from 9 to 5". "Até 18-10" is a day.
_AN_HOUR = rf"(?:[01]?\d|2[0-4]){_COUNTS_NOTHING}(?!-\d{{1,2}}(?!\d|[^\S\n]?h|:))"
_HOURS_ALONE = re.compile(
    rf"\b(?:d?as|de|desde|entre|at[eé]|from|between|until|till|after|before|by|hasta)[^\S\n]+{_AN_HOUR}(?:{_AND_ON}{_AN_HOUR}){{0,3}}", re.IGNORECASE)
# "08-03", which no grammar reads: a day and its month, and not "2-3 alunos", "8-10h" or "$ 8-10".
_A_DAY_AND_MONTH = re.compile(rf"(?<![\d.,:/$€-])(?<![$€]\s)(\d{{1,2}})-(0?[1-9]|1[0-2])(?!-|[^\S\n]?h){_COUNTS_NOTHING}")
_DIGITS = re.compile(r"\d+")


def _of_a_name(field: str) -> "list[str]":
    """The words of a field, unless one of them is no part of a name: "a cor rosa" is a colour."""
    folded = plain(field)
    return [] if NOT_A_NAME.difference(_BETWEEN_NAMES).intersection(folded.split()) else _A_WORD.findall(folded)


def _payment_key(written: str) -> str:
    return re.sub(r"[^a-z\d]", "", written.lower())


def _is_one_thing(written: str, reader: ValueReader) -> bool:
    """Is a match of :data:`_A_KEY` ONE thing, a telephone, a document or a key? An amount, a date and a row of
    numbers ("120 280 390") are not."""
    if len(_payment_key(written)) < 8 or reader.values(written):
        return False
    if written.isdigit():
        return len(written) >= 10
    return _AN_AMOUNT.fullmatch(written) is None and (
        _A_TELEPHONE.fullmatch(written) is not None or not re.sub(r"\s", "", written).isdigit())


def _pays(reply: str, reader: ValueReader) -> bool:
    """Does any sentence of ``reply`` speak of a payment, or tell somebody to send money to a key? "Use 11 97000-1111. É a nossa chave
    Pix." does."""
    said = plain(reply)
    return _A_PAYMENT.search(said) is not None or any(
        "@" in order[1] or any(_is_one_thing(one, reader) for one in _A_KEY.findall(order[1])) for order in _SENDS_MONEY.finditer(said))


def _whole_things(text: str, reader: ValueReader) -> "set[str]":
    """The telephones, documents and keys of ``text``, as :func:`_payment_key` writes them."""
    return {_payment_key(written) for written in _A_KEY.findall(text) if _is_one_thing(written, reader)}


def _is_one_of(key: str, others: "Collection[str]") -> bool:
    """A telephone may be written with its country code or without."""
    return key in others or key.isdigit() and len(key) >= 8 and any(
        one.isdigit() and len(one) >= 8 and (key.endswith(one) or one.endswith(key)) for one in others)


def _beside_a_known_one(written: str, known: "Iterable[str]") -> "Optional[str]":
    """What a match of :data:`_A_KEY` has beside the number of ``known`` it ends with: ``""`` for the number itself, with the code of its country
    or without, and ``"20 ("`` for the "20 (11 97000-1111" of a day that is written before it. ``None`` when it ends with none."""
    key = _payment_key(written)
    if any(one.endswith(key) for one in known):
        return ""
    one = max((one for one in known if key.endswith(one)), key=len, default="")
    if not one:
        return None
    before = written[:[at for at, char in enumerate(written) if char.isalnum()][-len(one)]]
    return "" if _A_COUNTRY.fullmatch(before) else before.rstrip("0123456789")     # digits written together are one number


def _joined(text: str, reader: ValueReader) -> "set[str]":
    """The digits of ``text`` that are the pieces of one thing, and that ``reader`` reads nothing in."""
    return {one for one in _JOINED.findall(text) if _AN_AMOUNT.fullmatch(one) is None and not reader.values(one)}


def _days_said(text: str) -> "set[int]":
    return {int(day or nth) for day, nth in _A_DAY.findall(text)}.union(
        map(int, _A_DAY_FIELD.findall(text)), *(map(int, _DIGITS.findall(row[0])) for row in _DAYS_IN_A_ROW.finditer(text)))


def _with_no_pieces(text: str, reader: ValueReader) -> str:
    """``text`` without what is one thing written with digits: no piece of a telephone, of a document or of "the 23rd" is an
    amount. A date and an hour stay, for ``reader`` takes them whole."""
    text = _A_KEY.sub(lambda one: " " if _is_one_thing(one[0], reader) else one[0], _PRICES_JOINED.sub(r"\1\2 \1\3", text))
    return _JOINED.sub(lambda one: one[0] if _AN_AMOUNT.fullmatch(one[0]) or reader.values(one[0]) else " ", _A_DAY.sub(" ", text))


def _amounts_of(text: str, reader: ValueReader) -> "tuple[set[Decimal], set[Decimal], set[Decimal]]":
    """``(what it counts with a unit, its amounts and percentages, the numbers that say nothing of themselves)``. The last ones
    are amounts too. The pieces of a date and of an hour are none of the three."""
    stated, alone = reader.values(text), _JOINED.sub(lambda one: one[0] if _AN_AMOUNT.fullmatch(one[0]) else " ", text)
    every_spelling = {*reader.grammar.declared_values(text, limit=len(text) + 1), *(literal for literal, _ in reader.times(text))}
    for literal in sorted(every_spelling, key=len, reverse=True):
        alone = alone.replace(literal, " ")
    said = _numbers(reader.bare_numbers(alone), twelve=False)
    return (_numbers((key for _, key in stated if key[0] == "unit"), twelve=False),
            _numbers((key for _, key in stated if key[0] in ("money", "pct")), twelve=False) | said, said)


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


class _OneThing:
    """What a text writes with digits and is ONE thing: the telephones, the documents and the keys, the digits written together that
    say nothing by pieces ("2031-000123"), and the days of the month."""

    def __init__(self, written: str, keys: "Iterable[ValueKey]", reader: ValueReader) -> None:
        self._reader, self._long, self._joined = reader, _whole_things(written, reader), _joined(written, reader)
        self._month_days = _days_said(written) | {int(str(key[1])) for key in keys if key[0] == "date"}

    def any_in(self, written: str) -> bool:
        """Does ``written`` have one of them, spaced as it may be? The day of "08-03" is one, and no number that was read holds it."""
        return (any(_is_one_of(_payment_key(one), self._long) for one in _A_KEY.findall(written))
                or not self._joined.isdisjoint(_joined(written, self._reader))
                or not self._month_days.isdisjoint(_days_said(written).union(int(day) for day, _ in _A_DAY_AND_MONTH.findall(written))))


class _Known(_Read):
    """What the turn has to say a value is true: the reads and what the application declared. ``also``: more texts that hold a value,
    and that the application did not declare. ``theirs``: what the contact gave, with no critique to go by. Their telephone is in it,
    and, ``trusted``, every value that no read speaks against.

    No piece of a date, of an hour, of a telephone, of a document or of a random key holds a number here. A day or an hour holds the
    number that its sentence has as one (:meth:`without_what_it_holds`). A number in WORDS says what it counts, and holds that count
    and no other (:meth:`counts`): "três encontros por semana" is no room 3, no 3 places left and no $ 3."""

    def __init__(self, texts: "Sequence[tuple[str, bool]]", reader: ValueReader, *, also: "Sequence[tuple[str, bool]]" = (),
                 theirs: "Sequence[str]" = (), trusted: bool = False, evidence: str = "") -> None:
        super().__init__([*texts, *also], reader, twelve=False)
        self._declares_a_price = any(key[0] == "money" for source in self._sources[1:len(texts)] for key in source.keys)
        self._holds_keys({_payment_key(key) for text, _ in self._written for key in _A_KEY.findall(text)})
        self.counted: "set[tuple[int, str]]" = set()
        figures = [(_written(text, self.counted), machine) for text, machine in (*texts, *also)]
        whole = [(_with_no_pieces(_DAYS_IN_A_ROW.sub(" ", A_TIME_FIELD.sub(" ", text)), reader), machine) for text, machine in figures]
        self._sources = [reader.source_from_text("text", text, machine=False) for text, _ in self._written] + [
            reader.source_from_text("text", text, machine=machine) for text, machine in whole]
        numbers = [counted | amounts for counted, amounts, _ in (_amounts_of(text, reader) for text, _ in whole)]
        self._declared = set().union(*numbers[1:len(texts)])             # neither what was read nor ``also``
        dates = [key for key in self.keys if key[0] == "date"]
        self.numbers = self._declared.union(*(some for some, (_, machine) in zip(numbers, whole) if machine),
                                            {Decimal(int(str(key[3]))) for key in dates if key[3] is not None})        # "em 2031"
        hours = {int(str(key[1])) for key in self.keys if key[0] == "time" and not key[2]}.union(
            *(map(int, _AN_HOUR_FIELD.findall(text)) for text, _ in self._written))
        self.hours = hours | {hour % 12 for hour in hours}
        self.dates = {(int(str(key[1])), int(str(key[2]))) for key in dates}
        self.month_days = {day for day, _ in self.dates}.union(*(_days_said(text) for text, _ in self._written))
        self.joined = set().union(*(_joined(text, reader) for text, _ in self._written))
        self._their_telephones: "set[str]" = set()
        self.mail_given: "set[str]" = set()
        self._gave: "Optional[_Known]" = None
        if not theirs:
            return
        said = _Known([(text, True) for text in theirs], reader)
        self._their_telephones = {_payment_key(key) for text, _ in said._written for key in _A_KEY.findall(text) if _A_TELEPHONE.fullmatch(key)}
        if trusted:
            found = _Read([(evidence, True)], reader)
            self._gave, self._read_kinds = said, {_hour_or(key) for key in found.keys}
            stands = [key for key in said.keys if _hour_or(key) not in self._read_kinds]
            against = [key for key in said.keys if _hour_or(key) in self._read_kinds]
            self.numbers |= (said.numbers - _numbers(against)) | _day_and_hour(stands)
            self.counted |= said.counted
            self.days |= {day for day in said.days if day[0] not in {kind for kind, _ in found.days}}
            self.mail_given = {address for address in said.addresses if not _is_link(address)}

    def _holds_keys(self, keys: "set[str]") -> None:
        self.payment_keys = keys
        self._telephones: "dict[str, list[str]]" = {}
        for key in keys:
            if len(key) >= 10 and key.isdigit():
                self._telephones.setdefault(key[-10:], []).append(key)

    def beside_a_key(self, written: str, at_least: int = 0) -> "Optional[str]":
        """``written`` without the key or the telephone it is (:func:`_beside_a_known_one`), or ``None`` when no source has it."""
        key = _payment_key(written)
        if len(key) < at_least:
            return None
        return "" if key in self.payment_keys else _beside_a_known_one(written, self._telephones.get(key[-10:], ()))

    def beside_one_shown(self, written: str) -> "Optional[str]":
        """...without the number that the judge that approved the text saw whole. It may still be no key money is sent to."""
        return None

    def without_what_it_holds(self, written: str) -> str:
        """``written`` without what is one thing in it and is held whole: its pieces are no values."""
        written = _JOINED.sub(lambda one: " " if one[0] in self.joined else one[0], written)
        written = _A_DAY_AND_MONTH.sub(lambda one: " " if (int(one[1]), int(one[2])) in self.dates else one[0], written)
        for row, held in ((_DAYS_IN_A_ROW, self.month_days), (_HOURS_ALONE, self.hours)):
            written = row.sub(lambda some: _DIGITS.sub(lambda one: " " if int(one[0]) in held else one[0], some[0]), written)
        return _A_DAY.sub(lambda day: " " if int(day[1] or day[2]) in self.month_days else day[0], written)

    def counts(self, literal: str, written: str) -> bool:
        """Does a number in words count what this number of ``written`` counts, each time ``written`` has it?"""
        there = [(int(one[0]), what_it_counts(written, one.end())) for one in _DIGITS.finditer(written) if one[0] == literal]
        return bool(there) and self.counted.issuperset(there)

    def beside_their_telephone(self, written: str) -> "Optional[str]":
        """...without the contact's own, as they gave it. Whatever a read has, it is no amount that speaks against it."""
        key = _payment_key(written)
        if _A_TELEPHONE.fullmatch(written) is None or key not in self._their_telephones and len(key) < 10:
            return None
        return _beside_a_known_one(written, [one for one in self._their_telephones if len(one) >= 10 or one == key])

    def holds(self, literal: str, key: ValueKey) -> bool:
        return super().holds(literal, key) or (
            self._gave is not None and _hour_or(key) not in self._read_kinds and self._gave.holds(literal, key))

    def denies_the_price(self, key: ValueKey) -> bool:
        """Does the application declare prices, and not this one? The contact gave it, and no more."""
        return key[0] == "money" and self._declares_a_price and not super().holds("", key)

    def says(self, literal: str, key: ValueKey, *, bare: bool,
             meant: "Callable[[int], tuple[int, ...]]" = hours_meant("")) -> bool:
        """``bare``: the value is a number that does not say of what ("7 vagas"), and an amount or a count of
        anything will do. A price is held by an amount, and never by a count. An hour is held by
        one its sentence may mean (:func:`~cogno_soma.reply._in_digits.hours_meant`)."""
        if bare and (_numbers([key]) & self.numbers or key[0] == "money"):       # "dez reais" in words is no 10 places
            return bool(_numbers([key]) & self.numbers)
        clock = key if key[0] == "time" else next((
            twin for twin in (self._reader.hour_twins(key) if key[0] == "unit" else ()) if twin[0] == "time"), None)
        if clock is None:
            return self.holds(literal, key)
        hours = meant(int(clock[1]))
        if key[0] != "time" and int(clock[1]) in hours:                  # "2h" is the hour of a clock
            return self.holds(literal, key)
        return any(self.holds(literal, ("time", hour, clock[2])) for hour in hours)


class _KnownToTheTurn(_Known):
    """What may hold a value refused in ANOTHER text.

    ``shown_too`` is what the judge that approved this text had in front of it, and ``""`` when none did. It holds a value and it is
    no read: a total does not add it up. What the contact wrote (``said``) is no source of a key money is sent to."""

    def __init__(self, texts: "Sequence[tuple[str, bool]]", reader: ValueReader, *, shown_too: str, said: str) -> None:
        super().__init__(texts, reader, also=[(shown_too, True)])
        theirs = {_payment_key(key) for key in _A_KEY.findall(_written(said))}
        read, shown = ({_payment_key(key) for text, _ in part for key in _A_KEY.findall(text)}
                       for part in (self._written[:-1], self._written[-1:]))
        self._holds_keys(read | {key for key in shown if not _is_one_of(key, theirs)})
        self._shown = shown

    def beside_one_shown(self, written: str) -> "Optional[str]":
        key = _payment_key(written)
        if len(key) < 8 or key in self._shown or not key.isdigit():
            return "" if len(key) >= 8 and key in self._shown else None
        return _beside_a_known_one(written, [one for one in self._shown if len(one) >= 8 and one.isdigit()])

    def says(self, literal: str, key: ValueKey, *, bare: bool,
             meant: "Callable[[int], tuple[int, ...]]" = hours_meant("")) -> bool:
        """A number written with no unit says none, "It costs 45." too, so any number the application declared holds it."""
        return literal.isdigit() and bool(_numbers([key]) & self._declared) or super().says(literal, key, bare=bare, meant=meant)


class _Cited(_Read):
    """What the critique cites. With no critique, everything."""

    def __init__(self, critique: "Optional[str]", reader: ValueReader) -> None:
        super().__init__([(critique or "", True)], reader)
        self.everything = critique is None
        # On a clock of twelve "19h" is a 7, and July is the month 7. Where the critique writes no 7, the first speaks of an hour alone,
        # and the second of a date alone. "7 p.m." does write one. And no hour, price or length of time speaks of a date: "10h" is no "10/9".
        digits = {Decimal(one) for one in _DIGITS.findall(critique or "")}
        no_dates = no_other_unit = self._written[0][0]
        for literal, key in reader.values(no_dates):
            if key[0] == "date":
                no_dates = no_dates.replace(literal, " ")
            else:
                no_other_unit = no_other_unit.replace(literal, " ")
        told, hours = self.numbers & digits, [key for key in self.keys if _hour_or(key) == "time"]
        self._for_an_hour = told | _numbers(key for key in self.keys if key[0] != "date")
        self._for_the_rest = told | _numbers([*self.keys, *reader.bare_numbers(no_dates)], twelve=False) | _numbers(
            hour for hour in hours if not _numbers([hour], twelve=False) & digits)
        self._for_a_date = self._for_the_rest & _numbers(reader.bare_numbers(no_other_unit))
        self._whole = _OneThing(self._written[0][0], self.keys, reader)
        said = _prose(critique or "")
        self.hosts = {_host(address) for address in self.addresses}
        self.named = _capitals(said)
        # "Av." is no name, and "Max" is one: a word with no dot after it is not short for another.
        whole = {plain(word) for word in _A_WORD.findall(_ABBREVIATED.sub(" ", said))}
        self.words = {word for word in map(plain, _A_WORD.findall(said)) if word in whole or word not in ABBREVIATIONS}

    def says(self, literal: str, key: ValueKey, *, an_hour: bool = False) -> bool:
        """Does the critique cite this value, or its number whatever the unit? ``an_hour``: a number that stands where an hour does."""
        numbers = (self._for_an_hour if an_hour or _hour_or(key) == "time" else
                   self._for_a_date if key[0] == "date" else self._for_the_rest)
        return (self.everything or self.holds(literal, key)          # a value with no number too
                or bool(_numbers([key]) & numbers))

    def names_whole(self, written: str) -> bool:
        """Does ``written`` have, whole, something that is one thing and that the critique names?"""
        return self._whole.any_in(written)

    def an_address(self, address: str) -> bool:
        return self.everything or _host(address) in self.hosts


class _CitedElsewhere:
    """What the critique of ANOTHER text cites, or a text that no judge could be heard on. That judge did not have this text in
    front of it, so a number is only what the critique says it is: its "8/7" speaks of no "8 places", its "15h" of no "$ 15", and
    its telephone of no amount. A number with no unit may be an amount or a percentage, and an hour too when no judge ``approved``
    this text. Names and weekdays say nothing here: they are no value the grammar compares."""

    everything = False
    days: "frozenset[tuple[str, int]]" = frozenset()

    def __init__(self, critiques: "Sequence[str]", reader: ValueReader, *, approved: bool) -> None:
        written = "\n".join(map(_written, critiques))
        self._reader, self._approved = reader, approved
        self._stated = reader.source_from_text("text", _PRICES_JOINED.sub(r"\1\2 \1\3", written), machine=False)
        self._addresses = _addresses("\n".join(critiques))
        self._whole = _OneThing(written, self._stated.keys, reader)
        _, self._amounts, self._alone = _amounts_of(_with_no_pieces(written, reader), reader)

    def says(self, literal: str, key: ValueKey, *, an_hour: bool = False) -> bool:
        if self._reader.holds(self._stated, literal, key):
            return True
        if key[0] in ("money", "pct"):
            number = _numbers([key], twelve=False)
            return not (self._approved and literal.isdigit()) and bool(
                number & (self._amounts if key[0] == "money" else self._alone))
        hour = next((one[1] for one in (key, *self._reader.hour_twins(key)) if one[0] == "time"), None)
        return hour is not None and not self._approved and bool({Decimal(int(str(hour))), Decimal(int(str(hour)) % 12)} & self._alone)

    def names_whole(self, written: str) -> bool:
        """Does ``written`` have, whole, something that is one thing and that the critique names?"""
        return self._whole.any_in(written)

    def an_address(self, address: str) -> bool:
        return address in self._addresses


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


def _weigh(reply: str, texts: "list[str]", *, cited: "_Cited | _CitedElsewhere", known: _Known,
           names: "Callable[[str], bool]", evidence: str, reader: ValueReader,
           only_if_named: bool = False) -> "tuple[int, list[bool]]":
    """``(how many of texts state something contested, which of them go)``: the passages of ``reply``, and the ones that would
    say something else without those. ``only_if_named``: nothing goes unless the critique itself names something that goes.
    The links and the payment keys no source has are contested whatever it names, but not on their own."""
    listed = [[(key, known.says("", key, bare=False)) for key in reader.grammar.value_keys(_written(text))] for text in texts]
    pays = _pays(reply, reader)
    totals = _Totals(listed, reader.grammar.value_keys(_written(evidence)), known.times(), reader)

    def contested(at: int, named: bool = False) -> bool:
        passage, paid = texts[at], pays and not named
        # A long number that is known whole is no amount, and neither are its pieces.
        written = _written(passage)
        costs = _A_PRICE.search(plain(passage)) is not None
        amounts = " ".join(literal for literal, key in reader.values(written) if key[0] == "money")

        def unknown(key: "re.Match[str]") -> str:
            beside = known.beside_a_key(key[0], 8)
            if beside is None and not paid:
                beside = known.beside_one_shown(key[0])
            if beside is None and not (pays or costs or key[0] in amounts):
                beside = known.beside_their_telephone(key[0])
            return key[0] if beside is None else f"{beside} "

        written = known.without_what_it_holds(_A_KEY.sub(unknown, written))
        if cited.names_whole(written):
            return True
        meant = hours_meant(passage)
        stated, prices = reader.values(written), announced_prices(written)
        priced = cited.everything and costs
        with_a_unit, rest = {key for _, key in stated}, written
        hours_alone = {number for some in _HOURS_ALONE.findall(written) for number in _DIGITS.findall(some)}
        for literal, key in sorted(stated, key=lambda value: len(value[0]), reverse=True):
            if key[0] in ("date", "time", "unit"):
                rest = rest.replace(literal, " ")                  # its digits are no values of their own
        if paid:
            rest = _A_KEY.sub(lambda key: key[0] if (beside := known.beside_a_key(key[0])) is None else f"{beside} ", rest)
        for literal, key in [*stated, *reader.machine_values(rest)]:
            bare = key not in with_a_unit and literal not in prices
            if (cited.says(literal, key, an_hour=literal in hours_alone)
                    and (not (known.says(literal, key, bare=bare, meant=meant) or bare and known.counts(literal, rest))
                         or priced and known.denies_the_price(key))
                    and (bare or not totals.derives(key, passage))):
                return True
        for literal, key in stated:
            rest = rest.replace(literal, " ")
        if paid and _A_KEY.search(rest):                      # one nobody read
            return True
        return (any(cited.everything or day in cited.days
                    for day in day_names(written, certain=cited.everything) - known.days)
                or any(not named and _is_link(address) or paid
                       or cited.an_address(address) and address not in known.mail_given
                       for address in _addresses(passage) - known.addresses)
                or names(passage))

    if only_if_named and not any(contested(at, named=True) for at in range(len(texts))):
        return 0, [False] * len(texts)
    rejected = [contested(at) for at in range(len(texts))]
    amounts = [[(*quantity, held) for key, held in values if (quantity := _quantity(key, reader)) is not None] for values in listed]
    unread = [[(unit, number) for unit, number, held in values if not held] for values in amounts]
    sums = {at: _parts_said(at, amounts) for at, text in enumerate(texts) if unread[at] and _A_TOTAL.search(plain(text))}
    while True:
        gone = with_what_goes(texts, rejected)
        # A total that goes leaves no sum of some of its parts behind, to be read as the total. One with a part that goes says what it was.
        taken = [total for at in sums if gone[at] for total in unread[at]]
        left_over = [not out and (any(unit == of and part < total for unit, part in unread[at] for of, total in taken)
                                  or any(gone[part] for part in sums.get(at, ()))) for at, out in enumerate(gone)]
        if not any(left_over):
            return sum(rejected), list(gone)
        rejected = [no or partial for no, partial in zip(rejected, left_over)]


def _screen(reply: str, critique: "Optional[str]", evidence: str,
            declared: "list[tuple[str, bool]]", theirs: "list[str]", known_names: "Iterable[str]",
            reader: ValueReader, links: "set[str]", trusted: bool) -> "tuple[str, int]":
    """``(what is left of the reply, how many passages the check withheld)``. With no critique,
    every value is contested."""
    cited = _Cited(critique, reader)
    known = _Known([(evidence, True), *declared], reader, also=[(name, False) for name in known_names], theirs=theirs, trusted=trusted,
                   evidence=evidence)
    known.addresses |= links
    names = _names(cited, known, reply, [critique or "", evidence, *(text for text, _ in declared)])
    parts = passages(reply)                    # what stays keeps the white space after it
    withheld, gone = _weigh(reply, [passage for passage, _ in parts], cited=cited, known=known, names=names,
                            evidence=evidence, reader=reader)
    kept = "".join(passage + space for (passage, space), out in zip(parts, gone) if not out)
    return kept.strip(), withheld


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
    the assistant answered. They are read only when there is no critique, for their telephone, and for every value they gave with
    ``spec.trust_the_contact``. ``known_names`` are names no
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
        theirs = [scan.take(_given(line), reader.limits.source)[0] for line in (contact, *session)] if critique is None else []
        kept, withheld = _screen(reply, critique, evidence, declared, theirs, known_names, reader,
                                 spec.links_of_the_context(meta, [critique]) | _given_back(ctx, spec.executions),
                                 spec.trust_the_contact is True)
        nothing = withheld > 0 and spec.leaves_nothing(kept)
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
    if nothing:
        result.response = spec.nothing_left or spec.note(evidence)
    elif evidence.strip():
        result.response = f"{kept}\n\n{spec.note_after_reads}"
    else:
        result.response = kept
    meta[EXHAUSTION_RETENTION_KEY] = {"outcome": outcome, "withheld": withheld}
    if nothing and (spec.nothing_left or spec.says_nothing is not None):
        meta[EXHAUSTION_RETENTION_KEY]["nothing_left"] = True
    count_net(record_net, ctx, outcome)
    logger.warning("rejected_claim_withheld withheld=%d judged=%s", withheld, critique is not None)
    return True


# ── the same rule over the turn ──────────────────────────────────────────────

def _attempts(one: Any) -> "list[Mapping[str, Any]]":
    """What the judge said of each attempt of the pass ``one``, in order."""
    meta = getattr(one, "metadata", None)
    ledger = meta.get(mk.JUDGE_ATTEMPTS) if isinstance(meta, Mapping) else None
    return [row for row in ledger if isinstance(row, Mapping)] if isinstance(ledger, list) else []


def _reason(row: "Mapping[str, Any]", one: Any) -> "Optional[str]":
    """Why the judge refused this attempt of the pass ``one``, whole: a row keeps only the beginning, and the correction it
    became has the rest. ``None`` when the verdict could not be read, or says nothing."""
    said = row.get("critique")
    if not _was_read(row) or not isinstance(said, str) or not said.strip():
        return None
    said = said.strip()
    for key in (mk.VOICE_CORRECTION, mk.EGO_CORRECTION):
        correction = one.metadata.get(key)
        whole = correction.get("reason") if isinstance(correction, Mapping) else None
        if isinstance(whole, str) and whole.strip().startswith(said):
            return whole.strip()
    return said


def _refused(ctx: Any, turn: "Iterable[Any]", *, approved: bool) -> "list[tuple[Any, Optional[str]]]":
    """``[(pass, reason)]``: what the judge refused in the turn and the rule over ``ctx`` alone did not read.

    Of another pass, every attempt it refused, also when a later one was approved: what was read to make it good holds a value
    here too. Of ``ctx`` itself, when its judge ``approved`` no text of it, the attempts before the last, and the last one when
    the rule over it stood aside. An approval answers the ones before it.

    The reason is ``None`` for a verdict nobody could read, the last of its pass, when ``ctx``'s own judge said nothing of its
    text. It refuses what THAT pass wrote. What that pass never wrote was in front of no judge, and stays."""
    own = _attempts(ctx)
    judged = approved or bool(own) and _reason(own[-1], ctx) is not None
    out: "list[tuple[Any, Optional[str]]]" = []
    for one in turn:
        rows = _attempts(one)
        last = rows[-1] if rows else None
        if one is ctx:
            rows = [] if approved else rows[:-1] if EXHAUSTION_RETENTION_KEY in ctx.metadata else rows
        for row in rows:
            if row.get("approved") is not False:
                continue
            reason = _reason(row, one)
            if reason is not None or row is last and not judged:
                out.append((one, reason))
    return out


def _all_it_wrote(one: Any, voiced: "Callable[[Any], Optional[str]]") -> str:
    """What the pass ``one`` wrote: the draft its judge was given, and the words of its voice when it got that far. When nobody
    knows which are the voice's, its whole reply."""
    said = voiced(one)
    if said is None:
        said = getattr(getattr(one, "superego_result", None), "response", None)
    return f"{getattr(getattr(one, 'ego_result', None), 'draft', '') or ''}\n{said or ''}"


def _days_and_hours(text: str, reader: ValueReader) -> str:
    """Only the dates and the hours that ``text`` writes."""
    written = in_digits(text)
    return "; ".join([*(literal for literal, key in reader.values(written) if key[0] in ("date", "time") or key[0] == "unit"
                        and any(twin[0] == "time" for twin in reader.hour_twins(key))),
                      *(day[0] for day in _A_DAY.finditer(written))])


def _in_front_of(ctx: Any, calls: "Sequence[Any]", contact: str, action_asked: bool, reader: ValueReader) -> str:
    """What the judge that approved the text of ``ctx`` had in front of it, besides what was read: the context, what the contact
    asked to be done, the days and the hours the calls were made for, and what a call that failed answered. An amount in a
    question is nobody's word."""
    return "\n".join([context_text(ctx.metadata, unreadable_as_empty=True),
                      contact if action_asked is True else _days_and_hours(contact, reader),
                      *(_days_and_hours(_args_text(getattr(call, "arguments", None)), reader) for call in calls),
                      *(str(getattr(call, "result", "") or "") for call in calls)])


def withhold_what_another_pass_refused(ctx: Any, passes: "Sequence[Any]", spec: WithholdingSpec, *,
                                       voiced: "Callable[[Any], Optional[str]]", contact: str, action_asked: bool,
                                       only_cut: bool = False,
                                       record_net: Optional[RecordNet] = None) -> "Optional[tuple[str, str]]":
    """The rule over the TURN. ``ctx`` is the pass whose text the contact reads, and ``passes`` every one the turn took, the ones
    you discarded and the ones that died half way too. ``(the reply as it was, the reply now)``, or ``None`` when it stays as it
    is. Run it on the reply your repairs leave, and before anything keeps that reply: the session, and the question a «yes» will
    answer, have to be the ones the contact read. Never raises.

    What the judge refused in ANY pass leaves the text, whichever pass wrote it, unless a read of any of them, what the
    application declared or a write that was done holds it. A text that ITS OWN judge approved keeps what that judge had in front
    of it too: the context, what the contact asked to be done, the days and the hours of the calls, and what a call that failed
    answered. A verdict nobody could read refuses what its own pass wrote, and nothing else.

    A critique is read for its values and never for its meaning: a day it names only to say that nobody cancelled it leaves the
    reply too, when nothing holds it. It is the critique of ANOTHER text, so a name and a weekday in it take nothing out here.

    What you bring, besides ``spec``:

    * ``voiced``: what the voice wrote in a pass, before a rule of yours put a sentence beside its own or in the place of them.
      Those words are weighed, and only they may go. ``None`` says that you do not know: every sentence of the reply is weighed
      then, and the whole reply of another pass is what that pass wrote;
    * ``contact``: what the contact wrote this turn, ``""`` when the agent opened it;
    * ``action_asked``: did they ask for something to be DONE? An amount they gave is then the one to use, and in a question it
      is nobody's word;
    * ``only_cut``: a rule of yours cut a claim out of this reply, and what is left of it is the voice's.

    When nothing of the voice's is left that answers (``spec.says_nothing``), what is yours stays, after ``spec.not_done`` when
    the reply was ``only_cut``. With nothing of yours either, the reply is ``spec.nothing_left``. A message the agent opened is
    better not sent at all then: :func:`nothing_was_left` tells."""
    meta = getattr(ctx, "metadata", None)
    result = getattr(ctx, "superego_result", None)
    if result is None or getattr(result, "blocked", False) or not isinstance(meta, dict):
        return None
    reply = str(getattr(result, "response", "") or "")
    turn = [*passes, *(() if any(one is ctx for one in passes) else (ctx,))]
    verdict = meta.get(mk.JUDGE_VERDICT)
    approved = isinstance(verdict, Mapping) and verdict.get("approved") is True
    refused = _refused(ctx, turn, approved=approved)
    if not reply.strip() or not refused:
        return None

    critique = next((reason for _, reason in refused if reason is not None), None)
    earlier, reads, nothing = retention_trace_section(meta.get(EXHAUSTION_RETENTION_KEY)), "", False
    try:
        critiques = [_all_it_wrote(one, voiced) if reason is None else reason for one, reason in refused]
        calls = [call for one in turn for call in spec.executions(one)]
        reads = "\n".join(dict.fromkeys(read for one in turn if (read := _read_evidence(one, spec.executions))))
        done = "\n".join(f"{getattr(call, 'result', '') or ''}\n{_args_text(getattr(call, 'arguments', None))}" for call in calls
                         if getattr(call, "ok", None) is True and getattr(call, "side_effect", False) is True)
        reader, scan = spec.reader, spec.reader.scan()
        also = _in_front_of(ctx, calls, contact, action_asked, reader) if approved else ""
        evidence = f"{reads}\n{done}"
        if sum(map(len, (reply, evidence, also, *critiques))) > spec.max_chars:
            raise _TooLong
        declared = [(scan.take(text, reader.limits.source)[0], machine) for _, text, machine
                    in declared_texts(ctx, contact="", reader=reader)]
        known = _KnownToTheTurn([(evidence, True), *declared], reader, shown_too=also, said=contact)
        known.addresses |= spec.links_of_the_context(meta, critiques)
        pieces = whose_words(reply, voiced(ctx))
        hers = [at for at, (_, _, is_hers) in enumerate(pieces) if is_hers]
        withheld, out = _weigh(
            "".join(pieces[at][0] + pieces[at][1] for at in hers), [pieces[at][0] for at in hers],
            cited=_CitedElsewhere(critiques, reader, approved=approved), known=known, names=lambda _passage: False,
            evidence=evidence, reader=reader, only_if_named=True)
        if not withheld:
            return None
        gone = {at for at, goes in zip(hers, out) if goes}
        note = spec.note_after_reads
        nothing = spec.leaves_nothing("".join(pieces[at][0] + pieces[at][1] for at in hers if at not in gone))
        if nothing:
            ours = [text.strip() for text, _, is_hers in pieces if not is_hers and text.strip() not in ("", note)]
            now = "\n\n".join([*([spec.not_done] if only_cut is True and spec.not_done else []), *ours])
            now = now or spec.nothing_left or spec.note(reads)
        else:
            now = put_together(pieces, gone, note if reads.strip() and note not in reply else "")
    except Exception as exc:  # noqa: BLE001 - the turn goes on, and the contested reply does not
        logger.warning("withheld_check_failed error=%s over=turn", type(exc).__name__)
        if spec.ship_unchecked is True:
            return None
        result.response = spec.nothing_left or spec.note(reads)
        meta[EXHAUSTION_RETENTION_KEY] = {"outcome": OUTCOME_UNCHECKED, "withheld": None}
        count_net(record_net, ctx, OUTCOME_UNCHECKED)
        return reply, result.response

    result.response = now
    outcome = OUTCOME_WITHHELD if critique is not None or earlier.get("outcome") == OUTCOME_WITHHELD else OUTCOME_UNJUDGED
    meta[EXHAUSTION_RETENTION_KEY] = {"outcome": outcome, "withheld": (earlier.get("withheld") or 0) + withheld}
    if nothing:
        meta[EXHAUSTION_RETENTION_KEY]["nothing_left"] = True
    count_net(record_net, ctx, outcome)
    logger.warning("rejected_claim_withheld withheld=%d judged=%s over=turn", withheld, critique is not None)
    return reply, now


def retention_trace_section(raw: Any) -> "dict[str, Any]":
    """The record as it may be stored: ``{}`` when the rule did not run on this turn. ``withheld`` is
    ``None`` when nobody counted, which is not zero. ``nothing_left`` is there only when it is ``True``."""
    if not isinstance(raw, Mapping) or raw.get("outcome") not in VALID_RETENTION_OUTCOMES:
        return {}
    count = raw.get("withheld")
    valid = isinstance(count, int) and not isinstance(count, bool) and count >= 0
    return {"outcome": raw["outcome"], "withheld": count if valid else None,
            **({"nothing_left": True} if raw.get("nothing_left") is True else {})}


def nothing_was_left(meta: Any) -> bool:
    """Did the rule leave no answer of the voice's in the reply, or withhold the whole of one it could not check? What the
    contact reads is then a sentence of yours, and a message the agent opened, where nobody asked anything, is better not sent."""
    record = retention_trace_section(meta.get(EXHAUSTION_RETENTION_KEY) if isinstance(meta, Mapping) else None)
    return record.get("nothing_left") is True or record.get("outcome") == OUTCOME_UNCHECKED


def withheld_this_turn(meta: Any) -> bool:
    """Did this rule take something out of the reply? The outcome says it, unless the count beside it
    is zero. A record with no outcome says no."""
    section = retention_trace_section(meta.get(EXHAUSTION_RETENTION_KEY)
                                      if isinstance(meta, Mapping) else None)
    return (section.get("outcome") == OUTCOME_UNCHECKED
            or (section.get("outcome") in (OUTCOME_WITHHELD, OUTCOME_UNJUDGED)
                and section["withheld"] != 0))
