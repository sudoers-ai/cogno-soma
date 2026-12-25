"""``cogno_soma.holds.choice``: a short answer picks one listed name, or nobody."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cogno_soma.holds import choice as c
from cogno_soma.holds._reading import found_by_name
from cogno_soma.holds.clock import NO_CLOCK
from tests.unit._holds_kit import WORDS, fold, names_search, tokens

NAMES = ["Ola Brim", "Ola Brim Teske", "Runo Teske"]
KW = dict(words=WORDS, max_names=4)
REQUEST = "avisa a Ola que atrasei"
SPAN = (8, 11)


def pick(text, names=NAMES, **kw):
    return c.chosen(text, names, **{**KW, **kw})


# ── with no name search of the host ───────────────────────────────────────────────────────────

def test_only_an_exact_name_counts():
    assert pick("Ola Brim") == "Ola Brim" and pick("  Runo   Teske ") == "Runo Teske"
    for text in ("ola brim", "Brim", "Runo", "a Ola Brim", "Ola Brim.", "Teske", "Runo Tesk"):
        assert pick(text) == "", text
    assert pick("Léa", ["Léa", "Lea", "Runo"]) == "" == pick("Lea", ["Lea", "LEA"])
    assert pick("Léa", ["Léa", "Runo"]) == "Léa"
    assert found_by_name("ola brim", [("x", "Ola Brim")], query="", search_name=None) == ("none", "")
    longest = "x" * 120
    assert pick(longest, [longest, "Runo"]) == longest


@pytest.mark.parametrize("text, name", [
    ("a segunda", "Ola Brim Teske"), ("1", "Ola Brim"), ("a 2", "Ola Brim Teske"), ("terceira", "Runo Teske"),
    ("second", "Ola Brim Teske"), ("manda na segunda", ""), ("primeira e segunda", ""), ("sim, a segunda", ""),
    ("a segunda?", ""), ("a segunda？", ""), ("não, a segunda", ""), ("2.5", ""), ("4", ""), ("", ""),
    ("sim", ""), ("a", ""), ("🙂", "")])
def test_an_ordinal_picks_when_it_is_all_there_is(text, name):
    assert pick(text) == name


def test_the_little_words_around_an_answer():
    assert pick("na 2") == pick("é a 2") == "Ola Brim Teske"
    assert pick("uma 2") == pick("2 x9") == ""
    assert c.asks_again("4", NAMES, **KW) and not c.asks_again("oi", NAMES, **KW)
    assert not c.asks_again("1 x9", NAMES, **KW) and not c.asks_again("uma 2", NAMES, **KW)


def test_an_ordinal_past_the_list_picks_nobody():
    assert pick("terceira", NAMES[:2]) == ""
    assert pick("segunda", NAMES[:2]) == "Ola Brim Teske"


@pytest.mark.parametrize("names", [None, [], ["Ola Brim"], ["Ola Brim", "Ola  Brim"], ["Ola Brim", 5],
                                   ["Ola Brim", ""], ["a", "b", "x", "y", "z"], ["Ola Brim", "x" * 121]],
                         ids=["none", "empty", "one", "twice", "number", "blank", "too-many", "too-long"])
def test_a_list_that_is_no_choice(names):
    assert pick("1", names) == "" and pick("Ola Brim", names) == ""
    assert not c.asks_again("1", names, **KW)


def test_a_list_of_one_has_to_be_asked_for():
    assert pick("Runo Teske", ["Runo Teske"], min_names=1) == "Runo Teske"
    assert pick("1", ["Runo Teske"], min_names=0) == "Runo Teske"
    assert pick("1", [], min_names=0) == ""


# ── with one ──────────────────────────────────────────────────────────────────────────────────

def test_the_hosts_search_decides_by_name():
    search = names_search({"Runo": "Runo Teske", "Teske": "ask", "Brim": "Somebody Else"})
    assert pick("Runo", search_name=search) == "Runo Teske"
    assert search.asked == [("Runo", [(n, n) for n in NAMES], "Runo")]
    assert pick("Teske", search_name=search) == ""
    assert pick("Brim", search_name=search) == ""            # an id that was not listed
    assert pick("a segunda", search_name=search) == "Ola Brim Teske"
    assert pick("Ola Brim", search_name=search) == ""        # the search is the whole rule


def test_a_search_in_doubt_does_not_fall_through_to_the_ordinal():
    assert pick("2", search_name=names_search({"2": "ask"})) == ""


def test_a_request_never_reaches_the_search():
    search = names_search({})
    for text in ("Runo, cobra 10 dele", "Runo?", "não é o Runo", "avisa o Runo"):
        assert pick(text, search_name=search) == ""
    assert search.asked == []


@pytest.mark.parametrize("text, names, ordinal", [
    ("a 2", ["Sala A", "Sala B"], "Sala B"), ("a segunda", ["Turma Segunda", "Runo"], "Runo"),
    ("2", ["Runo", "Ola", "Loja 2"], "Ola")], ids=repr)
def test_with_no_search_a_word_of_a_name_is_in_doubt(text, names, ordinal):
    assert pick(text, names) == ""
    assert pick(text, names, search_name=names_search({})) == ordinal


def test_a_negation_that_is_also_a_name_is_a_negation():
    names = ["Sala Nunca", "Sala Azul"]
    assert pick("Sala Azul", names) == "Sala Azul"
    assert pick("Sala Nunca", names, search_name=names_search({"Sala Nunca": "Sala Nunca"})) == ""


def test_a_search_that_breaks_picks_nobody():
    def boom(*_a, **_k):
        raise RuntimeError("no")
    assert pick("Runo", search_name=boom) == "" == pick("2", search_name=boom)
    assert c.asks_again("Runo", NAMES, search_name=boom, **KW)


@pytest.mark.parametrize("outcome, chosen", [("sure", None), (None, None), ("ask", "Runo Teske"),
                                             (None, "Runo Teske"), ("SURE", "Runo Teske")], ids=repr)
def test_only_a_sure_answer_with_a_listed_name_picks(outcome, chosen):
    def search(*_a, **_k):
        return SimpleNamespace(outcome=outcome, chosen=chosen and SimpleNamespace(id=chosen))
    assert pick("Runo", search_name=search) == ""


def test_asking_again():
    assert c.asks_again("Teske", NAMES, **KW) and c.asks_again("sim", NAMES, **KW)
    assert not c.asks_again("Runo Teske", NAMES, **KW)
    assert not c.asks_again("Runo", NAMES, search_name=names_search({"Runo": "Runo Teske"}), **KW)
    assert not c.asks_again("qual o preço", NAMES, **KW) and not c.asks_again("Teske?", NAMES, **KW)
    letters = c.ChoiceWords(tokens=str.lower, fold=fold, ordinals={"1": 0})
    assert c.chosen("1", NAMES, words=letters, max_names=4) == ""
    broken = c.ChoiceWords(tokens=None, fold=fold, ordinals={})
    assert not c.asks_again("Teske", NAMES, words=broken, max_names=4)


@pytest.mark.parametrize("ordinals", [{"primeira": -1}, {"primeira": True}, {"": 0}, {1: 0}], ids=repr)
def test_ordinals_that_make_no_sense_are_refused(ordinals):
    with pytest.raises(ValueError):
        c.ChoiceWords(tokens=tokens, fold=fold, ordinals=ordinals)


def test_a_deployment_with_no_ordinals():
    words = c.ChoiceWords(tokens=tokens, fold=fold, ordinals={})
    assert c.chosen("2", NAMES, words=words, max_names=4) == ""
    assert c.chosen("Ola Brim", NAMES, words=words, max_names=4) == "Ola Brim"


# ── the record ────────────────────────────────────────────────────────────────────────────────

def asked(text=REQUEST, span=SPAN, names=NAMES):
    return c.asked_stamp(text, *span, names, max_names=4)


def pending(rec, now=1000.0, ttl_s=60, max_names=4):
    return c.pending_choice({c.STATE_KEY: rec}, now=now, ttl_s=ttl_s, max_names=max_names)


def test_the_record_goes_round():
    rec = c.choice_record(asked(), now=1000, max_names=4)
    assert rec == {"text": REQUEST, "span": [8, 11], "names": NAMES, "at": 1000.0, "turns": 0}
    assert pending(rec) == rec and pending(rec, now=1060) == rec
    assert pending(rec, now=1061) is None and pending(rec, now=999) is None
    assert pending(rec, now=10 ** 9, ttl_s=NO_CLOCK) == rec
    assert pending({**rec, "at": None}, ttl_s=NO_CLOCK) is None
    again = c.carry_choice(rec, consumed=False)
    assert again == {**rec, "turns": 1} and pending(again) == again
    assert c.carry_choice(again, consumed=False) is None


@pytest.mark.parametrize("change", [
    {"text": 5}, {"text": ""}, {"text": "x" * 1001}, {"span": [3, 3]}, {"span": [5, 2]}, {"span": [0, 999]},
    {"span": [-1, 3]}, {"span": [True, 3]}, {"span": [1]}, {"span": [8, 11.0]}, {"span": None}, {"names": ["Ola Brim"]},
    {"names": "Ola"}, {"names": None}, {"at": True}, {"at": "1000"}, {"at": float("nan")}, {"turns": 2},
    {"turns": -1}, {"turns": True}, {"turns": None}], ids=repr)
def test_a_stored_record_is_checked_field_by_field(change):
    rec = c.choice_record(asked(), now=1000, max_names=4)
    assert pending({**rec, **change}) is None


def test_no_record():
    assert pending(None) is None and pending("x") is None and pending({}) is None
    assert c.pending_choice(None, now=1, ttl_s=1, max_names=4) is None
    assert c.choice_record(None, now=1, max_names=4) is None
    assert c.choice_record(asked(), now=float("inf"), max_names=4) is None
    assert asked(text="x" * 1001) is None and asked(names=None) is None and asked(span=(0, 0)) is None
    assert c.asked_stamp(REQUEST, *SPAN, NAMES, max_names=2) is None
    assert asked(text=REQUEST.ljust(1000)) and asked(text="avisa a Ola")["span"] == [8, 11]
    assert asked(names=["Ola Brim", 5]) is None and asked(names=NAMES[:2])["names"] == NAMES[:2]


@pytest.mark.parametrize("consumed", [True, None, 1, 0], ids=repr)
def test_a_record_is_kept_only_when_the_executor_did_not_run(consumed):
    assert c.carry_choice(c.choice_record(asked(), now=1, max_names=4), consumed=consumed) is None
    assert c.carry_choice(None, consumed=False) is None and c.carry_choice({"a": 1}, consumed=False) is None


def test_the_request_runs_again_with_the_name_in_its_place():
    def shown(rec, name, form=str.upper):
        return c.represented(rec, name, name_form=form, max_names=4)
    assert shown(asked(), "Runo Teske") == "avisa a RUNO TESKE que atrasei"
    assert shown(asked(), "Somebody") == "" == shown(None, "Runo Teske")
    assert shown(asked(), "Runo Teske", lambda _n: "") == "" == shown(asked(), "Runo Teske", lambda _n: None)
    assert shown(asked(), "Runo Teske", lambda _n: 1 / 0) == "" == shown(asked(), "Runo Teske", lambda _n: 5)


def test_the_line_for_the_scope_guard():
    def line(names, question="which of these the note is for"):
        return c.pending_ask({"names": names}, question=question, shown=str.strip, max_names=4)
    assert line(NAMES) == ("which of these the note is for: «Ola Brim»; «Ola Brim Teske»; «Runo Teske»")
    long = [ch * 100 for ch in "abc"]
    assert line(long) == f"which of these the note is for: «{'a' * 100}»"
    assert len(line(long, "q" * 159)) == 160
    fits = "q" * (160 - len(": «Ola Brim»; «Runo»"))
    assert line(["Ola Brim", "Runo"], fits) == f"{fits}: «Ola Brim»; «Runo»"
    assert line(["Ola Brim", "Runo"], fits + "q") == f"{fits}q: «Ola Brim»"
    assert line([]) == "" == c.pending_ask(None, question="q", shown=str, max_names=4)
    seen = []
    c.stamp_pending_ask(None, {"k": 1}, question="q", shown=str, max_names=4,
                        stamp=lambda ask, into: seen.append((ask, into)) or ask)
    assert seen == [("", {"k": 1})]


def test_the_trace_has_counts_and_no_name():
    def entry(asked_=None, answer=None):
        ctx = SimpleNamespace(metadata={c.ASKED_KEY: asked_, c.ANSWER_KEY: answer})
        return c.trace_entry(ctx, max_names=4)
    assert entry({"names": NAMES}) == {"asked": 3}
    assert entry(answer={"offered": 3, "outcome": "chosen"}) == {"offered": 3, "outcome": "chosen"}
    for bad in ({"offered": -1, "outcome": "chosen"}, {"offered": True, "outcome": "again"},
                {"offered": 3, "outcome": "Runo"}, None):
        assert entry(answer=bad) is None
    assert c.trace_entry(SimpleNamespace(metadata=None), max_names=4) is None
