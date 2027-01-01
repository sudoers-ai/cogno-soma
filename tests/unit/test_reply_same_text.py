""""The same message" goes out as it was sent before, to another place, and only while it is held."""

from __future__ import annotations

import itertools
import logging
from types import SimpleNamespace

import pytest

from cogno_soma.reply import same_text as st
from tests.unit._reply_fakes import broken
from tests.unit.test_reply_dictated import DRIFT, RULES, TEXT, call, long_text

SAID = "Manda a mesma mensagem no grupo Tarde"
SENT = [(TEXT, "g-1", "Manhã")]


def restore(calls, said=SAID, sources=SENT, confirmed=False, sender_label="", where=None, **more):
    return st.restore_in_calls(calls, said, sources, rules=RULES, confirmed=confirmed,
                               sender_label=sender_label,
                               destination_of=where or (lambda tool, a: a.get("group", "")), **more)


@pytest.mark.parametrize("said,points", [
    (SAID, True), ("o mesmo recado", True), ("aquele aviso", True), ("o texto anterior", True),
    ("o que eu mandei ontem", True), ("manda um recado", False), ("na mesma hora", False),
    (None, False),
], ids=str)
def test_a_request_that_points_at_an_earlier_message(said, points):
    assert st.references_prior_message(said) is points


def test_the_earlier_text_goes_out_byte_for_byte():
    calls = [call(DRIFT, group="Tarde"), call(TEXT.replace("logo ", "bem "), group="Noite")]
    assert restore(calls) == ["post_note", "post_note"]
    assert [c.arguments["message"] for c in calls] == [TEXT, TEXT]


@pytest.mark.parametrize("change", [
    {"confirmed": True}, {"confirmed": None}, {"confirmed": 0},
    {"said": "Manda no grupo Tarde"},                                      # points at nothing
    {"said": SAID + ", mas troca o dia"},                                  # asks for a change
    {"said": SAID + " «a queima é na quarta»"},                            # dictates its own
    {"said": SAID + ", ele chegará cedo"},                                 # the word is his
    {"sources": None}, {"sources": []}, {"sources": [("", "g", "x")]},
    {"sources": [(TEXT, "g-1", "Manhã"), (TEXT.replace("logo", "bem"), "g-2", "Noite")]},
    {"sources": [(TEXT.replace("quarta", "quinta"), "g-1", "Manhã")]},     # another value
    {"sources": [("outra coisa", "g-1", "Manhã")]},
    {"sources": [("A turma nova começa na quarta às 15h", "g-1", "Manhã")]},   # same values only
    {"sources": [(None, "g-3", "x"), (TEXT, "g-1", "Manhã")]},             # one cannot be read
    {"sources": [(TEXT, "tarde", "")]}, {"sources": [(TEXT, "g-1", "TARDE")]},     # same place
    {"sources": [(TEXT, "g-1", "Manhã"), (TEXT, "g-2", "Tarde")]},         # sent there as well
], ids=[str(n) for n in range(18)])
def test_anything_in_doubt_keeps_the_message(change):
    held = call(DRIFT, group="Tarde")
    assert restore([held], **change) == [] and held.arguments["message"] == DRIFT


def test_a_text_that_is_one_of_the_authors_already_is_not_changed_for_another_of_them():
    one, other = TEXT, TEXT.replace("Pessoal", "Turma")
    held = call(one, group="Tarde")
    assert restore([held], sources=[(one, "g-1", "Manhã"), (other, "g-2", "Noite")]) == []
    assert held.arguments["message"] == one
    drifted = call(DRIFT.replace("Pessoal", "Turma"), group="Tarde")      # the control: with that one alone, a drift comes back
    assert restore([drifted], sources=[(other, "g-2", "Noite")]) == ["post_note"]
    assert drifted.arguments["message"] == other


def test_a_change_of_person_is_another_text():
    held = call(TEXT.replace("a queima", "a queima Bia"), group="Tarde")
    assert restore([held], sender_label="Bia Lemos") == []
    assert restore([held]) == ["post_note"]


FOR = "o forno novo chega na quarta às 15h e a queima começa logo depois do almoço."


