"""Which sentences need another one: a sentence that refers back shares the fate of what it refers to."""

from __future__ import annotations

import itertools
import time

import pytest

from cogno_soma.reply._references import _exclaims, denies, leans, narrows, refers_back, with_what_goes
from tests.unit._reply_fakes import read, turn
from tests.unit.test_reply_withheld import NOTHING, READS, run

# (language, what is named, with a value, what refers back to it)
PAIRS = [
    ("pt", "5/10 é feriado.", ["Nesse dia não abrimos.", "Não abrimos nesse dia.", "Naquela data o forno descansa.", "Até lá a sala fica aberta.",
                               "No dia seguinte abrimos cedo.", "Depois disso o forno esfria.", "O forno também descansa então, nesse mesmo dia."]),
    ("en", "5/10 is a holiday.", ["That day we do not open.", "We do not open that day.", "The kiln rests on that date.", "Until then the room is open.",
                                  "The day after we open early.", "Then we open again.", "We clean the kiln on the same day."]),
    ("pt", "O kit custa 5/10.", ["O valor inclui argila.", "O preço cai na segunda compra.", "Depois volta ao normal.", "Chegue um pouco antes.", "Ainda tem na outra."]),
    ("en", "The kit is 5/10.", ["The price includes clay.", "The fee covers the kiln.", "Afterwards it goes up."]),
    ("es", "El kit cuesta 5/10.", ["El precio incluye arcilla.", "Después vuelve a subir."]),
    ("es", "El 5/10 es feriado.", ["Ese día no abrimos.", "No abrimos ese día.", "En esa fecha descansa el horno.", "Al día siguiente abrimos temprano.",
                                   "El horno descansa ese mismo día."]),
    ("pt", "A turma fica na sala 5/10.", ["Nela não há pia.", "Lá não há pia.", "O grupo se encontra lá.", "Não há pia ali.", "O grupo vai para ela cedo.",
                                          "Quando ela abrir, avisamos.", "O quadro dela é novo."]),
    ("en", "The class is in room 5/10.", ["There you can park.", "The group meets there.", "Bring clay there, please.", "If it is full we call you.",
                                          "The board of that room is new."]),
    ("es", "La clase es en la sala 5/10.", ["Allí no hay pileta.", "El grupo se reúne allí.", "En ella no hay pileta.", "Ahí se puede entrar."]),
]
ROWS = [(lang, named, back) for lang, named, backs in PAIRS for back in backs]
IDS = [f"{lang}-{back}" for lang, _, back in ROWS]


