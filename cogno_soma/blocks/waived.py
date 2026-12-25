"""A message that should carry a LINK nobody gave, and the answer that says it does not need one.

A person asks to send a message "with the link" and gives none. The turn asks for it. The next
answer may be the link, or it may be that the recipient already has it, and then the message goes
without. Two facts have to survive between those turns, and neither is in the text of the second:

1. **the ask** (:meth:`LinkWaiver.asked_record`): a turn that asked to include a link, carried no
   url, held nothing for a yes and ENDED asking for the link leaves a record for the host to put
   in the session state. The request is in that record and never in a log line;
2. **the waiver** (:meth:`LinkWaiver.answers_with_waiver`): with that record pending, inside the
   life of a hold, an answer that says the recipient has the link. An answer with a url in it is
   not a waiver: the executor composes with the url.

The waiver sends the turn to the executor with :func:`link_waived_block`, and the judge gets one
line (:func:`with_link_waived_rule`), since it reads "include the link" one turn earlier and a
held message without one. That line RELAXES the judge, so only the literal ``True`` in the turn's
own metadata adds it.

The words that ask for a link and the words that waive it are the language's
(:class:`LinkLexicon`), and every sentence is the application's.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, fields, replace
from typing import Any, Mapping, Optional

from cogno_soma.blocks._block import Block
from cogno_soma.blocks._text import check_templates, flat, guarded, positive
from cogno_soma.blocks.split import entry, ref
from cogno_soma.session_state import contact_lines

logger = logging.getLogger(__name__)

#: Session state, for ONE turn: ``{"at", "request"}``.
STATE_KEY = "_link_asked"
#: ``ctx.metadata``, PER TURN: this message is the waiver, with the ask carried. ``True`` or absent.
LINK_WAIVED_KEY = "_link_waived"
#: ``ctx.metadata``: what the contact wrote in the recent turns (:func:`requester_turns_text`).
SESSION_REQUESTER_TURNS_KEY = "_session_requester_turns"
#: ``ctx.metadata``: what this turn did about it, ``{"left": True, "routed": True}``.
TRACE_KEY = "_link_waived_trace"

#: A url: a scheme, or the bare ``www.``.
URL = re.compile(r"https?://|www\.", re.I)


def has_url(*texts: Any) -> bool:
    """Is there a url in any of ``texts``?"""
    return any(URL.search(t) for t in texts if isinstance(t, str))


def _line(value: Any, limit: int) -> str:
    return flat(value, limit) if isinstance(value, str) else ""


def _instant(value: Any) -> "Optional[float]":
    """A finite moment, or ``None``: a boolean, a text, NaN and infinity are not one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        at = float(value)
    except OverflowError:
        return None
    return at if math.isfinite(at) else None


#: Two texts that ask for nothing and say nothing. A pattern found in one of them is found in
#: every text, or in every text with a word in it.
_SAYS_NOTHING = ("", "qzxq")


@dataclass(frozen=True)
class LinkLexicon:
    """The words of one language, as patterns searched in what a person or the agent wrote.

    * ``include``: the request to INCLUDE a link;
    * ``waives``: words that name the recipient ("she already has it"), a waiver whatever else the
      text carries;
    * ``waives_bare``: words that do not ("send it without"), a waiver only in a text with no url,
      since beside one they may mean the opposite;
    * ``link``: a link by name; ``asks``: the words that, beside it, make a clause a request.

    A pattern that is found in an empty text, or in any word whatever, is refused: it would take
    every reply for a waiver, and a waiver relaxes the judge. An empty list of words makes one."""

    include: "re.Pattern[str]"
    waives: "re.Pattern[str]"
    waives_bare: "re.Pattern[str]"
    link: "re.Pattern[str]"
    asks: "re.Pattern[str]"

    def __post_init__(self) -> None:
        for field in fields(self):
            pattern = getattr(self, field.name)
            if not isinstance(pattern, re.Pattern) or any(map(pattern.search, _SAYS_NOTHING)):
                raise ValueError(f"LinkLexicon.{field.name} must be a compiled pattern that is not "
                                 "found in a text that says nothing")


