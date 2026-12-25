"""What the judge contested and no read confirms does not leave in the reply.

When the correction loop ends on a rejection, the voice writes one more reply from the executor's
data and the critique, and that reply goes out: nobody judges it again. This rule reads it once
more, without a model. A sentence that states a VALUE the last critique cites, and that no
successful read of the turn holds, is withheld, and one sentence of the application's says that
something could not be confirmed.

* **The critique is read for its set of values, never for its meaning.** Telling an endorsement
  from an objection is not something a deterministic rule reads safely. A value the critique cites
  and a read holds STAYS, whatever the critique says about it.
* **A total stays when the arithmetic comes out**: when it is the sum or the product of values a
  read returned. The values the reply itself lists are tried first (those that are also in a read),
  then all the read ones. A part no read holds is never a part.
* **A sentence goes whole or stays whole**, and it only ends where that is sure (``_passages``): the
  dot of a title, or a line that goes on in the next, ends none.
* **An announcement goes with what it announces.** A sentence that ends in a colon, right before a
  withheld one, is withheld too.
* A rejection that cites no value (a matter of style, a rule) withholds nothing.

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
from itertools import combinations
from typing import Any, Iterable, Mapping, Optional

from cogno_anima import metakeys as mk

from cogno_soma.reply._passages import passages
from cogno_soma.reply.protocols import (Executions, RecordNet, count_net, judge_exhausted,
                                        positive_int)
from cogno_soma.reply.provenance import ValueKey, ValueReader

logger = logging.getLogger(__name__)

__all__ = ["EXHAUSTION_RETENTION_KEY", "OUTCOME_NOTHING", "OUTCOME_UNCHECKED", "OUTCOME_WITHHELD",
           "VALID_RETENTION_OUTCOMES", "WithholdingSpec", "is_opening",
           "retention_trace_section", "withheld_this_turn", "withhold_rejected_claims"]

#: ``ctx.metadata``: ``{"outcome": <one of VALID_RETENTION_OUTCOMES>, "withheld": <count>}``.
EXHAUSTION_RETENTION_KEY = "_exhaustion_retention"

OUTCOME_WITHHELD = "rejected_claim_withheld"
OUTCOME_NOTHING = "nothing_withheld"
#: The reply could not be checked, and the whole of it was withheld.
OUTCOME_UNCHECKED = "unchecked_reply_withheld"
VALID_RETENTION_OUTCOMES = (OUTCOME_WITHHELD, OUTCOME_NOTHING, OUTCOME_UNCHECKED)

_URL = re.compile(r"\bhttps?://[^\s)>\]]+", re.IGNORECASE)
_LOCAL_PART = re.compile(r"[\w.+-]")
_DOMAIN = re.compile(r"[\w-]+\.[\w.-]+\b")

# Above this many distinct read numbers only the sum and the product of ALL of them are tried.
_DERIVE_SOURCE_CAP = 12
# The largest subset tried for a product: a rate, the hours, the days.
_PRODUCT_MAX = 3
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
      the figures a judge has just rejected. Only ``True`` turns it on.

    Neither note may be blank, or a withheld reply would end the turn in silence."""

    reader: ValueReader
    executions: Executions
    note_after_reads: str
    note_without_reads: str
    max_chars: int
    ship_unchecked: bool = False

    def __post_init__(self) -> None:
        positive_int("max_chars", self.max_chars)
        for name in ("note_after_reads", "note_without_reads"):
            text = getattr(self, name)
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{name} must be a sentence")

    def note(self, evidence: str) -> str:
        return self.note_after_reads if evidence.strip() else self.note_without_reads


def _magnitudes(keys: "Iterable[ValueKey]") -> "list[Decimal]":
    """The number of every amount, percentage and duration, and of a clock time as hours. A date
    is not a quantity."""
    out: "list[Decimal]" = []
    for key in keys:
        if key[0] in ("money", "pct", "unit") and isinstance(key[1], Decimal):
            if key[1].is_finite():
                out.append(key[1])
        elif key[0] == "time":
            out.append(Decimal(int(key[1])) + Decimal(int(key[2])) / Decimal(60))
    return out


