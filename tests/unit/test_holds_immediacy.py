"""``cogno_soma.holds.immediacy``: "now" takes the schedule off, and in doubt it does nothing."""

from __future__ import annotations

import copy
import itertools
from types import SimpleNamespace

import pytest

from cogno_soma.holds import decision as d
from cogno_soma.holds import immediacy as im
from tests.unit._holds_kit import FACTS, POST, POST_NOW, RULES, call, fold, state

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
                                  "sim ok beleza isso mesmo agora", "claro, agora", "manda já", "confirmo, agora",
                                  "agora, para a Sala Azul", "é pra agora", "pode ser agora, obrigada", "avisa já a turma toda"])
def test_an_order_for_now(text):
    assert im.asks_immediate(text.split(":")[0], names=["Sala Azul"], fold=fold, **SAID)
    assert im.asks_now(text) is ("já" not in text)


@pytest.mark.parametrize("text", [
    "manda", "agora não", "não agora", "por agora ok", "agora sim", "até agora", "a partir de agora manda",
    "agora que vi, manda", "agora há pouco mandei", "manda agora?", "manda agora？", "agende agora",
    "manda agora e mais tarde", "manda agora e depois", "manda agora às 15", "manda agora e amanhã",
    "manda agora de novo", "manda agora também", "manda agora de manhã", "manda agora às duas",
    "manda agora na sexta", "se der manda agora", "quando chegar manda agora", "ainda manda agora",
    "deixa, manda agora", "espera, manda agora", "agora me fala o preço de tudo que tem",
    "diz que é agora", "manda: agora", "programa e manda agora", "manda agora ½", "", None, 5, "já pode mandar",
    "jamais manda agora", "manda agora, desisto", "manda agora 🛑", "manda agora 🤔", "~manda agora~",
    "manda já já", "já mandou", "para agora", "agora, para o preço", "agora vi o preço"])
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
    assert not reads("manda para a Turma de Sexta", "Turma", "Turma de Sexta")
    assert reads("manda agora de manhãzinha amanhã", "manhãzinha")
    assert reads("manda agora às 15", "15") and reads("manda agora na sexta", "Sexta")
    assert reads("manda agora de manhã", "manh") and reads("agora, dia 3", "d", None, 7)
    assert not reads("bom dia, boa tarde")
    assert im.names_a_time_or_day("agora ½", fold=str.lower) and reads("agora 五")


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


def test_the_stored_row_is_copied():
    rows = [POST_NOW, {**copy.deepcopy(POST), "id": 7}]
    before = copy.deepcopy(rows)
    out, tools = im.reschedule_held_to_now(rows, "manda agora para a Sala Azul", **KW)
    assert tools == ["post"] and rows == before
    assert out == [POST_NOW, {"tool": "post", "id": 7,
                              "arguments": {"room": "Sala Azul", "body": POST["arguments"]["body"]}}]


def test_the_words_for_what_is_held_are_the_hosts():
    def moved(text, **kw):
        return bool(im.reschedule_held_to_now([POST], text, **KW, **kw)[1])
    nouns = ["mensagem"]
    assert moved("manda agora a mensagem", nouns=nouns) and not moved("manda agora a mensagem")
    assert moved("claro, a mensagem agora", nouns=nouns)
    for text in ("para a mensagem agora", "sim, para agora", "agora, pra mensagem"):
        assert not moved(text, nouns=nouns), text
    assert moved("manda agora, por favor", nouns=nouns) and not moved("manda agora por mensagem", nouns=nouns)
    assert moved("manda agora para a Sala Azul", nouns=nouns) and not moved("manda agora o preço", nouns=nouns)


@pytest.mark.parametrize("rows, text", [([POST], "manda"), ([POST, POST], "manda agora"),
                                        ([POST], "manda agora às 15"), ([], "manda agora"),
                                        ([SimpleNamespace(**POST)], "manda agora")],
                         ids=["no-now", "two-scheduled", "a-time", "nothing", "not-a-row"])
