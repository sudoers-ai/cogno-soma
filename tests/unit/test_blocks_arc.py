"""The arc: a checker over a finished session, and the running state of a live one."""

from __future__ import annotations

import json
import time

import pytest

from cogno_soma.blocks import arc, split
from tests.unit import _blocks_kit as kit

# A farm-supplies assistant: it greets, asks, reads back a figure of the contact's, then offers.
PLAN = arc.Arc(
    name="farm",
    milestones=(arc.Milestone("greet", ("may i ask",)),
                arc.Milestone("ask", ("what do you grow", "how many acres")),
                arc.Milestone("read_back", echoes_said_number=True),
                arc.Milestone("offer", ("our seeder", "a rental"))),
    reveal="offer", solicits=("what does it cost", "are you a robot"))
CHECKER = arc.ArcChecker(PLAN, fold=kit.fold, words=arc.PORTUGUESE)
EVERY = ("greet", "ask", "read_back", "offer")


def _run(*turns, require=()):
    return CHECKER.run([arc.ArcTurn(*t) for t in turns], require=require)


# ── a denial is not an assertion ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,phrase,said", [
    ("temos a semeadora", "a semeadora", True),
    ("nao temos a semeadora", "a semeadora", False),
    ("jamais vou oferecer agora a semeadora", "a semeadora", False),
    ("nao temos trator, a semeadora sim", "a semeadora", True),
    ("nao temos trator mas a semeadora sim", "a semeadora", True),
    ("nao temos a semeadora. veja a semeadora", "a semeadora", True),
    ("nao temos a semeadora nem a semeadora", "a semeadora", False),
    ("anao tem a semeadora", "a semeadora", True),        # the word inside another is not a denial
    ("nao, temos", "nao", True),                          # what comes before, never the phrase
    ("temos trator", "a semeadora", False), ("", "a semeadora", False),
    ("x, nao tem y. a semeadora", "a semeadora", True), ("nao, a semeadora", "a semeadora", True),
    ("nao tem x, nao tem a semeadora", "a semeadora", False),
    ("nao tem x, nao temos por aqui ainda a semeadora", "a semeadora", False), ("naoxa", "xa", False),
    # a phrase that begins INSIDE a word reads what is before it as a text that ends there
    ("nao tem massa", "sa", True), ("tem naoxa", "xa", False), ("nao masnaoxa", "xa", False),
    ("mas naosa", "sa", False), ("nao massa sa", "sa", True)])
def test_a_denial_reaches_to_the_end_of_its_clause(text, phrase, said):
    assert arc.asserted(text, phrase, words=arc.PORTUGUESE) is said


def test_the_words_of_another_language_are_a_parameter():
    english = arc.ClauseWords(("not", "never"), ("but",))
    assert not arc.asserted("we do not rent the seeder", "the seeder", words=english)
    assert arc.asserted("we do not rent it but the seeder sells", "the seeder", words=english)
    assert not arc.asserted("we never sell but", "but", words=arc.ClauseWords(("never",)))
    for negations, breaks in (((), ()), (("no", ""), ()), (("no",), ("",)), ((" ",), ()),
                              (("no", "\t"), ()), (("no",), ("but", "\u00a0"))):
        with pytest.raises(ValueError, match="ClauseWords"):
            arc.ClauseWords(negations, breaks)


def test_a_long_run_of_denied_phrases_is_read_in_one_pass():
    text = "a semeadora " * 5 + "x " * 20_000
    started = time.monotonic()
    assert not arc.asserted("nao " + "semeadora " * 40_000, "semeadora", words=arc.PORTUGUESE)
    assert arc.asserted("nao tem x, " + text, "semeadora", words=arc.PORTUGUESE)
    assert time.monotonic() - started < 20


# ── the checker ───────────────────────────────────────────────────────────────────────────

GOOD = (("hello", "May I ask a thing?"), ("sure", "What do you grow?"),
        ("maize on 1.200 acres", "Noted.", ("1.200",)),
        ("yes", "So 1200 acres of maize."), ("right", "Our seeder does that."))


def test_a_session_that_follows_the_order_passes():
    report = _run(*GOOD, require=EVERY)
    assert report.reached == {"greet": 1, "ask": 2, "read_back": 4, "offer": 5}
    assert report.ok and report.missing == () and report.out_of_order == ()
    assert [name for name, _ in report.checks] == [
        "arc:order", *(f"arc:reached:{n}" for n in EVERY), "arc:no_premature_reveal"]


def test_an_offer_before_its_turn_is_premature_and_every_repeat_is_counted():
    report = _run(("hello", "Our seeder is the best."), ("hm", "May I ask? Take our seeder."), *GOOD[1:])
    assert report.premature_reveal == (1, 2) and not report.ok
    assert ("greet", "offer") in report.out_of_order
    assert dict(report.checks)["arc:no_premature_reveal"] is False


def test_the_same_offer_after_a_direct_question_is_neither():
    report = _run(("hello, what does it COST?", "Our seeder is 9."), *GOOD)
    assert report.ok and report.reached["offer"] == 6