@dataclass(frozen=True)
class LinkWaiver:
    """The two facts, read with one lexicon. ``request_chars`` bounds the request a record
    keeps."""

    lexicon: LinkLexicon
    request_chars: int

    def __post_init__(self) -> None:
        positive(self.request_chars, "request_chars")

    def asks_to_include_a_link(self, text: Any) -> bool:
        """Does ``text`` ask to INCLUDE a link?"""
        return isinstance(text, str) and bool(self.lexicon.include.search(text))

    def says_already_has_it(self, text: Any) -> bool:
        """Does ``text`` say that the recipient already has the link? In doubt, no: the link
        goes."""
        if not isinstance(text, str):
            return False
        return bool(self.lexicon.waives.search(text)
                    or (not has_url(text) and self.lexicon.waives_bare.search(text)))

    def reply_asks_for_a_link(self, reply: Any) -> bool:
        """Does the delivered ``reply`` ASK for a link: a clause that names one and is a question,
        or carries a word that asks?"""
        if not isinstance(reply, str):
            return False
        return any(self.lexicon.link.search(clause)
                   and ("?" in clause or self.lexicon.asks.search(clause))
                   for clause in re.split(r"[.!\n]", reply))

    def asked_record(self, ctx: Any, *, request: Any, awaiting: bool, gate_asked: bool,
                     now: float) -> "Optional[dict[str, Any]]":
        """The record THIS turn leaves, or ``None``.

        ``awaiting``: does the turn hold a call for a yes? Then the hold has its own question, and
        anything but the literal ``False`` leaves no record. ``gate_asked``: did the host itself
        ask for the link? Only the literal ``True`` stands for having asked; otherwise the reply
        is read. Never raises."""
        try:
            if awaiting is not False:
                return None
            if not self.asks_to_include_a_link(request) or has_url(request):
                return None
            reply = getattr(getattr(ctx, "superego_result", None), "response", None)
            if gate_asked is not True and not self.reply_asks_for_a_link(reply):
                return None
            at, text = _instant(now), _line(request, self.request_chars)
            return {"at": at, "request": text} if at is not None and text else None
        except Exception as exc:      # noqa: BLE001 - a lost record never costs the turn
            logger.debug("link_ask_unreadable error=%s", type(exc).__name__)
            return None

    def pending(self, state: "Optional[Mapping[str, Any]]", *, now: float, ttl_s: float,
                never_expires: bool = False) -> "Optional[dict[str, Any]]":
        """The carried record, sanitised and still alive, or ``None``. The row comes from a store:
        only its two fields are read, each with its own shape.

        ``ttl_s`` is the life of a hold, in seconds, and a life that is zero, negative or not a
        number is none at all. ``never_expires=True`` ignores it: an ask from any time ago is then
        answered by a sentence said about something else."""
        rec = state.get(STATE_KEY) if isinstance(state, Mapping) else state
        if rec is None:
            return None
        row = rec if isinstance(rec, Mapping) else {}
        at, text = _instant(row.get("at")), _line(row.get("request"), self.request_chars)
        if at is None or not text:
            found = rec if row is not rec else row.get("at") if at is None else row.get("request")
            logger.warning("link_ask_state_damaged found=%s", type(found).__name__)
            return None
        if never_expires is not True:
            moment, life = _instant(now), _instant(ttl_s)
            if moment is None or life is None or life <= 0 or not 0 <= moment - at <= life:
                return None
        return {"at": at, "request": text}

    def answers_with_waiver(self, text: Any, record: "Optional[Mapping[str, Any]]", *,
                            live_hold: bool) -> bool:
        """Is THIS message the waiver? ``record`` is :meth:`pending`'s. A live hold owns the turn
        instead, and only the literal ``False`` says that there is none."""
        return bool(record) and live_hold is False and not has_url(text) \
            and self.says_already_has_it(text)


