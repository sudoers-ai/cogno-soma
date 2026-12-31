"""``cogno_soma.holds.date_resume`` and ``.carry``: a request that runs one turn later."""

from __future__ import annotations

import re
from datetime import date
from types import SimpleNamespace

import pytest

from cogno_soma.holds import carry as t
from cogno_soma.holds import date_resume as r

TODAY = date(2031, 3, 4)
REQUEST = "marca a prova amanhã às 9"


def bare(text):
    return text.strip().lower() in ("amanhã", "amanha")


def days(text, today):
    assert today == TODAY
    return [int(n) for n in re.findall(r"\d+", text)]


def boom(*_a, **_k):
    raise RuntimeError("no")


def ex(expression="amanhã", tool="which_day", ok=False, **more):
    return SimpleNamespace(tool=tool, ok=ok, arguments={"expression": expression}, **more)


def bare_in_spanish(text):
    return text == "mañana"


def record(executions, text=REQUEST, is_bare=bare):
    return r.pending_record(executions, text, tool="which_day", is_bare_tomorrow=is_bare)


def resume(answer, rec=None, proactive=False, is_bare=bare, mentions=days, **more):
    st = {r.DATE_RESUME_STATE_KEY: record([ex()]) if rec is None else rec, **more}
    return r.resumed_request(st, answer, today=TODAY, proactive=proactive, is_bare_tomorrow=is_bare,
                             date_mentions=mentions)


# ── the date ──────────────────────────────────────────────────────────────────────────────────

def test_the_turn_that_asked_leaves_the_request():
    assert record([ex("sexta"), ex()]) == {"text": REQUEST, "span": [14, 20]}
    assert REQUEST[14:20] == "amanhã"
    assert record([SimpleNamespace(tool="which_day", args_text="amanhã")]) != {}
    longest = "amanhã".ljust(1000)
    assert record([ex()], longest) == {"text": longest, "span": [0, 6]}
    assert resume("5", rec=record([ex()], longest)) == "5".ljust(995)


@pytest.mark.parametrize("executions, text", [
    ([], REQUEST), (None, REQUEST), ([ex(ok=True)], REQUEST), ([ex(tool="other")], REQUEST),
    ([ex("sexta")], REQUEST), ([ex(None)], REQUEST), ([None], REQUEST), ([ex()], "marca na sexta"),
    ([ex()], "amanhã, ou depois de amanhã"), ([ex()], ""), ([ex()], None), ([ex()], 5),
    ([ex()], "amanhã".ljust(1001))],
    ids=["none-ran", "none", "resolved", "other-tool", "other-day", "no-expression", "unreadable", "no-word",
         "two-words", "empty", "none-text", "not-text", "too-long"])
def test_nothing_to_resume(executions, text):
    assert record(executions, text) == {}


@pytest.mark.parametrize("text, resumed", [
    ("agenda con Ana mañana a las 10", "agenda con Ana dia 5 a las 10"),
    ("agenda con Ana MAÑANA a las 10", "agenda con Ana dia 5 a las 10"),
    ("MANANA a las 10", "dia 5 a las 10"),
    ("manana por la tarde", "dia 5 por la tarde"),
    ("mañana por la mañana", "dia 5 por la mañana"),
    ("Esta mañana no pude, agenda mañana", "Esta mañana no pude, agenda dia 5"),
    ("a las 9 de la  mañana, mañana", "a las 9 de la  mañana, dia 5"),
    ("habla mañana con Ana", "habla dia 5 con Ana")])
def test_the_word_in_spanish_is_the_day_and_never_the_morning(text, resumed):
    assert resume("dia 5", rec=record([ex("mañana")], text, is_bare=bare_in_spanish)) == resumed


@pytest.mark.parametrize("text", [
    "el jueves por la mañana", "el jueves por LA MANANA", "una mañana de estas", "cada mañana a las 9",
    "esta mañana a las 9", "esa mañana", "agenda por la\nmañana", "todas las mañanas",
    "pasado mañana a las 9", "Pasado  manana a las 9", "mañana o pasado mañana", "pasado mañana, no mañana",
    "mañana a las 9 o mañana a las 10", "amanhã ou mañana"])
def test_a_morning_another_day_or_two_days_in_spanish_leave_no_request(text):
    assert record([ex("mañana")], text, is_bare=bare_in_spanish) == {}


def test_a_test_that_raises_asked_nothing():
    assert not r.is_midnight_ambiguity_ask(ex(), tool="which_day", is_bare_tomorrow=boom)


def test_the_answer_takes_the_place_of_the_word():
    assert resume("dia  5") == "marca a prova dia 5 às 9"
    assert resume("5", rec=record([ex()], "marca para amanhã")) == "marca para 5"
    assert resume("pode ser no dia 5 de março viu") == "marca a prova pode ser no dia 5 de março viu às 9"