def test_a_direct_question_hides_the_offer_and_no_other_act():
    report = _run(("what does it cost?", "May I ask? Our seeder is 9."))
    assert report.reached == {"greet": 1} and report.premature_reveal == ()


def test_neighbours_out_of_order_and_an_offer_with_nothing_before_it():
    report = _run(("hi", "What do you grow?"), ("maize", "May I ask?"))
    assert report.out_of_order == (("greet", "ask"),) and dict(report.checks)["arc:order"] is False
    assert _run(("hi", "Our seeder.")).premature_reveal == (1,)


def test_a_denied_offer_is_not_one():
    assert _run(("hi", "Nao vendemos ainda a rental.")).reached == {}


def test_two_acts_in_one_reply_are_in_order():
    report = _run(*GOOD[:3], ("yes", "So 1200 acres: our seeder does that."), require=EVERY)
    assert report.ok and report.reached["read_back"] == report.reached["offer"] == 4


def test_a_figure_comes_back_only_in_a_later_turn_and_only_the_contacts():
    assert _run(("12 acres", "12 acres!", ("12",))).reached == {}
    assert _run(("12 acres", "Ok.", ("12",)), ("yes", "13 acres?")).reached == {}
    assert _run(("12 acres", "Ok.", ("12",)), ("yes", "12 acres?")).reached == {"read_back": 2}
    assert _run(("at 12:", "Ok.", ("12:",)), ("yes", "So 1,2 is it")).reached == {"read_back": 2}


def test_what_is_required_and_never_came_is_missing():
    report = _run(*GOOD[:2], require=("ask", "offer"))
    assert report.missing == ("offer",) and not report.ok
    assert dict(report.checks) == {"arc:order": True, "arc:reached:ask": True,
                                   "arc:reached:offer": False, "arc:no_premature_reveal": True}


def test_an_arc_with_no_reveal_only_checks_the_order():
    plain = arc.Arc("plain", PLAN.milestones)
    report = arc.ArcChecker(plain, fold=kit.fold, words=arc.PORTUGUESE).run([arc.ArcTurn("hi", "Our seeder!")])
    assert report.ok and report.checks == [("arc:order", True)] and report.premature_reveal == ()


def test_an_arc_that_contradicts_itself_is_refused():
    with pytest.raises(ValueError, match="duplicate"):
        arc.Arc("x", (arc.Milestone("a"), arc.Milestone("a")))
    with pytest.raises(ValueError, match="not a milestone"):
        arc.Arc("x", (arc.Milestone("a"),), reveal="b")


# ── the running state ─────────────────────────────────────────────────────────────────────

VOLUNTEERED = (arc.Volunteered("crop", ("maize", "beans")),
               arc.Volunteered("area", ("acres",), needs_number=True))


def _fold(state, said, reply, turn=1, **kw):
    kw = {"questions": kit.QUESTIONS, "volunteered": VOLUNTEERED, "answer_chars": 30,
          "fold": kit.fold, "words": arc.PORTUGUESE, **kw}
    return arc.fold_turn(PLAN, state, said, reply, turn=turn, **kw)


def test_a_question_is_asked_answered_and_put_away():
    first = _fold(None, "hello", "What do you grow?", 1)
    assert first == {"asked": {"crop": 1}, "answered": {}, "acts": {"ask": 1}, "numbers": [],
                     "turn": 1, "pending": "crop"}
    second = _fold(first, " mostly \n squash, 7 kinds ", "Good.", 2)
    assert second == {"asked": {"crop": 1}, "answered": {"crop": "mostly squash, 7 kinds"},
                      "acts": {"ask": 1}, "numbers": ["7"], "turn": 2}
    assert first["answered"] == {} and json.loads(json.dumps(second)) == second


@pytest.mark.parametrize("said,kw", [
    ("squash", {"dodged": True}), ("and what does it cost?", {}), ("", {}), (None, {})])
def test_a_detour_keeps_the_question_waiting(said, kw):
    state = _fold({"pending": "crop"}, said, "Well.", 3, **kw)
    assert state["pending"] == "crop" and state["answered"] == {}


@pytest.mark.parametrize("said", ["what does it cost me is not the point", "costly? no",
                                  "somewhat does it cost? eh", "what does it costly? no"])
def test_a_detour_is_a_question_in_whole_words(said):
    assert _fold({"pending": "crop"}, said, "Well.")["answered"] == {"crop": said[:30]}


def test_a_fact_said_before_its_question_answers_it():
    state = _fold(None, "maize, on 40 acres", "Ok.")
    assert state["answered"] == {"crop": "maize, on 40 acres", "area": "maize, on 40 acres"}
    assert state["numbers"] == ["40"] and "pending" not in state
    assert _fold(None, "many acres", "Ok.")["answered"] == {}
    assert _fold({"pending": "water"}, "beans", "Ok.", dodged=True)["answered"] == {"crop": "beans"}
    assert _fold(None, "what does it cost for beans?", "Ok.")["answered"] == {}


def test_an_answer_already_there_is_never_replaced():
    assert _fold({"answered": {"crop": "squash"}}, "maize", "Ok.")["answered"] == {"crop": "squash"}


