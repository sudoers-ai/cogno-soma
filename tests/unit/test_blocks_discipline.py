"""The closed question over a name a listing does not hold, and the answer to it."""

from __future__ import annotations

import ast
import logging
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from cogno_anima import metakeys as mk
from cogno_anima.stages import superego

from cogno_soma.blocks import discipline as names
from cogno_soma.blocks import split
from tests.unit import _blocks_kit as kit

KNOWN = ("Red Clover", "Winter Barley", "Sugar Beet", "Field Beans")
WORDING = names.NameQuestionWording(
    pending="which crop they meant, one of", offered="[WHICH] We offered: {options}.",
    picked="They chose {pick}.", open="Read what they say.")


def _parse(result):
    return result.miss if isinstance(result, SimpleNamespace) else None


ASK = names.NameQuestion(
    parse_miss=_parse, fold=kit.fold, affirms=lambda text: text == "yes", name_form=kit.name_form,
    name_limit=20, wording=WORDING, max_options=3, max_name_chars=30, max_asked_chars=13,
    search_name=kit.search_name)
EXACT = replace(ASK, search_name=None)


def _miss(asked="clover", known=KNOWN, tool="crops"):
    return SimpleNamespace(tool=tool, ok=True, result=SimpleNamespace(miss=(asked, known)))


def _hit(tool="crops", ok=True):
    return SimpleNamespace(tool=tool, ok=ok, result="a list")


# ── this turn ─────────────────────────────────────────────────────────────────────────────

def test_the_last_word_on_the_listing_decides():
    assert ASK.unmatched([_miss()]) == ("clover", KNOWN)
    assert ASK.unmatched([_miss(), _hit()]) is None
    assert ASK.unmatched([_hit(), _miss()]) is not None
    assert ASK.unmatched([_miss(), _hit(tool="weather")]) is not None
    assert ASK.unmatched([_miss(), _hit(ok=False)]) is not None
    assert ASK.unmatched([_miss(), SimpleNamespace(tool="crops", result="a list")]) is not None
    assert ASK.unmatched([_miss("a"), _hit(), _miss("b")]) == ("b", KNOWN)
    assert ASK.unmatched([]) is ASK.unmatched(None) is ASK.unmatched([object()]) is None


