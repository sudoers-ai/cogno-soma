"""The record of which rule read a short message.

"Sim", "o 12" and "pode mandar" are read by many rules, each with something of its own pending. When a
short message goes the wrong way, the trace has to say what was pending when it arrived and which rule
took it. This is that record: closed names, never the message.

* **facts**: what was pending when the turn began. That a fact was there does not say the message
  answered it.
* **lexicon_path** and **verdict**: the FIRST rule that did something with the message, and what. A
  hold merely carried is the weakest answer and yields to any other. When no rule of yours acted, what
  the pipeline did is read off the context at the end: a route armed by a fact, the message read as
  small talk with no executor (:data:`PATH_NER_SOCIAL`), or :data:`PATH_NONE`.

The names are yours (:class:`ShortReplyTable`). The turn stamps the record (:func:`stamp`), a hook that
finds out later adds to it (:func:`note_later`), and the trace reads it (:func:`trace_section`).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Any, Collection, Iterable, Mapping, Optional, Sequence

from cogno_anima import metakeys as mk

from cogno_soma.holds.decision import HOLD_CARRY, HOLD_DROP, HOLD_RELEASE
from cogno_soma.holds.nothing_held import EXECUTOR_ROUTE_TRACE_KEY, executor_route_trace_section

__all__ = ["BLOCK", "FACT_HOLD", "PATH_HOLD", "PATH_NER_SOCIAL", "PATH_NONE", "SHORT_MAX_CHARS",
           "SHORT_MAX_WORDS", "ShortReplyTable", "TRACE_KEY", "VERDICT_EXECUTOR",
           "VERDICT_EXECUTOR_ROUTE", "VERDICT_STOPPED", "VERDICT_VOICE_ONLY", "is_short", "note_later",
           "pending_facts", "stamp", "trace_section"]

#: ``ctx.metadata``: the raw stamp. ``BLOCK`` is the trace block's name.
TRACE_KEY = "_short_reply"
BLOCK = "short_reply"

#: A message is SHORT with at most this many words, or at most this many characters.
SHORT_MAX_WORDS = 6
SHORT_MAX_CHARS = 40

#: The fact and the path of a live hold.
FACT_HOLD = PATH_HOLD = "hold"
PATH_NER_SOCIAL = "ner_social"
PATH_NONE = "none"
VERDICT_EXECUTOR_ROUTE = "executor_route"
VERDICT_EXECUTOR = "executor"
VERDICT_VOICE_ONLY = "voice_only"
VERDICT_STOPPED = "stopped"

_WEAK = (PATH_HOLD, HOLD_CARRY)
_NOBODY = ("", "")


@dataclass(frozen=True)
class ShortReplyTable:
    """The closed names of your record. ``facts`` is every fact, in the order the trace writes them,
    :data:`FACT_HOLD` among them. ``paths`` maps each rule of yours to the verdicts it may have.
    ``routes`` are the facts that send a turn to the executor (the ``table`` of
    :func:`~cogno_soma.holds.nothing_held.executor_route_fact`), each a path by itself."""

    facts: "Sequence[str]"
    paths: "Mapping[str, Collection[str]]"
    routes: "Sequence[str]"

    def __post_init__(self) -> None:
        if FACT_HOLD not in self.facts:
            raise ValueError("facts must have FACT_HOLD")
        if {PATH_HOLD, PATH_NER_SOCIAL, PATH_NONE, *self.routes} & set(self.paths):
            raise ValueError("paths redefines a path that is not yours")

    @cached_property
    def verdicts(self) -> "dict[str, tuple[str, ...]]":
        """Every path and the verdicts it may have. A pair outside it is not a record."""
        return {**{path: tuple(v) for path, v in self.paths.items()},
                PATH_HOLD: (HOLD_RELEASE, HOLD_CARRY, HOLD_DROP),
                **{fact: (VERDICT_EXECUTOR_ROUTE,) for fact in self.routes},
                PATH_NER_SOCIAL: (VERDICT_VOICE_ONLY,),
                PATH_NONE: (VERDICT_EXECUTOR, VERDICT_VOICE_ONLY, VERDICT_STOPPED)}

    def known(self, acted: "Iterable[Any]") -> "list[tuple[str, str]]":
        """The ``(path, verdict)`` pairs of ``acted`` that are in :attr:`verdicts`, in order."""
        return [(path, verdict) for path, verdict in acted if verdict in self.verdicts.get(path, ())]


def is_short(text: object) -> bool:
    """Is this message short? An empty one is not a reply."""
    said = str(text or "").strip()
    return bool(said) and (len(said) <= SHORT_MAX_CHARS or len(said.split()) <= SHORT_MAX_WORDS)


def stamp(text: object, *, table: ShortReplyTable, agent_opened: bool, facts: "Mapping[str, object]",
          acted: "Iterable[tuple[str, str]]") -> "Optional[dict[str, Any]]":
    """The raw stamp of this turn, or ``None`` when the message is not short or the agent opened the turn.

    ``facts`` maps names of ``table.facts`` to what the state had; only their truth is kept. ``acted``
    has the ``(path, verdict)`` of every rule that did something with the message, in the order your
    turn applies them. A pair outside the table is dropped, and so is a hold's when none was live."""
    if agent_opened or not is_short(text):
        return None
    pending = [name for name in table.facts if facts.get(name)]
    rules = [a for a in table.known(acted) if a[0] != PATH_HOLD or FACT_HOLD in pending]
    path, verdict = next((a for a in rules if a != _WEAK), rules[0] if rules else _NOBODY)
    return {"facts": pending, "path": path, "verdict": verdict}


