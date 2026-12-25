"""``cogno_soma.holds.immediacy``: "now" takes the schedule off, and in doubt it does nothing."""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from cogno_soma.holds import immediacy as im
from tests.unit._holds_kit import FACTS, POST, POST_NOW, call, fold

class Unreadable:
    def __str__(self):
        raise RuntimeError("no")


SAID = dict(has_written_clock=False, ego_confirmed=False)
KW = dict(**SAID, facts=FACTS, fold=fold)


def boom(*_a, **_k):
    raise RuntimeError("no")


@pytest.mark.parametrize("text", ["manda agora", "agora", "sim, agora mesmo", "Envia imediatamente!",
                                  "pode mandar neste momento", "avisa a turma agora", "agora manda",
                                  "bom dia, manda agora", "manda agora: o torneio é às 15",
                                  "sim ok beleza isso agora"])
def test_an_order_for_now(text):
    assert im.asks_immediate(text.split(":")[0], names=["Sala Azul"], fold=fold, **SAID)
    assert im.asks_now(text)


@pytest.mark.parametrize("text", [
    "manda", "agora não", "não agora", "por agora ok", "agora sim", "até agora", "a partir de agora manda",
    "agora que vi, manda", "agora há pouco mandei", "manda agora?", "manda agora？", "agende agora",
    "manda agora e mais tarde", "manda agora e depois", "manda agora às 15", "manda agora e amanhã",
    "manda agora de novo", "manda agora também", "manda agora de manhã", "manda agora às duas",
    "manda agora na sexta", "se der manda agora", "quando chegar manda agora", "ainda manda agora",
    "deixa, manda agora", "espera, manda agora", "agora me fala o preço de tudo que tem",
    "diz que é agora", "manda: agora", "sim ok beleza isso mesmo agora", "programa e manda agora", "manda agora ½", "", None, 5])
def test_what_is_no_order_for_now(text):
    assert not im.asks_immediate(text, fold=fold, **SAID)


@pytest.mark.parametrize("veto", ["has_written_clock", "ego_confirmed"])
@pytest.mark.parametrize("value", [True, None, 0, "no"], ids=repr)
def test_only_false_lets_a_veto_pass(veto, value):
    assert not im.asks_immediate("manda agora", fold=fold, **{**SAID, veto: value})


def test_doubt_does_nothing():
    assert not im.asks_immediate("manda agora", fold=boom, **SAID)
    assert im.names_a_time_or_day("manda", fold=boom)
    assert not im.asks_immediate(Unreadable(), fold=fold, **SAID)
    assert not im.scheduled_only([POST], facts=SimpleNamespace(schedule_when=boom))
    broken = SimpleNamespace(schedule_when=FACTS.schedule_when, delivered_text=boom, about="")
    assert im.drop_held_when([SimpleNamespace(tool="post", arguments={"at": "x"})], "manda agora",
                             **{**KW, "facts": broken}) == []


def test_a_held_name_is_taken_out_as_whole_words():
    def reads(text, *names):
        return im.names_a_time_or_day(text, names, fold=fold)
    assert not reads("manda agora para a Sala Manhã", "Sala Manhã")
    assert reads("manda agora para a Sala Manhã", "Sala")
    assert reads("manda agora de manhãzinha amanhã", "manhãzinha")
    assert reads("manda agora às 15", "15") and reads("manda agora na sexta", "Sexta")
    assert reads("manda agora de manhã", "manh") and reads("agora, dia 3", "d", None, 7)
    assert not reads("bom dia, boa tarde")
    assert im.names_a_time_or_day("agora ½", fold=str.lower)


def test_a_held_call_is_scheduled_only_when_every_one_is():
    assert im.scheduled_only([POST, POST], facts=FACTS)
    assert not im.scheduled_only([POST, POST_NOW], facts=FACTS)
    assert not im.scheduled_only([call("earn", at="x")], facts=FACTS)
    assert not im.scheduled_only([call("earn", **{"": "9"})], facts=FACTS)
    assert not im.scheduled_only([], facts=FACTS) and not im.scheduled_only(None, facts=FACTS)
    assert not im.scheduled_only([call("post", at="")], facts=FACTS)


