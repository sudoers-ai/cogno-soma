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


    @pytest.mark.parametrize("whole", ["O endereço é Rua das Flores, na esquina.", "The address is Mill Street, at the corner.", "La dirección es calle Mayor, en la esquina.",
                                       "O novo endereço é Avenida Azul.", "The link is www.example.com/a."])
    def test_an_address_that_is_said_was_said_by_nobody_before(self, whole):
        assert run(turn(read(whole), reply=f"Oi! A aula custa $ 95. {whole}", critique="$ 95 is wrong"))[1] == f"Oi! {whole}\n\n{READS}"

    @pytest.mark.parametrize("back", ["O endereço mudou.", "The address is the same.", "La dirección cambió.", "O link abre hoje."])
    def test_an_address_that_is_only_mentioned_was(self, back):
        assert run(turn(read("x"), reply=f"Oi! Fica em www.example.com/a. {back}", critique="example.com?"))[1] == f"Oi!\n\n{READS}"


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

    # The same, said in a whole sentence.
    SO = ["That is right.", "That is correct.", "That's it.", "That is the one.", "It is confirmed.", "You are right.", "You're absolutely right, Bia.", "Absolutely right.", "Right you are.",
          "I confirm.", "I can confirm that.", "Precisely.", "Agreed.", "That is wrong.", "It isn't.", "That is not it.",
          "Tem razão.", "Você tem razão.", "Você está certa.", "Isso confere.", "Confere, sim.", "Confirmo.", "Confirmo, Bia!", "Está correto.", "Está confirmado.", "É verdade.", "É isso mesmo.", "É esse mesmo.",
          "Exatamente isso.", "Pois é.", "Tem, sim.", "É, sim!", "Não é isso.", "Não confere.", "Está errado.",
          "Así es.", "Eso es.", "Es correcto.", "Es verdad.", "Tiene razón.", "Lo confirmo.", "Sin duda.", "De acuerdo.", "No es así."]

    @pytest.mark.parametrize("so", SO)
    def test_what_only_says_that_it_is_so_does_not_stay_to_confirm_what_goes(self, so):
        for said, yes in itertools.product(self.SAID, ("", "Sim! ")):
            ctx = turn(read("x"), reply=f"Oi, Bia! {yes}{so} {said} Traga argila.", critique="$ 95 and 14h are wrong")
            assert run(ctx)[1] == f"Oi, Bia! Traga argila.\n\n{READS}", said
        assert with_what_goes([so, "Traga argila.", "Custa 95."], [False, False, True]) == [False, False, True]

    @pytest.mark.parametrize("whole", ["Está correto o endereço da escola.", "Confirmo a sua aula de argila.", "É verdade que a turma é pequena.", "Tem razão de ser assim.", "That is the one on the corner.",
                                       "You are right on time.", "It is confirmed by the studio.", "Eso es parte del curso.", "Es correcto traer arcilla."])
    def test_what_says_what_is_so_is_a_sentence_like_any_other(self, whole):
        assert with_what_goes([whole, "Custa 95."], [False, True]) == [False, True]

    @pytest.mark.parametrize("opens,says", [
        ("Temos vagas.", "São 7 vagas."), ("Tem vaga.", "São 7 vagas."), ("Há desconto.", "O desconto é de 15%."), ("Tem aula.", "A aula é às 19h."),
        ("Não temos vagas.", "As vagas voltam dia 5."), ("We have seats.", "There are 7 seats."), ("Hay clases.", "La clase es a las 19h."), ("Tenemos cupos, Bia.", "Son 7 cupos.")])
    def test_a_few_words_that_open_what_goes_go_with_it(self, opens, says):
        assert with_what_goes([opens, says], [False, True]) == [True, True]
        assert with_what_goes([opens, "Que bom!", says, "Traga argila."], [False, False, True, False]) == [True, False, True, False]
        for other in ("Custa 95.", "O forno custa 95."):
            assert with_what_goes([opens, other], [False, True]) == [False, True]
        assert with_what_goes([opens, "Traga argila.", says], [False, False, True]) == [False, False, True]

    @pytest.mark.parametrize("whole,says", [("O forno é novo.", "O forno custa 95."), ("Tem aula na sexta.", "A aula custa 95."), ("Temos vagas em turmas de dança e de argila.", "São 7 vagas."),
                                            ("Isso inclui argila.", "Custa 95."), ("Temos aula.", "Temos 7 vagas.")])
    def test_and_a_sentence_that_says_more_does_not(self, whole, says):
        assert with_what_goes([whole, says], [False, True]) == [False, True]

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
                left = run(turn(read("3/10, sexta"), reply=f"Oi! {other} {told} Traga argila.", critique="5/10 is wrong"))[1]
                # Between the two days it may also be about the first one, and what it may deny goes too: see below.
                assert no not in left and left.startswith(f"Oi! {other} " if told.startswith(day) else "Oi! "), told

    @pytest.mark.parametrize("no", NO)
    def test_it_goes_with_the_sentence_before_it_too(self, no):
        for other, _ in self.DAYS:
            ctx = turn(read("3/10, sexta"), reply=f"Oi! {other} A oficina custa $ 95. {no} Traga argila.", critique="$ 95 is wrong")
            assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}"                             # it may have been about that day

    @pytest.mark.parametrize("no", NO)
    def test_what_it_may_deny_does_not_stay_without_it(self, no):
        """"There is a class on Friday." alone, with "We have no seats." gone, says the opposite."""
        for day in ("Tem aula na sexta às 19h.", "The class of 3/10 is at 14h.", "Abrimos el lunes."):
            for parts, refused in (([day, no, "A próxima turma começa dia 20."], 2), ([day, "Que bom!", no, "The next one is on 12/10."], 3), ([day, "Traga argila.", no, "El próximo es el 12/10."], 3),
                                   ([day, "A mensalidade é $ 95.", no], 1), ([day, "Traga argila.", "The fee is $ 95.", no, "Até logo!"], 2), (["Cuesta $ 95.", no, day], 0)):
                out = with_what_goes(parts, [i == refused for i in range(len(parts))])
                assert out[parts.index(no)] and out[parts.index(day)], parts
                assert not any(out[parts.index(other)] for other in ("Que bom!", "Traga argila.", "Até logo!") if other in parts), parts
        for hour in ("A turma da noite é às 19h.", "The class is at 14h."):
            assert with_what_goes(["A próxima turma começa dia 20.", hour, no], [True, False, False]) == [True, True, True]
            assert with_what_goes([hour, "A mensalidade é $ 95.", no], [False, True, False]) == [True, True, True]
            assert with_what_goes([hour, "Traga argila.", no, "A próxima é em 12/10."], [False, False, False, True]) == [True, False, True, True]
        for group in ("Temos turma de cerâmica.", "Seu lugar está garantido.", "Abrimos cedo.", "The pottery class is small.", "Hay talleres de cerámica."):
            assert with_what_goes([group, no, "A próxima turma começa dia 20."], [False, False, True]) == [True, True, True], group
            assert with_what_goes([group, "Traga argila.", no, "A próxima é em 12/10."], [False, False, False, True]) == [True, False, True, True], group
        # It is about the whole list, or about every day said in a row.
        assert with_what_goes(["O forno é novo.", "Horários:", "- Dança: 19h", "- Cerâmica: 20h", no, "A próxima é em 12/10."], [False] * 5 + [True]) == [False] + [True] * 5
        assert with_what_goes(["Aula na sexta.", "O forno é novo.", "Aula no sábado.", no, "A próxima é em 12/10."], [False] * 4 + [True]) == [False, False, True, True, True]
        assert with_what_goes(["Oi, turma!", no, "A próxima é em 12/10."], [False, False, True]) == [False, True, True]      # a greeting offers nothing

    @pytest.mark.parametrize("no", ["Não temos vagas.", "No momento não temos vagas.", "As turmas estão cheias.", "Sem vagas.", "We have no seats.", "The classes are full.", "No hay plazas."])
    def test_right_after_the_refused_one_it_may_be_about_the_ones_before(self, no):
        for refused in ("A próxima turma começa dia 20.", "The next one is on 12/10.", "A mensalidade é $ 95."):
            assert with_what_goes(["O forno é novo.", "Aula na sexta.", refused, no], [False, False, True, False]) == [False, True, True, True], refused
            assert with_what_goes(["Aula na sexta.", "Traga argila.", refused, no], [False, False, True, False]) == [True, False, True, True], refused
            for leaning in ("Está lotada.", "It is full.", "Está llena."):                                     # that is the refused one, and a price is not full
                assert with_what_goes(["Aula na sexta.", refused, leaning], [False, True, False]) == ["$" in refused, True, True], refused
        assert with_what_goes(["Aula na sexta.", "5/10 é feriado.", no], [False, True, False]) == [False, True, True]
        for far, goes in ((11, True), (12, False)):
            assert with_what_goes(["Aula na sexta.", *["Traga argila."] * far, no, "A próxima é em 12/10."], [False] * (far + 2) + [True])[0] is goes
        assert with_what_goes(["The pottery class is small.", no], [False, True]) == [False, True]          # refused itself: the other one misses no truth

    @pytest.mark.parametrize("limit", ["Não é para iniciantes.", "Não aceitamos crianças.", "Só para sócios.", "Ainda não está confirmado.", "It is not for beginners.", "Only for members.",
                                       "This is not confirmed yet.", "No es para principiantes.", "Solo para socios."])
    def test_nor_does_what_a_limit_was_about_when_the_limit_is_taken_back(self, limit):
        for about in ("Tem aula na sexta às 19h.", "Temos turma de cerâmica.", "The class of 3/10 is at 14h."):
            for back in ("Mas a próxima turma começa dia 20.", "But the next one is on 12/10.", "Pero el próximo es el 12/10."):
                assert with_what_goes(["O forno é novo.", about, limit, back], [False, False, False, True]) == [False, True, True, True], (about, back)
                assert with_what_goes([about, "Traga argila.", limit, back], [False, False, False, True])[0], (about, back)
            assert with_what_goes([about, limit, "Custa $ 95."], [False, False, True]) == [False, False, True], about         # nothing takes it back

    def test_a_limit_takes_no_more_than_that(self):
        limit, back = "Não aceitamos crianças.", "Mas a próxima turma começa dia 20."
        assert with_what_goes(["Tem aula na sexta às 19h.", limit], [False, True]) == [False, True]                             # refused itself
        for other in ("O forno é novo.", "5/10 é feriado."):                                                                    # neither says the opposite without it
            assert with_what_goes([other, limit, back], [False, False, True]) == [False, True, True], other
        assert with_what_goes(["Aula na sexta.", "O forno é novo.", "Aula no sábado.", limit, back], [False] * 4 + [True]) == [False, False, True, True, True]

    def test_two_days_in_one_passage_go_with_it(self):
        ctx = turn(read("3/10"), reply="Aula 3/10 e 5/10 é feriado. Não abrimos.", critique="5/10 is wrong")
        assert run(ctx)[1] == READS
        ctx = turn(read("3/10"), reply="Aula 3/10. 5/10 é feriado. Não abrimos.", critique="5/10 is wrong")
        assert run(ctx)[1] == f"Aula 3/10.\n\n{READS}"                                    # and in two passages, the one it was about

    @pytest.mark.parametrize("day,no", [("5/10 é feriado.", "Não abrimos."), ("Friday is a holiday.", "We are closed."), ("La clase es a las 14h.", "No hay clase.")])
    def test_one_that_is_itself_refused_takes_the_day_it_was_about(self, day, no):
        assert with_what_goes(["O forno é novo.", day, no], [False, False, True]) == [False, True, True]
        assert with_what_goes(["O forno é novo.", day, "Que bom!", no], [False, False, False, True]) == [False, True, False, True]
        assert with_what_goes([day, "O forno é novo.", no], [False, False, True]) == [False, False, True]          # it was about no day
        # One that goes with another day takes a class with it, and not a day that already says that it is closed.
        assert with_what_goes([day, no, "7/10 é recesso."], [False, False, True]) == ["clase" in day, True, True]

    @pytest.mark.parametrize("done", ["Seu corte foi cancelado.", "Your place is booked.", "Tu clase fue cancelada."])
    def test_what_was_done_takes_no_day_with_it(self, done):
        assert with_what_goes(["5/10 é feriado.", done], [False, True]) == [False, True]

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


