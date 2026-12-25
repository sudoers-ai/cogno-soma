"""The names of what the blocks leave behind, letter by letter.

A state written before a deploy is read after it. A key that changed its name drops the pending
question, the ask or the arc in silence, so every key here is a literal and never the constant of
the module: the rows are the ones a store already holds.
"""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import pytest
from cogno_anima import metakeys as mk

from cogno_soma.blocks import arc, discipline, inventory, split, waived
from cogno_soma.config import TurnConfig
from tests.unit import _blocks_kit as kit
from tests.unit.test_blocks_arc import PLAN
from tests.unit.test_blocks_discipline import ASK, _miss
from tests.unit.test_blocks_waived import READER


def test_the_keys_are_the_ones_a_store_already_holds():
    assert {f"{module.__name__.rpartition('.')[2]}.{name}": value
            for module in (discipline, inventory, waived) for name, value in vars(module).items()
            if name.endswith("_KEY")} == {
        "discipline.STATE_KEY": "_discipline_did_you_mean",
        "discipline.RENDERED_KEY": "_discipline_did_you_mean_rendered",
        "discipline.ANSWER_KEY": "_discipline_did_you_mean_answer",
        "inventory.CONTEXT_BLOCKS_KEY": "_context_blocks",
        "inventory.CONTEXT_LAYERS_KEY": "context_layers",
        "inventory.LIVE_PROPOSAL_DIGESTS_KEY": "_live_proposal_digests",
        "waived.STATE_KEY": "_link_asked", "waived.LINK_WAIVED_KEY": "_link_waived",
        "waived.SESSION_REQUESTER_TURNS_KEY": "_session_requester_turns",
        "waived.TRACE_KEY": "_link_waived_trace"}


def test_a_name_question_goes_from_one_turn_to_the_next():
    ctx = kit.turn("Ok.", text="my clover")
    assert ASK.stamp_question(ctx, [_miss()], wording=kit.QUESTION)
    assert ctx.metadata == {"_discipline_did_you_mean_rendered": {
        "options": ["Red Clover"], "known": 4, "by_term": True}}
    assert ASK.state_record(ctx.metadata) == {"options": ["Red Clover"]}
    stored = json.loads('{"_discipline_did_you_mean": {"options": ["Red Clover", "Sugar Beet"]}}')
    assert ASK.offered(stored) == ("Red Clover", "Sugar Beet")
    assert discipline.trace_entry({
        "_discipline_did_you_mean_rendered": {"options": ["Red Clover"], "known": 4, "by_term": True},
        "_discipline_did_you_mean_answer": {"offered": 2, "chosen": True}}) == {
            "rendered": 1, "known": 4, "by_term": True, "offered": 2, "chosen": True}


def test_an_ask_for_a_link_goes_from_one_turn_to_the_next():
    ctx = kit.turn("Which link?")
    assert READER.asked_record(ctx, request="add the link", awaiting=False, gate_asked=True,
                               now=100.0) == {"at": 100.0, "request": "add the link"}
    stored = json.loads('{"_link_asked": {"at": 100.0, "request": "add the link"}}')
    record = READER.pending(stored, now=110.0, ttl_s=60)
    assert record == {"at": 100.0, "request": "add the link"}
    assert "«add the link»" in waived.link_waived_block(
        json.loads('{"request": "add the link"}'), wording=kit.WAIVED, limit=50)
    cfg = TurnConfig(gen_backend=None, ego_backend=None, ego_prompt="", limits_prompt="Be brief.")
    assert waived.with_link_waived_rule(cfg, {"_link_waived": True}, rule="Skip it.").limits_prompt == (
        "Be brief.\n\nSkip it.")
    metadata: dict = {}
    waived.note(metadata, left=True)
    waived.note(metadata, routed=True)
    assert metadata == {"_link_waived_trace": {"left": True, "routed": True}}
    assert waived.trace_section({"left": True, "routed": True}) == {"left": True, "routed": True}


def test_an_arc_goes_from_one_turn_to_the_next():
    stored = json.loads('{"asked": {"crop": 1}, "answered": {"crop": "maize"}, "acts": {"greet": 1},'
                        ' "numbers": ["40"], "pending": "area", "turn": 1}')
    stamp = arc.render_arc_stamp(stored, questions=kit.QUESTIONS, wording=kit.ARC)
    assert '- what they grow: ANSWERED — "maize"' in stamp
    assert "- waiting for: how big the field is" in stamp
    assert arc.render_arc_stamp({"asked": {"crop": 1}}, questions=kit.QUESTIONS, wording=kit.ARC) != ""
    after = arc.fold_turn(PLAN, stored, "20 acres", "Good.", turn=2, questions=kit.QUESTIONS,
                          answer_chars=80, fold=kit.fold, words=arc.PORTUGUESE)
    assert after["asked"] == {"crop": 1} and after["acts"]["greet"] == 1 and after["turn"] == 2
    assert after["answered"] == {"crop": "maize", "area": "20 acres"}
    assert after["numbers"] == ["20", "40"] and "pending" not in after
    assert set(after) == {"asked", "answered", "acts", "numbers", "turn"}


