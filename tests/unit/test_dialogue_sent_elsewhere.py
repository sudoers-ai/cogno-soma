"""Does a reply send the person somewhere else: the orders, the places, the names, and everything that
has the same words and sends nobody away. The agents, the shops and the people are invented."""

from __future__ import annotations

import pytest

from cogno_soma.dialogue import sent_elsewhere as s
from tests.unit._dialogue import NAN, fold

#: The other agents of an invented application.
AGENTS = ("Juno", "Tia Cecília", "Tesouraria")


def sends(text, others=AGENTS, *, group_words=()):
    return s.sends_elsewhere(text, others, fold=fold, group_words=group_words)


SENDS = [
    # an order, with a private place
    "Me escreva no privado.", "Oi! Se quer ver isso, me chama no particular.",
    "Por favor, me chama no pv.", "Manda a foto no meu privado.", "Pode me chamar no direct.",
    "Você pode mandar o recibo no privado?", "Mande uma mensagem privada.", "Usa o privado.",
    "Para isso, use o seu privado.", "Message me in private.", "Please send me a direct message.",
    "DM me and we will see.", "Let\u2019s talk in private.", "Text me by dm.", "Use the private chat.",
    "Write to me privately.", "Escríbeme por privado.", "Mándame un mensaje privado.",
    # what the two do together
    "Vamos seguir no privado?", "A gente conversa no privado.", "Podemos continuar no privado.",
    # the only place there is
    "Essa conta eu só mostro no privado.", "Pedido assim, somente no particular.", "I can do it only in private.",
    "Ese saldo solo lo miro en privado.",
    # a group
    "Envie a foto no grupo.", "Pergunte no grupo da oficina.", "No grupo, poste a foto.",
    "Você precisa postar isso no grupo.", "Leve essa dúvida para o grupo.", "Post it in the group.",
    "Ask in the study group.", "Share it on our main group.", "You should post it to the WhatsApp group.",
    "Pregunta en el grupo.", "Envie no grupo de alunos.", "Poste no grupão.",
    # another agent, by an order or as who does it
    "Fale com a Juno.", "Procure a tia cecilia.", "Peça à Tesouraria.", "You should ask Juno.",
    "Habla con Juno.", "Quem cuida disso é a Juno.", "Quem pode te ajudar é a Tia Cecília.",
    "Isso é com a Juno.", "A Juno pode te ajudar.", "Juno handles that.",
    "Vou te passar para a Juno.", "I will transfer you to Juno.", "Juno se encarga de eso.",
    # one sentence of several is enough, and a denial is of its own clause
    "Entendi. Me escreva no privado. Até já!", "Não consigo ver isso aqui, me escreva no privado."]

STAYS = [
    # it already happened
    "Te mandei o recibo no privado.", "Já respondi no privado.", "Seu código está no privado.",
    "I sent you the receipt in private.", "Te escribí por privado.", "A foto chegou no grupo.",
    "Vi sua pergunta no grupo.", "Juno answered you already.", "Já falei com a Juno.",
    "No privado te mandei o código, confira.", "Escreva o código que mandei no privado.",
    "Mande a foto, o recibo chegou no grupo.", "Post the photo, the receipt was sent in private.",
    # somebody else does it, or the one who speaks
    "A equipe manda no privado.", "Vou te enviar no privado.", "Eu te respondo no privado.",
    "Posso te escrever no privado?", "I will send it in private.", "The team will write in private.",
    "A equipe pode mandar no privado.", "The team can message in private.",
    # it is denied
    "Não precisa me chamar no privado.", "Você não precisa publicar no grupo.", "Evite postar no grupo.",
    "No need to message me in private.", "Don't post it in the group.", "Don\u2019t use the private chat.",
    "No me escribas por privado.", "Não use o privado.", "A Juno não cuida disso.",
    "Não vou te passar para a Juno.",
    # the place is this one
    "Mande aqui no privado.", "Escreva aqui no grupo.", "Post it here in the group.",
    "Pode mandar no privado aqui.",
    # a group of a computer
    "Deixe o usuário no grupo docker.", "Encerre tudo e envie SIGTERM ao grupo de processos.",
    "Send the signal to the process group.",
    # courtesy, thanks, quotations
    "Pronto. Qualquer dúvida, me escreva no privado.", "Done. Any other questions, message me in private.",
    "Listo. Cualquier duda, escríbeme por privado.", "Obrigado por postar no grupo!",
    "Você disse «me escreva no privado».", "You wrote \"message me in private\".",
    "Li \u201cme escreva no privado\u201d e parei.",
    # the same words, about something else
    "O repositório fica privado.", "Os avisos ficam no grupo.", "Sou o Teo, e a Juno trabalha comigo.",
    "Envie a foto e eu confiro.", "Your post in the group helped a lot.", "Não ajudo com esse assunto."]