PROMISES = ["Vaga garantida.", "Sua inscrição está aprovada.", "Seu lugar é na bancada do fundo.", "Your seat is secured.", "You are all set.", "Tu lugar está listo.", "Reserva feita!"]
CONDITIONS = ["Se pagar $ 95.", "Desde que pague $ 95.", "Caso pague $ 95.", "Mediante $ 95.", "Assim que cair o sinal de $ 95.", "Depois de pagar $ 95.", "Uma vez pagos os $ 95.",
              "Once you pay $ 95.", "Provided you pay $ 95.", "As soon as you pay $ 95.", "After you pay $ 95.", "En cuanto pagues $ 95.", "Siempre que pagues $ 95."]
DEBTS = ["Falta pagar $ 95.", "Falta só pagar $ 95.", "Só falta pagar $ 95.", "E faltam $ 95.", "Mas falta pagar $ 95.", "O sinal de $ 95 está pendente.",
         "You still owe $ 95.", "The $ 95 are still due.", "Pending $ 95.", "Falta pagar los $ 95.", "Queda pagar $ 95."]
WHOLE = ["Seu horário é sexta, às 14h.", "Sua aula é na terça de manhã.", "O torno é com a Profa. Nunes.", "Seu lugar está reservado para sábado.", "Seu lugar na Turma Verde está garantido.",
         "Seu lugar é o 14.", "Your class is on Friday at 3pm.", "Tu clase es el jueves.", "O forno é novo.", "Traga argila.", "The room is upstairs."]


