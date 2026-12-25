"""What every builder of this package does to a text: one line, the prompt guard, a template.

**The guard.** The library that renders a turn's prompts, ``cogno-anima``, owns the prompt guard,
and it guards the two context carriers when it renders them. A block of this package goes through
that guard when it is built, whole (:func:`guarded`), for two reasons: some of the blocks are
appended to a prompt and never travel on a carrier, and a block is then safe wherever a host puts
it. It reads the text by its look as well (``cogno_soma.blocks._guard``): every line break of
Unicode, letters borrowed from another script, symbols in a letter's place, brackets of other
scripts, characters that show no ink. The guard changes nothing in clean text and a second pass
changes nothing either, so a clean block that does travel on a carrier reaches the model with the
bytes it would have had anyway.

It is the structural half of the guard (no fence tag, no reserved marker, no reserved header). The
other half breaks the triggers of a tool call, needs the names of the tools on offer, and stays
where those names are: in the rendering of the third-party carrier.
"""

from __future__ import annotations

from string import Formatter
from typing import Any, Iterable

from cogno_soma.blocks._block import Block
from cogno_soma.blocks._guard import defang


def one_line(value: Any) -> str:
    """``value`` on ONE line, with only its line breaks gone: each becomes one space. A text that
    is already one line comes back as it was, inner spaces included."""
    raw = "" if value is None else str(value)
    lines = raw.splitlines()
    return raw if lines == [raw] else " ".join(part.strip() for part in lines if part.strip())


def cut(text: str, limit: int) -> str:
    """``text`` in at most ``limit`` characters, the cut shown by an ellipsis."""
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def flat(value: Any, limit: int) -> str:
    """``value`` as one line with every run of white space collapsed, bounded by :func:`cut`."""
    return cut(" ".join(str(value or "").split()), limit)


def positive(value: Any, name: str) -> int:
    """``value`` when it is a whole number from 1 up, else ``ValueError``. A bound that is zero,
    negative, a float, a boolean or absent is not a bound, and none of them means "no bound"."""
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a whole number from 1 up")
    return value


def guarded(block: Any, unguarded: bool = False) -> Any:
    """``block`` through the prompt guard: a :class:`Block` in its three texts, a string in one.

    ``unguarded`` is the escape every builder offers, and only the literal ``True`` opens it. It
    is unsafe: a text a person typed can then carry a header or a fence of the prompt it lands
    in. It exists for a host that guards the finished prompt itself."""
    if unguarded is True or not block:
        return block
    if isinstance(block, Block):
        return Block(defang(str(block)), notes=defang(block.notes), data=defang(block.data))
    return defang(str(block))


def guarded_above(text: str, below: str, unguarded: bool = False) -> str:
    """A text that is about to go right above ``below``, through the guard: each of the two may be
    harmless and the first still open what the second one finishes."""
    return text if unguarded is True else defang(text, below)


def guarded_in_line(value: str, unguarded: bool = False) -> str:
    """A one-line value that goes INSIDE a sentence of the host, through the guard: a header is
    one only at the start of a line, so the value keeps a ``#`` it begins with."""
    return value if unguarded is True else defang("." + value)[1:]


def closed(values: "Iterable[Any]", unguarded: bool = False) -> "list[str]":
    """The names a sentence is going to list, each on one line with no blank ends; an empty one is
    no name. ``unguarded=True`` hands them back as they came."""
    if unguarded is True:
        return list(values)
    return [name for name in (one_line(value).strip() for value in values) if name]


def check_templates(owner: Any, fields: "dict[str, Iterable[str]]") -> None:
    """Refuse a wording whose template does not name exactly its placeholders.

    A template is the HOST's text, written once; what a person wrote is only ever a value put in
    it, never parsed. A placeholder that is missing would drop that value in silence, and one that
    nobody fills would fail in the middle of a turn, so both are refused when the wording is made.
    The message names the field, never its text. A field with no placeholder is plain text: it is
    used as it is, braces and all, and only a blank one is refused."""
    for name, wanted in fields.items():
        template = getattr(owner, name)
        if not isinstance(template, str) or not template.strip():
            raise ValueError(f"{type(owner).__name__}.{name} must be a text")
        if not wanted:
            continue
        try:
            parsed = list(Formatter().parse(template))
        except ValueError:
            raise ValueError(f"{type(owner).__name__}.{name} is not a template") from None
        found = {field for _text, field, _spec, _conv in parsed if field is not None}
        plain = all(not spec and not conv for _text, field, spec, conv in parsed
                    if field is not None)
        if found != set(wanted) or not plain:
            raise ValueError(f"{type(owner).__name__}.{name} must name exactly the placeholders "
                             f"{sorted(wanted)}")
