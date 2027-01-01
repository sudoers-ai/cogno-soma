"""``cogno_soma.holds.suggestion``: the short answer to "did you mean X?" goes back to the refused message."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from types import SimpleNamespace

import pytest

from cogno_soma.holds import suggestion as s
from cogno_soma.holds.clock import NO_CLOCK
from tests.unit._holds_kit import FACTS, WORDS, call, tokens

NEAR = "Valquiria Bragantim"
PEOPLE = [NEAR, "Carla Teske", "Runo Teske", "Otto Lume", "Ina Lume", "Bloco 27"]
TYPED = "Avisa a professora Valquiria Bragantin que as notas vencem hoje"
SPAN = (TYPED.index("Valquiria"), TYPED.index(" que"))
UNTYPED = "boa tarde, solicita as notas para a professora"
NEUTRAL = "Por favor, envie as notas até sexta."
KW = dict(words=WORDS, max_names=3)


def search(query, entries, *, said=""):
    """Every word said is one of the name's, with the titles out."""
    said_words = [w for w in tokens(query) if w not in ("prof", "professor", "professora")]
    found = [i for i, label in entries if said_words and set(said_words) <= set(tokens(label))]
    return SimpleNamespace(outcome="sure" if len(found) == 1 else "ask" if found else "none", options=(),
                           chosen=SimpleNamespace(id=found[0]) if len(found) == 1 else None)


def refused(body=NEUTRAL, *, text=TYPED, place=SPAN, names=(NEAR,), person="Valquiria Bragantin", **more):
    return s.refused_stamp(text, place, list(names), call("tell", person=person, body=body, **more), max_names=3)


def record(*args, persona="AIDE", now=100.0, **kw):
    return s.refused_record(refused(*args, **kw), persona_id=persona, exempt_personas=("DOOR",), now=now,
                            max_names=3)


def read(state, now=101.0, ttl_s=60.0):
    return s.pending_refused(state, now=now, ttl_s=ttl_s, max_names=3)


def pick(text, *names, people=PEOPLE):
    return s.picked(text, {"names": list(names or (NEAR,))}, people=people, search_name=search, **KW)


def after(rec, name, *, others=PEOPLE, signed_by=(), companies=()):
    who = s.who_is_who(rec, name, facts=FACTS, others=others, signed_by=signed_by, companies=companies,
                       alike=lambda a, b: SequenceMatcher(None, a, b).ratio() >= 0.75)
    return s.answer(rec, who, facts=FACTS, name_form=str.upper)


# ── the record ────────────────────────────────────────────────────────────────────────────────

def test_the_record_keeps_the_request_the_place_the_names_and_the_call():
    rec = record()
    assert rec == {"text": TYPED, "span": list(SPAN), "names": [NEAR], "persona": "AIDE", "at": 100.0, "turns": 0,
                   "call": call("tell", person="Valquiria Bragantin", body=NEUTRAL)}
    assert read({s.STATE_KEY: rec}) == rec
    assert record(place=None)["span"] is None and record(names=())["names"] == []
    assert record(persona="door") is None and record(persona="") is None and record(now=float("nan")) is None


def test_what_is_too_long_is_not_kept():
    def kept(text, body):
        return s.refused_stamp(text, None, [NEAR], call("tell", body=body), max_names=3)

    assert kept("x" * 4000, "y") and kept("x" * 4001, "y") is None and kept("  ", "y") is None
    room = 4000 - len('{"body": ""}')
    assert kept("x", "y" * room) and kept("x", "y" * (room + 1)) is None


@pytest.mark.parametrize("change", [
    {"text": ""}, {"text": "  "}, {"text": None}, {"text": "x" * (s.MAX_TEXT_CHARS + 1)}, {"span": [4]},
    {"span": [9, 4]}, {"span": [4, 4]},
    {"span": [0, 999]}, {"span": [-1, -1]}, {"span": "ab"}, {"span": {0: 0, 1: 5}}, {"span": [0, True]}, {"call": None},
    {"call": {"tool": "Bad Name", "arguments": {"a": 1}}}, {"call": {"tool": "tell", "arguments": {}}},
    {"call": {"tool": "tell", "arguments": {"body": "x" * s.MAX_CALL_CHARS}}},
    {"call": {"tool": "tell", "arguments": {"body": object()}}}, {"persona": "aide"}, {"persona": None},
    {"turns": s.MAX_TURNS}, {"turns": -1}, {"turns": None}, {"at": None}, {"at": 102.0}, {"at": 40.0}],
    ids=["empty text", "blank text", "no text", "long text", "one-place span", "backwards span", "empty span",
         "span past the end", "span before the start", "text span", "mapping span", "boolean span", "no call",
         "bad tool name", "no arguments", "long call", "unreadable argument", "another persona", "no persona",
         "turns used up", "negative turns", "no turns", "no time", "time ahead", "time long gone"])
def test_a_record_with_a_bad_field_is_no_record(change):
    assert read({s.STATE_KEY: {**record(), **change}}) is None


def test_words_typed_twice_have_no_place():
    """One of the two may not be the recipient. A longer name that has one of its words is another one."""
    text = "A professora de história faltou, avisa a Professora que não tem aula"
    first, second = text.index("professora"), text.index("Professora")
    for start in (first, second):
        assert record(text=text, place=(start, start + 10))["span"] is None
    assert record(text="Avisa a Ana que falei com a Ana", place=(8, 11))["span"] is None
    assert record(text="Avisa a Ana Lima que a Ana faltou", place=(8, 16))["span"] == [8, 16]


def test_a_turn_that_also_did_something_leaves_nothing():
    asked = call("tell", person="Valquiria Bragantin", body=NEUTRAL)
    assert s.refused_stamp(TYPED, SPAN, [NEAR], asked, max_names=3, acted=False)
    assert s.refused_stamp(TYPED, SPAN, [NEAR], asked, max_names=3, acted=True) is None


def test_a_list_of_names_that_cannot_be_read_suggests_nobody():
    for names in ([NEAR, NEAR], [NEAR, 3], "Valquiria", ["a", "b", "c", "d"]):
        assert read({s.STATE_KEY: {**record(), "names": names}})["names"] == []