@pytest.mark.parametrize("reply", SENDS)
def test_a_reply_that_sends_the_person_away(reply):
    assert sends(reply) is True


@pytest.mark.parametrize("reply", STAYS)
def test_a_reply_that_does_not(reply):
    assert sends(reply) is False


@pytest.mark.parametrize("reply", ["", None, 7, NAN, b"no privado", "...", "\n\n", "no privado", "Juno"], ids=repr)
def test_nothing_is_read_into_an_empty_reply_or_a_bare_name(reply):
    assert sends(reply) is False


@pytest.mark.parametrize("reply, expected", [
    # who is told to do it, and by which word of the sentence
    ("No fim mande a foto no privado.", True), ("A equipe pede que você poste no grupo.", True),
    ("Vou mandar no privado.", False), ("Talvez te mande no privado.", False),
    ("Aqui não, me escreva no privado.", True), ("Don't just ask in the group.", False),
    ("Envie a sua pergunta no grupo.", True), ("Escreva hoje mesmo, a equipe vai postar no grupo.", False),
    ("Escreva o que pensa no grupo.", True), ("Escreva o código que vale no grupo.", False),
    ("You can dm me.", True), ("You can dm the winner of the quiz.", False),
    # the place before the order: at the start, with nothing that already happened
    ("No grupo, escreva o título em negrito.", True),
    ("A regra é a mesma no grupo, escreva o título em negrito.", False),
    ("Postei no grupo, escreva agora o título.", False), ("No grupo já respondi, escreva agora o título.", False),
    # how many words from the place, or from the name
    (f"Escreva {'bem ' * 11}no grupo.", True), (f"Escreva {'bem ' * 12}no grupo.", False),
    (f"No grupo, {'bem ' * 5}cedo, escreva.", False), (f"No grupo, {'bem ' * 4}cedo, escreva.", True),
    ("Fale isso hoje com Juno.", True), ("Fale isso hoje mesmo com Juno.", False),
    ("Só a conta dela no privado.", True), ("Só a conta nova dela no privado.", False),
    ("Não é só no privado.", False), ("Combinamos que é com a Juno.", False)])
def test_how_near_a_word_is_read_and_whose_it_is(reply, expected):
    """Two sentences with almost the same words, on the two sides of one line of the rule."""
    assert sends(reply) is expected


def test_an_agent_is_only_one_by_the_names_given():
    assert sends("Fale com a Juno.", ()) is False
    assert sends("Fale com a Juno.", ("Teo",)) is False
    assert sends("FALE COM A JUNO", ("juno",)) is True
    assert sends("Fale com a Junoteca.") is False
    assert sends("Fale com a Bo.", ("Bo",)) is True
    # what names nobody: nothing, a letter, a text in the place of a list, no list
    for nobody in ((None, "", " ", "J", "!!"), "Juno", None, 7):
        assert sends("Fale com a Juno.", nobody) is False, nobody
        assert sends("Fale com J", nobody) is False, nobody


def test_a_name_is_words_and_never_a_pattern():
    assert sends("Fale com a Juno.", (".*", "J.no", "(")) is False
    assert sends("Fale com o R2 D2.", ("R2-D2",)) is True


# ── the words of a community for its room ──────────────────────────────────────────────────