def test_rows_that_keep_their_time(rows, text):
    assert im.reschedule_held_to_now(rows, text, **KW) == (rows, [])
    assert im.reschedule_held_to_now(None, text, **KW) == ([], [])


def test_one_of_this_turns_calls_loses_it_in_place():
    def drop(calls, text="manda agora"):
        rows = [SimpleNamespace(**copy.deepcopy(c)) for c in calls]
        return im.drop_held_when(rows, text, **KW), [c.arguments for c in rows]
    without = {k: v for k, v in POST["arguments"].items() if k != "at"}
    tell = call("tell", person="Ola Brim", at="9")
    assert drop([POST]) == (["post"], [without])
    assert drop([POST_NOW, POST]) == (["post"], [POST_NOW["arguments"], without])
    assert drop([POST, tell]) == ([], [POST["arguments"], tell["arguments"]])
    assert drop([POST, tell], "avisa agora a Ola Brim que mudou a sala") == (
        ["tell"], [POST["arguments"], {"person": "Ola Brim"}])
    assert drop([POST], "manda") == ([], [POST["arguments"]])
    assert drop([POST], "manda agora o aviso para a turma toda") == (["post"], [without])
    frozen = SimpleNamespace(tool="post", arguments=_Frozen(at="9"))
    assert im.drop_held_when([frozen], "manda agora", **KW) == [] and frozen.arguments["at"] == "9"
    assert im.drop_held_when(None, "manda agora", **KW) == []


class _Frozen(__import__("collections").UserDict):
    """A mapping that is not a dict: nobody promised it can be changed."""


@pytest.mark.parametrize("text, held, expected", [
    ("manda agora", [POST], True), ("claro, agora", [POST], True), ("manda agora", [POST_NOW], False),
    ("manda agora", [POST_NOW, POST], True), ("manda agora", [], False), ("sim, já", [POST], True),
    ("ok, imediatamente", [POST], True), ("pode, neste momento", [POST], True), ("ok por agora", [POST], True),
    ("agora sim", [POST], False), ("sim, agora sim", [POST], False), ("agora sim, agora", [POST], True),
    ("manda", [POST], False), ("sim, já", [POST_NOW], False),
    ("manda para a Sala Agora", [call("post", room="Sala Agora", at="9")], True)])
def test_what_the_decision_reads(text, held, expected):
    assert im.overrides_the_schedule(text, held, facts=FACTS, fold=fold) is expected
    if held:
        released = d.decide_hold(state(*held), text, rules=RULES, fresh=True, proactive=False,
                                 asks_persona=False, other_target=False, reproposed=True, unread=False) == d.HOLD_RELEASE
        assert not (released and expected)


# ── every held set, every sentence ────────────────────────────────────────────────────────────

AZUL = call("post", room="Sala Azul", body="mudou de lugar", at="2031-03-04 14:00")
VERDE = call("post", room="Sala Verde", body="mudou de lugar", at="2031-03-05 14:00")
VERDE_NOW = call("post", room="Sala Verde", body="mudou de lugar")
OLA = call("tell", person="Ola Brim", body="oi", at="2031-03-04 14:00")
EARN = call("earn", amount=7, source="feira")
#: Says "now", and what it names: nothing, whole names, or a part of one.
ORDERS = {
    None: ["agora", "claro, agora", "sim, agora mesmo", "manda agora", "ok, manda já", "isso, imediatamente",
           "bom dia, manda agora", "confirmo, pode mandar agora", "pode mandar neste momento, por favor"],
    "Sala Azul": ["manda agora para a Sala Azul", "agora, para a Sala Azul", "claro, a Sala Azul agora",
                  "manda agora a da Azul"],
    "Sala Verde": ["manda agora para a sala verde", "sim, a Sala Verde agora", "agora a Verde"],
    "Ola Brim": ["avisa agora a Ola Brim", "sim, agora para a Ola"],
    "Sala Roxa": ["manda agora para a Sala Roxa", "agora, para a Sala Roxa"]}
