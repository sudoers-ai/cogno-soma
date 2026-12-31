"""How a turn ended when it did nothing for the person, and what the ledger of those cases means. The
people, the agents and the stop reasons are invented."""

from __future__ import annotations

import datetime as dt
import itertools
from dataclasses import fields, replace

import pytest

from cogno_soma.dialogue import unanswered as u
from tests.unit._dialogue import INF, NAN, Unprintable, fold

STOPS = u.StopFamilies(nothing={"closed"}, own_answer={"own"}, mute={"mute", "both"}, refusal={"scope"},
                       gave_up={"judge"}, calls_a_person={"handoff", "both"})
AWAY = "Me escreva no privado."


def kind(text="Tudo certo.", stop="", *, others=(), did=False, shape=False, handed=False, stops=STOPS,
         work=False, person=False, group=False, group_words=(), **more):
    end = u.TurnEnd(text, stop, did_something=did, refused_by_shape=shape, handed_over=handed, others=others)
    return u.classify(end, looks_like_work=work, asks_for_a_person=person, in_group=group, stops=stops,
                      fold=fold, group_words=group_words, **more)


def test_the_words_that_are_stored():
    assert u.KINDS == ("refused", "deflected", "gave_up", "silence", "team_needed")
    assert (u.REFUSED, u.DEFLECTED, u.GAVE_UP, u.SILENCE, u.TEAM_NEEDED) == u.KINDS
    assert (u.AGAIN, u.CAP) == ("again", "cap")


# ── how a turn ended ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("facts, expected", [
    (dict(), None), (dict(stop="completed"), None), (dict(stop=None), None), (dict(stop="unheard"), None),
    (dict(did=True, text=""), None),
    (dict(stop="closed", text=""), None),
    (dict(person=True), "team_needed"),
    (dict(failed=True), "gave_up"),
    (dict(stop="own", text=""), None), (dict(own_answer=True, stop="scope"), None),
    (dict(text=""), "silence"), (dict(text=" \n"), "silence"), (dict(text=None), "silence"),
    (dict(text=7), "silence"), (dict(stop="mute", text="never reaches it", group=True), "silence"),
    (dict(stop="scope"), "refused"), (dict(shape=True, stop="completed"), "refused"),
    (dict(shape="true"), None), (dict(shape=1), None),
    (dict(stop="judge"), "gave_up"), (dict(stop="mute"), "gave_up"), (dict(stop="both"), "gave_up"),
    (dict(stop="handoff", group=True), "gave_up"), (dict(stop="handoff"), None),
    (dict(handed=True), "deflected"), (dict(text=AWAY, work=True), "deflected"), (dict(text=AWAY), None),
    (dict(text="Fale com a Juno.", work=True, others=("Juno",)), "deflected"),
    (dict(text="Fale com a Juno.", work=True), None)], ids=repr)
def test_each_way_of_ending(facts, expected):
    assert kind(**facts) == expected


#: The facts in the order of the rule. Each one alone gives its answer, whatever else is there.
ORDER = [
    ("something was done", dict(did=True), None),
    ("there is nothing to tell", dict(stop="closed"), None),
    ("the staff is asked for", dict(person=True), "team_needed"),
    ("it could not be done now", dict(failed=True), "gave_up"),
    ("an answer of its own", dict(own_answer=True), None),
    ("nothing was said", dict(text=""), "silence"),
    ("refused by the shape", dict(shape=True), "refused"),
    ("no result", dict(stop="judge"), "gave_up"),
    ("handed over", dict(handed=True), "deflected")]


@pytest.mark.parametrize("first, second", list(itertools.combinations(ORDER, 2)), ids=lambda fact: fact[0])
def test_of_two_facts_the_first_of_the_order_speaks(first, second):
    if "stop" in first[1] and "stop" in second[1]:
        both = replace(STOPS, nothing={"x"}, gave_up={"x"})             # one reason, in the two families
        assert kind(stop="x", stops=both) == first[2]
        return
    assert kind(**{**second[1], **first[1]}) == first[2]


