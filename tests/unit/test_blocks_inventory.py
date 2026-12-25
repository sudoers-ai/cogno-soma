"""The inventory of a turn's context: what the door recorded, and what went in by another way."""

from __future__ import annotations

import hashlib
import logging
from types import SimpleNamespace

import pytest
from cogno_anima import metakeys as mk

from cogno_soma import CONTEXT_LAYERS_KEY
from cogno_soma.blocks import inventory, split

SLUGS = frozenset({"greeting", "record"})
DIGEST = hashlib.sha256(b"see you at the barn").hexdigest()


def _composed(*blocks, layers=("sources",)):
    """A turn whose context the runner composed, with ``blocks`` stamped on top."""
    text = "\n\n".join(f"[{slug}]\nabc" for slug in layers)
    metadata = {mk.EGO_CONTEXT: text, CONTEXT_LAYERS_KEY: [
        {"block": slug, "chars": len(f"[{slug}]\nabc"), "carrier": "context"} for slug in layers]}
    for slug, block in blocks:
        split.stamp(metadata, block, slug=slug, slugs=SLUGS)
    return metadata


def _section(metadata, **kw):
    return inventory.trace_section(SimpleNamespace(metadata=metadata), slugs=SLUGS, **kw)


def test_the_carriers_are_the_ones_the_runner_names():
    assert inventory.carrier_of(mk.EGO_CONTEXT) == "context"
    assert inventory.carrier_of(mk.EGO_CONTEXT_UNTRUSTED) == "context_data"
    assert inventory.carrier_of("other") == inventory.carrier_of(["x"]) == ""


def test_a_turn_reads_from_top_to_bottom_and_nothing_is_left_over():
    metadata = _composed(("greeting", "hello"), ("record", split.Block("w", notes="nn", data="ddd")),
                         layers=("sources", "memories"))
    assert _section(metadata) == {
        "context_blocks": [{"block": "record", "chars": 3, "carrier": "context_data"},
                           {"block": "record", "chars": 2, "carrier": "context"},
                           {"block": "greeting", "chars": 5, "carrier": "context"},
                           {"block": "sources", "chars": 13, "carrier": "context"},
                           {"block": "memories", "chars": 14, "carrier": "context"}],
        "context_unaccounted_chars": {"context": 0, "context_data": 0}}


def test_a_text_that_went_in_by_another_way_is_measured():
    metadata = _composed(("greeting", "hello"))
    metadata[mk.EGO_CONTEXT] = "by hand\n\n" + metadata[mk.EGO_CONTEXT]
    assert inventory.unaccounted(metadata, slugs=SLUGS) == {"context": 9}


