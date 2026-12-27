"""Where a reply may be cut: only where a sentence surely ends."""

from __future__ import annotations

import itertools
import time

import pytest

from cogno_soma.reply import withheld as wh
from cogno_soma.reply._passages import is_marker, passages, without_numbering
from cogno_soma.reply._references import leans, narrows, with_what_goes
from tests.unit._reply_fakes import read, turn
from tests.unit.test_reply_withheld import READS, run


def cut(text):
    parts = passages(text)
    assert "".join(passage + space for passage, space in parts) == text
    return [passage for passage, _ in parts]


@pytest.mark.parametrize("text", [
    "No fee of Mrs. Lima was paid.", "O Prof. Rui não vem.", "Fale com a Sra.\nLima hoje.",
    "Ask J. R. Alves about it.", "It opens at 7 p.m. On Friday it does not.",
    "Bring clay, e.g. Red clay.", "Na R. das Flores, n. 5.", "It is $ 1.200,00 now.",
    "See vol. 3 and fig. 2.", "Ask Xprt. Lima about it.", "Fale com o Zeb. Nunes amanhã.",
    "It opened. and closed.", "He said \"no. It is not\" twice.", "(No. It is not.)",
    "It costs 95. 20 people came.", "One line\nand another", "Olá, Bia,\n\nnão há aula.",
    "2. Kilns are off.", "Off: The blue one. The red one.", "Off:\nBlue.\nRed.", "Off:\n\nBlue.\n\nRed.",
    "We have 1. Clay 2. Glazes. All dry.", "These are off.\n- Blue.\n- Red.\n\n- Green.",
    "Off:\n\nblue clay for the kiln\n\nThe red one of the big old room", "a) Blue. b) Red.\nc) Green.",
    "Well . Then", "It is ready… or not.", "«Não. Hoje não.»",
], ids=str)
def test_a_boundary_that_is_not_sure_is_not_one(text):
    assert cut(text) == [text]


@pytest.mark.parametrize("text,parts", [
    ("Hi! It is on. Is it? Yes… Bye.", ["Hi!", "It is on.", "Is it?", "Yes…", "Bye."]),
    ("It is $ 95. Bring clay.", ["It is $ 95.", "Bring clay."]),
    ("It costs 95€. Bring clay.", ["It costs 95€.", "Bring clay."]),
    ("See http://example.com/a. Bye.", ["See http://example.com/a.", "Bye."]),
    ("Write to info@example.com. Bye.", ["Write to info@example.com.", "Bye."]),
    ("**Hi.** *Bring clay.*", ["**Hi.**", "*Bring clay.*"]),
    ("Oi! 😊 Traga argila.", ["Oi!", "😊 Traga argila."]),
    ("Is it :( Now it is. Bye.", ["Is it :( Now it is.", "Bye."]),
    ("One day.\n14h is full.", ["One day.", "14h is full."]),
    ("A heading\n\nThe class is on", ["A heading", "The class is on"]),
    ('An odd " mark\n\nOne. Two.', ['An odd " mark', "One.", "Two."]),
    ("Off: Blue. Green.\nBring clay.", ["Off: Blue. Green.", "Bring clay."]),
    ("Off:\n- Blue\n- Red\n\nBring clay.", ["Off:\n- Blue\n- Red", "Bring clay."]),
    ("Off:\nBlue.\n\nNow bring the clay of the kiln.", ["Off:\nBlue.", "Now bring the clay of the kiln."]),
    ("Hi. We have 1. Clay 2. Glazes.\nBring it.", ["Hi. We have 1. Clay 2. Glazes.", "Bring it."]),
    ("Room 1. Bring clay.", ["Room 1.", "Bring clay."]),
    ("\n Hi.\n", ["", "Hi."]), ("", []), ("  ", [""]),
    ("Good morning!\n\n- Blue\n- Red", ["Good morning!", "- Blue\n- Red"]),
    ("Bom dia, Bia!\n\n1. Azul\n2. Verde", ["Bom dia, Bia!", "1. Azul\n2. Verde"]),
    ("¡Buenos días!\n\n• Azul\n• Verde", ["¡Buenos días!", "• Azul\n• Verde"]),
], ids=str)
def test_a_boundary_that_is_sure(text, parts):
    assert cut(text) == parts


