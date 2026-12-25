"""``cogno_soma.holds.short_reply``: which rule read a short message."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from cogno_anima import metakeys as mk
from cogno_soma.holds import short_reply as s
from cogno_soma.holds.nothing_held import EXECUTOR_ROUTE_TRACE_KEY, FACT_READ_OFFER

TABLE = s.ShortReplyTable(facts=(s.FACT_HOLD, FACT_READ_OFFER, "offer", "notice"),
                          paths={"offer": ("accepted", "declined"), "notice": ("forced",), "note": ("closed",)},
                          routes=(FACT_READ_OFFER,))


def stamp(text="sim", acted=(), agent_opened=False, **facts):
    return s.stamp(text, table=TABLE, agent_opened=agent_opened, facts=facts, acted=acted)


def turn(raw, **more):
    base = dict(metadata={s.TRACE_KEY: raw}, ego_result=None, superego_result=None, intent=None)
    return NS(**{**base, **more})


def path(raw, acted_later=(), **more):
    block = s.trace_section(turn(raw, **more), table=TABLE, acted_later=acted_later)
    return (block["lexicon_path"], block["verdict"]) if block else None


@pytest.mark.parametrize("text, short", [
    ("sim", True), ("um dois três quatro cinco seis", True), ("um dois três quatro cinco seis sete", True),
    ("abcdefghi " * 4, True), ("abcdefghi " * 6, True), ("abcdefghi " * 7, False), ("x" * 90, True),
    ("a b c d e f g " * 3, False), ("", False), ("  ", False), (None, False)], ids=lambda v: repr(v)[:20])
def test_a_short_message(text, short):
    assert s.is_short(text) is short
    letters = " ".join("a" * (s.SHORT_MAX_CHARS // 2)) + "aa"
    assert len(letters) == s.SHORT_MAX_CHARS + 1 and not s.is_short(letters) and s.is_short(letters[:-1])
    assert (stamp(text) is not None) is short


def test_the_agents_own_turn_is_no_reply():
    assert stamp(agent_opened=True) is None


def test_the_facts_are_the_tables_in_its_order():
    raw = stamp(offer="a text", hold=True, read_offer_without_hold=0, stranger=True)
    assert raw == {"facts": ["hold", "offer"], "path": "", "verdict": ""}


@pytest.mark.parametrize("acted, facts, first", [
    ([("offer", "accepted"), ("hold", "release")], dict(hold=1), ("offer", "accepted")),
    ([("hold", "carry"), ("offer", "accepted")], dict(hold=1), ("offer", "accepted")),
    ([("hold", "carry")], dict(hold=1), ("hold", "carry")),
    ([("hold", "drop"), ("offer", "accepted")], dict(hold=1), ("hold", "drop")),
    ([("hold", "release")], {}, ("", "")), ([("offer", "a text")], {}, ("", "")),
    ([("stranger", "accepted")], {}, ("", "")), ([], {}, ("", ""))], ids=repr)
def test_the_first_rule_that_acted(acted, facts, first):
    raw = stamp(acted=acted, **facts)
    assert (raw["path"], raw["verdict"]) == first


def test_what_the_pipeline_did_when_no_rule_acted():
    none, social = stamp(), NS(intent_class="SOCIAL")
    assert path(none) == ("none", "stopped")
    assert path(none, ego_result=1, superego_result=1, intent=social) == ("none", "executor")
    assert path(none, superego_result=1) == ("none", "voice_only")
    assert path(none, superego_result=1, intent=social) == ("ner_social", "voice_only")
    assert path(none, superego_result=1, intent=social, acted_later=[("note", "closed")]) == ("note", "closed")
    assert path(none, acted_later=[("note", "a text"), ("stranger", "x")]) == ("none", "stopped")


def test_a_route_armed_by_a_fact():
    def routed(raw, fact):
        meta = {s.TRACE_KEY: raw, EXECUTOR_ROUTE_TRACE_KEY: {"fact": fact, "rerouted": True}}
        return path(raw, metadata=meta, acted_later=[("note", "closed")])
    assert routed(stamp(), FACT_READ_OFFER) == (FACT_READ_OFFER, "executor_route")
    assert routed(stamp(), "stranger") == ("note", "closed")
    assert routed(stamp(acted=[("offer", "accepted")]), FACT_READ_OFFER) == ("offer", "accepted")


def test_a_carried_hold_yields_only_to_a_rule():
    carried = stamp(acted=[("hold", "carry")], hold=1)
    assert path(carried, ego_result=1) == ("hold", "carry")
    assert path(carried, acted_later=[("note", "closed")]) == ("note", "closed")
    assert path(stamp(acted=[("hold", "drop")], hold=1), acted_later=[("note", "closed")]) == ("hold", "drop")


def test_a_hook_adds_what_it_found():
    meta = {s.TRACE_KEY: stamp(offer=1)}
    assert s.pending_facts(meta) == ["offer"]
    s.note_later(meta, fact="notice")
    assert s.pending_facts(meta) == ["offer", "notice"] and path(meta[s.TRACE_KEY]) == ("none", "stopped")
    s.note_later(meta, acted=("notice", "forced"))
    assert s.pending_facts(meta) == ["offer", "notice"]
    s.note_later(meta, fact="hold")
    ctx = turn(meta[s.TRACE_KEY])
    ctx.metadata[mk.EGO_CONFIRMED] = ["post"]
    assert s.trace_section(ctx, table=TABLE, acted_later=[("note", "closed")]) == {
        "facts": ["hold", "offer", "notice"], "lexicon_path": "notice", "verdict": "forced",
        "ego_confirmed": True}


@pytest.mark.parametrize("metadata", [None, {}, 5, {s.TRACE_KEY: 5}, {s.TRACE_KEY: {"facts": None}}], ids=repr)
def test_a_turn_with_no_stamp(metadata):
    s.note_later(metadata, fact="notice", acted=("notice", "forced"))
    assert s.pending_facts(metadata) is None
    assert s.trace_section(NS(metadata=metadata), table=TABLE) == {}


def test_a_stamp_with_strangers_in_it():
    raw = {"facts": ["hold", "stranger", 5], "path": "offer", "verdict": "a text", "later_facts": 5}
    assert s.pending_facts({s.TRACE_KEY: raw}) == ["hold", "stranger", "5"]
    assert s.trace_section(turn(raw), table=TABLE) == {
        "facts": ["hold"], "lexicon_path": "none", "verdict": "stopped", "ego_confirmed": False}
    assert s.trace_section(turn({"facts": [], "path": []}), table=TABLE) == {}


@pytest.mark.parametrize("bad", [dict(facts=("offer",)), dict(paths={"hold": ("x",)}),
                                 dict(paths={"none": ("x",)}), dict(paths={"ner_social": ("x",)}),
                                 dict(paths={FACT_READ_OFFER: ("x",)})], ids=repr)
def test_a_table_that_redefines_the_package_is_refused(bad):
    good: dict = dict(facts=(s.FACT_HOLD,), paths={"offer": ("accepted",)}, routes=(FACT_READ_OFFER,))
    with pytest.raises(ValueError):
        s.ShortReplyTable(**{**good, **bad})
    assert s.ShortReplyTable(**good).known([("offer", "accepted"), ("offer", "x")]) == [("offer", "accepted")]


def test_the_closed_pairs():
    assert TABLE.verdicts["hold"] == ("release", "carry", "drop")
    assert TABLE.verdicts["none"] == ("executor", "voice_only", "stopped")
    assert set(TABLE.verdicts) == {"offer", "notice", "note", "hold", FACT_READ_OFFER, "ner_social", "none"}