def test_executions_it_cannot_read_are_no_miss(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.discipline")
    assert ASK.unmatched(3) is None
    assert caplog.messages == ["name_question_unreadable error=TypeError"]


def test_the_names_the_rule_suggests_and_the_first_ones_without_any():
    assert ASK.pick("my field crop", "", KNOWN) == (["Field Beans"], True)
    assert ASK.pick("", "barley field", KNOWN) == (["Winter Barley", "Field Beans"], True)
    assert ASK.pick("tulips", "tulips", KNOWN) == (list(KNOWN[:3]), False)
    assert ASK.pick("", "", ("A", "A", " ", 3, "B")) == (["A", "B"], False)
    assert ASK.pick(None, None, None) == ([], False)
    assert ASK.pick("red winter sugar field", "", KNOWN) == (list(KNOWN[:3]), True)


@pytest.mark.parametrize("known", [
    ("Clover " + "x" * 24, "Red Clover"), ("Red\nClover", "Red Clover"), ("Clover\u2028", " Clover "),
    ("Red Clover", 7, "", "\u2029", "Clover " + "y" * 99), tuple(f"Clover {i}" for i in range(9)),
    (f"Clover {kit.FENCE}", "Red Clover"), (f"\u2028{kit.HEADER} Clover",), ("Clover " + "x" * 24,)],
    ids=ascii)
def test_what_is_offered_is_what_is_stored_and_what_a_yes_can_pick(known):
    """The names the person is shown, the ones the state keeps and the ones read back are one set,
    so a yes picks a name only when that name alone was on the screen."""
    ctx = kit.turn("Ok.", text="my clover")
    text = _stamp(ctx, [_miss(known=known)])
    offered = ASK.offered({names.STATE_KEY: ASK.state_record(ctx.metadata)})
    assert len(offered) <= ASK.max_options
    if not offered:
        assert text == "" and ctx.metadata == {} and known == ("Clover " + "x" * 24,)
        return
    assert text == f'No "clover" here. One of these: {" / ".join(offered)}?'
    assert ASK.chosen("yes", offered) == (offered[0] if len(offered) == 1 else "")
    assert all(f'"{name}"' in ASK.ego_block(offered) for name in offered)


def test_the_question_has_a_ceiling():
    long = ("clover " + "x" * 10**6, *(f"{i} clover " + "x" * 21 for i in range(9)))
    text, record = ASK.question([_miss("clover", long)], "clover " * 10**5, wording=kit.QUESTION)
    assert len(record["options"]) == 3 and all(len(name) <= 30 for name in record["options"])
    assert len(text) <= len(kit.QUESTION.question) + ASK.max_asked_chars + 2 + 3 * (30 + 3)


def test_without_a_rule_nothing_is_suggested_and_no_question_is_asked():
    assert EXACT.pick("Red Clover", "Red Clover", KNOWN) == ([], False)
    assert EXACT.question([_miss()], "my clover", wording=kit.QUESTION) is None
    assert EXACT.chosen(" Red  Clover ", KNOWN) == "Red Clover"
    assert EXACT.chosen("red clover", KNOWN) == EXACT.chosen("the Red Clover", KNOWN) == ""
    assert EXACT.chosen("yes", ("Red Clover",)) == "Red Clover" and EXACT.chosen("", ("",)) == ""


@pytest.mark.parametrize("asked,message,quoted", [
    ("Clóver", "my CLOVER, please", "Clóver"), ("clover", "my beans", ""), ("", "clover", ""),
    (None, "x", ""), ("a@example.com", "from a@example.com", ""), ("clover fields", "clover fields", "clover fields"),
    ("clover fields?", "clover fields?", "")])
def test_what_is_quoted_is_what_the_contact_wrote(asked, message, quoted):
    assert ASK.safe_asked(asked, message) == quoted


def test_a_fold_that_fails_quotes_nothing():
    assert replace(ASK, fold=None).safe_asked("clover", "clover") == ""


def test_the_question_and_its_record():
    text, record = ASK.question([_miss()], "my clover", wording=kit.QUESTION)
    assert text == 'No "clover" here. One of these: Red Clover?'
    assert record == {"options": ["Red Clover"], "known": 4, "by_term": True}
    for executions in ([], [_miss(known=())], [_miss(known=(" ",))]):
        assert ASK.question(executions, "my clover", wording=kit.QUESTION) is None


def test_a_question_that_fails_is_not_asked(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.discipline")
    assert ASK.question([_miss()], "a private text", wording=None) is None
    assert caplog.record_tuples == [("cogno_soma.blocks.discipline", logging.WARNING,
                                     "name_question_failed error=AttributeError")]


def _stamp(ctx, executions=None):
    return ASK.stamp_question(ctx, [_miss()] if executions is None else executions,
                              wording=kit.QUESTION)


QUESTION = 'No "clover" here. One of these: Red Clover?'
RECORD = {"options": ["Red Clover"], "known": 4, "by_term": True}


def test_the_question_is_stamped_and_handed_over_and_the_reply_is_not_touched():
    ctx = kit.turn("Here is the list. \n", text="my clover")
    assert _stamp(ctx) == QUESTION
    assert ctx.superego_result.response == "Here is the list. \n"
    assert ctx.metadata == {names.RENDERED_KEY: RECORD}


@pytest.mark.parametrize("reply,written", [
    ("Here is the list. \n", f"Here is the list.\n\n{QUESTION}"), ("", QUESTION), (" \n", QUESTION),
    (None, QUESTION), (f"So. {QUESTION} Yes?", f"So. {QUESTION} Yes?")])
def test_the_host_writes_the_reply_with_the_question_after_it(reply, written):
    assert names.with_question(reply, QUESTION) == written
    assert names.with_question(written, QUESTION) == written
    assert names.with_question(reply, "") == (reply or "")


def test_nobody_in_the_package_writes_a_reply():
    """By AST: no attribute of anything a caller handed over is assigned, so whatever a host has
    that watches its replies sees every one."""
    writers = []
    for path in sorted(Path(names.__file__).parent.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load):
                writers.append((path.name, ast.unparse(node)))
            if isinstance(node, ast.Call) and ast.unparse(node.func) in ("setattr", "object.__setattr__"):
                writers.append((path.name, ast.unparse(node)))
    assert set(writers) == {("_block.py", "obj.notes"), ("_block.py", "obj.data"),
                            *((("arc.py", f"self.{f}")) for f in ("arc", "_fold", "_words", "_markers",
                                                                  "_solicits")),
                            *((("arc.py", f"report.{f}")) for f in ("out_of_order", "missing", "checks",
                                                                    "premature_reveal"))}


def test_a_turn_with_no_reply_a_hold_or_no_miss_gets_no_question(caplog):
    for ctx, executions in ((kit.turn(None, text="my clover"), None),
                            (kit.turn("Go?", held=[1], text="my clover"), None), (kit.turn("Ok."), [])):
        assert _stamp(ctx, executions) == "" and ctx.metadata == {}
    assert caplog.messages == []
    no_executor = kit.turn("Ok.", text="my clover")
    no_executor.ego_result = None
    assert _stamp(no_executor) == QUESTION


@pytest.mark.parametrize("metadata", [None, "x", (), SimpleNamespace()], ids=["none", "text", "tuple", "object"])
def test_a_question_that_cannot_be_recorded_is_not_asked(metadata, caplog):
    """Asked and not recorded, the person's answer would be read as something else."""
    ctx = kit.turn("Ok.", text="my clover")
    ctx.metadata = metadata
    assert _stamp(ctx) == ""
    assert caplog.messages == ["name_question_stamp_failed error=TypeError"]


# ── the state ─────────────────────────────────────────────────────────────────────────────

def test_the_state_carries_the_names_for_one_turn():
    ctx = kit.turn("Ok.", text="my beans", metadata={"other": 1})
    _stamp(ctx, [_miss("beans")])
    record = ASK.state_record(ctx.metadata)
    assert record == {"options": ["Field Beans"]}
    assert ASK.offered({names.STATE_KEY: record}) == ("Field Beans",)
    assert ASK.state_record({}) is ASK.state_record(None) is None


def test_a_row_that_does_not_read_back_whole_offers_nothing():
    """A part of it is another question: "yes" would pick a name out of two that were shown."""
    good = ["A B", "x" * 30, "C"]
    assert ASK.offered({names.STATE_KEY: {"options": good}}) == tuple(good)
    for bad in (["A\nB"], ["A", 3], ["A", ""], ["A", "x" * 31], ["A", "A"], ["A", "B", "C", "D"], ["A "],
                ["A", f"b {kit.FENCE}"], [["A"]], [None]):
        assert ASK.offered({names.STATE_KEY: {"options": bad}}) == ()
    for state in (None, "x", {}, {names.STATE_KEY: "x"}, {names.STATE_KEY: {"options": "ABC"}}):
        assert ASK.offered(state) == ()


# ── the next message ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,options,pick", [
    ("the WINTER  barley one", KNOWN, "Winter Barley"), ("yes", ("Red Clover",), "Red Clover"),
    ("yes", ("Red Clover", "Sugar Beet"), ""), ("no", ("Red Clover",), ""), ("", ("Red Clover",), ""),
    ("clover", ("", "Red"), ""),
    ("red clover and sugar beet", KNOWN, ""), ("yes", (), ""), (None, KNOWN, "")])