def _raw(metadata: object) -> "Optional[Mapping[str, Any]]":
    raw = metadata.get(TRACE_KEY) if isinstance(metadata, Mapping) else None
    return raw if isinstance(raw, Mapping) and isinstance(raw.get("facts"), list) else None


def _later(raw: "Mapping[str, Any]", key: str) -> "list[Any]":
    found = raw.get(key)
    return found if isinstance(found, list) else []


def note_later(metadata: object, *, fact: str = "", acted: "Optional[tuple[str, str]]" = None) -> None:
    """A hook that runs after :func:`stamp` adds what it found: a ``fact`` that was pending, and the
    ``(path, verdict)`` it reached. Nothing happens on a turn with no stamp."""
    raw = _raw(metadata)
    if isinstance(raw, dict):
        if fact:
            raw["later_facts"] = [*_later(raw, "later_facts"), fact]
        if acted is not None:
            raw["later_acted"] = [*_later(raw, "later_acted"), tuple(acted)]


def pending_facts(metadata: object) -> "Optional[list[str]]":
    """What was pending when this turn began, the later facts included. ``[]`` is "nothing was", and
    ``None`` is "nobody recorded it". A name outside the table counts: it is still something pending."""
    raw = _raw(metadata)
    return None if raw is None else [str(n) for n in (*raw["facts"], *_later(raw, "later_facts"))]


def trace_section(ctx: Any, *, table: ShortReplyTable,
                  acted_later: "Iterable[tuple[str, str]]" = ()) -> "dict[str, Any]":
    """The trace block, or ``{}``: ``facts``, ``lexicon_path``, ``verdict`` and ``ego_confirmed``. Only
    names of the table. ``acted_later`` has the pairs you read off the finished context; they come after
    those of :func:`note_later`. Never raises: a record never costs the trace its row."""
    try:
        metadata = getattr(ctx, "metadata", None)
        raw = _raw(metadata)
        if raw is None or not isinstance(metadata, Mapping):
            return {}
        pending = {*map(str, raw["facts"]), *map(str, _later(raw, "later_facts"))}
        first = next(iter(table.known([(raw.get("path"), raw.get("verdict"))])), _NOBODY)
        if first in (_NOBODY, _WEAK):
            later = _after_the_pipeline(ctx, metadata, table,
                                        [*_later(raw, "later_acted"), *acted_later])
            if first == _NOBODY or later[0] != PATH_NONE:
                first = later
        return {"facts": [name for name in table.facts if name in pending], "lexicon_path": first[0],
                "verdict": first[1], "ego_confirmed": bool(metadata.get(mk.EGO_CONFIRMED))}
    except Exception:      # noqa: BLE001 — see the docstring
        return {}


def _after_the_pipeline(ctx: Any, metadata: "Mapping[str, Any]", table: ShortReplyTable,
                        acted: "list[Any]") -> "tuple[str, str]":
    """What took the message when none of your rules had."""
    route = executor_route_trace_section(metadata.get(EXECUTOR_ROUTE_TRACE_KEY), table=table.routes)
    if route:
        return str(route["fact"]), VERDICT_EXECUTOR_ROUTE
    known = table.known(acted)
    if known:
        return known[0]
    if getattr(ctx, "ego_result", None) is not None:
        return PATH_NONE, VERDICT_EXECUTOR
    if getattr(ctx, "superego_result", None) is None:
        return PATH_NONE, VERDICT_STOPPED
    social = getattr(getattr(ctx, "intent", None), "intent_class", "") == "SOCIAL"
    return (PATH_NER_SOCIAL if social else PATH_NONE), VERDICT_VOICE_ONLY
