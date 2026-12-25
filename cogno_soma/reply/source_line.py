"""A reply that read ONE document says which: a line of its own, "Source: <title>".

Telling the voice to cite its source is not a guarantee, and a line written in code is. The title
comes from the record the document tool leaves beside its result, never from the prose of the
result.

The line is added when, and only when:

1. the turn consulted the documents and the record names ONE document, with a title that may be
   shown. With two, nobody knows which one the reply used;
2. the reply is the one the VOICE wrote for a turn that ended well: not opened by the agent, not
   replaced, nothing held, nothing written, no other persona consulted, no rule acted on it, and
   the attempt that read the document is the one that survived;
3. the reply does not say that it found nothing (:meth:`SourceLine.says_not_found`);
4. it does not name the title already.

Everything else is left byte for byte, and the outcome is recorded: one of :data:`OUTCOMES`, never
a title. A turn that cannot be read is ``skipped:unreadable``.

**The line is the application's, not the voice's.** Add it last, after every rule that may replace
the reply, and keep it out of the transcript. A model that reads the stored replies again should not
read it: :meth:`SourceLine.voiced_turns` gives such a pass a store that takes it off, and takes off
only a line the stored outcome says was added.

**The title is third-party text.** It is shown on one line, without the marks a channel would read
as formatting, and REFUSED rather than repaired when the application's own title rule says no. A
title that would read as "I sent it" is not cited either.

``enabled=False`` runs the rule in SHADOW: the outcome says ``would_add`` and nothing is written.
"""

from __future__ import annotations

import dataclasses
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from cogno_soma.reply.protocols import Fold, positive_int

logger = logging.getLogger(__name__)

__all__ = ["ADDED", "ALREADY", "DISABLED", "GuardFacts", "OUTCOMES", "REASONS", "SKIPPED",
           "SOURCE_CITED_KEY", "SOURCE_LINE_ENABLED_KEY", "SourceLine", "VoicedTurns", "WOULD_ADD",
           "line_wanted", "place", "shown_documents", "source_cited_of", "title_form"]

#: ``ctx.metadata``: what the rule decided. Absent when the turn consulted no document.
SOURCE_CITED_KEY = "_source_cited"
#: ``ctx.metadata``: does this persona show the line? A boolean the application stamps.
SOURCE_LINE_ENABLED_KEY = "_persona_source_line"

ADDED, WOULD_ADD, ALREADY, SKIPPED = "added", "would_add", "already", "skipped"
#: The persona does not show the line, and one the voice wrote by itself is taken off.
DISABLED = "disabled"

#: Why the line was NOT written, in the order the questions are asked.
REASONS = (
    "nothing_shown",         # the read put no document in the text
    "several",               # it put more than one
    "untitled",              # the document has no title
    "title_refused",         # the title may not be shown
    "proactive",             # the agent opened the turn
    "scope_refusal",         # the scope guard answered
    "handoff",               # a person takes over
    "exhausted",             # the judge approved no attempt
    "stop_reason",           # the turn did not complete
    "swapped",               # the reply is not the one the voice wrote
    "not_voiced",            # the application wrote it
    "held",                  # a proposal waits for a yes
    "committed",             # the turn wrote something, and the reply is about that
    "net",                   # a rule acted on this turn
    "consulted",             # another persona was consulted half way
    "discarded_read",        # the attempt that read the document did not survive
    "negative",              # the reply says that it found nothing
    "title_reads_as_claim",  # the line alone would read as a send
    "unreadable",            # the turn could not be read
)
OUTCOMES = frozenset({ADDED, WOULD_ADD, ALREADY, DISABLED, *(f"{SKIPPED}:{r}" for r in REASONS)})

_TITLE = "{title}"
_MARKS = str.maketrans({"*": "", "`": "", "~": "", "[": "(", "]": ")", "<": "(", ">": ")",
                        "«": '"', "»": '"'})
_LOOSE_UNDERSCORE = re.compile(r"(?<![^\W_])_+|_+(?![^\W_])")
_LEADING_MARK = re.compile(r"^[#>\s]+")