class TestASentenceThatRefersBackSharesTheFateOfWhatItRefersTo:
    @pytest.mark.parametrize("lang,named,back", ROWS, ids=IDS)
    def test_it_goes_with_it(self, lang, named, back):
        for between in ("", "Que bom! "):
            ctx = turn(read("x"), reply=f"Oi! O forno é novo. {named} {between}{back} Traga argila.", critique="5/10 is wrong")
            assert run(ctx)[1:] == (f"Oi! O forno é novo. {between}Traga argila.\n\n{READS}",
                                    {"outcome": "rejected_claim_withheld", "withheld": 1})

    @pytest.mark.parametrize("lang,named,back", ROWS, ids=IDS)
    def test_it_stays_with_it(self, lang, named, back):
        reply = f"Oi! {named} {back} Traga argila."
        assert run(turn(read("5/10"), reply=reply, critique="5/10 is wrong")) == (False, reply, NOTHING)
        ctx = turn(read("5/10"), reply=f"Oi! It is $ 95 today. {named} {back}", critique="$ 95 is wrong")
        assert run(ctx)[1] == f"Oi! {named} {back}\n\n{READS}"

    @pytest.mark.parametrize("named,back", [
        ("Abrimos na sexta 5/10.", "Nesse dia não há aula às 14h."), ("We open on 5/10.", "There is no class at 14h that day."),
        ("Abrimos el 5/10.", "Ese día no hay clase a las 14h."), ("A turma abre em 5/10.", "Nesse dia, só às 14h."),
        ("A turma abre em 5/10.", "Foi cancelada às 14h."), ("The class opens on 5/10.", "It isn't on at 14h.")])
    def test_what_it_takes_back_goes_with_it(self, named, back):
        for between in ("", "Que bom! "):
            ctx = turn(read("5/10"), reply=f"Oi! O forno é novo. {named} {between}{back} Traga argila.", critique="14h is wrong")
            assert run(ctx)[1] == f"Oi! O forno é novo. {between}Traga argila.\n\n{READS}"

    @pytest.mark.parametrize("named,back", [
        ("Abrimos em 5/10.", "Nesse dia a aula é às 14h."), ("We open on 5/10.", "That day the class is at 14h."),
        ("Abrimos el 5/10.", "Ese día la clase es a las 14h."), ("O forno abre em 5/10.", "Nesse dia abrimos no forno às 14h."),
        ("Oi, Bia!", "Ela não abre às 14h.")])
    def test_what_it_only_adds_to_stays(self, named, back):
        ctx = turn(read("5/10"), reply=f"{named} {back} Traga argila.", critique="14h is wrong")
        assert run(ctx)[1] == f"{named} Traga argila.\n\n{READS}"

    def test_it_is_the_last_sentence_that_names_a_thing_of_that_kind(self):
        def left(reply, critique="$ 95 and 5/10 and 14h are wrong"):
            return run(turn(read("6/10"), reply=reply, critique=critique))[1].partition(f"\n\n{READS}")[0]
        assert left("O kit custa $ 95. Abrimos em 6/10. Nesse dia tem café.") == "Abrimos em 6/10. Nesse dia tem café."
        assert left("Abrimos em 5/10. Traga argila seca. Nesse dia tem café.") == "Traga argila seca."
        assert left("Abrimos em 6/10. O kit custa $ 95. Nesse dia tem café.") == "Abrimos em 6/10. Nesse dia tem café."
        assert left("Abrimos em 6/10. O kit custa $ 95. Esse valor inclui café.") == "Abrimos em 6/10."
        assert left("Começa às 14h. O forno é novo. Nesse horário tem café.") == "O forno é novo."
        assert left("Fica na sala 5/10. O forno é novo. O café é servido lá.") == "O forno é novo."
        assert left("Use www.example.com/a. O forno é novo. Esse link abre hoje.", "example.com?") == "O forno é novo."
        assert left("O kit custa $ 95. Nesse dia tem café.") == READS          # nobody named a day

    def test_there_is_no_place_in_there_is(self):
        ctx = turn(read("x"), critique="$ 95?", reply="The kit costs $ 95. There is a kiln. There are two rooms. Is there a class? Bring clay.")
        assert run(ctx)[1] == f"There is a kiln. There are two rooms. Is there a class? Bring clay.\n\n{READS}"