class TestAConditionOrADebtTakesBackOnlyAPromise:
    @pytest.mark.parametrize("still", CONDITIONS + DEBTS)
    def test_a_promise_goes_with_it(self, still):
        for promise, cheer, hello in itertools.product(PROMISES, ("", "Que bom! "), ("", "Oi, Bia! ")):
            ctx = turn(read("x"), reply=f"{hello}{promise} {cheer}{still} Traga argila.", critique="$ 95 is wrong")
            assert run(ctx)[1] == f"{hello}{cheer}Traga argila.\n\n{READS}", promise

    @pytest.mark.parametrize("still", CONDITIONS + DEBTS)
    def test_a_sentence_that_is_whole_stays(self, still):
        for whole, hello in itertools.product(WHOLE, ("", "Oi, Bia! ")):
            ctx = turn(read("x"), reply=f"{hello}{whole} {still}", critique="$ 95 is wrong")
            assert run(ctx)[1] == f"{hello}{whole}\n\n{READS}", whole

    @pytest.mark.parametrize("still", CONDITIONS + DEBTS)
    def test_it_goes_with_the_promise(self, still):
        for promise in ("Sua vaga é a de $ 60.", "Your place on 5/10 is booked.", "Tu cupo del 5/10 está listo."):
            ctx = turn(read("$ 95"), reply=f"Oi, Bia! {promise} {still}", critique="$ 60 and 5/10 are wrong")
            assert run(ctx)[1] == f"Oi, Bia!\n\n{READS}"

    @pytest.mark.parametrize("price", ["Mas custa $ 95.", "But it costs $ 95.", "Pero cuesta $ 95."])
    def test_a_price_after_a_but_limits_nothing_of_what_was_said(self, price):
        for whole in WHOLE:
            assert run(turn(read("x"), reply=f"Oi, Bia! {whole} {price}", critique="$ 95 is wrong"))[1] == f"Oi, Bia! {whole}\n\n{READS}", whole
        for promise in PROMISES:
            assert run(turn(read("x"), reply=f"Oi, Bia! {promise} {price}", critique="$ 95 is wrong"))[1] == f"Oi, Bia!\n\n{READS}", promise

    def test_what_is_still_owed_stays_when_a_day_goes(self):
        ctx = turn(read("$ 30"), reply="O feriado é em 5/10. Falta pagar $ 30.", critique="5/10 is wrong")
        assert run(ctx)[1] == f"Falta pagar $ 30.\n\n{READS}"

    @pytest.mark.parametrize("limit", ["Só às 14h.", "Exceto às 14h.", "Only at 14h.", "Unless it is at 14h.", "A menos que seja às 14h.", "Solo a las 14h.", "Mas é às 14h.", "But it is at 14h."])
    def test_a_limit_takes_the_sentence_before_it_whatever_it_says(self, limit):
        for said in ("Abrimos na sexta.", "We open on Friday.", "O forno é novo."):
            assert run(turn(read("x"), reply=f"Oi, Bia! {said} {limit}", critique="14h is wrong"))[1] == f"Oi, Bia!\n\n{READS}"

    def test_one_that_points_at_a_day_and_denies_it_takes_it(self):
        assert with_what_goes(["Abrimos na sexta.", "Nesse dia não há vaga pendente."], [False, True]) == [True, True]


