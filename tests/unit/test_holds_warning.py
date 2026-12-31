"""A proposal shown with a warning is remembered as one, and shown again with it. Everything here is invented."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from cogno_soma.holds import decision as d
from cogno_soma.holds import reproposal as r
from tests.unit._holds_kit import POST, RULES, call, fold, state

LINE = "Ainda tenho algo pendente: aviso para a Sala Azul. Posso seguir?"
WARNED = "Montei o recado, mas uma parte não deu para checar. Avise se algo não bate: aviso para a Sala Azul. Posso enviar assim?"
OPENING = WARNED.partition("aviso para a Sala")[0]
LIVE = dict(fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)


def step(text, *held):
    kw = dict(rules=RULES, **LIVE)
    return d.hold_drop_reason(state(*held), text, **kw) or d.decide_hold(state(*held), text, **kw)


# ── the mark ──────────────────────────────────────────────────────────────────────────────────

def test_the_mark_is_on_the_rows_and_only_the_literal_is_one():
    marked = r.mark_warned([POST, call("ping")])
    assert marked == [{**POST, r.WARNED_KEY: True}, {**call("ping"), r.WARNED_KEY: True}] and r.WARNED_KEY not in POST
    assert r.shown_with_a_warning(marked) and r.shown_with_a_warning([POST, marked[1]])
    for rows in ([POST], [], None, 5, "x", [None, 5], [{**POST, r.WARNED_KEY: 1}], [{**POST, r.WARNED_KEY: "yes"}]):
        assert not r.shown_with_a_warning(rows)
    assert r.mark_warned(None) == [] and r.mark_warned(["x"]) == ["x"]
    # It goes with the row to the turn that runs it.
    assert d.confirm_stamp(marked[:1])[d.mk.EGO_CONFIRMED_CALLS] == marked[:1]


def test_the_line_that_shows_it_again_keeps_the_warning():
    marked = r.mark_warned([POST])
    assert r.line_of(marked, line=LINE, warned=WARNED) == WARNED
    assert r.line_of([call("ping"), *marked], line=LINE, warned=WARNED) == WARNED
    assert r.line_of([POST], line=LINE, warned=WARNED) == LINE
    assert r.line_of(marked, line=LINE, warned="") == "", "never as if somebody had checked it"


# ── a question about the warning refuses nothing ──────────────────────────────────────────────

ASKED = ["qual parte você não conseguiu conferir?", "o que vc nao conseguiu conferir", "que parte não deu pra checar?",
         "e por que não foi possível verificar", "não pôde conferir o quê?", "como assim não consegui confirmar?"]
REFUSED = ["não", "não envia, tá?", "não consegui conferir", "qual parte? não, deixa", "👎",
           "não envia, o que não conseguiu conferir?"]


@pytest.mark.parametrize("text", ASKED)
def test_asking_what_could_not_be_checked_keeps_the_proposal(text):
    assert step(text, *r.mark_warned([POST])) == d.HOLD_CARRY
    assert step(text, POST) == d.DROP_NEGATIVE, "with no warning there is nothing of that to ask about"


@pytest.mark.parametrize("text", REFUSED)
def test_any_other_no_still_refuses(text):
    assert step(text, *r.mark_warned([POST])) == step(text, POST) == d.DROP_NEGATIVE


@pytest.mark.parametrize("text", ["which part couldn't you check?", "what did you not check?",
                                  "¿qué parte no pudiste verificar?", "no entiendo, ¿qué parte?"])
def test_in_the_other_two_languages_it_never_was_a_refusal(text):
    assert step(text, *r.mark_warned([POST])) == step(text, POST) == d.HOLD_CARRY


@pytest.mark.parametrize("text, verdict", [("sim", d.HOLD_RELEASE), ("yes", d.HOLD_RELEASE), ("sí", d.HOLD_RELEASE),
                                           ("no", d.DROP_NEGATIVE), ("sim, às 16h", d.DROP_COUNTER_HOUR)])
def test_the_mark_changes_no_other_answer(text, verdict):
    assert step(text, *r.mark_warned([POST])) == step(text, POST) == verdict


# ── the opening of the line names nothing ─────────────────────────────────────────────────────

def drop(question, line, **more):
    ctx = NS(metadata={r.LINE_KEY: line}, superego_result=NS(response=f"Custa 10. {question}"))
    done = r.drop_confirmation_question(ctx, fold=fold, own_words={"ainda", "posso"}, **more)
    assert ctx.superego_result.response == ("Custa 10." if done else f"Custa 10. {question}")
    return done


def test_a_word_of_the_opening_is_yours_and_the_same_word_in_what_is_held_is_read():
    question = "Quer que eu avise a secretaria?"
    assert drop(question, WARNED), "an opening nobody declared is read as names"
    for openings in ([OPENING], OPENING, ["Montei", OPENING, ""], ["Outra coisa: ", OPENING]):
        assert not drop(question, WARNED, openings=openings)
    held = OPENING + "Avise a turma da sala 204. Posso enviar assim?"
    assert drop(question, held, openings=[OPENING])
    assert drop("Posso avisar a Sala Azul?", WARNED, openings=[OPENING])
    assert not drop(question, LINE, openings=[OPENING]) and drop("Posso avisar a Sala Azul?", LINE, openings=[OPENING])
