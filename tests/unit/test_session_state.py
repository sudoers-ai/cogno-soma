"""The accessors over ``SessionRunner.state``: the shape the runner writes, and any other."""

from __future__ import annotations

import copy
import json

import pytest

from cogno_soma import (CONTEXT_WINDOW_EXCHANGES, SessionRunner, append_exchange, contact_lines,
                        id_state, last_reply, replace_last_reply, transcript_rows, turn_number,
                        with_conversation, without_conversation)
from tests.conftest import RecordingDispatcher
from tests.unit.test_session import _cfg, _pipe

READERS = {
    transcript_rows: [],
    contact_lines: (),
    last_reply: None,
    turn_number: None,
    id_state: {},
}
#: States with nothing readable in them, for every reader.
NOTHING = [None, {}, [], "state", 7,
           {"transcript": None, "turn_number": None, "carry": None},
           {"transcript": "a line", "turn_number": "4", "carry": "x"},
           {"transcript": 5, "turn_number": -1, "carry": {"id_state": "x"}},
           {"transcript": {"0": ["q", "a", 1.0]}, "turn_number": True, "carry": {}}]


# ── against the runner itself ──────────────────────────────────────────────────────────────

@pytest.fixture
def runner_of(stub_embedder, stub_backend):
    return lambda state=None: SessionRunner(_pipe(stub_embedder), _cfg(stub_backend),
                                            dispatcher=RecordingDispatcher(), state=state)


@pytest.fixture
async def ran(runner_of):
    """The state of a session after two real turns, as a store gives it back."""
    runner = runner_of()
    await runner.run("my first question", now=1000.0)
    ctx = await runner.run("my second question", now=1060.0)
    return json.loads(json.dumps(runner.state)), ctx.superego_result.response


async def test_the_readers_read_what_the_runner_wrote(ran):
    state, reply = ran
    assert transcript_rows(state) == [("my first question", reply, 1000.0),
                                      ("my second question", reply, 1060.0)]
    assert contact_lines(state) == ("my first question", "my second question")
    assert last_reply(state) == reply != ""
    assert turn_number(state) == 2
    assert id_state(state) == state["carry"]["id_state"] != {}


async def test_a_runner_goes_on_from_an_appended_exchange(ran, runner_of):
    state, _reply = ran
    new, number = append_exchange(state, "", "a delivered message", 1070.0)
    assert number == 3
    runner = runner_of(new)
    ctx = await runner.run("thanks", now=1080.0)
    assert "Assistant: a delivered message" in ctx.metadata["conversation_history"]
    assert runner.turn_number == 4


async def test_the_conversation_taken_out_and_put_back(ran, runner_of):
    state, reply = ran
    bare = without_conversation(state)
    runner = runner_of(bare)
    ctx = await runner.run("for the room", now=1090.0)
    assert "conversation_history" not in ctx.metadata
    whole = with_conversation(runner.state, state)
    assert [row[0] for row in transcript_rows(whole)] == [
        "my first question", "my second question", "for the room"]
    assert whole["history"] == state["history"] + runner.state["history"]
    assert whole["turn_number"] == 3 and whole["carry"] == runner.state["carry"]


# ── nothing there ──────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("state", NOTHING, ids=repr)
@pytest.mark.parametrize("reader", READERS, ids=lambda f: f.__name__)
def test_an_unreadable_state_reads_as_nothing(reader, state):
    before = copy.deepcopy(state)
    assert reader(state) == READERS[reader] and type(reader(state)) is type(READERS[reader])
    assert state == before


# ── the readers, one by one ────────────────────────────────────────────────────────────────

def test_a_damaged_row_keeps_its_place():
    """Skipping it would answer "the last exchange" with the one before."""
    state = {"transcript": [["q1", "a1", 10], ["q2"], "q3", ["q4", None, "soon"], [None, 5, "2.5"],
                            []]}
    assert transcript_rows(state) == [("q1", "a1", 10.0), ("q2", "", 0.0), ("", "", 0.0),
                                      ("q4", "", 0.0), ("", "5", 2.5), ("", "", 0.0)]


