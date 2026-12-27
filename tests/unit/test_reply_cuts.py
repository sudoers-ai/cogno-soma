"""The public door to the cuts: what it exports, and what each name answers."""

from __future__ import annotations

import time

import pytest

from cogno_soma.reply import _passages, _references, cuts
from cogno_soma.reply.cuts import announces, names_a_day, only_courtesy, passages, with_what_goes, without_numbering

COURTESY = frozenset("bom dia obrigada obrigado pela atencao um abraco ate logo tudo bem thanks thank you for your time gracias por".split())


def closes(question):
    return any(more in question.lower() for more in ("algo mais", "anything else", "algo más"))


def courtesy(text, **changes):
    return only_courtesy(text, **{"courtesy_words": COURTESY, "closing_question": closes, **changes})


def test_it_exports_its_list_and_each_one_says_what_it_does():
    assert sorted(cuts.__all__) == ["announces", "names_a_day", "only_courtesy", "passages", "with_what_goes", "without_numbering"]
    public = {name for name in vars(cuts) if not name.startswith("_")} - {"annotations"}
    assert public == set(cuts.__all__)
    for name in cuts.__all__:
        assert getattr(cuts, name) is getattr(_passages, name, None) or getattr(cuts, name) is getattr(_references, name)
        assert len(getattr(cuts, name).__doc__) > 80 and f"``{name}``" in cuts.__doc__


def test_a_claim_leaves_a_reply_with_what_leans_on_it():
    reply = "Good morning!\n\n5/10 is a holiday. We do not open that day. The kiln is new."
    pieces = passages(reply)
    texts = [text for text, _space in pieces]
    gone = with_what_goes(texts, ["5/10" in text for text in texts])
    assert "".join(text + space for (text, space), out in zip(pieces, gone) if not out) == "Good morning!\n\nThe kiln is new."
    assert without_numbering("1. Blue\n2. Red") == "Blue\nRed"


@pytest.mark.parametrize("text,answer", [
    ("Abrimos na sexta-feira.", True), ("Come on Monday.", True), ("Ven el jueves.", True), ("Em outubro.", True), ("We open in May.", True),
    ("Hoje não.", True), ("See you tomorrow.", True), ("5/10 é feriado.", False), ("You may come.", False), ("May I call you?", False), ("Abre às 14h.", False), ("", False),
], ids=str)
def test_a_day_with_no_digits(text, answer):
    assert names_a_day(text) is answer


@pytest.mark.parametrize("cry", ["Prontinho!", "Tudo certo!", "Feito.", "Pronto, Bia!", "All done!", "Done.", "¡Todo listo!", "Hecho."])
def test_the_cry_that_goes_with_news(cry):
    assert announces(cry)


@pytest.mark.parametrize("other", ["Bom dia!", "Good morning, Bia!", "¡Gracias!", "Pronto?", "All 3 done!", "Feito hoje!", "O forno é novo.",
                                   "Tudo certo com o forno, Bia!", "", "...", "5/10!"], ids=str)
def test_what_is_no_cry(other):
    assert announces(other) is False


@pytest.mark.parametrize("left", ["", "  ", "Bom dia!", "Bom dia, Bia.", "Olá, Bia! 😊", "Sim!", "Com certeza!", "Combinado.", "Obrigada pela atenção.", "Good morning, Bia!",
                                  "Thank you for your time.", "Oi! Posso ajudar em algo mais?", "Hi! Anything else?", "¡Hola! ¿Algo más?", "Um abraço!", "¡Gracias por tu atención!"], ids=str)
def test_what_is_left_answers_nobody(left):
    assert courtesy(left, courtesy_words=COURTESY | {"tu"}) is True


@pytest.mark.parametrize("left", ["Abrimos às 9h.", "Bom dia! A sala é a azul.", "Qual horário prefere?", "Which room?", "Com a Bia.", "5/10", "Temos vaga.", "Bom, o curso é o de torno.",
                                  "Não encontrei esse nome.", "The room is upstairs.", "Hay cupo.", "Bom dia, Bia Lima 7!"], ids=str)
def test_what_is_left_is_an_answer(left):
    assert courtesy(left) is False


OFFERS = ["Qualquer dúvida, é só chamar.", "Qualquer coisa, me avise!", "Se precisar de mais alguma coisa, estou à disposição.", "Caso precise de algo, estou por aqui.",
          "Se tiver outra dúvida, me avise.", "Quando quiser, é só chamar.", "Fico à disposição para ajudar.", "Estamos aqui para ajudar.", "Let me know if you need anything.",
          "Feel free to reach out.", "I am happy to help.", "Cualquier duda, me dices.", "Si necesitas algo, me dices.", "Estamos a tu disposición."]