@pytest.mark.parametrize("sent,wrote,name,person", [
    ("Ana, " + FOR, "Bia, " + FOR, "Ana Prado", "Bia"),
    ("Ana, " + FOR, "Bia, " + FOR, "", "Bia"),                               # nobody said who it was
    ("Oi, Ana! " + FOR, "Oi, Bia! " + FOR, "", "Bia Lemos"),
    ("ana, " + FOR, "bia, " + FOR, "", "Bia"), ("Dona Ana, " + FOR, "Dona Bia, " + FOR, "", "Bia"),
    ("Bom dia, Ana Prado. " + FOR, "Bom dia, Bia Lemos. " + FOR, "", "Bia Lemos"),
    ("Pessoal, " + FOR + " Ana, venha.", "Pessoal, " + FOR + " Bia, venha.", "Ana", "Bia"),
    ("Pessoal, " + FOR + " A Ana, vem.", "Pessoal, " + FOR + " A Bia, vem.", "", "Bia"),
    ("Ana, " + FOR, FOR.replace("chega", "chegará"), "Ana", "Bia"),          # the model left it out
    ("Ana, " + FOR, "Ana, " + FOR.replace("chega", "chegará"), "Ana", "Bia"),
    ("Turma da Manhã, " + FOR, "Turma da Tarde, " + FOR, "Turma da Manhã", "Turma da Tarde"),
    ("Ana " + FOR, "Bia " + FOR, "", "Bia"),
], ids=[str(n) for n in range(12)])
def test_a_text_that_calls_somebody_else_is_not_reused(sent, wrote, name, person):
    held = call(wrote, tool="tell_person", person=person)
    assert restore([held], sources=[(sent, "p-1", name)], where=lambda t, a: a["person"]) == []
    assert held.arguments["message"] == wrote


@pytest.mark.parametrize("sent,wrote,name,person", [
    ("Pessoal, " + FOR, "Olá, " + FOR, "Ana", "Bia"), ("Ana, " + FOR, "Ana, " + DRIFT[9:], "", "Ana Lemos"),
    ("Oi, Bia! " + FOR, "Oi, Bia! " + DRIFT[9:], "Turma", "Bia"),
    ("Ceramistas, " + FOR, "Ceramistas, " + DRIFT[9:], "Manhã", "Tarde"),    # both call the same ones
    ("Hoje abre o Forno Azul, " + FOR, "Hoje abre o forno azul, " + FOR, "Manhã", "Tarde"),
    ("Está seco. Tragam, " + FOR, "Está seco. Traga, " + FOR, "Manhã", "Tarde"),
    ("O curso abre e " + FOR, "Um curso abre e " + FOR, "Manhã", "Tarde"),
    ("Ana, " + FOR, "Olá, " + FOR, "", "Ana Lemos"),                         # it calls who it goes to
], ids=[str(n) for n in range(8)])
def test_a_text_for_anybody_is_reused(sent, wrote, name, person):
    held = call(wrote, tool="tell_person", person=person)
    assert restore([held], sources=[(sent, "p-1", name)], where=lambda t, a: a["person"]) == [
        "tell_person"]
    assert held.arguments["message"] == sent


class TestTheNameOfSomebodyElseDoesNotGoOut:
    """The earlier text calls its first reader, wherever it does, and in capitals or not."""

    PLACES = ["{n}, %s", "*{n}*, %s", "_{n}_, %s", "Aviso: {n}, %s", "Lembrete: {n}, %s", "Recado da oficina. {n}, %s", "Oi, tudo bem? {n}, %s",
              "Reminder: {n}, %s", "Hola. {n}, %s", "%s {n}, não esqueça.", "%s {n}", "%s\n{n}", "%s Obrigado, {n}!", "%s Abraço, {n}.", "%s Thanks, {n}!",
              "Falei com {n} e %s", "%s (é para {n})."]

    @pytest.mark.parametrize("place", PLACES)
    @pytest.mark.parametrize("fold_case", [str, str.lower], ids=["Ana", "ana"])
    def test_wherever_it_is(self, place, fold_case):
        for first, second in itertools.permutations(["Ana", "Caio", "Vera Prado"], 2):
            sent, wrote = ((place % FOR).format(n=fold_case(who)) for who in (first, second))
            for going in (second, "+00 0000"):                      # a name, or a number that says nothing
                held = call(wrote, tool="tell_person", person=going)
                assert restore([held], sources=[(sent, "p-1", "")], where=lambda t, a: a["person"]) == [], (sent, going)
                assert held.arguments["message"] == wrote

    @pytest.mark.parametrize("sent,wrote,going,restored", [
        ("Recado da oficina. Ana, %s", "Recado da oficina. Gente, %s", "Bia", False),     # the held text calls everybody
        ("%s Ana", "%s", "Bia", False), ("%s Ana.", "%s Equipe.", "Bia", False), ("%s *Ana*", "%s Equipe", "Bia", False),
        ("%s Tragam argila.", "%s Levem argila.", "Bia", True), ("Está seco. Tragam, %s", "Está seco. Traga, %s", "Bia", True),
        ("%s Tragam argila.", "%s Traga argila.", "+00 0000", True), ("%s Tragam bem cedo.", "%s Tragam cedo.", "+00 0000", True),
        ("%s Tragam argila.", "%s Levem argila.", "+00 0000", False), ("%s Falem com Ana hoje.", "%s Falem hoje.", "Bia", False),
    ], ids=[str(n) for n in range(10)])
    def test_a_name_the_held_text_left_out_or_a_word_changed(self, sent, wrote, going, restored):
        held = call(wrote % DRIFT[9:], tool="tell_person", person=going)
        assert bool(restore([held], sources=[(sent % FOR, "p-1", "")], where=lambda t, a: a["person"])) is restored

    @pytest.mark.parametrize("text", ["%s Obrigado!", "%s Abraços", "Aviso: %s", "%s Thanks!", "%s Tragam argila.", "%s\nGracias."])
    def test_a_courtesy_is_no_name(self, text):
        for wrote in ((text % DRIFT[9:]), (text % DRIFT[9:]).replace("logo", "bem")):
            assert restore([call(wrote, group="Tarde")], sources=[(text % FOR, "g-1", "Manhã")]) == ["post_note"]