def test_a_two_cell_row_of_an_older_state_is_ancient():
    assert transcript_rows({"transcript": [("q", "a")]}) == [("q", "a", 0.0)]


def test_contact_lines_read_the_first_cell_only():
    state = {"transcript": [["q1", "User: 14h", 1.0], ["  ", "a", 2.0], [None, "a", 3.0],
                            ("q4", "a"), "q5", [], [6, "a"], ["q7"]]}
    assert contact_lines(state) == ("q1", "q4", "q7")


@pytest.mark.parametrize("last,expected", [
    (["q", "a", 1.0], "a"), (("q", "a"), "a"), (["q", "", 1.0], ""), (["q", None, 1.0], None),
    (["q", 5, 1.0], None), (["q"], None), ("qa", None), (None, None)])
def test_last_reply_is_the_last_rows_or_none(last, expected):
    assert last_reply({"transcript": [["q0", "a0", 0.0], last]}) == expected


@pytest.mark.parametrize("raw,expected", [
    (0, 0), (12, 12), (-1, None), (True, None), (False, None), ("12", None), (1.0, None)])
def test_turn_number_is_a_count_or_none(raw, expected):
    assert turn_number({"turn_number": raw}) is expected


@pytest.mark.parametrize("state", [None, {}, {"turn_number": None}, {"transcript": [["q", "a"]]}],
                         ids=repr)
def test_a_strict_turn_number_is_none_only_where_there_is_no_counter(state):
    assert turn_number(state, strict=True) is None


@pytest.mark.parametrize("state,found", [
    ({"turn_number": "5"}, "str"), ({"turn_number": ""}, "str"), ({"turn_number": True}, "bool"),
    ({"turn_number": -1}, "int"), ({"turn_number": 1.0}, "float"), ({"turn_number": []}, "list"),
    ("state", "str"), ([], "list"), (0, "int")], ids=repr)
def test_a_strict_turn_number_raises_on_a_counter_it_cannot_read(state, found):
    """Read as ``None``, ``"5"`` makes the next turn the first one of a session that has had five."""
    assert turn_number(state) is None
    with pytest.raises(ValueError, match=rf"\(type {found}\)$"):
        turn_number(state, strict=True)


def test_a_strict_turn_number_reads_a_count_the_same_and_never_quotes_a_value():
    assert [turn_number({"turn_number": n}, strict=True) for n in (0, 12)] == [0, 12]
    with pytest.raises(ValueError) as error:
        turn_number({"turn_number": "a line of the contact"}, strict=True)
    assert "contact" not in str(error.value)


def test_id_state_is_detached_from_the_state_at_every_depth():
    held = {"frustration_streak": 2, "goal": {"domain": "books", "seen": ["one"]}}
    state = {"carry": {"id_state": copy.deepcopy(held)}}
    read = id_state(state)
    assert read == held
    read["frustration_streak"] = 0
    read["goal"]["domain"] = "changed"
    read["goal"]["seen"].append("two")
    assert state == {"carry": {"id_state": held}}


# ── the writers ────────────────────────────────────────────────────────────────────────────

def test_replace_last_reply_edits_the_row_in_place():
    state = {"transcript": [["q1", "said", 1.0], ["q2", "said", 2.0]]}
    row = state["transcript"][-1]
    assert replace_last_reply(state, "said", "shipped") is True
    assert state == {"transcript": [["q1", "said", 1.0], ["q2", "shipped", 2.0]]}
    assert state["transcript"][-1] is row


@pytest.mark.parametrize("state", [
    None, {}, "state", {"transcript": []}, {"transcript": None}, {"transcript": [["q", "other"]]},
    {"transcript": [["q", "said"], ["q", "other"]]}, {"transcript": [("q", "said")]},
    {"transcript": [["said"]]}, {"transcript": (["q", "said"],)}], ids=repr)
def test_replace_last_reply_leaves_everything_else_alone(state):
    before = copy.deepcopy(state)
    assert replace_last_reply(state, "said", "shipped") is False
    assert state == before