# "The reply says that it found nothing", over the FOLDED reply (no accents, no punctuation), in
# Portuguese, English and Spanish: a search that failed, information that is not there, and bare
# absence. The last one is wide on purpose. It fails towards leaving the line out.
_NOT_FOUND = re.compile(
    r"\bnao (?:encontr\w+|localiz\w+|achei|achamos|consta\w*|identifi\w+|sei|sabemos"
    r"|menciona\w*|especifica\w*|informa|informam|detalha\w*)\b"
    r"|\bnao (?:tenho|temos|tem|possuo|possuimos|possui|disponho|dispomos) (?:\w+ ){0,3}?"
    r"(?:informac\w+|dados?|detalhes?|regist\w+|mencao|mencoes|referencias?|acesso|nada)\b"
    r"|\bnao (?:foi possivel|consegui\w*|pude|pudemos) (?:\w+ ){0,2}?"
    r"(?:encontrar|localizar|acessar|aceder|obter|identificar|consultar|ler)\b"
    r"|\bnao esta\w* (?:disponive\w+|nos documentos|no documento|especificad\w+|mencionad\w+"
    r"|informad\w+|descrit\w+)\b"
    r"|\bsem (?:essa |esta |a )?informac\w+\b"
    r"|\bnao (?:ha|existe\w*)\b"
    r"|\bnenhum\w*\b"
    r"|\b(?:could not|couldn t|did not|didn t|cannot|can t|unable to) (?:find|locate|access)\b"
    r"|\bthere (?:is|are) no\b"
    r"|\bno (?:information|records?|mention|details|entry|entries|data)\b"
    r"|\b(?:do not|don t|does not|doesn t) (?:have|contain|mention|say|specify|know)\b"
    r"|\bnot (?:found|available|mentioned|specified)\b"
    r"|\bno (?:encontre|encontramos|encuentro|consta|localice|sabemos|lo se)\b"
    r"|\bno (?:tengo|tenemos|dispongo) (?:\w+ ){0,3}?"
    r"(?:informacion|datos?|registros?|mencion|detalles?|nada)\b"
    r"|\bno (?:pude|fue posible|logre) (?:\w+ ){0,2}?(?:encontrar|localizar|acceder|obtener)\b"
    r"|\bno esta (?:disponible|en los documentos|especificad\w+|mencionad\w+)\b"
    r"|\bno (?:hay|existe\w*)\b"
    r"|\bningun\w*\b"
    r"|\bsin informacion\b")


@dataclass(frozen=True)
class GuardFacts:
    """What the application's guards say about the turn. Every field is a question the rule asks,
    and none has a default: a fact that was left out must not read as "nothing happened".

    * ``readable``: the guards could be read at all;
    * ``judge_approved``: the last verdict, ``None`` when no judge ran;
    * ``voiced``: the VOICE wrote the reply (not a fixed sentence of yours);
    * ``held``: a proposal is waiting for the contact's yes;
    * ``committed``: the turn wrote something;
    * ``repaired``: a rule changed the reply, or sent the turn through again."""

    readable: bool
    judge_approved: Optional[bool]
    voiced: bool
    held: bool
    committed: bool
    repaired: bool


