"""The contact's ORIGINAL message, for the executor, on a turn that needs their exact words.

The executor reads the canonical rewrite of a request, so a value the contact dictated comes back
translated in the tool call. This block shows it the message as it was written, on a turn whose
templates ask for a value the CONTACT says, and tells it to copy from there.

It is an instruction, not a guarantee: a host that needs one checks the value the call carries.

The message is the contact's text. It travels as DATA (:class:`~cogno_soma.blocks.split.Block`),
on one line and bounded, since a line break inside it could open what reads as another entry of
the data. A turn that needs no such value gets no block, and its prompt does not move.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable, Protocol

from cogno_soma.blocks._block import Block
from cogno_soma.blocks._text import check_templates, flat, guarded, positive
from cogno_soma.blocks.split import entry, ref

logger = logging.getLogger(__name__)


class OffersFreeTags(Protocol):
    """The templates on offer in a turn, as this block asks about them. An object that also has a
    ``read_tags_offered()`` says which of those tags the persona READS with a tool, and those are
    left out: the contact never says them."""

    def free_tags_offered(self) -> "Iterable[tuple[str, Any]]":
        """``(name, hint)`` of every tag on offer whose value is free text."""


@dataclass(frozen=True)
class OriginalWording:
    """The sentences of the block. The host's own text, with no default. ``tag`` names the block
    and its entry in the data; ``shown`` takes ``{message}``, for a turn that is not split;
    ``by_reference`` takes ``{ref}``; ``instruction`` closes both."""

    tag: str
    shown: str            # {message}
    by_reference: str     # {ref}
    instruction: str

    def __post_init__(self) -> None:
        check_templates(self, {"tag": (), "shown": ("message",), "by_reference": ("ref",),
                               "instruction": ()})


def conversation_tags_offered(turn: "OffersFreeTags | None") -> "tuple[str, ...]":
    """The free tags on offer whose value the CONTACT says. A turn that cannot say which ones are
    read with a tool has them all here."""
    if turn is None:
        return ()
    read = getattr(turn, "read_tags_offered", None)
    left_out = frozenset(read()) if callable(read) else frozenset()
    return tuple(name for name, _hint in turn.free_tags_offered() if name not in left_out)


def original_message_block(turn: "OffersFreeTags | None", text: Any, *, wording: OriginalWording,
                           limit: int, unguarded: bool = False) -> str:
    """The block, or ``""`` when no tag on offer is the contact's to say, or the message is empty.
    At most ``limit`` characters of the message are shown. Never raises on a turn it cannot read:
    that is no block."""
    positive(limit, "limit")
    try:
        if not conversation_tags_offered(turn):
            return ""
        message = flat(text, limit)
        if not message:
            return ""
        whole = f"[{wording.tag}] {wording.shown.format(message=message)}\n{wording.instruction}"
        notes = (f"[{wording.tag}] {wording.by_reference.format(ref=ref(wording.tag))}\n"
                 f"{wording.instruction}")
        return guarded(Block(whole, notes=notes, data=entry(wording.tag, f"«{message}»")),
                       unguarded)
    except Exception as exc:  # noqa: BLE001 - a hint never costs the turn
        logger.debug("original_block_failed error=%s", type(exc).__name__)
        return ""


__all__ = ["OffersFreeTags", "OriginalWording", "conversation_tags_offered",
           "original_message_block"]
