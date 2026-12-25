"""Whether THIS turn asks a second agent before it answers.

An agent uses another in two ways, and what tells them apart is how long it lasts. A HANDOVER gives
the conversation away, from the next turn on. A CONSULT happens inside one turn: the first agent
asks, reads the answer and replies itself, and the contact never changes hands.

This module is the decision. It does not run the second agent. Three rules come before the question
of whom to ask, in the order of what they cost:

* the deployment turned consults on;
* the turn is not a repeat of the same message (:func:`is_restep`). A repair is the system correcting
  itself, not the contact asking again, and two consults in one turn leave two records of what
  grounds the reply;
* the message does not carry sensitive data: a second agent is one more place for it to go.

Run what comes out READ-ONLY (``mk.EGO_READONLY``). An agent that cannot write cannot hold a write
for confirmation either, and a proposal held inside a consult is one the contact is never shown.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Collection, Mapping

from cogno_anima import metakeys as mk

from cogno_soma.dialogue._reading import required_names, text

__all__ = ["NOT_ENTITLED", "NOT_RUN_REASONS", "NOT_VIABLE", "ConsultPlan", "is_restep",
           "plan_consult", "refused_levels", "withheld_for_plan"]

logger = logging.getLogger(__name__)

#: This turn cannot have a consult: it is a repeat, it carries sensitive data, or it could not be
#: decided.
NOT_VIABLE = "not_viable"
#: There is somebody to ask, and this contact's plan does not include them. A fact about price, kept
#: apart from the others so that it can be counted.
NOT_ENTITLED = "not_entitled"
NOT_RUN_REASONS: "tuple[str, ...]" = (NOT_VIABLE, NOT_ENTITLED)

#: The risk levels of ``cogno-anima`` (its ``PII_RISK_LEVELS``), from the lowest to the highest.
_LEVELS: "tuple[str, ...]" = ("NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL")


@dataclass(frozen=True)
class ConsultPlan:
    """Whom to consult and on which domain, or nobody.

    ``not_run_reason`` is one of :data:`NOT_RUN_REASONS`, only when the turn reached the decision and
    the answer was no. ``""`` with no ``specialist`` is a turn on which the question was not asked,
    or had no candidate."""

    specialist: str = ""
    domain: str = ""
    not_run_reason: str = ""

    @property
    def runs(self) -> bool:
        return bool(self.specialist)

    def as_metadata(self) -> "dict[str, str]":
        """The scalars of the DECISION, for a trace. What the consult found travels as an
        ``EgoResult`` in ``ctx.consult_result`` and never here: metadata is read by whatever
        persists or logs it, and the results of a tool are the contact's data."""
        return {"domain": self.domain, "not_run_reason": self.not_run_reason}


def is_restep(metadata: Any, *, keys: "Collection[str]" = ()) -> bool:
    """Is this turn a REPEAT of a message that was already run?

    ``mk.VOICE_CORRECTION`` says so, and so does any of ``keys``, the host's own marks of a repair.
    Whatever counts a message once (a consult, a contact's emotional average) asks this and not its
    own version of it. Something that is no mapping carries no mark: ``False``. ``ValueError`` when
    ``keys`` is no collection of names."""
    return isinstance(metadata, Mapping) and any(
        metadata.get(key) for key in {mk.VOICE_CORRECTION, *required_names(keys, "keys")})


def refused_levels(levels: "Collection[str]") -> "frozenset[str]":
    """The risk levels refused by a host that names ``levels``: those, and every one ABOVE the lowest
    of them. Whoever refuses ``HIGH`` refuses ``CRITICAL`` too, named or not.

    ``ValueError`` for a name that is no level, and for something that is no collection of names. A
    misspelled level would refuse nothing, and nobody would know. :func:`plan_consult` reads its
    ``refused_pii`` through here. A host that keeps the result of this call in a constant hears of a
    wrong name when it starts. Naming none gives none, which :func:`plan_consult` takes as every turn
    refused."""
    named = {name.strip().upper() for name in required_names(levels, "refused_pii")}
    if not named.issubset(_LEVELS):
        raise ValueError(f"refused_pii: names out of {list(_LEVELS)}")
    return frozenset(_LEVELS[min(map(_LEVELS.index, named)):]) if named else frozenset()


def plan_consult(*, armed: Any, metadata: Any, pii_risk: Any, refused_pii: "Collection[str]",
                 decide: "Callable[[], Any]", restep_keys: "Collection[str]" = (),
                 unknown_pii_ok: bool = False) -> ConsultPlan:
    """The candidate this turn would consult, or why there is none.

    ``armed`` is the deployment's switch, already read. Only the literal ``True`` is on.

    ``decide()`` is the host's own answer to "which persona owns the domain of this request", the one
    its handover uses. It is called last, and only when nothing before it refused. What it returns is
    read by attribute: ``target``, ``domain``, and ``kept``, truthy when the first agent keeps the
    request to itself. ``None`` is "no candidate". If it raises, nobody is consulted.

    ``refused_pii`` names the lowest risk level that ends the question; every level above it does too
    (:func:`refused_levels`, which raises ``ValueError`` for a name that is no level, with the switch
    on or off). Naming none refuses every turn. A risk that is missing, or is no level, was not
    measured and refuses too; ``unknown_pii_ok=True`` lets those through, and a message nobody
    classified then reaches the second agent.

    Whether the candidate may serve this contact is NOT asked here: that takes the host's stores, and
    is worth asking for one candidate and not for all. :func:`withheld_for_plan` records a no."""
    refused = refused_levels(refused_pii)
    if armed is not True:
        return ConsultPlan()
    if (not isinstance(metadata, Mapping) or is_restep(metadata, keys=restep_keys)
            or _pii_refused(pii_risk, refused, unknown_pii_ok)):
        return ConsultPlan(not_run_reason=NOT_VIABLE)
    try:
        decision = decide()
    except Exception as exc:      # noqa: BLE001 - a second agent is an extra; the turn goes on
        logger.warning("consult_undecided error=%s", type(exc).__name__)
        return ConsultPlan(not_run_reason=NOT_VIABLE)
    target = text(getattr(decision, "target", "")).strip()
    if not target or getattr(decision, "kept", None):
        return ConsultPlan()
    return ConsultPlan(specialist=target, domain=text(getattr(decision, "domain", "")))


def _pii_refused(risk: Any, refused: "frozenset[str]", unknown_ok: Any) -> bool:
    if not refused:
        return True
    level = risk.strip().upper() if isinstance(risk, str) else ""
    return level in refused if level in _LEVELS else unknown_ok is not True


def withheld_for_plan(plan: ConsultPlan) -> ConsultPlan:
    """There was a candidate, and this contact's plan does not include them."""
    return ConsultPlan(domain=plan.domain, not_run_reason=NOT_ENTITLED)
