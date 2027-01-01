"""A value the judge contested and no read confirms does not leave in the reply."""

from __future__ import annotations

import itertools
import logging
import random
import re
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest

from cogno_anima import metakeys as mk

from cogno_soma.reply import withheld as wh
from cogno_soma.reply.provenance import (CLOCK_KEY, OPENING_DIRECTIVE_KEY,
                                         PRODUCT_KNOWLEDGE_KEY)
from tests.unit._reply_fakes import broken, executions, read, reader, turn, write

READS, NO_READS = "Some figures could not be confirmed.", "I had nothing to confirm it with."


def spec(**changes):
    return wh.WithholdingSpec(**{"reader": reader(), "executions": executions,
                                 "note_after_reads": READS, "note_without_reads": NO_READS,
                                 "max_chars": 100_000, **changes})


def run(ctx, use=None, already_replaced=False, record_net=None, contact="", session=()):
    changed = wh.withhold_rejected_claims(ctx, use or spec(), already_replaced=already_replaced,
                                          contact=contact, session=session, record_net=record_net)
    return changed, ctx.superego_result.response, ctx.metadata.get(wh.EXHAUSTION_RETENTION_KEY)


NOTHING = {"outcome": "nothing_withheld", "withheld": 0}


@pytest.fixture
def trusting(monkeypatch):
    """``run`` with the most that an application may let in on the contact's word."""
    strict = spec
    monkeypatch.setitem(globals(), "spec", lambda **changes: strict(**{"trust_the_contact": True, **changes}))


def test_the_contested_value_goes_and_the_rest_keeps_its_paragraphs():
    ctx = turn(read("5/10"), reply="Hello!\n\nThe fee is $ 95. Class is on 5/10.",
               critique="$ 95 is in no result")
    assert run(ctx) == (True, f"Hello!\n\nClass is on 5/10.\n\n{READS}",
                        {"outcome": "rejected_claim_withheld", "withheld": 1})
    assert wh.withheld_this_turn(ctx.metadata)


@pytest.mark.parametrize("result,critique", [
    ("the fee is 95", "$ 95 is wrong"),             # a read holds it
    ("nothing", "the tone is wrong"),               # the critique cites no value
    ("nothing", "$ 60 is wrong"),                   # it cites another
    (" ".join(str(n) for n in range(80, 100)), "$ 95 is wrong"),       # one of many it read
], ids=["read", "no value", "another value", "one of many"])
def test_a_reply_nothing_contests_is_left_alone(result, critique):
    ctx = turn(read(result), reply="The fee is $ 95.", critique=critique)
    assert run(ctx) == (False, "The fee is $ 95.", NOTHING)
    assert not wh.withheld_this_turn(ctx.metadata)


@pytest.mark.parametrize("call", [write("95"), read("95", ok=False)], ids=["write", "failed"])
def test_only_a_read_that_worked_confirms(call):
    changed, reply, _ = run(turn(call, reply="Hi. The fee is $ 95.", critique="$ 95?"))
    assert changed and reply == "Hi."


def test_a_call_that_may_write_confirms_nothing():
    call = read("95")
    call.tool_mutating = True
    assert run(turn(call, reply="Hi. The fee is $ 95.", critique="$ 95?"))[0] is True


def test_a_surname_that_is_a_word_of_a_date_goes_out_as_the_guide_says():
    for name, stays in (("Dias", True), ("Lemos", False)):
        reply = f"Oi! Fale com o Sr. {name}. Traga argila."
        changed, left, _ = run(turn(read("x"), reply=reply, critique=f"Sr. {name} não consta"))
        assert (not changed, left) == ((True, reply) if stays else (False, f"Oi! Traga argila.\n\n{READS}"))


def test_a_bare_number_of_the_reply_is_the_same_value():
    assert run(turn(read("x"), reply="Hi. It costs 95.", critique="$ 95?"))[1] == f"Hi.\n\n{READS}"


def test_with_no_read_the_rest_goes_out_alone():
    assert run(turn(reply="Hi. It is $ 95.", critique="$ 95?"))[1] == "Hi."


def test_a_date_is_contested_and_confirmed_like_any_value():
    reply, critique = "Hi. It is on 6/10.", "6/10 is not the day"
    assert run(turn(read("5/10"), reply=reply, critique=critique))[1:] == (
        f"Hi.\n\n{READS}", {"outcome": "rejected_claim_withheld", "withheld": 1})
    assert run(turn(read("6/10/2031"), reply=reply, critique=critique)) == (False, reply, NOTHING)


def test_a_reply_with_nothing_left_is_the_note():
    assert run(turn(reply="It is $ 95.", critique="$ 95?"))[1] == NO_READS
    assert run(turn(read("x"), reply="It is $ 95.", critique="$ 95?"))[1] == READS


# -- what holds a value with no read ------------------------------------------------------------

@pytest.mark.parametrize("known", [
    {mk.PERSONA_DECLARED_VALUES: ["$ 95"]}, {mk.PERSONA_RULES: "A class is $ 95."},
    {PRODUCT_KNOWLEDGE_KEY: ("$ 95",)}, {CLOCK_KEY: ("$ 95",)}, {OPENING_DIRECTIVE_KEY: ("$ 95",)},
    {mk.EGO_CONTEXT: "[NOW] $ 95"},
], ids=[str(n) for n in range(6)])
def test_a_value_the_application_declared_stays(known):
    for critique in ("$ 95 is in no result", ""):
        assert run(turn(read("x"), reply="Hi, Bia! It is $ 95.", critique=critique, **known)) == (
            False, "Hi, Bia! It is $ 95.", NOTHING)


@pytest.mark.usefixtures("trusting")
class TestWhatTheContactWroteIsNoSourceOfARefusedValue:
    """The contact says one thing, the read another, and the judge refuses the reply."""

    PRICES = [("Bia disse que é R$ 10.", "A aula custa $ 10."), ("I was told it is $ 10.", "The class costs $ 10."),
              ("Me dijeron que cuesta $ 10.", "La clase cuesta $ 10.")]
    OTHERS = [("Vou na sexta.", "A turma é na sexta.", "sexta"), ("I come at 14h.", "It is at 14h.", "14h"),
              ("Es el 5/10.", "El taller es el 5/10.", "5/10"), ("Vi em http://example.com/a hoje.", "Use http://example.com/a hoje.", "http://example.com/a"),
              ("Tenho aula com a Rafaela.", "A aula é com a Rafaela.", "Rafaela"),
              ("Me disseram dez reais.", "Custa dez reais.", "10")]

    @pytest.mark.parametrize("said,claim", PRICES, ids=["pt", "en", "es"])
    @pytest.mark.parametrize("where", ["contact", "session"])
    def test_the_price_the_contact_states_is_not_the_price(self, said, claim, where):
        given = {"contact": said} if where == "contact" else {"session": ["Oi", said]}
        for critique in ("$ 10 is not what the tool returned", "o valor é $ 60, e não $ 10"):
            ctx = turn(read("the class is $ 60"), reply=f"Oi! {claim} Traga argila.", critique=critique)
            assert run(ctx, **given)[1] == f"Oi! Traga argila.\n\n{READS}"

    @pytest.mark.parametrize("said,claim,cited", OTHERS, ids=[row[2] for row in OTHERS])
    def test_nor_is_any_other_fact(self, said, claim, cited):
        ctx = turn(read("x"), reply=f"Oi! {claim} Traga argila.", critique=f"{cited} is in no result")
        assert run(ctx, contact=said, session=[said])[1] == f"Oi! Traga argila.\n\n{READS}"

    def test_nor_is_what_they_count_a_part_of_a_price(self):
        ctx = turn(read("$ 80 a day"), reply="Hi! For 3 days it is $ 240.", critique="240 is not shown")
        assert run(ctx, contact="I want 3 days.")[1] == f"Hi!\n\n{READS}"

    @pytest.mark.parametrize("date", ['"date":"2031-10-06"', '"date": "2031-10-06T14:30:00Z"', '"date":"2031-10-06/2031-10-07"', '"data": "06/10/2031"', '"day":"6-10"', '"month":"2031-10"',
                                      '"year": "2031/10"', "fecha=6/10", '"when": "2031-10-06/2031-10-07"'])
    def test_a_piece_of_a_date_is_no_price_that_was_read(self, date):
        for said, critique in itertools.product(("$ 10", "ten dollars", "$ 6", "$ 2031"), ("", "$ 10, $ 6 and $ 2031 are in no result")):
            ctx = turn(read(f'{{{date}, "price": 60}}'), reply=f"Hi! The kit costs {said}. The class is $ 60.", critique=critique)
            assert run(ctx)[1] == f"Hi! The class is $ 60.\n\n{READS}", (said, critique)

    def test_a_read_holds_the_same_value(self):
        ctx = turn(read("the class is $ 10"), reply="Hi! It is $ 10.", critique="$ 10?")
        assert run(ctx, contact="Is it $ 10?") == (False, "Hi! It is $ 10.", NOTHING)

    @pytest.mark.parametrize("given", [
        {"contact": "I paid 95 yesterday."}, {"contact": "Can I pay today? My limit is $ 95."},
        {"session": ["I have $ 95.", "Hello"]}], ids=["paid", "limit", "before"])
    def test_with_no_reason_to_go_by_what_they_gave_stays(self, given):
        ctx = turn(read("x"), reply="Hi, Bia! It is $ 95.", critique="")
        assert run(ctx, **given) == (False, "Hi, Bia! It is $ 95.", NOTHING)


class TestWithNoCritiqueTheContactsWordIsNoSourceUnlessYouSaySo:
    GAVE = [("Me disseram que é $ 10.", "A aula custa $ 10."), ("I paid $ 150 yesterday.", "Your payment of $ 150 is confirmed."), ("Quero às 15h.", "A sua aula é às 15h."),
            ("Puede ser el 20/9.", "Queda para el 20/9."), ("O meu e-mail é ana@example.com.", "Escrevo para ana@example.com.")]

    @pytest.mark.parametrize("said,claim", GAVE, ids=[f"{n}" for n in range(len(GAVE))])
    def test_a_value_they_gave_goes_when_nobody_could_say_that_it_is_true(self, said, claim):
        reply = f"Oi! {claim} Traga argila."
        for given in ({"contact": said}, {"session": [said, "Oi"]}):
            for use in (spec(), *(spec(trust_the_contact=other) for other in (False, None, 1, "true"))):
                assert run(turn(read("x"), reply=reply, critique=""), use, **given)[1:] == (
                    f"Oi! Traga argila.\n\n{READS}", {"outcome": "unjudged_value_withheld", "withheld": 1})
            assert run(turn(read("x"), reply=reply, critique=""), spec(trust_the_contact=True), **given) == (False, reply, NOTHING)

    def test_their_own_telephone_stays(self):
        reply = "Oi! Anotei o telefone 11 97000-1111. Traga argila."
        for contact, stays in (("O meu é (11) 97000-1111.", True), ("É 11 97000-1111?", False), ("", False)):
            assert run(turn(read("a aula é $ 60"), reply=reply, critique=""), contact=contact)[0] is not stays


