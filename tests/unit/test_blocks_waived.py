"""A link that was asked for, and the answer that says the recipient already has it."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, fields, replace
from types import SimpleNamespace

import pytest

from cogno_soma.blocks import split, waived
from tests.unit import _blocks_kit as kit

LEXICON = waived.LinkLexicon(
    include=re.compile(r"\badd the (?:map|link)\b", re.I), waives=re.compile("already has it", re.I),
    waives_bare=re.compile("without the link", re.I), link=re.compile(r"\b(?:link|map)\b", re.I),
    asks=re.compile(r"\bsend me\b", re.I))
READER = waived.LinkWaiver(LEXICON, 20)
URL = "https://example.com/map"


@pytest.mark.parametrize("texts,found", [
    ((URL,), True), (("see WWW.example.com",), True), (("a", None, "HTTP://x"), True),
    (("example.com",), False), ((None, 3), False), ((), False)])
def test_a_url(texts, found):
    assert waived.has_url(*texts) is found


def test_the_request_to_include_one():
    assert READER.asks_to_include_a_link("please ADD THE LINK") is True
    assert READER.asks_to_include_a_link("the link is old") is False
    assert READER.asks_to_include_a_link(None) is False


@pytest.mark.parametrize("text,has_it", [
    ("she already has it", True), (f"she already has it: {URL}", True),
    ("send it without the link", True), (f"without the link they get lost: {URL}", False),
    ("send it", False), (None, False)])
def test_the_recipient_already_has_it(text, has_it):
    assert READER.says_already_has_it(text) is has_it


@pytest.mark.parametrize("reply,asks", [
    ("What is the link?", True), ("Send me the map", True), ("I have the link", False),
    ("The link is on. Send me the date", False), ("The link is on\nWhat day?", False),
    ("The map! What day?", False), ("", False), (None, False)])
def test_a_reply_that_asks_for_one(reply, asks):
    assert READER.reply_asks_for_a_link(reply) is asks


@pytest.mark.parametrize("field", [f.name for f in fields(waived.LinkLexicon)])
@pytest.mark.parametrize("pattern", ["", "^", "a*", "(?:)", "|x", r"\s*$", "(?=)", r"\b(?:)\b", r"\w+", "."])
def test_a_pattern_that_is_found_in_a_text_that_says_nothing_is_refused(field, pattern):
    """An empty list of words, joined into a pattern, is found in every reply: the link would be
    waived on each of them, and the judge told so."""
    with pytest.raises(ValueError, match=f"LinkLexicon.{field} "):
        replace(LEXICON, **{field: re.compile(pattern)})


def test_a_pattern_is_a_compiled_one():
    for pattern in ("already has it", None):
        with pytest.raises(ValueError, match="LinkLexicon.waives "):
            replace(LEXICON, waives=pattern)
    assert replace(LEXICON, waives=re.compile("(?=.*has it)")).waives.search("she has it")


# ── the ask ───────────────────────────────────────────────────────────────────────────────

def _record(reply="Which link?", **kw):
    base = dict(request="Add the link \n to it", awaiting=False, gate_asked=False, now=100)
    return READER.asked_record(kit.turn(reply), **{**base, **kw})


def test_a_turn_that_asked_for_a_link_leaves_the_request():
    assert _record() == {"at": 100.0, "request": "Add the link to it"}
    assert _record(request="add the link to the letter")["request"] == "add the link to the…"
    assert _record(reply=None, gate_asked=True) is not None


@pytest.mark.parametrize("kw", [
    {"awaiting": True}, {"awaiting": None}, {"awaiting": []}, {"request": "send it"}, {"request": None},
    {"request": f"add the link {URL}"}, {"reply": "Done."}, {"reply": None},
    {"reply": "Done.", "gate_asked": "yes"}, {"now": float("nan")}, {"now": float("inf")},
    {"now": True}, {"now": "100"}, {"now": 10 ** 400}], ids=lambda kw: str(kw)[:40])
def test_any_other_turn_leaves_nothing(kw):
    assert _record(**kw) is None


def test_the_longest_request_is_a_positive_number():
    for limit in (0, -1, None, True):
        with pytest.raises(ValueError, match="request_chars"):
            waived.LinkWaiver(LEXICON, limit)


def test_a_turn_it_cannot_read_leaves_nothing_and_the_log_has_no_text(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.waived")
    class Broken:
        @property
        def superego_result(self):
            raise RuntimeError("a private text")
    assert READER.asked_record(Broken(), request="add the link to a private text", awaiting=False,
                               gate_asked=True, now=1) is None
    assert caplog.messages == ["link_ask_unreadable error=RuntimeError"]


# ── its life ──────────────────────────────────────────────────────────────────────────────

ROW = {"at": 100, "request": "add  the link"}


def _pending(row=ROW, now=150, ttl_s=60, **kw):
    return READER.pending({waived.STATE_KEY: row}, now=now, ttl_s=ttl_s, **kw)


@pytest.mark.parametrize("now,ttl_s,alive", [
    (100, 60, True), (160, 60, True), (160.5, 60, False), (99, 60, False), (150, 0, False),
    (150, -1, False), (100, 0, False), (None, 60, False), (150, float("nan"), False), (150, float("inf"), False), (150, None, False),
    (float("nan"), 60, False), (150, True, False), (101, 1, True), (100, 0.5, True)])
def test_the_ask_lives_as_long_as_a_hold(now, ttl_s, alive):
    assert _pending(now=now, ttl_s=ttl_s) == ({"at": 100.0, "request": "add the link"} if alive else None)


def test_only_the_named_option_keeps_an_ask_for_ever():
    assert _pending(now=10 ** 9, ttl_s=0, never_expires=True) is not None
    assert _pending(now=10 ** 9, ttl_s=0, never_expires=1) is None


@pytest.mark.parametrize("row", [None, "x", {}, {**ROW, "at": None}, {**ROW, "at": True},
                                 {**ROW, "at": "100"}, {**ROW, "at": float("nan")}, {**ROW, "request": " "},
                                 {**ROW, "request": 3}, {**ROW, "at": 10 ** 400}], ids=lambda r: str(r)[:40])
def test_a_damaged_record_is_no_ask(row):
    assert _pending(row) is None and _pending(row, never_expires=True) is None
    assert READER.pending(None, now=1, ttl_s=1) is READER.pending("x", now=1, ttl_s=1) is None


@pytest.mark.parametrize("text,record,live_hold,answer", [
    ("she already has it", ROW, False, True), ("she already has it", None, False, False),
    ("she already has it", ROW, True, False), ("she already has it", ROW, None, False),
    (f"she already has it: {URL}", ROW, False, False), ("ok", ROW, False, False)])
def test_the_answer_that_waives_it(text, record, live_hold, answer):
    assert READER.answers_with_waiver(text, record, live_hold=live_hold) is answer


# ── the rest of the turn ──────────────────────────────────────────────────────────────────

def test_the_contacts_recent_lines_and_nothing_else():
    state = {"transcript": [["one", "r", 1.0], ["two", f"r {URL}", 2.0], ["three", "", 3.0]]}
    assert waived.requester_turns_text(state, turns=2) == "two\nthree"
    assert waived.requester_turns_text(state, turns=9) == "one\ntwo\nthree"
    assert waived.requester_turns_text(None, turns=1) == ""
    for turns in (0, -1, None):
        with pytest.raises(ValueError, match="turns"):
            waived.requester_turns_text(state, turns=turns)


@dataclass
class Config:
    limits_prompt: str = "Limits."


def test_the_judge_is_told_only_when_the_turn_says_true():
    cfg = Config()
    told = waived.with_link_waived_rule(cfg, {waived.LINK_WAIVED_KEY: True}, rule="It may go without.")
    assert told.limits_prompt == "Limits.\n\nIt may go without." and cfg.limits_prompt == "Limits."
    for metadata in (None, {}, {waived.LINK_WAIVED_KEY: "true"}, {waived.LINK_WAIVED_KEY: 1}, "x"):
        assert waived.with_link_waived_rule(cfg, metadata, rule="x") is cfg
    blind = Config("")
    assert waived.with_link_waived_rule(blind, {waived.LINK_WAIVED_KEY: True}, rule="x") is blind
    for rule in ("", " ", None):
        with pytest.raises(ValueError, match="rule"):
            waived.with_link_waived_rule(cfg, {waived.LINK_WAIVED_KEY: True}, rule=rule)
    guarded = waived.with_link_waived_rule(cfg, {waived.LINK_WAIVED_KEY: True}, rule=kit.HEADER)
    assert guarded.limits_prompt == f"Limits.\n\n\\{kit.HEADER}"


def _block(request, limit=30, **kw):
    return waived.link_waived_block({"request": request}, wording=kit.WAIVED, limit=limit, **kw)


def test_the_block_and_its_two_halves():
    block = _block("add the link \n to it")
    assert str(block) == "[NO LINK] They asked («add the link to it»). Send it without."
    assert split.halves(block) == (
        "[NO LINK] The request is in «[NO LINK request]». Send it without.",
        "[NO LINK request]\n«add the link to it»")
    assert "«add the…»" in _block("add the link", limit=9)


def test_a_sentence_that_lost_its_value_is_refused():
    kit.refuses_what_it_cannot_say(kit.WAIVED)


def test_no_request_is_no_block():
    assert _block("") == _block(None) == _block(3) == ""
    assert waived.link_waived_block(None, wording=kit.WAIVED, limit=9) == ""
    with pytest.raises(ValueError, match="limit"):
        waived.link_waived_block(None, wording=kit.WAIVED, limit=0)


def test_the_request_cannot_close_the_fence():
    assert "(/context_data)" in split.halves(_block(kit.FENCE))[1]
    assert kit.FENCE in _block(kit.FENCE, unguarded=True)


def test_the_trace_is_two_booleans():
    metadata: dict = {}
    waived.note(metadata)
    assert metadata == {}
    waived.note(metadata, left=True)
    waived.note(metadata, routed=True)
    assert waived.trace_section(metadata[waived.TRACE_KEY]) == {"left": True, "routed": True}
    assert waived.trace_section({"left": 1, "routed": "x", "other": True}) == {}
    assert waived.trace_section(None) == {}
    waived.note(SimpleNamespace(), left=True)
    waived.note(None, left=True)
