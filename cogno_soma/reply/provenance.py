"""Where did each VALUE of the reply come from?

For every amount, percentage, date, duration and clock time the reply states, this module asks
whether that value is written in a source the turn actually had: a tool result, the
configuration, the contact's own words, the clock. The answer is a record of kinds and counts on
the turn's metadata. It decides nothing and the reply is never touched: what to do about an
``unsourced`` value is the application's call.

**The values** are read by a grammar the application brings (:class:`ValueGrammar`; the module
``cogno_praxis.declared_values`` is one). Use the SAME grammar as the rest of the deployment, or two
instruments disagree about one turn. The grammar does not read a clock time, so a
:class:`ValueReader` also carries the pattern that does, and the rule that says when two spellings
are one hour.

**The sources**, in PRECEDENCE order (:data:`SOURCE_CLASSES`):

* ``tool``: the result of every call of this turn that SUCCEEDED, and the ARGUMENTS of a write that
  was done (the text of a message the turn sent grounds the reply that reports it). A call that
  failed grounds nothing: "14:30 is taken" does not say the class is at 14:30. The arguments of a
  read are what the model asked, not what the world answered, and they are not a source.
* ``persona_config``: the values declared for this persona (``mk.PERSONA_DECLARED_VALUES``).
* ``product_config``: the product text injected this turn (:func:`declare_product_knowledge`) and
  the persona's rules (``mk.PERSONA_RULES``). Not the persona's prompt: a prompt holds EXAMPLES,
  and an example would ground an invented booking at the hour it names.
* ``contact`` and ``contact_session``: what the contact wrote now, and earlier in the session.
  Never what the assistant answered: a reply that was its own source could launder itself.
* ``clock``: the date and the time the prompt was given.
* ``opening_directive``: on a turn the agent opens, the directive that opened it.

A machine prints an amount bare (``"amount": 1440``) and a reply dresses it, so a bare number in a
tool result or in the contact's words also sources an amount of money. It carries its sign, so
``-45.00`` never sources ``45,00``. Configuration is read strictly, with no such reading.

**What the record says.** ``unsourced`` is a value found nowhere, a DERIVED one (a sum) included.
``in_context`` counts the unsourced values that appear in the injected context, which is a tag and
not a source: what an earlier turn read, this turn did not. ``undecidable`` is a value found
nowhere beside a source that was cut, by a scan ceiling or by the trace. A reply with no value has
``values: 0``; an ABSENT record means the check did not run, and ``failed`` that it broke.

:func:`stamp_provenance` runs on the live turn and :func:`provenance_from_trace` on a stored one.
The record holds kinds, counts and tool names, never a value. A tool is named only when it is one of
``known_tools``, the tools the application offers: a model can call a tool that does not exist, and
what it wrote for a name may be somebody's. Any other is counted under ``"?"``.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Collection, Iterable, Mapping, Optional, Protocol, Sequence, Tuple

from cogno_anima import metakeys as mk

from cogno_soma.reply._in_digits import without_other_kinds
from cogno_soma.reply.protocols import Executions, positive_int

logger = logging.getLogger(__name__)

__all__ = [
    "BARE_NUMBER", "CLOCK_KEY", "KINDS", "OPENING_DIRECTIVE_KEY", "PRODUCT_KNOWLEDGE_KEY",
    "PROVENANCE_KEY", "SOURCE_CLASSES", "Scan", "ScanLimits", "Source", "UNITS", "VERSION",
    "ValueGrammar", "ValueKey", "ValueReader", "declare_opening_directive",
    "declare_product_knowledge", "declare_the_clock", "declared_texts", "live_sources", "provenance",
    "provenance_from_trace", "provenance_section", "session_contact_lines", "stamp_provenance",
]

#: One normalised value: its kind first, then what identifies it.
ValueKey = Tuple[Any, ...]

#: ``ctx.metadata``: the record of this turn. Written once, at the close of the turn.
PROVENANCE_KEY = "_value_provenance"
#: ``ctx.metadata``: the LITERAL values (never the text) of what the application declared.
PRODUCT_KNOWLEDGE_KEY = "_provenance_product_knowledge"
CLOCK_KEY = "_provenance_clock"
OPENING_DIRECTIVE_KEY = "_provenance_opening_directive"

VERSION = 1

#: The kinds a record may name. The first four are the grammar's; ``time`` is the reader's.
KINDS = ("money", "pct", "date", "unit", "time")
#: The units of time a ``unit`` is recorded with (``unit:h``). Another one is recorded as ``unit``.
UNITS = ("h", "min", "d", "w", "mo", "y")

SOURCE_CLASSES = ("tool", "persona_config", "product_config", "contact", "contact_session",
                  "clock", "opening_directive")
(_TOOL, _PERSONA_CONFIG, _PRODUCT_CONFIG, _CONTACT, _CONTACT_SESSION, _CLOCK,
 _OPENING_DIRECTIVE) = SOURCE_CLASSES

# No ceiling on how many VALUES a scanned text gives: a value dropped for the count would read as
# "unsourced", which the text never earned. The ceiling is on the TEXT, and a cut says so.
_EVERY_VALUE = sys.maxsize

# The characters of a value, stripped from the end of a cut text: half of "1.440,00" is not 1.44.
_VALUE_TAIL = "0123456789.,:/-hH$R€%"

#: A run of digits with its separators, for a machine source. Which separator is the decimal point
#: is the grammar's to say. A minus written against the digits, and not after a word, a digit or a
#: separator, is a sign; a hyphen (``10-20``) is not. A number right after a currency symbol is
#: skipped: the grammar already read it.
BARE_NUMBER = re.compile(
    r"(?<![\w.,/\-−$€])(?<!\$ )(?<!€ )[-−]\d(?:[\d.,]*\d)?"      # signed: -45.00
    r"|(?<![\d.,$€\-−])(?<!\$ )(?<!€ )\d(?:[\d.,]*\d)?"          # unsigned
    r"|(?<=[\w.,/\-−][-−])\d(?:[\d.,]*\d)?")                      # after a hyphen: unsigned

# The shape of a tool name that may be recorded, on top of being a known one.
_TOOL_NAME = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


class ValueGrammar(Protocol):
    """How the application reads a value. A key's first element is its kind (:data:`KINDS`)."""

    def declared_values(self, text: str, *, limit: int = ...) -> "Sequence[str]":
        """The distinct values of ``text`` as written, in order, at most ``limit``."""

    def value_keys(self, text: str) -> "Sequence[ValueKey]":
        """Every value of ``text`` as its key. A date is ``("date", day, month, year or None)``."""

    def values_declared(self, reply: str, declared: "Sequence[str]") -> bool:
        """Is every value of ``reply`` one of ``declared``, and is there one?"""


