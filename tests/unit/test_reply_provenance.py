"""Where each value of the reply came from: kinds and counts, never the value."""

from __future__ import annotations

import logging
from decimal import Decimal
from types import SimpleNamespace

import pytest

from cogno_anima import metakeys as mk

from cogno_soma.reply import provenance as pv
from tests.unit._reply_fakes import (Unreadable, broken, executions, read, reader, turn,
                                     write)

READER = reader()
TOOLS = ("lookup", "book", "x")


def record(reply, ctx=None, contact="", state=None, use=READER, context_text=None):
    ctx = ctx or turn()
    pv.stamp_provenance(ctx, reply, contact=contact, reader=use, executions=executions,
                        known_tools=TOOLS, context_text=context_text or (lambda m: m.get(mk.EGO_CONTEXT, "")),
                        runner_state=state)
    return ctx.metadata[pv.PROVENANCE_KEY]


def sources(rec):
    return {name: n for name, n in rec["sources"].items() if n}


# -- one source at a time ---------------------------------------------------------------------

def test_a_value_a_tool_returned_is_sourced_and_the_tool_is_named():
    rec = record("The class is on 5/10 at 14:30.", turn(read("5/10/2031 14:30 glazing")))
    assert sources(rec) == {"tool": 2} and rec["tools"] == {"lookup": 2}
    assert rec["unsourced"] == [] and rec["values"] == 2 and rec["sourced"] == 2


def test_an_invented_value_is_unsourced_by_its_kind():
    rec = record("$ 80 on 5/10 at 14:30, 10% off, 3 days, 2 lustra.", turn(read("nothing")))
    assert rec["unsourced"] == ["money", "date", "pct", "unit:d", "unit", "time"]
    assert rec["sourced"] == 0 and rec["undecidable"] == []


def test_a_reply_with_no_value_says_zero_and_an_unstamped_turn_says_nothing():
    assert record("Good morning!")["values"] == 0
    assert pv.provenance_section(turn(), known_tools=TOOLS) is None


@pytest.mark.parametrize("key,value,source", [
    (mk.PERSONA_DECLARED_VALUES, ["$ 80", " ", 5], "persona_config"),
    (mk.PERSONA_RULES, "Every class is $ 80.", "product_config"),
    (pv.PRODUCT_KNOWLEDGE_KEY, ("$ 80",), "product_config"),
    (pv.OPENING_DIRECTIVE_KEY, ("$ 80",), "opening_directive"),
    (pv.CLOCK_KEY, ("$ 80",), "clock"),
    (mk.EGO_CONTEXT, "[NOW] $ 80", "clock"),
])
def test_what_was_declared_is_a_source(key, value, source):
    assert sources(record("It is $ 80.", turn(**{key: value}))) == {source: 1}


@pytest.mark.parametrize("key,value", [
    (mk.PERSONA_DECLARED_VALUES, "$ 80"), (mk.PERSONA_RULES, ["$ 80"]),
    (pv.PRODUCT_KNOWLEDGE_KEY, "$ 80"), (mk.PERSONA_RULES, "Every class is 80."),
], ids=["not a list", "not a text", "not a tuple", "a bare number in the rules"])
def test_a_declaration_that_is_not_one_grounds_nothing(key, value):
    assert record("It is $ 80.", turn(**{key: value}))["unsourced"] == ["money"]


def test_the_contact_now_and_before_but_never_the_assistant():
    state = {"transcript": [("I can pay $ 80", "User: it is $ 95", 1), ["", "x"], 7, (None, "y")]}
    assert pv.session_contact_lines(state) == ("I can pay $ 80",)
    assert pv.session_contact_lines(None) == pv.session_contact_lines({"transcript": "x"}) == ()
    rec = record("$ 80, $ 95 and $ 60.", contact="is 60 enough?", state=state)
    assert sources(rec) == {"contact": 1, "contact_session": 1} and rec["unsourced"] == ["money"]


def test_a_write_that_was_done_grounds_its_own_words_and_nothing_else_does():
    done = write("sent", message="come at 14:30")
    assert sources(record("I told her 14:30.", turn(done))) == {"tool": 1}
    for call in (write("no", ok=False, message="come at 14:30"), read("ok", at="14:30")):
        assert record("I told her 14:30.", turn(call))["unsourced"] == ["time"]