#: Says something else.
OTHERS = ["sim", "ok", "agora não", "agora sim", "não manda agora", "jamais", "sim, já", "agora me fala o preço",
          "manda agora o preço", "manda agora e de novo amanhã", "manda agora às 15", "manda agora?", "para agora",
          "se der manda agora", "já mandou", "ok por agora", "manda agora: a sala mudou", "manda agora que mudou",
          "agende agora", "deixa, manda agora", "manda agora mais tarde", ""]


def test_the_stored_time_is_now_when_the_message_says_so_about_one_scheduled_call():
    pool = [AZUL, VERDE, VERDE_NOW, OLA, EARN]
    changed = asked = kept = 0
    for held in (h for k in (1, 2, 3) for h in itertools.permutations(pool, k)):
        held = list(held)
        names = [im.held_names([c], facts=FACTS)[0] for c in held]
        due = [i for i, c in enumerate(held) if "at" in c["arguments"]]
        for name, text in [(n, t) for n, ts in ORDERS.items() for t in ts] + [("", t) for t in OTHERS]:
            if name is None:
                meant = due
            else:
                meant = [i for i in due if names[i] == name]
            out, tools = im.reschedule_held_to_now(held, text, **KW)
            which = im.asks_which_now(held, text, **KW)
            if len(meant) == 1:
                at = meant[0]
                assert tools == [held[at]["tool"]] and not which, (text, names)
                assert "at" not in out[at]["arguments"]
                assert out[at]["arguments"] == {k: v for k, v in held[at]["arguments"].items() if k != "at"}
                assert out[:at] + out[at + 1:] == held[:at] + held[at + 1:]
                changed += 1
            else:
                assert (out, tools) == (held, []) and which is (len(meant) > 1), (text, names)
                asked += which
                kept += not which
            verdict = d.decide_hold(state(*held), text, rules=RULES, fresh=True, proactive=False,
                                    asks_persona=False, other_target=False, reproposed=True, unread=False)
            if due and name != "":      # the old time never goes out over a "now"
                assert verdict == d.HOLD_CARRY, (text, names)
            if due and verdict == d.HOLD_RELEASE:
                assert text in ("sim", "ok", "agora sim"), (text, names)
    assert (changed, asked, kept) == (702, 432, 2436)


def test_a_part_of_a_name_that_two_calls_have_asks():
    def reads(text, *held):
        return im.reschedule_held_to_now(held, text, **KW)[1], im.asks_which_now(held, text, **KW)
    assert reads("manda agora para a Sala", AZUL, VERDE_NOW) == ([], True)
    assert reads("manda agora para a Sala e a Verde", AZUL, VERDE) == ([], True)
    assert reads("manda agora para a Azul Verde", AZUL, VERDE) == ([], True)
    longer = call("post", room="Sala Azul Norte", at="9")
    assert reads("manda agora para a Sala Azul Norte", AZUL, longer) == (["post"], False)
    assert im.reschedule_held_to_now([AZUL, longer], "manda agora para a Sala Azul Norte", **KW)[0] == [
        AZUL, call("post", room="Sala Azul Norte")]
    assert im.reschedule_held_to_now([longer, AZUL], "manda agora para a Sala Azul", **KW)[0] == [
        longer, call("post", room="Sala Azul", body="mudou de lugar")]
    assert reads("manda agora para a Azul Sala", AZUL, VERDE) == (["post"], False)
    assert reads("manda agora para a Sala Azul", AZUL, copy.deepcopy(AZUL)) == ([], True)
    assert reads("manda agora para a Sala", VERDE_NOW, call("post", room="Sala Azul")) == ([], False)