@pytest.mark.parametrize("first, second", list(itertools.combinations(
    [("nothing", None), ("own_answer", None), ("refusal", "refused"), ("gave_up", "gave_up")], 2)), ids=repr)
def test_of_two_families_with_one_reason_the_first_speaks(first, second):
    empty = {family.name: () for family in fields(u.StopFamilies)}
    stops = u.StopFamilies(**{**empty, first[0]: {"x"}, second[0]: {"x"}})
    assert kind(stop="x", stops=stops) == first[1]


def test_a_reason_a_group_hears_nothing_of_has_a_sentence_in_private():
    assert (kind(stop="mute", group=True), kind(stop="mute")) == ("silence", "gave_up")
    assert (kind(stop="both", group=True), kind(stop="handoff", group=True)) == ("silence", "gave_up")


def test_two_applications_have_their_own_reasons():
    other = u.StopFamilies(nothing=(), own_answer=(), mute=(), refusal={"nope"}, gave_up=(), calls_a_person=())
    assert (kind(stop="scope"), kind(stop="scope", stops=other)) == ("refused", None)
    assert (kind(stop="nope"), kind(stop="nope", stops=other)) == (None, "refused")


@pytest.mark.parametrize("family", [family.name for family in fields(u.StopFamilies)])
def test_a_family_is_a_collection_of_names_and_none_is_left_out(family):
    whole = {f.name: () for f in fields(u.StopFamilies)}
    for bad in ("scope", None, 7, (None,), (1,)):
        with pytest.raises(ValueError, match=family):
            u.StopFamilies(**{**whole, family: bad})
    del whole[family]
    with pytest.raises(TypeError):
        u.StopFamilies(**whole)


def test_a_stop_that_cannot_be_read_is_of_no_family():
    for stop in (Unprintable(), 0, NAN, ["scope"]):
        assert kind(stop=stop) is None


def test_the_word_of_the_room_reaches_the_reading_of_the_reply():
    said = dict(text="Post it in the gambit group.", work=True)
    assert (kind(**said), kind(**said, group_words=("gambit",))) == (None, "deflected")
    with pytest.raises(ValueError, match="group_words"):
        kind(did=True, group_words=("two words",))               # whatever the turn was


def test_what_only_the_application_knows_is_asked_for():
    """Left out in silence, each of them would be a turn that nobody hears of."""
    given = dict(looks_like_work=True, asks_for_a_person=False, in_group=False, stops=STOPS, fold=fold,
                 group_words=("gambit",))
    end = u.TurnEnd("Post it in the gambit group.", others=())
    assert u.classify(end, **given) == "deflected"
    for name in given:
        with pytest.raises(TypeError, match=name):
            u.classify(end, **{key: value for key, value in given.items() if key != name})
    with pytest.raises(TypeError, match="others"):
        u.TurnEnd("Fale com a Juno.")


def test_the_text_of_a_reply_is_in_no_repr():
    end = u.TurnEnd("Ana Example owes 40", "completed", others=())
    assert "Ana" not in repr(end) and "completed" in repr(end)
    assert "ana-example" not in repr(u.Line("day:x", 1, None, contact="ana-example"))


# ── the ledger ─────────────────────────────────────────────────────────────────────────────

