"""The INVENTORY of a turn's context, recorded by the builder of each block, never read back.

``cogno-anima`` records which PARTS an executor's prompt had. The part that matters, the context,
arrives there with no header of its own and is one row of that record. What is inside it is
decided earlier, by the blocks a host prepends to the layers ``SessionRunner`` composes.

A block can be recognised in the finished text by its bracketed label, and a label is text anybody
can type: a memory with that line reads as that block. So this record never reads the context.
Every block goes in by one door (``cogno_soma.blocks.split.stamp``), the door asks for the SLUG of
who built it, and what is kept is the slug, the length and the carrier. Not a byte of the block.

**The pair.** On each carrier: the final length, less what the host declared (each block and the
separator it went in with), less what the runner declared (``CONTEXT_LAYERS_KEY``). What is left
over went in by another way, and :func:`unaccounted` says how much. Without the runner's own
record the pair cannot be taken, and the answer is ``None``, never zero.

``slugs`` is the closed alphabet of the host's blocks, required by every function that writes or
reads a row: a slug outside it is not recorded, and the pair then shows its text.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Collection, Iterable, Mapping, Optional, Protocol

from cogno_anima import metakeys as mk

from cogno_soma.blocks._text import positive
from cogno_soma.pipeline import prejudged_digest
from cogno_soma.session import (_LAYER_SEPARATOR, CARRIER_CONTEXT, CARRIER_CONTEXT_DATA,
                                CONTEXT_CARRIERS, CONTEXT_LAYER_SLUGS, CONTEXT_LAYERS_KEY)

logger = logging.getLogger(__name__)

#: ``ctx.metadata``, PER TURN: the rows the door wrote, the TOP one first (the order the context
#: is read in). Each is ``{"block", "chars", "carrier", "joined"}``; ``joined`` is the length of
#: the separator to what was already there (0 on an empty carrier), and it serves the pair only.
CONTEXT_BLOCKS_KEY = "_context_blocks"

#: ``ctx.metadata``, PER TURN: the digests of the text each held call would deliver
#: (:func:`live_proposal_digests`), for the host to stamp. Digests, never the text.
LIVE_PROPOSAL_DIGESTS_KEY = "_live_proposal_digests"

#: How many rows a section carries when the caller does not say. The rest is counted.
MAX_ROWS = 100

_CARRIER_OF = {mk.EGO_CONTEXT: CARRIER_CONTEXT, mk.EGO_CONTEXT_UNTRUSTED: CARRIER_CONTEXT_DATA}
_KEY_OF = {carrier: key for key, carrier in _CARRIER_OF.items()}
_HEX = re.compile(r"[0-9a-f]{64}")
_TOOL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


class DeliveredText(Protocol):
    """What this module asks about a tool: which argument carries a text a PERSON receives."""

    def delivered_text(self, tool: str) -> str:
        """The name of that argument, as the tool's own manifest declares it, or ``""``."""


def carrier_of(key: Any) -> str:
    """The carrier of a ``metadata`` key, or ``""`` when that key is not one."""
    return _CARRIER_OF.get(key, "") if isinstance(key, str) else ""


def record(metadata: Any, slug: str, block: str, *, key: str, joined: int,
           slugs: Collection[str]) -> None:
    """Record that the block ``slug`` went on the carrier ``key``. Called by the door, after it
    writes. A slug outside ``slugs``, or a key that is no carrier, is not recorded, and
    :func:`unaccounted` then shows that text. Never raises: a lost record never costs a turn."""
    try:
        carrier = carrier_of(key)
        if slug not in slugs or not carrier or not isinstance(metadata, dict):
            logger.debug("context_block_unrecorded known=%s carrier=%s", slug in slugs,
                         bool(carrier))
            return
        rows = metadata.get(CONTEXT_BLOCKS_KEY)
        if not isinstance(rows, list):
            rows = []
            metadata[CONTEXT_BLOCKS_KEY] = rows
        # At the TOP: each block is prepended, and the list reads as the context does.
        rows.insert(0, {"block": slug, "chars": len(block), "carrier": carrier,
                        "joined": int(joined)})
    except Exception as exc:      # noqa: BLE001 - telemetry never costs the turn
        logger.debug("context_block_record_failed error=%s", type(exc).__name__)


def _count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _host_rows(metadata: Mapping[str, Any], slugs: Collection[str],
               ) -> "Optional[list[dict[str, Any]]]":
    """The host's rows, sanitised. ``None`` when the door recorded nothing in this turn."""
    raw = metadata.get(CONTEXT_BLOCKS_KEY)
    if not isinstance(raw, list):
        return None
    return [{"block": row["block"], "chars": row["chars"], "carrier": row["carrier"],
             "joined": row["joined"]}
            for row in raw if isinstance(row, Mapping)
            and isinstance(row.get("block"), str) and row["block"] in slugs
            and row.get("carrier") in CONTEXT_CARRIERS
            and _count(row.get("chars")) and _count(row.get("joined"))]


def _runner_rows(metadata: Mapping[str, Any]) -> "Optional[list[dict[str, Any]]]":
    """The layers the runner declared, sanitised by its own alphabets. ``None`` when there is no
    record of them (a context the runner did not compose)."""
    raw = metadata.get(CONTEXT_LAYERS_KEY)
    if not isinstance(raw, list):
        return None
    return [{"block": row["block"], "chars": row["chars"], "carrier": row["carrier"]}
            for row in raw if isinstance(row, Mapping)
            and row.get("block") in CONTEXT_LAYER_SLUGS
            and row.get("carrier") in CONTEXT_CARRIERS and _count(row.get("chars"))]