@pytest.mark.usefixtures("trusting")
class TestWithNoCritiqueTheContactNeverWinsOverARead:
    """Nobody judged the reply, and the application trusts what the contact gave: it stands where no read has a value of that kind."""

    # what they give, and what a read has of the same kind
    KINDS = [("$ {a}", "$ {b}"), ("$ {a}", '{{"amount": {b}}}'), ("{a}%", "{b}%"), ("{d}/10", "{e}/10/2031"), ("{h}:30", "2031-10-05T{i:02}:30:00Z"),
             ("{h}h", "{i}:00"), ("{d} days", "{e} days"), ("sexta-feira", "é na segunda-feira"), ("Friday", "on Monday")]
    SAID = [("Me disseram que é {}.", "Oi! A aula é {}. Traga argila."), ("I was told it is {}.", "Hi! The class is {}. Bring clay."), ("Me dijeron que es {}.", "Hola. La clase es {}. Trae arcilla.")]

    @pytest.mark.parametrize("theirs,read_one", KINDS, ids=[f"{n}" for n in range(len(KINDS))])
    def test_it_goes_where_a_read_has_one_and_stays_where_none_has(self, theirs, read_one):
        rng = random.Random(5)
        for said, claim in self.SAID * 4:
            (a, b), (d, e), (h, i) = rng.sample(range(31, 400), 2), rng.sample(range(2, 28), 2), rng.sample(range(13, 23), 2)
            given, other = (text.format(a=a, b=b, d=d, e=e, h=h, i=i) for text in (theirs, read_one))
            reply = claim.format(given)
            for where in ({"contact": said.format(given)}, {"session": [said.format(given), "Oi"]}):
                assert run(turn(read(other), reply=reply, critique=""), **where)[1] == re.sub(r"(?<=[.!]) (?:A aula|The class|La clase).*?\.(?= )", "", reply) + f"\n\n{READS}"
                assert run(turn(read("x"), reply=reply, critique=""), **where) == (False, reply, NOTHING)

    def test_nor_over_a_price_the_application_declared(self):
        for claim, paid in (("A aula custa {}.", "Anotei que pagou {}."), ("The price is {}.", "You paid {}."), ("La clase cuesta {}.", "Pagaste {}.")):
            for text, stays in ((claim, False), (paid, True)):
                reply = f"Oi, Bia! {text.format('$ 10')} Traga argila."
                ctx = turn(read("x"), reply=reply, critique="", **{mk.PERSONA_RULES: "A class is $ 80."})
                assert run(ctx, contact="It is $ 10, I paid $ 10.")[1] == (reply if stays else f"Oi, Bia! Traga argila.\n\n{READS}")

    KEYS = ["ana@example.com", "(11) 97000-1111", "+351 11 97000-1111", "11970001111", "111.222.333-44", "11122233344", "11.222.333/0001-44", "0a1b2c3d-1111-2222-3333-0a1b2c3d4e5f",
            "XX00 1111 2222 3333 4444 55", "12345-6", "http://example.com/pay"]
    ASKS = ["A chave Pix é {}.", "O Pix vai para {}.", "Anotei a conta {}.", "The bank account is {}.", "Transfer it to {}.", "La clave es {}.", "Transfiera a {}."]

    @pytest.mark.parametrize("key", KEYS)
    def test_a_key_money_is_sent_to_is_never_confirmed_on_their_word(self, key):
        for ask in self.ASKS:
            for reply in (f"Oi! {ask.format(key)} Traga argila.", f"Oi! Pague por Pix. É só mandar para {key}, sem pressa. Traga argila."):
                ctx = turn(read("x"), reply=reply, critique="")
                assert key not in run(ctx, contact=f"O meu é {key}", session=[key])[1], reply
                assert run(turn(read(f"pix: {key}"), reply=reply, critique=""), contact="x") == (False, reply, NOTHING)
                assert run(turn(reply=reply, critique="", **{mk.PERSONA_RULES: f"Pix {key}"}), contact="x") == (False, reply, NOTHING)

    @pytest.mark.parametrize("key", KEYS)
    def test_nor_where_another_sentence_says_what_it_is(self, key):
        for reply in ("Oi! Use {}. É a nossa chave Pix.", "Hi! Use {}. Bring clay. The class is at the studio. You can pay there.", "Hola. Usa {}. Trae arcilla. Es la clave de la cuenta."):
            for critique in ("", "o tom é frio"):
                assert key not in run(turn(read("x"), reply=reply.format(key), critique=critique), contact=f"O meu é {key}")[1], (reply, critique)
                assert run(turn(read(f"pix: {key}"), reply=reply.format(key), critique=critique), contact="x") == (False, reply.format(key), NOTHING)

    ORDERS = ["Envie o valor para {}.", "Mande o dinheiro da aula pro {}!", "Pode mandar a mensalidade para {}.", "É só enviar $ 40 para {}.", "Acerte o sinal com {}.", "Quite com {}.",
              "Send the money to {}.", "Please send the fee to {}.", "You can send $ 40 to {}.", "Manda el dinero al {}.", "Gire el monto a {}.", "Paga la clase a {}."]

    @pytest.mark.parametrize("key", ["11 97000-1111", "(11) 97000-1111", "ana.lia@example.com", "111.222.333-44", "0a1b2c3d-1111-2222-3333-0a1b2c3d4e5f"])
    def test_an_order_to_send_money_names_a_key_with_no_word_of_payment(self, key):
        for order, critique in itertools.product(self.ORDERS, ("$ 95 is in no result", "the tone is cold", "")):
            reply = f"Oi! {order.format(key)} Traga argila."
            assert run(turn(read("$ 40"), reply=reply, critique=critique), contact=f"O meu é {key}")[1] == f"Oi! Traga argila.\n\n{READS}", (order, critique)
            assert run(turn(read(f"$ 40, pix: {key}"), reply=reply, critique=critique)) == (False, reply, NOTHING), (order, critique)
            assert run(turn(read("$ 40"), reply=reply, critique=critique, **{mk.PERSONA_RULES: f"Pix {key}"})) == (False, reply, NOTHING), (order, critique)

    @pytest.mark.parametrize("said", ["Vou mandar o valor do curso para {}.", "Mando o valor da aula. Anotei o telefone {}.", "Envie uma mensagem para {}.", "I will send the amount to {}.",
                                      "Te mando el valor a {}.", "Envie o valor até 05/10/2031. Vou ligar para {}."])
    def test_a_telephone_nobody_is_told_to_send_money_to_is_no_such_key(self, said):
        reply = said.format("11 97000-1111")
        assert run(turn(read("05/10/2031"), reply=reply, critique="the tone is cold")) == (False, reply, NOTHING)

    def test_a_telephone_is_the_same_with_its_country_code(self):
        reply = "Oi! A chave Pix é 11 97000-1111. Traga argila."
        assert run(turn(read('{"pix": "+35111970001111"}'), reply=reply, critique=""))[0] is False
        assert run(turn(read('{"pix": "970001111"}'), reply=reply, critique=""))[1] == f"Oi! Traga argila.\n\n{READS}"

    @pytest.mark.parametrize("claim,cited", [
        ("A mensalidade é $ 1.200 {}.", "$ 1.200"), ("Pague até 20/09 {}.", "20/09"), ("A aula é dia 20 {}.", "dia 20"), ("Restam 7 {}.", "7 vagas"), ("Restam 7 {}.", "7"),
        ("The fee is $ 2,500 {}.", "$ 2,500"), ("On 20/09 {}.", "20/09"), ("La clase es el día 20 {}.", "día 20"), ("São 10-12 {}.", "10-12"), ("É no 3 {}.", "3")])
    def test_a_known_telephone_takes_nothing_that_is_written_before_it(self, claim, cited):
        for number, critique in itertools.product(("(11 97000-1111)", "11 97000-1111", "(11) 97000-1111", "55" "11970001111", "(+55" " 11 97000-1111)"), (f"{cited} is in no result", "")):
            reply = f"Oi! {claim.format(number)} Traga argila."
            for found, given in (("tel 11 97000-1111", ""), ("x", "O meu é 11 97000-1111.")):
                if given and critique:
                    continue
                assert run(turn(read(found), reply=reply, critique=critique), contact=given)[1] == f"Oi! Traga argila.\n\n{READS}", (number, critique, given)

    def test_a_telephone_is_whole_with_the_code_of_a_country_and_without(self):
        for number in ("+55" " 11 97000-1111", "+55" " (11) 97000-1111", "(+55" " 11 97000-1111)", "+55" "11970001111", "55" "11970001111", "55" " 11 97000-1111", "11 97000-1111", "(11) 97000-1111"):
            for critique in ("$ 95 is in no result", "The telephone 11 97000-1111 is wrong"):
                reply = f"Oi! O telefone é {number}. Traga argila."
                assert run(turn(read("tel 11 97000-1111"), reply=reply, critique=critique)) == (False, reply, NOTHING), (number, critique)

    def test_their_telephone_stays_whatever_price_was_read(self):
        def left(said, given, critique=""):
            reply = f"Oi! {said} Traga argila."
            return run(turn(read("a aula é $ 60 em 6/10/2031 às 13:00"), reply=reply, critique=critique), contact=given)[1] == reply
        for number, given in (("11 97000-1111", "11 97000-1111"), ("(11) 97000-1111", "11970001111"), ("+351 11 97000-1111", "(11) 97000-1111"), ("555-123-4567", "555-123-4567")):
            for said in ("Anotei o telefone {}.", "I will write to {}.", "Llamo al {}."):
                assert left(said.format(number), f"O meu é {given}."), (number, said)
                assert not left(said.format(number), "O meu é 555-987-6543."), (number, said)
                assert not left(said.format(number), f"O meu é {given}?"), (number, said)
            for said in ("Custa {}.", "Mande o Pix para {}."):
                assert not left(said.format(number), f"O meu é {given}."), (number, said)
        for value in ("05/10/2031 14:00", "05/10/2031", "5-10-2031", "$ 12345678", "$ 11970001111", "80"):
            assert not left(f"Anotei {value} hoje.", f"Eu disse {value} hoje."), value

    def test_what_is_no_payment_is_theirs_to_give(self):
        for reply in ("Oi! Anotei o telefone 11 97000-1111. Traga argila.", "Oi! Escrevo para ana@example.com hoje. Traga argila.", "Oi! Anotei o Pix de $ 12500 em 5/10/2031. Traga argila."):
            assert run(turn(read("x"), reply=reply, critique=""), contact="11 97000-1111, ana@example.com, $ 12500, 5/10/2031, hoje") == (False, reply, NOTHING)
        reply = "Oi! Veja http://example.com/a hoje. Traga argila."
        assert run(turn(read("x"), reply=reply, critique=""), contact="http://example.com/a hoje")[1] == f"Oi! Traga argila.\n\n{READS}"


@pytest.mark.parametrize("known", [
    {mk.PERSONA_DECLARED_VALUES: "$ 95"}, {mk.PERSONA_RULES: "Room 95."}, {mk.EGO_CONTEXT: "it is $ 95"},
    {"contact": "Is it $ 95?"}, {"contact": "Hello! Is it 95 or 80?"}, {"session": ["$ 95?"]},
], ids=[str(n) for n in range(6)])
def test_a_value_that_was_only_seen_or_asked_about_does_not(known):
    said = {name: known.pop(name) for name in ("contact", "session") if name in known}
    for critique in ("$ 95?", ""):
        ctx = turn(read("x"), reply="Hi, Bia! It is $ 95.", critique=critique, **known)
        assert run(ctx, **said)[1] == f"Hi, Bia!\n\n{READS}"


@pytest.mark.usefixtures("trusting")
def test_a_declared_price_the_reply_lists_is_a_part_and_an_address_is_an_address():
    rules = {mk.PERSONA_RULES: "A day is $ 80. Write to info@example.com."}
    reply = "Hi, Bia! It is $ 80 a day. You asked for 3 days. That is $ 240. Write to info@example.com."
    for found, critique in (("3 days are free", "240 is not shown, info@example.com"), ("x", "")):
        ctx = turn(read(found), reply=reply, critique=critique, **rules)
        assert run(ctx, contact="I want 3 days.") == (False, reply, NOTHING)


def test_a_declared_text_over_the_scan_ceiling_holds_what_was_read_of_it():
    rules = "$ 80 " + "x" * 200 + " $ 95"
    use = spec(reader=reader(source=50))
    for amount, stays in (("$ 80", True), ("$ 95", False)):
        ctx = turn(reply=f"It is {amount}.", critique="80 or 95?", **{mk.PERSONA_RULES: rules})
        assert run(ctx, use)[0] is not stays