def test_the_clock_and_the_state():
    state = {s.STATE_KEY: record()}
    assert read(state, now=160.0) and read(state, now=160.1) is None and read(state, now=99.0) is None
    assert read(state, now=9e9, ttl_s=NO_CLOCK)
    assert read(None) is None and read({}) is None and read({s.STATE_KEY: "x"}) is None


def test_asked_again_keeps_it_once():
    once = s.asked_again(record())
    assert once["turns"] == 1 and read({s.STATE_KEY: once}) == once
    assert s.asked_again(once) is None and s.asked_again(None) is None and s.asked_again({"turns": None}) is None
    assert s.refused_record(None, persona_id="AIDE", exempt_personas=(), now=1.0, max_names=3) is None


# ── whom the message names ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "sim", "isso", "isso mesmo", "ok", "👍", "sim 👍", "yes", "sí", "pode ser", "sim, por favor", "é ela", "essa mesma",
    "esse mesmo", "ela mesma", "isso aí", "that one", "é essa pessoa", "Valquiria", "valquiria bragantim",
    "Prof Valquiria", "Prof. Valquiria", "a professora Valquiria", "sim, a Valquiria", "é a Valquiria mesmo",
    "quis dizer a Valquiria", "pode mandar para a Valquiria", "avisa a Valquiria", "Valquiria, por favor",
    "isso, é ela", "dona Valquiria", "bom dia, é a Valquiria", "o nome dela é Valquiria Bragantim",
    "sim e a Valquiria", "si, a Valquiria", "it is Valquiria", "the name is Valquiria Bragantim",
    "é ele", "es ella", "esa", "ese", "it is her", "it's him", "ah, a Valquiria", "eh a Valquiria",
    "pode avisar a Valquiria", "avise a Valquiria", "envie para a Valquiria", "mande para a Valquiria",
    "boa tarde, é a Valquiria", "boa noite, é a Valquiria", "oi, é a Valquiria", "olá, é a Valquiria",
    "o nome dele é Valquiria", "es Valquiria", "it's Valquiria", "to Valquiria", "gentileza avisar a Valquiria",
    "eu quis dizer a Valquiria", "desculpa, é a Valquiria", "desculpe, Valquiria", "ops, Valquiria", "opa, é ela",
    "errei, é a Valquiria", "corrigindo: Valquiria Bragantim", "era isso, eu errei"])
def test_the_one_who_was_suggested(text):
    assert pick(text) == NEAR


@pytest.mark.parametrize("text", [
    "", "não", "não é ela", "não, a Valquiria não", "não, a Valquiria", "cancela", "deixa", "Valquiria?", "quem?",
    "já já", "sim 🛑", "sim 🤔", "Valquiria 🛑", "isso e", "bom dia", "o nome dela", "talvez", "sim, amanhã",
    "Valquiria amanhã às 9", "Valquiria e Carla", "2", "obrigada 🙏", "boa tarde", "a da Valquiria",
    "a irmã da Valquiria", "a Valquiria já sabe", "sim, mas muda o texto", "Valquiria Bragantim, diga que é urgente",
    "por email", "sim, a Valkiria", "Teske", "ninguém", "nunca a Valquiria", "a Valquiria jamais",
    "é da Valquiria", "sim, da Valquiria", "do Runo", "não, das Valquirias", "eu", "eu mesma", "ops", "desculpa",
    "errei", "desculpa, a Valquiria não", "desculpa, não", "eu aviso a Valquiria", "eu já avisei a Valquiria",
    "errei o texto", "desculpa, a Valquiria já sabe", "opa, muda o texto"])
def test_nobody_is_named(text):
    assert pick(text) == ""


def test_somebody_else_is_named():
    assert pick("não, é o Runo") == pick("Prof Runo") == pick("sim, o Runo Teske") == "Runo Teske"
    assert pick("não, Runo") == pick("desculpa, eu quis dizer o Runo") == pick("ops, é o Runo") == "Runo Teske"
    assert pick("nao, e o Runo") == pick("sim, é o Runo") == pick("sim, e\u0301 o Runo") == "Runo Teske"
    for text in ("sim e o Runo", "SIM E O RUNO", "sim _e_ o Runo", "Runo e"):                # …and may be two people
        assert pick(text) == "", text
    assert pick("envia para o Runo") == pick("sim, era o Runo") == "Runo Teske"
    assert pick("Bloco 27") == "Bloco 27"
    assert pick("Valquiria Bragantim", "Carla Teske") == NEAR
    assert pick(None, people=["None Lume"]) == "" == pick("Runo", people=None)
    assert pick("sim", people=None) == pick("é ela", people=None) == NEAR


def best_match(query, entries, *, said=""):
    """A search that gives the nearest name, whatever else the query says."""
    asked, scores = set(tokens(query)), []
    for i, label in entries:
        scores.append((len(asked & set(tokens(label))), i))
    top = max(scores, default=(0, 0))
    sure = top[0] > 0 and sum(score == top[0] for score, _ in scores) == 1
    return SimpleNamespace(outcome="sure" if sure else "none", options=(),
                           chosen=SimpleNamespace(id=top[1]) if sure else None)


def best(text, *names, people=PEOPLE):
    return s.picked(text, {"names": list(names or (NEAR,))}, people=people, search_name=best_match, **KW)


def test_a_word_that_is_not_of_the_name_asks_for_something_else():
    """A search that gives the nearest name finds one in "a irmã da Ana" and in "a Ana já sabe"."""
    for text in ("a Valquiria", "sim, a professora Valquiria Bragantim", "Valquiria, por favor"):
        assert best(text) == NEAR, text
    assert best("não, é o Runo") == best("Runo Teske") == "Runo Teske"
    for text in ("a irmã da Valquiria", "a Valquiria já sabe", "a Valquiria e o Runo", "avisa a Valquiria que mudou",
                 "o Runo já sabe", "Valquiria amanhã às 9", "Valquiria 3"):
        assert best(text) == "", text
    assert best("a da Ina", "Otto Lume", "Ina Lume") == "" == best("é da Ina", "Otto Lume", "Ina Lume")
    assert best("a Ina", "Otto Lume", "Ina Lume") == "Ina Lume"


