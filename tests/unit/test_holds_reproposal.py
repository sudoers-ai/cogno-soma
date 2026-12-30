"""``cogno_soma.holds.reproposal``: a yes releases only what the contact has just read."""

from __future__ import annotations

import logging
from types import SimpleNamespace as NS

import pytest

from cogno_soma.holds import reproposal as r
from cogno_soma.holds.decision import HELD_UNDELIVERED_KEY, REPROPOSED_TURN_KEY as MARK, decide_hold
from tests.unit._holds_kit import FACTS, POST, RULES, fold, state

LINE = "Ainda falta confirmar: aviso para Runo Teske. Posso seguir?"
OWN = {"ainda", "posso"}


def boom(*_a, **_k):
    raise RuntimeError("a contact's own words")


def turn(line=LINE, response="", **more):
    base = dict(metadata={} if line is None else {r.LINE_KEY: line}, superego_result=NS(response=response),
                stop_reason="completed", needs_handoff=False)
    return NS(**{**base, **more})


# ── the mark ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("mark, turn_no, expected", [
    (3, 3, True), (0, 0, True), (3, 4, False), (4, 3, False), (None, 3, False), (3, None, False),
    (None, None, False), (True, True, False), (1, True, False), (True, 1, False), ("3", "3", False),
    (3.0, 3, False), (-1, -1, False)], ids=repr)
def test_only_the_last_turn_showed_it(mark, turn_no, expected):
    assert r.shown({MARK: mark}, turn=turn_no) is expected


def test_no_state_showed_nothing():
    assert not r.shown(None, turn=1) and not r.shown({}, turn=None) and not r.shown(5, turn=1)


def test_the_mark_is_written_and_struck():
    state = {"held": [1]}
    assert r.stamp(state, turn=4) and state == {"held": [1], MARK: 4} and r.shown(state, turn=4)
    assert r.forget(state) == {"held": [1]} and state[MARK] == 4
    assert r.forget({"held": [1]}) is None and r.forget(None) is None
    for turn_no in (None, True, "4", -1):
        clean: dict = {}
        assert not r.stamp(clean, turn=turn_no) and clean == {}


def test_a_proposal_that_never_arrived_is_answered_by_no_yes_until_it_is_shown_again():
    """The channel could not send the reply that had it, and whoever delivers says so in the state."""
    held = {**state(POST), MARK: 4, HELD_UNDELIVERED_KEY: True}
    facts = dict(rules=RULES, fresh=True, proactive=False, asks_persona=False, other_target=False, unread=False)
    for shown in (True, r.shown(held, turn=4), False):
        assert decide_hold(held, "sim", reproposed=shown, **facts) == "carry"
    assert decide_hold(held, "não", reproposed=True, **facts) == "drop"
    assert not r.stamp(held, turn=None) and held[HELD_UNDELIVERED_KEY] is True, "a turn with no number shows nothing"
    assert r.stamp(held, turn=5) and HELD_UNDELIVERED_KEY not in held
    assert decide_hold(held, "sim", reproposed=r.shown(held, turn=5), **facts) == "release"


# ── the line ──────────────────────────────────────────────────────────────────────────────────

def test_the_arguments_a_line_may_show():
    args = {"person": "Ola", "body": "oi", "at": "9"}

    def form(tool, args_):
        return r.formed_arguments(tool, args_, facts=FACTS, shown=str.upper,
                                  inline=lambda text, name: f"{name}:{text}")
    assert form("tell", args) == {"person": "OLA", "body": "tell:oi", "at": "9"}
    assert args["person"] == "Ola"
    assert form("erase", {"": "x", None: "y"}) == {"": "x", None: "y"}
    assert form("tell", {"at": "9"}) == {"at": "9"} and form("earn", args) == args and form("tell", None) == {}
    with pytest.raises(RuntimeError):
        r.formed_arguments("tell", args, facts=FACTS, shown=boom, inline=boom)


@pytest.mark.parametrize("what, expected", [("aviso para Ola", True), ("this action", False),
                                            (" this action ", False), ("", False), (None, False)], ids=repr)
def test_a_line_that_names_nothing_shows_nothing(what, expected):
    assert r.names_something(what, unnamed="this action") is expected


def test_the_line_goes_below_the_reply():
    assert r.place("Oi. \n", LINE) == f"Oi.\n\n{LINE}" and r.place(" ", LINE) == LINE == r.place(None, LINE)
    assert r.place("Oi. \n", "") == "Oi. \n" == r.place("Oi. \n", None)
    assert r.delivered("Oi.", turn()) == f"Oi.\n\n{LINE}"
    assert r.delivered("Oi.", turn(5)) == "Oi." == r.delivered("Oi.", NS(metadata=None))


# ── the voice's own question ──────────────────────────────────────────────────────────────────

def drop(response, line=LINE, fold_=fold, **more):
    ctx = turn(line, response, **more)
    return r.drop_confirmation_question(ctx, fold=fold_, own_words=OWN), ctx


@pytest.mark.parametrize("question", ["Posso avisar o Runo?", "Posso prosseguir?", "Posso enviar essa mensagem?",
                                      "Posso avisar a TESKE? Posso seguir?"])
def test_the_same_question_is_asked_once(question, caplog):
    with caplog.at_level(logging.INFO):
        dropped, ctx = drop(f"Custa 10. {question}")
    assert dropped and ctx.superego_result.response == "Custa 10."
    assert drop("Custa 10. Posso avisar a Lu?", "Falta o aviso para Lu. Posso?")[0]
    assert r.trace_section(ctx.metadata[r.TRACE_KEY]) == {"question_dropped": True}
    assert "hold_reproposal_question_dropped" in caplog.text and "Runo" not in caplog.text


