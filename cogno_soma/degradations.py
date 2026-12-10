"""The recording machinery for "the turn lost an ENRICHER and answered anyway": the declaration
shape, the per-turn sink, and the counted record.

A *degradation* is one thing a turn merely **consults** — a cache, a recall, a telemetry sink —
that was unavailable, and whose absence the turn carried on WITHOUT. It is the twin of
:mod:`cogno_soma.nets` and deliberately not a member of it: a net JUDGES a claim the reply cannot
sustain and CHANGES what the contact reads; a degradation judges nothing and changes nothing the
contact reads. Folding the two would put "the answer was wrong" and "the answer had less colour"
in one counter, and a rate over that counter would mean nothing.

This module owns none of the enrichers and declares none of the degradations. It is the GENERIC
half: the :class:`Degradation` declaration shape, the metadata key the record lives under, the
per-turn sink, and the recorder and reader. The CATALOG — which degradations exist, what each
falls back to, which sites still cost the contact their turn — belongs to the application and is
passed in as a ``registry``.

The line the application is expected to draw, inherited as a precedent rather than invented here:

    losing the thing that PRODUCES the answer must be loud;
    losing a thing that MEASURES or ENRICHES it must be recorded AS AN ABSENCE,
    and never substituted with a default that reads as a measured value.

## Why the sink is a PRE-PLACED list reached by a contextvar

Two facts decide the shape, and neither is a preference.

*The sink must be per TURN, and the enrichers are shared per PROCESS.* An interceptor or a cache
is built once and serves every concurrent turn, so the record cannot live on it. A contextvar
answers exactly this — a per-turn ambient fact that every layer needs and no signature carries —
and each turn is its own asyncio Task, so each gets its own copy.

*The list is PRE-PLACED, not stamped from inside.* A turn's metadata is copied shallowly on the
way into the pipeline, so a container the caller put there is the same object all the way down,
while a key stamped from inside never comes back. The caller puts the sink into the turn metadata
before the pipeline; every later append lands in ``ctx.metadata`` for free, on the original turn
AND on a repair's re-step (which shallow-copies the meta and therefore shares the list). That is
why there is no ``carry_degradations`` twin of ``nets.carry_nets``: this record is per-turn by
CONSTRUCTION.

## The field redaction

:func:`record_degradation` emits a log line that carries the ``key=value`` fields the caller
passed. A value is emitted verbatim only when it is an ``int``/``float``/``bool`` or a ``str`` of
a closed alphabet (letters, digits, ``_ . : -``, at most 64 characters); anything else is
replaced by ``<redacted:TYPE>``. The line is read by neighbours of a health endpoint and by
alerts, and a free-text value could carry a tenant, a document or a DSN with a password — so the
caller passes a class name, a closed token or an id, and the shape is enforced in code, not only
asked for in a docstring.
"""

from __future__ import annotations

import contextvars
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Container, Iterator, List, Optional

logger = logging.getLogger(__name__)

#: Where the record lives on the turn — a plain ``list[str]`` of degradation NAMES in the order
#: they happened. Order is information (the cache misses BEFORE the recall does), and the count
#: is a ``Counter`` over it. Same shape, and for the same reasons, as ``nets.NETS_FIRED``.
DEGRADED_KEY = "_degradations"

#: The closed alphabet a ``str`` field value must match in full to be logged verbatim. Anything
#: else is redacted. Letters, digits, ``_ . : -`` only — enough for a class name, a token or an
#: id, and not for a sentence, a path or a secret. ``{0,64}`` admits the empty string.
_FIELD_ALPHABET = re.compile(r"[A-Za-z0-9_.:-]{0,64}\Z")


@dataclass(frozen=True)
class Degradation:
    """One declared degradation: ``name · what was LOST · what the turn used INSTEAD · site``.

    ``instead`` is the load-bearing field and the reason this is a declaration rather than a bare
    string constant. A degradation is only legitimate when the value it falls back to is one the
    code already knows how to produce — a cache is allowed to miss, and an empty recall is exactly
    what a deployment with no memory wired has always passed. A fallback that is not already a
    legal value is not a degradation, it is an invention, and it does not belong in this family.

    ``records_at`` holds ``module:function`` keys, never line numbers: a line rots on the next
    edit and a declaration can be resolved against the AST, so a renamed function fails loudly
    instead of pointing at the wrong code. It is a TUPLE because one degradation can have two
    sites — a cache that cannot be read and a cache that cannot be written are the same outage,
    and splitting the token would make an operator add two numbers to get the one they wanted.
    """

    name: str
    lost: str
    instead: str
    records_at: "tuple[str, ...]"

    def __post_init__(self) -> None:
        if not self.name or ":" not in self.name:
            raise ValueError(f"degradation {self.name!r}: the name is a '<what>:<state>' token")
        if not self.instead:
            raise ValueError(
                f"degradation {self.name!r}: a degradation with no fallback VALUE is not a "
                "degradation — see the Degradation docstring")
        if not self.records_at or any(":" not in k for k in self.records_at):
            raise ValueError(f"degradation {self.name!r}: records_at are 'module:function'")