@pytest.mark.parametrize("arguments,held", [
    ({}, ""), (None, ""), ("$ 80", "$ 80"), ({"a": [1, {"b": "é"}]}, '{"a": [1, {"b": "é"}]}'),
    ({(1, 2): "x"}, "{(1, 2): 'x'}"),
], ids=["empty", "none", "text", "nested", "not json"])
def test_the_arguments_as_one_text(arguments, held):
    assert pv._args_text(arguments) == held


# -- how a value is compared ------------------------------------------------------------------

def test_a_bare_number_of_a_machine_is_an_amount_with_its_sign():
    assert record("It is $ 1,440.", turn(read('{"amount": 1440}')))["sourced"] == 1
    assert record("It is $ 45.", turn(read('{"amount": -45}')))["unsourced"] == ["money"]
    assert record("It is $ 20.", turn(read("rows 10-20")))["sourced"] == 1      # a hyphen
    assert record("It is 80%.", turn(read("80")))["unsourced"] == ["pct"]       # money only


@pytest.mark.parametrize("text,numbers", [
    ("a: -45.00", ["-45.00"]), ("10-20", ["10", "20"]), ("$ 45 and $45 and 7", ["7"]),
    ("$-45", []), ("1,2,,", ["1,2"]), ("2031-05-10", ["2031", "05", "10"]),
])
def test_the_bare_numbers_of_a_text(text, numbers):
    assert pv.BARE_NUMBER.findall(text) == numbers


@pytest.mark.parametrize("found", ["on 5/10/2031", "at 10:00", "10 days", '{"room": 10}', "dia 10", "10%"])
def test_a_number_of_another_kind_grounds_no_amount(found):
    ours = reader()
    for machine in (True, False):
        assert ("money", Decimal(10)) not in ours.source_from_text("tool", found, machine=machine).keys
    assert ("money", Decimal(10)) in ours.source_from_text("tool", found + " 10", machine=True).keys


def test_one_hour_written_two_ways_is_one_hour():
    assert record("At 14:00.", turn(read("opens 14h")))["sourced"] == 1
    assert record("At 14h.", turn(read("opens 14:00")))["sourced"] == 1
    assert record("At 14:30.", turn(read("opens 14h")))["unsourced"] == ["time"]


def test_a_date_with_no_year_follows_the_grammar():
    assert record("On 5/10.", turn(read("5/10/2031")))["sourced"] == 1
    assert record("On 5/10/2032.", turn(read("5/10/2031")))["unsourced"] == ["date"]
    assert record("On 5/10/2031.", turn(read("5/10")))["sourced"] == 1


def test_the_precedence_and_the_value_found_twice():
    rec = record("$ 80", turn(read("80"), **{mk.PERSONA_RULES: "$ 80"}), contact="80?")
    assert sources(rec) == {"tool": 1} and rec["multi_source"] == 1


def test_a_value_only_the_context_holds_is_tagged_and_stays_unsourced():
    ctx = turn(**{mk.EGO_CONTEXT: "[NOW] 5/10/2031\nearlier: $ 80"})
    rec = record("$ 80 and $ 95.", ctx)
    assert rec["unsourced"] == ["money", "money"] and rec["in_context"] == 1
    assert record("$ 95 on 5/10.", turn(**{mk.EGO_CONTEXT: "[NOW] 5/10/2031"}))["in_context"] == 0


def test_a_clock_line_inside_other_text_is_not_the_clock():
    ctx = turn(**{mk.EGO_CONTEXT: "memory: [NOW] 14:30"})
    assert record("It is 14:30.", ctx)["unsourced"] == ["time"]


@pytest.mark.parametrize("name", ["call Ana now", "ana.lemos", "Lookup", "look", "", None, 3])
def test_a_tool_name_that_is_not_one_of_ours_is_not_recorded(name):
    call = read("80")
    call.__dict__["tool"] = name
    assert record("$ 80", turn(call))["tools"] == {"?": 1}


@pytest.mark.parametrize("known", ["lookup", (), ["call Ana now", 3]], ids=str)
def test_which_names_may_be_recorded_is_a_set_of_names(known):
    for name in ("lookup", "call Ana now", 3):
        source = READER.source_from_text("tool", "80", name=name, machine=True)
        assert pv.provenance("$ 80", [source], reader=READER, known_tools=known)["tools"] == {"?": 1}