def test_a_slug_outside_the_alphabet_is_not_recorded_and_the_pair_shows_it(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.inventory")
    metadata = _composed(("stranger", "text of a stranger"))
    assert inventory.CONTEXT_BLOCKS_KEY not in metadata
    assert inventory.unaccounted(metadata, slugs=SLUGS) == {"context": 20}
    assert caplog.messages == ["context_block_unrecorded known=False carrier=True"]


def test_a_key_that_is_no_carrier_is_not_recorded():
    metadata: dict = {}
    split.prepend(metadata, "elsewhere", "x", slug="record", slugs=SLUGS)
    assert metadata == {"elsewhere": "x"}


def test_a_record_that_fails_never_costs_the_turn_and_never_logs_the_text(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.inventory")
    metadata = {inventory.CONTEXT_BLOCKS_KEY: "damaged"}
    inventory.record(metadata, "record", "secret", key=mk.EGO_CONTEXT, joined=0, slugs=SLUGS)
    assert metadata[inventory.CONTEXT_BLOCKS_KEY] == [
        {"block": "record", "chars": 6, "carrier": "context", "joined": 0}]
    inventory.record(metadata, "record", "secret", key=mk.EGO_CONTEXT, joined="secret", slugs=SLUGS)
    inventory.record(("no", "dict"), "record", "x", key=mk.EGO_CONTEXT, joined=0, slugs=SLUGS)
    assert caplog.messages == ["context_block_record_failed error=ValueError",
                               "context_block_unrecorded known=True carrier=True"]
    assert len(metadata[inventory.CONTEXT_BLOCKS_KEY]) == 1


def test_without_the_runners_record_the_pair_is_not_taken():
    metadata: dict = {}
    split.stamp(metadata, "hello", slug="greeting", slugs=SLUGS)
    assert inventory.unaccounted(metadata, slugs=SLUGS) is None
    assert _section(metadata) == {
        "context_blocks": [{"block": "greeting", "chars": 5, "carrier": "context"}]}


def test_a_declared_carrier_that_is_gone_is_a_negative_rest():
    metadata = _composed(("greeting", "hello"))
    del metadata[mk.EGO_CONTEXT]
    assert inventory.unaccounted(metadata, slugs=SLUGS) == {"context": -20}
    assert inventory.unaccounted({CONTEXT_LAYERS_KEY: []}, slugs=SLUGS) == {}
    only_the_runner = _composed()
    del only_the_runner[mk.EGO_CONTEXT]
    assert inventory.unaccounted(only_the_runner, slugs=SLUGS) == {"context": -13}
    only_the_host = {CONTEXT_LAYERS_KEY: [], inventory.CONTEXT_BLOCKS_KEY: [ROW]}
    assert inventory.unaccounted(only_the_host, slugs=SLUGS) == {"context": -1}


ROW = {"block": "record", "chars": 1, "carrier": "context", "joined": 0}


@pytest.mark.parametrize("change", [{"block": "x"}, {"block": ["x"]}, {"carrier": "y"}, {"chars": -1},
                                    {"chars": True}, {"chars": "1"}, {"joined": -1},
                                    {"joined": None}], ids=str)
def test_a_damaged_row_is_left_out(change):
    metadata = {inventory.CONTEXT_BLOCKS_KEY: ["no row", {**ROW, **change}, ROW]}
    assert len(_section(metadata)["context_blocks"]) == 1


@pytest.mark.parametrize("change", [{"block": "record"}, {"carrier": "y"}, {"chars": -1}], ids=str)
def test_a_damaged_layer_is_left_out(change):
    layer = {"block": "sources", "chars": 0, "carrier": "context"}
    metadata = {CONTEXT_LAYERS_KEY: [3, {**layer, **change}, layer]}
    assert _section(metadata)["context_blocks"] == [layer]


def test_nothing_recorded_is_no_section_and_an_unreadable_turn_is_none(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.inventory")
    assert _section({}) == {} and _section(None) == {}
    assert inventory.trace_section(SimpleNamespace(metadata={inventory.CONTEXT_BLOCKS_KEY: [ROW]}),
                                   slugs=None) == {}
    assert caplog.messages == ["context_section_failed error=TypeError"]


def test_the_rows_past_the_ceiling_are_counted():
    metadata = {inventory.CONTEXT_BLOCKS_KEY: [ROW] * 5}
    assert len(_section(metadata, max_rows=5)["context_blocks"]) == 5
    assert "context_blocks_dropped" not in _section(metadata, max_rows=5)
    cut = _section(metadata, max_rows=3)
    assert len(cut["context_blocks"]) == 3 and cut["context_blocks_dropped"] == 2
    many = {inventory.CONTEXT_BLOCKS_KEY: [ROW] * (inventory.MAX_ROWS + 1)}
    assert _section(many)["context_blocks_dropped"] == 1
    with pytest.raises(ValueError, match="max_rows"):
        _section(metadata, max_rows=0)


# ── the digests of what waits for a yes ───────────────────────────────────────────────────

class Facts:
    def delivered_text(self, tool):
        return {"send_letter": "body"}[tool] if tool != "look" else ""


def _held(tool="send_letter", **arguments):
    return {"tool": tool, "arguments": arguments}


def _digests(*held, **kw):
    return inventory.live_proposal_digests(held, facts=Facts(), **kw)


def test_only_a_declared_text_has_a_digest():
    assert _digests(_held(body="see you at the barn", to="Ivo"), _held("look", **{"": "x"}),
                    _held(body=""), _held(body=3), "no row", _held("bad name", body="x"),
                    {"tool": "send_letter", "arguments": "x"}, _held(3, body="x"),
                    ) == [{"tool": "send_letter", "sha": DIGEST}]
    assert inventory.live_proposal_digests(None, facts=Facts()) == []


def test_facts_that_fail_are_no_digest(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.inventory")
    assert _digests(_held(body="see you at the barn"), _held("unknown_tool", body="x")) == []
    assert caplog.messages == ["context_digests_failed error=KeyError"]


def test_the_digests_are_bounded():
    held = [_held(body="see you at the barn")] * 4
    assert len(_digests(*held, max_rows=2)) == 2
    with pytest.raises(ValueError, match="max_rows"):
        _digests(*held, max_rows=-1)


def test_the_section_carries_the_digests_and_only_what_looks_like_one():
    good = {"tool": "send_letter", "sha": DIGEST}
    metadata = {inventory.LIVE_PROPOSAL_DIGESTS_KEY: [
        good, 3, {**good, "sha": "see you at the barn"}, {**good, "tool": "a tool!"},
        {**good, "sha": 3}, {**good, "tool": None}, good]}
    assert _section(metadata) == {"context_digests": [{"block": "live_proposal", **good}] * 2}
    assert _section(metadata, max_rows=1) == {
        "context_digests": [{"block": "live_proposal", **good}]}
    assert _section({inventory.LIVE_PROPOSAL_DIGESTS_KEY: "x"}) == {}