def test_a_word_of_the_name_is_read_as_the_search_reads_it():
    """A search may take "Marcos" for the one "Marco" there is."""
    def plural(query, entries, *, said=""):
        return search(query.replace("Marcos", "Marco"), entries)

    ask = dict(people=["Marco Vidal", "Runo Teske"], search_name=plural, **KW)
    assert s.picked("não, o Marcos", {"names": [NEAR]}, **ask) == s.picked("Marcos", {"names": ["Marco Vidal"]}, **ask)
    assert s.picked("Marcos", {"names": ["Marco Vidal"]}, **ask) == "Marco Vidal"
    assert s.picked("Marcos saiu", {"names": ["Marco Vidal"]}, **ask) == ""


@pytest.mark.parametrize("name, text", [("Ina da Lomba", "é da Lomba"), ("Runo do Vale", "é do Vale"),
                                        ("Otto dos Reis", "sim, dos Reis"), ("Maria das Dores", "a das Dores")])
def test_what_is_of_somebodys_names_nobody_though_the_name_has_the_little_word(name, text):
    assert pick(text, name, people=[name]) == "" and pick(f"é {name}", name, people=[name]) == name


def test_a_name_with_a_parenthesis_is_read_as_it_is_registered():
    def with_none(query, entries, *, said=""):
        """A search that reads no parenthesis, and one with no end is none."""
        return search(re.sub(r"[(][^()]*[)]", "", query), [(i, label.partition(" (")[0]) for i, label in entries])

    name = "Otto Lume (Math)"
    ask = dict(people=[name, "Ina Lume"], search_name=with_none, **KW)
    for text in (name, f"é o {name}", f"não, é o {name}.", f"({name})", "sim, o Otto Lume", "Otto"):
        assert s.picked(text, {"names": [NEAR]}, **ask) == s.picked(text, {"names": []}, **ask) == name, text
    for text in (f"{name}?", f"{name} e Ina", f"avisa o {name} que mudou"):
        assert s.picked(text, {"names": [NEAR]}, **ask) == "", text


def test_a_number_alone_is_the_one_of_a_name_or_counts_the_suggested():
    """"1" is the first of them, and no "Bloco 1" that nobody spoke of. With none suggested, or past the last of
    them, it can only be the number of a name."""
    here = [NEAR, "Otto Lume", "Ina Lume", "Bloco 1", "Bloco 3", "Bloco 27"]
    for text in ("27", "o 27", "sim, a 27", "não, o 27", "não, é a 27"):
        assert pick(text, people=here) == "Bloco 27", text
    for text in ("1", "o 1", "sim, o 1"):
        assert pick(text, people=here) == "" and pick(text, "Bloco 1", people=here) == "Bloco 1", text
        assert s.picked(text, {"names": []}, people=here, search_name=search, **KW) == "Bloco 1", text
    assert pick("3", "Otto Lume", "Ina Lume", people=here) == "Bloco 3"
    assert pick("1", "Otto Lume", "Ina Lume", people=here) == "Otto Lume"
    assert pick("Bloco 1", people=here) == pick("não, é o Bloco 1", people=here) == "Bloco 1"


@pytest.mark.parametrize("text, name", [
    ("não é o Runo", ""), ("não o Runo", ""), ("não Runo", ""), ("não manda para o Runo", ""), ("nao e o Runo", ""),
    ("*não* é o Runo", ""), ("não\u200b é o Runo", ""), ("ops, não é o Runo", ""), ("não é a Valquiria", ""),
    ("não, é o Runo", "Runo Teske"), ("Não. É o Runo", "Runo Teske"), ("não\né o Runo", "Runo Teske"),
    ("não 😅 é o Runo", "Runo Teske"), ("não... o Runo", "Runo Teske"), ("não, manda para o Runo", "Runo Teske")])
def test_a_no_and_a_name_with_no_comma(text, name):
    """ "Não é o Runo" may be "não, é o Runo", and may be a no to him. A mark after the no says that he is chosen."""
    assert pick(text) == name == pick(unicodedata.normalize("NFD", text))


def test_the_no_of_spanish_and_of_english_names_nobody():
    """ "No Ina" is a no to her. "No Grupo Azul" is "in the", and the word after it says which of the two it is."""
    for text in ("no Ina", "no Ina Lume", "no, no Ina", "manda no Ina", "sí, no Ina", "no es Ina", "no, es Ina"):
        assert best(text, "Otto Lume", "Ina Lume") == "" == best(text) == best(text, "Ina Lume"), text
    for text in ("no Grupo Azul", "sim, no Grupo Azul", "Ina"):
        assert best(text, "Grupo Azul", "Ina Lume") == ("Ina Lume" if text == "Ina" else "Grupo Azul"), text


def test_a_name_that_is_exactly_somebody_elses_is_not_the_suggested_one():
    def exact(query, entries, *, said=""):
        whole = [i for i, label in entries if tokens(label) == tokens(query)]
        part = [i for i, label in entries if set(tokens(query)) <= set(tokens(label))]
        one = whole or part
        return SimpleNamespace(outcome="sure" if len(one) == 1 else "ask" if one else "none", options=(),
                               chosen=SimpleNamespace(id=one[0]) if len(one) == 1 else None)

    ask = dict(people=["Runo", "Runo Teske"], search_name=exact, **KW)
    assert s.picked("Runo", {"names": ["Runo Teske"]}, **ask) == ""
    assert s.picked("Runo Teske", {"names": ["Runo Teske"]}, **ask) == "Runo Teske"


def test_several_suggested():
    two = ("Otto Lume", "Ina Lume")
    assert pick("Ina", *two) == pick("a segunda", *two) == pick("2", *two) == pick("sim, a Ina", *two) == "Ina Lume"
    assert pick("não, é a Carla", *two) == "Carla Teske"
    for text in ("sim", "isso", "Lume", "o Otto e a Ina", "é ela", "nunca a Ina", "a da Ina"):
        assert pick(text, *two) == "", text
    assert pick("a primeira", *two) == "Otto Lume" and pick("a primeira") == ""      # an ordinal is of several
    rec = {"names": list(two)}
    for said in ("sim", "Lume"):
        assert s.picks_nobody(said, rec, search_name=search, **KW), said
    assert not s.picks_nobody("boa tarde", rec, search_name=search, **KW)
    assert not s.picks_nobody("sim", {"names": [NEAR]}, **KW) and not s.picks_nobody("sim", None, **KW)


# ── an answer that leaves a doubt ─────────────────────────────────────────────────────────────