@pytest.mark.parametrize("text", [
    "Good morning!\n- Blue\n- Red", "These classes are off today!\n\n- Blue\n- Red", "Off:\n\n- Blue\n- Red",
], ids=str)
def test_what_is_no_greeting_before_a_list_still_announces_it(text):
    assert cut(text) == [text]


def test_a_date_or_an_hour_before_a_dot_is_a_word_of_its_own():
    for text, first in (("Aula em 3/10. 5/10 é feriado.", "Aula em 3/10."), ("Class on 3/10/2031. 5/10 is a holiday.", "Class on 3/10/2031."),
                        ("La clase es a las 14:30. 5/10 es feriado.", "La clase es a las 14:30."), ("Abre às 9h30. 5 vagas.", "Abre às 9h30.")):
        assert cut(text) == [first, text[len(first) + 1:]]
    for whole in ("Custa 3.10. 5 vieram.", "É no bloco 3/x. 5 vagas."):                    # a number and a code are not
        assert cut(whole) == [whole]


def test_two_letters_with_a_capital_may_still_be_a_title():
    for whole in ("Fale com o Mo. Nunes amanhã.", "Ask Ze. Lima about it.", "Habla con Lu. Prado hoy."):
        assert cut(whole) == [whole]
    assert cut("Fale com a Bia. Traga argila.") == ["Fale com a Bia.", "Traga argila."]


@pytest.mark.parametrize("asked", ["Quer uma vaga?", "Shall we go?", "¿Vamos hoy?"])
def test_a_question_is_no_item_of_a_list(asked):
    assert cut(f"Off:\n\nblue clay\n\n{asked}") == ["Off:\n\nblue clay", asked]


def test_the_marks_of_a_list():
    assert [w for w in ("-", "•", "2.", "12)", "b)", "(b)", "1\ufe0f\u20e3", "20", "123.", "ab)", "x")
            if is_marker(w)] == ["-", "•", "2.", "12)", "b)", "(b)", "1\ufe0f\u20e3"]


def test_the_numbers_of_a_list_are_no_values():
    assert without_numbering("Off:\n 1. 14h\n2) 16. h\n3\ufe0f\u20e3 x\n- 7") == "Off:\n14h\n16. h\nx\n- 7"
    assert without_numbering("Off: 1. 14h 2. 16h") == "Off: 14h 16h" and without_numbering("") == ""
    assert without_numbering("Room 12. Then 95.") == "Room 12. Then 95."
    assert without_numbering("It is\n95.") == "It is\n95." and without_numbering("1. a\n3. b\n2. c") == "a\n3. b\nc"
    assert without_numbering("2. b\n1.\n1. a\n2. b") == "2. b\n1.\na\nb"
    assert without_numbering("x 1. b\n- 2 c\n1. a b\n\n2. c d") == "x 1. b\n- 2 c\na b\n\nc d"


@pytest.mark.parametrize("text", ["a" * 200_000 + "-.", ". " * 50_000, "\n" * 100_000, "1. " * 40_000,
                                  "(" * 100_000, ":(" * 50_000, ".!" * 90_000, " " * 200_000],
                         ids=[str(n) for n in range(8)])
def test_a_long_text_is_read_once(text):
    start = time.process_time()
    cut(text)
    assert time.process_time() - start < 2


@pytest.mark.parametrize("passage,leaning,narrowing", [
    ("It is on.", True, False), ("«Ela vem.»", True, False), ("Tem vaga.", True, False),
    ("But it is on.", True, True), ("Só na sexta.", True, True), ("Unless you pay.", True, True),
    ("Se chover.", False, True), ("Once you pay.", False, True), ("Falta o sinal.", False, True), ("Queda una parte.", False, True),
    ("O sinal está pendente.", False, True), ("Half is still due.", False, True), ("La seña está pendiente.", False, True),
    ("As soon as you pay.", False, True), ("En cuanto pagues.", False, True), ("Assim que pagar.", True, True), ("Solo el viernes.", False, True),
    ("No, not today.", True, True), ("Não.", True, True), ("No class today.", False, False),
    ("Não há aula.", False, False), ("Na verdade há aula.", False, True), ("Por isso venha.", True, False),
    ("Por favor, venha.", False, False), ("The other one is on.", True, False),
    ("The kiln is on the other side.", False, False), ("Clay for all.", False, False), ("...", False, False),
    ("", False, False),
], ids=str)
def test_the_sentences_that_need_another(passage, leaning, narrowing):
    assert (leans(passage), narrows(passage)) == (leaning, narrowing)