@pytest.mark.parametrize("response, line", [
    ("Custa 10. Posso enviar o endereço?", LINE), ("Posso avisar o Runo? Custa 10.", LINE),
    ("Posso avisar o Runo?", LINE), ("Custa 10.", LINE), ("", LINE), ("Custa 10. Posso avisar o Runo?", ""),
    ("Custa 10. Posso prosseguir?", ""), ("Custa 10. Posso prosseguir?", None),
    ("Custa 10. Posso avisar o Runo?", None), ("Custa 10. Posso avisar o Runo?", "Falta a reserva. Posso?"),
    ("Custa 10. Posso avisar a turma?", "Ainda falta o aviso de A. Posso?"),
    ("Custa 10. Posso avisar o falta?", LINE)],
    ids=["another-object", "not-at-the-end", "only-it", "none", "empty", "no-line", "go-on", "go-on-no-key",
         "no-key", "no-name",
         "one-letter", "not-a-name"])
def test_a_question_that_stays(response, line):
    dropped, ctx = drop(response, line)
    assert not dropped and ctx.superego_result.response == response and r.TRACE_KEY not in ctx.metadata


def test_a_cut_that_cannot_be_made_leaves_the_reply(caplog):
    dropped, ctx = drop("Custa 10. Posso avisar o Runo?", fold_=boom)
    assert not dropped and ctx.superego_result.response.endswith("Runo?")
    assert "error=RuntimeError" in caplog.text and "own words" not in caplog.text
    assert not drop("x", superego_result=None)[0]
    caplog.clear()
    assert not r.drop_confirmation_question(NS(metadata=None), fold=fold, own_words=OWN)
    assert not caplog.records


# ── settling ──────────────────────────────────────────────────────────────────────────────────

def settle(ctx, reply="Oi.", step_reply="Oi.", voiced=True, refused=False, state=None):
    new_state = {MARK: 4, "held": [1]} if state is None else state
    line = r.settle(ctx, reply, step_reply=step_reply, voiced=voiced, new_state=new_state,
                    handoff_refused=refused)
    return line, MARK in new_state, (ctx.metadata or {}).get(r.TRACE_KEY, {}).get("line")


def test_only_a_turn_with_a_line_or_a_mark_to_settle_is_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        settle(turn(None), state={}, reply="Outra.")
        assert settle(turn(None)) == settle(turn(metadata=None)) == ("", True, None) and not caplog.records
        settle(turn())
        settle(turn(None), reply="Outra.")
    assert [x.getMessage() for x in caplog.records] == [
        "hold_reproposal outcome=added", "hold_reproposal outcome=skipped:swapped"]


def test_the_steps_own_reply_shows_it():
    assert settle(NS(metadata={r.LINE_KEY: LINE})) == (LINE, True, "added")
    ctx = turn()
    assert settle(ctx) == (LINE, True, "added") and r.LINE_KEY not in ctx.metadata
    assert settle(turn(), state={}) == (LINE, False, "added")
    assert settle(turn(None)) == ("", True, None)
    assert settle(turn(None), state={}) == ("", False, None)
    assert settle(turn(5)) == ("", True, None)


@pytest.mark.parametrize("kw", [dict(reply="Outra."), dict(voiced=False), dict(voiced=None), dict(voiced=1)],
                         ids=repr)
def test_another_reply_takes_the_mark_back(kw):
    assert settle(turn(), **kw) == ("", False, "skipped:swapped")
    assert settle(turn(None), **kw) == ("", False, None)


@pytest.mark.parametrize("more", [dict(stop_reason="human_handoff"), dict(needs_handoff=True)], ids=repr)
def test_a_handoff_takes_the_mark_back(more):
    assert settle(turn(**more)) == ("", False, "skipped:handoff")
    assert settle(turn(**more), refused=1) == ("", False, "skipped:handoff")
    assert settle(turn(**more), refused=True) == (LINE, True, "added")
    assert settle(turn(**more), refused=True, reply="Outra.") == ("", False, "skipped:handoff")


def test_in_doubt_there_is_no_mark(caplog):
    class Broken(NS):
        @property
        def stop_reason(self):
            boom()
    state = {MARK: 4}
    ctx = Broken(metadata={r.LINE_KEY: LINE})
    with caplog.at_level(logging.DEBUG):
        assert r.settle(ctx, "a", step_reply="a", voiced=True, new_state=state, handoff_refused=False) == ""
    assert state == {} and "error=RuntimeError" in caplog.text and "own words" not in caplog.text


# ── the trace ─────────────────────────────────────────────────────────────────────────────────

def test_the_trace_has_closed_words():
    ctx = NS(metadata={r.TRACE_KEY: 5})
    r.note(ctx, shown_again=True)
    r.note(ctx, line="added", text="a text")
    assert r.shown_again(ctx)
    assert r.trace_section(ctx.metadata[r.TRACE_KEY]) == {"line": "added", "shown_again": True}
    assert r.trace_section({"line": "x", "yes_held_back": 1}) == {} == r.trace_section(None)
    assert r.trace_section({"line": ["added"], "yes_held_back": True}) == {"yes_held_back": True}
    assert not r.shown_again(NS(metadata={r.TRACE_KEY: {"shown_again": 1}})) and not r.shown_again(NS())
    r.note(NS(metadata=None), line="added")
    assert r.LINE_OUTCOMES == {"added", "unmarked", *(f"skipped:{x}" for x in r.REASONS)}