@pytest.mark.parametrize("ok", [False, None, "yes", 1], ids=str)
@pytest.mark.parametrize("call", [read, write])
def test_a_call_that_did_not_succeed_grounds_nothing(call, ok):
    refused = call("14:30 is taken", text="14:30")
    refused.__dict__["ok"] = ok
    ctx = turn(refused, read("$ 80"))
    rec = record("You are booked at 14:30, $ 80.", ctx)
    assert rec["unsourced"] == ["time"] and sources(rec) == {"tool": 1} and rec["tools"] == {"lookup": 1}


# -- the ceilings -----------------------------------------------------------------------------

def test_a_value_beside_a_cut_source_is_undecidable():
    small = reader(source=10)
    rec = record("It is $ 95.", turn(read("x" * 50 + " 95")), use=small)
    assert rec["undecidable"] == ["money"] and rec["unsourced"] == [] and rec["capped"] is True


def test_a_cut_never_leaves_half_a_value():
    scan = pv.Scan(100)
    assert scan.take("it is $ 1,440.00", 11) == ("it is $ ", True)
    assert scan.take("é" * 6, 11) == ("é" * 5, True) and scan.scanned == 22 and scan.left == 78
    assert scan.take("short", 11) == ("short", False) and scan.take("", 11) == ("", False)


def test_a_flood_of_tool_output_does_not_starve_the_configuration():
    use = reader(turn=60)
    rec = record("$ 80", turn(read("7 " * 500), read("9"), **{mk.PERSONA_RULES: "$ 80"}), use=use)
    assert sources(rec) == {"product_config": 1}
    assert rec["capped"] is True and rec["scanned_bytes"] == 60 + len("$ 80")


def test_a_spent_budget_leaves_the_next_source_cut():
    scan = pv.Scan(4)
    assert scan.take("abcd", 9) == ("abcd", False) and scan.capped is False
    assert scan.take("e", 9) == ("", True) and scan.capped is True


def test_the_reply_has_its_own_ceiling():
    rec = record("$ 80 " + "x" * 50 + " $ 95", turn(read("80")), use=reader(reply=20))
    assert rec["values"] == 1 and rec["capped"] is True


@pytest.mark.parametrize("value", [0, -1, True, 1.5, None, float("nan")], ids=str)
def test_a_ceiling_that_is_not_one_is_refused(value):
    with pytest.raises(ValueError, match="turn must be a positive integer"):
        pv.ScanLimits(source=1, turn=value, reply=1)


@pytest.mark.parametrize("prefixes", [("",), (" ",), "[NOW]", (None,)], ids=str)
def test_a_blank_clock_prefix_is_refused(prefixes):
    with pytest.raises(ValueError):
        reader(clock_prefixes=prefixes)


# -- what the application declares ------------------------------------------------------------

@pytest.mark.parametrize("framed", ["PROMPT 09:00\nNow: 14:30", "Now: 14:30\nPROMPT 09:00"],
                         ids=["after", "before"])
def test_the_clock_is_what_the_frame_added(framed):
    meta = {}
    pv.declare_the_clock(meta, persona_prompt="PROMPT 09:00", framed_prompt=framed, reader=READER)
    assert meta == {pv.CLOCK_KEY: ("14:30",)}


def test_a_frame_that_does_not_hold_the_prompt_is_not_guessed():
    meta = {}
    pv.declare_the_clock(meta, persona_prompt="PROMPT", framed_prompt="other 14:30", reader=READER)
    assert meta == {pv.CLOCK_KEY: ()}


def test_the_declarations_carry_values_and_never_the_text():
    meta = {}
    pv.declare_product_knowledge(meta, "A course is $ 80, from 5/10.", reader=READER)
    pv.declare_opening_directive(meta, "Offer 10% off", reader=READER)
    assert meta == {pv.PRODUCT_KNOWLEDGE_KEY: ("$ 80", "5/10"),
                    pv.OPENING_DIRECTIVE_KEY: ("10%",)}
    pv.declare_product_knowledge(None, "x", reader=READER)          # no metadata: nothing to do


# -- a failure -------------------------------------------------------------------------------