class TestAYesWithNothingElseToSayGoesWithWhatItAgreedTo:
    YES = ["Sim!", "Sim.", "Claro!", "Com certeza!", "Isso mesmo!", "Exatamente, Bia!", "Não!", "Yes!", "Of course!", "Sure.", "That's right!", "Temos sim!", "Nope.", "Aham!", "Tá certo!", "Sim, é esse o valor!", "De jeito nenhum!", "Not at all!",
           "¡Sí!", "Claro que sí.", "¡Por supuesto!", "Correcto."]
    NO = ["Não!", "Nope.", "De jeito nenhum!", "Not at all!", "No!", "Não, Bia!"]
    SAID = ["Custa $ 95.", "A aula é às 14h.", "It costs $ 95.", "The class is at 14h.", "Cuesta $ 95.", "La clase es a las 14h."]

    @pytest.mark.parametrize("yes", YES)
    def test_it_does_not_stay_to_agree_with_something_else(self, yes):
        kiln = [] if yes in self.NO else ["O forno é novo. "]
        for said, before, after in itertools.product(self.SAID, ("", "Oi, Bia! ", "Olá, Bia. ", *kiln), ("", "Traga argila.")):
            for between in ("", "Que bom! "):
                ctx = turn(read("x"), reply=f"{before}{yes} {between}{said} {after}", critique="$ 95 and 14h are wrong")
                assert run(ctx)[1] == (f"{before}{between}{after}".strip() + f"\n\n{READS}").strip(), (said, before, after)

    @pytest.mark.parametrize("no", NO)
    def test_a_no_takes_what_it_refused_with_it(self, no):
        for said in ("Abrimos na sexta-feira.", "Abrimos na sexta!", "O forno é novo.", "We open on Friday.", "Tem vaga."):
            for hello, between in itertools.product(("Oi, Bia!", "Olá, Bia.", "Bom dia, Bia."), ("", "Que bom! ")):
                ctx = turn(read("sexta, Friday"), reply=f"{hello} {said} {between}{no} O pacote custa $ 95. Traga argila.", critique="$ 95?")
                assert run(ctx)[1] == f"{hello} {between}Traga argila.\n\n{READS}", (said, hello)

    @pytest.mark.parametrize("yes", YES)
    def test_it_stays_with_what_it_agrees_to(self, yes):
        for reply in (f"{yes} A aula é na sexta. Custa $ 95.", f"Tem aula na sexta? {yes} Custa $ 95."):
            assert run(turn(read("sexta"), reply=reply, critique="$ 95 is wrong"))[1] == f"{reply.removesuffix(' Custa $ 95.')}\n\n{READS}"

    def test_one_that_says_something_is_a_sentence_like_any_other(self):
        for reply in ("Não abrimos. Custa $ 95.", "Isso inclui argila. Custa $ 95.", "Sim, na sexta! Custa $ 95.", "Sim, temos aula de argila aqui. Custa $ 95.", "Yes, at nine! It is $ 95."):
            assert run(turn(read("sexta 9:00"), reply=reply, critique="$ 95 is wrong"))[1] == (
                f"{reply.partition(' Custa')[0].partition(' It is')[0]}\n\n{READS}")