def unaccounted(metadata: Mapping[str, Any], *,
                slugs: Collection[str]) -> "Optional[dict[str, int]]":
    """Per carrier: the characters of the FINAL context that neither the host nor the runner
    declared. ``0`` says everything went in by the door; a positive number is the size of what did
    not, separator included. A carrier that is absent and that nobody declared is left out.

    ``None`` when the pair cannot be taken, because the runner left no record of its layers."""
    host, layers = _host_rows(metadata, slugs), _runner_rows(metadata)
    if layers is None:
        return None
    out: "dict[str, int]" = {}
    for carrier in CONTEXT_CARRIERS:
        text = metadata.get(_KEY_OF[carrier])
        mine = [r for r in (host or []) if r["carrier"] == carrier]
        theirs = [r for r in layers if r["carrier"] == carrier]
        if not isinstance(text, str):
            if not mine and not theirs:
                continue
            text = ""
        declared = sum(r["chars"] + r["joined"] for r in mine)
        if theirs:
            declared += (sum(r["chars"] for r in theirs)
                         + len(_LAYER_SEPARATOR) * (len(theirs) - 1))
        out[carrier] = len(text) - declared
    return out


def live_proposal_digests(held: "Optional[Iterable[Any]]", *, facts: DeliveredText,
                          max_rows: int = MAX_ROWS) -> "list[dict[str, str]]":
    """The digest of the held TEXT of each call that waits for a yes: ``[{"tool", "sha"}]``.

    ``held`` are the held rows (``{"tool", "arguments"}``). Only a tool that DECLARES the argument
    a person will read counts (``facts``), never one guessed by its name. The digest is
    ``cogno_soma.prejudged_digest``, the one the judge's approval of a held message is stamped
    with, so the two compare. Never the text, and never raises."""
    positive(max_rows, "max_rows")
    out: "list[dict[str, str]]" = []
    try:
        for row in list(held or ())[:max_rows]:
            if not isinstance(row, Mapping):
                continue
            tool, args = row.get("tool"), row.get("arguments")
            if (not isinstance(tool, str) or not _TOOL.fullmatch(tool)
                    or not isinstance(args, Mapping)):
                continue
            argument = facts.delivered_text(tool)
            text = args.get(argument) if argument else None
            sha = prejudged_digest(text) if text else None
            if sha:
                out.append({"tool": tool, "sha": sha})
    except Exception as exc:      # noqa: BLE001 - a lost record never costs the turn
        logger.debug("context_digests_failed error=%s", type(exc).__name__)
        return []
    return out


def _digests(metadata: Mapping[str, Any], max_rows: int) -> "list[dict[str, str]]":
    raw = metadata.get(LIVE_PROPOSAL_DIGESTS_KEY)
    out: "list[dict[str, str]]" = []
    for row in (raw if isinstance(raw, list) else [])[:max_rows]:
        if not isinstance(row, Mapping):
            continue
        tool, sha = row.get("tool"), row.get("sha")
        if (isinstance(tool, str) and _TOOL.fullmatch(tool)
                and isinstance(sha, str) and _HEX.fullmatch(sha)):
            out.append({"block": "live_proposal", "tool": tool, "sha": sha})
    return out


def trace_section(ctx: Any, *, slugs: Collection[str],
                  max_rows: int = MAX_ROWS) -> "dict[str, Any]":
    """What a trace says about the context of a turn.

    * ``context_blocks``: ``[{"block", "chars", "carrier"}]`` from top to bottom, the host's
      blocks and then the runner's layers. Absent means "not recorded", never "no blocks".
    * ``context_blocks_dropped``: how many rows did not fit ``max_rows``, only when some did not.
    * ``context_unaccounted_chars``: :func:`unaccounted`, absent when the pair cannot be taken.
    * ``context_digests``: the digests the host stamped, only when it stamped some.

    Never raises on a turn it cannot read and never returns text: slugs, carriers and tool names
    come from closed alphabets, and the rest are numbers and digests."""
    positive(max_rows, "max_rows")
    out: "dict[str, Any]" = {}
    try:
        meta = getattr(ctx, "metadata", None)
        if not isinstance(meta, Mapping):
            return out
        host, layers = _host_rows(meta, slugs), _runner_rows(meta)
        if host is not None or layers is not None:
            rows = ([{"block": r["block"], "chars": r["chars"], "carrier": r["carrier"]}
                     for r in (host or [])] + list(layers or []))
            out["context_blocks"] = rows[:max_rows]
            if len(rows) > max_rows:
                out["context_blocks_dropped"] = len(rows) - max_rows
        rest = unaccounted(meta, slugs=slugs)
        if rest is not None:
            out["context_unaccounted_chars"] = rest
        digests = _digests(meta, max_rows)
        if digests:
            out["context_digests"] = digests
    except Exception as exc:      # noqa: BLE001 - a section of a trace never costs the trace
        logger.debug("context_section_failed error=%s", type(exc).__name__)
        return {}
    return out


__all__ = ["CONTEXT_BLOCKS_KEY", "DeliveredText", "LIVE_PROPOSAL_DIGESTS_KEY", "MAX_ROWS",
           "carrier_of", "live_proposal_digests", "record", "trace_section", "unaccounted"]
