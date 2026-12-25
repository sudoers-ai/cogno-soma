"""«I could not find X. Did you mean: A / B?», asked over a refusal of the scope guard.

``cogno-anima`` has a strict selector (``cogno_anima.stages.scope_options``) that runs only on a
refused turn, over a closed list. Its two answers are opposite:

* ``covered``: an option IS what was asked, so the refusal was false and the turn goes on. It is
  never turned into a question, which would hide the false refusal behind options;
* ``suggested``: an option is a NEIGHBOUR of what was asked. Here, and only here, the refusal
  becomes the closed question.

This module builds the list (:func:`closed_options`), decides which options may be NAMED
(:func:`rendered`) and whether the contact's own words may be quoted back (:func:`safe_asked`),
and writes the question (:func:`did_you_mean_text`). The options are only what the system listed,
and the question is written by the host, never by a model.

A tool name may be an option and is never shown: a contact does not read tool names.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Iterable, Mapping, Optional, Sequence

from cogno_anima import default_detector
from cogno_anima.stages.scope_options import (MAX_PICKS, OUTCOME_SUGGESTED,
                                              VALID_SELECTION_OUTCOMES)

from cogno_soma.blocks._text import check_templates, closed, guarded, positive


@dataclass(frozen=True)
class DidYouMeanWording:
    """The question in one language. The host's own text, read by the contact, with no default.
    ``question`` takes ``{what}`` and ``{options}``; ``unnamed`` is the ``{what}`` of a question
    that quotes nothing ("that")."""

    question: str
    unnamed: str

    def __post_init__(self) -> None:
        check_templates(self, {"question": ("what", "options"), "unnamed": ()})


def _line(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def closed_options(rows: "Optional[Iterable[Any]]", tool_names: "Optional[Iterable[Any]]",
                   ) -> "tuple[tuple[str, ...], frozenset[str]]":
    """``(options, sections)``: the closed list the selector may pick from, and the part of it
    that may be SHOWN.

    ``rows`` are the documents the guard itself was shown this turn, already cut to its ceilings:
    ``(title, sections, …)`` each. The caller passes those and no others, so no option is one the
    guard did not see. Sections first, tool names after, no repeats. A row that is not one is
    skipped."""
    sections: "list[str]" = []
    for row in rows or ():
        if not isinstance(row, (tuple, list)) or len(row) < 2:
            continue
        shown = row[1] if isinstance(row[1], (tuple, list)) else ()
        for text in (row[0], *shown):
            line = _line(text)
            if line and line not in sections:
                sections.append(line)
    options = list(sections)
    for name in tool_names or ():
        line = _line(name)
        if line and line not in options:
            options.append(line)
    return tuple(options), frozenset(sections)


def rendered(record: Any, sections: Collection[str], *, limit: int = MAX_PICKS) -> "list[str]":
    """The options the question may NAME: the ``suggested`` ones that are sections this turn
    offered, in the selector's order, at most ``limit``. Any other outcome names nothing."""
    positive(limit, "limit")
    if not isinstance(record, Mapping) or record.get("outcome") != OUTCOME_SUGGESTED:
        return []
    allowed = set(sections or ())
    picked = [o for o in record.get("suggested") or () if isinstance(o, str) and o in allowed]
    return list(dict.fromkeys(picked))[:limit]


def quotable(text: str) -> str:
    """``text`` when the ecosystem's one detector finds no personal datum in it, else ``""``.
    The reply that quotes it does not go through the voice's own net. A detector that fails is a
    text that is not quoted."""
    if not text:
        return ""
    try:
        return "" if default_detector().detect(text) else text
    except Exception:  # noqa: BLE001 - not checked, not quoted
        return ""


def safe_asked(record: Any) -> str:
    """The ``{what}`` of the question: the record's ``asked`` (the selector already required it to
    be in the contact's message, word for word), or ``""`` when it may not be quoted."""
    return quotable(_line(record.get("asked")) if isinstance(record, Mapping) else "")


def did_you_mean_text(asked: str, options: Sequence[str], *, wording: DidYouMeanWording) -> str:
    """The closed question, in the wording of the contact's language. With no option there is
    nothing to ask, and it is ``""``. The names are third-party text and the question goes into a
    reply, which the next turn reads: each is closed to one line, and the whole goes through the
    prompt guard."""
    names = closed(options or ())
    if not names:
        return ""
    quoted = " ".join(str(asked or "").split())
    return guarded(wording.question.format(what=f'"{quoted}"' if quoted else wording.unnamed,
                                           options=" / ".join(names)))


def trace_entry(record: Any, *, rendered_count: int) -> "Optional[dict[str, Any]]":
    """What a trace says of it: the ``outcome`` and COUNTS, never a title nor the words asked.
    ``None`` when the selector did not run in this turn."""
    outcome = record.get("outcome") if isinstance(record, Mapping) else None
    if not isinstance(outcome, str) or outcome not in VALID_SELECTION_OUTCOMES:
        return None

    def count(value: Any) -> int:
        return value if type(value) is int and value >= 0 else 0

    picked = [o for key in ("covered", "suggested") for o in (record.get(key) or ())
              if isinstance(o, str)]
    return {"outcome": outcome, "offered": count(record.get("offered")),
            "discarded": count(record.get("discarded")), "picked": len(picked),
            "covered_unsupported": count(record.get("covered_unsupported")),
            "rendered": count(rendered_count)}


__all__ = ["DidYouMeanWording", "closed_options", "did_you_mean_text", "quotable", "rendered",
           "safe_asked", "trace_entry"]
