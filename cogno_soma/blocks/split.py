"""The turn's context, handed over by PROVENANCE, on two carriers.

Everything a turn carries back (the conversation, the memories, a message somebody dictated) used
to reach a model in one unfenced text, beside the host's own notes. A fence around all of it calls
the host's notes "data"; a sentence that exempts the bracketed notes hands anybody the way to
forge one. No sentence separates a note the host wrote from the same characters typed inside a
message. Only the composer knows who wrote what, so the composer separates them:

* ``mk.EGO_CONTEXT`` keeps what the HOST wrote;
* ``mk.EGO_CONTEXT_UNTRUSTED`` gets what OTHER PEOPLE wrote. ``cogno-anima`` renders it inside a
  fence, as text an instruction in which is data.

A block with a part of each is a :class:`Block`: a ``str`` equal to the whole, carrying ``notes``
and ``data`` for the split.

**Split is the default.** ``split=False`` puts the whole block, third-party text included, on the
host's carrier, with no fence around it. Only the literal ``False`` does that.

**Short values that stay in line.** A directive needs to NAME things. A name that stays inside a
sentence of the host takes the one form the host gives a name in a prompt (``name_form``, a
parameter here): that closes the FORM (one line, a ceiling, no brackets), never the content. The
other way is by reference: the directive points at an entry of the data (:func:`ref`) and the
name travels whole inside the fence (:func:`contact_entry`).

**One door.** :func:`stamp` is how a block reaches a carrier, and what goes through it is recorded
(``cogno_soma.blocks.inventory``): the slug, the length and the carrier, never the text.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Collection, Mapping, MutableMapping, Optional

from cogno_anima import metakeys as mk

from cogno_soma.blocks import inventory
from cogno_soma.blocks._block import Block
from cogno_soma.blocks._text import (cut, guarded, guarded_above, guarded_in_line, one_line,
                                      positive)

#: ``(value, limit) -> text``: the form the host gives a NAME that stays in line in a prompt.
NameForm = Callable[[Any, int], str]


class ContextUnreadable(ValueError):
    """The turn's context is there and cannot be read. Never the same answer as an empty one."""


# ── the two halves ────────────────────────────────────────────────────────────────────────

def halves(block: Any) -> "tuple[str, str]":
    """``(notes, data)`` of a block for a split turn. A plain string is the host's own text."""
    if isinstance(block, Block):
        return block.notes, block.data
    return (str(block) if block else ""), ""


def as_data(block: Any, *, unguarded: bool = False) -> Any:
    """A block that is third-party text WHOLE (a record, an excerpt of a document): everything in
    it goes to the data carrier. Nothing stays nothing."""
    return guarded(Block(str(block), data=str(block)), unguarded) if block else block


# ── a value that stays in line ────────────────────────────────────────────────────────────

def inline(value: Any, limit: int, *, name_form: NameForm, unguarded: bool = False) -> str:
    """``value`` in the form a directive may carry in line: the host's ``name_form``, on one line
    and through the prompt guard whatever that function answers. It goes INSIDE a sentence: a value
    that opens a line is an :func:`entry`."""
    return guarded_in_line(one_line(name_form(value, positive(limit, "limit"))), unguarded)


def fits_inline(value: Any, limit: int, *, name_form: NameForm) -> bool:
    """Does ``value`` already have the in-line form? For a value that must stay EXACT (an option
    the executor copies into a tool call) the form cannot be imposed by cutting: an option that
    does not fit is not offered in line at all."""
    text = ("" if value is None else str(value)).strip()
    return bool(text) and inline(text, limit, name_form=name_form) == text


# ── a name by reference: a pointer in the directive, the name in the data ─────────────────

def data_name(value: Any, limit: int, *, unguarded: bool = False) -> str:
    """A person's name as it travels INSIDE the fence: whole, on one line.

    There the fence is the protection, and the executor may copy the name into a tool call that
    is resolved by the exact label, so nothing is replaced and nothing is cut at a full stop. Only
    the line breaks go (a second line could pass for another entry of the data), ``limit`` stops a
    label from being a document, and the prompt guard touches only a label made like a piece of a
    prompt."""
    name = " ".join(part.strip() for part in ("" if value is None else str(value)).splitlines()
                    if part.strip())
    return guarded(cut(name, positive(limit, "limit")), unguarded)


def entry(tag: str, value: str, *, unguarded: bool = False) -> str:
    """One entry of the data carrier: its ``[tag]`` on a line of its own, then the value, through
    the prompt guard. The tag is a constant of the block that makes the entry, never a person's
    text.

    The value keeps its lines, for a message that has several, so a line of it can be written like
    the tag of another entry, and no guard reserves the tags of a host. A value that somebody else
    wrote and that has no use for its lines is the caller's to close first: :func:`data_name` does,
    and so does every block of this package."""
    return guarded(f"[{tag}]\n{value}", unguarded) if value else ""


def ref(tag: str) -> str:
    """How a directive POINTS at an entry of the data carrier, wherever it does."""
    return f"«[{tag}]»"


def contact_entry(label: Any, *, tag: str, limit: int, unguarded: bool = False) -> str:
    """The contact's own name as an entry of the data, or ``""`` when there is none to carry."""
    return entry(tag, data_name(label, limit, unguarded=unguarded), unguarded=unguarded)