def test_a_failure_is_recorded_and_its_text_goes_nowhere(caplog):
    caplog.set_level(logging.DEBUG)
    ctx = turn()
    assert record("$ 80", ctx, context_text=broken) == {"v": 1, "failed": True}
    assert pv.provenance_section(ctx, known_tools=TOOLS) == {"v": 1, "failed": True}
    pv.declare_product_knowledge(ctx.metadata, "x", reader=Unreadable())
    assert pv.PRODUCT_KNOWLEDGE_KEY not in ctx.metadata
    assert [r.getMessage() for r in caplog.records] == [
        "provenance_failed error=RuntimeError", "provenance_declare_failed error=RuntimeError"]
    pv.stamp_provenance(object(), "x", contact="", reader=READER, executions=executions,
                        known_tools=TOOLS, context_text=broken)                          # no metadata: nothing to do


def test_the_stored_record_is_coerced_to_its_alphabet():
    ctx = turn(**{pv.PROVENANCE_KEY: {
        "values": True, "sourced": -1, "unsourced": ["money", "Ana", ["x"], "unit:h"],
        "undecidable": "money", "sources": {"tool": 2, "x": 3}, "tools": {"a b": 1, "Ana": 2, "x": "2"},
        "multi_source": 1, "in_context": None, "scanned_bytes": 9, "capped": 1}})
    assert pv.provenance_section(ctx, known_tools=TOOLS) == {
        "v": 1, "values": None, "sourced": None, "unsourced": ["money", "?", "?", "unit:h"],
        "undecidable": None, "sources": {**{c: None for c in pv.SOURCE_CLASSES}, "tool": 2},
        "tools": {"?": 3, "x": None}, "multi_source": 1, "in_context": None, "scanned_bytes": 9,
        "capped": None}


def test_a_measurement_nobody_took_is_never_a_zero():
    empty = pv.provenance_section(turn(**{pv.PROVENANCE_KEY: {"v": 1}}), known_tools=TOOLS)
    assert empty.pop("v") == 1 and empty.pop("sources") == {c: None for c in pv.SOURCE_CLASSES}
    assert set(empty) == {"values", "sourced", "unsourced", "undecidable", "tools", "multi_source",
                          "in_context", "scanned_bytes", "capped"}
    assert set(empty.values()) == {None}
    named = {"Ana": None, "Bia": 2, "book": 0}
    stored = turn(**{pv.PROVENANCE_KEY: {"tools": named}})
    assert pv.provenance_section(stored, known_tools=TOOLS)["tools"] == {"?": None, "book": 0}


def test_what_was_measured_is_stored_as_it_was():
    ctx = turn(read("80"))
    made = record("$ 80 and $ 95", ctx)
    assert pv.provenance_section(ctx, known_tools=TOOLS) == made
    assert made["in_context"] == 0 and made["capped"] is False and made["undecidable"] == []


def test_a_bare_number_is_an_amount_in_what_the_contact_wrote_and_never_in_a_declared_text():
    ctx = turn(**{mk.PERSONA_RULES: "Room 80.", mk.EGO_CONTEXT: "[NOW] 80",
                  pv.OPENING_DIRECTIVE_KEY: ("80",)})
    assert record("$ 80", ctx)["unsourced"] == ["money"]
    said = {(cls, machine) for cls, _, machine in pv.declared_texts(
        turn(**{mk.PERSONA_RULES: "Room 80.", mk.EGO_CONTEXT: "[NOW] 80"}), contact="80", reader=READER,
        session=["80"])}
    assert said == {("product_config", False), ("clock", False), ("contact", True), ("contact_session", True)}


def test_a_call_that_says_nothing_of_how_it_ended_grounds_nothing():
    call = SimpleNamespace(tool="book", result="80", arguments={"t": "95"})
    of = {"contact": "", "reader": READER}
    assert pv.live_sources(turn(), executions=lambda ctx: [call], **of) == []
    call.ok = True
    assert len(pv.live_sources(turn(), executions=lambda ctx: [call], **of)) == 1


# -- a stored turn ----------------------------------------------------------------------------

def replay(reply, trace, **known):
    return pv.provenance_from_trace(reply, trace, reader=READER, known_tools=TOOLS, **known)


