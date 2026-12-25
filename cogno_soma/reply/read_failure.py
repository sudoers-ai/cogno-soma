"""A reply that opens with "I could not read it" over reads that ALL came back.

A contact asks for an aggregate ("the overview"). No tool is called that, so several reads answer it
between them. When the judge then rejects the draft for something else, the voice that writes the
last reply may open by saying that the overview could not be read, and go on to say what was read.
The opening is false, and it is the first thing the contact sees.

:func:`drop_false_opening` takes that ONE sentence out, and leaves the rest byte for byte, when all
of these hold:

* the correction loop ended on a rejection, and the voice wrote the reply;
* the turn read something and NO call failed (``cogno_anima.types.read_succeeded_this_turn``).
  Beside a failed call the sentence may be true;
* the reply OPENS with a sentence that says a read failed (:func:`split_opening`);
* the object of that sentence is the aggregate itself and it closes the sentence. "I could not read
  the payments" over eight good reads, none of them the payments, is a true limit, and it stays.
  Which words name an aggregate is the application's: ``aggregate`` is matched against the folded
  opening.

A reply that was only that sentence stays as it is: something true with nothing under it is better
than nothing.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

from cogno_anima.types import read_succeeded_this_turn

from cogno_soma.reply._passages import passages
from cogno_soma.reply.protocols import Fold, RecordNet, count_net, judge_exhausted

logger = logging.getLogger(__name__)

__all__ = ["NET", "drop_false_opening", "split_opening"]

#: The name this rule is counted under.
NET = "false_read_failure_opening"

# "I could not" + a verb of reading, in Portuguese, English and Spanish.
_OPENING = re.compile(
    r"^\s*(?:(?:infelizmente|desculpe|lamento)[,!.]?\s+)?"
    r"(?:n[aã]o\s+consegui\s+(?:ler|acessar|aceder|obter|encontrar|consultar|abrir|carregar)"
    r"|(?:i\s+)?(?:could\s*n[o']t|was\s+unable\s+to|couldn['’]t)\s+"
    r"(?:read|access|retrieve|find|open|load|get)"
    r"|no\s+(?:pude|logr[eé])\s+(?:leer|acceder|obtener|encontrar|consultar|abrir))\b",
    re.IGNORECASE)


def split_opening(reply: str) -> "tuple[str, str]":
    """``(the opening sentence, the rest)`` when the reply OPENS by saying that a read failed;
    ``("", reply)`` otherwise, and when nothing says where that sentence ends: it goes on in the
    next line, or the dot of a title is all there is."""
    text = str(reply or "")
    if not _OPENING.search(text):
        return "", text
    parts = [part for part in passages(text) if part[0]]
    if "\n" in parts[0][0]:
        return "", text
    end = len(text) - len(text.lstrip()) + len(parts[0][0]) + len(parts[0][1])
    return text[:end], text[end:]


def drop_false_opening(ctx: Any, *, voice_wrote: bool, aggregate: "re.Pattern[str]", fold: Fold,
                       record_net: Optional[RecordNet] = None) -> bool:
    """Apply the rule to ``ctx.superego_result.response``. ``True`` when the sentence went.

    ``voice_wrote`` has to be ``True``: a sentence the application wrote is not this rule's.
    ``record_net`` counts it under :data:`NET`. Never raises."""
    try:
        result = getattr(ctx, "superego_result", None)
        meta = getattr(ctx, "metadata", None)
        if result is None or not isinstance(meta, dict) or voice_wrote is not True:
            return False
        if not judge_exhausted(meta) or not read_succeeded_this_turn(ctx):
            return False
        opening, rest = split_opening(str(getattr(result, "response", "") or ""))
        rest = rest.lstrip()
        if not opening or not rest or not aggregate.match(fold(opening)):
            return False
        result.response = rest
        logger.warning("false_read_failure_opening")
        count_net(record_net, ctx, NET)
        return True
    except Exception as exc:  # noqa: BLE001 - a rule is never the reason a turn dies
        logger.debug("read_failure_unreadable error=%s", type(exc).__name__)
        return False