def test_the_word_a_community_has_for_its_room_is_its_own():
    """The same engine, two communities: each one's word is read for it, and for nobody else."""
    chess, choir = "Post it in the gambit group.", "Post it in the alto group."
    assert (sends(chess), sends(choir)) == (False, False)
    assert (sends(chess, group_words=("Gambit",)), sends(choir, group_words=("Gambit",))) == (True, False)
    assert (sends(chess, group_words={"álto"}), sends(choir, group_words={"álto"})) == (False, True)
    # beside the words everybody uses, and with them
    assert sends("Ask in the main gambit group.", group_words=("gambit",)) is True
    assert sends("Ask in the group.", group_words=("gambit",)) is True
    # one after the other, when the name of the room has two words
    assert sends("Ask in the blue-owl group.", group_words=("blue", "owl")) is True


@pytest.mark.parametrize("reply, word", [
    ("Poste no grupo de leitura.", "leitura"), ("Publica eso en el grupo de lectura.", "lectura"),
    ("Mande a foto no nosso grupo de costura!", "Costura")])
def test_the_word_of_a_room_is_read_after_group_too(reply, word):
    """Without it «grupo de …» may be of a computer, and is not read as a room."""
    assert (sends(reply), sends(reply, group_words=(word,)), sends(reply, group_words=("gambit",))) == (
        False, True, False)
    # the whole word, and no other after it
    assert sends("Envie o sinal ao grupo de leituras.", group_words=("leitura",)) is False
    assert sends("Adicione a conta no grupo de administradores.", group_words=(word,)) is False


def test_a_community_takes_the_word_of_no_other_with_it():
    assert sends("Post it in the gambit group.", group_words=("gambit",)) is True
    assert sends("Post it in the gambit group.") is False


@pytest.mark.parametrize("left_out", ["others", "fold", "group_words"])
def test_what_is_of_one_community_is_asked_for(left_out):
    """Left out in silence, each of them would turn a "yes" into a "no"."""
    given = dict(others=AGENTS, fold=fold, group_words=("gambit",))
    assert s.sends_elsewhere("Post it in the gambit group.", **given) is True
    del given[left_out]
    with pytest.raises(TypeError, match=left_out):
        s.sends_elsewhere("Post it in the gambit group.", **given)


@pytest.mark.parametrize("words", ["gambit", ("blue owl",), ("",), ("!",), ("ok", "a-b"), (None,), None, 7], ids=repr)
@pytest.mark.parametrize("reply", ["", "Post it in the group."])
def test_a_word_that_could_never_match_is_refused_where_it_is_written(words, reply):
    with pytest.raises(ValueError, match="group_words"):
        sends(reply, group_words=words)


# ── how much is read ───────────────────────────────────────────────────────────────────────

def test_a_long_reply_is_read_up_to_the_limit():
    order = " Me escreva no privado"
    assert sends("a" * (s.MAX_CHARS - len(order)) + order) is True
    assert sends("a" * (s.MAX_CHARS - len(order) + 1) + order) is False         # without its last letter
    assert sends("a" * s.MAX_CHARS + order) is False


@pytest.mark.parametrize("piece", ["no grupo ", "me escreva ", "use o ", "«", "Juno ", "no ", ", - (", "in the class "])
def test_a_reply_made_to_be_slow_is_read_a_bounded_number_of_times(piece, monkeypatch):
    """The work is counted, never timed: how many times the rule asks whether a word is an order."""
    asked = 0
    orders = s._Sentence.orders

    def counted(self, i):
        nonlocal asked
        asked += 1
        return orders(self, i)
    monkeypatch.setattr(s._Sentence, "orders", counted)
    sends(piece * 10_000)
    assert asked <= s.MAX_CHARS * 7


def test_the_fold_is_the_callers():
    def bare(text, *, punctuation=False, apostrophes=False):
        return text
    assert s.sends_elsewhere("me escreva no privado", (), fold=bare, group_words=()) is True
    assert s.sends_elsewhere("ME ESCREVA NO PRIVADO", (), fold=bare, group_words=()) is False