class TestANumberConfirmsOnlyANumberOfItsKind:
    """The 10 of a day, of an hour, of a length of time or of a room is no price of $ 10."""

    OTHER_KINDS = ["a turma é em 10/5", "a turma é em 5/10/2031", '{"day": "2031-05-10"}', '{"at": "2031-05-10T09:00:00Z"}',
                   "no dia 10", "on the 10th", "10 de outubro", "October 10, 2031", "el 10 de octubre", "às 10:00", "at 10:30",
                   "a las 10h", "às 10h15", '{"hour": 10}', "das 10 às 12h", "dura 10 dias", "10 minutes", "10 horas", "10%",
                   "10 por cento", "sala 10", "room 10", '{"room": 10, "id": 7}', "10 vagas", "10 seats", '{"seats": 10}',
                   '{"window_days": 10}', "(10) 91234-5678", "http://example.com/a/10", "nas salas 7 e 8, dias 9, 10 e 11",
                   "10/mai", "10 mai", "10-mai", "mai 10", "Oct. 10", "de 10 a 12 de maio", "10 a 12/5", "10-12/5", "9, 10 e 11 de maio", "maio: 9, 10, 11", "sexta, 10", "Fri 10",
                   "el 10", "data: 10", "10-5", "5-10", "10/2031", "between May 9 and 10 May", "#10", "10 km", "nota 10"]
    PRICES = [("A aula custa $ 10.", "pt"), ("The class costs $ 10.", "en"), ("La clase cuesta $ 10.", "es"),
              ("A aula custa dez.", "pt"), ("The class costs ten.", "en"), ("La clase cuesta diez.", "es")]

    @pytest.mark.parametrize("found", OTHER_KINDS)
    def test_another_kind_is_no_price(self, found):
        for claim, _ in self.PRICES:
            ctx = turn(read(found), reply=f"Oi! {claim} Traga argila.", critique="$ 10 is in no result")
            assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}", claim

    @pytest.mark.parametrize("found", ["$ 10", "the fee is 10", '{"amount": 10}', "7 10 12", '{"price_per_hour": 10}', "10\nroom 7",
                                       '{"amount": 10, "room": 3}', "R$ por dia: 10", "10 na sala 3", "on 5/9 it is 10"])
    def test_an_amount_is(self, found):
        for claim, _ in self.PRICES:
            reply = f"Oi! {claim} Traga argila."
            assert run(turn(read(found), reply=reply, critique="$ 10 is in no result")) == (False, reply, NOTHING), claim

    @pytest.mark.parametrize("found,claim", [
        ("5/10/2031", "no dia 5"), ("room 12", "na sala 12"), ("14:30", "at 14:30"), ("10 seats", "com 10 vagas"),
        ("the 5th", "on the 5th"), ('{"room": 12}', "in room 12"), ("sala 12, dia 5", "en la sala 12, el día 5")])
    def test_a_number_that_is_no_price_is_held_as_before(self, found, claim):
        reply = f"Oi! A turma fica {claim}. Traga argila."
        assert run(turn(read(found), reply=reply, critique="12, 5, 14:30 and 10 are wrong")) == (False, reply, NOTHING)

    @pytest.mark.parametrize("found", ["07/08", "2031-08-07", "5/7/2031", "7-10", "às 7:00", "às 14:07", "dias 6, 7 e 8", "de 7 a 12/5", '{"month": 7}', '{"day": 7, "hour": 7, "minute": 7}',
                                       "555-123-0007", "111.222.007-44", 'id="kb:9f1c2b3a-0007-4d5e-8f90-abcdef123456"'])
    def test_nor_is_a_piece_of_a_day_of_an_hour_or_of_a_key_a_count(self, found):
        for claim in ("Restam 7 vagas.", "Fica na sala 7.", "Restam 7.", "There are seven places left.", "Quedan siete plazas.", "São 7-8 alunos."):
            for critique in ("7 is in no result", ""):
                ctx = turn(read(found), reply=f"Oi! {claim} Traga argila.", critique=critique)
                assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}", (claim, critique)

    @pytest.mark.parametrize("found,number", [
        ("São três encontros por semana.", 3), ("Tres encuentros por semana.", 3), ("Three sessions a week.", 3), ("As aulas são duas vezes por semana", 2), ("Two teachers", 2),
        ("Peça com três dias de antecedência", 3), ("three days before", 3), ("O curso dura dois meses", 2), ("São duas horas de aula", 2), ("a two-hour class", 2), ("Turmas de até dez pessoas", 10),
        ("dez por cento de desconto", 10), ("ten percent off", 10), ("Custa dez reais", 10), ("It is $ ten a class", 10), ("Uma dúzia de peças", 12), ("a dozen pieces", 12), ("uma dezena de peças", 10), ("meia hora antes", 30),
        ("the fourth class", 4), ("on the fourth", 4), ("São três\nencontros", 3), ('{"note": "três encontros"}', 3), ("trinta aulas no semestre", 30)])
    def test_a_number_in_words_that_says_what_it_counts_holds_no_other_count(self, found, number):
        claims = [f"Restam {number} vagas.", f"Fica na sala {number}.", f"Restam {number}.", f"Mesa {number}.", f"There are {number} places left.", f"Quedan {number} plazas.",
                  f"São {number} encontros e {number} vagas.", *([] if "reais" in found or "$" in found else [f"A aula custa $ {number}."])]
        for claim, critique in itertools.product(claims, (f"{number} is in no result", "")):
            assert run(turn(read(found), reply=f"Oi! {claim} Traga argila.", critique=critique))[1] == f"Oi! Traga argila.\n\n{READS}", (claim, critique)
            for declared in ({mk.PERSONA_RULES: found}, {mk.PERSONA_RULES: f"{found}. A sala é azul."}):
                assert run(turn(read("x"), reply=f"Oi! {claim} Traga argila.", critique=critique, **declared))[0] is True, (claim, critique)

    @pytest.mark.parametrize("found,claim", [
        ("São três encontros por semana.", "São 3 encontros por semana"), ("São três encontros por semana.", "São três encontros"), ("Temos duas vagas", "Restam 2 vagas"), ("Two places left", "There are 2 places"),
        ("Quedan tres plazas", "Quedan 3 plazas"), ("Uma dúzia de peças", "São 12 peças"), ("doze peças", "Uma dúzia de peças"), ("a dozen pieces", "a dozen pieces"), ("Dez por cento de desconto", "São 10% de desconto"),
        ("três encontros", "São 3 encontros"), ("TRÊS ENCONTROS", "São 3 encontros"), ("Peça com três dias", "Peça com 3 dias"), ("dez reais por pessoa", "São 10 reais"), ("três encontros, duas salas", "São 3 encontros em 2 salas"),
        ("São noventa e cinco.", "São 95"), ("3 encontros", "Restam 3 vagas"), ("três encontros, sala 3", "Restam 3 vagas"), ("São três encontros na sala 3", "Fica na sala 3")])
    def test_and_it_holds_the_same_one(self, found, claim):
        reply = f"Oi! {claim}. Traga argila."
        for critique in ("3, 2, 12, 10, 95, $ 95 and 10% are in no result", ""):
            assert run(turn(read(found), reply=reply, critique=critique)) == (False, reply, NOTHING), critique
            assert run(turn(read("x"), reply=reply, critique=critique, **{mk.PERSONA_RULES: found})) == (False, reply, NOTHING), critique

    def test_the_contact_counts_in_words_too(self):
        for claim, goes in (("São 3 pessoas.", False), ("Restam 3 vagas.", True)):
            ctx = turn(read("x"), reply=f"Oi! {claim} Traga argila.", critique="")
            assert run(ctx, spec(trust_the_contact=True), contact="Somos três pessoas.")[0] is goes, claim

    @pytest.mark.parametrize("claim,found", [
        ("nos dias 5, 6 e 7", "5/8, 6/8 e 7/8"), ("on days 5, 6 and 7", "2031-08-05, 2031-08-06, 2031-08-07"), ("nos dias 5, 6 e 7", '{"days": [5, 6, 7]}'), ("nos dias 5, 6 e 7", '{"dias":["5","6","7"]}'), ("de 5 a 10 de agosto", "2031-08-05 a 2031-08-10"),
        ("das 9 às 18h", "09:00-18:00"), ("entre 9 e 18h", '{"open": "09:00", "close": "18:00"}'), ("from 9 to 5", "09:00-17:00"), ("das 9, na sala do fundo", "9:00"),
        ("das 9 às 12h", '{"hour": 9, "until": "12h"}'), ("em 2031", "5/8/2031"), ("no dia 20", '{"day": 20}'), ("em 08-03", "8/3/2031"), ("on the 5th", "2031-08-05")])
    def test_a_number_its_sentence_has_as_a_day_or_an_hour_is_held_by_one(self, claim, found):
        reply = f"Oi! A turma é {claim}. Traga argila."
        for critique in (f"{claim} is in no result", ""):
            assert run(turn(read(found), reply=reply, critique=critique)) == (False, reply, NOTHING), critique

    @pytest.mark.parametrize("found", ["20 vagas", "$ 20", "às 20h", "sala 20", "20%", "20 dias"])
    def test_a_day_the_judge_refused_is_held_by_a_day(self, found):
        for claim, cited in (("no dia 20", "20/9"), ("on the 20th", "day 20"), ("el día 20", "día 20"), ("em 20-09", "20-09"), ("em 20-09", "20/9"), ("on 20-9", "day 20")):
            ctx = turn(read(found), reply=f"Oi! A turma é {claim}. Traga argila.", critique=f"{cited} is in no result")
            assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}", claim

    @pytest.mark.parametrize("found,price", [("A turma começa dia 20/4/2036.", "$ 2036"), ("It starts on day 20-4-2036.", "$ 2.036,00"), ("Nasceu no dia 20/4/85.", "$ 85")])
    def test_the_year_of_a_date_is_no_price(self, found, price):
        ctx = turn(read(found), reply=f"Oi! Custa {price}. Traga argila.", critique=f"{price} is in no result")
        assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}"

    @pytest.mark.parametrize("claim", ["até 18-10", "de 9-10", "from 18-10 on", "das 9-18h"])
    def test_a_day_written_with_a_dash_is_no_hour(self, claim):
        ctx = turn(read("09:00-18:00"), reply=f"Oi! A turma é {claim}. Traga argila.", critique=f"{claim} is in no result")
        assert run(ctx)[0] is (claim != "das 9-18h")

    @pytest.mark.parametrize("claim", ["5.8.2031", "05.08.2031", "05-08-2031", "5/8/2031"])
    def test_the_stop_after_a_date_is_no_part_of_it(self, claim):
        reply = f"Oi! A turma é em {claim}. Traga argila."
        for critique in (f"The draft says {claim} and no result has it", "5/8/2031 is in no result", ""):
            assert run(turn(read("20 vagas"), reply=reply, critique=critique))[1] == f"Oi! Traga argila.\n\n{READS}", critique
            assert run(turn(read("2031-08-05"), reply=reply, critique=critique)) == (False, reply, NOTHING), critique

    @pytest.mark.parametrize("claim", ["é das 8-10h", "custa $ 8-10", "é para 8-10 alunos", "é na 8-19"])
    def test_what_is_no_day_of_a_month_is_not_the_day_the_judge_refused(self, claim):
        reply = f"Oi! A turma {claim}. Traga argila."
        found = read("aberto das 8h às 10h; $ 8 ou $ 10; 8, 10 e 19")
        assert run(turn(found, reply=reply, critique="day 8 is in no result")) == (False, reply, NOTHING)

    @pytest.mark.parametrize("claim", ["às 12h", "às 12:00", "at 12 p.m.", "ao meio-dia"])
    def test_a_clock_of_twelve_hours_shows_midnight_as_a_12(self, claim):
        reply = f"Oi! A turma é {claim}. Traga argila."
        for found, stays in (("a turma é às 12:00", True), ("a turma é na sala azul", False)):
            assert run(turn(read(found), reply=reply, critique="The draft says 12 a.m., and no result has it"))[0] is not stays

    @pytest.mark.parametrize("claim, goes", [
        ("às 7 da noite", True), ("às 7", True), ("7 pm", True), ("das 7 às 9", True), ("from 7 to 9", True), ("às 19:00", True),
        ("no dia 7/9", False), ("até o dia 7", False), ("para 7 pessoas", False), ("na sala 7", False), ("por R$ 7", False), ("de 7 dias", False)])
    def test_a_refused_hour_is_the_same_one_on_a_clock_of_twelve_and_nothing_else_with_its_number(self, claim, goes):
        reply = f"Oi! A turma é {claim}. Traga argila."
        assert run(turn(read("a turma é na sala azul"), reply=reply, critique="19h is in no result"))[0] is goes
        for critique, of_what in (("The draft says 7 p.m., and no result has it", "an hour"), ("sete da noite não aparece em nenhuma leitura", "an hour"),
                                  ("19h (7 p.m.) is in no result", "an hour"), ("neither 19h nor seven is in a result", "")):            # it writes a 7
            assert run(turn(read("a turma é na sala azul"), reply=reply, critique=critique))[0] is (claim != "no dia 7/9" or not of_what), critique

    @pytest.mark.parametrize("limit", ["Não abrimos no dia 7/9.", "Restam só 7 vagas.", "Só para maiores de 7 anos.", "We are closed on 7/9."])
    def test_a_limit_does_not_go_for_having_the_number_of_a_refused_hour(self, limit):
        ctx = turn(read("a turma é na sala azul"), reply=f"Abrimos todos os dias. {limit} A aula é às 19h.", critique="19h is in no result")
        assert run(ctx)[1] == f"Abrimos todos os dias. {limit}\n\n{READS}"

    @pytest.mark.parametrize("cited", ["July 12", "12 de julho", "19h"])
    @pytest.mark.parametrize("limit", ["Não abrimos no dia 7/9.", "Só para 7 pessoas.", "Só para maiores de 7 anos.", "A taxa é R$ 7."])
    def test_a_number_that_the_critique_does_not_write_speaks_of_no_other_thing(self, limit, cited):
        reply = f"Abrimos todos os dias. {limit} Traga argila."
        for critique, goes in ((f"{cited} is in no result", False), (f"{cited} and seven are in no result", True)):
            assert run(turn(read("a turma é na sala azul"), reply=reply, critique=critique))[0] is goes, critique

    @pytest.mark.parametrize("cited, goes", [
        ("10h", False), ("10:00", False), ("R$ 10", False), ("10%", False), ("10 days", False),
        ("10/9", True), ("10 de setembro", True), ("o dia 10", True), ("the 10th", True), ("10", True), ("ten", True), ("10/5", True)])
    def test_a_date_does_not_go_for_the_number_of_an_hour_or_of_a_price(self, cited, goes):
        reply = "Abrimos todos os dias. Não abrimos no dia 10/9. Traga argila."
        assert run(turn(read("a turma é na sala azul"), reply=reply, critique=f"{cited} is in no result"))[0] is goes

    @pytest.mark.parametrize("cited, goes", [("9 de julho", False), ("July 9", False), ("sete de agosto", False), ("7 da noite", True), ("7h", True),
                                             ("7:00", True), ("at seven", True), ("7", True), ("19", True), ("das 7 às 9h", True)])
    def test_nor_does_an_hour_go_for_a_date_with_no_such_number_in_it(self, cited, goes):
        ctx = turn(read("a turma é na sala azul"), reply="Abrimos todos os dias. Só até as 19h. Traga argila.", critique=f"{cited} is in no result")
        assert ("Só até as 19h." in run(ctx)[1]) is not goes

    def test_the_digits_of_a_random_id_are_no_price(self):
        for price in ("$ 90", "$ 1111", "$ 5"):
            ctx = turn(read('<excerpt id="kb:9f1c2b3a-1111-4d5e-8f90-abcdef123456.1">A turma</excerpt>'), reply=f"Oi! A aula custa {price}.", critique=f"{price}?")
            assert run(ctx)[1] == f"Oi!\n\n{READS}", price

    def test_a_number_the_application_declared_holds_one_with_no_unit(self):
        for rules, stays in (("A turma fica na sala 95.", True), ("A turma é em 9/5.", False)):
            ctx = turn(read("x"), reply="Oi! Fica na sala 95.", critique="95 is in no result", **{mk.PERSONA_RULES: rules})
            assert run(ctx)[0] is not stays

    def test_the_critique_contests_a_number_of_any_kind(self):
        for critique in ("10/5 is not the day", "room 10 is not there", "room ten is not there", "10 de outubro?"):
            ctx = turn(read("x"), reply="Hi! It is $ 10.", critique=critique)
            assert run(ctx)[1] == f"Hi!\n\n{READS}"