# ── the per-turn sink ─────────────────────────────────────────────────────────────────
# One contextvar, for the reason the module docstring gives, and DEFAULTING TO NONE rather than
# to a list: a module-level default list would be shared by every turn that never bound one,
# which is a slow leak wearing the shape of a record. The label is only a label.
_sink: contextvars.ContextVar["Optional[List[str]]"] = contextvars.ContextVar(
    "cogno_soma_degradations", default=None)


def new_sink() -> "List[str]":
    """A fresh per-turn sink. The CALLER pre-places it (see the module docstring)."""
    return []


@contextmanager
def turn_degradations(sink: "List[str]") -> "Iterator[List[str]]":
    """Bind ``sink`` as the ambient record for the duration of one turn.

    Reset on exit, always — a sink that outlived its turn would file the next contact's turn under
    the previous one's outage, which is worse than not recording at all.
    """
    token = _sink.set(sink)
    try:
        yield sink
    finally:
        _sink.reset(token)


def current_sink() -> "Optional[List[str]]":
    """The sink bound to THIS turn, or ``None`` when nobody bound one.

    ``None`` and ``[]`` are different answers and the caller must keep them apart: ``[]`` is
    *this turn degraded nothing*, ``None`` is *nothing was watching*. The caller stamps the
    returned list — the object, not a copy — into the turn's metadata, so every later append
    lands on ``ctx.metadata`` for free (see the module docstring on pre-placement).
    """
    return _sink.get()


def _redacted(value: "Any") -> "Any":
    """A field value as it may appear on a log line: itself when it is a number, a boolean, or a
    string of the closed alphabet; otherwise ``<redacted:TYPE>`` with its type name. See the
    module docstring on why the line may not carry free text."""
    if isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str) and _FIELD_ALPHABET.match(value):
        return value
    return f"<redacted:{type(value).__name__}>"


def record_degradation(name: str, registry: "Container[str]", *,
                       log: "Optional[logging.Logger]" = None, event: str = "",
                       **fields: "Any") -> None:
    """Record that ``name`` degraded on this turn, and say so on a log line. Never raises.

    ``registry`` is the application's set of declared degradation names, required and without a
    default: an UNDECLARED name is recorded anyway and warned about — losing the signal would be
    the exact failure this module exists to remove — and without the registry that check would
    silently pass every name.

    With no sink bound (a unit test calling an interceptor directly, a bench) nothing is stored
    and the caller's own log line still happens. The absence of a sink is not an error: it means
    nobody asked for the durable half.

    ``event`` is OPTIONAL and its absence means *the caller already wrote the line*. Emitting a
    second line for a caller that logs its own would make one outage read as two, which is the
    counting defect this module exists to remove, one level up.

    Each value in ``fields`` is passed through the closed-alphabet redaction before it reaches the
    line (see :func:`_redacted` and the module docstring).
    """
    try:
        if name not in registry:
            logger.warning("degradation_undeclared name=%s — recorded, but it is in no "
                           "declaration", name)
        sink = _sink.get()
        if sink is not None:
            sink.append(str(name))
        if event:
            (log or logger).warning(
                "event=%s degraded=%s %s", event, name,
                " ".join(f"{k}={_redacted(v)}" for k, v in fields.items()))
    except Exception:  # noqa: BLE001 — a recorder must never cost a turn its reply
        logger.warning("degradation_record_failed name=%s", name)


def degradations_recorded(ctx: "Any") -> "dict[str, int]":
    """How many times each enricher degraded on this turn — the counted record for the trace.

    ``{}`` means "nothing degraded", which on a healthy turn is the answer. It is not the same as
    "not recorded": a row written before this key existed has no ``degraded`` key at all, and the
    reader can tell the two apart. Never raises — same contract as ``nets.nets_fired``.
    """
    out: "dict[str, int]" = {}
    try:
        meta = getattr(ctx, "metadata", None) or {}
        for name in (meta.get(DEGRADED_KEY) or []):
            key = str(name)
            out[key] = out.get(key, 0) + 1
    except Exception:  # noqa: BLE001 — never raise: a reader of telemetry cannot cost a turn
        return {}
    return out