@dataclass(frozen=True)
class ScanLimits:
    """How much TEXT one turn may scan, in UTF-8 bytes. The scan is synchronous, so a text with no
    ceiling holds the event loop for every other turn.

    ``source`` is per source, ``turn`` is the sum over the sources, and ``reply`` is the reply.
    Above a ceiling the head is scanned and the source counts as cut."""

    source: int
    turn: int
    reply: int

    def __post_init__(self) -> None:
        for name in ("source", "turn", "reply"):
            positive_int(name, getattr(self, name))


class Scan:
    """A scan budget and what it spent."""

    def __init__(self, total: int) -> None:
        self.left = total
        self.scanned = 0
        self.capped = False

    def take(self, text: str, cap: int) -> "tuple[str, bool]":
        """The part of ``text`` that may be scanned, and whether it was CUT."""
        if not text:
            return "", False
        limit = min(cap, self.left)
        if limit <= 0:
            self.capped = True
            return "", True
        head = text[:limit + 1]              # a character is a byte or more: never encode it all
        raw = head.encode("utf-8")
        if len(head) == len(text) and len(raw) <= limit:
            self.left -= len(raw)
            self.scanned += len(raw)
            return text, False
        self.left -= limit
        self.scanned += limit
        self.capped = True
        return raw[:limit].decode("utf-8", "ignore").rstrip(_VALUE_TAIL), True


