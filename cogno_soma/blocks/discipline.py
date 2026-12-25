"""«I could not find X. Did you mean: A / B?», asked over a NAME a listing does not hold.

A contact asks for the entries of a schedule under a name it does not have. The tool that read it
says so and lists the names it DOES hold. What the contact reads must offer those names, and they
must come out of code: a line in the tool's result, or an instruction to the voice, is a hint a
model may or may not render. So the question is made here, with names COPIED from the list the
tool returned, and the host ADDS it to the reply: the listing the voice wrote may itself be the
answer. Nothing in this module writes a reply.

:class:`NameQuestion` holds what belongs to the application (how the miss is read off a result,
when two names are the same, the fold, what counts as a yes, the sentences, the ceilings) and
answers in three moments:

* **this turn** (:meth:`NameQuestion.stamp_question`): the last word of the turn on that tool is a
  miss, nothing waits for a yes (two questions make the "yes" ambiguous), and the reply has text;
* **the state** (:meth:`NameQuestion.state_record`): the offered names, for ONE turn;
* **the next message** (:meth:`NameQuestion.chosen`, :meth:`NameQuestion.pending_ask`,
  :meth:`NameQuestion.ego_block`): which name it picks, a SPECIFIC pending request for the scope
  guard, and a block that tells the executor to call the tool again with exactly that name.

Whatever cannot be read is a turn with no question. The names are third-party text: they are
closed to one line, go through the prompt guard and are left out when they are too long, all of it
BEFORE some are chosen. So the names offered are the names stored, and a "yes" to the one name of
the state is a yes to the one name the person was shown. In the block the picked one is copied into a
tool call, so its form is never imposed by cutting: on a split turn a name that does not fit the
in-line form is not named at all.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, MutableMapping, Optional, Sequence

from cogno_anima import metakeys as mk

from cogno_soma.blocks._block import Block
from cogno_soma.blocks._names import SearchName, suggested, the_one
from cogno_soma.blocks._text import (check_templates, closed, guarded, guarded_in_line,
                                     positive)
from cogno_soma.blocks.did_you_mean import DidYouMeanWording, did_you_mean_text, quotable
from cogno_soma.blocks.split import NameForm, fits_inline

logger = logging.getLogger(__name__)

#: Session state: the names the question offered, for the NEXT turn only.
STATE_KEY = "_discipline_did_you_mean"
#: ``ctx.metadata``: what THIS turn's question rendered, ``{"options", "known", "by_term"}``.
RENDERED_KEY = "_discipline_did_you_mean_rendered"
#: ``ctx.metadata``, on the answering turn: ``{"offered": n, "chosen": bool}``.
ANSWER_KEY = "_discipline_did_you_mean_answer"
#: What ``cogno-anima`` renders of one pending request; a longer one loses its end there.
ASK_MAX_CHARS = 160


@dataclass(frozen=True)
class NameQuestionWording:
    """What the models read on the answering turn. The host's own text, with no default.

    ``pending`` opens the request the scope guard reads, before the names. ``offered`` takes
    ``{options}``; ``picked`` follows it when the message chose one and takes ``{pick}``; ``open``
    follows it when it did not."""

    pending: str
    offered: str     # {options}
    picked: str      # {pick}
    open: str

    def __post_init__(self) -> None:
        check_templates(self, {"pending": (), "offered": ("options",), "picked": ("pick",),
                               "open": ()})


def _flat(text: Any) -> str:
    return " ".join(text.split()) if isinstance(text, str) else ""


def _quoted(name: str) -> str:
    return '"' + name.replace('"', "'") + '"'


@dataclass(frozen=True)
class NameQuestion:
    """The question over the names of one kind of listing.

    * ``parse_miss``: a tool result to ``(asked, known)`` when it says that ``asked`` matched
      nothing and lists the ``known`` names, else ``None``;
    * ``fold``: the one accent fold of the deployment;
    * ``affirms``: is this message a yes? Only the literal ``True`` is one;
    * ``name_form``, ``name_limit``: the in-line form of a name;
    * ``max_options``, ``max_name_chars``, ``max_asked_chars``: how many names the question
      offers, and the longest name and the longest quote it carries;
    * ``search_name``: the application's one rule for finding a name
      (``cogno_soma.blocks._names``). It says which names of the listing to suggest, and which
      offered name the next message picks. Without it nothing is suggested, so no question is
      asked, and a message picks a name only by being exactly that name."""

    parse_miss: "Callable[[Any], Optional[tuple[str, Sequence[str]]]]"
    fold: "Callable[[str], str]"
    affirms: "Callable[[str], bool]"
    name_form: NameForm
    name_limit: int
    wording: NameQuestionWording
    max_options: int
    max_name_chars: int
    max_asked_chars: int
    search_name: "Optional[SearchName]" = None

    def __post_init__(self) -> None:
        for name in ("name_limit", "max_options", "max_name_chars", "max_asked_chars"):
            positive(getattr(self, name), name)

    def _folded(self, text: Any) -> str:
        return " ".join(self.fold(_flat(text)).split())

    def _names(self, values: "Iterable[Any]") -> "list[str]":
        """The names a question can carry, in the one form they are offered, stored and read back
        in: one line, through the prompt guard, at most ``max_name_chars``, no repeats."""
        names = (guarded_in_line(_flat(value)) for value in values)
        return list(dict.fromkeys(n for n in names if n and len(n) <= self.max_name_chars))

    # ── this turn ─────────────────────────────────────────────────────────────────────────

    def unmatched(self, executions: "Optional[Iterable[Any]]",
                  ) -> "Optional[tuple[str, Sequence[str]]]":
        """``(asked, known)`` when the turn's LAST word on the listing is a miss. A record that
        says so arms it; a later SUCCESSFUL record of the same tool that does not, disarms it: the
        executor called again with a name that matched, and the reply carries that answer."""
        miss: "Optional[tuple[str, tuple[str, Sequence[str]]]]" = None
        try:
            for rec in executions or ():
                tool = str(getattr(rec, "tool", "") or "")
                parsed = self.parse_miss(getattr(rec, "result", None))
                if parsed is not None:
                    miss = (tool, parsed)
                elif miss is not None and tool == miss[0] and getattr(rec, "ok", False):
                    miss = None
        except Exception as exc:  # noqa: BLE001 - an unreadable trace is no question
            logger.debug("name_question_unreadable error=%s", type(exc).__name__)
            return None
        return miss[1] if miss is not None else None

    def pick(self, message: str, asked: str, known: Sequence[str]) -> "tuple[list[str], bool]":
        """``(options, by_term)``: at most ``max_options`` names of ``known``, none longer than
        ``max_name_chars``. The ones the host's ``search_name`` suggests for what the tool was
        asked, given what the contact said; when it suggests none, the first of the listing. With
        no ``search_name``, none at all."""
        if self.search_name is None:
            return [], False
        names = self._names(known or ())
        near = suggested(asked or "", names, self.search_name, said=message or "")
        return (near or names)[:self.max_options], bool(near)

    def safe_asked(self, asked: str, message: str) -> str:
        """The words to quote: ``asked`` only when the contact WROTE it (folded) and it holds no
        personal datum, else ``""``. The executor reads a rewrite of the message, so what it asked
        the tool is often not what the contact said."""
        flat = _flat(asked)
        if not flat or len(flat) > self.max_asked_chars:
            return ""
        try:
            return quotable(flat) if self._folded(flat) in self._folded(message) else ""
        except Exception:  # noqa: BLE001 - not compared, not quoted
            return ""

    def question(self, executions: "Optional[Iterable[Any]]", message: str, *,
                 wording: DidYouMeanWording) -> "Optional[tuple[str, dict[str, Any]]]":
        """``(text, record)`` for this turn, or ``None``. ``wording`` is the contact's language."""
        try:
            miss = self.unmatched(executions)
            if miss is None or not miss[1]:
                return None
            asked, known = miss
            options, by_term = self.pick(message, asked, known)
            if not options:
                return None
            text = did_you_mean_text(self.safe_asked(asked, message), options, wording=wording)
            return text, {"options": options, "known": len(known), "by_term": by_term}
        except Exception as exc:  # noqa: BLE001 - no question
            logger.warning("name_question_failed error=%s", type(exc).__name__)
            return None

    def stamp_question(self, ctx: Any, executions: "Optional[Iterable[Any]]", *,
                       wording: DidYouMeanWording) -> str:
        """The question of this turn, its names already stamped on :data:`RENDERED_KEY`, for the
        host to add to the reply; ``""`` on a turn with none: no reply, a call held for a yes, no
        miss, or metadata that cannot be written.

        **The reply is not touched.** The host writes it (:func:`with_question` says how the two
        are joined), so that whatever watches its replies sees this one. The stamp comes first
        because a question nobody recorded would leave the person's answer to be read as something
        else; a host that then cannot write the reply takes the key out. Never raises."""
        try:
            sup, ego = getattr(ctx, "superego_result", None), getattr(ctx, "ego_result", None)
            if sup is None or getattr(ego, "pending_confirmation", None):
                return ""
            got = self.question(executions, str(getattr(ctx, "user_input", "") or ""),
                                wording=wording)
            if got is None:
                return ""
            text, record = got
            ctx.metadata[RENDERED_KEY] = record
            return text
        except Exception as exc:  # noqa: BLE001 - no question, never a dead turn
            logger.warning("name_question_stamp_failed error=%s", type(exc).__name__)
            return ""

    # ── the state, for one turn ───────────────────────────────────────────────────────────

    def state_record(self, metadata: "Optional[Mapping[str, Any]]") -> "Optional[dict[str, Any]]":
        """What :data:`STATE_KEY` carries to the next turn: the offered names, or ``None``."""
        names = self.offered({STATE_KEY: (metadata or {}).get(RENDERED_KEY)})
        return {"options": list(names)} if names else None

    def offered(self, state: "Optional[Mapping[str, Any]]") -> "tuple[str, ...]":
        """The names the PREVIOUS turn's question offered: all of them, or none. The row comes
        from a store, and one that does not read back as this object writes it is damaged. A part
        of it would be another question: with one name left out of two, a "yes" would pick the
        other."""
        rec = state.get(STATE_KEY) if isinstance(state, Mapping) else state
        if rec is None:
            return ()
        raw = rec.get("options") if isinstance(rec, Mapping) else rec
        names = list(raw) if isinstance(raw, (list, tuple)) and raw is not rec else []
        if names and names == self._names(names)[:self.max_options]:
            return tuple(names)
        logger.warning("name_question_state_damaged found=%s", type(raw).__name__)
        return ()

    # ── the next message ──────────────────────────────────────────────────────────────────

    def chosen(self, text: str, options: Sequence[str]) -> str:
        """The ONE option the message picks, or ``""``: the one ``search_name`` is sure of (or,
        without it, the one the message exactly is), or a yes when exactly one was offered. Two
        names, none, or a yes to several is ``""``, and the executor reads the message itself."""
        try:
            said = _flat(text)
            pick = the_one(said, options, self.search_name, said=said)
            if pick:
                return pick
            if len(options) == 1 and self.affirms(text or "") is True:
                return options[0]
        except Exception as exc:  # noqa: BLE001 - nothing chosen
            logger.debug("name_question_choice_failed error=%s", type(exc).__name__)
        return ""

    def pending_ask(self, options: Sequence[str], *, unguarded: bool = False) -> str:
        """The SPECIFIC pending request for the scope guard: one line within
        :data:`ASK_MAX_CHARS` that names as many options as fit, and at least the first."""
        names = [_quoted(name) for name in closed(options, unguarded)]
        while names:
            line = f"{self.wording.pending}: {', '.join(names)}"
            if len(line) <= ASK_MAX_CHARS or len(names) == 1:
                return guarded(line[:ASK_MAX_CHARS], unguarded)
            names.pop()
        return ""

    def stamp_pending_ask(self, options: Sequence[str],
                          metadata: "Optional[MutableMapping[str, Any]]", *,
                          unguarded: bool = False) -> str:
        """Add :meth:`pending_ask` to ``mk.SCOPE_PENDING_REQUEST``. Nothing offered leaves the key
        as it was, absent included: a pending request OPENS the scope guard, so an empty one is
        never written."""
        ask = self.pending_ask(options, unguarded=unguarded) if options else ""
        if ask and metadata is not None:
            prev = metadata.get(mk.SCOPE_PENDING_REQUEST)
            asks = list(prev) if isinstance(prev, (list, tuple)) else ([prev] if prev else [])
            if ask not in asks:
                metadata[mk.SCOPE_PENDING_REQUEST] = asks + [ask]
        return ask

    def ego_block(self, options: Sequence[str], pick: str = "", *, unguarded: bool = False) -> str:
        """The block for the executor, or ``""`` with nothing offered. On a split turn it names
        only the options that already have the in-line form, and orders a pick only if it has it."""
        def fits(name: str) -> bool:
            return fits_inline(name, self.name_limit, name_form=self.name_form)

        # Closed BEFORE they are measured: what is measured is what is going to be written.
        names, picked = closed(options, unguarded), "".join(closed([pick or ""], unguarded))
        whole = self._block(names, picked)
        notes = self._block([n for n in names if fits(n)], picked if fits(picked) else "")
        return guarded(Block(whole, notes=notes), unguarded) if whole else ""

    def _block(self, options: Sequence[str], pick: str) -> str:
        if not options:
            return ""
        head = self.wording.offered.format(options=", ".join(_quoted(o) for o in options))
        tail = self.wording.picked.format(pick=_quoted(pick)) if pick else self.wording.open
        return f"{head} {tail}"


