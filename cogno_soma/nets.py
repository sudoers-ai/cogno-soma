"""The recording machinery for a family of anti-fabrication / repair *nets*: the declaration
shape and the counted record.

A *net* is one mechanism that (1) runs AFTER a turn already has a reply, (2) decides by a
deterministic predicate over that reply and/or the turn's execution trace that the turn asserted
something it cannot sustain, and (3) changes what the contact receives — it re-voices the reply,
re-steps the turn with a critique, or hands off to a human.

This module owns none of those predicates and declares none of those nets. It is the GENERIC
half: the :class:`Net` declaration shape, the closed ``READS``/``ACTIONS`` vocabularies a
declaration is validated against, the metadata keys the record lives under, and the recorders
and readers that stamp and count firings on a turn. The CATALOG — which nets exist, what each
reads, where each acts, the dispatch for rules that come from another package — belongs to the
application that uses this machinery, and is passed in as a ``registry``.

## The registry is always passed in

Every function that needs the catalog takes it as a required argument: :func:`record_net` and
:func:`record_suppressed` take the set of declared names, and :func:`net_for_rule` takes the net
registry AND the fallback net a foreign rule dispatches to. There is no library-side default and
there is no optional registry, on purpose. A missing registry would make :func:`net_for_rule`
send every rule to the fallback — a silent wrong assignment — and would switch the
undeclared-name WARNING off, which is exactly the signal the recorders exist to keep. The
application binds its catalog once; the library stays strict.

## The record is per TURN

:func:`record_net` stamps the live context object's ``metadata`` dict. A re-stepped turn builds a
FRESH context, so a net that fired on the first attempt would vanish the moment the re-step won.
:func:`carry_nets` folds a predecessor context's record forward into the surviving one so the net
that CAUSED the re-step is still counted; :func:`carry_suppressed` does the same for exemptions.
The fold is forward only (predecessor → successor).

## Firings and exemptions are counted apart

A net PREVENTED from firing by a declared exemption is not a firing, and folding the two into one
counter would make every rate over it meaningless. Exemptions are recorded under their own
metadata key (:data:`NETS_SUPPRESSED`) with :func:`record_suppressed`, against the application's
own closed set of exemption names.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Container

logger = logging.getLogger(__name__)

# Where the record lives on the turn. A plain ``list[str]`` of net NAMES in firing order:
# order is information (which net decided first), and the count is a ``Counter`` over it.
NETS_FIRED = "_nets_fired"

# A net PREVENTED from firing by a declared exemption is not a firing and is not a silence of its
# own choosing — it is the exemption doing its job. Recorded separately so a rate over either is
# meaningful: folding a firing and a non-firing into one counter makes both unreadable.
NETS_SUPPRESSED = "_nets_suppressed"

# ── the closed vocabularies ───────────────────────────────────────────────────────────
# What a net READS to decide. Closed because "what evidence does this rest on" is the first
# question asked of a net that fired wrongly, and a free-text answer cannot be grouped.
READS = ("reply", "trace", "session", "request", "config")

# What a net DOES. Closed, and it is the whole alphabet: a net either replaces the text the
# contact reads, re-runs the turn so the executor can produce the real answer, or brings in a
# human. A net that would need a fourth verb is not this family.
ACTIONS = ("revoice", "restep", "handoff")


@dataclass(frozen=True)
class Net:
    """One declared net: ``name · predicate · what it READS · action``, plus its sites.

    ``acts_at`` and ``records_at`` are ``module:function`` keys (a site may add a reason constant
    in brackets, because two different nets can act from inside the same function). They are NOT
    line numbers on purpose — a line number rots on the next edit, and a declaration can be
    resolved against the AST, so a renamed function fails loudly instead of pointing at the wrong
    code.

    ``records_at`` empty means *declared, not yet stamped*. The application decides whether to
    allow that and how to justify it; this shape only carries the fact.
    """

    name: str
    predicate: str
    reads: tuple[str, ...]
    action: str
    acts_at: tuple[str, ...]
    records_at: str = ""

    def __post_init__(self) -> None:
        if self.action not in ACTIONS:
            raise ValueError(f"net {self.name!r}: action {self.action!r} not in {ACTIONS}")
        unknown = [r for r in self.reads if r not in READS]
        if unknown or not self.reads:
            raise ValueError(f"net {self.name!r}: reads {unknown or '()'} not in {READS}")
        if not self.acts_at:
            raise ValueError(f"net {self.name!r}: a net with no action site is not a net")


def record_net(ctx: Any, name: str, registry: "Container[str]") -> None:
    """Record that ``name`` fired on this turn. Never raises, never decides anything.

    ``registry`` is the application's set of declared net names. A name that is NOT in it is
    recorded anyway and logged at WARNING: losing the signal would be the exact failure this
    module exists to remove. The registry is required and has no default — without it the
    undeclared-name check would silently pass every name.
    """
    try:
        if name not in registry:
            logger.warning("net_undeclared net=%s — recorded, but it is in no declaration", name)
        meta = getattr(ctx, "metadata", None)
        if not isinstance(meta, dict):
            return
        fired = meta.get(NETS_FIRED)
        if not isinstance(fired, list):
            fired = []
            meta[NETS_FIRED] = fired
        fired.append(str(name))
    except Exception:  # noqa: BLE001 — a counter must never cost a turn its reply
        logger.warning("net_record_failed net=%s", name)


def nets_fired(ctx: Any) -> "dict[str, int]":
    """How many times each net fired on this turn — the counted record for the trace.

    ``{}`` means "nothing fired", which on a healthy turn is the answer. It is not the same as
    "not recorded": a row written before this key existed has no ``nets`` key at all, and the
    reader can tell the two apart."""
    out: "dict[str, int]" = {}
    try:
        meta = getattr(ctx, "metadata", None) or {}
        for name in (meta.get(NETS_FIRED) or []):
            key = str(name)
            out[key] = out.get(key, 0) + 1
    except Exception:  # noqa: BLE001 — never raise: a reader of telemetry cannot cost a turn
        return {}
    return out


def carry_nets(prev: Any, nxt: Any) -> None:
    """Fold a re-stepped turn's PREDECESSOR net records into the surviving context.

    A re-step builds a FRESH context, so without this the net that CAUSED the re-step disappears
    from the count the moment the re-step wins — the survivor read as the turn."""
    try:
        before = list((getattr(prev, "metadata", None) or {}).get(NETS_FIRED) or [])
        if not before:
            return
        meta = getattr(nxt, "metadata", None)
        if not isinstance(meta, dict):
            return
        meta[NETS_FIRED] = before + list(meta.get(NETS_FIRED) or [])
    except Exception:  # noqa: BLE001 — folding telemetry never breaks a turn
        logger.warning("net_carry_failed")


def record_suppressed(ctx: Any, name: str, registry: "Container[str]") -> None:
    """Record that a declared exemption kept a net from firing on this turn. Never raises, never
    decides anything.

    The twin of :func:`record_net` for the exemptions: ``registry`` is the application's set of
    declared exemption names, required and without a default, and an UNDECLARED name is recorded
    anyway and logged at WARNING — losing the signal is the failure this counting exists to
    remove."""
    try:
        if name not in registry:
            logger.warning("suppression_undeclared suppression=%s — recorded, but it is in no "
                           "declaration", name)
        meta = getattr(ctx, "metadata", None)
        if not isinstance(meta, dict):
            return
        done = meta.get(NETS_SUPPRESSED)
        if not isinstance(done, list):
            done = []
            meta[NETS_SUPPRESSED] = done
        done.append(str(name))
    except Exception:  # noqa: BLE001 — a counter must never cost a turn its reply
        logger.warning("suppression_record_failed suppression=%s", name)


def nets_suppressed(ctx: Any) -> "dict[str, int]":
    """How many times each declared exemption kept a net quiet on this turn — the counted record
    for the trace.

    Same contract as :func:`nets_fired`: ``{}`` means nothing was exempted, an ABSENT key means
    the row predates this."""
    out: "dict[str, int]" = {}
    try:
        meta = getattr(ctx, "metadata", None) or {}
        for name in (meta.get(NETS_SUPPRESSED) or []):
            key = str(name)
            out[key] = out.get(key, 0) + 1
    except Exception:  # noqa: BLE001 — same contract as nets_fired: never raise
        return {}
    return out


def carry_suppressed(prev: Any, nxt: Any) -> None:
    """Fold a re-stepped turn's PREDECESSOR exemption records forward — the twin of
    :func:`carry_nets`, for the same reason: a re-step builds a FRESH context and the exemption
    counted on the predecessor would vanish the moment the re-step wins."""
    try:
        before = list((getattr(prev, "metadata", None) or {}).get(NETS_SUPPRESSED) or [])
        if not before:
            return
        meta = getattr(nxt, "metadata", None)
        if not isinstance(meta, dict):
            return
        meta[NETS_SUPPRESSED] = before + list(meta.get(NETS_SUPPRESSED) or [])
    except Exception:  # noqa: BLE001 — folding telemetry never breaks a turn
        logger.warning("suppression_carry_failed")


def net_for_rule(rule: str, registry: "Container[str]", vertical_backstop: str) -> str:
    """Which declared net a grounding verdict's ``rule`` belongs to.

    A rule the application itself declares (``rule in registry``) is its own net; anything else
    came from another package and dispatches to ``vertical_backstop``, the one bridged net. Both
    ``registry`` and ``vertical_backstop`` are required and have no default: without the registry
    every rule would be sent to the fallback — the silent wrong assignment this seam exists to
    prevent."""
    return rule if rule in registry else vertical_backstop