class TestACorrectionTakesBackWhatItCorrects:
    FIX = ["Correção, é às 14h.", "Ops, é às 14h.", "Na verdade, é às 14h.", "Ou melhor, às 14h.", "Correction, it is at 14h.", "Oops, it is at 14h.", "Actually, it is at 14h.", "En realidad, es a las 14h."]

    @pytest.mark.parametrize("fix", FIX)
    def test_whatever_it_says_and_over_a_cheer(self, fix):
        for said, cheer in itertools.product(("A aula é na sexta.", "The class is on Friday.", "O forno é novo.", "Seu recado foi enviado."), ("", "Que bom! ")):
            assert run(turn(read("x"), reply=f"Olá! {said} {cheer}{fix} Traga argila.", critique="14h is wrong"))[1] == f"Olá! {cheer}Traga argila.\n\n{READS}"

    @pytest.mark.parametrize("fix", [*FIX, "Mas é às 14h.", "But it is at 14h."])
    def test_a_greeting_is_nothing_to_correct(self, fix):
        assert run(turn(read("x"), reply=f"Oi, Bia! {fix}", critique="14h is wrong"))[1] == f"Oi, Bia!\n\n{READS}"


class TestWhatWasDoneIsNotUndoneByACondition:
    @pytest.mark.parametrize("done", ["Seu recado foi enviado.", "A oficina foi adiada.", "O pedido foi registrado.", "Your note was sent.", "The class was cancelled.", "El turno fue cancelado."])
    def test_it_stays(self, done):
        for but in ("Mas custa $ 95.", "But it costs $ 95.", "Desde que pague $ 95.", "Pero cuesta $ 95.", "Unless you pay $ 95.", *DEBTS):
            assert run(turn(read("x"), reply=f"Oi, Bia! {done} {but}", critique="$ 95 is wrong"))[1] == f"Oi, Bia! {done}\n\n{READS}", but

    def test_what_promises_something_that_is_still_to_come_is_undone(self):
        for done in ("Sua vaga foi confirmada.", "Your class was booked.", "Tu turno fue confirmado."):
            for but in ("Falta pagar $ 95.", "Mas custa $ 95."):
                assert run(turn(read("x"), reply=f"Oi, Bia! {done} {but}", critique="$ 95 is wrong"))[1] == f"Oi, Bia!\n\n{READS}"

    @pytest.mark.parametrize("done", ["A aula foi cancelada.", "A turma da Ana foi adiada.", "The class was cancelled.", "La clase fue cancelada."])
    def test_what_was_done_to_a_thing_goes_with_its_hour(self, done):
        for hour, goes in (("A aula é às 14h.", True), ("The class is at 14h.", True), ("O pacote custa $ 95.", False)):
            assert run(turn(read("x"), reply=f"Oi! {hour} {done} Traga argila.", critique="14h and $ 95 are wrong"))[1] == (
                f"Oi! {'' if goes else done + ' '}Traga argila.\n\n{READS}")