@pytest.mark.parametrize("answer", ["dia 5?", "dia 5？", "", None, "amanhã", "sexta", "5 ou 6",
                                    "um dois três quatro cinco seis sete oito 9"], ids=repr)
def test_an_answer_that_is_no_single_day(answer):
    assert resume(answer) == ""


@pytest.mark.parametrize("proactive", [True, None, 0, "no"], ids=repr)
def test_only_a_turn_of_the_contact_answers(proactive):
    assert resume("dia 5", proactive=proactive) == ""


def test_a_live_hold_owns_the_answer():
    assert resume("dia 5", awaiting_confirmation=True, held=[1]) == ""
    assert resume("dia 5", awaiting_confirmation=True, held=[]) != ""


def test_a_reader_that_raises_resumes_nothing():
    assert resume("dia 5", is_bare=boom) == "" == resume("dia 5", mentions=boom)


@pytest.mark.parametrize("rec", [
    5, {"text": 5, "span": [0, 1]}, {"text": "", "span": [0, 1]}, {"text": "x" * 1001, "span": [0, 1]},
    {"text": REQUEST, "span": [3, 3]}, {"text": REQUEST, "span": [0, 99]}, {"text": REQUEST, "span": [-1, 2]},
    {"text": REQUEST, "span": [False, 2]}, {"text": REQUEST, "span": [1]}, {"text": REQUEST}],
    ids=lambda rec: repr(rec)[:40])
def test_a_stored_record_is_checked(rec):
    assert resume("dia 5", rec=rec) == ""
    assert r.resumed_request(None, "dia 5", today=TODAY, proactive=False, is_bare_tomorrow=bare,
                             date_mentions=days) == ""


def test_the_trace_says_only_that_it_happened():
    assert r.trace_section(True) == {"represented": True}
    assert r.trace_section("a text") == {} == r.trace_section(1)


# ── the transfer ──────────────────────────────────────────────────────────────────────────────

def accepts(text, persona):
    assert persona == "CLERK"
    return text == "sim"


def run(text="sim", request="quero marcar  às 9", persona="clerk", me="CLERK", proactive=False,
        accept=accepts, **more):
    st = {t.TRANSFER_CARRIED_STATE_KEY: t.carried_record(persona, request), **more}
    return t.carried_request(st, text, persona_id=me, proactive=proactive, accepts=accept)


def test_the_yes_runs_the_request_that_came_with_the_transfer():
    assert run() == "quero marcar às 9"
    assert len(run(request="x" * 900)) == t.MAX_CARRIED_REQUEST_CHARS
    assert t.carried_record("", "x") == {} == t.carried_record("clerk", " \n")
    assert t.carried_record(None, "x") == {} == t.carried_record("clerk", None)


def test_what_does_not_run_it():
    assert run(text="sim, e o saldo") == "" == run(me="TUTOR") == run(me="")
    assert run(awaiting_confirmation=True, held=[1]) == "" == run(request="  ") == run(persona=" ")
    for proactive in (True, None, 0):
        assert run(proactive=proactive) == ""
    for accept in (boom, lambda *_a: 1, lambda *_a: None, lambda *_a: "accepted"):
        assert run(accept=accept) == ""
    for st in (None, {}, {t.TRANSFER_CARRIED_STATE_KEY: 5}, {t.TRANSFER_CARRIED_STATE_KEY: {}}):
        assert t.carried_request(st, "sim", persona_id="CLERK", proactive=False, accepts=accepts) == ""


def test_a_hold_is_read_wide():
    assert t.hold_is_live({"awaiting_confirmation": 1, "held": "x"})
    assert not t.hold_is_live({"held": [1]}) and not t.hold_is_live({"awaiting_confirmation": True})
    assert not t.hold_is_live(None)


@pytest.mark.parametrize("raw, section", [
    ({"persona": "CLERK", "represented": True, "request": "x"}, {"persona": "CLERK", "represented": True}),
    ({"persona": "CLERK", "represented": 1}, {}), ({"persona": "a request", "represented": True}, {}),
    ({"persona": "clerk", "represented": True}, {}), ({"persona": "A TEXT!", "represented": True}, {}), ({"persona": 5, "represented": True}, {}), (None, {})],
    ids=["ok", "truthy", "text", "lower", "upper-text", "number", "none"])
def test_the_trace_of_a_transfer(raw, section):
    assert t.carried_trace_section(raw) == section


def test_neither_record_has_a_clock_and_both_say_so():
    assert set(record([ex()])) == {"text", "span"}
    assert set(t.carried_record("TUTOR", "marca a prova")) == {"persona", "request"}
    assert "It has NO clock" in r.__doc__ and "It has NO clock" in t.__doc__