#: Four names have a little word of an answer in them: "é essa pessoa", "claro", "es ella", "ilma. sra.".
ALSO_WORDS = [*PEOPLE, "Otto Pessoa", "Rui Claro", "Ella Vidal", "Ilma Tavira"]
#: A word of these is an article, a greeting or a yes when it stands around a name.
WITH_LITTLE = [*PEOPLE, "Turma A", "Turma B", "Grupo Azul - Noite", "Grupo Azul - Tarde", "Yes Tavira",
               "Bom Dia Vidal", "S. Bento", "Dalva Claro", "Dalva Vidal"]


@pytest.mark.parametrize("suggested, text, name", [
    (NEAR, "Prof Valquiria", NEAR), (NEAR, "sim", NEAR), ("Otto Lume", "isso", "Otto Lume"),
    ("Ina Lume", "é ela", "Ina Lume"), ("Otto Lume", "Prof Otto", "Otto Lume"),
    (NEAR, "não, é o Runo", "Runo Teske"), (NEAR, "não, é a Carla", "Carla Teske"),
    (NEAR, "não, é o professor Runo", "Runo Teske"), ("Ina Lume", "não, é o Runo Teske", "Runo Teske"),
    ("Otto Lume", "não, a professora Valquiria", NEAR)])
def test_a_plain_choice_leaves_no_doubt(suggested, text, name):
    assert pick(text, suggested) == pick(text, suggested, people=ALSO_WORDS) == name


@pytest.mark.parametrize("text", [
    # a name inside a no
    "não pode ser a {}", "a {} não", "a {}, não", "claro que não é a {}", "ops, não a {}",
    # …that is called, greeted or thanked
    "obrigado, {}", "obrigada {}", "obrigado à {}", "bom dia, {}", "oi {}", "boa tarde para a {}", "desculpa a {}",
    "a {}, bom dia", "{} boa noite",
    # …that does something, or of whom something is said
    "a {} confirma", "a {} pode mandar", "a {} sim manda", "a {} avisa", "a {} já", "a {} sim já", "a {} agora",
    "a {} quis dizer", "a {} para ela", "a {} eu", "a {} o avisa", "a {} e ela", "a {} é",
    # …or that comes after somebody else, or something else
    "agora a {}", "agora é a {}", "agora e a {}", "já, a {}", "eu, a {}", "para eu mandar para a {}",
    "ela avisa a {}", "ela já avisa a {}", "ela sim avisa a {}", "essa avisa a {}", "essa pessoa confirma a {}",
    "a professora avisa a {}", "ela quis dizer a {}", "essa quis dizer a {}", "a pessoa quis dizer a {}",
    "a professora quis dizer a {}", "é professora, a {}"])
def test_a_name_that_may_not_be_the_one_chosen_names_nobody(text):
    assert pick(text.format("Valquiria")) == "" == pick(text.format("Carla"))


@pytest.mark.parametrize("text", [
    "claro", "sim, claro", "claro, a Valquiria", "a Valquiria, claro", "é essa pessoa", "es ella", "manda para ella"])
def test_a_little_word_that_is_in_somebody_elses_name_names_nobody(text):
    """ "Es ella" is "it is her", or the Ella on file, and nothing says which. It is the first when nobody has that
    name, or when nobody could read the names."""
    assert pick(text, people=ALSO_WORDS) == "" and pick(text) == pick(text, people=None) == NEAR


@pytest.mark.parametrize("text", [
    "isso, o Pessoa", "é o Pessoa", "não, o Pessoa", "é a Ella", "isso, a Ilma", "é a Ilma", "não, é a Carla, claro"])
def test_the_little_word_alone_does_not_choose_whose_name_it_is(text):
    assert pick(text, people=ALSO_WORDS) == ""


@pytest.mark.parametrize("text", [
    "isso", "é isso", "ok", "yes", "that's her", "it is her", "manda pra Valquiria", "manda para ela, por favor",
    "isso, a prof.", "isso, avisa a prof.", "sim, manda para prof. Valquiria",
    "a professora", "o nome é Valquiria", "bom dia, é a Valquiria", "sim, é a prof. Valquiria"])
def test_a_name_of_many_words_does_not_take_the_little_ones(text):
    many = ["Escola Isso e Aquilo", "Ok Tavira", "Yes Tavira", "S. Bento", "This Is Tavira", "Tudo Por Todos",
            "Pra Todos", "Prof. Tavira", "O Nome da Turma", "Escola Bom Dia"]
    assert pick(text, people=[*PEOPLE, *many]) == pick(text) == (NEAR if text != "a professora" else "")


def test_a_yes_calls_somebody_only_where_a_name_comes():
    """ "Sim" is a yes, with a Kevin Sim on file too, and "o Sim" may be him. "Pro Rui" calls no Turma Pro, and "isso,
    Pro" may."""
    here = [*PEOPLE, "Kevin Sim", "Turma Pro", "Escola Bom Dia", "Estúdio One"]
    for text in ("isso, o prof. Sim", "isso, avisa Sim", "isso, quis dizer Sim", "isso, nome: Sim",
                 "isso, o nome é Sim", "isso, o nome dela é Sim", "é ela, a Pro", "isso, Pro", "Pro, isso",
                 "isso, o Bom Dia", "isso, manda para Bom Dia", "isso, One", "that one"):
        assert pick(text, people=here) == "" and pick(text) == NEAR, text
    for text in ("sim", "é sim", "isso, sim", "é ela, sim", "ela é sim", "isso, prof., sim", "manda para ela sim",
                 "bom dia, é ela", "manda para a Valquiria, sim", "manda pro Valquiria", "sim, pode mandar para ela"):
        assert pick(text, people=here) == NEAR, text
    for text in ("isso, Pro", "isso, a Pro"):
        assert pick(text, "Turma Pro", people=here) == "Turma Pro", text