def test_the_record_of_the_context_is_read_by_its_own_names():
    metadata: dict = {}
    split.stamp(metadata, "a note", slug="x", slugs={"x"})
    assert metadata == {mk.EGO_CONTEXT: "a note", "_context_blocks": [
        {"block": "x", "chars": 6, "carrier": "context", "joined": 0}]}
    metadata["_live_proposal_digests"] = [{"tool": "send_note", "sha": "0" * 64}]
    metadata["context_layers"] = []
    assert inventory.trace_section(SimpleNamespace(metadata=metadata), slugs={"x"}) == {
        "context_blocks": [{"block": "x", "chars": 6, "carrier": "context"}],
        "context_unaccounted_chars": {"context": 0},
        "context_digests": [{"block": "live_proposal", "tool": "send_note", "sha": "0" * 64}]}


# ── a damaged one ─────────────────────────────────────────────────────────────────────────

SECRET = "a private text"


def _offered(state):
    return ASK.offered(state) == ()


def _pending(state):
    return READER.pending(state, now=110.0, ttl_s=60) is None


def _turns(state):
    return waived.requester_turns_text(state, turns=3) == ""


def _stamp(state):
    return arc.render_arc_stamp(state, questions=kit.QUESTIONS, wording=kit.ARC) == ""


def _fold(state):
    return arc.fold_turn(PLAN, state, "", "", turn=1, questions=(), answer_chars=9, fold=kit.fold,
                         words=arc.PORTUGUESE) == {
        "asked": {}, "answered": {}, "acts": {}, "numbers": [], "turn": 1}


@pytest.mark.parametrize("read,state,lines", [
    (_offered, [SECRET], ["name_question_state_damaged found=list"]),
    (_offered, {"_discipline_did_you_mean": SECRET}, ["name_question_state_damaged found=str"]),
    (_offered, {"_discipline_did_you_mean": ["Red Clover"]}, ["name_question_state_damaged found=list"]),
    (_offered, {"_discipline_did_you_mean": {}}, ["name_question_state_damaged found=NoneType"]),
    (_offered, {"_discipline_did_you_mean": {"options": SECRET}}, ["name_question_state_damaged found=str"]),
    (_offered, {"_discipline_did_you_mean": {"options": []}}, ["name_question_state_damaged found=list"]),
    (_offered, {"_discipline_did_you_mean": {"options": [SECRET, 3]}},
     ["name_question_state_damaged found=list"]),
    (_pending, SECRET, ["link_ask_state_damaged found=str"]),
    (_pending, {"_link_asked": [SECRET]}, ["link_ask_state_damaged found=list"]),
    (_pending, {"_link_asked": {"at": SECRET, "request": SECRET}}, ["link_ask_state_damaged found=str"]),
    (_pending, {"_link_asked": {"at": 100, "request": [SECRET]}}, ["link_ask_state_damaged found=list"]),
    (_turns, SECRET, ["requester_turns_damaged found=str"]),
    (_turns, {"transcript": {"x": SECRET}}, ["requester_turns_damaged found=dict"]),
    (_stamp, SECRET, ["arc_state_damaged part=state found=str"]),
    (_stamp, {"asked": SECRET, "answered": [SECRET]}, ["arc_state_damaged part=answered found=list",
                                                       "arc_state_damaged part=asked found=str"]),
    (_fold, [SECRET], ["arc_state_damaged part=state found=list"]),
    (_fold, {"asked": 1, "answered": SECRET, "acts": [SECRET], "numbers": SECRET},
     ["arc_state_damaged part=asked found=int", "arc_state_damaged part=answered found=str",
      "arc_state_damaged part=acts found=list", "arc_state_damaged part=numbers found=str"])])
def test_a_damaged_state_reads_as_empty_and_says_so_with_a_class_and_no_text(read, state, lines, caplog):
    assert read(state)
    assert caplog.messages == lines and SECRET not in caplog.text
    assert {r.levelno for r in caplog.records} == {logging.WARNING}


def test_a_state_that_is_not_there_or_has_had_its_time_says_nothing(caplog):
    caplog.set_level(logging.DEBUG)
    for read in (_offered, _pending, _turns, _stamp, _fold):
        assert read(None) and read({})
    assert _pending({"_link_asked": {"at": 1.0, "request": SECRET}})
    assert _turns({"transcript": []})
    assert ASK.state_record({}) is None and caplog.messages == []
