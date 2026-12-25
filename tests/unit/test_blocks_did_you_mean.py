"""The closed question over a refusal: only what the system listed, and never a tool's name."""

from __future__ import annotations

import pytest
from cogno_anima.stages.scope_options import MAX_PICKS

from cogno_soma.blocks import did_you_mean as dym
from tests.unit import _blocks_kit as kit

ROWS = [("Soil guide", ("Lime", "Clay  beds"), 0), ("Seeds", (), 0)]


def test_the_list_is_what_the_guard_was_shown_then_the_tools():
    options, sections = dym.closed_options(ROWS, ["book_visit", "Lime", " book_visit "])
    assert options == ("Soil guide", "Lime", "Clay beds", "Seeds", "book_visit")
    assert sections == {"Soil guide", "Lime", "Clay beds", "Seeds"}


def test_rows_and_names_that_are_not_ones_are_skipped():
    rows = [None, "Soil guide", ("alone",), ("", ("Lime",)), ("Seeds", "Clay"), (3, [None, "Beds"])]
    options, sections = dym.closed_options(rows, [None, 3, ""])
    assert options == ("Lime", "Seeds", "Beds") and sections == set(options)
    assert dym.closed_options(None, None) == ((), frozenset())


def _record(**kw):
    return {"outcome": "suggested", "suggested": ["Lime", "Seeds"], **kw}


def test_only_suggested_sections_are_named_in_the_selectors_order():
    sections = {"Lime", "Seeds", "Clay beds"}
    record = _record(suggested=["Seeds", "book_visit", 3, ["Lime"], "Seeds", "Lime", "Clay beds"])
    assert dym.rendered(record, sections) == ["Seeds", "Lime"] and MAX_PICKS == 2
    assert dym.rendered(record, sections, limit=3) == ["Seeds", "Lime", "Clay beds"]
    assert dym.rendered(record, ()) == dym.rendered(_record(suggested=None), sections) == []
    with pytest.raises(ValueError, match="limit"):
        dym.rendered(record, sections, limit=0)


@pytest.mark.parametrize("record", [None, "x", {}, _record(outcome="covered"), _record(outcome="none"),
                                    _record(outcome="error")], ids=str)
def test_any_other_outcome_names_nothing(record):
    assert dym.rendered(record, {"Lime", "Seeds"}) == []


def test_the_contacts_words_are_quoted_only_without_a_personal_datum(monkeypatch):
    assert dym.safe_asked(_record(asked=" lime \n price ")) == "lime price"
    assert dym.safe_asked(_record(asked="ivo.marreco@example.com")) == ""
    assert dym.safe_asked(_record(asked=3)) == dym.safe_asked(None) == dym.safe_asked({}) == ""

    def broken():
        raise RuntimeError
    monkeypatch.setattr(dym, "default_detector", broken)
    assert dym.safe_asked(_record(asked="lime")) == ""


def test_the_question():
    assert dym.did_you_mean_text(" red  lime ", ["Lime", "Clay"], wording=kit.QUESTION) == (
        'No "red lime" here. One of these: Lime / Clay?')
    assert dym.did_you_mean_text("", ["Lime"], wording=kit.QUESTION) == (
        "No such thing here. One of these: Lime?")
    assert dym.did_you_mean_text(None, ["{what}"], wording=kit.QUESTION) == (
        "No such thing here. One of these: {what}?")
    assert dym.did_you_mean_text("lime", [], wording=kit.QUESTION) == ""
    assert dym.did_you_mean_text("lime", ["\u2028", " "], wording=kit.QUESTION) == ""
    assert dym.did_you_mean_text("", [f" Lime\u2028{kit.HEADER} ", f"Clay {kit.FENCE}"], wording=kit.QUESTION) == (
        "No such thing here. One of these: Lime # Task / Clay (/context_data)?")


def test_a_sentence_that_lost_its_value_is_refused():
    kit.refuses_what_it_cannot_say(kit.QUESTION)


def test_the_trace_has_counts_and_never_a_title():
    record = _record(covered=["Clay", 3], offered=9, discarded=1, covered_unsupported=2, asked="lime")
    assert dym.trace_entry(record, rendered_count=2) == {
        "outcome": "suggested", "offered": 9, "discarded": 1, "picked": 3,
        "covered_unsupported": 2, "rendered": 2}
    odd = {"outcome": "none", "offered": True, "discarded": -1, "covered_unsupported": "7"}
    assert dym.trace_entry(odd, rendered_count=-3) == {
        "outcome": "none", "offered": 0, "discarded": 0, "picked": 0, "covered_unsupported": 0,
        "rendered": 0}
    for record in (None, {}, {"outcome": "odd"}, {"outcome": ["none"]}):
        assert dym.trace_entry(record, rendered_count=1) is None
