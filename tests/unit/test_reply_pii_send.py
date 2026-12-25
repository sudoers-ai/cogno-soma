"""A request to send, stopped for its personal data, is recognised as one."""

from __future__ import annotations

import logging
import re
from types import SimpleNamespace

import pytest

from cogno_soma.reply import pii_send as ps
from tests.unit._reply_fakes import broken, fold


def unnegated(patterns, text):
    return any(re.search(p, text) and not re.search(rf"\bnot {p}", text) for p in patterns)


WORDS = ps.SendWords(named=re.compile(r"\be-?mail\b"), other=re.compile(r"\bcalendar\b"),
                     verbs=(r"send\b", r"forward\b"), fold=fold, fold_for_verbs=fold,
                     search_unnegated=unnegated)
SENDS = (ps.SendTool("mail", lambda text: ps.asks_to_send(text, WORDS)),
         ps.SendTool("tell_person", lambda text: "tell" in text))
SAID = "send Ana an e-mail with her document number"


def turn(said=SAID, route="SUPEREGO", action="ACTION_REQUEST", risk="HIGH"):
    return SimpleNamespace(user_input=said, id_result=SimpleNamespace(triad_route=route),
                           intent=SimpleNamespace(intent_class=action, pii_risk=risk))


def tool(ctx=None, sends=SENDS, offered=("mail", "tell_person")):
    return ps.pii_send_tool(ctx or turn(), sends=sends, offered=offered)


def test_the_tool_of_the_send_that_was_stopped():
    assert tool() == "mail" and tool(turn("tell Ana her number")) == "tell_person"
    assert tool(turn("tell Ana by e-mail, send it")) == "mail"             # the first yes wins
    assert tool(offered=("tell_person",)) == ""                            # not on the table
    assert ps.pii_routed_send(turn(), sends=SENDS, offered={"mail"}) is True


@pytest.mark.parametrize("ctx", [
    turn(route="EGO"), turn(action="QUESTION"), turn(risk="CRITICAL"), turn(risk="MEDIUM"),
    turn(risk=None), turn("what is an e-mail?"), SimpleNamespace(user_input=SAID),
    SimpleNamespace(user_input=SAID, id_result=object(), intent=None),
], ids=["executor", "question", "critical", "medium", "none", "no send", "no id", "no intent"])
def test_any_other_turn_is_not_the_case(ctx):
    assert tool(ctx) == "" and ps.pii_routed_send(ctx, sends=SENDS, offered={"mail"}) is False


@pytest.mark.parametrize("offered", [None, (), "mail tell_person"], ids=str)
def test_a_table_that_is_not_one_offers_nothing(offered):
    assert tool(offered=offered) == ""


@pytest.mark.parametrize("answer", ["yes", 1, None], ids=str)
def test_only_a_literal_true_is_a_yes(answer):
    assert tool(sends=(ps.SendTool("mail", lambda text: answer),)) == ""


def test_a_question_that_raises_is_not_the_case(caplog):
    caplog.set_level(logging.DEBUG)
    assert tool(sends=(ps.SendTool("mail", broken),)) == ""
    assert "pii_send_unreadable error=RuntimeError" in caplog.text and "secret" not in caplog.text


@pytest.mark.parametrize("said,asks", [
    ("Send an E-MAIL", True), ("send a letter", False), ("the e-mail of Ana", False),
    ("send the calendar by e-mail", False), ("do not send an e-mail", False),
])
def test_the_words_of_a_send(said, asks):
    assert ps.asks_to_send(said, WORDS) is asks


def test_the_record_names_the_reason_and_the_tool_and_no_argument():
    assert ps.not_proposed_stamp("mail") == {"code": "pii",
                                             "calls": [{"tool": "mail", "arguments": {}}]}
    assert ps.pii_send_of("not_proposed") == "not_proposed"
    assert ps.pii_send_of("other") == ps.pii_send_of(None) == ps.pii_send_of(["not_proposed"]) == ""