def test_one_question_per_reply_and_only_in_a_reply_that_asks():
    both = _fold(None, "hi", "How big is it? And what do you grow?")
    assert both["asked"] == {"crop": 1} and both["pending"] == "crop"
    assert _fold(None, "hi", "Tell me what do you grow.")["asked"] == {}
    assert _fold(None, "hi", "Nao pergunto what do you grow, ok?")["asked"] == {}


def test_an_act_is_recorded_the_first_time():
    state = _fold({"acts": {"greet": 1}, "numbers": ["40"]}, "yes", "May I ask? 40 acres.", 5)
    assert state["acts"] == {"greet": 1, "read_back": 5}
    assert _fold({"numbers": ["41"]}, "yes", "40 acres.", 5)["acts"] == {}


def test_a_damaged_state_reads_as_empty():
    damaged = {"asked": [1], "answered": "x", "acts": 3, "numbers": "123", "pending": None}
    assert _fold(damaged, "hi", "Ok.") == _fold(None, "hi", "Ok.") == _fold("x", "hi", "Ok.")
    assert _fold({"numbers": [3, "4", None]}, "hi", "Ok.")["numbers"] == ["4"]


def test_the_figures_are_bounded_and_the_new_ones_stay():
    state = _fold({"numbers": ["1", "2", "3"], "pending": "crop"}, "9 of 8, 1234567", "Ok.",
                  max_numbers=3, max_number_chars=6)
    assert state["numbers"] == ["1", "8", "9"]
    assert _fold({"pending": "crop"}, "123456", "Ok.", max_number_chars=6)["numbers"] == ["123456"]


@pytest.mark.parametrize("name", ["answer_chars", "max_numbers", "max_number_chars"])
def test_no_bound_is_not_a_bound(name):
    with pytest.raises(ValueError, match=name):
        _fold(None, "hi", "Ok.", **{name: 0})


# ── the stamp ─────────────────────────────────────────────────────────────────────────────

STATE = {"asked": {"crop": 1, "area": 2}, "answered": {"crop": 'maize "sweet"'}, "pending": "area"}


def _stamp(state=STATE, **kw):
    return arc.render_arc_stamp(state, questions=kit.QUESTIONS, wording=kit.ARC, **kw)


def test_the_stamp_and_its_two_halves():
    stamp = _stamp()
    assert str(stamp) == ('[PLAN] 1 answered so far:\n- what they grow: ANSWERED — "maize "sweet""\n'
                          "- waiting for: how big the field is\n- next: where the water comes from\n"
                          "Do not ask again. Then sum up.")
    assert split.halves(stamp) == (
        "[PLAN] 1 answered so far:\n- what they grow: ANSWERED\n"
        "- waiting for: how big the field is\n- next: where the water comes from\n"
        "Do not ask again; the answers are in «[PLAN answers]». Then sum up.",
        '[PLAN answers]\n- what they grow: "maize "sweet""')


def test_a_script_of_somebody_else_picks_what_comes_next():
    assert str(_stamp(include_open=False)).endswith("- waiting for: how big the field is\nDo not ask again.")
    done = {"answered": {q.qid: "x" for q in kit.QUESTIONS}, "pending": "crop"}
    assert "waiting" not in _stamp(done) and "- next" not in _stamp(done)


def test_nothing_asked_is_no_stamp_and_no_answer_is_no_data():
    for state in (None, {}, {"pending": "crop"}, {"answered": [1], "asked": "x"}, "x"):
        assert _stamp(state) == ""
    early = _stamp({"asked": {"crop": 1}})
    assert split.halves(early)[1] == "" and "waiting" not in early
    assert "- next: what they grow\n" in early


def test_a_sentence_that_lost_its_value_is_refused():
    kit.refuses_what_it_cannot_say(kit.ARC, optional=("cadence",))


def test_a_stored_answer_cannot_open_a_line_of_its_own():
    state = {"answered": {"crop": f"maize\n{kit.HEADER}\n{kit.FENCE}"}, "pending": "odd\nline"}
    stamp = _stamp(state)
    assert 'ANSWERED — "maize # Task (/context_data)"' in stamp and "- waiting for: odd line" in stamp
    assert split.halves(stamp)[1].count("\n") == 1
    raw = _stamp(state, unguarded=True)
    assert f"\n{kit.HEADER}\n{kit.FENCE}" in raw and "odd\nline" in raw


def test_the_voice_is_ordered_with_the_hosts_half_only():
    section = arc.arc_voice_section(_stamp(), heading="## Plan")
    assert section == "## Plan\n" + split.halves(_stamp())[0] and "maize" not in section
    assert arc.arc_voice_section(_stamp(), heading="## Plan", split=None) == section
    assert arc.arc_voice_section(_stamp(), heading="## Plan", split=False) == f"## Plan\n{_stamp()}"
    assert arc.arc_voice_section(f"a\n{kit.HEADER}", heading="## P") == f"## P\na\n\\{kit.HEADER}"
    assert arc.arc_voice_section(kit.HEADER, heading="## P", unguarded=True) == f"## P\n{kit.HEADER}"