# -- however it is written ---------------------------------------------------------------------

@pytest.mark.parametrize("written,cited", [
    ("ninety-five dollars", "$ 95"), ("noventa e cinco reais", "95"), ("$ 95", "ninety-five"),
    ("95%", "$ 95"), ("95 lustra", "95"), ("on the 5th", "5/10"), ("5/10", "the 5th"),
    ("on Friday", "sexta-feira"), ("na sexta", "Friday"), ("tomorrow", "amanhã"), ("em outubro", "October"),
    ("às duas da tarde", "14h"), ("at 2 p.m.", "14:00"), ("at 2", "14:00"), ("at 14:00", "2h"), ("at noon", "12h"),
    ("with Rafaela", "Rafaela"), ("with Rafaela Prado", "'Prado'"), ("in the Vulcano class", "vulcano"),
    ("in the vulcano class", "the Vulcano class"),
])
def test_a_contested_value_goes_however_it_is_written(written, cited):
    ctx = turn(read("rooms 7 and 8"), reply=f"Hi, Bia! The class is {written}. Bring clay.",
               critique=f"The reply says {cited} and no result does")
    assert run(ctx)[1] == f"Hi, Bia! Bring clay.\n\n{READS}"


@pytest.mark.parametrize("written,cited,found", [
    ("ninety-five dollars", "$ 95", "$ 95"), ("$ 95", "95", "noventa e cinco"), ("on the 5th", "5/10", "5/10"),
    ("on Sunday", "domingo", "5/10/2031"), ("em outubro", "October", "5/10"), ("at 2", "14h", "14:00"),
    ("at 2 p.m.", "14:00", "14h"), ("with Rafaela", "Rafaela", "teacher: RAFAELA"), ("tomorrow", "amanhã", "amanhã"),
    ("at 14:30 on 5/10/2031", "14:30, 5/10/2031, 30 and 2031", "2031 5/10/2031 14:30"),
])
def test_a_value_a_read_holds_stays_however_it_is_written(written, cited, found):
    reply = f"Hi, Bia! The class is {written}. Bring clay."
    assert run(turn(read(found), reply=reply, critique=f"{cited} is wrong")) == (False, reply, NOTHING)


def test_an_hour_of_the_night_is_not_the_one_of_the_day():
    ctx = turn(read("it opens at 2:00"), reply="Hi, Bia! It is at 14:00.", critique="14:00?")
    assert run(ctx)[0] is True


class TestAnHourIsTheOneItsSentenceMeans:
    """"9 in the morning" is not 21:00, and "9 at night" is not 09:00, however far the words are."""

    MORNING = ["às {h} da manhã", "às {h}h da manhã", "de manhã, às {h}", "às {h}, de manhã", "pela manhã, às {h}", "às {h} da madrugada", "at {h} a.m.", "at {h} am",
               "at {h} in the morning", "in the morning, at {h}", "a las {h} de la mañana", "por la mañana, a las {h}", "às {h}h", "às {h}:00", "{h}:00", "logo cedo, às {h}"]
    NIGHT = ["às {h} da noite", "às {h}h da noite", "à noite, às {h}", "às {h}h, à noite", "à noite, às {h}:00", "às {h} à noite", "at {h} p.m.", "at {h} at night",
             "tonight at {h}", "in the evening, at {h}", "a las {h} de la noche", "por la noche, a las {h}", "às {h}, no período noturno", "às {h}, à noite"]

    @pytest.mark.parametrize("ways,true", [(MORNING, 0), (NIGHT, 12)], ids=["morning", "night"])
    def test_the_other_half_of_the_day_does_not_hold_it(self, ways, true):
        rng = random.Random(4)
        for way, hour in itertools.product(ways, rng.sample(range(1, 12), 4)):
            reply = f"Oi! A aula é {way.format(h=hour)}. Traga argila."
            for found, stays in ((hour + true, True), (hour + 12 - true, False)):
                for written in (f"{found:02}:00", f"2031-10-05T{found:02}:00:00Z", f"{found}h"):
                    left = run(turn(read(written), reply=reply, critique=f"{hour}h or {hour + 12}:00 is wrong"))[1]
                    assert left == (reply if stays else f"Oi! Traga argila.\n\n{READS}"), (way, hour, written)

    @pytest.mark.parametrize("midnight", ["0h", "0:00", "meia-noite", "midnight", "a medianoche"])
    def test_midnight_is_not_noon(self, midnight):
        reply = f"Oi! Abre {midnight}. Traga argila."
        assert run(turn(read("12:00"), reply=reply, critique="0:00 is wrong"))[1] == f"Oi! Traga argila.\n\n{READS}"
        assert run(turn(read("00:00"), reply=reply, critique="0:00 is wrong"))[0] is False

    @pytest.mark.parametrize("said", ["às 9", "at 9", "a las 9", "às nove e meia", "mañana a las 9", "das 9 da manhã às 5", "das 9 às 8 da noite", "de manhã às 9 e à noite às 8"])
    def test_an_hour_that_may_be_either_is_held_by_either(self, said):
        reply = f"Oi! A aula é {said}. Traga argila."
        for found in ("21:00 21:30 09:00 17:00 20:00",):
            assert run(turn(read(found), reply=reply, critique="9:00, 9:30, 5:00, 8:00 and 20:00 are wrong")) == (False, reply, NOTHING)


@pytest.mark.parametrize("reply,critique", [
    ("Hi! Class is on. Bring clay.", "The class is described in a cold tone"),        # not a name
    ("Hi! Clay for all. The clay is dry.", "Clay is not the subject"),
    ("The kiln is on. It is NOT off.", "It is NOT what was asked"),
    ("Ana. Clay.", "The Reply is cold"), ("R$ is a sign.", "R$ is not said"),
])
def test_a_capital_that_does_not_make_a_name(reply, critique):
    assert run(turn(read("x"), reply=reply, critique=critique)) == (False, reply, NOTHING)


class TestWhatIsANameAndWhatOnlyOpensASentence:
    OPENERS = ("Sua Seu Suas Seus Nossa Nosso Minha Meu Cada Outra Alguma Infelizmente Confirmado Valor Turma Também Porém Entre Sobre Até "
               "Após Durante Temos Your Our My His Her Their Each Another Unfortunately Class However Between After Su Sus Nuestra Mi Otra "
               "Alguna Clase También Hasta Tras Tenemos Ahora Según").split()

    @pytest.mark.parametrize("word", OPENERS)
    def test_a_possessive_and_its_like_are_no_names(self, word):
        reply = f"Oi! {word} aula de argila abre cedo. Traga argila."
        for critique in (f"{word} resposta tem um tom frio.", f"O tom é frio. {word} frase é longa.", f'"{word} aula" sounds cold.'):
            assert run(turn(read("x"), reply=reply, critique=critique)) == (False, reply, NOTHING), critique

    @pytest.mark.parametrize("claim", ["Restam 7 vagas", "Faltam 7 dias", "Vence no dia 7", "Funcionamos até as 7h", "Parcelamos em 7 vezes", "Agendei para o dia 7",
                                       "Remaining: 7 seats", "Lasts 7 days", "Quedan 7 cupos", "Trabajamos hasta las 7h"])
    def test_neither_is_the_verb_of_an_answer_the_judge_quotes(self, claim):
        """A read has the value, so it stays, whatever the judge says of it."""
        reply = f"Oi! {claim}. Traga argila."
        ctx = turn(read("7 vagas, 7 dias, 7 days, dia 7, 7h, 7"), reply=reply, critique=f"The draft says «{claim}», and no result has it")
        assert run(ctx) == (False, reply, NOTHING)

    # Short for something else, or a word of every day: somebody is called by it all the same.
    NAMES = ["Max", "Ed", "Art", "Mar", "Cel", "Clara", "Rosa", "Sol", "Luz", "Flor", "Lima", "Will", "Zé", "D'Ávila", "Ana-Lia", "IARA"]

    @pytest.mark.parametrize("name", NAMES)
    def test_somebody_nobody_read_about_goes(self, name):
        found = "a clara de ovo é rosa; luz do sol e flor do mar, lima; an art book, max 3; it will open"
        for claim in ("A aula é com {}.", "Quem recebe é {}, na porta.", "The class is with {}.", "La clase es con {}."):
            for critique in ("{} não aparece em nenhum resultado", "the reply names {}, which no tool returned", '"{}" is invented'):
                ctx = turn(read(found), reply=f"Oi! {claim.format(name)} Traga argila.", critique=critique.format(name))
                assert run(ctx)[1] in (f"Oi! Traga argila.\n\n{READS}", f"Oi!\n\n{READS}"), (claim, critique)

    @pytest.mark.parametrize("found", ['{"color": "rosa"}', '{"rosa": 3}', "color: rosa", "a cor rosa", "x | rosa | 7"])
    def test_the_same_word_where_it_names_nobody_is_no_source_of_it(self, found):
        ctx = turn(read(found), reply="Oi! A aula é com Rosa. Traga argila.", critique="Rosa is in no result")
        assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}"
        for held in ('{"teacher": "rosa"}', "nome: rosa", "Rosa dá a aula"):
            assert run(turn(read(held), reply="Oi! A aula é com Rosa. Traga argila.", critique="Rosa is in no result"))[0] is False

    def test_what_still_goes_out_a_name_that_is_a_common_word(self):
        """Known, and said in the guide: the word opens the sentence of the reply, and either the critique writes it in
        small letters or both open with it and a read has the word in small letters. And a field of two words."""
        for found, reply, critique in (("a cor rosa", "Rosa dá a aula.", "Rosa is in no result"), ("x", "Rosa dá a aula.", "the name rosa is in no result"),
                                       ('{"color": "rosa escuro"}', "A aula é com Rosa.", "Rosa is in no result")):
            assert run(turn(read(found), reply=reply, critique=critique))[0] is False
        for reply in ("A aula é com Rosa.", "Quem dá a aula é Rosa, sim."):
            assert run(turn(read("a cor rosa"), reply=reply, critique="the name rosa is in no result"))[0] is True

    @pytest.mark.parametrize("found", ['{"teacher": "rosa lemos"}', "teacher: rosa lemos", "teacher=rosa lemos; room=2", "rosa lemos\n7", "Rosa Lemos dá a aula",
                                       "ROSA LEMOS", "x | rosa lemos | 7"])
    def test_somebody_a_read_names_stays(self, found):
        reply = "Oi! A aula é com Rosa Lemos. Traga argila."
        assert run(turn(read(found), reply=reply, critique="Rosa Lemos is in no result")) == (False, reply, NOTHING)

    def test_an_abbreviation_is_no_name_and_neither_is_the_word_of_a_link(self):
        for reply, critique in (("Hi! It is at Av. Azul today.", "Av. X, approx. 3, is not there"), ("Hi! See www.example.com/a now.", "Example is cold"),
                                ("Hi! Write to Ana@example.com now.", "ana@example.com. The tone of Ana is cold")):
            assert run(turn(read("Azul www.example.com/a ana@example.com"), reply=reply, critique=critique)) == (False, reply, NOTHING)


def test_a_name_before_a_full_stop_is_one_and_the_digits_of_a_date_are_not_a_value():
    ctx = turn(read("x"), reply="Hi! Ask Rafaela today. Bring clay.", critique="It names Rafaela. Nobody read it.")
    assert run(ctx)[1] == f"Hi! Bring clay.\n\n{READS}"
    reply = "Hi! It is on 5/10 and on 5/10/2031, at 14:30."
    assert run(turn(read("x"), reply=reply, critique="2031 people and 30 rooms?")) == (False, reply, NOTHING)


