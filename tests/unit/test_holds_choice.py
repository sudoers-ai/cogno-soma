"""``cogno_soma.holds.choice``: a short answer picks one listed name, or nobody."""

from __future__ import annotations

import itertools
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
    ("sim", ""), ("a", ""), ("🙂", ""), ("a segunda ❌", ""), ("2 🤔", ""), ("2 👍", "Ola Brim Teske")])
def test_an_ordinal_picks_when_it_is_all_there_is(text, name):
    assert pick(text) == name


def test_the_little_words_around_an_answer():
    assert pick("na 2") == pick("é a 2") == "Ola Brim Teske"
    assert pick("uma 2") == pick("2 x9") == ""
    four = [*NAMES, "Lia Sousa"]
    assert pick("2 4", four) == pick("4 2", four) == pick("2 1", four) == pick("2 6", four) == ""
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


@pytest.mark.parametrize("text, names", [
    ("a 2", ["Sala A", "Sala B"]), ("a 2", ["Sala 2", "Sala 1"]), ("a segunda", ["Turma Segunda", "Runo"]),
    ("2", ["Runo", "Ola", "Loja 2"])], ids=repr)
def test_a_word_of_a_name_is_in_doubt(text, names):
    assert pick(text, names) == "" == pick(text, names, search_name=names_search({}))
    assert c.asks_again(text, names, **KW)


@pytest.mark.parametrize("text, names, by_name", [
    ("a 2", ["Sala 2", "Sala 1"], "Sala 2"), ("2", ["2", "Runo"], "2"),
    ("a segunda", ["Turma Segunda", "Runo"], "Turma Segunda"), ("1 2", ["Runo", "Sala 1 2"], "Sala 1 2")],
    ids=repr)
def test_a_name_and_a_place_that_disagree_pick_nobody(text, names, by_name):
    search = names_search({text: by_name})
    assert pick(text, names, search_name=search) == "" and search.asked
    assert c.asks_again(text, names, search_name=search, **KW)
    whole = pick("sim " + by_name, names, search_name=names_search({"sim " + by_name: by_name}))
    assert whole == ("" if by_name == "2" else by_name)         # a name that is only a number is a place too


@pytest.mark.parametrize("text, names, by_name", [
    ("a 2", ["Sala 1", "Sala 2"], "Sala 2"), ("a segunda", ["Runo", "Turma Segunda"], "Turma Segunda"),
    ("a terceira", ["Turma Terceira", "Runo"], "Turma Terceira")], ids=repr)
def test_a_name_and_a_place_that_agree_pick_it(text, names, by_name):
    """The last list has no third place, so only the name is said."""
    assert pick(text, names, search_name=names_search({text: by_name})) == by_name


def by_words(query, entries, *, said=""):
    """A host's search: the one entry with the most words of the message. A tie is in doubt."""
    typed = set(tokens(query))
    score = {i: len(typed & set(tokens(label))) for i, label in entries}
    best = [i for i in score if score[i] == max(score.values())]
    if not max(score.values()):
        return SimpleNamespace(outcome="none", chosen=None)
    if len(best) > 1:
        return SimpleNamespace(outcome="ask", chosen=None)
    return SimpleNamespace(outcome="sure", chosen=SimpleNamespace(id=best[0]))


def by_rare_words(query, entries, *, said=""):
    """Another host's search: the one name that is there whole, else the one entry with the most words that
    not every entry has. It never looks at the words it did not use."""
    typed, names = tokens(query), [label for _id, label in entries]
    there = [n for n in names if any(typed[i:i + len(tokens(n))] == tokens(n) for i in range(len(typed)))]
    there = [n for n in there if not any(n != o and set(tokens(n)) < set(tokens(o)) for o in there)]
    common = set.intersection(*(set(tokens(n)) for n in names))
    score = {n: len((set(tokens(n)) - common) & set(typed)) for n in names}
    best = there or [n for n in names if score[n] == max(score.values()) and score[n]]
    if len(best) == 1:
        return SimpleNamespace(outcome="sure", chosen=SimpleNamespace(id=best[0]))
    return SimpleNamespace(outcome="ask" if best else "none", chosen=None)


#: What the message says: a number or an ordinal alone, or one right after a word of a name.
ALONE = ["", "a ", "sim, a ", "isso, é a "]
NUMBERS = {"1": 0, "primeira": 0, "2": 1, "segunda": 1, "terceira": 2, "12": None, "21": None}


