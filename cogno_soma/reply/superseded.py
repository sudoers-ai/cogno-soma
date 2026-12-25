"""A miss the same turn RESOLVED is not told to the contact.

The executor looks something up by a name, the tool answers "no such name", and the executor calls
again with the right one and gets its answer. The first result still says to report the miss, and
the voice does: it opens with a name that does not exist. That is right when the contact wrote
the name, because they have to learn that it matched nothing. It is wrong when the name is an
artefact of the turn, a translation of what they wrote.

:func:`scrub_superseded_misses` takes the miss line out of a result only when ALL of these hold:

1. the name that missed is NOT in the contact's own message;
2. a LATER call of the same tool, this turn, succeeded and reports no miss;
3. the name that call used IS in the contact's message.

Anything else leaves the result as it was, and the miss is told. Only the line goes, never the
listing under it.

**The record keeps what the tool RETURNED.** The cleaned text is for the voice alone, so the original
is put aside on the record and :func:`restore_superseded_originals` puts it back once the voice has
written. A turn that dies in between is still audited right: :func:`superseded_original` reads the
original off the record.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence

from cogno_soma.reply.protocols import Executions, Fold

logger = logging.getLogger(__name__)

__all__ = ["MissReader", "SUPERSEDED_MISS_KEY", "restore_superseded_originals",
           "scrub_superseded_misses", "superseded_original"]

#: ``ctx.metadata``: how many lines were kept from the voice. Never the name.
SUPERSEDED_MISS_KEY = "superseded_miss_suppressed"

# In the record's ``__dict__``, so that a model that serialises its declared fields never writes it.
_ORIGINAL_STASH = "_superseded_original_result"


@dataclass(frozen=True)
class MissReader:
    """How one family of tools reports a name that matched nothing.

    ``parse(result)`` is ``(the name asked, the names there are)`` when the result carries the miss
    line, ``None`` otherwise. ``line(asked, known)`` writes that line again, byte for byte, so that
    it can be found. ``argument`` is the call argument that carries the name."""

    parse: "Callable[[Any], Optional[tuple[str, Sequence[str]]]]"
    line: "Callable[[str, Sequence[str]], str]"
    argument: str


def superseded_original(record: Any) -> "Optional[str]":
    """What the tool RETURNED, for a record this module cleaned. ``None`` for any other."""
    original = getattr(record, "__dict__", {}).get(_ORIGINAL_STASH)
    return original if isinstance(original, str) else None


def restore_superseded_originals(ctx: Any, *, executions: Executions) -> int:
    """Put back what the tools returned. Call it once the voice has written, before anything else
    reads the results. Returns how many records changed; a second call changes none."""
    restored = 0
    try:
        for record in executions(ctx):
            original = superseded_original(record)
            if original is not None and str(getattr(record, "result", "") or "") != original:
                record.result = original
                restored += 1
    except Exception as exc:  # noqa: BLE001 - the audit reads the original off the record
        logger.debug("superseded_restore_failed error=%s", type(exc).__name__)
    return restored


def _answered_the_contact(record: Any, argument: str, said: str, fold: Fold) -> "Optional[bool]":
    """For a call with no miss: did it answer about a name the contact wrote? ``None`` for a
    failed call or another name, which say nothing. ``False`` for a name that is not a text: the
    call cannot be read, and what came after it does not count either."""
    if not bool(getattr(record, "ok", False)):
        return None
    arguments = getattr(record, "arguments", None)
    name = arguments.get(argument) if isinstance(arguments, dict) else None
    if name is not None and not isinstance(name, str):
        return False
    used = fold(name)
    return True if used and used in said else None


def _scrub(record: Any, line: str) -> bool:
    before = str(getattr(record, "result", "") or "")
    after = before.replace(line, "", 1).lstrip("\n")
    if after == before:
        return False
    record.__dict__[_ORIGINAL_STASH] = before      # first the original, then the change
    record.result = after
    return True


def scrub_superseded_misses(ctx: Any, *, executions: Executions, misses: MissReader,
                            fold: Fold) -> int:
    """Take the superseded miss lines out of this turn's results. Call it before the judge and
    the voice read them. Returns how many went. Never raises: what cannot be read is left as it
    is, and the miss is told."""
    scrubbed = 0
    try:
        records = list(executions(ctx))
        said = fold(getattr(ctx, "user_input", "") or "")
    except Exception as exc:  # noqa: BLE001
        logger.debug("superseded_turn_unreadable error=%s", type(exc).__name__)
        return 0
    resolved: "dict[str, bool]" = {}               # per tool, the nearest LATER call that says
    for record in reversed(records):
        try:
            tool = str(getattr(record, "tool", "") or "")
            miss = misses.parse(getattr(record, "result", None))
            if miss is None:
                answered = _answered_the_contact(record, misses.argument, said, fold)
                if answered is not None:
                    resolved[tool] = answered
            elif (miss[0] and fold(miss[0]) not in said and resolved.get(tool) is True
                    and _scrub(record, misses.line(miss[0], miss[1]))):
                scrubbed += 1
        except Exception as exc:  # noqa: BLE001 - one odd record leaves the others alone
            logger.debug("superseded_record_unreadable error=%s", type(exc).__name__)
    if scrubbed and isinstance(getattr(ctx, "metadata", None), dict):
        ctx.metadata[SUPERSEDED_MISS_KEY] = scrubbed + int(
            ctx.metadata.get(SUPERSEDED_MISS_KEY, 0) or 0)
        logger.info("superseded_miss_suppressed count=%d", scrubbed)
    return scrubbed
