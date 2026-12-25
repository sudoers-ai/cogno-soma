"""A false "I could not read it" at the head of a reply whose reads all came back."""

from __future__ import annotations

import logging
import re

import pytest

from cogno_anima import metakeys as mk

from cogno_soma.reply.protocols import judge_exhausted
from cogno_soma.reply.read_failure import NET, drop_false_opening, split_opening
from tests.unit._reply_fakes import broken, fold, read, turn, write

AGGREGATE = re.compile(r"^.*\b(?:ler|read|leer) (?:the |o |el )?(?:overview|panorama)\s*[.!?\n]")
OPENING = "I couldn't read the overview. "
REST = "What was read:\n- 3 classes"


def run(reply=OPENING + REST, calls=None, voice_wrote=True, record_net=None, fold=fold, **metadata):
    ctx = turn(*([read("3 classes")] if calls is None else calls), reply=reply, critique="x",
               **metadata)
    ctx.metadata.update(metadata)
    return drop_false_opening(ctx, voice_wrote=voice_wrote, aggregate=AGGREGATE, fold=fold,
                              record_net=record_net), ctx.superego_result.response


@pytest.mark.parametrize("opening", [OPENING, "Não consegui ler o panorama.\n\n",
                                     "Infelizmente, não consegui ler o panorama! ",
                                     "No pude leer el panorama. "])
def test_the_false_opening_goes_and_the_rest_is_byte_for_byte(opening):
    seen = []
    assert run(opening + REST, record_net=lambda c, n: seen.append(n)) == (True, REST)
    assert seen == [NET]


@pytest.mark.parametrize("change", [
    {"reply": "I couldn't read the payments. " + REST},                    # a real limit
    {"reply": "I couldn't read the overview, but here it is. " + REST},    # it says more
    {"reply": OPENING}, {"reply": OPENING.strip()},                        # nothing would be left
    {"reply": REST + "\n" + OPENING},                                      # not the opening
    {"reply": "I found no classes in the overview. " + REST},              # an honest empty read
    {"calls": []}, {"calls": [read("x"), read("no", ok=False)]}, {"calls": [write("done")]},
    {"voice_wrote": False}, {"voice_wrote": 1}, {"voice_wrote": None},
    {mk.JUDGE_VERDICT: {"approved": True}}, {mk.JUDGE_VERDICT: None},
], ids=str)
def test_anything_else_keeps_it(change):
    reply = change.get("reply", OPENING + REST)
    assert run(**change) == (False, reply)


def test_the_opening_is_split_off_or_there_is_none():
    assert split_opening(OPENING + REST) == (OPENING, REST)
    assert split_opening("I couldn't read it") == ("I couldn't read it", "")
    assert split_opening(REST) == ("", REST) and split_opening(None) == ("", "")


@pytest.mark.parametrize("opening,cut", [
    ("I couldn't read the overview of Mrs. Lima. ", True),
    ("Não consegui ler o panorama do Prof. Rui.\n", True),
    ("I couldn't read the overview\nof the classes. ", False),          # it goes on in the next line
    ("Não consegui ler o panorama:\n- aulas\n\n", False),
])
def test_the_opening_is_a_whole_sentence_or_it_is_not_cut(opening, cut):
    assert split_opening(opening + REST) == ((opening, REST) if cut else ("", opening + REST))


def test_only_a_literal_rejection_is_an_exhausted_judge():
    assert judge_exhausted({mk.JUDGE_VERDICT: {"approved": False}}) is True
    for meta in (None, "x", {}, {mk.JUDGE_VERDICT: "no"}, {mk.JUDGE_VERDICT: {"approved": 0}}):
        assert judge_exhausted(meta) is False


def test_a_turn_that_cannot_be_read_is_left_alone(caplog):
    caplog.set_level(logging.DEBUG)
    assert run(fold=broken) == (False, OPENING + REST)
    assert run(record_net=broken) == (True, REST)
    assert drop_false_opening(object(), voice_wrote=True, aggregate=AGGREGATE, fold=fold) is False
    assert "secret" not in caplog.text
