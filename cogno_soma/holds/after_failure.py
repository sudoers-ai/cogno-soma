"""No confirmation question over an action that FAILED.

The executor tried an action, it failed, and its draft says so. The voice reads the conversation above
it, finds an earlier "shall I send it?", and asks it again. Nothing is held, so the yes to that
question starts the same failure over.

The net sits on the voice (:class:`ConfirmAfterFailureVoiceNet`). When the turn's facts arm it
(:func:`armed`) and the reply asks for a confirmation, the voice runs ONCE more with a section of
yours in its prompt. If the second reply still asks, the sentences that do are cut out; if nothing is
left, your :class:`~cogno_soma.holds.nothing_held.NothingHeldTexts` sentence takes its place.

It leaves alone, by construction: a real hold, this turn's or a carried one; a question that asks for
no confirmation; the executor's own proposal (its draft ends by asking); a turn that wrote something;
a turn where every call succeeded; and a turn where the executor did not run.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from cogno_soma.holds.nothing_held import (AWAITING_CONFIRMATION_KEY, HOLD_CARRIED_KEY,
                                           NothingHeldTexts, asks_to_confirm, draft_ends_asking)

__all__ = ["ConfirmAfterFailureVoiceNet", "FLAG_REVOICED", "FLAG_STRIPPED", "FailureNet", "NET",
           "armed", "strip_confirmation_asks", "strip_trailing_confirmation_asks",
           "voice_without_confirming_a_failure"]

logger = logging.getLogger(__name__)

#: The net's name, for :func:`cogno_soma.nets.record_net`.
NET = "confirmation_after_failure"
#: ``SuperegoResult.adjustments``: the reply is the second voice's; sentences were cut from it.
FLAG_REVOICED = "voice:confirm_after_failure_revoiced"
FLAG_STRIPPED = "voice:confirm_after_failure_stripped"


@dataclass(frozen=True)
class FailureNet:
    """What your deployment brings to the net.

    ``section`` goes under the voice prompt of the second voice: say that nothing is held, that the
    action failed, and that no confirmation may be asked. ``texts`` is the sentence for a reply that was
    nothing but the question; the language is ``ctx.force_language``, then ``ctx.noumeno.language``.

    ``executions(ctx)`` gives every tool call of the turn, of every attempt. ``committed(ctx)`` says
    whether the turn wrote ANYTHING, in an earlier attempt too: a confirmation question after a write
    may be the write's own follow-up, so it disarms the net. One that raises disarms it as well.
    ``record(ctx, NET)`` notes that the net acted."""

    section: str
    texts: NothingHeldTexts
    executions: "Callable[[Any], Iterable[Any]]"
    committed: "Callable[[Any], bool]"
    record: "Callable[[Any, str], Any]"

    def __post_init__(self) -> None:
        if not isinstance(self.section, str) or not self.section.strip():
            raise ValueError("section is what the second voice is told, and cannot be empty")


def armed(ctx: Any, *, net: FailureNet) -> bool:
    """Do the turn's FACTS arm the net, whatever the reply says? The executor ran and wrote a draft that
    does not end by asking, nothing is held, a call failed, and nothing was committed. A call the gate
    held (``needs_confirmation``) is a proposal and did not fail."""
    try:
        meta, ego = getattr(ctx, "metadata", None) or {}, getattr(ctx, "ego_result", None)
        if (meta.get(AWAITING_CONFIRMATION_KEY) or meta.get(HOLD_CARRIED_KEY) or ego is None
                or getattr(ego, "pending_confirmation", None)):
            return False
        draft = str(getattr(ego, "draft", "") or "")
        if not draft.strip() or draft_ends_asking(draft) or net.committed(ctx):
            return False
        return any(getattr(ex, "ok", True) is False
                   and str(getattr(ex, "error", "") or "") != "needs_confirmation"
                   for ex in net.executions(ctx))
    except Exception:      # noqa: BLE001 — a turn nobody can read arms nothing
        return False


# ── cutting the question out ──────────────────────────────────────────────────────────────────

#: The emoji a voice glues to a question. A cut before one keeps it with the sentence that follows.
_EMOJI = ("\u203c\u2049\u2122\u2139\u2194-\u21aa\u231a-\u23ff\u24c2\u25aa-\u25fe"
          "\u2600-\u27bf\u2934\u2935\u2b05-\u2b55\u3030\u303d\u3297\u3299"
          "\U0001f000-\U0001faff")
#: Where a sentence ends: its marks FOLLOWED by a blank, the end or an emoji, so an amount, an e-mail
#: or a URL is never cut; or a line break, so a list keeps its lines.
_BOUNDARY = re.compile(rf"(?<![.!?])[.!?]+(?=\s|$|[{_EMOJI}])\s*|\n\s*")
#: A title before a name: its "." ends no sentence.
_ABBREVIATION = re.compile(r"(?<!\w)(?:sra?|dra?|prof)\Z", re.IGNORECASE)


def _ends_a_title(text: str, m: "re.Match[str]") -> bool:
    return (m.group().rstrip() == "." and "\n" not in m.group()
            and _ABBREVIATION.search(text, max(0, m.start() - 5), m.start()) is not None)


def _sentences(text: str) -> "list[str]":
    """``text`` cut into sentences, each with the separator after it: joined, they are ``text``."""
    out, start = [], 0
    for m in _BOUNDARY.finditer(text):
        if not _ends_a_title(text, m):
            out.append(text[start:m.end()])
            start = m.end()
    return [*out, text[start:]] if start < len(text) else out


def strip_confirmation_asks(text: str) -> str:
    """``text`` without the sentences that ask to confirm an action
    (:func:`~cogno_soma.holds.nothing_held.asks_to_confirm`). What stays is the original text, byte for
    byte: an amount or a date in it is never rewritten."""
    return "".join(s for s in _sentences(text or "") if not asks_to_confirm(s)).strip()


def strip_trailing_confirmation_asks(text: str) -> str:
    """``text`` without the sentences at its END that ask to confirm an action. One in the middle stays.
    With nothing to cut, ``text`` itself."""
    sentences = _sentences(text or "")
    keep = len(sentences)
    while keep and asks_to_confirm(sentences[keep - 1]):
        keep -= 1
    return text or "" if keep == len(sentences) else "".join(sentences[:keep]).rstrip()


# ── the voice ─────────────────────────────────────────────────────────────────────────────────

def _lang_of(ctx: Any) -> str:
    return (str(getattr(ctx, "force_language", "") or "")
            or str(getattr(getattr(ctx, "noumeno", None), "language", "") or ""))


async def voice_without_confirming_a_failure(inner: Any, ctx: Any, backend: Any, *, voice_prompt: str,
                                             net: FailureNet) -> Any:
    """The voice of ``inner``, with the net on top. Outside an armed turn it is that voice, unchanged.

    One second voice and, if it is still needed, the cut; never a third. The metrics of the first go to
    ``ctx.retry_metrics``, where every attempt is billed from. A second voice that raises, or is
    blocked, leaves the first one, cut."""
    first = await inner.voice(ctx, backend, voice_prompt=voice_prompt)
    if (first is None or getattr(first, "blocked", False) or not armed(ctx, net=net)
            or not asks_to_confirm(str(getattr(first, "response", "") or ""))):
        return first
    net.record(ctx, NET)
    logger.warning("confirm_after_failure_net step=%s", "revoice")
    try:
        second = await inner.voice(ctx, backend, voice_prompt=f"{voice_prompt}\n\n{net.section}")
    except Exception as exc:      # noqa: BLE001 — the net is never why a turn dies
        logger.warning("confirm_after_failure_revoice_failed error=%s", type(exc).__name__)
        second = None
    revoiced = second is not None and not getattr(second, "blocked", False)
    result = second if revoiced else first
    flags = list(getattr(result, "adjustments", None) or [])
    if revoiced:
        flags.append(FLAG_REVOICED)
        spent, bill = getattr(first, "metrics", None), getattr(ctx, "retry_metrics", None)
        if spent is not None and isinstance(bill, list):
            bill.append(spent)
    text = str(getattr(result, "response", "") or "")
    if asks_to_confirm(text):
        result.response = strip_confirmation_asks(text) or net.texts.text(_lang_of(ctx))
        flags.append(FLAG_STRIPPED)
        logger.warning("confirm_after_failure_net step=%s", "stripped")
    result.adjustments = flags
    return result


class ConfirmAfterFailureVoiceNet:
    """A SUPEREGO with the net on its ``voice``. Every other operation is the ``inner``'s."""

    def __init__(self, inner: Any, net: FailureNet) -> None:
        self._inner, self._net = inner, net
        self.name = getattr(inner, "name", "superego")

    async def evaluate(self, ctx: Any, backend: Any, *, limits_prompt: str) -> Any:
        return await self._inner.evaluate(ctx, backend, limits_prompt=limits_prompt)

    async def check_input_scope(self, ctx: Any, backend: Any, *, scope_prompt: str) -> Any:
        return await self._inner.check_input_scope(ctx, backend, scope_prompt=scope_prompt)

    async def voice(self, ctx: Any, backend: Any, *, voice_prompt: str) -> Any:
        return await voice_without_confirming_a_failure(self._inner, ctx, backend,
                                                        voice_prompt=voice_prompt, net=self._net)

    def __getattr__(self, name: str) -> Any:
        if name in ("_inner", "_net"):      # not set yet: a copy being built
            raise AttributeError(name)
        return getattr(self._inner, name)
