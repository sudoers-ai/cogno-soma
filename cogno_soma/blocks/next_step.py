"""The NEXT STEP a persona may propose when a specialist hands the conversation back.

The specialist's summary says what it FOUND OUT. Two of those findings fit something the receiving
persona does: a company (it may have to be registered) and a date (it may have to be scheduled).
This module is a deterministic detector over that summary, and the text of the block that carries
what it found. It decides nothing, writes nothing and calls no tool: the block tells the model to
CHECK first and to ask ONE question, and the confirmation gate still holds the write.

**No finding, no block**: :func:`next_step_block` answers ``""``, and the turn is the one it would
have been.

**Only the VALUE of a row is read for a date, never its question.** A question often carries an
example ("which month? e.g. October"), and a detector that read it would propose the example for
ever. The question serves one purpose: saying whether the row is about the company.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Collection, Iterable, Mapping, Optional, Sequence

from cogno_soma.blocks._block import Block
from cogno_soma.blocks._names import SearchName, the_one
from cogno_soma.blocks._text import check_templates, guarded, one_line
from cogno_soma.blocks.split import NameForm, inline

#: The two kinds of finding. A closed alphabet: compare with these, never with a literal.
HOOK_COMPANY = "company"
HOOK_SCHEDULE = "schedule"

#: What counts as a DATE in a value, in Portuguese and already folded, for a caller to pass: the
#: detector has no language of its own. LANGUAGE data. Conservative
#: on purpose: each form can only be a date or a time, and none is a word that appears alone in
#: prose. "por semana" (a frequency) is not one; "proxima semana" (a moment) is.
PORTUGUESE_DATES = re.compile("|".join((
    r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
    r"\b(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro"
    r"|novembro|dezembro)\b",
    r"\b(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?\b",
    r"\b\d{1,2}\s*h(?:\s*\d{2})?\b",
    r"\b\d{1,2}:\d{2}\b",
    r"\bdia\s+\d{1,2}\b",
    r"\b(?:hoje|amanha|depois de amanha)\b",
    r"\b(?:proxima|proximo)\s+(?:semana|mes|segunda|terca|quarta|quinta|sexta)\b",
    r"\bsemana que vem\b",
)))


@dataclass(frozen=True)
class Hook:
    """One finding. ``subject`` travels as it was written: it is what the contact will be told."""

    kind: str
    subject: str
    ask: str = ""


def _rows(items: "Iterable[Mapping[str, object]]") -> "list[tuple[str, str]]":
    """The usable rows, as ``(question, value)``. A row with no value is a question that was
    asked, not a finding, and a row that is no mapping is skipped."""
    pairs = [(str(i.get("ask") or "").strip(), str(i.get("value") or "").strip())
             for i in items or () if isinstance(i, Mapping)]
    return [(ask, value) for ask, value in pairs if value]


def company_candidates(items: "Iterable[Mapping[str, object]]", *,
                       company_asks: Collection[str],
                       fold: "Callable[[str], str]") -> "tuple[str, ...]":
    """The names of companies the summary carries, BEFORE knowing which are registered: with none,
    the caller has no list to fetch."""
    return tuple(value for ask, value in _rows(items)
                 if any(m in fold(ask) for m in company_asks))


def detect_hooks(items: "Iterable[Mapping[str, object]]", *, registered: Collection[str],
                 company_asks: Collection[str], fold: "Callable[[str], str]",
                 dates: "re.Pattern[str]",
                 search_name: "Optional[SearchName]" = None) -> "tuple[Hook, ...]":
    """What this summary offers, in the order it should be proposed: a company first, since there
    is nobody to schedule for without one.

    ``registered`` are the names the host already has, and one of them is no finding: an exactly
    equal name, or the one the host's ``search_name`` is sure of (``cogno_soma.blocks._names``).
    It is required: a caller that could not read its list says so with an empty one, and the
    wording of the block has to send the model to check. ``company_asks`` are the words, folded,
    that make a QUESTION one about the company; that row is then never read for a date. ``dates``
    is what a date looks like in the language of the summary, folded."""
    known = list(dict.fromkeys(n for n in (str(r or "").strip() for r in registered or ()) if n))
    companies: "list[Hook]" = []
    schedule: "list[Hook]" = []
    for ask, value in _rows(items):
        asked = fold(ask)
        if any(m in asked for m in company_asks):
            if not the_one(value, known, search_name):
                companies.append(Hook(HOOK_COMPANY, value, ask))
        elif dates.search(fold(value)):
            schedule.append(Hook(HOOK_SCHEDULE, value, ask))
    return tuple(companies + schedule)


@dataclass(frozen=True)
class NextStepWording:
    """The lines of the block. The host's own text, with no default. ``company`` and ``schedule``
    take ``{subject}``, and each has to send the model to CHECK before it proposes: a summary says
    that something was mentioned, never that it is missing."""

    header: str
    company: str       # {subject}
    schedule: str      # {subject}
    closing: str

    def __post_init__(self) -> None:
        check_templates(self, {"header": (), "company": ("subject",), "schedule": ("subject",),
                               "closing": ()})


def next_step_block(hooks: "Sequence[Hook]", *, wording: NextStepWording, name_form: NameForm,
                    name_limit: int, unguarded: bool = False) -> str:
    """The block, or ``""`` when nothing was found.

    A :class:`~cogno_soma.blocks.split.Block` with no data half: the subject is a short value a
    summary produced, and a directive has to name it. On a split turn it stays in line in the
    host's form of a name, which closes its form and not its content."""
    usable = [h for h in (hooks or ()) if getattr(h, "kind", "") and getattr(h, "subject", "")]
    raw = unguarded is True
    whole = _render([Hook(h.kind, h.subject if raw else one_line(h.subject)) for h in usable],
                    wording)
    if not whole:
        return ""
    closed = [Hook(h.kind, inline(h.subject, name_limit, name_form=name_form,
                                  unguarded=unguarded)) for h in usable]
    return guarded(Block(whole, notes=_render([h for h in closed if h.subject], wording)),
                   unguarded)


def _render(hooks: "Sequence[Hook]", wording: NextStepWording) -> str:
    template = {HOOK_COMPANY: wording.company, HOOK_SCHEDULE: wording.schedule}
    lines = [template[h.kind].format(subject=h.subject) for h in hooks if h.kind in template]
    return "\n".join([wording.header, *lines, wording.closing]) if lines else ""


__all__ = ["HOOK_COMPANY", "HOOK_SCHEDULE", "Hook", "NextStepWording", "PORTUGUESE_DATES",
           "company_candidates", "detect_hooks", "next_step_block"]
