"""Which record of the application the conversation is about.

A contact registers a company, or looks one up, and the next message says "plan its week". The
FOCUS is the last record the turn touched: a reference (an id and a name) that travels in the
session state and stays until another one takes its place. Never the record's data, which changes:
read that when you need it.

* **Only a call that RETURNS one record moves the focus.** Its result is a mapping with an id. A
  list, a miss and "which one do you mean?" come back as prose, and :func:`read_payload` reads
  nothing from prose. ``tools`` names the tools that may move it: a listing does not choose.
* **A failed call moves nothing**, and neither does a result that cannot be read. A wrong focus is
  worse than none, because the reply stays plausible.
* Every attempt of the turn counts, a discarded one included: the record it created exists.

:func:`entity_block` shows the record to a persona, as data with its origin on the first line.
"""

from __future__ import annotations

import ast
from typing import Any, Collection, Iterable, Mapping, Optional

from cogno_anima.security.prompt_guard import defang_structure

__all__ = ["PAYLOAD_LIMIT", "FIELD_LIMIT", "carry_focus", "entity_block",
           "focus_from_executions", "read_payload"]

#: A result longer than this is not one record.
PAYLOAD_LIMIT = 65_536
#: A field longer than this is cut in :func:`entity_block`.
FIELD_LIMIT = 2_000


def read_payload(raw: Any, *, max_chars: int = PAYLOAD_LIMIT) -> "Optional[dict[Any, Any]]":
    """The mapping a tool returned, or ``None``. A tool result is TEXT, and a skill that returns a
    dict is printed as Python writes it, which is not JSON. Only a literal is read, and nothing is
    ever evaluated."""
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text.startswith("{") or len(text) > max_chars:
        return None
    try:
        value = ast.literal_eval(text)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def focus_from_executions(executions: "Optional[Iterable[Any]]", *, tools: "Collection[str]",
                          id_key: str, name_key: str,
                          max_chars: int = PAYLOAD_LIMIT) -> "Optional[dict[str, str]]":
    """The record this turn touched, as ``{id_key: <id>, "name": <name>}``, or ``None``. The LAST
    one wins. ``id_key`` and ``name_key`` are the keys of the tool's own mapping."""
    names = (tools,) if isinstance(tools, str) else tools
    found = None
    for call in executions or ():
        if (str(getattr(call, "tool", "") or "") not in names
                or getattr(call, "ok", False) is not True):
            continue
        payload = read_payload(getattr(call, "result", None), max_chars=max_chars) or {}
        record_id = str(payload.get(id_key) or "").strip()
        if record_id:
            found = {id_key: record_id, "name": str(payload.get(name_key) or "").strip()}
    return found


def carry_focus(previous: "Optional[Mapping[str, str]]",
                touched: "Optional[Mapping[str, str]]") -> "Optional[dict[str, str]]":
    """The focus the turn leaves: the record it touched, or the one that was there."""
    return dict(touched or previous or {}) or None


def _one_line(value: str) -> str:
    return defang_structure(" ".join(value.split()))[:FIELD_LIMIT].rstrip()


def entity_block(name: Any, fields: "Iterable[tuple[str, Any]]", *, name_label: str, header: str,
                 footer: str, raw_values: bool = False) -> str:
    """The record in focus, as a context block: ``header``, a line per field, ``footer``. ``""``
    for a record with no name.

    ``fields`` are ``(label, value)`` pairs in order. An empty one is LEFT OUT, never filled in.
    Say in the ``header`` where the data comes from, or it reads as something the contact said, and
    in the ``footer`` what to do about a field that is not there.

    Somebody typed these values into a form. Each one is written on one line, with the fence tags,
    markers and headers of the pipeline's own prompts broken, and :data:`FIELD_LIMIT` at most.
    ``raw_values=True`` writes them as they are stored: only for values you wrote yourself."""
    def shown(value: Any) -> str:
        text = str(value or "").strip()
        return text if raw_values is True else _one_line(text)

    title = shown(name)
    if not title:
        return ""
    lines = [f"- {name_label}: {title}"]
    lines += [f"- {label}: {text}" for label, text in ((lb, shown(v)) for lb, v in fields) if text]
    return "\n".join([header, *lines, footer])
