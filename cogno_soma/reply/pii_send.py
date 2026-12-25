"""A request to SEND, stopped for the personal data in it, is recognised as one.

The ID stage does not hand a request with personal data to the executor (``pii_risk`` HIGH): the
voice answers it alone, with no tool and no judge. When the request was to send a message, and this
contact may send one, the voice has nothing true to say, and may invent a limit that does not
exist. The answer belongs to the application, which knows why nothing was sent.

:func:`pii_send_tool` recognises that turn, and names the tool that would have sent. Four facts of
the turn, all of them needed:

* it asks for an ACTION. A question with personal data in it is not a send;
* it went to the voice for the personal data (HIGH, by equality). CRITICAL is a blocked turn, with
  a reply of its own;
* it does NOT go to the executor. If a hook sent it there after all, the message is held and read
  like any other;
* it asks for a send that a tool on THIS turn's table makes. Without the tool the limit may be
  real, and saying "I did not send it" would be the invention.

Read it in ``after_id``, behind your other hooks.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Collection, Sequence

from cogno_soma.reply.protocols import Fold

logger = logging.getLogger(__name__)

__all__ = ["PII_SEND_NOT_PROPOSED", "PII_SEND_OUTCOMES", "PII_SEND_TRACE_KEY", "SendTool",
           "SendWords", "asks_to_send", "not_proposed_stamp", "pii_routed_send", "pii_send_of",
           "pii_send_tool"]

#: ``ctx.metadata``: the outcome of a turn this rule closed.
PII_SEND_TRACE_KEY = "_pii_send"
#: The only outcome: the message was not proposed.
PII_SEND_NOT_PROPOSED = "not_proposed"
PII_SEND_OUTCOMES: "tuple[str, ...]" = (PII_SEND_NOT_PROPOSED,)

_PII_CODE = "pii"


@dataclass(frozen=True)
class SendTool:
    """One tool that sends. ``asked(text)`` says whether the contact's message asks for THAT send,
    and only the literal ``True`` is a yes."""

    name: str
    asked: "Callable[[str], bool]"


@dataclass(frozen=True)
class SendWords:
    """The words that ask for one kind of send.

    ``named`` finds the thing sent ("e-mail") and ``other`` a word that makes the request another
    one ("calendar"), both in the folded text. ``verbs`` are patterns, looked for by
    ``search_unnegated(patterns, text)``, which skips a verb its own clause negates.
    ``fold_for_verbs`` writes the text the way that search wants it."""

    named: "re.Pattern[str]"
    other: "re.Pattern[str]"
    verbs: "tuple[str, ...]"
    fold: Fold
    fold_for_verbs: "Callable[[str], str]"
    search_unnegated: "Callable[[tuple[str, ...], str], bool]"


def asks_to_send(text: str, words: SendWords) -> bool:
    """Does ``text`` name the thing, beside a verb of sending that is not negated?"""
    said = words.fold(text)
    if not words.named.search(said) or words.other.search(said):
        return False
    return bool(words.search_unnegated(words.verbs, words.fold_for_verbs(text)))


def pii_send_tool(ctx: Any, *, sends: "Sequence[SendTool]", offered: "Collection[str]") -> str:
    """The tool of the send this turn asked for and personal data stopped, or ``""``.

    ``sends`` is asked in order, and the first yes wins. ``offered`` are the names of the tools on
    this turn's table: a collection of names, and a single text is not one. Never raises: a turn
    that cannot be read is not the case."""
    try:
        routed = getattr(ctx, "id_result", None)
        intent = getattr(ctx, "intent", None)
        if (routed is None or intent is None
                or getattr(routed, "triad_route", None) == "EGO"
                or getattr(intent, "intent_class", None) != "ACTION_REQUEST"
                or getattr(intent, "pii_risk", None) != "HIGH"
                or not offered or isinstance(offered, str)):
            return ""
        text = str(getattr(ctx, "user_input", "") or "")
        for send in sends:
            if send.name in offered and send.asked(text) is True:
                return send.name
    except Exception as exc:  # noqa: BLE001
        logger.debug("pii_send_unreadable error=%s", type(exc).__name__)
    return ""


def pii_routed_send(ctx: Any, *, sends: "Sequence[SendTool]", offered: "Collection[str]") -> bool:
    """:func:`pii_send_tool`, as a yes or a no."""
    return bool(pii_send_tool(ctx, sends=sends, offered=offered))


def not_proposed_stamp(tool: str) -> "dict[str, Any]":
    """The record of a message that was not proposed: the reason and the tool. No arguments,
    because nobody composed a message."""
    return {"code": _PII_CODE, "calls": [{"tool": tool, "arguments": {}}]}


def pii_send_of(raw: Any) -> str:
    """A stored outcome: one of :data:`PII_SEND_OUTCOMES`, or ``""``."""
    return raw if isinstance(raw, str) and raw in PII_SEND_OUTCOMES else ""