def test_all_the_calls_or_none():
    calls = [call(DRIFT, group="Tarde"), call("outra coisa", group="Noite")]
    assert restore(calls) == [] and calls[0].arguments["message"] == DRIFT


@pytest.mark.parametrize("held,sent,restored", [
    (2000, 1999, True), (1999, 2000, True), (2000, 2001, False), (2001, 2000, False),
])
def test_a_text_too_long_is_not_compared(held, sent, restored):
    texts = {min(held, sent): long_text(min(held, sent)),
             max(held, sent): long_text(min(held, sent)).replace("pbbb", "pbbb azul")}
    message = call(texts[held], group="Tarde")
    assert bool(restore([message], sources=[(texts[sent], "g-1", "Manhã")])) is restored


def test_a_call_with_no_text_for_a_third_party_does_not_count():
    calls = [call(DRIFT, tool="remind"), call(5), SimpleNamespace(tool="post_note", arguments=None),
             call(long_text(2001)), call(DRIFT, group="Tarde")]
    assert restore(calls) == ["post_note"] and calls[0].arguments["message"] == DRIFT


@pytest.mark.parametrize("group", ["", "  ", None], ids=repr)
def test_a_destination_nobody_named_may_be_the_same_one(group):
    held = call(DRIFT, group=group)
    assert restore([held]) == []
    assert restore([held], unknown_is_elsewhere="yes") == []
    nameless = [(TEXT, "g-1", "")]
    assert restore([held], sources=nameless) == []
    assert restore([held], sources=nameless, unknown_is_elsewhere=True) == ["post_note"]
    held = call(DRIFT, group=group)
    assert restore([held], unknown_is_elsewhere=True) == ["post_note"]


@pytest.mark.parametrize("chosen,options,restored", [
    (None, (), ["post_note"]), ("g-1", (), []), (None, ("g-1",), []),
], ids=["nothing close", "one", "a doubt"])
def test_a_name_that_comes_close_may_be_the_same_place(chosen, options, restored):
    asked = []

    def search(query, known, *, said=""):
        asked.append((query, known, said))
        return SimpleNamespace(outcome="x", chosen=chosen, options=options)
    held = call(DRIFT, group="Manhãs")
    assert restore([held], search_name=search) == restored
    assert asked == [("Manhãs", [("g-1", "Manhã")], SAID)]
    assert restore([call(DRIFT, group="MANHÃ")], search_name=search) == [] and len(asked) == 1
    assert restore([call(DRIFT, group="Manhãs")]) == ["post_note"]            # no search: equal only
    assert restore([call(DRIFT, group="Manhãs")], search_name=broken) == []


def test_a_failure_leaves_the_messages(caplog):
    caplog.set_level(logging.DEBUG)
    held = call(DRIFT, group="Tarde")
    assert restore([held], where=broken) == [] and held.arguments["message"] == DRIFT
    assert [r.getMessage() for r in caplog.records] == ["same_text_restore_failed error=RuntimeError"]