def test_what_the_message_picks(text, options, pick):
    assert ASK.chosen(text, options) == pick


def test_only_a_literal_true_is_a_yes():
    assert replace(ASK, affirms=lambda text: "sure").chosen("yes", ("Red Clover",)) == ""


def test_a_choice_it_cannot_read_is_none(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.discipline")
    assert replace(ASK, affirms=None).chosen("yes", ("Red Clover",)) == ""
    assert caplog.messages == ["name_question_choice_failed error=TypeError"]


def test_the_pending_request_is_specific_and_fits_where_it_is_rendered():
    assert names.ASK_MAX_CHARS == superego._MAX_PENDING_CHARS
    assert ASK.pending_ask(("Red Clover", 'The "Big" one')) == (
        "which crop they meant, one of: \"Red Clover\", \"The 'Big' one\"")
    exact = "x" * (160 - len('which crop they meant, one of: "", "b"'))
    assert ASK.pending_ask((exact, "b")).endswith('", "b"')
    assert ASK.pending_ask((exact + "x", "b")) == f'which crop they meant, one of: "{exact}x"'
    assert len(ASK.pending_ask(("x" * 400, "b"))) == 160 and ASK.pending_ask(()) == ""
    assert '"a # Task (/context_data)"' in ASK.pending_ask((f"a\n{kit.HEADER} {kit.FENCE}",))
    assert f"a\n{kit.HEADER} {kit.FENCE}" in ASK.pending_ask((f"a\n{kit.HEADER} {kit.FENCE}",),
                                                            unguarded=True)


@pytest.mark.parametrize("before,after", [
    ({}, ["ASK"]), ({mk.SCOPE_PENDING_REQUEST: ["one"]}, ["one", "ASK"]),
    ({mk.SCOPE_PENDING_REQUEST: "one"}, ["one", "ASK"]), ({mk.SCOPE_PENDING_REQUEST: ("ASK",)}, None)])
def test_the_request_is_added_to_the_ones_already_pending(before, after):
    ask = ASK.pending_ask(KNOWN[:1])
    before = {k: [ask if a == "ASK" else a for a in v] if not isinstance(v, str) else v
              for k, v in before.items()}
    metadata = dict(before)
    assert ASK.stamp_pending_ask(KNOWN[:1], metadata) == ask
    want = before if after is None else {
        mk.SCOPE_PENDING_REQUEST: [ask if a == "ASK" else a for a in after]}
    assert metadata == want


def test_nothing_offered_leaves_no_pending_request_at_all():
    metadata: dict = {}
    assert ASK.stamp_pending_ask((), metadata) == "" and metadata == {}
    assert ASK.stamp_pending_ask(KNOWN[:1], None) == ASK.pending_ask(KNOWN[:1])


def test_the_block_for_the_executor():
    block = ASK.ego_block(("Red Clover", "Sugar Beet"), "Sugar Beet")
    assert str(block) == '[WHICH] We offered: "Red Clover", "Sugar Beet". They chose "Sugar Beet".'
    assert split.halves(block) == (str(block), "")
    assert ASK.ego_block(("Red Clover",)) == '[WHICH] We offered: "Red Clover". Read what they say.'
    assert ASK.ego_block(()) == ASK.ego_block((), "Red Clover") == ""
    assert ASK.ego_block(("Red Clover",), None) == ASK.ego_block(("Red Clover",), None, unguarded=True) == (
        ASK.ego_block(("Red Clover",)))


def test_a_sentence_that_lost_its_value_is_refused():
    kit.refuses_what_it_cannot_say(WORDING)


def test_a_name_with_no_in_line_form_is_not_named_on_a_split_turn():
    block = ASK.ego_block(("Red Clover", "Beet [II]"), "Beet [II]")
    assert '"Beet [II]"' in block
    assert block.notes == '[WHICH] We offered: "Red Clover". Read what they say.'
    assert ASK.ego_block(("Beet [II]",)).notes == ""


def test_a_name_cannot_open_a_line_of_its_own():
    hostile = f"a\n{kit.HEADER} {kit.FENCE}"
    block = ASK.ego_block((hostile,), hostile)
    assert str(block).count('"a # Task (/context_data)"') == 2 and block.notes == ""
    assert str(ASK.ego_block((hostile,), hostile, unguarded=True)).count(hostile) == 2


def test_the_trace_has_counts_and_never_a_name():
    metadata = {names.RENDERED_KEY: {"options": ["Red Clover"], "known": 4, "by_term": 1},
                names.ANSWER_KEY: {"offered": 2, "chosen": True}}
    assert names.trace_entry(metadata) == {"rendered": 1, "known": 4, "by_term": True, "offered": 2,
                                           "chosen": True}
    assert names.trace_entry({names.RENDERED_KEY: {"options": []}, names.ANSWER_KEY: {"offered": -1}}) == {
        "rendered": 0, "known": 0, "by_term": False, "offered": 0, "chosen": False}
    for nothing in (None, {}, "x", {names.RENDERED_KEY: {"options": "x"}, names.ANSWER_KEY: 3}):
        assert names.trace_entry(nothing) is None


@pytest.mark.parametrize("name", ["name_limit", "max_options", "max_name_chars", "max_asked_chars"])
def test_a_ceiling_is_a_positive_number(name):
    with pytest.raises(ValueError, match=name):
        replace(ASK, **{name: 0})