@pytest.mark.parametrize("held, text, moved", [
    (call("post", room="Sexta", at="9"), "manda agora para a Sexta", False),
    (call("post", room="Sexta", at="9"), "manda agora", True),
    (call("post", room="Turma de Sexta", at="9"), "manda agora para a Turma de Sexta", True),
    (call("post", room="Turma de Sexta", at="9"), "manda agora na Sexta", False),
    (call("post", room="Grupo Sem Pressa", at="9"), "manda agora para o Grupo Sem Pressa", True),
    (call("post", room="Sem", at="9"), "manda agora sem", False),
    (call("post", room="Agora", at="9"), "manda para o Agora", False),
    (call("post", room="Sala 12", at="9"), "manda agora para a Sala  12", True)], ids=repr)
def test_a_name_with_a_word_that_is_a_veto(held, text, moved):
    assert bool(im.reschedule_held_to_now([held], text, **KW)[1]) is moved


def test_a_fold_that_keeps_the_accents_does_not_hide_a_refusal():
    for text in ("não manda agora", "manda agora até amanhã", "manda agora também", "agora não"):
        assert not im.asks_immediate(text, fold=str.lower, **SAID), text
        assert im.names_a_time_or_day("manda amanhã", fold=str.lower)
    assert im.asks_immediate("manda agora", fold=str.lower, **SAID)


def test_the_decision_hears_what_the_facts_raise():
    with pytest.raises(RuntimeError):
        im.overrides_the_schedule("sim", [POST], facts=SimpleNamespace(schedule_when=boom), fold=fold)
    with pytest.raises(RuntimeError):
        im.overrides_the_schedule("sim", [POST], facts=FACTS, fold=boom)


def test_what_schedules():
    assert im.schedules_later("Programe para depois") and im.schedules_later("deixa marcado")
    assert not im.schedules_later("manda") and not im.schedules_later(None)


# ── "now", about more than one ────────────────────────────────────────────────────────────────

ANA = call("tell", person="Ana Reis", body="oi", at="2031-03-04 14:00")
BIA = call("tell", person="Bia Lorn", body="oi", at="2031-03-05 09:00")
NUMERALS = {2: ["dois", "duas"], 3: ["três", "tres"], 4: ["quatro"], 5: ["cinco"]}
BOTH = ["manda agora os dois", "sim, agora as duas", "manda já ambos", "ok, ambas agora", "manda agora both",
        "agora, both of them", "manda agora los dos", "sim, las dos agora", "manda agora all two"]
ALL = ["manda agora todos", "sim, todas agora", "manda agora tudo", "avisa agora todo mundo", "manda agora para todos",
       "manda agora todas as mensagens", "manda agora todos los avisos", "manda agora all of them", "agora, all"]


def due_at(out):
    return [i for i, row in enumerate(out) if "at" in row["arguments"]]


def moved(text, *held):
    """The places that lost their time, or "ask"."""
    out, tools = im.reschedule_held_to_now(held, text, nouns=("mensagem", "aviso"), **KW)
    gone = [i for i in due_at(held) if i not in due_at(out)]
    assert tools == [held[i]["tool"] for i in gone]
    return "ask" if im.asks_which_now(held, text, nouns=("mensagem", "aviso"), **KW) else gone


@pytest.mark.parametrize("text", BOTH + ALL)
def test_both_and_all_change_every_one(text):
    assert moved(text, ANA, BIA) == moved(text, AZUL, VERDE) == moved(text, ANA, ANA) == [0, 1]
    assert moved(text, AZUL, EARN) == [0]
    assert moved(text, ANA, EARN, BIA) == [0, 2]
    assert moved(text, ANA, BIA, OLA) == ([0, 1, 2] if text in ALL else "ask")
    assert d.decide_hold(state(ANA, BIA), text, rules=RULES, fresh=True, proactive=False, asks_persona=False,
                         other_target=False, reproposed=True, unread=False) == d.HOLD_CARRY


