"""When a turn begins a new visit, and how the package reads a value somebody else stored."""

from __future__ import annotations

import pytest

from cogno_soma.dialogue._reading import (count, names, positive_int, positive_seconds,
                                          required_names, seconds, text)
from cogno_soma.dialogue.visit import VISIT_AT_KEY, new_visit, stamp_unreadable
from tests.unit._dialogue import HUGE, INF, NAN, Unprintable

T0, TTL = 2_000_000_000.0, 3600


def at(stamp):
    return {VISIT_AT_KEY: stamp}


@pytest.mark.parametrize("state, now, expected", [
    (at(T0), T0 + TTL, False), (at(T0), T0 + TTL + 1, True), (at(T0), T0 - 5, False),
    (at(int(T0)), T0 + TTL + 1, True), (at(0), T0, True), (at(-5.0), T0, True),
    ({}, T0, True), (None, T0, True), ("state", T0, True),
], ids=["at the limit", "past it", "clock back", "int stamp", "zero", "negative", "new contact",
        "no state", "no mapping"])
def test_a_visit_is_new_when_more_than_ttl_went_by(state, now, expected):
    assert new_visit(state, now, ttl=TTL) is expected


@pytest.mark.parametrize("now", [None, 0, -1.0, NAN, INF, HUGE, True, "2000000000"],
                         ids=["none", "zero", "negative", "nan", "inf", "huge", "bool", "text"])
def test_without_a_clock_no_visit_is_new(now):
    assert new_visit({}, now, ttl=TTL) is False


@pytest.mark.parametrize("stamp", [None, True, "yesterday", NAN, INF, -INF, HUGE, [T0]],
                         ids=["none", "bool", "text", "nan", "inf", "-inf", "huge", "list"])
def test_a_stamp_that_is_no_instant_is_a_new_visit_and_says_it_was_unreadable(stamp):
    assert new_visit(at(stamp), T0, ttl=TTL) is True
    assert stamp_unreadable(at(stamp)) is True


def test_no_stamp_is_not_an_unreadable_one_and_neither_is_one_long_past():
    assert [stamp_unreadable(s) for s in (None, {}, "x", at(0), at(-1), at(T0))] == [False] * 6


@pytest.mark.parametrize("ttl", [0, -1, NAN, INF, HUGE, True, None, "4h"],
                         ids=["zero", "negative", "nan", "inf", "huge", "bool", "none", "text"])
def test_a_ttl_that_is_no_span_is_refused(ttl):
    with pytest.raises(ValueError, match="ttl: a finite number"):
        new_visit(at(T0), T0, ttl=ttl)


# ── the readers ────────────────────────────────────────────────────────────────────────────

def test_a_count_and_an_instant_have_one_reading_each():
    odd = [True, "3", None, -1, 0, 2.0, NAN]
    assert [count(value) for value in odd] == [0] * len(odd)
    assert (count(3), seconds(3), seconds(2.5)) == (3, 3.0, 2.5)
    assert [seconds(value) for value in (True, "3", 0, -1, NAN, INF, HUGE)] == [0.0] * 7


def test_a_text_is_never_an_exception():
    assert [text(v) for v in ("a", None, 0, 7, HUGE, Unprintable())] == ["a", "", "", "7", "", ""]


def test_a_granting_set_reads_nothing_out_of_what_it_cannot_read():
    assert names(["A", 3, None, "B"]) == {"A", "B"}
    assert [names(value) for value in ("ADMIN", None, 7, b"ab")] == [frozenset()] * 4


@pytest.mark.parametrize("value", ["ADMIN", None, 7, ["A", 3], iter(["A"])],
                         ids=["text", "none", "int", "mixed", "iterator"])
def test_a_configured_set_that_cannot_be_read_is_refused(value):
    with pytest.raises(ValueError, match="roles: a collection of names"):
        required_names(value, "roles")
    assert required_names([], "roles") == frozenset()


@pytest.mark.parametrize("value", [0, -1, True, 1.0, NAN, None, "1"], ids=repr)
def test_a_limit_is_a_whole_number_of_one_or_more(value):
    with pytest.raises(ValueError, match="limit: an int of 1 or more"):
        positive_int(value, "limit")
    assert (positive_int(1, "limit"), positive_seconds(2, "s")) == (1, 2.0)