class _Totals:
    """The sums and the products a bag of read numbers gives. Built once per bag."""

    def __init__(self, parts: "Iterable[Decimal]") -> None:
        self._bag = sorted(set(parts))
        self._totals: "Optional[frozenset[Decimal]]" = None

    def derives(self, target: Decimal) -> bool:
        if self._totals is None:
            with localcontext(_ARITHMETIC):
                self._totals = frozenset(t for t in self._all() if t.is_finite())
        return target in self._totals

    def _all(self) -> "Iterable[Decimal]":
        bag = self._bag
        if len(bag) > _DERIVE_SOURCE_CAP:
            yield sum(bag, Decimal(0))
            yield _product(bag)
            return
        for size in range(1, len(bag) + 1):
            for subset in combinations(bag, size):
                yield sum(subset, Decimal(0))
                if 2 <= size <= _PRODUCT_MAX:
                    yield _product(subset)


def _product(numbers: "Iterable[Decimal]") -> Decimal:
    out = Decimal(1)
    for number in numbers:
        out *= number
    return out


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


def is_opening(sentence: str) -> bool:
    """Does the sentence END in a colon, announcing the next one? A colon in the middle ("Hours:
    9 to 5") does not count."""
    return sentence.rstrip().endswith(":")


def _screen(reply: str, critique: str, evidence: str,
            reader: ValueReader) -> "tuple[str, int]":
    """``(what is left of the reply, how many sentences the check withheld)``."""
    cited = reader.source_from_text("critique", critique, machine=True)
    read = reader.source_from_text("tool", evidence, machine=True)
    cited_addresses = _addresses(critique) - _addresses(evidence)
    listed = _Totals(_magnitudes(key for literal, key in reader.machine_values(reply)
                                 if reader.holds(read, literal, key)))
    everything = _Totals(_magnitudes(read.keys))

    def contested(sentence: str) -> bool:
        for literal, key in reader.machine_values(sentence):
            if not reader.holds(cited, literal, key) or reader.holds(read, literal, key):
                continue
            total = _magnitudes([key])
            if not (total and (listed.derives(total[0]) or everything.derives(total[0]))):
                return True
        return bool(cited_addresses and cited_addresses & _addresses(sentence))

    parts = passages(reply)                    # what stays keeps the white space after it
    sentences = [sentence for sentence, _ in parts]
    out = [contested(sentence) for sentence in sentences]
    withheld = sum(out)
    # One step back only, and it does not count: an announcement states no value.
    opening = [not gone and is_opening(sentences[i]) and i + 1 < len(out) and out[i + 1]
               for i, gone in enumerate(out)]
    kept = "".join(s + sep for (s, sep), gone, opens in zip(parts, out, opening)
                   if not gone and not opens)
    return kept.strip(), withheld


def withhold_rejected_claims(ctx: Any, spec: WithholdingSpec, *, already_replaced: bool,
                             record_net: Optional[RecordNet] = None) -> bool:
    """Apply the rule to ``ctx.superego_result.response``. ``True`` when the reply changed.

    It acts only on a turn that ended on the judge's rejection (``mk.JUDGE_VERDICT``), with a
    critique to read (``mk.VOICE_CORRECTION``). ``already_replaced=True`` says another rule wrote
    the reply that is there, and leaves it alone. Never raises."""
    meta = getattr(ctx, "metadata", None)
    result = getattr(ctx, "superego_result", None)
    if result is None or getattr(result, "blocked", False) or not isinstance(meta, dict):
        return False
    reply = str(getattr(result, "response", "") or "")
    if not reply.strip() or already_replaced is True or not judge_exhausted(meta):
        return False
    rejection = meta.get(mk.VOICE_CORRECTION)
    critique = str(rejection.get("reason") or "") if isinstance(rejection, Mapping) else ""
    if not critique.strip():
        meta[EXHAUSTION_RETENTION_KEY] = {"outcome": OUTCOME_NOTHING, "withheld": 0}
        return False

    evidence = ""
    try:
        evidence = _read_evidence(ctx, spec.executions)
        if len(reply) + len(critique) + len(evidence) > spec.max_chars:
            raise _TooLong
        kept, withheld = _screen(reply, critique, evidence, spec.reader)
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
    meta[EXHAUSTION_RETENTION_KEY] = {"outcome": OUTCOME_WITHHELD, "withheld": withheld}
    count_net(record_net, ctx, OUTCOME_WITHHELD)
    logger.warning("rejected_claim_withheld withheld=%d", withheld)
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
            or (section.get("outcome") == OUTCOME_WITHHELD and section["withheld"] > 0))
