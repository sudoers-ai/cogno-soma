"""Could the synchronous judge have left this clean read? Recorded, never acted on.

The policy this measures: a turn the anima judges with its ``readonly`` criteria leaves the
synchronous judge. The reply goes out checked by the deterministic nets alone, and a fixed share
of those turns is judged AFTERWARDS. Before a host turns such a policy on it wants to know what it
would have done to the turns it already runs. This module answers that from the turn's own ledger,
with the judge running exactly as before.

``would_skip``
    ``True`` when ATTEMPT 1 was judged by the ``readonly`` branch. That is the decision point: the
    skip is taken before the first verdict, so a later attempt cannot take it back. The branch is
    the anima's own answer, read off ``judge_attempts[0]["branch"]``; nothing here derives it
    again. How the turn ENDED is the wrong ruler, in the direction that matters most: an attempt 1
    that only read and was rejected, followed by an attempt 2 that wrote, ends as an execution,
    and under the policy its first reply would have shipped unjudged. ABSENT, never ``False``,
    when the ledger names no branch.

``sampled``
    Only beside ``would_skip=True``: would this read have been judged afterwards? Decided by a
    digest of the turn's own stored coordinate, so the same turn gives the same answer in any
    process on any day, and an auditor holding the row gets it again from the row's columns
    (:func:`turn_sample_key`). No clock, no random source and no ``hash()``, which is salted per
    process.

Two booleans and no text. The key may carry an identifier of the contact, so it is reduced to one
bit here and never logged.
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Optional

from cogno_anima.stages.superego import JUDGE_READONLY

from cogno_soma.pipeline import _JUDGE_BRANCHES     # the alphabet the ledger is written in

__all__ = ["JUDGE_SAMPLE_RATE", "judge_sampled", "shadow_fields", "turn_sample_key",
           "would_skip"]

#: The share of would-skip reads the policy would still judge, afterwards.
JUDGE_SAMPLE_RATE = 0.20
# The resolution of the sample: a rate is honoured to 1/10 000.
_BUCKETS = 10_000


def turn_sample_key(scope: str, session_id: str, turn_n: int, *,
                    session_uuid: "Callable[[str], str]") -> str:
    """The turn's stored coordinate, as the one string the sample is drawn from.

    ``session_uuid`` is the function that turns a live session id into the one your store keeps.
    It has to leave an id that already is a stored one alone: then the turn, which holds the live
    id, and an auditor, who holds the row, build the SAME key. Build the key once the coordinate
    is final. A store that renumbers a turn when it lands makes any earlier key disagree with the
    row."""
    # Formatted, not converted: this runs where the turn is saved, and an odd coordinate must not
    # be the reason a turn is lost.
    return f"{scope}\x1f{session_uuid(session_id)}\x1f{turn_n}"


def judge_sampled(key: str, rate: float = JUDGE_SAMPLE_RATE) -> bool:
    """Whether ``key`` falls in the sample: a pure function of its bytes (SHA-256 over UTF-8, the
    first 8 bytes as an unsigned integer, then bucketed)."""
    digest = hashlib.sha256(str(key).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % _BUCKETS < round(rate * _BUCKETS)


def would_skip(ledger: Any) -> Optional[bool]:
    """Was attempt 1 judged as a clean read? From ``ctx.metadata[mk.JUDGE_ATTEMPTS]``; ``None``
    when the ledger does not say."""
    if not isinstance(ledger, list) or not ledger or not isinstance(ledger[0], dict):
        return None
    branch = ledger[0].get("branch")
    if branch not in _JUDGE_BRANCHES:
        return None
    return branch == JUDGE_READONLY


def shadow_fields(ledger: Any, turn_key: Optional[str], *,
                  rate: float = JUDGE_SAMPLE_RATE) -> "dict[str, bool]":
    """The fields to store beside the turn: ``{}``, ``would_skip`` alone, or both. ``turn_key`` is
    ``None`` while the coordinate is not final. ``rate`` is :func:`judge_sampled`'s, and an auditor
    needs the one the row was written with. Never raises: a measurement is never the reason a
    record is lost."""
    try:
        skip = would_skip(ledger)
        if skip is None:
            return {}
        out = {"would_skip": skip}
        if skip and turn_key is not None:
            out["sampled"] = judge_sampled(turn_key, rate)
        return out
    except Exception:  # noqa: BLE001 — an unhashable branch, a key with no text: no measurement
        return {}