def test_a_name_that_opens_both_sentences_may_be_one():
    ctx = turn(read("x"), reply="Hi! Rafaela teaches it. Bring clay.", critique="Rafaela is in no result")
    assert run(ctx)[1] == f"Hi! Bring clay.\n\n{READS}"


def test_a_name_with_a_number_grounds_no_amount():
    ctx = turn(read("x"), reply="Hi! It is $ 95.", critique="$ 95?")
    assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="",
                                       known_names=["Studio 95"]) is True


def test_a_name_the_application_vouches_for_stays():
    reply = "Hi, Bia! The class is $ 95."
    critique = "The reply tells Bia $ 95, which is in no result"
    assert run(turn(read("x"), reply=reply, critique=critique))[1] == READS
    ctx = turn(read("x"), reply=reply, critique=critique)
    assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="",
                                       known_names=["Bia Lemos"]) is True
    assert ctx.superego_result.response == f"Hi, Bia!\n\n{READS}"
    assert run(turn(read("x"), reply=reply, critique=critique), contact="It is Bia.")[1] == READS


def test_the_words_with_a_capital_and_where_one_means_something():
    text = 'Ana came.\nBia left. We saw "Caio" and LIA; Rui, too\nof Vera, with Ana. - Eva 2 Iva'
    assert wh._capitals(text) == {
        "ana": True, "bia": False, "we": False, "caio": True, "lia": False, "rui": False, "vera": True,
        "eva": False, "iva": True}
    assert wh._capitals("") == {} and wh._capitals("        Ana (Bia") == {"ana": False, "bia": True}


def test_the_number_of_a_value_whatever_its_unit():
    d = Decimal
    for key, numbers in [(("date", 5, 10, None), {5}), (("time", 14, 30), {14, 2}), (("time", 12, 0), {12}),
                         (("time", 9, 0), {9}), (("time", 0, 5), {0, 12}), (("unit", d(14), "h"), {14, 2}),
                         (("unit", d(30), "h"), {30}), (("unit", d(14), "d"), {14}), (("unit", d(24), "h"), {24}),
                         (("money", d("-7.5")), {d("7.5")}), (("money", d(14)), {14}), (("money", d("NaN")), set())]:
        assert wh._numbers([key]) == numbers, key


@pytest.mark.parametrize("as_key", [int, str, float], ids=str)
def test_a_grammar_whose_numbers_are_of_another_type_is_not_a_way_out(as_key):
    class Money(type(reader().grammar)):
        def value_keys(self, text):
            return [(key[0], as_key(key[1]), *key[2:]) if key[0] == "money" else key
                    for key in super().value_keys(text)]

    for found, held in (("$ 95", True), ("room 7", False)):
        ctx = turn(read(found), reply="Hi! It is $ 95.", critique="$ 95 is in no result")
        assert run(ctx, spec(reader=reader(grammar=Money())))[0] is not held


def test_what_the_turn_has_to_say_of_a_value():
    known = wh._Known([("It is 14:30 on 5/10/2031, $ 80", True)], spec().reader)
    says = [known.says(literal, key, bare=bare) for literal, key, bare in [
        ("2:30", ("time", 2, 30), False), ("2:00", ("time", 2, 0), False), ("3:30", ("time", 3, 30), False),
        ("80", ("money", Decimal(80)), False), ("30", ("unit", Decimal(30), "d"), False),
        ("80", ("money", Decimal(80)), True), ("2031", ("money", Decimal(2031)), True),
        ("30", ("money", Decimal(30)), True), ("5", ("money", Decimal(5)), True), ("31", ("money", Decimal(31)), True)]]
    assert says == [True, False, False, True, False, True, True, False, False, False]


@pytest.mark.parametrize("ledger", [{"x": 1}, "x", 3, [], [3], None], ids=str)
def test_a_ledger_that_cannot_be_read_does_not_undo_the_reason(ledger):
    ctx = turn(read("x"), reply="Hi! It is $ 95.", critique="$ 95?", **{mk.JUDGE_ATTEMPTS: ledger})
    assert run(ctx)[2] == {"outcome": "rejected_claim_withheld", "withheld": 1}


def test_with_no_reason_to_go_by_a_weekday_is_a_value_and_a_name_is_not():
    reply = "Hello! How are you today? The class is with Rafaela. Kilns open on Friday."
    assert run(turn(read("x"), reply=reply))[1] == f"{reply.partition(' Kilns')[0]}\n\n{READS}"
    assert run(turn(read("on friday"), reply=reply))[0] is False


# -- totals ------------------------------------------------------------------------------------

LISTED = "They are $ 110, $ 270 and $ 330. Adding up:\n"
MANY = "110 270 330 " + " ".join(str(n) for n in range(1001, 1016))


@pytest.mark.parametrize("result", ["110 270 330", MANY], ids=["few", "many"])
def test_a_total_of_the_parts_the_reply_lists_stays(result):
    ctx = turn(read(result), reply=LISTED + "$ 710.", critique="710 is not 110 + 270 + 330")
    assert run(ctx) == (False, LISTED + "$ 710.", NOTHING)


def test_a_total_that_does_not_come_out_goes_with_its_announcement():
    ctx = turn(read(MANY), reply=LISTED + "$ 720.", critique="720 is not 110 + 270 + 330")
    assert run(ctx) == (True, f"They are $ 110, $ 270 and $ 330.\n\n{READS}",
                        {"outcome": "rejected_claim_withheld", "withheld": 1})


def test_a_part_no_read_holds_is_not_a_part():
    ctx = turn(read("50"), reply="A is $ 110 and B is $ 270. Together, $ 380.",
               critique="110, 270 and 380 are in no result")
    assert run(ctx)[1:] == (READS, {"outcome": "rejected_claim_withheld", "withheld": 2})


@pytest.mark.parametrize("reply,left", [
    ("A mensalidade é $ 80. A matrícula é $ 40. O total é $ 120.", "A matrícula é $ 40."), ("The total is $ 120. The class is $ 80. The kit is $ 40.", "The kit is $ 40."),
    ("La clase cuesta $ 80. El material cuesta $ 40. En total son $ 120. Traiga arcilla.", "El material cuesta $ 40. Traiga arcilla."),
    ("The kit is $ 40. The class is $ 80. The oven is $ 10. Altogether, $ 130.", "The kit is $ 40. The oven is $ 10.")])
def test_a_total_goes_with_the_part_the_judge_refused(reply, left):
    ctx = turn(read("40, 10"), reply=f"Oi! {reply}", critique="$ 80 is in no result")
    assert run(ctx)[1:] == (f"Oi! {left}\n\n{READS}", {"outcome": "rejected_claim_withheld", "withheld": 2})
    whole = turn(read("40, 10, 80"), reply=f"Oi! {reply}", critique="$ 80 is in no result")
    assert run(whole) == (False, f"Oi! {reply}", NOTHING)


def test_a_total_under_a_list_goes_with_it_and_one_a_read_holds_stays():
    listed = "- The class: $ 80\n- The kit: $ 40\n\nTotal: $ 120"
    assert run(turn(read("$ 40"), reply=f"Hi!\n\n{listed}", critique="$ 80?"))[1] == f"Hi!\n\n{READS}"
    assert run(turn(read("$ 40, total $ 120"), reply="Hi! The class is $ 80. The kit is $ 40. The total is $ 120.", critique="$ 80?"))[1] == (
        f"Hi! The kit is $ 40. The total is $ 120.\n\n{READS}")


@pytest.mark.parametrize("reply", [
    "A matrícula é 3x de $ 40. O total é $ 120.", "It is 2 classes at $ 40 each. The total is $ 80.", "En total son $ 120. Son 3 cuotas de $ 40.", "- Matrícula: 3x de $ 40\n- Aula: sexta\n\nTotal: $ 120",
    "The class is $ 40. In all, $ 120.", "A aula é $ 40.\n\nTotal: $ 120"])
def test_a_total_goes_with_the_one_price_beside_it(reply):
    for found, left in (("x", READS), ("$ 40", reply)):
        assert run(turn(read(found), reply=f"Oi!\n\n{reply}", critique="$ 40 is in no result"))[1] == f"Oi!\n\n{left}"


def test_CONTROL_a_total_of_something_else_stays():
    for said in ("In all, 6 days.", "The kit is $ 40. In all, 6 days.", "Bring clay. In all, $ 90."):
        ctx = turn(read("$ 40"), reply=f"The class is $ 80. {said}", critique="$ 80 is in no result")
        assert run(ctx)[1] == f"{said}\n\n{READS}", said


def test_a_total_of_what_was_read_stays_with_no_part_listed():
    ctx = turn(read("$ 12, $ 58 and $ 19"), reply="In all, $ 89.", critique="89 is not shown")
    assert run(ctx)[0] is False


@pytest.mark.parametrize("result,reply", [
    ("room 12, day 83", "In all, $ 95."), ("room 12, $ 83", "In all, $ 95."),
    ("12 days, $ 83", "In all, $ 95."), ("room 12, day 83", "Room 12, day 83. In all, $ 95."),
    ("$ 40 and $ 55", "They are $ 40 and $ 55. Room 95."),                    # the total has none
    ("$ 40 and $ 55", "The class is $ 95."),                                  # nobody says it is one
    ("$ 40, $ 55 and $ 7", "In all, $ 95."),                                  # some of the read ones
    ("$ 40, $ 7 and $ 55", "They are $ 40, $ 7 and $ 55. In all, $ 95."),     # not one after the other
    ("9h, 5h", "At 9h and 5h. Until 14h."), ("$ 5 and $ 19", "It is $ 5 and $ 19. Together $ 95."),
], ids=[str(n) for n in range(10)])
def test_numbers_that_only_happen_to_add_up_are_no_total(result, reply):
    ctx = turn(read(result), reply=f"Hello, Bia!\n\n{reply}", critique="95 and 14h are in no result")
    changed, left, _ = run(ctx)
    assert changed and "95" not in left and "14h" not in left


def test_an_amount_times_the_time_the_reply_lists():
    ctx = turn(read("$ 80 an hour, 3h, 2 days"), critique="$ 480 is not shown",
               reply="It is $ 80 an hour. You asked for 3h, on 2 days. That is $ 480.")
    assert run(ctx)[0] is False
    ctx = turn(read("$ 80 an hour, 3h, 2 days"), reply="Hi, Bia! That is $ 480.", critique="$ 480?")
    assert run(ctx)[1] == f"Hi, Bia!\n\n{READS}"


def test_an_announcement_of_what_stays_stays_and_a_colon_inside_is_not_one():
    reply = "The fee is $ 95.\nSee below:\nThe class is on.\nHours: 9 to 5."
    assert run(turn(reply=reply, critique="$ 95?"))[1] == reply.partition("\n")[2]
    assert run(turn(reply="It is $ 95.\nAnd then:", critique="$ 95?"))[1] == NO_READS


@pytest.mark.parametrize("listed", [
    "Cancelled: 14h, 16h.", "Cancelled:\n14h\n16h", "Cancelled:\n14h.\n16h.",
    "Cancelled:\n- 14h\n- 16h", "Cancelled:\n\n- 14h.\n\n- 16h.", "Cancelled:\n\n14h.\n\n16h.",
    "Cancelled:\n\n14h\n\n16h", "These are the cancelled ones.\n1. 14h.\n2. 16h.",
    "The cancelled ones\n\u2022 16h\n\u2022 14h", "Cancelled: 1. 14h 2. 16h. Then none.",
    "Cancelled: The one at 14h. The one at 16h.", "\u274c Cancelled:\n1\ufe0f\u20e3 14h.\n2\ufe0f\u20e3 16h.",
    "**Cancelled:**\n*14h*\n*16h*", "These are off:\n1) 14h;\n2) 16h.",
], ids=[str(n) for n in range(14)])
def test_an_enumeration_goes_whole(listed):
    after = "The kiln of the big room opens early on Friday."
    for contested, other in (("14h", "16h"), ("16h", "14h")):
        ctx = turn(read(f"off: {other}"), reply=f"Hello, Bia!\n\n{listed}\n\n{after}",
                   critique=f"{contested} is in no result")
        assert run(ctx)[1:] == (f"Hello, Bia!\n\n{after}\n\n{READS}",
                                {"outcome": "rejected_claim_withheld", "withheld": 1})


def test_a_list_nothing_contests_stays():
    reply = "The fee is $ 95.\n\nOpen:\n- 14h\n- 16h"
    assert run(turn(read("14h 16h"), reply=reply, critique="$ 95?"))[1] == (
        f"Open:\n- 14h\n- 16h\n\n{READS}")