@pytest.mark.parametrize("offer", OFFERS)
def test_an_offer_of_help_with_no_question_mark(offer):
    assert courtesy(offer, offer_is_courtesy=True) is True
    assert courtesy(f"Bom dia, Bia! {offer} Obrigada!", offer_is_courtesy=True) is True
    assert courtesy(offer) is False and courtesy(offer, offer_is_courtesy=False) is False         # only for who asks for it


@pytest.mark.parametrize("fact", ["A aula é às 9h.", "O forno é novo.", "The room is upstairs.", "Hay cupo."])
@pytest.mark.parametrize("offer", OFFERS[::4])
def test_an_offer_beside_a_fact_leaves_the_fact(fact, offer):
    assert courtesy(f"{fact} {offer}", offer_is_courtesy=True) is False
    assert courtesy(f"{offer} {fact}", offer_is_courtesy=True) is False


@pytest.mark.parametrize("content", [
    "Qualquer dúvida, é só chamar na sexta.", "Se precisar, estou aqui amanhã.", "Let me know by Friday.", "Cualquier duda, el lunes te digo.",     # a day
    "Qualquer dúvida, é só chamar às 14h.", "Se precisar remarcar, avise com 24 horas de antecedência.",                                            # a figure
    "Se precisar de nota fiscal, custa $ 5.", "Se precisar de avental, temos na loja.", "Se quiser, posso marcar.", "Estamos aqui na Rua das Flores.",
    "Atendemos por aqui.", "A chave fica à disposição na portaria.", "If you need clay, we sell it.", "Si traes arcilla, avisa en la puerta."], ids=str)
def test_what_only_looks_like_an_offer(content):
    assert courtesy(content, offer_is_courtesy=True) is False


@pytest.mark.parametrize("known_limit", ["Feel free to bring a friend.", "Se quiser cancelar, avise a secretaria.", "Qualquer dúvida, é só chamar, já avisei a equipe."])
def test_what_an_offer_says_besides_is_lost_with_it(known_limit):
    """As the docstring says. The answer replaces a text, and lets none out."""
    assert courtesy(known_limit, offer_is_courtesy=True) is True and courtesy(known_limit) is False


def test_the_words_of_courtesy_and_the_closing_question_are_the_callers():
    asked = []
    assert courtesy("Um abraço.") and not courtesy("Um abraço.", courtesy_words=())
    assert not courtesy("Bom dia! Algo mais?", closing_question=lambda text: asked.append(text) or False)
    assert asked == ["Algo mais?"]
    for missing in ("courtesy_words", "closing_question"):
        with pytest.raises(TypeError):
            only_courtesy("Oi!", **{k: v for k, v in {"courtesy_words": COURTESY, "closing_question": closes}.items() if k != missing})


@pytest.mark.parametrize("parts", [[], [""], ["", ""], ["\n"], ["Oi!"], ["Não."], ["Mas não."], ["Falta pagar $ 95."] * 200, ["Não abrimos."] * 200, ["Que bom!"] * 200,
                                   ["", "Vaga garantida.", "", "Se pagar.", "Não!", "?"] * 34], ids=lambda parts: f"{len(parts)}-{(parts or [''])[-1]}")
def test_nothing_raises(parts):
    for at in range(0, len(parts), 37):
        gone = [n == at for n in range(len(parts))]
        out = with_what_goes(parts, gone)
        assert len(out) == len(parts) and out[at] and all(isinstance(one, bool) for one in out) and gone.count(True) == 1
    text = "\n\n".join(parts)
    assert "".join(a + b for a, b in passages(text)) == text
    for part in (*parts[:6], text):
        assert isinstance(without_numbering(part), str) and {type(names_a_day(part)), type(announces(part)), type(courtesy(part))} == {bool}


@pytest.mark.parametrize("sentence", ["Que bom! ", "Vaga garantida. Falta pagar $ 95. ", "Mas só se pagar. ", "Não abrimos. ", "Seu recado foi enviado. ", "Sim! ",
                                      "Se precisar, é só chamar. ", "Se precisar chamar "])
def test_a_long_reply_is_read_in_time(sentence):
    def spent(chars):
        text = (sentence * chars)[:chars]
        start = time.process_time()
        texts = [part for part, _space in passages(text)]
        with_what_goes(texts, [n == len(texts) - 1 for n in range(len(texts))])
        for part in (*texts, text):
            announces(part)
            courtesy(part, offer_is_courtesy=True)
        return time.process_time() - start

    # Against itself, and never against the clock: four times the reply may cost four times the time.
    spent(1500)
    short = min(spent(6000), spent(6000))
    assert spent(24_000) < 8 * short + 0.5