def test_the_names_are_the_arguments_that_are_not_text_nor_time():
    held = call("tell", person="Ola Brim", body="oi", at="x", context="y", copies=2)
    assert im.held_names([held, POST], facts=FACTS) == ["Ola Brim", "Sala Azul"]
    assert im.held_names(None, facts=FACTS) == []


def test_the_stored_rows_are_copied():
    rows = [copy.deepcopy(POST), {**copy.deepcopy(POST), "id": 7}]
    before = copy.deepcopy(rows)
    out, tools = im.reschedule_held_to_now(rows, "manda agora para a Sala Azul", **KW)
    assert tools == ["post"] and rows == before
    assert out == [{"tool": "post", "arguments": {"room": "Sala Azul", "body": POST["arguments"]["body"]}},
                   {"tool": "post", "id": 7,
                    "arguments": {"room": "Sala Azul", "body": POST["arguments"]["body"]}}]


@pytest.mark.parametrize("rows, text", [([POST], "manda"), ([POST, POST_NOW], "manda agora"),
                                        ([POST], "manda agora às 15"), ([], "manda agora"),
                                        ([SimpleNamespace(**POST)], "manda agora")],
                         ids=["no-now", "one-unscheduled", "a-time", "nothing", "not-a-row"])
def test_rows_that_keep_their_time(rows, text):
    assert im.reschedule_held_to_now(rows, text, **KW) == (rows, [])
    assert im.reschedule_held_to_now(None, text, **KW) == ([], [])


def test_this_turns_calls_lose_it_in_place_all_or_none():
    calls = [SimpleNamespace(**copy.deepcopy(POST)), SimpleNamespace(tool="tell", arguments={"at": "9"})]
    assert im.drop_held_when(calls, "manda agora", **KW) == ["post", "tell"]
    assert [c.arguments for c in calls] == [{"room": "Sala Azul", "body": POST["arguments"]["body"]}, {}]
    frozen = SimpleNamespace(tool="post", arguments=_Frozen(at="9"))
    both = [SimpleNamespace(**copy.deepcopy(POST)), frozen]
    assert im.drop_held_when(both, "manda agora", **KW) == []
    assert both[0].arguments == POST["arguments"]
    assert im.drop_held_when(None, "manda agora", **KW) == []
    calls = [SimpleNamespace(**copy.deepcopy(POST))]
    assert im.drop_held_when(calls, "manda", **KW) == [] and calls[0].arguments == POST["arguments"]


class _Frozen(__import__("collections").UserDict):
    """A mapping that is not a dict: nobody promised it can be changed."""


@pytest.mark.parametrize("text, held, expected", [
    ("manda agora", [POST], True), ("agora", [POST], True), ("manda agora", [POST_NOW], False),
    ("manda agora?", [POST], False), ("agende agora", [POST], False), ("manda agora às 15", [POST], False),
    ("manda", [POST], False), ("não manda agora", [POST], False), ("agora me fala o preço", [POST], False),
    ("manda agora para a Sala Azul", [POST], True),
    ("manda agora para a Sala Manhã", [call("post", room="Sala Manhã", at="9")], True),
    ("programa e manda agora", [POST], False),
    ("manda agora amanhã", [call("post", room="m", at="9")], False),
    ("manda agora amanhã", [call("post", room="ma", at="9")], True),
    ("manda agora na sala x", [call("post", room="x", at="9")], True)])
def test_what_the_decision_reads(text, held, expected):
    assert im.overrides_the_schedule(text, held, facts=FACTS, fold=fold) is expected


def test_the_decision_hears_what_the_facts_raise():
    with pytest.raises(RuntimeError):
        im.overrides_the_schedule("sim", [POST], facts=SimpleNamespace(schedule_when=boom), fold=fold)
    with pytest.raises(RuntimeError):
        im.overrides_the_schedule("sim", [POST], facts=FACTS, fold=boom)


def test_what_schedules():
    assert im.schedules_later("Programe para depois") and im.schedules_later("deixa marcado")
    assert not im.schedules_later("manda") and not im.schedules_later(None)