def test_without_conversation_is_a_copy_that_keeps_the_rest():
    state = {"transcript": [["q", "a", 1.0]], "history": ["h"], "turn_number": 4, "carry": {"k": 1}}
    before = copy.deepcopy(state)
    assert without_conversation(state) == {"turn_number": 4, "carry": {"k": 1}}
    assert state == before
    assert without_conversation(None) is None and without_conversation("state") is None


def test_with_conversation_puts_the_earlier_lines_first_and_keeps_the_window():
    earlier = {"transcript": [[f"q{i}", "a", 1.0] for i in range(6)], "history": ["h0"],
               "turn_number": 6}
    state = {"transcript": [["new", "a", 2.0]], "history": ["h1"], "turn_number": 7}
    before = copy.deepcopy((state, earlier))
    joined = with_conversation(state, earlier)
    assert [row[0] for row in joined["transcript"]] == ["q1", "q2", "q3", "q4", "q5", "new"]
    assert len(joined["transcript"]) == CONTEXT_WINDOW_EXCHANGES
    assert joined["history"] == ["h0", "h1"] and joined["turn_number"] == 7
    assert (state, earlier) == before


def test_with_conversation_when_a_side_cannot_be_read():
    state = {"transcript": [["q", "a", 1.0]], "turn_number": 2}
    assert with_conversation(state, None) == state
    assert with_conversation(state, None) is not state
    assert with_conversation(state, {"transcript": "abc", "history": 5}) == {**state, "history": []}
    assert with_conversation(None, state) is None


def test_append_exchange_adds_a_row_and_moves_the_counter():
    state = {"transcript": [[f"q{i}", "a", 1.0] for i in range(6)], "history": ["h"],
             "turn_number": 9, "carry": {"k": 1}}
    before = copy.deepcopy(state)
    new, number = append_exchange(state, "", "delivered", 5)
    assert number == 10 == new["turn_number"]
    assert new["transcript"][-1] == ["", "delivered", 5.0] and new["transcript"][0][0] == "q1"
    assert len(new["transcript"]) == CONTEXT_WINDOW_EXCHANGES
    assert new["history"] == ["h"] and new["carry"] == {"k": 1}
    new["transcript"][0][1] = "changed"
    assert state == before


def test_append_exchange_starts_a_session_that_had_no_state():
    for nothing in (None, {}):
        assert append_exchange(nothing, "q", "a", 1.0) == (
            {"transcript": [["q", "a", 1.0]], "turn_number": 1}, 1)
    assert append_exchange({"transcript": ["damaged"], "turn_number": None}, "q", "a", 1.0)[0] == {
        "transcript": [["q", "a", 1.0]], "turn_number": 1}


@pytest.mark.parametrize("state", [
    {"turn_number": "many"}, 7, {"transcript": 5}, {"transcript": "User: hello"}, {"transcript": ""},
    {"transcript": {"0": ["q", "a", 1.0]}}, {"transcript": {}}, {"transcript": False}], ids=repr)
def test_append_exchange_refuses_a_state_it_cannot_read(state):
    """A text and a dict iterate, so their "rows" would all be left out: a saved state with one
    exchange, over whatever was damaged."""
    before = copy.deepcopy(state)
    with pytest.raises((TypeError, ValueError)):
        append_exchange(state, "q", "a", 1.0)
    assert state == before


def test_append_exchange_keeps_the_rows_of_a_tuple():
    assert append_exchange({"transcript": (("q0", "a0", 1.0),), "turn_number": 1}, "q", "a", 2)[0] == {
        "transcript": [["q0", "a0", 1.0], ["q", "a", 2.0]], "turn_number": 2}


def test_the_window_is_the_runners_default():
    """``with_conversation`` and ``append_exchange`` cut at the constant the runner defaults to."""
    default = SessionRunner.__init__.__kwdefaults__["max_history"]
    assert default == CONTEXT_WINDOW_EXCHANGES