@dataclass(frozen=True)
class Source:
    """One place a value may have come from.

    ``cls`` is one of :data:`SOURCE_CLASSES` and ``name`` the tool of a ``tool`` source. ``keys``
    has the key of every value the source holds, and ``dates`` its dates by ``(day, month)``, as
    literals, for the grammar's own comparison. ``truncated`` says the text may be incomplete."""

    cls: str
    keys: "frozenset[ValueKey]"
    dates: "Mapping[tuple[object, object], tuple[str, ...]]" = field(default_factory=dict)
    name: str = ""
    truncated: bool = False


def _date_literal(key: ValueKey) -> str:
    return f"{key[1]}/{key[2]}/{key[3]}" if key[3] is not None else f"{key[1]}/{key[2]}"


@dataclass(frozen=True)
class ValueReader:
    """How this deployment reads a value. Build one and pass it everywhere.

    * ``grammar``: the values themselves;
    * ``clock_time``: a clock time, hour in group 1 and minute in group 2;
    * ``hour_twins``: the other keys of one hour ("14h" is a duration to a grammar and an hour to a
      reader), ``[]`` for a key that has none;
    * ``as_money``: a bare number written the way the grammar reads an amount;
    * ``clock_prefixes``: how the application's own date lines start in the injected context. A
      blank one would make a clock of every line, and is refused;
    * ``limits``: the scan ceilings."""

    grammar: ValueGrammar
    clock_time: "re.Pattern[str]"
    hour_twins: "Callable[[ValueKey], Iterable[ValueKey]]"
    as_money: "Callable[[str], str]"
    clock_prefixes: "tuple[str, ...]"
    limits: ScanLimits

    def __post_init__(self) -> None:
        if not isinstance(self.clock_prefixes, tuple) or not all(
                isinstance(p, str) and p.strip() for p in self.clock_prefixes):
            raise ValueError("clock_prefixes must be a tuple of texts that are not blank")

    def scan(self) -> Scan:
        """A fresh budget for one turn."""
        return Scan(self.limits.turn)

    def times(self, text: str) -> "list[tuple[str, ValueKey]]":
        """The clock times of ``text``, as ``(as written, key)``."""
        return [(m.group(0), ("time", int(m.group(1)), int(m.group(2))))
                for m in self.clock_time.finditer(text)]

    def values(self, text: str) -> "list[tuple[str, ValueKey]]":
        """The DISTINCT values of ``text`` as ``(as written, key)``: the grammar's, in its order,
        then the clock times. The first spelling of a value wins."""
        out: "dict[ValueKey, str]" = {}
        for literal in self.grammar.declared_values(text, limit=_EVERY_VALUE):
            keys = self.grammar.value_keys(literal)
            if keys:
                out.setdefault(keys[0], literal)
        for literal, key in self.times(text):
            out.setdefault(key, literal)
        return [(literal, key) for key, literal in out.items()]

    def machine_values(self, text: str) -> "list[tuple[str, ValueKey]]":
        """:meth:`values`, and every bare number as an amount of money."""
        out = self.values(text)
        seen = {key for _, key in out}
        for number in dict.fromkeys(BARE_NUMBER.findall(text)):
            for key in self.grammar.value_keys(self.as_money(number)):
                if key not in seen:
                    seen.add(key)
                    out.append((number, key))
        return out

    def bare_numbers(self, text: str) -> "list[ValueKey]":
        """Every number of ``text`` with no unit, as an amount of money."""
        numbers = dict.fromkeys(BARE_NUMBER.findall(text))
        return list(self.grammar.value_keys("\n".join(self.as_money(n) for n in numbers))) if numbers else []

    def literals(self, text: str) -> "tuple[str, ...]":
        """The values of ``text`` as written, for a stamp that carries values and never text."""
        return tuple(literal for literal, _ in self.values(text))

    def source_of(self, cls: str, literals: "Sequence[str]", *, name: str = "",
                  truncated: bool = False, scan: Optional[Scan] = None) -> Source:
        """A :class:`Source` that holds ``literals``, read within ``scan``'s budget."""
        return self.source_from_text(cls, "\n".join(v for v in literals if isinstance(v, str)),
                                     name=name, machine=False, truncated=truncated, scan=scan)

    def source_from_text(self, cls: str, text: str, *, machine: bool, name: str = "",
                         truncated: bool = False, scan: Optional[Scan] = None) -> Source:
        """A :class:`Source` read from a text, within ``scan``'s budget. ``machine`` also reads
        its bare numbers as amounts, unless they say they are something else: the 10 of "5/10", of
        "10:00" or of "room 10" is no price."""
        cut = False
        if scan is not None:
            text, cut = scan.take(text, self.limits.source)
        keys = list(self.grammar.value_keys(text)) + [key for _, key in self.times(text)]
        if machine:
            keys.extend(self.bare_numbers(without_other_kinds(text)))
        full = set(keys)
        dates: "dict[tuple[object, object], list[str]]" = {}
        for key in list(full):
            if key[0] == "date":
                dates.setdefault((key[1], key[2]), []).append(_date_literal(key))
            elif key[0] in ("time", "unit"):
                full.update(self.hour_twins(key))
        return Source(cls=cls, keys=frozenset(full), dates={d: tuple(v) for d, v in dates.items()},
                      name=name, truncated=truncated or cut)

    def holds(self, source: Source, literal: str, key: ValueKey) -> bool:
        """Is this value in ``source``? An equal key; or, for a date, the grammar's own comparison
        with the dates of the same day and month, so that a date with no year follows its rule."""
        if key in source.keys:
            return True
        if key[0] != "date":
            return False
        same_day = source.dates.get((key[1], key[2]), ())
        return bool(same_day) and self.grammar.values_declared(literal, same_day)

    def clock_lines(self, text: str) -> "tuple[str, str]":
        """``(the clock's lines, the others)`` of an injected context."""
        clock: "list[str]" = []
        rest: "list[str]" = []
        for line in text.splitlines():
            (clock if line.startswith(self.clock_prefixes) else rest).append(line)
        return "\n".join(clock), "\n".join(rest)