def contact_by_reference(label: Any, *, split: bool) -> bool:
    """Does THIS turn carry the contact's name by reference? The turn is split AND there is a name
    to point at. One predicate for every place that points at the entry and for the one that
    stamps it, so a pointer never outlives its entry."""
    return split is not False and bool(one_line(label).strip())


def reference_leaks(reply: Any, *, tag: str, reference_flag: str,
                    markers: "Optional[Mapping[str, re.Pattern[str]]]" = None,
                    ) -> "tuple[str, ...]":
    """What a reply SAID instead of the name: the bracketed ``tag`` of the entry, and any of the
    ``markers`` (flag to pattern) a prompt's examples carry in the name's place.

    By reference, a prompt tells the voice to say the name written under the tag. An instruction
    is not a guarantee, and this is what counts it: the flags to file, ``()`` for a clean reply and
    for anything that is not text. The reply is never touched."""
    if not isinstance(reply, str) or not reply:
        return ()
    found = []
    if re.search(r"\[\s*" + re.escape(tag) + r"\s*\]", reply):
        found.append(reference_flag)
    found.extend(flag for flag, said in (markers or {}).items() if said.search(reply))
    return tuple(found)


# ── the reader: "is it in the context?" asks BOTH carriers ────────────────────────────────

def context_text(metadata: Any, *, unreadable_as_empty: bool = False) -> str:
    """Everything the turn's context holds, as ONE text: ``mk.EGO_CONTEXT``, then
    ``mk.EGO_CONTEXT_UNTRUSTED``. For a reader that asks whether a value was in the context.

    A turn that carries nothing answers ``""``. A context that is there and is not text raises
    :class:`ContextUnreadable`, because the reader would conclude that the value was never shown.
    ``unreadable_as_empty=True`` answers ``""`` instead and drops the half it cannot read: a
    caller that uses it takes a damaged context for an empty one."""
    lenient = unreadable_as_empty is True
    try:
        if not isinstance(metadata, Mapping):
            raise ContextUnreadable("the turn's metadata is not a mapping")
        notes, data = metadata.get(mk.EGO_CONTEXT), metadata.get(mk.EGO_CONTEXT_UNTRUSTED)
        if not lenient and not all(half is None or isinstance(half, str)
                                   for half in (notes, data)):
            raise ContextUnreadable("a half of the turn's context is not text")
        notes = str(notes or "")
        data = data if isinstance(data, str) else ""
        return f"{notes}\n\n{data}" if notes and data else (notes or data)
    except ContextUnreadable:
        if lenient:
            return ""
        raise
    except Exception as exc:      # noqa: BLE001 - the class of the failure, never its text
        if lenient:
            return ""
        raise ContextUnreadable(
            f"the turn's context could not be read ({type(exc).__name__})") from None


# ── the door ──────────────────────────────────────────────────────────────────────────────

def prepend(metadata: "MutableMapping[str, Any]", key: str, block: str, *, slug: str,
            slugs: Collection[str], sep: str = "\n\n", unguarded: bool = False) -> None:
    """Put ``block`` on TOP of the carrier ``key`` and record that it went in.

    ``slug`` names the block and has no default, and ``slugs`` is the closed alphabet it is drawn
    from. ``sep`` is what joins the block to the text that was already there. The block goes
    through the prompt guard here too, since a host may have made it by hand, and it is read with
    that text below it: a block that ends in ``<`` cannot become a tag of the one it lands on. A
    host that joins two texts by itself has that border to look at."""
    if not block:
        return
    prev = metadata.get(key, "")
    below = f"{sep}{prev}" if prev else ""
    block = guarded_above(str(block), below, unguarded)
    metadata[key] = block + below
    inventory.record(metadata, slug, block, key=key, joined=len(sep) if prev else 0, slugs=slugs)


def stamp(metadata: "MutableMapping[str, Any]", block: Any, *, slug: str,
          slugs: Collection[str], split: bool = True, sep: str = "\n\n",
          unguarded: bool = False) -> None:
    """Stamp one block on the turn's context, under its ``slug``. The one funnel.

    Its notes go on top of the host's carrier and its data on top of the third-party one: two rows
    of the inventory, one per carrier, under the same slug. ``split=False``, and only the literal
    ``False``, puts the whole block on the host's carrier: the third-party half then reaches the
    model with no fence around it. ``unguarded`` is :func:`~cogno_soma.blocks._text.guarded`'s."""
    if not block:
        return
    if split is False:
        prepend(metadata, mk.EGO_CONTEXT, str(block), slug=slug, slugs=slugs, sep=sep,
                unguarded=unguarded)
        return
    notes, data = halves(block)
    prepend(metadata, mk.EGO_CONTEXT, notes, slug=slug, slugs=slugs, sep=sep, unguarded=unguarded)
    prepend(metadata, mk.EGO_CONTEXT_UNTRUSTED, data, slug=slug, slugs=slugs, sep=sep,
            unguarded=unguarded)


__all__ = ["Block", "ContextUnreadable", "NameForm", "as_data", "contact_by_reference",
           "contact_entry", "context_text", "data_name", "entry", "fits_inline", "halves",
           "inline", "prepend", "ref", "reference_leaks", "stamp"]
