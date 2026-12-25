"""The closing question: when it is asked, what answers it, and what a day's measure is."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import date
from types import SimpleNamespace as NS

import pytest

from cogno_soma.dialogue import satisfaction as s
from tests.unit._dialogue import HUGE, INF, NAN, fold

DAY, NEXT = date(2031, 3, 4), date(2031, 3, 5)
T0, CAP = 1_930_000_000.0, 86_400
WROTE, READ, HUMAN = "wrote", "read", "human"
RULES = s.ClosingQuestion(
    fold=fold, admin_ids=(" Boss ",), cap_seconds=CAP, max_day_turns=4,
    outcomes=s.Outcomes(
        committed=WROTE, turn_outcome=lambda record: record["outcome"],
        is_task_turn=lambda record: record["task"],
        day_resolved=lambda rows: any(r.task for r in rows) and all(r.outcome != HUMAN for r in rows)))
GOODBYE = NS(intent=NS(intent_class="SOCIAL"), id_result=NS(goal_status="COMPLETED"), ego_result=None)
OTHER = NS(intent=NS(intent_class="ACTION_REQUEST"), id_result=NS(goal_status="COMPLETED"),
           ego_result=None)


def day_of(*turns, day=DAY, pending=None, asked_at=None):
    return {s.STATE_KEY: {"day": day.isoformat(), "turns": [list(t) for t in turns],
                          "pending": pending, "asked_at": asked_at}}


RESOLVED = day_of((True, READ))


def asks(ctx=GOODBYE, state=RESOLVED, *, rules=RULES, **changes):
    kwargs = {"day": DAY, "now": T0, "reply": "Done. Good day!", "proactive": False,
              "persona_id": "p1", "awaiting_confirmation": False, **changes}
    return rules.should_ask(ctx, state, **kwargs)


# ── the switches and the words ─────────────────────────────────────────────────────────────

def test_both_switches_have_to_be_the_literal_true():
    assert s.enabled(deployment=True, tenant=True) is True
    for off in (False, None, 1, "true", "false"):
        assert not s.enabled(deployment=True, tenant=off) and not s.enabled(deployment=off, tenant=True)


def test_the_question_speaks_the_language_of_the_reply():
    words = {"pt": "Ajudou?", "en": "Did it help?"}
    assert [s.question_for(lang, words, fallback="pt") for lang in ("en-GB", "EN", "PT", "", None, "de")] == [
        "Did it help?", "Did it help?", "Ajudou?", "Ajudou?", "Ajudou?", "Ajudou?"]
    with pytest.raises(KeyError):
        s.question_for("de", words, fallback="es")


@pytest.mark.parametrize("reply, ends", [("All good?", True), ("(ok?) ", True), ("«Mais?» ", True),
                                         ("Why? Done.", False), ("", False), (None, False)], ids=repr)
def test_a_reply_that_ends_asking(reply, ends):
    assert s.ends_with_a_question(reply) is ends


# ── the answer ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("message, value", [
    ("Sim!", 1), ("¡Sí!", 1), (" sim,  ajudou... ", 1), ("\U0001F44D\U0001F3FD", 1), ("Yes, it helped", 1),
    ("NÃO.", -1), ("Didn\u2019t help", -1), ("\U0001F44E\ufe0f", -1), ("No me ayudó", -1),
    ("sim, mas falta o vaso", None), ("ok", None), ("", None), (None, None), ("...", None),
    ("nao sei", None), ("! . !", None)], ids=repr)
def test_only_a_whole_message_of_the_lexicon_is_an_answer(message, value):
    assert RULES.answer_of(message) == value


def test_a_very_long_message_costs_one_pass():
    assert RULES.answer_of("! " * 200_000 + "sim" + " ." * 200_000) == 1


def test_an_answer_needs_a_question_asked_today():
    asked = {"day": DAY.isoformat(), "turn_n": 4}
    state = day_of((True, READ), pending=asked, asked_at=T0)
    assert RULES.pending_answer(state, day=DAY, message="sim") == (asked, 1)
    assert RULES.pending_answer(state, day=DAY, message="não") == (asked, -1)
    assert RULES.pending_answer(state, day=DAY, message="qual o preço?") is None
    assert RULES.pending_answer(state, day=NEXT, message="sim") is None
    assert RULES.pending_answer(RESOLVED, day=DAY, message="sim") is None
    after = RULES.consume(state, day=DAY)
    assert after == {"day": DAY.isoformat(), "turns": [[True, READ]], "pending": None, "asked_at": T0}


def test_something_said_outside_a_turn_takes_the_question_back():
    state = {**day_of((True, READ), pending={"turn_n": 4}, asked_at=T0), "other": 1}
    dropped = RULES.drop_pending(state)
    assert dropped == {**day_of((True, READ), asked_at=T0), "other": 1}
    assert state[s.STATE_KEY]["pending"] == {"turn_n": 4}          # a copy: the caller's is untouched
    assert RULES.drop_pending(RESOLVED) == RESOLVED and RULES.drop_pending(None) == {}


# ── when it asks ───────────────────────────────────────────────────────────────────────────

def test_it_asks_when_the_conversation_closes_and_the_day_is_resolved():
    assert asks() is True
    assert asks(OTHER, None, this_outcome=WROTE) is True           # this turn is the task
    assert asks(OTHER) is False
    ongoing = NS(intent=NS(intent_class="SOCIAL"), id_result=NS(goal_status="ONGOING"), ego_result=None)
    assert asks(ongoing) is False and asks(NS()) is False
    unnamed = replace(RULES, outcomes=replace(RULES.outcomes, committed=""))
    assert asks(OTHER, rules=unnamed) is False                     # "" is no outcome, whoever says it
    assert asks(OTHER, this_outcome=READ) is False


@pytest.mark.parametrize("state, wrote", [
    (None, ""), (day_of((False, READ)), ""), (day_of((True, READ), (True, HUMAN)), ""),
    (day_of((True, HUMAN)), WROTE), (day_of((True, READ), day=NEXT), "")],
    ids=["no day", "no task", "a person took over", "took over, then wrote", "another day"])
def test_a_day_that_is_not_resolved_is_not_asked_about(state, wrote):
    assert asks(state=state, this_outcome=wrote) is False


@pytest.mark.parametrize("changes", [
    {"proactive": True}, {"proactive": None}, {"awaiting_confirmation": True},
    {"awaiting_confirmation": {"tool": "x"}}, {"awaiting_confirmation": None}, {"reply": "  "},
    {"reply": None}, {"reply": "More?"}, {"persona_id": "BOSS"}, {"persona_id": " boss"}, {"persona_id": ""},
    {"persona_id": None}, {"now": None}, {"now": INF}],
    ids=lambda changes: "-".join(f"{key}={value}" for key, value in changes.items()))
def test_each_of_these_is_a_reason_not_to_ask(changes):
    assert asks(**changes) is False


def test_a_proposal_on_the_table_is_a_reason_not_to_ask():
    held = NS(**{**vars(GOODBYE), "ego_result": NS(pending_confirmation=[{"tool": "x"}])})
    assert asks(held) is False
    assert asks(NS(**{**vars(GOODBYE), "ego_result": NS(pending_confirmation=None)})) is True


@pytest.mark.parametrize("asked_at, again", [
    (None, True), (T0 - CAP, True), (T0 - CAP + 1, False), (T0 + 5, False), ("yesterday", False),
    (0, False), (NAN, False), (HUGE, False)],
    ids=["never", "at the cap", "inside", "clock back", "text", "zero", "nan", "huge"])
def test_nobody_is_asked_twice_within_the_cap(asked_at, again):
    assert asks(state=day_of((True, READ), asked_at=asked_at)) is again


def test_a_full_ledger_may_have_lost_the_turn_a_person_took_over():
    full = day_of(*[(True, READ)] * 4)
    assert asks(state=full) is False
    assert asks(state=full, ask_after_a_full_ledger=1) is False
    assert asks(state=full, ask_after_a_full_ledger=True) is True
    assert asks(state=day_of(*[(True, READ)] * 3)) is True


def test_a_persona_nobody_named_is_asked_about_only_by_option():
    assert asks(persona_id=None, ask_for_an_unnamed_persona=True) is True
    assert asks(persona_id=None, ask_for_an_unnamed_persona="yes") is False
    assert asks(persona_id="boss", ask_for_an_unnamed_persona=True) is False


def test_a_rule_that_fails_does_not_ask_and_says_so(caplog):
    broken = replace(RULES, outcomes=replace(RULES.outcomes, day_resolved=lambda rows: rows["x"]))
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert asks(rules=broken) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", "closing_question_unread error=TypeError")]
    truthy = replace(RULES, outcomes=replace(RULES.outcomes, day_resolved=lambda rows: "yes"))
    assert asks(rules=truthy) is False


# ── the ledger ─────────────────────────────────────────────────────────────────────────────

def after(state, *, asked, now=T0, outcome=READ, day=DAY):
    return RULES.after_turn(state, day=day, record={"task": True, "outcome": outcome}, asked=asked,
                            now=now, turn_n=7)


def test_a_turn_is_written_to_its_day():
    first = after(None, asked=True)
    assert first == {"day": "2031-03-04", "turns": [[True, READ]], "asked_at": T0,
                     "pending": {"day": "2031-03-04", "turn_n": 7}}
    state = {s.STATE_KEY: json.loads(json.dumps(first))}
    assert after(state, asked=False, now=T0 + 9, outcome=WROTE) == {
        "day": "2031-03-04", "turns": [[True, READ], [True, WROTE]], "asked_at": T0, "pending": None}
    assert after(state, asked=False, day=NEXT) == {
        "day": "2031-03-05", "turns": [[True, READ]], "asked_at": T0, "pending": None}


def test_the_ledger_keeps_the_last_turns():
    state = day_of(*[(False, str(n)) for n in range(4)])
    assert [turn[1] for turn in after(state, asked=False)["turns"]] == ["1", "2", "3", READ]


def test_a_damaged_ledger_is_read_as_far_as_it_goes():
    state = {s.STATE_KEY: {"day": DAY.isoformat(), "turns": ["xy", [1], [True, READ]], "pending": "x"}}
    assert RULES.consume(state, day=DAY)["turns"] == [[True, READ]]
    assert RULES.pending_answer(state, day=DAY, message="sim") is None
    for raw in (None, 3, *({"day": DAY.isoformat(), "turns": turns} for turns in ("x", 5, None))):
        assert RULES.consume({s.STATE_KEY: raw}, day=DAY)["turns"] == []


def test_a_question_that_was_asked_needs_a_clock():
    for now in (None, NAN, 0):
        with pytest.raises(ValueError, match="now"):
            after(None, asked=True, now=now)
        assert after(None, asked=False, now=now)["asked_at"] is None


def test_an_unreadable_stamp_starts_the_cap_again():
    assert after(None, asked=False)["asked_at"] is None            # never asked is not unreadable
    assert after(day_of(asked_at="x"), asked=False)["asked_at"] == T0
    assert after(day_of(asked_at="x"), asked=False, now=None)["asked_at"] == "x"


@pytest.mark.parametrize("field, value", [("cap_seconds", 0), ("cap_seconds", INF), ("max_day_turns", 0),
                                          ("max_day_turns", True), ("admin_ids", "BOSS")], ids=str)
def test_a_deployment_that_cannot_be_read_is_refused(field, value):
    with pytest.raises(ValueError, match=field):
        replace(RULES, **{field: value})


# ── the measure of a day ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("reactions, answers, valences, expected", [
    ([1, -1], [1], [.9], (s.REACTION, -1)), ([], [-1, 1], [-.9], (s.QUESTION, 1)),
    ([], [], [.9, -.7], (s.SENTIMENT, -1)), ([], [], [.6, 0], (s.SENTIMENT, 1)),
    ([], [], [.59, -.69], (s.SENTIMENT, 0)), ([], [], [], (s.NO_SOURCE, None)),
    ([], [], [NAN, None, "x", INF], (s.NO_SOURCE, None)), ([], [], [NAN, 1], (s.SENTIMENT, 1))],
    ids=str)
def test_the_source_of_a_measure_has_a_fixed_order(reactions, answers, valences, expected):
    assert s.day_satisfaction(reactions=reactions, answers=answers, valences=valences,
                              negative_at_most=-.7, positive_at_least=.6) == expected
    assert set(s.SOURCES) == {s.REACTION, s.QUESTION, s.SENTIMENT, s.NO_SOURCE}
