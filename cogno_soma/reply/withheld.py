"""What the judge contested and no read confirms does not leave in the reply.

When the correction loop ends on a rejection, the voice writes one more reply from the executor's
data and the critique, and that reply goes out: nobody judges it again. This rule reads it once
more, without a model. A sentence that states a VALUE the last critique cites, and that no
successful read of the turn holds, is withheld, and one sentence of the application's says that
something could not be confirmed.

* **The critique is read for its set of values, never for its meaning.** Telling an endorsement
  from an objection is not something a deterministic rule reads safely. A value the critique cites
  and a read holds STAYS, whatever the critique says about it.
* **A total stays when the arithmetic comes out**, over values written with the SAME unit: the sum
  of values the reply lists one after the other and a read holds, or of all the ones that were read.
  An amount the reply lists times the units of time it lists ("$ 80 an hour, 3 hours") counts too. A
  room number and a day are no price, whatever they add up to, and neither is a number with no unit.
* **A sentence goes whole or stays whole**, and it only ends where that is sure (``_passages``): the
  dot of a title, or a line that goes on in the next, ends none.
* **An enumeration goes whole.** "Cancelled:" and the hours under it are one statement: with one of
  the hours gone the others would say less than the truth, and with the first line gone they would
  say the opposite.
* **What leaned on a withheld sentence goes with it.** "It is on Friday", "And the one at 16h", the
  answer to a question: each would speak of something else once the one before is gone. So does a
  sentence whose correction or condition is withheld ("..., but only for $ 95").
* **What the application declared and what the contact gave stay too**: the price in the persona's
  configuration, the clock, the amount the contact said they paid. A value the contact only ASKED
  about ("is it $ 95?") was not given.
* A rejection that cites no value (a matter of style, a rule) withholds nothing.
* **When nobody can say what was contested, every value no read holds is.** That is a judge that did
  not answer or could not be understood, a rejection with no reason, and a turn with no verdict at
  all. The outcome is then :data:`OUTCOME_UNJUDGED`. ``trust_unjudged`` lets a turn with no verdict
  go out as it is, for an application that does not ask for one on every turn.

**When the check cannot be made** (a reader that raises, more text than ``max_chars``), nothing says
the contested reply is true, so the whole of it is withheld and the outcome is
:data:`OUTCOME_UNCHECKED`. ``ship_unchecked`` sends it instead.

The record on ``ctx.metadata`` is an outcome and a count, never text. Run it once the voice has
written, after the rules that may replace the reply.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from typing import Any, Iterable, Mapping, Optional, Sequence

from cogno_anima import metakeys as mk
from cogno_anima.verdict import VERDICT_BOOLEAN

from cogno_soma.pipeline import LEDGER_REPAIRS, LEDGER_VERDICT_READ
from cogno_soma.reply._passages import asks, passages, with_what_goes, without_numbering
from cogno_soma.reply.protocols import (Executions, RecordNet, count_net, judge_exhausted,
                                        positive_int)
from cogno_soma.reply.provenance import ValueKey, ValueReader, declared_texts

logger = logging.getLogger(__name__)

__all__ = ["EXHAUSTION_RETENTION_KEY", "OUTCOME_NOTHING", "OUTCOME_UNCHECKED", "OUTCOME_UNJUDGED",
           "OUTCOME_WITHHELD",
           "VALID_RETENTION_OUTCOMES", "WithholdingSpec",
           "retention_trace_section", "withheld_this_turn", "withhold_rejected_claims"]

#: ``ctx.metadata``: ``{"outcome": <one of VALID_RETENTION_OUTCOMES>, "withheld": <count>}``.
EXHAUSTION_RETENTION_KEY = "_exhaustion_retention"

OUTCOME_WITHHELD = "rejected_claim_withheld"
OUTCOME_NOTHING = "nothing_withheld"
#: The reply could not be checked, and the whole of it was withheld.
OUTCOME_UNCHECKED = "unchecked_reply_withheld"
#: Values no read holds were withheld from a reply that has no verdict to go by.
OUTCOME_UNJUDGED = "unjudged_value_withheld"
VALID_RETENTION_OUTCOMES = (OUTCOME_WITHHELD, OUTCOME_NOTHING, OUTCOME_UNCHECKED, OUTCOME_UNJUDGED)

_URL = re.compile(r"\bhttps?://[^\s)>\]]+", re.IGNORECASE)
_LOCAL_PART = re.compile(r"[\w.+-]")
_DOMAIN = re.compile(r"[\w-]+\.[\w.-]+\b")

# Above this many values with one unit, only the sum of ALL of them is tried.
_PARTS_MAX = 100
# The same for the parts of a product.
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
    """What the values the reply ``listed``, in its order, and the ones that were ``read`` add up
    to. Built once per reply."""

    def __init__(self, listed: "Iterable[ValueKey]", read: "Iterable[ValueKey]",
                 reader: ValueReader) -> None:
        self._listed, self._read = list(dict.fromkeys(listed)), list(dict.fromkeys(read))
        self._reader = reader
        self._totals: "Optional[frozenset[tuple[str, Decimal]]]" = None

    def derives(self, key: ValueKey) -> bool:
        target = _quantity(key, self._reader)
        if target is None:
            return False
        if self._totals is None:
            with localcontext(_ARITHMETIC):
                self._totals = frozenset(t for t in self._all() if t[1].is_finite())
        return target in self._totals

    def _by_unit(self, keys: "list[ValueKey]") -> "dict[str, list[Decimal]]":
        out: "dict[str, list[Decimal]]" = {}
        for key in keys:
            quantity = _quantity(key, self._reader)
            if quantity is not None:
                out.setdefault(quantity[0], []).append(quantity[1])
        return out

    def _all(self) -> "Iterable[tuple[str, Decimal]]":
        listed = self._by_unit(self._listed)
        for unit, parts in [*self._by_unit(self._read).items(), *listed.items()]:
            if len(parts) > 1:
                yield unit, sum(parts, Decimal(0))
        for unit, parts in listed.items():
            for first in range(len(parts) if len(parts) <= _PARTS_MAX else 0):
                total = parts[first]
                for part in parts[first + 1:]:
                    total += part
                    yield unit, total
        amounts = listed.get("money", [])[:_FACTORS_MAX]
        times = [key[1] for key in self._listed
                 if key[0] == "unit" and isinstance(key[1], Decimal)][:_FACTORS_MAX]
        for amount in amounts:
            for i, time in enumerate(times):
                yield "money", amount * time
                for other in times[i + 1:]:
                    yield "money", amount * time * other


def _read_evidence(ctx: Any, executions: Executions) -> str:
    """The text of every SUCCESSFUL READ of the turn. A write, and a call that failed, confirm no
    value."""
    results = (str(getattr(call, "result", "") or "") for call in executions(ctx)
               if getattr(call, "ok", None) is True
               and getattr(call, "side_effect", False) is not True
               and getattr(call, "tool_mutating", None) is not True)
    return "\n".join(r for r in results if r)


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


def _addresses(text: str) -> "set[str]":
    """Every e-mail address and link of ``text``, whole and lower-cased, from left to right and
    without overlap. One pass: a pattern that looks for the local part first reads a long run of
    letters again from each of them."""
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
        out.add(text[begin:pos].rstrip(".,;:!?").lower())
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


class _Known:
    """What the turn has to say a value is true: the reads, what the application declared, and what
    the contact gave."""

    def __init__(self, evidence: str, declared: "Iterable[tuple[str, bool]]",
                 reader: ValueReader) -> None:
        self._reader = reader
        texts = [(evidence, True), *declared]
        self._sources = [reader.source_from_text("known", text, machine=machine)
                         for text, machine in texts]
        self.addresses: "set[str]" = set().union(*(_addresses(text) for text, _ in texts))

    def holds(self, literal: str, key: ValueKey) -> bool:
        return any(self._reader.holds(source, literal, key) for source in self._sources)


def _screen(reply: str, critique: "Optional[str]", evidence: str,
            declared: "Iterable[tuple[str, bool]]", reader: ValueReader) -> "tuple[str, int]":
    """``(what is left of the reply, how many passages the check withheld)``. With no critique,
    every value is contested."""
    cited = None if critique is None else reader.source_from_text("critique", critique, machine=True)
    known = _Known(evidence, declared, reader)
    cited_addresses = _addresses(critique or "")
    totals = _Totals((key for literal, key in reader.values(reply) if known.holds(literal, key)),
                     (key for _, key in reader.values(evidence)), reader)

    def contested(sentence: str) -> bool:
        sentence = without_numbering(sentence)
        written = {key for _, key in reader.values(sentence)}          # with a unit
        for literal, key in reader.machine_values(sentence):
            if ((cited is None or reader.holds(cited, literal, key))
                    and not known.holds(literal, key)
                    and not (key in written and totals.derives(key))):
                return True
        return any(cited is None or address in cited_addresses
                   for address in _addresses(sentence) - known.addresses)

    parts = passages(reply)                    # what stays keeps the white space after it
    rejected = [contested(passage) for passage, _ in parts]
    gone = with_what_goes([passage for passage, _ in parts], rejected)
    kept = "".join(passage + space for (passage, space), out in zip(parts, gone) if not out)
    return kept.strip(), sum(rejected)


def withhold_rejected_claims(ctx: Any, spec: WithholdingSpec, *, already_replaced: bool,
                             contact: str, session: "Sequence[str]" = (),
                             record_net: Optional[RecordNet] = None) -> bool:
    """Apply the rule to ``ctx.superego_result.response``. ``True`` when the reply changed.

    A turn the judge approved (``mk.JUDGE_VERDICT``, a literal ``True``) is left alone. On a
    rejection the critique is read (``mk.VOICE_CORRECTION``). ``already_replaced=True`` says another
    rule wrote the reply that is there, and leaves it alone.

    ``contact`` is what the contact wrote this turn, ``""`` when the agent opened it, and ``session``
    what they wrote before (:func:`~cogno_soma.reply.provenance.session_contact_lines`). Never what
    the assistant answered. Never raises."""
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
                    in declared_texts(ctx, contact=_given(contact), reader=reader,
                                      session=[_given(line) for line in session])]
        kept, withheld = _screen(reply, critique, evidence, declared, reader)
    except Exception as exc:  # noqa: BLE001 - the turn goes on, and the contested reply does not
        logger.warning("withheld_check_failed error=%s", type(exc).__name__)
        if spec.ship_unchecked is True:
            return False
        result.response = spec.note(evidence)
        meta[EXHAUSTION_RETENTION_KEY] = {"outcome": OUTCOME_UNCHECKED, "withheld": 0}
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
    """The record as it may be stored: ``{}`` when the rule did not run on this turn."""
    if not isinstance(raw, Mapping) or raw.get("outcome") not in VALID_RETENTION_OUTCOMES:
        return {}
    count = raw.get("withheld")
    valid = isinstance(count, int) and not isinstance(count, bool) and count >= 0
    return {"outcome": raw["outcome"], "withheld": count if valid else 0}


def withheld_this_turn(meta: Any) -> bool:
    """Did this rule take something out of the reply? A record that cannot be read says no."""
    section = retention_trace_section(meta.get(EXHAUSTION_RETENTION_KEY)
                                      if isinstance(meta, Mapping) else None)
    return (section.get("outcome") == OUTCOME_UNCHECKED
            or (section.get("outcome") in (OUTCOME_WITHHELD, OUTCOME_UNJUDGED)
                and section["withheld"] > 0))