@pytest.mark.parametrize("trace", [
    {"ego": {"tools": [{"tool": "lookup", "result": "80", "ok": True, "truncated": False}]}},
    {"ego": {"discarded_tools": [{"tool": "lookup", "result": "80", "ok": True, "truncated": False}]}},
    {"consult": {"tools": [{"tool": "lookup", "result": "80", "ok": True, "truncated": False}]}},
    {"judge": {"ledger": [{"tools": [{"tool": "lookup", "result": "80", "ok": True, "truncated": False}]}]}},
    {"ego": {"tools": [{"tool": "lookup", "args": {"text": "$ 80"}, "ok": True,
                        "side_effect": True, "truncated": False}]}},
], ids=["ego", "discarded", "consult", "ledger", "arguments"])
def test_every_tool_row_of_a_trace_is_a_source(trace):
    rec = replay("$ 80 and $ 95", trace)
    assert rec["tools"] == {"lookup": 1} and rec["unsourced"] == ["money"]
    assert rec["in_context"] is None


def test_the_arguments_of_a_ledger_row_are_not_read():
    row = {"tool": "x", "args": {"t": "$ 80"}, "ok": True, "side_effect": True, "truncated": False}
    assert replay("$ 80", {"judge": {"ledger": [{"tools": [row]}]}})["unsourced"] == ["money"]
    for effect in (None, False, 1, "yes"):
        read_row = {**row, "side_effect": effect}
        assert replay("$ 80", {"ego": {"tools": [read_row]}})["unsourced"] == ["money"]


@pytest.mark.parametrize("ok,field,kind", [
    (False, "unsourced", ["money"]), (None, "undecidable", ["money"]), ("yes", "undecidable", ["money"]),
    (True, "unsourced", [])], ids=str)
@pytest.mark.parametrize("where", ["tools", "discarded_tools"])
def test_a_row_of_a_trace_grounds_a_value_when_it_says_it_succeeded(ok, field, kind, where):
    row = {"tool": "x", "result": "$ 80", "args": {"t": "$ 80"}, "ok": ok, "side_effect": True, "truncated": False}
    assert replay("$ 80", {"ego": {where: [row]}})[field] == kind
    assert replay("$ 80", {"judge": {"ledger": [{"tools": [row]}]}})[field] == kind


@pytest.mark.parametrize("cut", [True, None, 0], ids=str)
def test_a_row_that_does_not_say_it_is_whole_counts_as_cut(cut):
    trace = {"ego": {"tools": [{"tool": "x", "result": "7", "ok": True, "truncated": cut}]}}
    assert replay("$ 80", trace)["undecidable"] == ["money"]


def test_the_time_of_a_stored_turn_is_not_known_and_its_date_is():
    rec = replay("On 5/10 at 14:30.", {"flags": {"today": "5/10/2031"}})
    assert sources(rec) == {"clock": 1} and rec["undecidable"] == ["time"]


def test_what_the_trace_does_not_hold_comes_in_by_name():
    rec = replay("$ 1, $ 2, $ 3, $ 4 and $ 5.", None, user_input="1", declared_values=("$ 2", 3),
                 product_config=("$ 3", " ", None), session_inputs=("4", ""),
                 opening_directive="$ 5")
    assert sources(rec) == {"contact": 1, "persona_config": 1, "product_config": 1,
                            "contact_session": 1, "opening_directive": 1}


def test_what_a_source_holds():
    source = READER.source_from_text("tool", "5/10 and 6/10/2031, 80", machine=False)
    assert source.dates == {(5, 10): ("5/10",), (6, 10): ("6/10/2031",)}
    assert source.truncated is False and len(source.keys) == 2
    assert READER.source_of("clock", ["5/10", 3], truncated=True).truncated is True
    money = [READER.grammar.value_keys(f"$ {n}")[0] for n in (80, 95)]
    assert READER.machine_values("$ 80, 80 and 95, 95") == [("$ 80", money[0]), ("95", money[1])]


def test_the_reader_reads_a_repeated_value_once():
    assert READER.values("$ 80, $ 80.00 and 14:30, 14:30") == [
        ("$ 80", READER.grammar.value_keys("$ 80")[0]), ("14:30", ("time", 14, 30))]
    assert pv._kind(()) == "?" and pv._kind(("x",)) == "?"