def requester_turns_text(runner_state: Any, *, turns: int) -> str:
    """What the contact wrote in the last ``turns`` exchanges, one per line. Only their column is
    read, never a reply, a tool result or a memory. ``runner_state`` is ``SessionRunner.state``."""
    rows = runner_state.get("transcript") if isinstance(runner_state, Mapping) else runner_state
    if rows is not None and (rows is runner_state or not isinstance(rows, list)):
        logger.warning("requester_turns_damaged found=%s", type(rows).__name__)
    return "\n".join(contact_lines(runner_state)[-positive(turns, "turns"):])


def with_link_waived_rule(cfg: Any, metadata: "Optional[Mapping[str, Any]]", *, rule: str) -> Any:
    """``cfg`` with ``rule`` at the end of what the JUDGE reads, on a turn whose metadata says
    ``LINK_WAIVED_KEY`` is ``True``. Any other turn, and a turn whose judge has no limits, gets
    ``cfg`` back, the same object."""
    waived = metadata.get(LINK_WAIVED_KEY) if isinstance(metadata, Mapping) else None
    if waived is not True or not getattr(cfg, "limits_prompt", ""):
        return cfg
    if not isinstance(rule, str) or not rule.strip():
        raise ValueError("rule must be a text")
    return replace(cfg, limits_prompt=f"{cfg.limits_prompt}\n\n{guarded(rule)}")


@dataclass(frozen=True)
class LinkWaivedWording:
    """The sentences of the block. The host's own text, with no default. ``shown`` takes
    ``{request}``, for a turn that is not split; ``by_reference`` takes ``{ref}``, the pointer to
    the entry of the data named ``data_tag``; ``instruction`` follows both."""

    tag: str
    data_tag: str
    shown: str            # {request}
    by_reference: str     # {ref}
    instruction: str

    def __post_init__(self) -> None:
        check_templates(self, {"tag": (), "data_tag": (), "shown": ("request",),
                               "by_reference": ("ref",), "instruction": ()})


def link_waived_block(record: "Optional[Mapping[str, Any]]", *, wording: LinkWaivedWording,
                      limit: int, unguarded: bool = False) -> str:
    """The block for the executor, or ``""`` with no request to carry. The instruction is the
    host's and the request, the contact's words, is data."""
    positive(limit, "limit")
    request = _line(record.get("request"), limit) if isinstance(record, Mapping) else ""
    if not request:
        return ""
    whole = f"[{wording.tag}] {wording.shown.format(request=request)} {wording.instruction}"
    notes = (f"[{wording.tag}] {wording.by_reference.format(ref=ref(wording.data_tag))} "
             f"{wording.instruction}")
    return guarded(Block(whole, notes=notes, data=entry(wording.data_tag, f"«{request}»",
                                                        unguarded=unguarded)), unguarded)


def note(metadata: Any, *, left: bool = False, routed: bool = False) -> None:
    """Add to this turn's stamp (:data:`TRACE_KEY`) that it left a record, or was routed by one."""
    if not isinstance(metadata, dict):
        return
    stamp = {**trace_section(metadata.get(TRACE_KEY)),
             **{key: True for key, on in (("left", left), ("routed", routed)) if on}}
    if stamp:
        metadata[TRACE_KEY] = stamp


def trace_section(raw: Any) -> "dict[str, Any]":
    """What a trace says of it: the two booleans, and nothing else."""
    return {key: True for key in ("left", "routed")
            if isinstance(raw, Mapping) and raw.get(key) is True}


__all__ = ["LINK_WAIVED_KEY", "LinkLexicon", "LinkWaivedWording", "LinkWaiver",
           "SESSION_REQUESTER_TURNS_KEY", "STATE_KEY", "TRACE_KEY", "URL", "has_url",
           "link_waived_block", "note", "requester_turns_text", "trace_section",
           "with_link_waived_rule"]
