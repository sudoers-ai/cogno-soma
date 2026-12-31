"""Which proposal is in front of whom.

A held action is saved before the reply that shows it arrives, and the contact goes on writing meanwhile.
The "ok" they wrote to something else is then read over a proposal they had not seen. Two instants tell the
two apart: when the proposal was made, and until when its reader had read as they wrote
(:func:`cogno_soma.holds.decision.written_unread`). The first is on your state. This is the record that gives
the second.

The order of a turn that proposes:

1. :meth:`ShownProposals.written`, BEFORE the state with the proposal is saved: whoever reads that state
   next already finds that nobody has seen it;
2. the reply goes out;
3. :meth:`ShownProposals.handed_over`, when the channel took it, or when your service returned it to whoever
   asked. The FIRST time counts: a proposal shown again was already read.

For each message, :meth:`ShownProposals.read_by` with the hour it was written, or the hour it reached you.

The record is of ONE process and lives in memory. After a restart, in another process, or for a conversation
it had to let go of, there is the hour of the message alone: one written after the proposal was made counts
as written by somebody who had read it.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Hashable, Optional

from cogno_soma.holds._reading import instant, is_count

__all__ = ["ShownProposals"]


class ShownProposals:
    """The last proposal of each conversation, and since when it has been in front of its reader.

    ``conversation`` is the key you save the session's state under. ``max_conversations`` is how many are
    kept, and has no default. When there is no room, the one handed over the longest ago is let go of first,
    and one that is still to be shown only when there is no other. Give it room for every conversation that may
    have a proposal on its way at once.

    It reads no clock: every instant is yours, in epoch seconds of one clock. It takes no lock either: call
    it from one thread, or inside your own."""

    def __init__(self, *, max_conversations: int) -> None:
        if not is_count(max_conversations) or max_conversations < 1:
            raise ValueError("max_conversations must be a whole number of conversations, one or more")
        self._max = max_conversations
        self._waiting: "OrderedDict[Hashable, float]" = OrderedDict()                # made
        self._handed: "OrderedDict[Hashable, tuple[float, float]]" = OrderedDict()   # made, handed over

    def __len__(self) -> int:
        return len(self._waiting) + len(self._handed)

    def written(self, conversation: Hashable, *, made: Any) -> None:
        """A proposal made at ``made`` is about to be saved, and nobody has seen it. One that is already known
        stays as it is. ``None``, zero, or what is no instant, is a turn that proposes nothing."""
        since = instant(made)
        if not since or since in (self._waiting.get(conversation), self._handed.get(conversation, (None,))[0]):
            return
        self._handed.pop(conversation, None)
        if self._waiting.pop(conversation, None) is None and len(self) >= self._max:
            (self._handed or self._waiting).popitem(last=False)
        self._waiting[conversation] = since

    def handed_over(self, conversation: Hashable, *, made: Any, now: Any) -> None:
        """The reply that shows the proposal made at ``made`` got to its reader at ``now``. Only the proposal
        that is waiting to be shown is marked: a reply that shows none, or an earlier one, changes nothing."""
        since, seen = instant(made), instant(now)
        if since and seen is not None and self._waiting.get(conversation) == since:
            del self._waiting[conversation]
            self._handed[conversation] = (since, seen)

    def read_by(self, conversation: Hashable, *, wrote: Any) -> "Optional[float]":
        """Until when the author of a message written at ``wrote`` had read this conversation: the
        ``read_until`` of :func:`~cogno_soma.holds.decision.written_unread`. ``None`` when its proposal had not
        been handed over by then, and when ``wrote`` is no instant.

        With no proposal on record they had read as far as they wrote. A proposal that WAS in front of them
        counts as read even when the clock that dates it is ahead of the one that dates the message."""
        at = instant(wrote)
        if at is None or conversation in self._waiting:
            return None
        made, seen = self._handed.get(conversation, (at, at))
        return max(at, made) if seen <= at else None