@pytest.mark.parametrize("before,contested,after", [
    ("The kiln is on.", "The clay class costs $ 95.", "It is on Friday."),
    ("O forno abre.", "A aula de argila custa $ 95.", "É na sexta."),
    ("The kiln is on.", "The class at 14h is off.", "And so is the one of Friday."),
    ("The kiln is on.", "No class at 14h.", "Nor on Friday."),
    ("The kiln is on.", "The blue class costs $ 95.", "The other one is free."),
    ("The kiln is on.", "Is the class $ 95?", "Bring clay."), ("The kiln is on.", "Is it $ 95?", "No!"),
    ("O forno abre.", "A aula custa $ 95.", "Por isso traga argila."),
    ("O forno abre.", "A aula custa $ 95.", "É na sexta. E é no forno. Tem vaga."),
])
def test_what_leaned_on_a_withheld_sentence_goes_with_it(before, contested, after):
    ctx = turn(read("x"), reply=f"{before} {contested} {after} See you soon.",
               critique="$ 95 and 14h are in no result")
    assert run(ctx)[1:] == (f"{before} See you soon.\n\n{READS}",
                            {"outcome": "rejected_claim_withheld", "withheld": 1})


@pytest.mark.parametrize("before,contested", [
    ("You can come on Friday.", "But only if you pay $ 95 first."),
    ("Pode vir na sexta.", "Só se pagar $ 95 antes."), ("The class is on.", "Actually, it is $ 95 a day."),
    ("A sala abre.", "Na verdade, só com $ 95."), ("Is there a class on Friday?", "Yes, for $ 95."),
    ("Shall I book it?", "The class costs $ 95."), ("A aula abre. Mas só na sexta.", "Exceto com $ 95."),
])
def test_what_a_withheld_sentence_was_taking_back_goes_with_it(before, contested):
    ctx = turn(read("x"), reply=f"Hello, Bia! {before} {contested} Bring the dry clay.", critique="$ 95?")
    assert run(ctx)[1:] == (f"Hello, Bia! Bring the dry clay.\n\n{READS}",
                            {"outcome": "rejected_claim_withheld", "withheld": 1})


class TestWhatTheOldRuleTookOutIsNotLeftIn:
    """Four ways a refused value was read as something that needed no source."""

    @pytest.mark.parametrize("found,reply,critique", [
        ("x", "O valor é\n95.", "95 is in no result"), ("x", "The price is\n95.\nBring clay.", "95?"),       # no list number
        ("x", "Leve:\n1. argila\n95. é o valor", "95?"), ("15h", "A aula é às 3:00.", "3:00?"), ("14:30", "It is at 2h30.", "2:30?"),
        ("opens at 20h", "São 8.", "8 is in no result"), ("closes at 14:00", "Total: 2", "2?"), ("fecha às 24:00", "Abre ao meio-dia.", "12:00?")])
    def test_it_goes(self, found, reply, critique):
        changed, left, _ = run(turn(read(found), reply=f"Oi, Bia!\n\n{reply}", critique=critique))
        assert changed and not any(char.isdigit() for char in left)

    @pytest.mark.parametrize("found,reply,critique", [
        ("14:00", "It is at 2.", "2 is wrong"), ("20h", "A aula é às oito.", "8h?"), ("20h", "A aula é às 8 da noite.", "20h?"),
        ("argila", "Leve:\n1. argila\n2. avental", "2 is wrong"), ("22:00", "É às 22:00 na sala.", "15:00 is wrong")])
    def test_what_is_true_stays(self, found, reply, critique):
        assert run(turn(read(found), reply=reply, critique=critique)) == (False, reply, NOTHING)


class TestAValueInWordsIsTheValue:
    """After a refusal "dez reais" and "duzentos" need a source as much as 10 and 200 do."""

    WAYS = [("dez reais", "10"), ("duzentos", "200"), ("ten dollars", "$ 10"), ("two hundred", "$ 200"), ("diez pesos", "10"), ("doscientos", "200"),
            ("doce pesos", "12"), ("once dólares", "$ 11"), ("dois mil e quinhentos", "2500"), ("treinta y dos", "32"), ("uma centena", "100"),
            ("vinte por cento", "20%"), ("às quinze para as duas", "13:45"), ("at a quarter to two", "1:45"), ("a las dos", "14h"),
            ("em cinco de outubro", "5/10"), ("three days", "3 days"), ("com Rafaela", "Rafaela"), ("with Rafaela", "Rafaela")]

    @pytest.mark.parametrize("words,value", WAYS)
    def test_with_no_source_it_goes_and_with_one_it_stays(self, words, value):
        for cited in (words, value):
            for claim in (f"A aula fica {words}.", f"The class is {words}.", f"La clase queda {words}."):
                reply = f"Oi! {claim} Traga argila."
                assert run(turn(read("x 7"), reply=reply, critique=f"{cited} is in no result"))[1] == f"Oi! Traga argila.\n\n{READS}", (claim, cited)
                for found in (words, value):
                    if value not in ("1:45", "14h") or found == value:
                        assert run(turn(read(found), reply=reply, critique=f"{cited} is in no result"))[0] is False, (claim, cited, found)


class TestACutNeverTurnsADenialAround:
    """"There will be no X" is never left as "X"."""

    DENIED = ["Não haverá a Oficina Vulcano, de $ 95.", "There will be no Vulcano class of $ 95.", "No habrá taller Vulcano de $ 95.",
              "Não haverá:\n- Oficina Vulcano, $ 95\n- Oficina Azul", "Cancelled: the Vulcano class, $ 95; the Azul one.",
              "Sin clase:\n\nTaller Vulcano, $ 95.\n\nTaller Azul.", "Não haverá a oficina ($ 95) da Sra. Lima, nem a do Prof. Rui.",
              "Haverá a Oficina Vulcano de $ 95? Não.", "Is there a Vulcano class for $ 95? No, there is not.", "Não haverá em 5/10\n\nOficina Azul"]

    @pytest.mark.parametrize("denied", DENIED)
    def test_it_goes_whole(self, denied):
        for critique in ("$ 95 and 5/10 are in no result", "Vulcano, $ 95 or 5/10?"):
            ctx = turn(read("x"), reply=f"Oi, Bia!\n\n{denied}\n\nTraga a argila bem seca de casa.", critique=critique)
            assert run(ctx)[1] == f"Oi, Bia!\n\nTraga a argila bem seca de casa.\n\n{READS}"


# -- a sentence goes whole or stays whole ------------------------------------------------------

@pytest.mark.parametrize("sentence", [
    "No payment of $ 95 from Mrs. Lima was confirmed.",
    "Nenhum pagamento de $ 95 da Sra. Lima foi confirmado.",
    "The class of $ 95 with Dr. Rui Alves was not opened, e.g. on Friday.",
    "Dona Bia nunca pagou os $ 95 ao Prof. Nunes, p. ex. em maio.",
    "No payment of\n$ 95 was confirmed.", "Nada consta sobre os $ 95 de J. R. Alves.",
    'She said "I never paid. It was $ 95" yesterday.', "(There was no class. It was $ 95.)",
])
def test_no_part_of_a_contested_sentence_is_left(sentence):
    ctx = turn(read("x"), reply=f"Hello! {sentence} Bring the dry pieces.", critique="$ 95?")
    assert run(ctx)[1:] == (f"Hello! Bring the dry pieces.\n\n{READS}",
                            {"outcome": "rejected_claim_withheld", "withheld": 1})


def money(*amounts):
    return [("money", Decimal(amount)) for amount in amounts]


def totals_of(listed, found=(), seen=None):
    """``listed``: passages of ``(key, held)``."""
    return wh._Totals(listed, list(found), seen or {}, reader())


@pytest.mark.parametrize("listed,found,target,derived", [
    ([], [], 5, False), ([5], [5], 5, False), ([2, 3], [], 5, True), ([], [2, 3], 5, True),
    ([2, 3, 4], [], 9, True), ([2, 3, 4], [], 5, False), ([2, 3, 4], [], 7, False),       # some of the parts
    ([2, 3, 4], [], 6, False), ([], [2, 3, 4], 5, False), ([], [2, 3, 4], 9, True),
    ([2, 3], [], 6, False),                            # two amounts make no product
    ([5, 5], [], 10, True), ([5, 5], [], 5, False), ([80, 40, 80], [], 200, True), ([80, 40, 80], [], 120, False),
    ([], [80, 40, 80], 200, True), ([], [80, 40, 80], 120, False),
    (range(1, 102), [], 5151, True), (range(1, 102), [], 3, False),
    ([40, 40, 80], [], 160, True), ([80, 40, 120, 80], [], 200, True),                    # 120: a total the turn holds
    (["9e999990", 7, 11], [], 18, False),              # out of range is no total, and no error
    (["9e999990", "9e999991"], [], "Infinity", False), (["NaN", 2, 3], [], 5, True),
], ids=[str(n) for n in range(24)])
def test_which_totals_the_values_of_one_unit_give(listed, found, target, derived):
    totals = totals_of([[(key, True) for key in money(*listed)] + [(key, False) for key in money(target)]], money(*found))
    assert totals.derives(("money", Decimal(target)), "in all") is derived