DAY = dt.datetime(2031, 3, 4, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
SEVEN = 7


def at(hour, minute=0, second=0):
    return DAY.replace(hour=hour, minute=minute, second=second)


def ref(when, *, what=u.REFUSED, digest="aa11", every=60):
    return u.case_ref(what, digest, when, every)


def why(lines, mine, now, *, every=60, per_hour=SEVEN):
    return u.why_hold_back(lines, mine, now=now, every_minutes=every, per_hour=per_hour)


def test_the_keys_are_these_byte_for_byte():
    when = dt.datetime(2031, 3, 4, 10, 5, tzinfo=dt.timezone.utc)          # 1_930_385_100
    assert u.case_ref("refused", "aa11", when, 60) == "refused:aa11:536218"
    assert u.case_ref("silence", "bb22", when, 15) == "silence:bb22:2144872"
    assert u.untold_ref("refused:aa11:536218", "night") == "refused:aa11:536218:night"
    assert u.day_ref("2031-03-04") == "day:2031-03-04"


def test_a_key_is_of_a_window_in_any_time_zone():
    assert ref(at(10)) == ref(at(10, 59, 59)) == ref(at(10, 30).astimezone(dt.timezone.utc)) != ref(at(11))
    assert ref(at(10), every=15) == ref(at(10, 14), every=15) != ref(at(10, 15), every=15)
    assert len({ref(at(10)), ref(at(10), what=u.SILENCE), ref(at(10), digest="bb22")}) == 3


@pytest.mark.parametrize("other, now, expected", [
    (at(10, 59), at(11, 1), "again"), (at(10, 0, 1), at(11), "again"), (at(10), at(11), ""),
    (at(10, 1), at(11, 1), ""), (at(9), at(11, 1), "")],
    ids=["two minutes, two windows", "a second short of the hour", "the hour", "the hour, off the edge", "two hours"])
def test_what_counts_is_the_distance_and_not_the_window(other, now, expected):
    assert why([u.Line(ref(other), 1, other), u.Line(ref(now), 2, now)], ref(now), now) == expected


@pytest.mark.parametrize("ahead, expected", [
    (dt.timedelta(minutes=2), "again"), (dt.timedelta(minutes=59, seconds=59), "again"), (dt.timedelta(hours=1), "")],
    ids=str)
def test_a_clock_that_went_back_still_sees_the_other(ahead, expected):
    """The first was booked by a clock that was ahead: its hour is after ``now``."""
    now = at(10, 59)
    assert why([u.Line(ref(now + ahead), 1, now + ahead), u.Line(ref(now), 2, now)], ref(now), now) == expected


def test_of_two_that_see_each_other_the_first_booked_goes_out():
    one, two = at(10, 59, 59), at(11)
    lines = [u.Line(ref(one), 7, one), u.Line(ref(two), 8, two)]
    assert [why(lines, ref(when), when) for when in (one, two)] == ["", "again"]
    assert [why(lines[::-1], ref(when), when) for when in (one, two)] == ["", "again"]
    assert why(lines[:1], ref(two), two) == "again"              # mine is not there: every other is before it


def test_another_kind_or_another_person_silences_nobody():
    now, before = at(11, 1), at(10, 59)
    lines = [u.Line(ref(before, what=u.SILENCE), 1, before), u.Line(ref(before, digest="bb22"), 2, before),
             u.Line(ref(now), 3, now)]
    assert why(lines, ref(now), now) == ""


@pytest.mark.parametrize("line", [
    u.Line(u.untold_ref(ref(at(10, 59)), "night"), 1, at(10, 59)), u.Line(ref(at(10, 59)), 1, None),
    u.Line("day:2031-03-04", 1, at(10, 59)), u.Line("other:aa11:1", 1, at(10, 59)), u.Line("", 1, at(10, 59))],
    ids=["told to nobody", "with no hour", "of a day", "of no kind", "empty"])
def test_what_is_no_booking_holds_nothing_back(line):
    now = at(11, 1)
    assert why([line, u.Line(ref(now), 2, now)], ref(now), now) == ""
    assert why([line, u.Line(ref(now), 2, now)], ref(now), now, per_hour=1) == ""


@pytest.mark.parametrize("before, per_hour, expected", [
    (6, 7, ""), (7, 7, "cap"), (25, 7, "cap"), (2, 3, ""), (3, 3, "cap"), (0, 1, ""), (1, 1, "cap")])
def test_the_hour_of_an_application_has_its_own_ceiling(before, per_hour, expected):
    now, edge = at(11, 30), at(10, 30)
    lines = [u.Line(ref(edge, digest=f"n{n}"), n, edge + dt.timedelta(seconds=1)) for n in range(before)]
    old = [u.Line(ref(edge, digest=f"o{n}"), 50 + n, edge) for n in range(30)]
    untold = [u.Line(u.untold_ref(ref(now, digest=f"u{n}"), "again"), 90 + n, now) for n in range(30)]
    later = [u.Line(ref(now, digest=f"l{n}"), 300 + n, now) for n in range(30)]
    mine = u.Line(ref(now), 200, now)
    assert why([mine, *later, *old, *untold, *lines], mine.ref, now, per_hour=per_hour) == expected


@pytest.mark.parametrize("left_out", ["id", "at"])
def test_a_line_says_which_one_it_is_and_when_it_was_booked(left_out):
    """Left out in silence, no line would be before another, and every alert would go out."""
    given = dict(ref=ref(at(11)), id=1, at=at(11))
    assert (u.Line(**given).contact, u.Line(**given).day) == ("", "")
    del given[left_out]
    with pytest.raises(TypeError, match=left_out):
        u.Line(**given)


@pytest.mark.parametrize("ahead, expected", [(dt.timedelta(minutes=59), "cap"), (dt.timedelta(hours=1), "")], ids=str)
def test_after_a_clock_went_back_the_hour_is_counted_on_both_sides(ahead, expected):
    """Lines booked an hour ahead of ``now`` are of another hour, and do not fill this one."""
    now = at(11, 30)
    lines = [u.Line(ref(now + ahead, digest=f"n{n}"), n, now + ahead) for n in range(SEVEN)]
    assert why([*lines, u.Line(ref(now), 99, now)], ref(now), now) == expected


def test_the_limits_have_no_default():
    given = dict(now=at(10), every_minutes=60, per_hour=SEVEN)
    assert u.why_hold_back([], ref(at(10)), **given) == ""
    for name in given:
        with pytest.raises(TypeError, match=name):
            u.why_hold_back([], ref(at(10)), **{key: value for key, value in given.items() if key != name})


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, NAN, INF, "60", None], ids=repr)
def test_a_limit_that_would_hold_nothing_back_is_refused(bad):
    now = at(10)
    with pytest.raises(ValueError, match="per_hour"):
        why([], ref(now), now, per_hour=bad)
    with pytest.raises(ValueError, match="every_minutes"):
        why([], ref(now), now, every=bad)
    with pytest.raises(ValueError, match="every_minutes"):
        ref(now, every=bad)


