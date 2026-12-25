""""The same message" goes out in the words that were sent before.

"Send the same message to the other group." The author does not repeat the text, so there is nothing
to dictate from: the executor writes it again from what it sees of the conversation, and it drifts.
This rule puts the EARLIER text back in the held call, byte for byte.

It decides and reads nothing: the candidate texts are ``sources``, which the application reads. Give
it only what THIS author sent, recently, and that really went out or still will. Never a text that
was refused, or somebody else's.

It acts when ALL of these hold, and for all the held calls or for none:

* the request points at an earlier message (:func:`references_prior_message`), asks for no change
  (:func:`~cogno_soma.reply.dictated.requests_a_change`) and dictates no text of its own;
* EXACTLY ONE source is a near copy of the held text, with no change of person, the same values
  and the same links, and no word this request brought in;
* that source went to ANOTHER destination. The same text to the same place is a repeat, and it is
  for your guard against repeats to answer.

**Only before the confirmation**, as in ``dictated``: ``confirmed`` has to be the literal ``False``.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Iterable, Mapping, Optional, Tuple

from cogno_soma.reply import _dictation_words as words
from cogno_soma.reply.dictated import (MAX_WORDS, HeldText, _held_text, dictated_span,
                                       requests_a_change)
from cogno_soma.reply.protocols import SearchName

logger = logging.getLogger(__name__)

__all__ = ["SentText", "references_prior_message", "restore_in_calls"]

#: One text the author sent before: ``(text, id of the destination, its name)``.
SentText = Tuple[str, str, str]

# "The same message", "that text", "what I sent". Portuguese, like the words of `dictated`.
_MARKER = re.compile(
    r"\ba\s+mesma\s+mensagem\b"
    r"|\bo\s+mesmo\s+(?:texto|aviso|recado|comunicado)\b"
    r"|\b(?:essa|aquela)\s+mensagem\b"
    r"|\b(?:esse|aquele)\s+(?:texto|aviso|recado|comunicado)\b"
    r"|\b(?:a\s+mensagem|o\s+(?:texto|aviso|recado))\s+anterior\b"
    r"|\bo\s+que\s+(?:eu\s+)?(?:mandei|enviei|enviou|mandou)\b",
    re.IGNORECASE)


def references_prior_message(said: Any) -> bool:
    """Does ``said`` point at an EARLIER message? Ask it before reading the sources."""
    return _MARKER.search(str(said or "")) is not None


def _elsewhere(held: str, sent_to: "list[tuple[str, str]]", said: str, *, rules: HeldText,
               unknown_is_elsewhere: bool, search_name: "Optional[SearchName]") -> bool:
    """Is the held call going somewhere the source did NOT go? A destination nobody can name may
    be the same one, and so may one your search finds among the source's."""
    going = rules.fold(held)
    if going and any(going in (rules.fold(dest_id), rules.fold(name))
                     for dest_id, name in sent_to):
        return False
    if not going.strip():
        return unknown_is_elsewhere is True
    if search_name is None:
        return True
    found = search_name(held, sent_to, said=said)
    return found.chosen is None and not found.options


def restore_in_calls(calls: "Optional[Iterable[Any]]", said: str,
                     sources: "Optional[Iterable[SentText]]", *, rules: HeldText,
                     confirmed: bool, sender_label: str,
                     destination_of: "Callable[[str, Mapping[str, Any]], str]",
                     unknown_is_elsewhere: bool = False,
                     search_name: "Optional[SearchName]" = None) -> "list[str]":
    """Put the author's earlier text in the held calls.

    ``destination_of(tool, arguments)`` is where a held call goes, as the author wrote it, or
    ``""`` when the call does not say. Without one nothing is restored, because the text may be
    going back to where it came from. ``unknown_is_elsewhere=True`` restores it anyway, and then a
    repeat to the same place looks like a new message.

    A destination is the source's when it equals its id or its name under ``rules.fold``. Pass
    ``search_name`` to count a name that comes close as the same place too. It can only keep a
    message as it was, never restore one more.

    ``sender_label`` is the author's own name (``""`` when there is none). REWRITES
    ``call.arguments`` in place, and returns the tools whose text changed. Never raises."""
    if confirmed is not False:
        return []
    try:
        said = str(said or "")
        if (not references_prior_message(said) or requests_a_change(said)
                or dictated_span(said) is not None):
            return []
        sent: "dict[str, list[tuple[str, str]]]" = {}
        for text, dest_id, name in sources or ():
            if not isinstance(text, str):
                return []                      # a source nobody can read may be the one meant
            if text.strip() and len(words.WORD.findall(text)) <= MAX_WORDS:
                sent.setdefault(text, []).append((str(dest_id or ""), str(name or "")))
        if not sent:
            return []
        plan: "list[tuple[dict[str, Any], str, str, str]]" = []
        for call in calls or ():
            tool = str(getattr(call, "tool", "") or "")
            argument = rules.argument_of(tool)
            held = _held_text(call, argument) if argument else None
            if held is None or len(words.WORD.findall(held[1])) > MAX_WORDS:
                continue
            arguments, raw = held
            same = [text for text in sent
                    if raw != text and rules.near_copy(raw, text)
                    and not rules.changes_person(raw, text, sender_label)
                    and rules.same_values(raw, text)
                    and not rules.words_from_the_request(raw, text, said)]
            if len(same) != 1 or not _elsewhere(
                    str(destination_of(tool, arguments) or ""), sent[same[0]], said, rules=rules,
                    unknown_is_elsewhere=unknown_is_elsewhere, search_name=search_name):
                return []
            plan.append((arguments, argument, same[0], tool))
        for arguments, argument, text, _ in plan:
            arguments[argument] = text
        return [tool for _, _, _, tool in plan]
    except Exception as exc:  # noqa: BLE001 - in doubt the messages stay as they were
        logger.warning("same_text_restore_failed error=%s", type(exc).__name__)
        return []