def test_no_number_picks_another_option():
    """Every list of two or three names that carry numbers, every answer with one, four searches. A number
    alone picks the name that has it or the option in that place, and nobody when they are two. After a
    word of a name it is a number of the name, compared whole. In doubt the pick is nobody."""
    pool = ["Sala 1", "Sala 2", "Sala 12", "Turma 12", "Turma Segunda", "Runo", "2"]
    seen = picked = asked = 0
    for names in (list(p) for k in (2, 3) for p in itertools.permutations(pool, k)):
        for (lead, room), (number, at) in itertools.product(
                [*((lead, "") for lead in ALONE), ("a ", "sala"), ("sim, a ", "turma"), ("", "turma")], NUMBERS.items()):
            text = f"{lead}{room} {number}".strip()
            if room:
                right = {n for n in names if tokens(n) == [room, number]}
            else:
                has = {n for n in names if number in tokens(n)}
                right = has | ({names[at]} if at is not None and at < len(names) else set())
                right = right if len(right) == 1 else set()
            for search in (None, names_search({}), by_words, by_rare_words):
                got = pick(text, names, search_name=search)
                seen, picked, asked = seen + 1, picked + bool(got), asked + (not got)
                assert got == "" or {got} == right, (text, names, got)
                assert c.asks_again(text, names, search_name=search, **KW) == (
                    not got and (not room or room in tokens(" ".join(names)))), (text, names)
    assert seen == 49392 and picked > 10000


@pytest.mark.parametrize("text, names, by_name, got", [
    ("sim, a 2", ["Sala 2", "Sala 1"], "Sala 2", ""), ("sim, a 2", ["Sala 1", "Sala 2"], "Sala 2", "Sala 2"),
    ("turma 2", ["Turma 12", "Runo"], "Turma 12", ""), ("a turma 2", ["Runo", "Turma 12"], "Turma 12", ""),
    ("yes, turma 1", ["Turma 12", "Runo"], "Turma 12", ""), ("turma 12", ["Runo", "Turma 12"], "Turma 12", "Turma 12"),
    ("a Sala 2", ["Sala 2", "Sala 1"], "Sala 2", "Sala 2"), ("a sala 2", ["Sala 2 Azul", "Sala 1"], "Sala 2 Azul", "Sala 2 Azul"),
    ("1 - Ola Brim", NAMES, "Ola Brim", "Ola Brim"), ("terceira: Runo Teske", NAMES, "Runo Teske", "Runo Teske"), ("2 - Runo Teske", NAMES, "Runo Teske", ""),
    ("Ola Brim 1", NAMES, "Ola Brim", ""), ("1 - Runo", ["Runo", "Sala 1"], "Runo", ""), ("a terceira, Teske", NAMES, "Runo Teske", ""),
    ("Ola Brim, Runo", NAMES, "Ola Brim", ""), ("Ola Brim", NAMES, "Ola Brim", "Ola Brim"), ("Brim", NAMES, "Ola Brim", ""),
    ("Ola Teske", NAMES, "Ola Brim Teske", "Ola Brim Teske"), ("sim, Runo", NAMES, "Runo Teske", "Runo Teske"),
    ("a sala", ["Sala A", "Sala B"], "Sala A", ""), ("a", ["Sala A", "Sala B"], "Sala A", ""),
    ("sala a", ["Sala A", "Sala B"], "Sala A", "Sala A"), ("a sala b", ["Sala A", "Sala B"], "Sala B", "Sala B"),
    ("a 12", ["Turma 12", "Runo"], "Turma 12", "Turma 12"), ("ok", ["Sala A", "Sala B"], "Sala A", "")], ids=repr)
def test_a_search_is_held_to_every_word_of_the_message(text, names, by_name, got):
    """Whatever the search answers, a word or a number it did not use may say another option."""
    assert pick(text, names, search_name=names_search({text: by_name})) == got
    assert got or c.asks_again(text, names, search_name=names_search({text: by_name}), **KW)


def test_no_answer_picks_one_name_against_another():
    """Every list of two or three hard names, every short answer, four searches: a pick is never the
    name of one option and the place of another."""
    pool = ["Sala 1", "Sala 2", "Sala 3", "Sala A", "Turma Segunda", "Turma Terceira", "2", "O Clube", "Runo"]
    place = {"1": 0, "primeira": 0, "2": 1, "segunda": 1, "terceira": 2}
    answers = [f"{lead}{word}" for lead in ("", "a ", "é a ", "sim, a ") for word in place]
    seen = picked = 0
    for names in (list(p) for k in (2, 3) for p in itertools.permutations(pool, k)):
        for text in answers:
            typed = set(tokens(text))
            at = place[tokens(text)[-1]]
            named = {n for n in names if typed & set(tokens(n))}
            for search in (None, names_search({}), by_words, by_rare_words):
                got = pick(text, names, search_name=search)
                seen += 1
                picked += bool(got)
                assert got in ("", *names[at:at + 1], *(named if at >= len(names) else ())), (text, names)
                assert got in ("", text) or not {n for n in named if set(tokens(n)) & typed - {"a"}} - {got}, (text, names, got)
                assert got or named or at >= len(names) or text.startswith("sim"), (text, names)
                assert c.asks_again(text, names, search_name=search, **KW) is not bool(got)
    assert seen == 46080 and picked > 5000


def test_a_name_that_is_not_listed_picks_nobody():
    for names in itertools.permutations(["Sala 1", "Sala 2", "Runo"]):
        for text in ("a Sala 3", "Sala", "Brim", "a Brim", "4", "a 4"):
            for search in (None, names_search({}), by_words):
                assert pick(text, list(names), search_name=search) == "", (text, names)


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
