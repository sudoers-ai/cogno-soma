"""``BlockTable``: which block comes first in a turn's context, whose text it is, and when it is there.

A host that stamps its blocks one after another keeps their order in the order of the lines of a
function: each block goes on TOP of the last, so the function reads from the bottom of the prompt to
the top, and a line moved for another reason moves the prompt. The table is that order written down,
as the model reads it: the first row is the top.

* **The host fills it.** A slug is an opaque name of the host's, and it is what a trace keeps
  (``cogno_soma.blocks.inventory``). The text of a block is handed over on each turn, already made:
  nothing here makes one up, and nothing here has a sentence of its own.
* **A row says who wrote the text**, and the block travels on the carrier of whoever did:
  :data:`HOST`, :data:`THIRD_PARTY`, or :data:`MIXED` for a ``split.Block`` with a half of each.
* **A row may ask for conditions**, by name, and the turn answers each one with ``True`` or ``False``.
  The boolean the row asks for lets the block in and the other keeps it out. A block with a text and a
  condition nobody answered is an error: it is never left out in silence, since it may be a rule.
* **What does not change comes first.** A provider's prompt cache serves again only an identical
  beginning, so a row marked ``stable`` may not come under one that is not: the table refuses that
  order when it is made. The order is never changed in silence, and a later call of the same turn that
  would change it, or repeat a block, is refused too.

Everything goes in by ``cogno_soma.blocks.split.stamp``: through the prompt guard, on the two
carriers, and recorded. A mistake of the host (a block with no row, a condition with no answer, a value
that is no text, a block out of its place) is an error before a byte is written, so a turn never carries
half of a table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping, NamedTuple, Optional

from cogno_soma.blocks.inventory import CONTEXT_BLOCKS_KEY
from cogno_soma.blocks.split import Block, as_data, halves, stamp

#: The host's own words. A plain string goes on the host's carrier; a ``split.Block`` says by itself
#: which half of it is not the host's.
HOST = "host"
#: A block with a part of each. Only a ``split.Block`` knows which part is whose, so a plain string
#: in this row, one that lost its halves on the way, is taken whole for somebody else's text.
MIXED = "mixed"
#: Somebody else's words, whole: a record, an excerpt, a summary a model wrote.
THIRD_PARTY = "third_party"

SOURCES: "tuple[str, ...]" = (HOST, MIXED, THIRD_PARTY)

_SLUG = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


@dataclass(frozen=True)
class Row:
    """The place of one block. ``slug`` and ``source`` have no default: whose words a block carries
    is a thing to say, and never one to guess. Two slugs that differ only in their capitals are the
    same one, and a table refuses them."""

    slug: str
    source: str
    #: ``{condition: the boolean that lets the block in}``. Empty: the block goes in whenever it has
    #: a text.
    when: "Mapping[str, bool]" = field(default_factory=dict)
    #: The text of others in this block stays inside the fence on a turn that does not split its
    #: context (``stamp(split=False)``) too.
    always_split: bool = False
    #: The same bytes on every turn the block is in.
    stable: bool = False
    #: What joins the block to the text under it: one line break or more.
    sep: str = "\n\n"

    def __post_init__(self) -> None:
        if not isinstance(self.slug, str) or not _SLUG.fullmatch(self.slug):
            raise ValueError("a slug is one word of plain letters, digits and low lines, up to 64")
        if self.source not in SOURCES:
            raise ValueError(f"{self.slug}: source must be one of {', '.join(SOURCES)}")
        if not isinstance(self.when, Mapping) or not all(
                isinstance(name, str) and name and type(wanted) is bool
                for name, wanted in self.when.items()):
            raise ValueError(f"{self.slug}: when must map the name of a condition to a boolean")
        if type(self.always_split) is not bool or type(self.stable) is not bool:
            raise ValueError(f"{self.slug}: always_split and stable must be booleans")
        if not isinstance(self.sep, str) or not self.sep or self.sep.strip("\n"):
            raise ValueError(f"{self.slug}: sep must be one line break or more")
        object.__setattr__(self, "when", MappingProxyType(dict(self.when)))


class Placed(NamedTuple):
    """What one :meth:`BlockTable.stamp` did, by slug, from the top down. No text."""

    #: The blocks that went in.
    slugs: "tuple[str, ...]"
    #: The blocks that had a text and stayed out: a condition of the row was answered with the other
    #: boolean, or a ``split.Block`` had no half to file.
    withheld: "tuple[str, ...]"


class BlockTable:
    """The blocks of a turn, in the order a model reads them.

    Make it once, when the host starts; it keeps nothing of a turn. A block that enters later in the
    turn, by another hook, has its row here too: :meth:`stamp` puts what it is given above what is
    already there, so the row of a later block belongs above the earlier ones."""

    def __init__(self, rows: "Iterable[Row]") -> None:
        self._rows = tuple(rows)
        if not all(isinstance(row, Row) for row in self._rows):
            raise TypeError("a table is made of Row")
        self._slugs = tuple(row.slug for row in self._rows)
        if len({slug.casefold() for slug in self._slugs}) != len(self._slugs):
            raise ValueError("two rows have the same slug, whatever its capitals")
        self._conditions = frozenset(name for row in self._rows for name in row.when)
        changing = False
        for row in self._rows:
            if row.stable and changing:
                raise ValueError(f"{row.slug}: a stable row may not come under one that changes")
            changing = not row.stable

    @property
    def slugs(self) -> "tuple[str, ...]":
        """The closed alphabet of the table, from the top down: what ``cogno_soma.blocks`` asks for
        as ``slugs``."""
        return self._slugs

    def stamp(self, metadata: "dict[str, Any]",
              blocks: "Mapping[str, Optional[str]]", *,
              conditions: "Optional[Mapping[str, Any]]" = None,
              split: bool = True, unguarded: bool = False) -> Placed:
        """Put ``blocks`` (slug to text) on the turn's context, in the order of the table.

        Call it from ``Hooks.before_turn``: the layers ``SessionRunner`` composed are there by then,
        and the blocks go above them. Each call goes above what the call before it wrote, so it runs
        once per hook, and every block of a later call has its row above the ones that are there: one
        that is there already, or that belongs under one that is, is a ``ValueError``. What is there is
        read off the record of the door (``cogno_soma.blocks.inventory``), which knows a block by its
        slug and is kept in a ``dict`` only. A text put on the context in another way is not seen. A
        block with no text is not there; so is one whose conditions are not met.

        A text is a ``str`` or a ``split.Block``, and no other class: another package's lookalike of
        ``Block`` would pass for the host's own text and lose its halves in silence. Each half of a
        ``Block`` is a plain ``str``: any other value, a ``Block`` too, is a ``TypeError``. ``conditions``
        answers what the rows ask for, by name, with ``True`` or ``False``: for a row whose block has a
        text, no answer, ``None`` or any other value is a ``ValueError``.

        ``split`` and ``unguarded`` are ``split.stamp``'s, with the same one literal that opens each:
        ``split=False`` puts the text of others on the host's carrier, out of the fence, in every row
        that is not ``always_split``; ``unguarded=True`` skips the prompt guard."""
        if not isinstance(metadata, dict):
            raise TypeError("the turn's metadata must be a dict")
        said = {} if conditions is None else conditions
        for given, known, what in ((blocks, self._slugs, "block"),
                                   (said, self._conditions, "condition")):
            if not isinstance(given, Mapping):
                raise TypeError(f"the {what}s of a turn must be a mapping")
            strange = sum(name not in known for name in given)
            if strange:
                raise ValueError(f"{strange} {what}(s) handed over with no row in the table")
        for slug, block in blocks.items():
            if not (block is None or type(block) is str or isinstance(block, Block)):
                raise TypeError(f"{slug}: a block is a str or a split.Block, "
                                f"not {type(block).__name__}")
            if isinstance(block, Block) and not all(type(half) is str for half in halves(block)):
                raise TypeError(f"{slug}: both halves of a split.Block must be str, and one is not")
        for row in self._rows:
            for name in row.when if blocks.get(row.slug) else ():
                if type(said.get(name)) is not bool:
                    raise ValueError(f"{row.slug}: the condition {name} was not answered True or False")
        going: "list[tuple[Row, str, bool]]" = []
        withheld: "list[str]" = []
        for row in self._rows:
            block = blocks.get(row.slug)
            if not block:
                continue
            apart = split is not False or row.always_split
            if row.source == THIRD_PARTY or (row.source == MIXED and not isinstance(block, Block)):
                block = as_data(block, unguarded=unguarded)
            if (all(said[name] is wanted for name, wanted in row.when.items())
                    and (not apart or any(halves(block)))):
                going.append((row, block, apart))
            else:
                withheld.append(row.slug)
        placed = tuple(row.slug for row, _block, _apart in going)
        above = self._above_what_is_there(metadata)
        for slug in placed:
            if slug not in above:
                raise ValueError(f"{slug}: it is there already, or belongs under a block that is")
        # From the bottom up: the door puts each block on top of the last.
        for row, block, apart in reversed(going):
            stamp(metadata, block, slug=row.slug, slugs=self._slugs, split=apart, sep=row.sep,
                  unguarded=unguarded)
        return Placed(placed, tuple(withheld))

    def _above_what_is_there(self, metadata: "Mapping[str, Any]") -> "tuple[str, ...]":
        """The slugs whose row is above every block of the table that this turn already has."""
        record = metadata.get(CONTEXT_BLOCKS_KEY)
        if not (record is None or isinstance(record, list)):
            raise ValueError("the record of the blocks of this turn cannot be read")
        there = {str(row.get("block")).casefold() for row in record or () if isinstance(row, Mapping)}
        return self._slugs[:next((at for at, slug in enumerate(self._slugs)
                                  if slug.casefold() in there), None)]


__all__ = ["BlockTable", "HOST", "MIXED", "Placed", "Row", "SOURCES", "THIRD_PARTY"]
