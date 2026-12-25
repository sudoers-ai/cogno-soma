"""Whether a turn consults a second agent: what refuses, in what order, and what is recorded."""

from __future__ import annotations

import itertools
import logging
from types import SimpleNamespace as NS

import pytest

from cogno_anima import metakeys as mk
from cogno_anima.security.pii import PII_RISK_LEVELS, PII_RISK_MAP, compute_pii_risk
from cogno_soma.dialogue import consult
from cogno_soma.dialogue.consult import (NOT_ENTITLED, NOT_RUN_REASONS, NOT_VIABLE, ConsultPlan,
                                         is_restep, plan_consult, refused_levels, withheld_for_plan)

REFUSED = ("HIGH", "CRITICAL")


def plan(decision=NS(target="tax", domain="LAW"), **changes):
    asked = []
    kwargs = {"armed": True, "metadata": {}, "pii_risk": "LOW", "refused_pii": REFUSED,
              "restep_keys": ("repair",), "decide": lambda: asked.append(1) or decision, **changes}
    return plan_consult(**kwargs), len(asked)


def test_a_candidate_is_consulted():
    found, asked = plan()
    assert (found, found.runs, asked) == (ConsultPlan("tax", "LAW"), True, 1)
    assert found.as_metadata() == {"domain": "LAW", "not_run_reason": ""}
    assert plan(NS(target=" tax ", domain=None))[0] == ConsultPlan("tax", "")


@pytest.mark.parametrize("decision", [None, NS(target="", domain="LAW"), NS(target="  "),
                                      NS(target=None), NS(),
                                      NS(target="tax", domain="LAW", kept="mine")], ids=str)
def test_no_candidate_is_no_reason(decision):
    assert plan(decision) == (ConsultPlan(), 1)


@pytest.mark.parametrize("armed", [False, None, 1, "true"], ids=repr)
def test_switched_off_nothing_is_asked(armed):
    assert plan(armed=armed) == (ConsultPlan(), 0)


@pytest.mark.parametrize("changes", [
    {"metadata": {"repair": 1}}, {"metadata": {mk.VOICE_CORRECTION: {"reason": "x"}}},
    {"metadata": None}, {"metadata": "x"}, {"pii_risk": "HIGH"}, {"pii_risk": " critical "},
    {"pii_risk": None}, {"pii_risk": ""}, {"pii_risk": "ODD"}, {"pii_risk": 3},
    {"refused_pii": ()}, {"refused_pii": (" low ",)}], ids=str)
def test_what_refuses_the_turn_refuses_it_before_the_candidate(changes):
    assert plan(**changes) == (ConsultPlan(not_run_reason=NOT_VIABLE), 0)


@pytest.mark.parametrize("risk, runs", [(None, True), ("ODD", True), ("NONE", True), ("HIGH", False),
                                        (" critical ", False)],
                         ids=repr)
def test_a_risk_nobody_measured_passes_only_by_option(risk, runs):
    assert plan(pii_risk=risk, unknown_pii_ok=True)[0].runs is runs
    assert plan(pii_risk=risk, unknown_pii_ok=1)[0].runs is (risk == "NONE")


RISING = ("NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL")


def test_refusing_a_level_refuses_every_level_above_it():
    for size in range(1, 6):
        for named in itertools.combinations(RISING, size):
            lowest = min(map(RISING.index, named))
            assert refused_levels(named) == refused_levels(refused_levels(named)) == set(RISING[lowest:])
            for at, risk in enumerate(RISING):
                expected = ConsultPlan(not_run_reason=NOT_VIABLE) if at >= lowest else ConsultPlan("tax", "LAW")
                for unknown_ok in (False, True):
                    assert plan(pii_risk=risk, refused_pii=named, unknown_pii_ok=unknown_ok)[0] == expected
    assert refused_levels({" high"}) == {"HIGH", "CRITICAL"} and refused_levels(()) == frozenset()


def test_the_order_of_the_levels_is_the_one_they_are_measured_with():
    assert consult._LEVELS == RISING and set(RISING) == PII_RISK_LEVELS
    for one, other in itertools.product(PII_RISK_MAP, repeat=2):
        assert compute_pii_risk([one, other]) == max(PII_RISK_MAP[one], PII_RISK_MAP[other], key=RISING.index)


@pytest.mark.parametrize("refused", ["HIGH", None, [3], ["HGIH"], ["HIGH", "CRITICO"], [""], ["HIGH", " "]],
                         ids=repr)
def test_a_list_of_levels_that_cannot_be_read_is_refused(refused):
    for armed in (True, False, None):
        with pytest.raises(ValueError, match="refused_pii"):
            plan(refused_pii=refused, armed=armed)
    with pytest.raises(ValueError, match="refused_pii"):
        refused_levels(refused)


def test_a_decision_that_fails_consults_nobody_and_says_so(caplog):
    def broken():
        raise LookupError("the contact's words")

    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert plan(decide=broken)[0] == ConsultPlan(not_run_reason=NOT_VIABLE)
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", "consult_undecided error=LookupError")]


def test_a_candidate_outside_the_contacts_plan_is_counted_apart():
    held = withheld_for_plan(ConsultPlan("tax", "LAW"))
    assert (held, held.runs) == (ConsultPlan("", "LAW", NOT_ENTITLED), False)
    assert NOT_RUN_REASONS == (NOT_VIABLE, NOT_ENTITLED)


def test_a_repeat_of_the_message_is_known_by_its_marks():
    assert is_restep({mk.VOICE_CORRECTION: "x"}) and is_restep({"repair": 1}, keys=["repair"])
    assert not is_restep({"repair": 0}, keys=["repair"]) and not is_restep({"repair": 1})
    assert not is_restep(None, keys=["repair"])
    with pytest.raises(ValueError, match="keys"):
        is_restep({}, keys="repair")