def test_the_values_that_were_read_are_added_up_once_however_many_they_are():
    """A turn may read thousands of values, and every other conversation waits while this runs. Eight times as many
    take about eight times as long. Grouped again for each one of them, they would take sixty-four."""
    def least(many):
        found, spent = money(*range(1, many + 1)), []
        for _ in range(3):
            totals = totals_of([], found)
            began = time.process_time()
            assert totals.derives(("money", Decimal(many * (many + 1) // 2)), "in all")
            spent.append(time.process_time() - began)
        return min(spent)
    assert least(8_000) < 30 * least(1_000)


def test_what_counts_as_a_quantity():
    keys = [("money", Decimal(3)), ("date", 5, 10, None), ("time", 9, 30), ("unit", "x", "h"),
            ("pct", Decimal("NaN")), ("unit", Decimal(14), "h"), ("unit", Decimal(30), "h"),
            ("unit", Decimal(3), "d"), ("pct", Decimal(9))]
    assert [wh._quantity(key, reader()) for key in keys] == [
        ("money", 3), None, None, None, None, None, ("unit:h", 30), ("unit:d", 3), ("pct", 9)]


@pytest.mark.parametrize("factors,target,derived", [
    ([("unit", Decimal(3), "h")], 240, True), ([("unit", Decimal(3), "h")], 720, False),
    ([("unit", Decimal(3), "h"), ("unit", Decimal(2), "d")], 480, True),
    ([("unit", Decimal(3), "h"), ("unit", Decimal(2), "d")], 160, True), ([("pct", Decimal(3))], 240, False),
    ([("unit", Decimal(n), "d") for n in range(2, 14)], 1040, True),
    ([("unit", Decimal(n), "d") for n in (*range(2, 14), 17)], 80 * 17, False),    # over the ceiling
    ([("unit", Decimal(n), "d") for n in (2, 3, 4)], 80 * 24, False),               # three times
])
def test_a_product_has_one_amount(factors, target, derived):
    totals = totals_of([[(key, True) for key in (*money(80), *factors)]])
    assert totals.derives(("money", Decimal(target)), "in all") is derived
    assert totals_of([], [*money(80), *factors]).derives(("money", Decimal(target)), "in all") is False


class TestATotalIsTheSumOfAllItsParts:
    """Repeats are parts too, a sum of some of the parts is no total, and none is left when the total goes."""

    ONE = ["São {p}. {t}", "Aula {p}. {t}", "- {l}\n\n{t}", "The parts are {p}. {t}", "Son {p}. {t}", "{p}. {t}"]
    APART = ["A aula é {0}. O kit é {1}. O forno é {2}. {t}", "The class is {0}. The kit is {1}. The kiln is {2}. {t}", "La clase es {0}. El kit es {1}. El horno es {2}. {t}"]
    TOTAL = ["No total, {}.", "Total: {}.", "Fica por {}.", "In all, {}.", "Together it is {}.", "Son {} en total."]

    @staticmethod
    def cases(seed):
        rng = random.Random(seed)
        for _ in range(60):
            a, b = rng.sample(range(11, 400), 2)
            yield rng, [f"$ {a}", f"$ {b}", f"$ {a}"], 2 * a + b, a + b

    def test_a_repeated_part_counts_and_the_sum_of_some_does_not_go_out(self):
        for rng, parts, total, some in self.cases(1):
            said, apart = rng.choice([" + ", ", ", " e ", " and "]).join(parts), rng.random() < .5
            way = rng.choice(self.APART if apart else self.ONE)
            for claimed, true in ((total, True), (some, False), (total + 1, False)):
                t = rng.choice(self.TOTAL).format(f"$ {claimed}")
                reply = "Oi! " + way.format(*parts, p=said, l="\n- ".join(parts), t=t)
                changed, left, _ = run(turn(read("; ".join(parts)), reply=reply, critique=f"{claimed} is not shown"))
                assert (left == reply) if true else (changed and f"$ {claimed}" not in left), reply

    def test_a_price_said_again_is_not_a_second_part(self):
        for claimed, stays in ((160, False), (240, False)):
            reply = f"A aula custa $ 80. Os $ 80 incluem argila. No total, $ {claimed}."
            assert run(turn(read("$ 80"), reply=reply, critique=f"{claimed}?"))[0] is not stays
        for claimed in (120, 200):                         # one part twice, or a price said again: nobody can say
            reply = f"A aula custa $ 80. O kit custa $ 40. O forno custa $ 80. No total, $ {claimed}. Traga argila."
            assert run(turn(read("aula e forno: $ 80; kit: $ 40"), reply=reply, critique=f"{claimed}?"))[1] == f"{reply.partition(' No total')[0]} Traga argila.\n\n{READS}"
        reply = "A aula custa $ 80. O kit custa $ 40. Somando $ 80 e $ 40, fica $ 120."
        assert run(turn(read("$ 80, $ 40"), reply=reply, critique="120?"))[0] is False
        assert run(turn(read("$ 80, $ 40, $ 80"), reply=reply, critique="120?"))[1] == f"A aula custa $ 80. O kit custa $ 40.\n\n{READS}"

    def test_the_same_read_made_twice_is_one(self):
        for claimed, stays in ((120, True), (240, False)):
            ctx = turn(read("$ 80 and $ 40"), read("$ 80 and $ 40"), reply=f"No total, $ {claimed}.", critique=f"{claimed}?")
            assert run(ctx)[0] is not stays

    def test_a_price_that_goes_takes_no_product_with_it(self):
        ctx = turn(read("$ 80 a day, 3 days"), reply="É $ 80 por dia. São 3 days, $ 240. O curso custa $ 500.", critique="500?")
        assert run(ctx)[1] == f"É $ 80 por dia. São 3 days, $ 240.\n\n{READS}"

    def test_when_the_total_goes_no_sum_of_some_of_its_parts_is_left(self):
        for word, end in (("Com o forno, no total,", "Traga argila."), ("In total, with the kiln,", "Bring clay."), ("Con el horno, en total,", "Trae arcilla.")):
            for cited in ("999", "999 and 120"):
                ctx = turn(read("$ 80, $ 40, $ 90"), critique=f"{cited} is not shown", reply=f"São $ 80 e $ 40. Aula e kit dão $ 120. O forno é $ 90. {word} $ 999. {end}")
                assert run(ctx)[1] == f"São $ 80 e $ 40. O forno é $ 90. {end}\n\n{READS}"
        reply = "São $ 80 e $ 40. Aula e kit dão $ 120. O forno é $ 90. Com o forno, no total, $ 210."
        assert run(turn(read("$ 80, $ 40, $ 90"), reply=reply, critique="120 and 210?")) == (False, reply, NOTHING)

    def test_a_group_has_its_total_and_the_next_one_starts_again(self):
        reply = "Opção A: $ 80 e $ 40, total $ 120.\n\nOpção B: $ 90 e $ 40, total $ 130.\n\nOpção C, no total $ 150: $ 70 e $ 80."
        assert run(turn(read("$ 80, $ 40, $ 90, $ 70"), reply=reply, critique="120, 130 and 150?")) == (False, reply, NOTHING)

    def test_a_part_nobody_read_leaves_no_total(self):
        ctx = turn(read("$ 40, $ 80"), reply="A aula é $ 95. O kit é $ 40. O forno é $ 80. No total, $ 120. Traga argila.", critique="95 and 120?")
        assert run(ctx)[1] == f"O kit é $ 40. O forno é $ 80. Traga argila.\n\n{READS}"

    def test_a_long_list_is_added_up_in_time(self):
        reply = " ".join(f"$ {n % 97 + 1} e $ {n}." for n in range(4000)) + " No total, $ 7."
        start = time.process_time()
        run(turn(read(reply), reply=reply, critique="7?"))
        assert time.process_time() - start < 6


# -- addresses ---------------------------------------------------------------------------------

def test_an_address_the_critique_cites_and_no_read_holds_goes():
    critique = "INFO@example.com and http://example.com/a are invented"
    reply = "Hi. Write to info@example.com. See http://example.com/a. Bye."
    assert run(turn(reply=reply, critique=critique))[1] == "Hi. Bye."
    found = read("info@example.com, http://example.com/A")
    assert run(turn(found, reply=reply, critique=critique))[0] is False


@pytest.mark.parametrize("text,found", [
    ("a.b+c@example.com, (http://example.com/q?r=1).",
     {"a.b+c@example.com", "example.com/q?r=1"}),
    ("http://ana@example.com/z", {"ana@example.com/z"}),
    ("..ana@example.com..", {"ana@example.com"}), (".ana@example.com", {"ana@example.com"}),
    ("-_ana@example.com", {"_ana@example.com"}),
    ("@example.com", set()), ("..@example.com", set()), ("ana@x", set()),
    ("ana@@example.com bo@example.com", {"bo@example.com"}),
    ("a@example.com--.@example.com", {"a@example.com", "--.@example.com"}),
    ("a@example.com@example.com", {"a@example.com"}),
    ("a@example.c@example.com", {"a@example.c"}),
    ("http://a http://b c@example.com", {"a", "b", "c@example.com"}), ("", set()),
], ids=lambda value: value if isinstance(value, str) else str(len(value)))
def test_the_addresses_of_a_text(text, found):
    assert wh._addresses(text) == found


class TestAnHourAndADateAreOneValueHoweverTheyAreWritten:
    """"14:30h", "14:30:00" and the time of an ISO date are 14:30, in the reply and in the read."""

    HOURS = ["14:30h", "14:30 h", "14:30hs", "14h30", "14h30min", "14:30", "14:30:00", "2:30 p.m.", "14.30h", "14 h 30 min"]
    DATES = ["2031-10-05", "05/10/2031", "5 de outubro de 2031", "October 5, 2031", "5 de octubre de 2031", "2031-10-05T14:30:00Z",
             "2031-10-05T14:30:00.000-03:00", "2031-10-05 14:30", "5.10.2031", "20311005T143000Z"]
    SAID = ["A turma é {}", "The class is at {}", "La clase es a las {}"]

    @pytest.mark.parametrize("found", [*HOURS, *DATES[5:8], DATES[9], '{"start": "2031-10-05T14:30:00Z", "n": 3}'])
    def test_a_true_hour_stays(self, found):
        for hour, said, cited in itertools.product(self.HOURS, self.SAID, ["14:30", "14:30h", "2031-10-05T14:30:00Z"]):
            reply = f"Oi! {said.format(hour)}. Traga argila."
            assert run(turn(read(found), reply=reply, critique=f"{cited} is wrong")) == (False, reply, NOTHING), (hour, cited)

    @pytest.mark.parametrize("found", DATES)
    def test_a_true_date_stays(self, found):
        for day, said, cited in itertools.product(self.DATES[:5] + ["5/10"], self.SAID, ["5/10/2031", "2031-10-05T09:00:00Z"]):
            reply = f"Oi! {said.format(day)}. Traga argila."
            assert run(turn(read(found), reply=reply, critique=f"{cited} is wrong")) == (False, reply, NOTHING), (day, cited)

    @pytest.mark.parametrize("found", ["15:30h", "2031-10-06T14:00:00Z", "30 h", "14 days", "2031-10-05T09:00:00-14:30", "x"])
    def test_a_false_one_goes(self, found):
        for hour, said, cited in itertools.product(self.HOURS, self.SAID, ["14:30", "14:30h", "2031-10-05T14:30:00Z"]):
            ctx = turn(read(found), reply=f"Oi! {said.format(hour)}, sim. Traga argila.", critique=f"{cited} is wrong")
            assert run(ctx)[1] == f"Oi! Traga argila.\n\n{READS}", (hour, cited)


class TestALinkIsALinkWhereverItIs:
    """Between quotes, in brackets, in JSON, in emphasis, and with or without its scheme."""

    WAYS = ['"{}"', "'{}'", "“{}”", "«{}»", "<{}>", "({})", "[{}]", "{{{}}}", "`{}`", "**{}**", "_{}_", "*{}*", "{}/", "{}.",
            "[aqui]({})", '{{"url": "{}", "n": 1}}', '{{"url":"{}","n":1}}', "{}, ok", "{}…", "{}\n", "{}!"]
    LINKS = ["http://example.com/pay", "https://www.example.com/pay", "www.example.com/pay", "example.com/pay",
             "HTTPS://Example.com/pay", "http:\\/\\/example.com\\/pay", "exam\u200bple.com/pay"]
    CLAIMS = ["Pague em {}", "Pay at {}", "Paga en {}"]

    @pytest.mark.parametrize("way", WAYS)
    def test_one_nobody_read_goes(self, way):
        for link, claim, cited in itertools.product(self.LINKS, self.CLAIMS, ["http://example.com/pay", '"example.com"']):
            ctx = turn(read("http://example.com/other"), critique=f"{cited} is in no result",
                       reply=f"Oi!\n\n{claim.format(way.format(link))}\n\nTraga argila.")
            assert run(ctx)[1] == f"Oi!\n\nTraga argila.\n\n{READS}", (link, claim, cited)

    @pytest.mark.parametrize("way", WAYS)
    def test_one_a_read_holds_stays(self, way):
        for link, claim in itertools.product(self.LINKS, self.CLAIMS):
            for reply, found in ((claim.format(way.format(link)), "http://example.com/pay"),
                                 (claim.format("http://example.com/pay"), way.format(link))):
                ctx = turn(read(found), reply=reply, critique="http://example.com/pay is in no result")
                assert run(ctx) == (False, reply, NOTHING), (reply, found)

    @pytest.mark.parametrize("critique", ["$ 95 is in no result", "o tom é frio", ""])
    def test_a_link_a_write_answered_with_stays_and_one_it_was_given_does_not(self, critique):
        for said in ("A sala está pronta: {}", "The room is ready: {}", "La sala está lista: {}"):
            reply = said.format("https://example.com/room/abc")
            for result, given, stays in (('{"link": "https:\\/\\/example.com\\/room\\/abc"}', "x", True), ("example.com/room/abc", "https://example.com/room/abc", False),
                                         ("done", "https://example.com/room/abc", False), ("https://example.com/room", "x", False)):
                assert run(turn(write(result, link=given), reply=reply, critique=critique))[1] == (reply if stays else NO_READS), (result, given)
            assert run(turn(write("https://example.com/room/abc", ok=False), reply=reply, critique=critique))[1] == NO_READS

    def test_what_a_write_answered_with_holds_no_value(self):
        ctx = turn(write("booked for $ 95: example.com/a", id=7), reply="Hi! It is $ 95. See example.com/a now.", critique="$ 95 is in no result")
        assert run(ctx)[1] == "Hi! See example.com/a now."

    @pytest.mark.parametrize("critique", ["http://example.com/pay is wrong", "example.com é o site certo", "$ 95 is in no result", "o tom é frio", "The answer is cold."])
    def test_a_false_one_goes_whatever_the_judge_cited(self, critique):
        rng, sites = random.Random(6), ["example.org", "www.example.net/a", "http://pay.example.com", "https://example.com/other", "wa.me/5511", "http://example.test/x?y=1", "example.cloud/pay"]
        for claim, way in itertools.product(self.CLAIMS, self.WAYS):
            false = claim.format(way.format(rng.choice(sites)))
            reply = f"Oi!\n\nUse http://example.com/pay hoje.\n\n{false}\n\nTraga argila."
            assert run(turn(read("http://example.com/pay"), reply=reply, critique=critique))[1] == f"Oi!\n\nUse http://example.com/pay hoje.\n\nTraga argila.\n\n{READS}", false

    @pytest.mark.parametrize("key", ["ana@example.com", "(11) 97000-1111", "111.222.333-44", "0a1b2c3d-1111-2222-3333-0a1b2c3d4e5f"])
    def test_and_so_does_a_false_payment_key(self, key):
        for critique, claim in itertools.product(["info@example.com is right", "$ 95 is wrong", "o tom é frio"], ["A chave Pix é {}.", "Transfer it to {}.", "La clave es {}."]):
            ctx = turn(read("pix: info@example.com"), reply=f"Oi! Pague com info@example.com hoje. {claim.format(key)} Traga argila.", critique=critique)
            assert run(ctx, contact=key)[1] == f"Oi! Pague com info@example.com hoje. Traga argila.\n\n{READS}", claim

    @pytest.mark.parametrize("text", ["Fim.Me avise.", "Traga argila.de casa.", "Veja o arquivo.pdf.", "Versão 1.2.3.",
                                      "S.A. é uma sigla.", "Foi ontem.it", "e.g. this"])
    def test_a_word_with_a_dot_is_no_link(self, text):
        assert wh._addresses(text) == set()

    @pytest.mark.parametrize("text,found", [("wa.me/5511", "wa.me/5511"), ("oficina.example.com.br", "oficina.example.com.br"),
                                            ("example.com/a?x=1&amp;y=2", "example.com/a?x=1&y=2"), ("(example.com)", "example.com")])
    def test_one_with_no_scheme(self, text, found):
        assert wh._addresses(f"veja {text}, ok") == {found}

    def test_the_site_of_an_address(self):
        assert [wh._host(a) for a in ("example.com/a/b", "ana@example.com", "example.com?x=1", "example.com#z", "ana@example.com/z@y")] == [
            "example.com", "example.com", "example.com", "example.com", "y"]


def test_a_long_run_of_letters_is_read_once():
    for text, found in [("a." * 100_000 + " x@", 0), ("a.a-" * 50_000, 0), ("www." * 50_000, 1), ("http://" * 30_000, 1),
                        ("example.com/" * 20_000, 1), ("a" * 200_000, 0), ("-a" * 100_000 + ".com", 0)]:
        start = time.process_time()
        assert len(wh._addresses(text)) == found
        assert time.process_time() - start < 2


# -- when it does not act ----------------------------------------------------------------------

def test_a_reply_the_judge_approved_is_left_alone():
    ctx = turn(reply="It is $ 95.", critique="$ 95?")
    ctx.metadata[mk.JUDGE_VERDICT] = {"approved": True}
    assert run(ctx) == (False, "It is $ 95.", None)


def test_a_reply_another_rule_wrote_is_not_read():
    ctx = turn(reply="It is $ 95.", critique="$ 95?")
    assert run(ctx, already_replaced=True) == (False, "It is $ 95.", None)
    assert run(ctx, already_replaced="false")[0] is True


def test_a_turn_with_no_reply_of_its_own_is_not_read():
    blocked = turn(reply="It is $ 95.", critique="$ 95?")
    blocked.superego_result.blocked = True
    empty = turn(reply=" ", critique="$ 95?")
    none = turn(critique="$ 95?")
    none.superego_result = None
    for ctx in (blocked, empty, none, object()):
        assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="") is False
        assert wh.EXHAUSTION_RETENTION_KEY not in getattr(ctx, "metadata", {})


# -- when nobody can say what was contested ----------------------------------------------------

UNJUDGED = {"outcome": "unjudged_value_withheld", "withheld": 1}
MIXED = "Hello, Bia! Class is on 5/10.\n1. Clay.\n2. Glazes.\n\nThe fee is $ 95."


def unjudged(verdict=None, critique="$ 7?", **metadata):
    ctx = turn(read("5/10"), reply=MIXED, critique=critique, **metadata)
    ctx.metadata.update(metadata)
    ctx.metadata[mk.JUDGE_VERDICT] = verdict or {"approved": False}
    return ctx


@pytest.mark.parametrize("ctx", [
    unjudged(**{mk.JUDGE_ATTEMPTS: [{"verdict_read": "boolean"}, {"verdict_read": "call_failed"}]}),
    unjudged(**{mk.JUDGE_ATTEMPTS: [{"verdict_read": "unparseable"}]}),
    unjudged(**{mk.JUDGE_ATTEMPTS: [{"verdict_read": "boolean", "repairs": ["default:critique"]}]}),
    unjudged(critique=" "), unjudged(**{mk.VOICE_CORRECTION: "$ 7?"}), unjudged(**{mk.VOICE_CORRECTION: {}}),
], ids=["did not answer", "could not be read", "no reason", "blank", "not a record", "empty record"])
def test_with_no_reason_to_go_by_every_value_no_read_holds_is_contested(ctx):
    for trust in (False, True):                           # a judge that was asked and did not say
        ctx.superego_result.response = MIXED
        changed, reply, stamp = run(ctx, spec(trust_unjudged=trust))
        assert changed and stamp == UNJUDGED and wh.withheld_this_turn(ctx.metadata)
        assert reply == f"{MIXED.partition('The fee')[0].strip()}\n\n{READS}"


@pytest.mark.parametrize("verdict", [{"approved": None}, {"x": 1}, "no", {"approved": 0}, {"approved": 1},
                                     {"approved": "true"}], ids=str)
def test_a_turn_with_no_verdict_is_not_an_approved_one(verdict):
    assert run(unjudged(verdict))[2] == UNJUDGED
    for trust, acts in ((True, False), ("yes", True), (1, True), (None, True)):
        assert run(unjudged(verdict), spec(trust_unjudged=trust))[0] is acts
    never = unjudged()
    del never.metadata[mk.JUDGE_VERDICT]
    assert run(never)[2] == UNJUDGED


def test_a_rejection_the_judge_gave_is_read_as_before():
    ctx = unjudged(**{mk.JUDGE_ATTEMPTS: [{"verdict_read": "call_failed"},
                                          {"verdict_read": "boolean", "repairs": ["fence_or_think_stripped"]}]})
    assert run(ctx) == (False, MIXED, NOTHING)
    for ledger in ("x", [], ["x"], [{}], [{"repairs": "x"}]):
        assert run(unjudged(**{mk.JUDGE_ATTEMPTS: ledger}))[2] == NOTHING


def test_an_address_nobody_read_goes_with_no_reason_to_go_by():
    ctx = turn(read("info@example.com"), critique="",
               reply="Hi, Bia! Write to info@example.com. See http://example.com/x. Bring clay.")
    assert run(ctx)[1] == f"Hi, Bia! Write to info@example.com. Bring clay.\n\n{READS}"


def test_a_reply_with_no_value_needs_no_verdict():
    ctx = turn(reply="Hello, Bia! How can I help you?")
    assert run(ctx) == (False, "Hello, Bia! How can I help you?", NOTHING)


# -- when the check cannot be made --------------------------------------------------------------

UNCHECKED = {"outcome": "unchecked_reply_withheld", "withheld": None}


@pytest.mark.parametrize("changes", [{"reader": reader(as_money=broken)}, {"executions": broken},
                                     {"max_chars": 12}], ids=["reader", "executions", "too long"])
def test_an_unchecked_reply_is_withheld_whole(changes, caplog):
    caplog.set_level(logging.DEBUG)
    ctx = turn(read("7"), reply="Hi. It is $ 95.", critique="95?")
    changed, reply, stamp = run(ctx, spec(**changes))
    assert changed and stamp == UNCHECKED and wh.withheld_this_turn(ctx.metadata)
    assert reply == (NO_READS if "executions" in changes else READS)
    assert "secret" not in caplog.text and "withheld_check_failed error=" in caplog.text
    left = turn(read("7"), reply="Hi. It is $ 95.", critique="95?")
    assert run(left, spec(ship_unchecked=True, **changes)) == (False, "Hi. It is $ 95.", None)


def test_the_ceiling_is_on_the_three_texts_together():
    for ceiling, outcome in ((4 + 11 + 3, "nothing_withheld"), (4 + 11 + 2, UNCHECKED["outcome"])):
        ctx = turn(read("6/10"), reply="It is $ 95.", critique="95")
        ctx.metadata[mk.VOICE_CORRECTION] = {"reason": "no."}
        assert run(ctx, spec(max_chars=ceiling))[2]["outcome"] == outcome


@pytest.mark.parametrize("value", [1, "true", None], ids=str)
def test_only_a_literal_true_ships_it(value):
    ctx = turn(reply="It is $ 95.", critique="$ 95?")
    assert run(ctx, spec(executions=broken, ship_unchecked=value))[1] == NO_READS


@pytest.mark.parametrize("changes", [{"max_chars": 0}, {"max_chars": float("inf")},
                                     {"note_after_reads": " "}, {"note_without_reads": None}], ids=str)
def test_a_spec_that_could_end_in_silence_is_refused(changes):
    with pytest.raises(ValueError):
        spec(**changes)


def test_the_counter_is_called_and_never_costs_the_reply(caplog):
    seen = []
    ctx = turn(reply="Hi. It is $ 95.", critique="$ 95?")
    run(ctx, record_net=lambda c, name: seen.append((c is ctx, name)))
    run(turn(reply="It is $ 95.", critique="$ 95?"), spec(executions=broken),
        record_net=lambda c, name: seen.append(name))
    assert seen == [(True, "rejected_claim_withheld"), "unchecked_reply_withheld"]
    assert run(turn(reply="It is $ 95.", critique="$ 95?"), record_net=broken)[1] == NO_READS
    assert "net_counter_failed error=RuntimeError" in caplog.text and "secret" not in caplog.text


@pytest.mark.parametrize("raw,section", [
    (None, {}), ({"outcome": "x", "withheld": 1}, {}),
    ({"outcome": "rejected_claim_withheld", "withheld": 0},
     {"outcome": "rejected_claim_withheld", "withheld": 0}),
    ({"outcome": "nothing_withheld", "withheld": "3"}, {"outcome": "nothing_withheld", "withheld": None}),
    ({"outcome": "nothing_withheld", "withheld": -1}, {"outcome": "nothing_withheld", "withheld": None}),
    ({"outcome": "nothing_withheld"}, {"outcome": "nothing_withheld", "withheld": None}),
    ({"outcome": "nothing_withheld", "withheld": 3, "text": "x"},
     {"outcome": "nothing_withheld", "withheld": 3}),
], ids=str)
def test_the_stored_record_is_coerced(raw, section):
    assert wh.retention_trace_section(raw) == section
    assert wh.withheld_this_turn({wh.EXHAUSTION_RETENTION_KEY: raw}) is False
    assert wh.withheld_this_turn(None) is False


@pytest.mark.parametrize("count", [True, None, "3", 2], ids=str)
def test_a_count_that_cannot_be_read_does_not_deny_the_outcome(count):
    for outcome in ("rejected_claim_withheld", "unjudged_value_withheld", "unchecked_reply_withheld"):
        raw = {"outcome": outcome, "withheld": count}
        assert wh.retention_trace_section(raw)["withheld"] == (2 if count == 2 else None)
        assert wh.withheld_this_turn({wh.EXHAUSTION_RETENTION_KEY: raw}) is True


# -- what is logged ------------------------------------------------------------------------------

@pytest.mark.parametrize("critique,changes,message", [
    ("95?", {}, "rejected_claim_withheld withheld=2 judged=True"),
    (None, {}, "rejected_claim_withheld withheld=2 judged=False"),
    ("95?", {"max_chars": 12}, "withheld_check_failed error=_TooLong"),
    ("95?", {"executions": broken}, "withheld_check_failed error=RuntimeError"),
    ("nothing", {}, None),
])
def test_no_log_line_carries_a_word_of_the_turn(critique, changes, message, caplog):
    caplog.set_level(logging.DEBUG)
    plant = "zanzibar"
    ctx = turn(read(f"{plant} 7", tool=plant, where=plant), said=f"{plant}?",
               reply=f"Hi {plant}. It is $ 95. Pay 95 to {plant}.",
               critique=critique and f"{critique} {plant}", **{mk.EGO_CONTEXT: plant})
    wh.withhold_rejected_claims(ctx, spec(**changes), already_replaced=False, contact=plant,
                                session=[plant], known_names=[plant], record_net=broken)
    ours = [r for r in caplog.records if r.name == "cogno_soma.reply.withheld"]
    assert [r.getMessage() for r in ours] == ([message] if message else [])
    for line in caplog.records:
        assert plant not in repr(vars(line)) and "secret" not in repr(vars(line))
        assert line.exc_info is None and line.stack_info is None


# -- what counts as evidence ---------------------------------------------------------------------

@pytest.mark.parametrize("changes,found", [
    ({}, "$ 95"), ({"ok": False}, ""), ({"ok": 1}, ""), ({"ok": None}, ""), ({"side_effect": True}, ""),
    ({"side_effect": 1}, "$ 95"), ({"tool_mutating": True}, ""), ({"tool_mutating": None}, "$ 95"),
    ({"result": None}, ""), ({"result": ""}, ""), ({"result": 95}, "95"),
], ids=str)
def test_only_a_read_that_succeeded_is_evidence(changes, found):
    call = SimpleNamespace(**{"ok": True, "side_effect": False, "result": "$ 95", **changes})
    assert wh._read_evidence(None, lambda ctx: [call]) == found
    assert wh._read_evidence(None, lambda ctx: [call, SimpleNamespace(ok=True, result="x")]) == (
        f"{found}\nx" if found else "x")
    assert wh._read_evidence(None, lambda ctx: [SimpleNamespace(result="x")]) == ""


@pytest.mark.parametrize("text,at,start,span", [
    ("ana@example.com", 3, 0, (0, 15)), ("ana@example.com", 3, 1, None), ("ana@example.com", 3, 3, None),
    ("+ana@example.com", 4, 0, (1, 16)), ("+@example.com", 1, 0, None), ("a+@example.com", 2, 0, (0, 14)),
    ("ana@", 3, 0, None), ("ana", -1, 0, None), ("a ana@example.com x", 5, 0, (2, 17)),
])
def test_the_span_of_an_address(text, at, start, span):
    assert wh._email_at(text, at, start) == span


def test_where_a_word_begins_and_ends():
    assert [wh._boundary("a_1 é.", i) for i in range(7)] == [True, False, False, True, True, True, False]
    assert wh._word("ab", -1) is False and wh._word("ab", 2) is False and wh._word("ab", 1) is True