class TestADenialWithNoDayOfItsOwnGoesWithTheDayItWasAbout:
    NO = ["Não abrimos.", "Não haverá aula.", "Não há vagas.", "Sem aula.", "Não vai ter aula.", "Não teremos nenhuma turma.", "Estamos fechados.", "Fechamos.", "Não atendemos.",
          "O ateliê não funciona.", "Turma lotada.", "Não haverá.", "We are closed.", "We do not open.", "We don't open.", "There is no class.", "There will be no class.", "No seats left.",
          "There won't be a class.", "The studio is closed.", "The class is full.", "Sold out.", "No abrimos.", "No hay clase.", "No habrá clases.", "Sin cupos.", "Estamos cerrados.", "Está lleno."]
    DAYS = [("Aula 3/10 na sala grande.", "5/10 é feriado."), ("Aula na sexta.", "5/10 é feriado."), ("Class on 3/10 in the studio.", "5/10 is a holiday."),
            ("Clase el 3/10 en la sala grande.", "El 5/10 es feriado.")]

    @pytest.mark.parametrize("no", NO)
    def test_it_does_not_stay_to_deny_another_one(self, no):
        for (other, day), kit in itertools.product(self.DAYS, ("", "Que bom! ", "O kit é novo. ")):
            for told in (f"{day} {kit}{no}", f"{no} {day} {kit}".strip()):
                ctx = turn(read("3/10, sexta"), reply=f"Oi! {other} {told} Traga argila.", critique="5/10 is wrong")
                # Between the denial and the day it may also be about the sentence that goes before it.
                assert no not in run(ctx)[1] and run(ctx)[1].startswith(f"Oi! {other} "), told

    @pytest.mark.parametrize("no", NO)
    def test_it_goes_with_the_sentence_before_it_too(self, no):
        for other, _ in self.DAYS:
            ctx = turn(read("3/10, sexta"), reply=f"Oi! {other} A oficina custa $ 95. {no} Traga argila.", critique="$ 95 is wrong")
            assert run(ctx)[1] == f"Oi! {other} Traga argila.\n\n{READS}"

    def test_two_days_in_one_passage_go_with_it(self):
        ctx = turn(read("3/10"), reply="Aula 3/10. 5/10 é feriado. Não abrimos.", critique="5/10 is wrong")
        assert run(ctx)[1] == READS

    @pytest.mark.parametrize("no", NO)
    def test_it_stays_with_it(self, no):
        for other, day in self.DAYS:
            reply = f"Oi! It is $ 95. {other} {day} {no} Traga argila."
            assert run(turn(read("3/10, 5/10, sexta"), reply=reply, critique="$ 95 is wrong"))[1] == f"{reply.replace(' It is $ 95.', '')}\n\n{READS}"

    @pytest.mark.parametrize("no", ["Não abrimos aos domingos.", "Não há aula em 7/10.", "We do not open on Sunday.", "There is no class at 14h.", "No abrimos el domingo.",
                                    "A aula não inclui argila.", "Não traga argila para a aula.", "The class does not include clay.", "Pode cancelar quando quiser.", "Is there no class?"])
    def test_one_that_says_of_when_or_denies_something_else_is_a_sentence_like_any_other(self, no):
        ctx = turn(read("7/10 domingo 14h"), reply=f"Oi, Bia! 5/10 é feriado. {no}", critique="5/10 is wrong")
        assert run(ctx)[1] == f"Oi, Bia! {no}\n\n{READS}"


    @pytest.mark.parametrize("done", ["Seu corte foi cancelado.", "Sua aula de argila já foi adiada.", "Suas aulas estão suspensas.", "Your class was cancelled.", "Your place has been booked.",
                                      "Your class is postponed.", "Su clase fue cancelada.", "Tus clases han sido suspendidas.", "O corte da Ana foi cancelado.", "The class was cancelled."])
    def test_what_was_done_is_a_sentence_like_any_other(self, done):
        theirs = done.split()[0] in ("Seu", "Sua", "Suas", "Your", "Su", "Tus")
        for value, whole in (("O pacote custa $ 95.", True), ("Dia 5/10 é feriado.", theirs)):
            for reply in (f"Oi! {value} {done} Traga argila.", f"Oi! {done} {value} Traga argila."):
                left = f"{done} Traga argila." if whole else "Traga argila."
                assert run(turn(read("x"), reply=reply, critique="$ 95 and 5/10 are wrong"))[1] == f"Oi! {left}\n\n{READS}", reply
        for leaning in ("Foi cancelada.", "It was cancelled."):
            assert run(turn(read("x"), reply=f"Oi! A aula custa $ 95. {leaning}", critique="$ 95?"))[1] == f"Oi!\n\n{READS}"


class TestAHeadingThatDeniesItsItems:
    @pytest.mark.parametrize("heading", ["Não haverá aula em 5/10", "Canceladas em 5/10", "Closed on 5/10", "No class on 5/10", "Sin clase el 5/10"])
    def test_its_items_go_with_it(self, heading):
        ctx = turn(read("x"), reply=f"Oi!\n\n{heading}\n\nOficina Azul\n\nOficina Verde.\n\nTragam argila bem seca de casa.", critique="5/10 is wrong")
        assert run(ctx)[1] == f"Oi!\n\nTragam argila bem seca de casa.\n\n{READS}"

    def test_it_goes_with_all_of_them(self):
        text = "Não haverá estas aulas\n\nOficina de $ 95\n\nTragam argila bem seca de casa."
        assert run(turn(read("x"), reply=text, critique="$ 95?"))[1] == f"Tragam argila bem seca de casa.\n\n{READS}"
        text = "Não haverá estas aulas\n\nOficina Azul\n\nOficina de $ 95\n\nTragam argila bem seca de casa."
        assert run(turn(read("x"), reply=text, critique="$ 95?"))[1] == (
            f"Não haverá estas aulas\n\nOficina Azul\n\nTragam argila bem seca de casa.\n\n{READS}")

    def test_another_heading_takes_nothing(self):
        text = "Valores em 5/10\n\nOficina Azul\n\nTragam argila bem seca de casa."
        assert run(turn(read("x"), reply=text, critique="5/10?"))[1] == f"Oficina Azul\n\nTragam argila bem seca de casa.\n\n{READS}"


