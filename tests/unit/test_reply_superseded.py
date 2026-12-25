"""A miss the same turn resolved is not voiced, and the record still says what the tool said."""

from __future__ import annotations

import logging

import pytest

from cogno_soma.reply import superseded as sp
from tests.unit._reply_fakes import Unreadable, broken, executions, fold, read, turn

LISTING = "\n\n- 5/10 Glazing\n- 6/10 Kilns"


def line(asked, known):
    return f"NO SUCH COURSE: {asked}. There are: {', '.join(known)}."


def parse(result):
    if not str(result or "").startswith("NO SUCH COURSE: "):
        return None
    asked, _, known = result.split("\n")[0][len("NO SUCH COURSE: "):].partition(". There are: ")
    return asked, tuple(known.rstrip(".").split(", "))


MISSES = sp.MissReader(parse=parse, line=line, argument="course")


def miss(asked="Pottery", tool="classes"):
    return read(line(asked, ["Cerâmica", "Kilns"]) + LISTING, tool=tool, course=asked)


def hit(course="Cerâmica", tool="classes", ok=True):
    return read("- 5/10 Cerâmica", tool=tool, ok=ok, course=course)


def scrub(ctx, misses=MISSES):
    return sp.scrub_superseded_misses(ctx, executions=executions, misses=misses, fold=fold)


def test_the_line_goes_the_listing_stays_and_the_original_comes_back():
    first = miss()
    before = first.result
    ctx = turn(first, hit(), said="quando tem CERAMICA?")
    assert scrub(ctx) == 1
    assert first.result == LISTING.lstrip("\n") and sp.superseded_original(first) == before
    assert "NO SUCH" not in str(first.model_dump()) and ctx.metadata[sp.SUPERSEDED_MISS_KEY] == 1
    assert sp.restore_superseded_originals(ctx, executions=executions) == 1
    assert first.result == before
    assert sp.restore_superseded_originals(ctx, executions=executions) == 0


@pytest.mark.parametrize("calls,said", [
    ([miss(), hit()], "Tem Pottery e cerâmica?"),             # they wrote the name that missed
    ([miss(), hit()], "Tem aula hoje?"),                      # they wrote neither
    ([miss()], "Tem cerâmica?"),                              # nothing resolved it
    ([hit(), miss()], "Tem cerâmica?"),                       # the good call came BEFORE
    ([miss(), hit(ok=False)], "Tem cerâmica?"),               # it failed
    ([miss(), hit(tool="rooms")], "Tem cerâmica?"),           # another tool
    ([miss(), miss("Tear")], "Tem cerâmica e tear?"),         # the later one missed too
    ([miss(), read("- all", tool="classes")], "Tem cerâmica?"),         # with no name
    ([miss(), hit(course=5), hit()], "Tem cerâmica?"),        # one between them cannot be read
    ([miss(""), hit()], "Tem cerâmica?"),                     # a miss of no name
    ([miss("Weaving"), hit()], "Tem cerâmica e tecelagem?"),
    ([hit("Kilns"), miss("Weaving"), hit()], "Tem tecelagem, cerâmica, kilns?"),
    ([miss("Weaving"), hit()], "Tem cerâmica? Tem tecelagem?"),
    ([miss("Weaving"), hit()], "Cerâmica\ntecelagem"), ([miss("Weaving"), hit()], "tecelagem ou cerâmica"),
    ([miss("Weaving"), hit()], "Quero cerâmica, tecelagem também"),
], ids=["both written", "neither", "alone", "before", "failed", "other tool", "missed again", "no name",
        "odd argument", "blank", "and", "commas", "two questions", "two lines", "or", "too"])
def test_anything_else_is_told(calls, said):
    results = [call.result for call in calls]
    ctx = turn(*calls, said=said)
    assert scrub(ctx) == 0 and [call.result for call in calls] == results
    assert sp.SUPERSEDED_MISS_KEY not in ctx.metadata
    assert all(sp.superseded_original(call) is None for call in calls)


@pytest.mark.parametrize("said", [
    "Bom dia! Tem aula de cerâmica? Obrigada", "Oi, quando é a cerâmica e quanto custa?",
    "Cerâmica, por favor.", "Hi, is there cerâmica today?",
    "Tem oficina de cerâmica com o Rui?"])
def test_a_message_about_one_thing_is_answered(said):
    assert scrub(turn(miss(), hit(), said=said)) == 1


@pytest.mark.parametrize("calls", [
    [miss(), hit(), hit("Kilns")], [miss(), hit("Kilns"), hit()],
    [miss(), read("- all", tool="classes"), hit()],
], ids=["after", "between", "one with no name"])
def test_a_call_that_does_not_say_does_not_undo_a_good_one(calls):
    assert scrub(turn(*calls, said="Tem cerâmica?")) == 1


def test_the_count_adds_to_the_one_that_was_there(caplog):
    caplog.set_level(logging.INFO)
    ctx = turn(miss(), miss("Weaving"), hit(), said="cerâmica", **{sp.SUPERSEDED_MISS_KEY: 2})
    assert scrub(ctx) == 2 and ctx.metadata[sp.SUPERSEDED_MISS_KEY] == 4
    assert [r.getMessage() for r in caplog.records] == ["superseded_miss_suppressed count=2"]


def test_a_line_that_is_not_there_byte_for_byte_removes_nothing():
    other = sp.MissReader(parse=parse, line=lambda a, k: "another line", argument="course")
    assert scrub(turn(miss(), hit(), said="cerâmica"), other) == 0


def test_what_cannot_be_read_is_left_as_it_is(caplog):
    caplog.set_level(logging.DEBUG)
    assert scrub(Unreadable()) == 0
    one = miss()
    assert scrub(turn(one, hit(), said="cerâmica"),
                 sp.MissReader(parse=parse, line=broken, argument="course")) == 0
    assert "NO SUCH" in one.result
    assert sp.restore_superseded_originals(object(), executions=broken) == 0
    assert "secret" not in caplog.text and len(caplog.records) == 3
    assert sp.superseded_original(object()) is None


def test_a_record_that_cannot_be_read_leaves_the_others_alone():
    good = miss()
    ctx = turn(good, hit(), said="cerâmica")
    ctx.turn_executions.append(Unreadable())
    assert scrub(ctx) == 1 and "NO SUCH" not in good.result