def test_a_name_of_one_letter_is_a_name_where_a_name_comes():
    """ "A", "E" and "S" are words of an answer, and the Turma A, the Turma E and the Turma S are classes on file."""
    here = [*PEOPLE, *(f"Turma {letter}" for letter in "ABES")]
    for text in ("isso, a A", "isso, manda pra A", "é essa, a E", "isso, manda pra E", "isso, a S"):
        assert pick(text, "Turma B", people=here) == "" == pick(text, people=here), text
    for text in ("isso, a A", "é a turma a", "isso, a turma A"):
        assert pick(text, "Turma A", people=here) == "Turma A", text
    assert pick("é a turma a", "Turma B", people=here) == "Turma A"
    for text in ("é ela", "isso, é", "isso, s", "a pessoa é a Valquiria", "nome: a Valquiria", "avisa a Valquiria",
                 "manda para a Valquiria", "a professora é a Valquiria", "o nome é a Valquiria", "o nome é Valquiria",
                 "pode avisar e mandar para a Valquiria", "quis dizer a Valquiria"):
        assert pick(text, people=here) == NEAR, text


@pytest.mark.parametrize("text, name", [
    ("Otto Pessoa", "Otto Pessoa"), ("não, é o Otto Pessoa", "Otto Pessoa"), ("é o Rui", "Rui Claro"),
    ("Rui Claro", "Rui Claro"), ("Ella Vidal", "Ella Vidal"), ("é a Ella Vidal", "Ella Vidal")])
def test_another_word_of_the_name_says_whose_it_is(text, name):
    assert pick(text, people=ALSO_WORDS) == name


def test_the_little_word_of_the_one_who_was_suggested_is_theirs():
    for text in ("é essa pessoa", "isso, o Pessoa", "é o Otto", "sim"):
        assert pick(text, "Otto Pessoa", people=ALSO_WORDS) == "Otto Pessoa", text
    turn = [*PEOPLE, "Segunda Turma"]                                       # an ordinal counts the suggested
    assert pick("a segunda", "Otto Lume", "Ina Lume", people=turn) == "Ina Lume"


@pytest.mark.parametrize("text, name", [
    ("Turma A", "Turma A"), ("é a turma a", "Turma A"), ("Grupo Azul - Noite", "Grupo Azul - Noite"),
    ("é o grupo azul noite", "Grupo Azul - Noite"), ("Grupo Azul Tarde", "Grupo Azul - Tarde"),
    ("Yes Tavira", "Yes Tavira"), ("yes tavira, por favor", "Yes Tavira"), ("S. Bento", "S. Bento"),
    ("Bom Dia Vidal", "Bom Dia Vidal"), ("a Dalva Claro", "Dalva Claro")])
def test_a_little_word_beside_another_word_of_a_name_is_of_the_name(text, name):
    for suggested in (NEAR, "Turma B", name):
        assert pick(text, suggested, people=WITH_LITTLE) == name, suggested


def test_a_mark_parts_the_little_word_from_the_name():
    for text in ("não, é a Dalva, claro", "bom dia, Vidal", "é o Grupo Azul", "é a Turma"):
        assert pick(text, people=WITH_LITTLE) == "", text
    for text in ("Turma - A", "é a Turma, a", "Turma A e Turma B", "Turma B, Turma A"):
        assert pick(text, "Turma B", people=WITH_LITTLE) == best(text, "Turma B", people=WITH_LITTLE) == "", text
    assert pick("não, a Turma-A", people=WITH_LITTLE) == pick("Turma - A", "Turma A", people=WITH_LITTLE) == "Turma A"


def test_two_names_that_a_little_word_tells_apart():
    prof, sim, shop, nao = ([*PEOPLE, more] for more in ("Prof. Ina", "Otto Sim", "A Ina Modas", "Nao Tavira"))
    for text in ("a prof Ina", "é a prof. Ina", "é a professora Ina"):
        assert pick(text, "Ina Lume", people=prof) == "" and pick(text, "Ina Lume") == "Ina Lume", text
    for text in ("a professora Ina Lume", "é a Ina"):
        assert pick(text, "Ina Lume", people=prof) == "Ina Lume", text
    for text in ("é o Otto sim", "é o Otto, sim"):
        assert pick(text, "Otto Lume", people=sim) == "" and pick(text, "Otto Lume") == "Otto Lume", text
    assert pick("Otto Lume, Otto Sim", "Otto Lume", people=sim) == ""
    assert pick("é a Ina", "Ina Lume", people=shop) == "Ina Lume"           # an article stands before any name
    for text in ("a Tavira não", "não Tavira"):                             # …and a no is a no, whoever has the name
        assert pick(text, "Nao Tavira", people=nao) == "" == pick(text, people=nao), text
    assert pick("é a Tavira", "Nao Tavira", people=nao) == "Nao Tavira" == pick("é a Tavira", people=nao)
    for form in ("NFC", "NFD"):
        inacio = [*PEOPLE, "Inácio Lume", unicodedata.normalize(form, "Prof. Inácio")]
        assert pick("o prof Inácio", "Inácio Lume", people=inacio) == "", form
    vidal = [*WITH_LITTLE, "Ella Vidal"]
    assert pick("Ella Vidal", "Dalva Vidal", people=vidal) == "Ella Vidal"  # the whole name, and not her surname
    assert pick("Dalva, claro", "Dalva Vidal", people=vidal) == ""


@pytest.mark.parametrize("text", [
    "isso, {}", "sim, {}", "ok {}", "desculpa, {}", "{}, pode mandar", "{}, sim", "{}, obrigado", "oi, é a {}",
    "é a {}, bom dia", "é ela, avisa a {}", "é essa, manda para a {}", "já avisa a {}", "sim, já manda para a {}"])
def test_who_nobody_suggested_has_to_be_introduced(text):
    """ "Isso, Carla" may be a yes to the one suggested, said to a Carla. When she is the one, both say Carla."""
    assert pick(text.format("Carla")) == "" and pick(text.format("Valquiria")) == NEAR


@pytest.mark.parametrize("text", [
    "{}", "{} mesmo", "é {}", "ops, {}", "{}, por favor", "nome: {}", "quis dizer... {}", "eu quis dizer {}",
    "avisa {}", "isso, a {}", "sim, é a {}", "ok, manda para a {}", "tá bom, é a {}", "é essa, a {}",
    "bom dia, manda para {}", "a {} mesmo", "é a profa. {}", "é a {}, obrigado", "a {}, a professora", "a {} é isso",
    "a {} é a pessoa", "é a {} a professora", "é a {} a pessoa", "é {} o nome", "a {} eu errei", "a {} eu quis dizer",
    "manda para a {} agora", "manda agora para a {}", "avisa a {} agora", "avisa agora a {}", "agora, é a {}",
    "nome: {}, boa tarde",
    "manda para a {} pode mandar", "eu quis dizer a {} pode mandar"])