@pytest.mark.parametrize("said", list(NUMERALS))
def test_a_count_has_to_fit(said):
    pool = [ANA, BIA, OLA, AZUL, VERDE]
    for word, held in itertools.product(NUMERALS[said], range(2, 6)):
        for text in (f"manda agora os {word}", f"manda agora as {word} mensagens", f"sim, todos os {word} agora"):
            assert moved(text, *pool[:held]) == (list(range(held)) if held == said else "ask"), text


@pytest.mark.parametrize("text, expected", [
    ("avisa agora Ana e Bia", [0, 1]), ("avisa agora a Ana Reis e a Bia Lorn", [0, 1]), ("manda agora para Bia, Ana", [0, 1]),
    ("avisa agora Ana y Bia", [0, 1]), ("avisa agora Ana and Bia", [0, 1]), ("manda agora, Ana & Bia", [0, 1]),
    ("avisa agora Ana, Bia e Ola", [0, 1, 2]), ("avisa agora a Ola e a Ana Reis", [0, 2]), ("avisa agora a Bia", [1]),
    ("avisa agora Ana e Bia, as duas", [0, 1]), ("avisa agora as duas, Ana e Ola", [0, 2]),
    ("avisa agora Ana e Bia, os três", "ask"), ("manda agora para a Ana os dois", "ask"), ("avisa agora Ana e todos", "ask"),
    ("avisa agora a Ana Lorn", "ask"), ("avisa agora Ana e Caio", []), ("avisa agora Ana e Bia?", []),
    ("avisa agora Ana e Bia amanhã", []), ("avisa agora Ana e Bia por mensagem", []), ("manda agora por email", []), ("avisa agora às duas", []),
    ("manda agora às três", []), ("manda agora as duas e meia", []), ("manda agora com a Ana", [])])
def test_a_list_of_names_changes_each_one(text, expected):
    assert moved(text, ANA, BIA, OLA) == expected


def test_the_calls_of_one_person():
    again = call("tell", person="Ana Reis", body="outra", at="2031-03-06 10:00")
    assert moved("avisa agora a Ana", ANA, again, BIA) == moved("avisa agora Ana e Bia", ANA, again, BIA) == "ask"
    assert moved("manda agora para a Ana as duas", ANA, again, BIA) == [0, 1]
    assert moved("manda agora todas para a Ana", ANA, again, BIA) == [0, 1]
    assert moved("manda agora para todos", ANA, call("tell", person="Todos os Pais", at="9")) == "ask"
    river = call("post", room="Os Dois Rios", at="9")
    assert moved("manda agora os dois", ANA, river) == "ask" and moved("manda agora para Os Dois Rios", ANA, river) == [1]
    rows = [ANA, SimpleNamespace(**BIA)]
    assert im.reschedule_held_to_now(rows, "manda agora os dois", **KW) == (rows, [])


@pytest.mark.parametrize("text, left", [
    ("avisa agora Ana e Bia que mudou a sala", []), ("manda agora o convite para Ana e Bia", []),
    ("avisa agora Ana e Bia sobre a sala nova", []), ("avisa agora para Ana e Bia o convite", []),
    ("manda agora os dois convites", []), ("manda agora para todos: a Ana faltou", []), ("avisa agora a Ana", [1]),
    ("manda agora as duas e meia o convite", [0, 1]), ("avisa agora as duas horas", [0, 1]),
    ("avisa agora a Ana Reis, a Bia Lorn faltou", [0, 1]), ("avisa agora a Ana e a Bia faltou ontem", [0, 1]),
    ("avisa agora a Ana que os dois faltaram", [1]), ("manda agora para a Ana os dois convites", [1])])
def test_the_request_that_made_the_calls(text, left):
    calls = [SimpleNamespace(**copy.deepcopy(c)) for c in (ANA, BIA)]
    im.drop_held_when(calls, text, **KW)
    assert [i for i, c in enumerate(calls) if "at" in c.arguments] == left