def _args_text(arguments: Any) -> str:
    """A call's arguments as ONE text. JSON, not ``str()``: a ``repr`` puts spellings in the text
    that no tool wrote."""
    if not arguments:
        return ""
    if isinstance(arguments, str):
        return arguments
    try:
        return json.dumps(arguments, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(arguments)


def _kind(key: ValueKey) -> str:
    kind = str(key[0]) if key else ""
    if kind == "unit":
        unit = str(key[2]) if len(key) > 2 else ""
        return f"unit:{unit}" if unit in UNITS else "unit"
    return kind if kind in KINDS else "?"


def _tool_label(name: Any, known_tools: "Collection[str]") -> str:
    """The name, when it is one of the known ones. One string is not a set of names."""
    known = not isinstance(known_tools, str) and isinstance(name, str) and name in known_tools
    return name if known and _TOOL_NAME.match(name) else "?"


def provenance(reply: str, sources: "Sequence[Source]", *, reader: ValueReader,
               known_tools: "Collection[str]",
               context: Optional[str] = None, clock_known: bool = True,
               scan: Optional[Scan] = None) -> "dict[str, Any]":
    """The provenance record of ``reply`` against ``sources``. Pure.

    ``known_tools`` are the names a record may hold: the tools the application offers.
    ``context`` is the injected context, for the ``in_context`` tag; ``None`` when it is not known,
    and the tag is then ``None`` and not 0. ``clock_known=False`` (a stored turn) makes a clock time
    found nowhere ``undecidable``. ``scan`` is the budget the sources were built in: the context is
    scanned last, from what is left.

    Keys: ``values`` (DISTINCT values of the reply), ``sourced``, ``unsourced`` and ``undecidable``
    (one kind per value), ``sources`` (sourced values per winning class, every class present),
    ``tools`` (the ``tool`` ones per tool name), ``multi_source`` (values found in more than one
    class), ``in_context``, ``scanned_bytes`` and ``capped`` (whether a ceiling cut something)."""
    scan = scan if scan is not None else reader.scan()
    by_class = {c: [s for s in sources if s.cls == c] for c in SOURCE_CLASSES}
    any_cut = any(s.truncated for s in sources)
    rest: Optional[Source] = None
    if context is not None:
        rest = reader.source_from_text("context", reader.clock_lines(str(context))[1],
                                       machine=False, scan=scan)
    reply_scan = Scan(reader.limits.reply)
    text, _ = reply_scan.take(str(reply or ""), reader.limits.reply)

    counted = sourced = multi = in_context = 0
    unsourced: "list[str]" = []
    undecidable: "list[str]" = []
    per_class = {c: 0 for c in SOURCE_CLASSES}
    per_tool: "dict[str, int]" = {}
    for literal, key in reader.values(text):
        counted += 1
        hits = [c for c in SOURCE_CLASSES
                if any(reader.holds(s, literal, key) for s in by_class[c])]
        if hits:
            sourced += 1
            per_class[hits[0]] += 1
            if hits[0] == _TOOL:
                name = next(_tool_label(s.name, known_tools) for s in by_class[_TOOL]
                            if reader.holds(s, literal, key))
                per_tool[name] = per_tool.get(name, 0) + 1
            if len(hits) > 1:
                multi += 1
            continue
        if any_cut or (key[0] == "time" and not clock_known):
            undecidable.append(_kind(key))
            continue
        unsourced.append(_kind(key))
        if rest is not None and reader.holds(rest, literal, key):
            in_context += 1
    return {"v": VERSION, "values": counted, "sourced": sourced,
            "unsourced": unsourced, "undecidable": undecidable,
            "sources": per_class, "tools": per_tool, "multi_source": multi,
            "in_context": in_context if context is not None else None,
            "scanned_bytes": scan.scanned + reply_scan.scanned,
            "capped": scan.capped or reply_scan.capped}


# -- what the application declares, stamped where it knows it ------------------------------------

def _declare(meta: Any, key: str, text: "Callable[[], str]", reader: ValueReader) -> None:
    """Stamp the values of a text, never the text. A declaration never breaks the turn: without it
    the value reads as ``unsourced``."""
    if not isinstance(meta, dict):
        return
    try:
        meta[key] = reader.literals(reader.scan().take(text(), reader.limits.source)[0])
    except Exception as exc:  # noqa: BLE001
        logger.warning("provenance_declare_failed error=%s", type(exc).__name__)


def _frame(persona_prompt: str, framed_prompt: str) -> str:
    if framed_prompt.endswith(persona_prompt):
        return framed_prompt[:len(framed_prompt) - len(persona_prompt)]
    if framed_prompt.startswith(persona_prompt):
        return framed_prompt[len(persona_prompt):]
    return ""


def declare_the_clock(meta: Any, *, persona_prompt: str, framed_prompt: str,
                      reader: ValueReader) -> None:
    """Stamp the values of the frame that told the model the date and the time.

    ``persona_prompt`` is the prompt before the frame was added and ``framed_prompt`` the one
    after. The frame is what the second has more, before or after the first; a framed prompt that
    does not hold the persona's at one end gives no frame."""
    _declare(meta, CLOCK_KEY,
             lambda: _frame(str(persona_prompt or ""), str(framed_prompt or "")), reader)


def declare_product_knowledge(meta: Any, text: str, *, reader: ValueReader) -> None:
    """Stamp the values of the product text injected this turn."""
    _declare(meta, PRODUCT_KNOWLEDGE_KEY, lambda: str(text or ""), reader)


def declare_opening_directive(meta: Any, text: str, *, reader: ValueReader) -> None:
    """Stamp the values of the directive that opened a turn. Call it ONLY on a turn the agent
    opens: this function does not check, and on any other turn it would make a source of a text the
    contact never saw."""
    _declare(meta, OPENING_DIRECTIVE_KEY, lambda: str(text or ""), reader)


def session_contact_lines(runner_state: Any) -> "tuple[str, ...]":
    """What the CONTACT wrote in the session's earlier turns: the first column of each transcript
    row, by position. Nothing is decided on a text prefix, which a reply could imitate."""
    rows = runner_state.get("transcript") if isinstance(runner_state, Mapping) else None
    return tuple(row[0] for row in (rows if isinstance(rows, list) else [])
                 if isinstance(row, (list, tuple)) and row and isinstance(row[0], str)
                 and row[0].strip())


def _stamped(meta: "Mapping[str, Any]", key: str) -> "tuple[str, ...]":
    """A list of texts on the metadata. Anything else reads as nothing declared."""
    raw = meta.get(key)
    return tuple(v for v in (raw if isinstance(raw, (list, tuple)) else ()) if isinstance(v, str))


def declared_texts(ctx: Any, *, contact: str, reader: ValueReader,
                   session: "Sequence[str]" = ()) -> "Iterable[tuple[str, str, bool]]":
    """What grounds a value with no tool call: ``(source class, text, is it read like a machine's)``.
    The clock is read from ``mk.EGO_CONTEXT`` alone: a line of that shape inside a memory or a
    message is third-party text, and not a clock."""
    raw = getattr(ctx, "metadata", None)
    meta: "Mapping[str, Any]" = raw if isinstance(raw, Mapping) else {}
    declared = [v for v in _stamped(meta, mk.PERSONA_DECLARED_VALUES) if v.strip()]
    rules = meta.get(mk.PERSONA_RULES)
    anchor = reader.clock_lines(str(meta.get(mk.EGO_CONTEXT) or ""))[0]
    clock = _stamped(meta, CLOCK_KEY) + ((anchor,) if anchor else ())
    for cls, texts in ((_PERSONA_CONFIG, declared),
                       (_PRODUCT_CONFIG, _stamped(meta, PRODUCT_KNOWLEDGE_KEY))):
        if texts:
            yield cls, "\n".join(texts), False
    if isinstance(rules, str) and rules.strip():
        yield _PRODUCT_CONFIG, rules, False
    if contact:
        yield _CONTACT, contact, True
    for line in session:
        yield _CONTACT_SESSION, line, True
    for cls, texts in ((_CLOCK, clock), (_OPENING_DIRECTIVE, _stamped(meta, OPENING_DIRECTIVE_KEY))):
        if texts:
            yield cls, "\n".join(texts), False


def live_sources(ctx: Any, *, contact: str, reader: ValueReader, executions: Executions,
                 session: "Sequence[str]" = (), scan: Optional[Scan] = None) -> "list[Source]":
    """This turn's sources, read off the live context: whole results, within the scan ceilings.

    The scan order is not the precedence. The small sources (:func:`declared_texts`) go first and
    the tool results last, so a flood of tool output spends the budget on itself and never on the
    configuration or on the contact's own words. A call whose ``ok`` is not ``True`` is no source."""
    scan = scan if scan is not None else reader.scan()
    out = [reader.source_from_text(cls, text, machine=machine, scan=scan) for cls, text, machine
           in declared_texts(ctx, contact=contact, reader=reader, session=session)]
    for call in executions(ctx):
        if getattr(call, "ok", False) is not True:
            continue
        name = str(getattr(call, "tool", "") or "")
        out.append(reader.source_from_text(_TOOL, str(getattr(call, "result", "") or ""),
                                           name=name, machine=True, scan=scan))
        if getattr(call, "side_effect", False) is True:
            out.append(reader.source_from_text(_TOOL, _args_text(getattr(call, "arguments", None)),
                                               name=name, machine=True, scan=scan))
    return out


def stamp_provenance(ctx: Any, reply: str, *, contact: str, reader: ValueReader,
                     executions: Executions, known_tools: "Collection[str]",
                     context_text: "Callable[[Mapping[str, Any]], str]",
                     runner_state: Any = None) -> None:
    """Leave on ``ctx.metadata`` the record of the reply the contact is about to read. A failure
    never reaches the turn: the record is then ``{"v": 1, "failed": True}``.

    ``contact`` is what the contact wrote this turn, ``""`` when the agent opened it.
    ``known_tools`` are the names of the tools the application offers.
    ``context_text`` answers with ALL the context the turn was given, on every carrier.
    ``runner_state`` is the session as the turn FOUND it, for the contact's earlier words."""
    meta = getattr(ctx, "metadata", None)
    if not isinstance(meta, dict):
        return
    try:
        scan = reader.scan()
        sources = live_sources(ctx, contact=str(contact or ""), reader=reader,
                               executions=executions, session=session_contact_lines(runner_state),
                               scan=scan)
        record = provenance(str(reply or ""), sources, reader=reader, known_tools=known_tools,
                            context=context_text(meta), scan=scan)
    except Exception as exc:  # noqa: BLE001 - a measurement never breaks the turn
        logger.warning("provenance_failed error=%s", type(exc).__name__)
        record = {"v": VERSION, "failed": True}
    meta[PROVENANCE_KEY] = record


# -- the record, read back -----------------------------------------------------------------------

def _mapping(value: Any) -> "Mapping[str, Any]":
    return value if isinstance(value, Mapping) else {}


def _count(value: Any) -> "Optional[int]":
    """A count that was made. ``None`` for anything else: nobody counted, which is not zero."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


_KIND_NAMES = frozenset({*KINDS, *(f"unit:{u}" for u in UNITS), "?"})


def _kinds(value: Any) -> "Optional[list[str]]":
    """One kind per value, ``"?"`` for one that is not of the alphabet. ``None`` when nobody looked."""
    if not isinstance(value, list):
        return None
    return [k if isinstance(k, str) and k in _KIND_NAMES else "?" for k in value]


def _named(tools: "Mapping[Any, Any]", known_tools: "Collection[str]") -> "dict[str, Optional[int]]":
    """The count of each known tool, and the sum of all the others under ``"?"``."""
    out: "dict[str, Optional[int]]" = {}
    for name, value in tools.items():
        label, count = _tool_label(name, known_tools), _count(value)
        before = out.get(label, 0)
        out[label] = None if count is None or before is None else before + count
    return out


def provenance_section(ctx: Any, *,
                       known_tools: "Collection[str]") -> "Optional[dict[str, Any]]":
    """The record as it may be stored: every field coerced to its closed alphabet. ``None`` when
    the check did not run on this turn, and in a field that is missing or cannot be read: a
    measurement that was not taken is never a zero."""
    raw = _mapping(getattr(ctx, "metadata", None)).get(PROVENANCE_KEY)
    if not isinstance(raw, Mapping):
        return None
    if raw.get("failed") is True:
        return {"v": VERSION, "failed": True}
    classes = _mapping(raw.get("sources"))
    return {"v": VERSION, "values": _count(raw.get("values")),
            "sourced": _count(raw.get("sourced")),
            "unsourced": _kinds(raw.get("unsourced")),
            "undecidable": _kinds(raw.get("undecidable")),
            "sources": {c: _count(classes.get(c)) for c in SOURCE_CLASSES},
            "tools": _named(raw["tools"], known_tools) if isinstance(raw.get("tools"), Mapping) else None,
            "multi_source": _count(raw.get("multi_source")),
            "in_context": _count(raw.get("in_context")),
            "scanned_bytes": _count(raw.get("scanned_bytes")),
            "capped": raw["capped"] if isinstance(raw.get("capped"), bool) else None}


# -- a stored turn -------------------------------------------------------------------------------

def _rows(block: Any, key: str) -> "list[Mapping[str, Any]]":
    rows = _mapping(block).get(key)
    return [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, Mapping)]


def _trace_sources(trace: "Mapping[str, Any]", reader: ValueReader,
                   scan: Scan) -> "Iterable[Source]":
    """Every tool row of a stored trace: ``ego.tools``, ``ego.discarded_tools``,
    ``consult.tools`` and ``judge.ledger[*].tools``.

    A row that says it failed is no source. One that does not say whether it did may have held any
    value, and it holds none here: it counts as a source that was cut, and so does a row whose
    ``truncated`` is not a boolean. The ledger's arguments are a string
    cut with no mark, so they are not read: the same call is in the other blocks."""
    whole = [*_rows(trace.get("ego"), "tools"), *_rows(trace.get("ego"), "discarded_tools"),
             *_rows(trace.get("consult"), "tools")]
    ledger = [row for attempt in _rows(trace.get("judge"), "ledger")
              for row in _rows(attempt, "tools")]
    for row, has_arguments in [*((r, True) for r in whole), *((r, False) for r in ledger)]:
        if row.get("ok") is False:
            continue
        name = str(row.get("tool") or "")
        if row.get("ok") is not True:
            yield Source(_TOOL, frozenset(), name=name, truncated=True)
            continue
        yield reader.source_from_text(_TOOL, str(row.get("result") or ""), name=name, machine=True,
                                      truncated=row.get("truncated") is not False, scan=scan)
        if has_arguments and row.get("side_effect") is True:
            yield reader.source_from_text(_TOOL, _args_text(row.get("args")), name=name,
                                          machine=True, scan=scan)


def provenance_from_trace(reply: str, trace: "Mapping[str, Any]", *, reader: ValueReader,
                          known_tools: "Collection[str]",
                          user_input: str = "", declared_values: "Sequence[str]" = (),
                          product_config: "Sequence[str]" = (),
                          session_inputs: "Sequence[str]" = (),
                          opening_directive: str = "") -> "dict[str, Any]":
    """The same record, from a STORED turn. What the trace does not hold comes in by name:
    ``declared_values``, the TEXTS of ``product_config``, the contact's earlier lines in
    ``session_inputs`` (never the replies) and the ``opening_directive`` of a turn the agent opened.

    The date comes from ``flags.today``. The time of the turn is not stored, so a clock time found
    nowhere is ``undecidable``, and ``in_context`` is ``None``."""
    stored = _mapping(trace)
    scan = reader.scan()
    sources: "list[Source]" = []
    declared = tuple(v for v in (declared_values or ()) if isinstance(v, str) and v.strip())
    if declared:
        sources.append(reader.source_of(_PERSONA_CONFIG, declared, scan=scan))

    def add(cls: str, text: Any, *, machine: bool) -> None:
        if isinstance(text, str) and text.strip():
            sources.append(reader.source_from_text(cls, text, machine=machine, scan=scan))

    for text in product_config or ():
        add(_PRODUCT_CONFIG, text, machine=False)
    if user_input:
        sources.append(reader.source_from_text(_CONTACT, user_input, machine=True, scan=scan))
    for line in session_inputs or ():
        add(_CONTACT_SESSION, line, machine=True)
    today = str(_mapping(stored.get("flags")).get("today") or "")
    if today:
        sources.append(reader.source_from_text(_CLOCK, today, machine=False, scan=scan))
    add(_OPENING_DIRECTIVE, opening_directive, machine=False)
    sources.extend(_trace_sources(stored, reader, scan))
    return provenance(reply, sources, reader=reader, known_tools=known_tools, context=None,
                      clock_known=False, scan=scan)