def test_who_is_introduced_is_who_is_chosen(text):
    assert pick(text.format("Carla")) == "Carla Teske" and pick(text.format("Valquiria")) == NEAR


def test_a_pronoun_is_read_as_the_name_is():
    for text in ("ela já", "agora ela", "obrigado, ela", "ela confirma"):
        assert pick(text) == "", text
    for text in ("é ela pode mandar", "manda para ela agora", "essa pode mandar", "Valquiria é o nome"):
        assert pick(text) == NEAR, text


@pytest.mark.parametrize("text", [
    "é a Carla, não o Runo", "não o Runo, a Carla", "não, o Runo não, a Carla", "a Carla e o Runo", "Carla ou Runo",
    "a Carla e o Pessoa", "o Pessoa e a Carla", "é a Carla, não o Pessoa", "não o Pessoa, a Carla", "Carla, Ella",
    "a Valquiria e o Pessoa", "a Valquiria, não a Ella", "é a Valquiria ou a Ella"])
def test_two_people_in_one_answer_name_nobody(text):
    assert pick(text, people=ALSO_WORDS) == ""


# ── somebody nobody suggested, who may be the suggested one, or whom the message is not for ────

#: What is said, the one suggested whose name it may be, and the one on file who has it.
OTHER_FORMS = (("Val", NEAR, "Val Norato"), ("Valquiria", "Val Norato", NEAR), ("Luiz", "Luis Vidal", "Luiz Tavira"))


def near_a_form(text, *names, more=(), alike=lambda a, b: SequenceMatcher(None, a, b).ratio() >= 0.7):
    return s.picked(text, {"names": list(names)}, people=[*PEOPLE, "Val Norato", "Luis Vidal", "Luiz Tavira", *more],
                    search_name=search, alike=alike, **KW)


@pytest.mark.parametrize("text", [
    "{}", "a {}", "é a {}", "isso, a {}", "sim, é a {}", "é ela, a {}", "ops, é a {}", "manda para a {}",
    "avisa a {}, por favor"])
def test_another_form_of_the_suggested_name_is_nobody_elses(text):
    """ "Isso, a Val" is a yes to the Valquiria, with a Val on file. When somebody else was suggested, it is the Val."""
    for said, near, theirs in OTHER_FORMS:
        assert near_a_form(text.format(said), near) == near_a_form(text.format(said), "Otto Lume", near) == "", said
        assert near_a_form(text.format(said), "Otto Lume") == theirs, said


@pytest.mark.parametrize("text", ["não, é a {0}", "não, {0}", "{1}", "é a {1}", "isso, a {1}"])
def test_a_no_or_one_more_word_says_whose_form_it_is(text):
    for said, near, theirs in OTHER_FORMS:
        assert near_a_form(text.format(said, theirs), near) == theirs, said


def test_a_no_and_what_was_typed_first_says_nothing_new():
    """ "Não, é o Luiz" may put the spelling of the Luis right, when a "Luiz Vidal" was what nobody has."""
    def after_a_no(first, *names):
        text = f"Avisa {first} que as notas vencem hoje"
        rec = refused(text=text, place=(6, 6 + len(first)), names=names, person=first)
        return s.picked(f"não, é {first.split()[0]}", rec, people=[*PEOPLE, "Luis Vidal", "Luiz Tavira"],
                        search_name=search, alike=lambda a, b: SequenceMatcher(None, a, b).ratio() >= 0.7, **KW)

    assert after_a_no("Luiz Vidal", "Luis Vidal") == ""
    assert after_a_no("Luiz Vidal", "Otto Lume") == "Luiz Tavira"             # nobody suggested is like that
    assert after_a_no("Valquiria Teske", "Carla Teske") == NEAR


def test_what_is_a_piece_of_a_name_and_what_is_a_slip():
    assert near_a_form("é a Val", NEAR, alike=None) == "" and near_a_form("é o Luiz", "Luis Vidal", alike=None)
    assert near_a_form("é o Luiz", "Otto Lume", alike=lambda a, b: 1 / 0) == ""     # nobody could compare: a doubt
    for knows, name in ((False, "Bia Brim"), (True, "")):                  # a nickname is one that your `alike` knows
        assert near_a_form("é a Bia", "Beatriz Lume", more=("Bia Brim",), alike=lambda a, b: knows) == name
    for text, near, theirs in (("é o bloco 2", "Bloco 27", "Bloco 2"), ("é a Daniela", "Ina da Lomba", "Daniela Brim"),
                               ("é a Ana", "Turma A", "Ana Brim"), ("é a turma B", "Turma A", "Turma B"),
                               ("é a turma 2", "Turma 2B", "Turma 2"), ("é a turma 2B", "Turma 2", "Turma 2B")):
        assert near_a_form(text, near, more=(near, theirs)) == theirs, text


@pytest.mark.parametrize("text, name", [
    ("é para a {} avisar", ""), ("é para {} mandar para ela", ""), ("não, é para a {} avisar ela", ""),
    ("é a {} enviar", ""), ("é para a {} já mandar", ""), ("sim, para a {} mesmo mandar", ""),
    ("é para a {} confirmar", ""), ("para a {} aceitar", ""),
    ("pode avisar a {}", "Carla Teske"), ("é para mandar para a {}", "Carla Teske"),
    ("é para a {} pode mandar", "Carla Teske"), ("é para a {}, avisar ela", "Carla Teske")])
def test_who_would_only_do_it_is_not_chosen(text, name):
    """The one suggested is: "é para a Valquiria avisar" is a yes, and the message is for her."""
    assert pick(text.format("Carla")) == name and pick(text.format("Valquiria")) in (NEAR, "")
    assert pick("é para a Valquiria avisar") == pick("é para ela avisar") == NEAR
    assert pick("é a Ina dela Cruz", people=[*PEOPLE, "Ina dela Cruz"]) == "Ina dela Cruz"      # of the name, there


def test_somebody_s_secretary_is_not_the_one_on_file():
    here = [*PEOPLE, "Secretaria"]
    for text in ("é a secretária dela", "não, é a secretária dele", "manda para a secretária dela"):
        assert pick(text, people=here) == "", text
    for text in ("é a secretaria", "não, é a secretaria", "manda para a secretaria"):
        assert pick(text, people=here) == "Secretaria", text
    assert pick("o nome dela é Carla") == pick("a professora dela é a Carla") == "Carla Teske"