def test_what_goes_with_what_goes():
    def goes(*parts):
        return with_what_goes([p.strip("!") for p in parts], [p.endswith("!") for p in parts])
    assert goes("Clay.", "Kiln.!", "It is on.", "And so.", "Clay.") == [False, True, True, True, False]
    assert goes("Clay.", "Kiln.", "But no.", "But yes.!", "Clay.") == [False, True, True, True, False]
    assert goes("Clay.", "It is on.", "Clay.") == [False] * 3 and goes() == []
    assert goes("Is it?", "Kiln.!", "Clay.") == [True, True, False]
    assert goes("Is it?!", "Kiln.", "Clay.") == [True, True, False]


# -- the property: what stays is whole sentences --------------------------------------------------

WHO = ("Mrs. Lima", "Dr. Rui Alves", "a Sra. Nunes", "o Prof. Zeca", "J. R. Alves", "Cap. Vera", "Bia",
       "Eng. Ivo", "Srta. Lia", "Exmo. Sr. Caio")
WHEN = ("at 10 a.m. sharp", "p. ex. em maio", "on 5/10", "for $ 1.200,00", "às 14:30", "no. 7",
        "n. 12, bl. 3", "approx. 3 days")
NEGATED = ("No payment from {who} {when} was confirmed{value}.",
           "Nenhum pagamento de {who} {when} foi confirmado{value}.",
           "The class of {who} {when} was not opened{value}!",
           "{who} nunca veio {when}{value}.", "Seguimos sem resposta de {who} {when}{value}.")


def test_what_is_left_is_whole_sentences_and_no_negation_is_lost():
    count = 0
    for who, when, form, place in itertools.product(WHO, WHEN, NEGATED, range(3)):
        sentences = [form.format(who=who, when=when, value=""), "Tragam argila de casa.",
                     form.format(who="Mrs. Prado", when="hoje", value="")]
        sentences[place] = form.format(who=who, when=when, value=" ($ 95)")
        sentences = [s[0].upper() + s[1:] for s in sentences]
        ctx = turn(read("x"), reply=" ".join(sentences), critique="$ 95 is in no result")
        changed, reply, stamp = run(ctx)
        left = " ".join(s for n, s in enumerate(sentences) if n != place)
        assert changed and stamp["withheld"] == 1 and reply == f"{left}\n\n{READS}"
        count += 1
    assert count == 1200 and wh.withheld_this_turn(ctx.metadata)


@pytest.mark.parametrize("text,count", [
    ("O forno é novo. 5/10 é feriado.", 2), ("Come today. 14h is free.", 2), ("Fica no unid. 5 agora.", 1), ("Fica em http://a.b/x. 5 vagas.", 1), ("É na rua. 5 vagas.", 2), ("É no nu. 5 vagas.", 1), ("São 1.250. 20 vieram.", 1), ("Veja o loc. 5 agora.", 1),
    ("São 95. 20 vieram.", 1), ("Custa dez. Traga argila.", 2), ("It costs ten. Bring clay.", 2), ("We are sold out. Bring clay.", 2),
    ("Sim. Traga argila.", 2), ("Fale com a Ana. Traga argila.", 2), ("Fale com o Igor. Traga argila.", 1),
    ("Fale com o Xisto. Traga argila.", 2), ("Fica na bldg. Azul agora. Traga argila.", 2),
    ("Itens:\n\num\n\nTraga a argila seca agora.", 1),
    ("Itens:\n\num\n\nTraga a argila bem seca agora.", 2),
], ids=str)
def test_where_a_short_word_and_a_short_paragraph_end(text, count):
    assert len(passages(text)) == count