def with_question(reply: Any, text: str) -> str:
    """``reply`` with the question after it, as a paragraph of its own: what the host writes. A
    reply that is blank is the question alone, and one that already has it comes back as it is."""
    said = str(reply or "")
    if not text or text in said:
        return said
    return f"{said.rstrip()}\n\n{text}" if said.strip() else text


def trace_entry(metadata: "Optional[Mapping[str, Any]]") -> "Optional[dict[str, Any]]":
    """What a trace says of both halves: COUNTS, never a name. ``None`` when neither ran."""
    md = metadata if isinstance(metadata, Mapping) else {}
    out: "dict[str, Any]" = {}
    rec, ans = md.get(RENDERED_KEY), md.get(ANSWER_KEY)
    if isinstance(rec, Mapping) and isinstance(rec.get("options"), list):
        out.update({"rendered": len(rec["options"]), "known": _count(rec.get("known")),
                    "by_term": bool(rec.get("by_term"))})
    if isinstance(ans, Mapping):
        out.update({"offered": _count(ans.get("offered")), "chosen": bool(ans.get("chosen"))})
    return out or None


def _count(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


__all__ = ["ANSWER_KEY", "ASK_MAX_CHARS", "NameQuestion", "NameQuestionWording", "RENDERED_KEY",
           "STATE_KEY", "trace_entry", "with_question"]