@pytest.mark.parametrize("text, name", [
    ("não, ela e a {}", ""), ("não, eu e a {}", ""), ("não, a professora e a {}", ""), ("não, a pessoa e {}", ""),
    ("não, manda para ela e a {}", ""), ("não, é ela e a {}", ""), ("não, esa e a {}", ""),
    ("não, a {}, e ela", ""), ("não, a {}, e a professora", ""),
    ("nao, e a {}", "Carla Teske"), ("nao, desculpa, e a {}", "Carla Teske"), ("nao, o nome dela e {}", "Carla Teske"),
    ("não, ela é a {}", "Carla Teske"), ("não, a pessoa é a {}", "Carla Teske")])
def test_an_e_after_a_no_joins_two_when_somebody_is_before_it(text, name):
    assert pick(text.format("Carla")) == name
    assert pick("não, é a turma e", people=[*PEOPLE, "Turma E"]) == "Turma E"
    assert pick("não, Ana Carla", people=["Ana Carla Brim"]) and not pick("não, Ana e Carla", people=["Ana Carla Brim"])


@pytest.mark.parametrize("points", ["ela", "é ela", "é essa", "essa mesma"])
def test_a_no_before_a_word_that_only_points_names_nobody(points):
    assert pick(points) == NEAR and pick(f"não, {points}") == ""


def test_a_doubt_about_one_of_several_names_nobody():
    two = {"names": ["Otto Lume", "Ina Lume"]}
    for text in ("obrigado, Ina", "a Ina confirma", "claro, a Ina", "o Otto não"):
        assert pick(text, *two["names"], people=ALSO_WORDS) == "", text
    assert pick("claro, a Ina", *two["names"]) == "Ina Lume"
    assert s.picks_nobody("claro, a Ina", two, search_name=search, **KW)    # nothing but an answer: ask again which


def test_a_very_long_message_is_no_short_answer():
    assert pick("é a Valquiria".ljust(4000)) == NEAR and pick("é a Valquiria".ljust(4001)) == ""


def test_none_suggested():
    none = {"names": []}
    assert s.picked("sim", none, people=PEOPLE, search_name=search, **KW) == ""
    assert s.picked("é a Valquiria", none, people=PEOPLE, search_name=search, **KW) == NEAR
    assert s.picked("Valquiria", None, people=PEOPLE, search_name=search, **KW) == ""


def test_with_no_search_only_the_registered_name_counts():
    rec = {"names": [NEAR]}
    assert s.picked("Valquiria Bragantim", rec, people=PEOPLE, **KW) == NEAR
    assert s.picked("Valquiria", rec, people=PEOPLE, **KW) == "" and s.picked("sim", rec, people=PEOPLE, **KW) == NEAR


def test_an_answer_that_cannot_be_read_names_nobody():
    def broken(*_args, **_kw):
        raise ValueError

    assert s.picked("Valquiria", {"names": [NEAR]}, people=PEOPLE, search_name=broken, **KW) == ""


# ── what becomes of the message ───────────────────────────────────────────────────────────────

def test_a_text_that_names_nobody_is_held_again():
    ans = after(record(at="March 4, 14:00"), NEAR)                         # a time names nobody
    assert ans.outcome == s.HELD_AGAIN and ans.who.person == NEAR
    assert ans.call == call("tell", person=NEAR, body=NEUTRAL, at="March 4, 14:00")
    assert ans.text == "Avisa a professora VALQUIRIA BRAGANTIM que as notas vencem hoje"
    assert after(record(text=UNTYPED, place=None), NEAR).text == UNTYPED


def test_a_request_with_no_place_for_the_name_comes_after_the_answer():
    typed, untyped = record(), record(text=UNTYPED, place=None)
    said = dict(facts=FACTS, name_form=str, said="é ela")
    assert s.answer(typed, after(typed, NEAR).who, **said).text == TYPED.replace("Valquiria Bragantin", NEAR)
    assert s.answer(untyped, after(untyped, NEAR).who, **said).text == f"é ela\n{UNTYPED}"


@pytest.mark.parametrize("body", [
    "Valquiria, por favor envie as notas.", "Olá Val, envie as notas.", "Olá, Valquiria Bragantin! Envie as notas.",
    "As notas da turma estão no Girassol.", "por favor envie as frutas"])
def test_a_text_that_is_not_proved_is_written_again_or_asked_for(body):
    typed = after(record(body), "Carla Teske")
    assert (typed.outcome, typed.call) == (s.WRITTEN_AGAIN, None)
    assert typed.text == "Avisa a professora CARLA TESKE que as notas vencem hoje"
    untyped = after(record(body, text=UNTYPED, place=None), "Carla Teske")
    assert (untyped.outcome, untyped.call, untyped.text) == (s.NOT_SURE, None, UNTYPED)


def test_the_context_of_the_message_is_read_too():
    kept = record(NEUTRAL, context="Aviso para a Valquiria")
    assert after(kept, NEAR).outcome == s.HELD_AGAIN and after(kept, "Carla Teske").outcome == s.WRITTEN_AGAIN


def test_whoever_signs_the_message_is_no_reader():
    signed = record("Envie as notas.\nRui Brim, da Oficina Lume")
    who_signs = dict(signed_by=("Rui Brim",), companies=("Oficina Lume",))
    assert after(signed, "Carla Teske", **who_signs).outcome == s.HELD_AGAIN
    assert after(signed, "Carla Teske").outcome == s.WRITTEN_AGAIN
    # A company signs with the whole of its name: one word of it is somebody.
    assert after(record("Envie as notas, Bento."), "Carla Teske", companies=("Bento Modas",)).outcome == s.WRITTEN_AGAIN


def test_a_directory_that_was_not_read_proves_nothing():
    assert after(record(), NEAR, others=None).outcome == s.WRITTEN_AGAIN


def test_the_name_the_author_typed_is_a_refused_one_too():
    """The call may carry a translation of it: "Library" for "Biblioteca"."""
    kept = record("Aviso ao Ateliê: envie as notas.", text="avisa o Ateliê que falta papel", place=(8, 14), names=(),
                  person="Workshop")
    who = after(kept, "Carla Teske").who
    assert who.refused == ("Workshop", "Ateliê")
    assert after(record(person=None, place=None), NEAR).who.refused == ("", "")