def title_form(title: Any, *, limit: int) -> str:
    """The title as a person reads it: one line, none of the marks a channel formats with, and at
    most ``limit`` characters. ``""`` when nothing is left."""
    text = _LEADING_MARK.sub("", " ".join(str(title or "").split())).translate(_MARKS)
    text = " ".join(_LOOSE_UNDERSCORE.sub(" ", text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _pairs(record: Any) -> "list[tuple[str, str]]":
    raw = getattr(record, "shown_documents", ())
    return [(pair[0], pair[1]) for pair in (raw if isinstance(raw, (tuple, list)) else ())
            if isinstance(pair, (tuple, list)) and len(pair) == 2
            and all(isinstance(x, str) for x in pair)]


def shown_documents(records: Any) -> "list[tuple[str, str]]":
    """The ``(id, title)`` of the documents the turn's records name, in order, each one ONCE: by
    its id, or by the pair when it has none."""
    out: "dict[object, tuple[str, str]]" = {}
    for record in records if isinstance(records, list) else ():
        for doc_id, title in _pairs(record):
            out.setdefault(doc_id or ("", title), (doc_id, title))
    return list(out.values())


def line_wanted(ctx: Any, *, when_unset: bool) -> bool:
    """Does the persona that answered show the line (:data:`SOURCE_LINE_ENABLED_KEY`)?
    ``when_unset`` is the answer for a turn that carries no boolean there."""
    meta = getattr(ctx, "metadata", None)
    value = meta.get(SOURCE_LINE_ENABLED_KEY) if isinstance(meta, Mapping) else None
    return value if isinstance(value, bool) else when_unset is True


def place(reply: str, line: str, closed: str) -> str:
    """The reply with the line in its place: under the reply, and ABOVE what a closing step added.

    ``closed`` is what that step returned for ``reply``: the same text, or the text with a question
    under it. Ask it over the reply WITHOUT the line, so that the line does not change whether the
    reply ends in a question. With no line, ``closed`` comes back byte for byte."""
    if not line:
        return closed
    body = reply.rstrip()
    if closed == reply:
        return f"{body}\n\n{line}" if body else line
    tail = closed[len(body):] if body and closed.startswith(body) else ""
    return f"{body}\n\n{line}{tail}" if tail else f"{closed.rstrip()}\n\n{line}"


def source_cited_of(raw: Any) -> str:
    """A stored outcome: one of :data:`OUTCOMES`, or ``""``."""
    return raw if isinstance(raw, str) and raw in OUTCOMES else ""


@dataclass(frozen=True)
class SourceLine:
    """The rule, with what the application brings. Build one and keep it.

    * ``labels``: the line per language, each with one ``{title}`` and some text before it;
    * ``fallback_language``: the one of ``labels`` for a language that is not there;
    * ``title_max``: the longest title shown, in characters;
    * ``title_refused(title)``: may this title NOT be shown? Only ``False`` lets it through;
    * ``affirms_send(line, language)``, ``promises_send(line, language)``: would your own rule about
      sends read the line as one? Only ``False`` lets it through;
    * ``guards(ctx)``: the :class:`GuardFacts` of the turn;
    * ``records_key``: the ``ctx.metadata`` key with the list of read records. Each one has
      ``shown_documents``, pairs of id and title, and an ``outcome``;
    * ``tool`` and ``read_outcomes``: the document tool, and the outcomes of a read that RAN;
    * ``fold``: the application's comparison fold;
    * ``trust_unknown_voice``: go on when the caller does not have the reply the voice wrote. A
      reply that something replaced is then cited as if the document had said it. Only ``True``
      turns it on."""

    labels: "Mapping[str, str]"
    fallback_language: str
    title_max: int
    title_refused: "Callable[[str], bool]"
    affirms_send: "Callable[[str, str], bool]"
    promises_send: "Callable[[str, str], bool]"
    guards: "Callable[[Any], GuardFacts]"
    records_key: str
    tool: str
    read_outcomes: "tuple[str, ...]"
    fold: Fold
    trust_unknown_voice: bool = False
    _placed: "re.Pattern[str]" = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        positive_int("title_max", self.title_max)
        if self.fallback_language not in self.labels:
            raise ValueError("fallback_language must be one of the labels")
        for form in self.labels.values():
            if form.count(_TITLE) != 1 or not form.split(_TITLE)[0].strip() or "\n" in form:
                raise ValueError("a label is one line, with one {title} and some text before it")
        prefixes = "|".join(re.escape(form.split(_TITLE)[0]) for form in self.labels.values())
        # A paragraph of its own, where `place` puts it.
        object.__setattr__(self, "_placed", re.compile(
            rf"(?:\A|\n\n)(?:{prefixes})[^\n]+(?=\n|\Z)"))

    # -- the line --------------------------------------------------------------------------------

    def language(self, language: Any) -> str:
        """The language of ``labels`` for this one ("en-GB" is "en")."""
        lang = str(language or "").strip().lower()[:2]
        return lang if lang in self.labels else self.fallback_language

    def text(self, title: str, language: Any) -> str:
        """The line. ``title`` is already in its form (:func:`title_form`)."""
        return self.labels[self.language(language)].replace(_TITLE, title)

    def _last(self, reply: Any) -> "Optional[re.Match[str]]":
        found = None
        for found in self._placed.finditer(reply if isinstance(reply, str) else ""):
            pass
        return found

    def carries_line(self, reply: Any) -> bool:
        """Is there a paragraph with the FORM of the line? It does not say who wrote it."""
        return self._last(reply) is not None

    def line_in(self, reply: Any) -> str:
        """That paragraph, or ``""``. For a voice note, which should not read it aloud."""
        found = self._last(reply)
        return found.group(0).strip() if found else ""

    def without_line(self, reply: Any) -> str:
        """:func:`place` undone: the reply without the LAST paragraph of that form, and the rest as
        it was. Only for a reply the line was added to, and it is the caller that knows."""
        found = self._last(reply)
        if found is None:
            return reply if isinstance(reply, str) else ""
        return str(reply[:found.start()] + reply[found.end():])

    # -- the readings ----------------------------------------------------------------------------

    def _folded(self, text: Any) -> str:
        return self.fold(text if isinstance(text, str) else "", punctuation=True,
                         collapse_whitespace=True)

    def says_not_found(self, reply: Any) -> bool:
        """Does the reply say that it found nothing, or does not have the information?"""
        return _NOT_FOUND.search(self._folded(reply)) is not None

    def names_title(self, reply: Any, title: Any) -> bool:
        """Does the reply name the title already? The whole of it, folded, as whole words."""
        needle = self._folded(title)
        return bool(needle) and f" {needle} " in f" {self._folded(reply)} "

    def _survived(self, ctx: Any, records: "list[Any]") -> bool:
        """Did the attempt that STAYED read the document? Its successful reads are the last ones of
        the turn, and each left one record."""
        ego = getattr(ctx, "ego_result", None)
        ran = sum(1 for call in (getattr(ego, "tools_executed", None) or [])
                  if str(getattr(call, "tool", "") or "") == self.tool
                  and getattr(call, "ok", False) is True)
        reads = [r for r in records if getattr(r, "outcome", None) in self.read_outcomes]
        return ran > 0 and any(_pairs(r) for r in reads[-ran:])

    # -- the rule --------------------------------------------------------------------------------

    def decide(self, ctx: Any, reply: Any, *, voiced: "Optional[str]", proactive: bool,
               language: Any) -> "tuple[str, str]":
        """``(outcome, line)``: what the rule decides, whatever the switches say. The line comes
        only with ``added``. ``("", "")`` for a turn that consulted no document.

        ``reply`` is the reply about to go out. ``voiced`` is the one the voice wrote, kept from
        before the rules that may replace it; ``None`` when the caller does not have it, and then
        nothing is cited. Never raises."""
        try:
            meta = getattr(ctx, "metadata", None)
            records = meta.get(self.records_key) if isinstance(meta, Mapping) else None
            if not isinstance(records, list) or not records:
                return "", ""
            return self._decide(ctx, records, reply if isinstance(reply, str) else "",
                                voiced=voiced, proactive=proactive, language=language)
        except Exception as exc:  # noqa: BLE001 - a courtesy is never the reason a turn dies
            logger.debug("source_line_unreadable error=%s", type(exc).__name__)
            return f"{SKIPPED}:unreadable", ""

    def _decide(self, ctx: Any, records: "list[Any]", reply: str, *, voiced: "Optional[str]",
                proactive: bool, language: Any) -> "tuple[str, str]":
        def skip(reason: str) -> "tuple[str, str]":
            return f"{SKIPPED}:{reason}", ""

        documents = shown_documents(records)
        if not documents:
            return skip("nothing_shown")
        if len(documents) > 1:
            return skip("several")
        title = title_form(documents[0][1], limit=self.title_max)
        if not title:
            return skip("untitled")
        if self.title_refused(title) is not False:
            return skip("title_refused")
        if proactive is not False:
            return skip("proactive")
        stop = str(getattr(ctx, "stop_reason", "") or "")
        if stop == "scope_blocked":
            return skip("scope_refusal")
        if stop == "human_handoff" or getattr(ctx, "needs_handoff", False):
            return skip("handoff")
        guards = self.guards(ctx)
        if guards.readable is not True:
            return skip("unreadable")
        if guards.judge_approved is False:
            return skip("exhausted")
        if stop not in ("", "completed"):
            return skip("stop_reason")
        known = isinstance(voiced, str)
        if (not reply.strip() or (known and reply != voiced)
                or (not known and self.trust_unknown_voice is not True)):
            return skip("swapped")
        if guards.voiced is not True:
            return skip("not_voiced")
        if guards.held:
            return skip("held")
        if guards.committed:
            return skip("committed")
        if guards.repaired:
            return skip("net")
        if getattr(ctx, "consult_result", None) is not None:
            return skip("consulted")
        if not self._survived(ctx, records):
            return skip("discarded_read")
        if self.says_not_found(reply):
            return skip("negative")
        if self.names_title(reply, title):
            return ALREADY, ""
        line = self.text(title, language)
        lang = self.language(language)
        if (self.affirms_send(line, lang) is not False
                or self.promises_send(line, lang) is not False):
            return skip("title_reads_as_claim")
        return ADDED, line

    def cite(self, ctx: Any, reply: Any, *, voiced: "Optional[str]", proactive: bool,
             language: Any, enabled: bool, wanted: bool) -> str:
        """The line to add to this reply, or ``""``. Stamps the outcome on the turn.

        ``enabled`` is the deployment's switch, and only ``True`` writes. ``wanted`` is the
        persona's (:func:`line_wanted`). Place the line with :func:`place`. Never raises."""
        meta = getattr(ctx, "metadata", None)
        if isinstance(meta, Mapping) and meta.get(SOURCE_CITED_KEY) == DISABLED:
            return ""                      # `strip_if_disabled` already settled this turn
        outcome, line = self.decide(ctx, reply, voiced=voiced, proactive=proactive,
                                    language=language)
        if not outcome:
            return ""
        if outcome == ADDED and enabled is not True:
            outcome = WOULD_ADD
        elif outcome in (ADDED, ALREADY) and wanted is not True:
            outcome = DISABLED
        if isinstance(meta, dict):
            meta[SOURCE_CITED_KEY] = outcome
        logger.info("source_line outcome=%s", outcome)
        return line if outcome == ADDED else ""

    def strip_if_disabled(self, ctx: Any, reply: Any, *, enabled: bool, wanted: bool) -> Any:
        """The reply without a source line the VOICE wrote by itself, for a persona that does not
        show the line, on a turn that consulted a document. In shadow, and in every other case, the
        reply comes back as it is.

        This REPLACES the reply. Run it before you record whether the contact read what the voice
        wrote, and before :meth:`cite`. Never raises."""
        if not isinstance(reply, str) or wanted is True or enabled is not True:
            return reply
        meta = getattr(ctx, "metadata", None)
        if not isinstance(meta, dict) or not self.carries_line(reply):
            return reply
        records = meta.get(self.records_key)
        if not isinstance(records, list) or not records:
            return reply
        meta[SOURCE_CITED_KEY] = DISABLED
        logger.info("source_line outcome=%s", DISABLED)
        return self.without_line(reply)

    def voiced_turns(self, store: Any, *, outcome_of: "Callable[[Any], Any]") -> "VoicedTurns":
        """``store`` as a pass that reads the conversations again with a model should see it.
        ``outcome_of(row)`` is the outcome a row of ``traces_for_session`` carries."""
        return VoicedTurns(store, self, outcome_of)


class VoicedTurns:
    """A turn store whose ``load_turns`` gives each reply without the line the application added.
    Everything else is the store underneath.

    The FACT decides, not the form: a line the voice wrote stays. When the traces cannot be read
    nothing is taken off. The records are copies, and at most one read of the traces is made, none
    when no reply has the form."""

    def __init__(self, store: Any, rule: SourceLine, outcome_of: "Callable[[Any], Any]") -> None:
        self._store = store
        self._rule = rule
        self._outcome_of = outcome_of

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)

    async def load_turns(self, session_id: str, *, scope: str) -> "list[Any]":
        """The turns of ONE session. ``scope`` is required: two tenants may hold the same session
        id, and a forgotten scope would read the wrong one."""
        turns = list(await self._store.load_turns(session_id, scope=scope))
        carries = self._rule.carries_line
        if not any(carries(getattr(t, "response", None)) for t in turns):
            return turns
        try:
            traces = await self._store.traces_for_session(session_id, scope=scope)
            added = {t.turn_n for t in traces if self._outcome_of(t) == ADDED}
            return [dataclasses.replace(t, response=self._rule.without_line(t.response))
                    if t.turn_n in added and carries(t.response) else t for t in turns]
        except Exception as exc:  # noqa: BLE001 - without the fact, nothing is taken off
            logger.warning("source_line_voiced_view_failed error=%s", type(exc).__name__)
            return turns
