"""The author's own words go out in a held message, and only while it is held."""

from __future__ import annotations

import logging
import re
import time
from types import SimpleNamespace

import pytest

from cogno_soma.reply import dictated as dt
from tests.unit._reply_fakes import Facts, broken, fold, urls_in, word_diff

RULES = dt.HeldText(facts=Facts(), host_composed=("rendered",), word_diff=word_diff, fold=fold,
                    urls_in=urls_in)
TEXT = "Pessoal, o forno novo chega na quarta às 15h e a queima começa logo depois do almoço."
DRIFT = TEXT.replace("chega", "chegará")
SAID = "Manda no grupo esta mensagem:\n" + TEXT


def call(text, tool="post_note", argument="message", **more):
    return SimpleNamespace(tool=tool, arguments={argument: text, **more})


def long_text(words):
    """That many different words, none of them a value."""
    return " ".join("p" + "".join(chr(97 + n // 26 ** k % 26) for k in range(3))
                    for n in range(words))


def restore(calls, said=SAID, confirmed=False, sender_label="", rules=RULES):
    return dt.restore_in_calls(calls, said, rules=rules, confirmed=confirmed,
                               sender_label=sender_label)


# -- which text was dictated ---------------------------------------------------------------------

@pytest.mark.parametrize("said,span", [
    (SAID, TEXT),
    ("Envie o aviso:\n\n  linha um\n\n- item\n", "linha um\n\n- item"),       # blank lines stay
    ("Manda no grupo «a queima é na quarta»", "a queima é na quarta"),
    ("Manda “a queima é na quarta” no grupo", "a queima é na quarta"),
    ("Manda «tragam as peças»", "tragam as peças"),
    ('Manda "a queima é na quarta" e "a queima é na quarta"', "a queima é na quarta"),
    ('Manda a mensagem:\nLeiam "o guia do forno" hoje', 'Leiam "o guia do forno" hoje'),
    ("Manda a mensagem:\nO forno chega, mas só na quarta", "O forno chega, mas só na quarta"),
    ("Manda que a queima é na quarta", None),                                 # nothing dictated
    ("Manda às 10:\na queima é na quarta", None),                             # an hour's colon
    ("Vou explicar:\na queima é na quarta", None),                            # no text named
    ('Manda "o forno"', None),                                                # two words
    ('Manda "a queima é na quarta" ou "a queima é na quinta"', None),         # two candidates
    ("Resuma o texto:\na queima é na quarta", None),
    ('Manda "a queima é na quarta" mas troca o dia', None),
    ('Manda o recado\n"a queima é na quarta"\nmas troca o dia', None),
    ("Manda a mensagem:\n  ", None), ("", None), (None, None),
], ids=str)
def test_the_one_text_the_author_dictated(said, span):
    assert dt.dictated_span(said) == span


def test_an_order_inside_the_quotes_belongs_to_the_text():
    assert dt.dictated_span("Manda o recado\n«corrige a ficha até quarta»") == "corrige a ficha até quarta"


@pytest.mark.parametrize("said,asks", [
    ("Manda o mesmo recado, mas na quinta", True), ("Traduz e manda", True),
    ("Diga que o forno chegou", True), ("Manda no grupo", False), (None, False),
], ids=str)
def test_a_request_that_changes_the_text(said, asks):
    assert dt.requests_a_change(said) is asks


# -- the near copy ---------------------------------------------------------------------------------

def test_a_drifted_message_goes_out_in_the_authors_words(caplog):
    one, other = call(DRIFT, group="Forno"), call("outra coisa qualquer")
    assert restore([one, other]) == ["post_note"]
    assert one.arguments == {"message": TEXT, "group": "Forno"}
    assert other.arguments == {"message": "outra coisa qualquer"} and not caplog.records


@pytest.mark.parametrize("confirmed", [True, None, 0, "", "no"], ids=repr)
def test_nothing_is_rewritten_unless_nobody_confirmed_it(confirmed):
    held = call(DRIFT)
    assert restore([held], confirmed=confirmed) == [] and held.arguments == {"message": DRIFT}


@pytest.mark.parametrize("tool,argument", [("remind", "message"), ("mail", "rendered"),
                                           ("unknown", "message")])
def test_only_a_text_for_a_third_party_that_you_did_not_compose(tool, argument):
    held = call(DRIFT, tool=tool, argument=argument)
    assert restore([held]) == [] and held.arguments == {argument: DRIFT}


def test_a_tool_that_only_nearly_says_third_party_is_not_one():
    class Vague(Facts):
        def third_party(self, tool):
            return "yes"
    rules = dt.HeldText(facts=Vague(), host_composed=(), word_diff=word_diff, fold=fold,
                        urls_in=urls_in)
    assert restore([call(DRIFT)], rules=rules) == []


@pytest.mark.parametrize("held", [
    SimpleNamespace(tool="post_note", arguments=None), SimpleNamespace(tool="post_note"),
    call(None), call(5), call("  "), call(TEXT),
], ids=["none", "missing", "no text", "number", "blank", "already the same"])
def test_a_call_with_nothing_to_compare_is_left_alone(held):
    assert restore([held]) == []


WORDS = "um dois três quatro cinco seis sete oito nove dez onze doze"


@pytest.mark.parametrize("model,author,near", [
    (WORDS, WORDS, False),                                                    # no difference
    (WORDS.replace(" ", "\n"), WORDS, True),                                  # white space only
    (WORDS.replace("seis", "meia"), WORDS, True),
    (WORDS.replace("dois três", "x y").replace("nove dez", "z w"), WORDS, True),    # small swaps
    (WORDS.replace("dois três quatro", "x y z"), WORDS, False),               # one longer swap
    (WORDS.replace("seis", "quarta"), WORDS, True),                           # ratio above the first
    (WORDS.replace("dois três", "x y").replace("nove", "quarta"), WORDS, False),    # a value moved
    (WORDS.replace("dois três", "x y").replace("nove", "14h"), WORDS, False),
    ("um a b c d e f g h i j doze", WORDS, False),                            # another text
    (WORDS + " Obrigada, pessoal.", WORDS, True),                             # at an end: two
    (WORDS + " Boa noite, pessoal.", WORDS, False), (WORDS + " a b", WORDS, False),
    (WORDS, WORDS + " fim", False), (WORDS, "olá " + WORDS, False),           # only the author has
    (WORDS.replace("seis", "maio"), WORDS.replace("seis", "[mês]"), False),   # a place to fill in
], ids=[str(n) for n in range(15)])
def test_what_is_a_near_copy(model, author, near):
    assert RULES.near_copy(model, author) is near


TITLE = "Oficina de Esmalte Azul no sábado às 10h na sala 2"


@pytest.mark.parametrize("wrote,restored", [
    ("Não haverá " + TITLE, False), ("There's no " + TITLE, False), ("Cancelada: " + TITLE, False),
    (TITLE + " foi adiada", False), (TITLE + " não acontece", False), ("Sem " + TITLE, False),
    (TITLE + " lotada", False), ("Haverá " + TITLE, False), ("Última Oficina " + TITLE[8:], False),
    (TITLE.replace("no sábado", "não é no sábado"), False), (TITLE.replace("de Esmalte", "suspensa de Esmalte"), False),
    ("Aviso: " + TITLE, True), ("Olá, pessoal! " + TITLE, True), (TITLE + " Obrigada!", True),
    ("A " + TITLE, True), (TITLE.replace("na sala", "ali na sala"), True), ("Ofício" + TITLE[7:], True),
], ids=[str(n) for n in range(17)])
def test_what_the_model_wrote_around_the_text_is_not_lost(wrote, restored):
    held = call(wrote)
    assert bool(restore([held], f"Manda no grupo «{TITLE}»")) is restored
    assert held.arguments["message"] == (TITLE if restored else wrote)


def test_a_no_the_author_typed_comes_back():
    author = "Pessoal, o forno não abre na quarta às 15h, tragam as peças depois."
    held = call(author.replace("não abre", "abre"))
    assert restore([held], "Manda a mensagem:\n" + author) == ["post_note"]
    assert held.arguments["message"] == author


def test_a_long_block_in_the_middle_is_another_text():
    author = long_text(120)
    for size, near in ((5, True), (6, False)):
        assert RULES.near_copy(author.replace("pbca", " ".join("abcdef"[:size])), author) is near
        assert RULES.near_copy(author, author.replace("pbca", " ".join("abcdef"[:size]))) is near


def test_the_edges_of_a_near_copy():
    """The two ratios are reached and not passed, and an end of the text is its first word."""
    def swapped(words, *spans):
        out = long_text(words).split()
        for at, size in spans:
            out[at:at + size] = [f"x{chr(97 + n)}" for n in range(size)]
        return " ".join(out)
    assert RULES.near_copy(swapped(20, (8, 3)), long_text(20)) is True        # 0.85
    assert RULES.near_copy(swapped(10, (2, 2), (6, 2)), long_text(10)) is True      # 0.6
    assert RULES.near_copy(swapped(9, (2, 2), (6, 2)), long_text(9)) is False
    for at, near in ((0, False), (1, True), (36, True), (37, False)):
        assert RULES.near_copy(swapped(40, (at, 3)), long_text(40)) is near


@pytest.mark.parametrize("model,author,label,changes", [
    ("abre o forno azul", "abre o meu forno azul", "", True),
    ("ela vai abrir o forno", "vou abrir o forno", "", True),
    ("abrir o forno dela", "abrir o forno azul", "", True),
    ("Bia abre o forno", "abre o forno", "Bia Lemos", True),
    ("Bia abre o forno", "abre o forno", "", False),
    ("de manhã abre o forno", "abre o forno", "Rui de Sá", False),            # a short particle
    ("abrirá o forno", "abre o forno", "Bia", False),
], ids=str)
def test_a_change_of_person(model, author, label, changes):
    assert RULES.changes_person(model, author, label) is changes
    held = call(f"Aqui {model} e {WORDS} fim")
    said = f"Manda a mensagem:\nAqui {author} e {WORDS} fim"
    assert bool(restore([held], said, sender_label=label)) is not changes


def test_the_values_and_the_links_of_two_texts():
    assert RULES.values("Terça-feira, às 15h (maio) sala".split()) == ["15h", "maio", "terca"]
    assert RULES.same_values("na terça-feira às 15h", "terça, 15h!") is True
    assert RULES.same_values("na terça", "na quarta") is False
    assert RULES.same_values("veja https://a.example", "veja https://b.example") is False


def test_a_word_this_request_brought_in():
    assert RULES.words_from_the_request("a queima na oficina", "a queima", "na oficinas") is True
    assert RULES.words_from_the_request("a queima azul", "a queima", "sala azul") is True
    assert RULES.words_from_the_request("hoje abriram", "hoje fecham", "se abrirão") is True
    assert RULES.words_from_the_request("a queima do dia", "a queima", "do dia") is False
    assert RULES.words_from_the_request("a queima nova", "a queima", "na oficina") is False


@pytest.mark.parametrize("held,typed,restored", [
    (2000, 1999, True), (1999, 2000, True), (2000, 2001, False), (2001, 2000, False),
])
def test_a_text_too_long_is_not_compared(held, typed, restored):
    texts = {min(held, typed): long_text(min(held, typed)),
             max(held, typed): long_text(min(held, typed)).replace("pbbb", "pbbb azul")}
    message = call(texts[held])
    assert bool(restore([message], "Manda a mensagem:\n" + texts[typed])) is restored
    assert message.arguments["message"] == texts[typed if restored else held]


def test_a_failure_leaves_the_message(caplog):
    caplog.set_level(logging.DEBUG)
    rules = dt.HeldText(facts=Facts(), host_composed=(), word_diff=broken, fold=fold,
                        urls_in=urls_in)
    held = call(DRIFT)
    assert restore([held], rules=rules) == [] and held.arguments == {"message": DRIFT}
    assert [r.getMessage() for r in caplog.records] == ["dictated_restore_failed error=RuntimeError"]
    assert restore(None) == []


def test_a_single_name_is_not_a_collection():
    with pytest.raises(ValueError):
        dt.HeldText(facts=Facts(), host_composed="rendered", word_diff=word_diff, fold=fold,
                    urls_in=urls_in)


def test_many_quoted_runs_are_read_once():
    said = "Manda " + " ".join(f"«a b c{n}»" for n in range(20_000))
    start = time.process_time()
    assert dt.dictated_span(said) is None
    assert time.process_time() - start < 2


# -- a message left in English ----------------------------------------------------------------------

MEDIA = re.compile(r"\[picture from the contact\b")
PT = "Pessoal, o forno chega na quarta. Tragam as peças secas."
EN = "Hi all, the kiln arrives on Wednesday. Bring the dry pieces."
ORDER = "Manda no grupo Forno com este texto: "


def block(said, names=("Forno",)):
    return dt.literal_block(said, names=names, rules=RULES, media_marker=MEDIA)


@pytest.mark.parametrize("said", [
    ORDER + PT, "Agende na segunda com a seguinte mensagem:\n" + PT,
    "Manda o aviso:\n" + PT, "Manda no Forno o recado: «" + PT + "» às 10h",
    "Manda no Forno com este texto: “" + PT + "”", ORDER + PT + "\n[picture from the contact] x",
    "Avisa a Bia e manda no grupo Forno com este texto: " + PT,
    "Manda no Forno e agende na segunda com este texto: " + PT + " ",
    f"Manda no grupo Resumo de Aulas com este texto: {PT}",
    "Manda no grupo «Turma da Tarde Azul» o recado «" + PT + "»",
    "Manda no grupo «Outro» o recado «" + PT + "»", "Manda este aviso no Forno:\n«" + PT + "»",
    "Avisa a Bia e manda na Turma  da Tarde Azul com este texto: " + PT,
], ids=[str(n) for n in range(13)])
def test_the_text_a_request_hands_over(said):
    assert block(said, ("Forno", "Resumo de Aulas", "Turma da Tarde Azul", " ", None)) == PT


@pytest.mark.parametrize("said", [
    "Manda no grupo que o forno chega",                                     # nothing handed over
    ORDER,                                                                  # and no text after it
    "O recado: «" + PT + "»",                                               # nobody asks for a send
    "Este é o aviso:\n" + PT,
    "Traduz e manda com este texto: " + PT,                                 # asks for a change
    "Manda um aviso com base no recado, com este texto: " + PT,             # one made from it
    "Manda um aviso mais curto com este texto: " + PT,
    "Recebi agora, manda com este texto: " + PT,                            # somebody else's
    "Manda para «Ana e o Rui» com este texto: " + PT,                       # a second quoted run
    ORDER + PT + " Manda na Tarde com este texto: outro",                   # two messages
    ORDER + "o forno chega em [data]",                                      # not final
    ORDER + "Corrige isto\n" + PT, ORDER + PT + "\nTraduz antes",           # talks to the assistant
    ORDER + PT + " E me avisa quando enviar",
    ORDER + "«" + PT + "» e «" + PT + "»",
    "Manda no grupo o guia «" + PT + "»",                                   # a title, not a text
    "Manda o recado «" + PT + "» que o Rui pediu",                          # goes on after it
    "Avisa a Bia e manda no grupo Tarde com este texto: " + PT,             # another destination
    ORDER + long_text(dt.MAX_WORDS + 1), "Manda no grupo Forno: «" + PT + "»",
    "Manda este aviso no Forno:\n«Leia» e depois «" + PT + "»",
    "Manda para “Ana e Rui” com este texto: " + PT,
], ids=[str(n) for n in range(22)])
def test_a_text_that_is_not_the_authors_final_one(said):
    assert block(said) is None


def test_the_shortest_and_the_longest_text():
    assert block("Manda no Forno o recado «tragam as peças»") == "tragam as peças"
    assert block(ORDER + long_text(dt.MAX_WORDS)) == long_text(dt.MAX_WORDS)


def test_a_blank_destination_is_not_the_one_the_text_is_for():
    assert block("Avisa a Bia e manda no Forno com este texto: " + PT, ("", " ", None)) is None


def test_where_the_text_starts():
    assert block(ORDER + "Aviso importante:\n" + PT) == "Aviso importante:\n" + PT
    assert block("Manda no Forno o aviso:\nChega na quarta com este texto: outro aviso") is None
    assert block("Agende na segunda, programe no Forno com este texto: " + PT) == PT


def test_a_verb_in_the_name_of_a_group_asks_for_nothing():
    assert block("Recado do Avise Já com este texto: " + PT, ("Avise Já",)) is None


def test_a_word_asked_of_the_reader_stays_in_the_text():
    text = "O forno chega na quarta. Me avisa se você vem."
    assert block(ORDER + text) == text


def translate(calls, said=ORDER + PT, confirmed=False, matches=False, own=True, rules=RULES):
    return dt.restore_translated_in_calls(
        calls, said, rules=rules, confirmed=confirmed, text_argument="message",
        destination_argument="group", matches_language=lambda message, request: matches,
        reads_as_own=lambda text: own, media_marker=MEDIA)


def test_a_message_left_in_english_goes_out_as_typed():
    calls = [call(EN, group="Forno"), call(EN, group="Tarde"), call("o tema", tool="remind")]
    assert translate(calls) == ["post_note", "post_note"]
    assert [c.arguments["message"] for c in calls] == [PT, PT, "o tema"]
    assert translate([call(EN, group="Forno")], "Avisa a Bia e manda no Forno com este texto: "
                     + PT) == ["post_note"]
    person = call(EN, tool="tell_person", person="Bia", group="x")
    assert translate([person], "Avisa o Rui e manda para a Bia com este texto: " + PT) == [
        "tell_person"]


@pytest.mark.parametrize("change", [
    {"confirmed": True}, {"confirmed": None}, {"confirmed": 0},
    {"matches": True}, {"matches": None}, {"own": False}, {"own": None}, {"own": "yes"},
    {"said": "Manda no grupo que o forno chega"}, {"said": ORDER + PT + " Até lá. Um abraço."},
    {"said": ORDER + PT.replace("quarta", "amanhã")}, {"said": ORDER + "Chega na quarta."},
], ids=str)
def test_anything_in_doubt_keeps_the_message(change):
    held = call(EN, group="Forno")
    assert translate([held], **change) == [] and held.arguments["message"] == EN


@pytest.mark.parametrize("calls", [
    [], None, [call(" ")], [call(5)], [call(EN), call(EN + " Bye.")],
    [call(EN, tool="mail", argument="rendered")], [call(EN, tool="remind")],
    [SimpleNamespace(tool="post_note", arguments=None)],
], ids=["none", "null", "blank", "number", "two texts", "composed", "own reminder", "no arguments"])
def test_calls_with_no_one_text_for_a_third_party(calls):
    before = [dict(c.arguments or {}) for c in calls or ()]
    assert translate(calls) == [] and [dict(c.arguments or {}) for c in calls or ()] == before


def test_a_call_with_nothing_to_read_does_not_stop_the_others():
    calls = [SimpleNamespace(tool="post_note", arguments=None), call(5), call(EN)]
    assert translate(calls) == ["post_note"] and calls[2].arguments["message"] == PT


def test_a_text_of_half_the_words_is_still_the_same_message():
    held = "The big kiln of the workshop opens early on Wednesday."
    assert translate([call(held)], ORDER + "O forno abre na quarta.") == ["post_note"]
    assert translate([call(held + " ok")], ORDER + "O forno abre na quarta.") == []


@pytest.mark.parametrize("held", ["There will be no kiln on Wednesday. Bring the dry pieces.",
                                  "The kiln isn't here on Wednesday. Bring the dry pieces.",
                                  "The kiln of Wednesday is cancelled. Bring the dry pieces."])
def test_a_no_the_text_does_not_have_keeps_the_english_message(held):
    message = call(held)
    assert translate([message]) == [] and message.arguments["message"] == held
    assert translate([message], ORDER + PT.replace("chega", "não chega")) == ["post_note"]


def test_a_relative_day_the_message_kept_is_the_same_day():
    text = PT.replace("na quarta", "amanhã")
    assert translate([call(EN.replace("on Wednesday", "tomorrow"))], ORDER + text) == ["post_note"]


def test_a_failure_leaves_the_english_message(caplog):
    caplog.set_level(logging.DEBUG)
    held = call(EN)
    assert dt.restore_translated_in_calls(
        [held], SAID, rules=RULES, confirmed=False, text_argument="message",
        destination_argument="group", matches_language=broken, reads_as_own=broken,
        media_marker=MEDIA) == []
    assert held.arguments == {"message": EN}
    assert [r.getMessage() for r in caplog.records] == [
        "dictated_translation_failed error=RuntimeError"]


@pytest.mark.parametrize("text,count", [
    ("Um. Dois! Três?", 3), ("Um\nDois", 2), ("A lista:\num,\ndois", 1), ("Olá - um - dois", 3),
    ("It opens at 7 p.m. on Friday", 1), ("Dr. Rui chegou.", 1), ("See you at 7 p.m. Bring it.", 2),
    ("... !", 0), ("", 0),
])
def test_how_many_sentences(text, count):
    assert dt._sentences(text) == count