def test_no_name_to_write_and_no_recipient_to_change():
    def raises(_name):
        raise ValueError

    rec = record()
    who = after(rec, NEAR).who
    for form in (raises, lambda _name: "", lambda _name: None, lambda _name: 3):
        assert s.answer(rec, who, facts=FACTS, name_form=form) is None
    for one in (rec, record(text=UNTYPED, place=None)):
        assert s.answer(one, s.replace(who, person=""), facts=FACTS, name_form=str) is None
    assert s.answer({**rec, "call": call("earn", body="x")}, who, facts=FACTS, name_form=str) is None


def test_a_text_composed_at_the_send_is_not_proved():
    class Composing(type(FACTS)):
        def composed_when(self, tool):
            return "compose"

    rec = record(compose=True)
    who = after(rec, NEAR).who
    assert s.answer(rec, who, facts=Composing(), name_form=str).outcome == s.WRITTEN_AGAIN
    assert s.answer(record(compose=False), who, facts=Composing(), name_form=str).outcome == s.HELD_AGAIN


def test_the_call_is_held_by_the_same_persona_with_the_tool_on_its_table():
    rec = record()
    ans = after(rec, NEAR)
    assert s.call_again(rec, ans, persona_id=" aide ", offered=["tell"]) == ans.call
    assert s.call_again(rec, ans, persona_id="OTHER", offered=["tell"]) is None
    assert s.call_again(rec, ans, persona_id="AIDE", offered=["post"]) is None
    assert s.call_again(rec, ans, persona_id="AIDE", offered=None) is None
    assert s.call_again(rec, None, persona_id="AIDE", offered=["tell"]) is None
    assert s.call_again(rec, after(record("Valquiria, envie as notas."), "Carla Teske"), persona_id="AIDE",
                        offered=["tell"]) is None


# ── the turn that answered, whoever wrote the text ────────────────────────────────────────────

def test_what_the_turn_may_propose():
    def may(ans, person, body, **more):
        return s.may_propose(call("tell", person=person, body=body, **more), ans, facts=FACTS)

    held, written = after(record(), "Carla Teske"), after(record("Valquiria, envie as notas."), "Carla Teske")
    assert (held.outcome, written.outcome) == (s.HELD_AGAIN, s.WRITTEN_AGAIN)
    for ans in (held, written):
        assert may(ans, "Carla Teske", NEUTRAL) and may(ans, "Carla Teske", "Carla, envie as notas.")
        assert not may(ans, "Carla Teske", "Valquiria, envie as notas.")
        assert not may(ans, "Carla Teske", NEUTRAL, context="Aviso para a Valquiria")
        assert not may(ans, "Runo Teske", "Carla, envie as notas.")        # read for whom THIS call goes to
        assert may(ans, "Carla Teske", "Carla, o aluno Pedro faltou.")
    # Written now, for somebody whose own name was misspelt, it may speak of others with no name before: a pupil is
    # Pedro. Not of the first person; and for somebody else Pedro may be the nickname of the first one.
    pupil = "O aluno Pedro faltou."
    misspelt = after(record("Karla, envie as notas.", person="Karla Teske", text="Avisa a Karla Teske",
                            place=(8, 19)), "Carla Teske")
    assert misspelt.outcome == s.WRITTEN_AGAIN and may(misspelt, "Carla Teske", pupil)
    assert not may(misspelt, "Runo Teske", pupil)
    assert not may(written, "Carla Teske", pupil) and not may(held, "Carla Teske", pupil)
    # …and the STORED text, which something changed since, has to be proved whoever it is for.
    stored = after(record(person="Karla Teske", text="Avisa a Karla Teske", place=(8, 19)), "Carla Teske")
    assert stored.outcome == s.HELD_AGAIN and stored.who.may_be_misspelt
    assert may(stored, "Carla Teske", NEUTRAL) and not may(stored, "Carla Teske", pupil)
    assert not may(misspelt, "Carla Teske", "Avise que karla faltou.")
    assert not may(written, "Carla Teske", "Avise que valkiria faltou.")
    # Refused for a role, nobody knows that name.
    by_role = after(record("Otto, envie as notas.", person="Coordenadora", text="Avisa a coordenadora", place=(8, 20)),
                    "Carla Teske")
    assert by_role.outcome == s.WRITTEN_AGAIN and may(by_role, "Carla Teske", "Carla, o aluno Pedro faltou.")
    assert not may(by_role, "Carla Teske", pupil)
    # For another recipient, the one who was picked is somebody else, though the directory was not read with them.
    alone = after(record(), "Carla Teske", others=["Runo Teske"])
    for body in ("Envie as notas, carla.", "As notas da carla vencem hoje.", "Avise a carla hoje."):
        assert not may(alone, "Runo Teske", body), body
    assert may(alone, "Carla Teske", "Envie as notas, carla.")
    assert not may(after(record(), "Carla Teske", others=None), "Carla Teske", NEUTRAL)
    assert s.may_propose(call("post", body="Valquiria, envie as notas."), held, facts=FACTS)     # no recipient
    assert s.may_propose(call("earn", body="x"), held, facts=FACTS)
    for nobody in (" ", "", None, []):
        assert may(held, nobody, "Valquiria, envie as notas."), nobody
    for whoever in (["Carla Teske"], {"name": "Carla Teske"}, 14, True):                  # no name to read it for
        assert not may(held, whoever, NEUTRAL) and not may(misspelt, whoever, NEUTRAL), whoever


# ── the trace ─────────────────────────────────────────────────────────────────────────────────

def test_the_trace_has_a_count_and_a_word():
    def entry(**meta):
        return s.trace_entry(SimpleNamespace(metadata=meta))

    assert entry(**{s.ASKED_KEY: refused()}) == {"suggested": 1}
    assert entry(**{s.ANSWER_KEY: s.HELD_AGAIN}) == {"outcome": "held_again"}
    assert entry(**{s.ANSWER_KEY: "a name", s.ASKED_KEY: "x"}) is None and entry(**{s.ASKED_KEY: {}}) is None
    assert entry(**{s.ANSWER_KEY: ["x"]}) is None
    assert s.trace_entry(SimpleNamespace()) is None and entry() is None