@pytest.mark.parametrize("digest", ["", "tel:aa11", "aa11:", None, 7, b"aa11"], ids=repr)
def test_a_digest_that_would_make_no_key_of_an_alert_is_refused(digest):
    """With a colon in it no line is a booking, so nothing is ever held back; empty, everybody is one person."""
    with pytest.raises(ValueError, match="digest") as raised:
        ref(at(10), digest=digest)
    assert "aa11" not in str(raised.value)


@pytest.mark.parametrize("what", ["other", "", "day", "Refused", None], ids=repr)
def test_an_alert_is_of_one_of_the_kinds(what):
    with pytest.raises(ValueError, match="kind"):
        ref(at(10), what=what)


def test_a_day_is_its_cases_told_or_not():
    day, other = "2031-03-04", "2031-03-03"
    told = ref(at(9))
    lines = [u.Line(told, 1, None, "ana", day), u.Line(u.untold_ref(told, u.AGAIN), 2, None, "ana", day),
             u.Line(u.untold_ref(ref(at(22), what=u.SILENCE), "night"), 3, None, "bia", day),
             u.Line(ref(at(9), what=u.GAVE_UP), 4, None, "caio", other),
             u.Line(u.day_ref(other), 5, None, "staff", day), u.Line("", 6, None, "nobody", day)]
    assert u.day_sum(lines, day) == u.DaySum(3, 2, {
        "refused": 2, "deflected": 0, "gave_up": 0, "silence": 1, "team_needed": 0})
    assert u.day_sum(lines, "2031-03-02") == u.DaySum(0, 0, dict.fromkeys(u.KINDS, 0))