def test_a_few_more_words_that_only_agree():
    for yes in ("Combinado!", "Temos.", "Consta.", "Pode!", "Ainda temos.", "It is.", "We do!", "You can.", "De acordo.", "¡Hay!"):
        assert with_what_goes([yes, "Custa 95.", "Traga argila."], [False, True, False]) == [True, True, False], yes
    for says in ("Temos vaga.", "It is on.", "Pode vir cedo.", "We do repairs."):
        assert with_what_goes([says, "Custa 95."], [False, True]) == [False, True], says


@pytest.mark.parametrize("yes", ["Pode, Bia!", "Temos, Bia.", "Combinado, Bia!", "Garantido, Bia!", "You can, Bia!", "We do, Bia.", "Hay, Bia."])
def test_who_is_spoken_to_adds_nothing_to_a_yes(yes):
    assert with_what_goes([yes, "Custa 95.", "Traga argila."], [False, True, False]) == [True, True, False]


@pytest.mark.parametrize("done", ["I already booked your class.", "We've booked your place.", "I have cancelled the class of Bia.", "You are booked in."])
def test_what_the_writer_did_is_no_closed_door(done):
    assert with_what_goes(["We open on Friday.", done], [False, True]) == [False, True]
    assert with_what_goes(["It costs 95.", done], [True, False]) == [True, False]