@pytest.mark.parametrize("passage,back,no", [
    ("Nesse dia abrimos no forno.", True, False), ("Ela abre no sábado.", True, False), ("No sábado abrimos.", False, False),
    ("No abrimos.", False, True), ("El taller no abre.", False, True), ("There is no class.", False, True), ("It isn't on.", True, True),
    ("Esta semana abrimos.", False, False), ("Bring your own clay if it dries.", False, False), ("Bring your clay if it dries.", True, False),
    ("Fica no estúdio da rua.", False, False), ("Nesse caso é no canto do forno.", True, False), ("El taller de Lima no abre a las dos.", False, True), ("Vamos à sala.", False, False), ("La clase es a las 14h.", False, False),
    ("Traga a argila e a guarde bem na sala dela.", True, False), ("I know that classes are on.", False, False),
    ("Bring the clay and the tools you like with it.", False, False), ("Só na sexta.", False, True), ("Lotada.", False, True), ("", False, False),
], ids=str)
def test_what_points_back_and_what_says_no(passage, back, no):
    assert (refers_back(passage), denies(passage)) == (back, no)


def test_how_far_back_a_thing_is_looked_for():
    kit, clay = "O kit é novo.", "Custa 95 por mês."
    for named in ("Abrimos na sexta.", "We open in October.", "Abrimos mañana y hoy."):
        assert with_what_goes([named, kit, "Nesse dia tem café."], [True, False, False]) == [True, False, True]
        assert with_what_goes([clay, named, "Esse valor inclui café."], [True, False, False]) == [True, False, True]
    assert with_what_goes([kit, "Mas custa 95."], [False, True]) == [True, True]
    for between, goes in ((11, True), (12, False)):
        parts = ["Abrimos em 5/10.", *["O kit é novo."] * between, "Nesse dia tem café."]
        assert with_what_goes(parts, [True, *[False] * (between + 1)])[-1] is goes
        parts = ["Não haverá em 5/10", *["Oficina Azul"] * between, "Oficina Verde"]
        assert with_what_goes(parts, [True, *[False] * (between + 1)])[-1] is goes


def test_an_exclamation_of_a_few_words_names_nothing():
    assert with_what_goes(["O kit custa 95.", "Que bom!", "Ele abre hoje."], [True, False, False]) == [True, False, True]
    assert with_what_goes(["Canceladas em 5/10", "Oficina Azul da sala grande do fundo", "Traga a argila bem seca."], [True, False, False]) == [
        True, True, False]
    assert [_exclaims(p) for p in ("Que bom!", "Oi, Bia, que bom!", "Que bom que vai abrir!", "São 95!", "Que bom.")] == [
        True, True, False, False, False]


def test_what_follows_from_what_goes_is_followed_to_the_end():
    parts = ["O kit é novo.", "Mas ele não custa 95.", "Ele vem da sala.", "Traga argila."]
    assert with_what_goes(parts, [False, True, False, False]) == [True, True, True, False]
    assert with_what_goes(parts, [False, False, True, False]) == [False, False, True, False]
    assert leans(parts[2]) and narrows(parts[1]) and not narrows(parts[2])


@pytest.mark.parametrize("part", ["Nesse dia não.", "Não haverá", "Que bom!", "Mas ela não abre lá.", "Clay?", "there " * 50 + "."])
def test_a_long_reply_is_read_in_time(part):
    def spent(parts: int) -> float:
        start = time.process_time()
        with_what_goes([part] * parts, [False] * (parts - 1) + [True])
        return time.process_time() - start

    # Four times the parts may cost four times the time; a reader that looked back over the whole
    # reply for each part would cost sixteen. The bound is the reply against itself, never against
    # the clock, so a slow machine does not fail it.
    spent(200)
    short = min(spent(750), spent(750))
    assert spent(3000) < 8 * short + 0.5