@pytest.mark.parametrize("full,done", [("A turma da manhã está lotada.", "Sua visita de 5/10 foi confirmada."), ("The morning class is full.", "Your visit on 5/10 was booked."),
                                       ("The morning class is full.", "I booked your visit for 5/10."), ("La clase está completa.", "Tu visita del 5/10 fue confirmada.")])
def test_what_was_done_on_a_day_explains_no_closed_door(full, done):
    assert with_what_goes([full, done], [False, True]) == [False, True]
    assert with_what_goes([full, "5/10 é feriado."], [False, True]) == [True, True]


@pytest.mark.parametrize("full", ["We are fully booked.", "We're booked.", "We are booked up.", "Booked solid.", "The class is cancelled."])
def test_and_a_full_house_is_one(full):
    assert with_what_goes(["5/10 is a holiday.", full], [True, False]) == [True, True]
    assert with_what_goes(["We open on Friday.", full], [False, True]) == [True, True]


class TestAHeadingThatDeniesItsItems:
    @pytest.mark.parametrize("after", ["Bom dia!", "Obrigada, Bia!", "Good luck!", "¡Gracias!", "Alguma dúvida?", "Shall we go?"])
    def test_a_greeting_and_a_question_are_no_items(self, after):
        ctx = turn(read("x"), reply=f"Canceladas em 5/10\n\nOficina Azul\n\n{after}", critique="5/10 is wrong")
        assert run(ctx)[1] == f"{after}\n\n{READS}"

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
    assert with_what_goes([kit, "Mas é às 14h."], [False, True]) == [True, True]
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
    assert not any(_exclaims(p) for p in ("Vaga garantida!", "Abrimos na sexta!", "Your place is confirmed!", "¡Cupo confirmado!", "!"))
    for said in ("Abrimos na sexta!", "We open on Friday!", "¡Abrimos el viernes!"):
        assert with_what_goes([said, "Não às 14h."], [False, True]) == [False, True]
        assert with_what_goes(["O kit custa 95.", said, "Só às 14h."], [False, False, True]) == [False, True, True]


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
