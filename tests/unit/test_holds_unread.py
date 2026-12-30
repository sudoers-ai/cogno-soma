"""A yes written BEFORE the proposal was shown does not answer it, whatever is proposed.

A turn runs for seconds and the next message of the same person waits for it: an "ok" to something else is
read over a proposal its author had not seen. The rule is one (``decision.written_unread``) over two instants,
and ``proposals.ShownProposals`` is the record that gives the second. The conversations below run on a clock
the test moves by hand. Everything in them is invented.
"""

from __future__ import annotations

import pytest

from cogno_soma.holds import decision as d
from cogno_soma.holds import proposals
from tests.unit._holds_kit import POST, RULES, call, state

NAN, INF = float("nan"), float("inf")
YES = {"pt": ["sim", "ok", "👍", "sim, pode enviar"], "en": ["yes", "Yes, go ahead"], "es": ["sí", "Sí, adelante"]}
NO = {"pt": ["não", "cancela", "👎"], "en": ["no", "No, thanks"], "es": ["no, gracias"]}
ASIDE = {"pt": ["qual é o preço?", "sim, e o endereço?"], "en": ["how much is it?"], "es": ["¿cuánto cuesta?"]}


def cells(table):
    return [pytest.param(text, id=f"{lang}-{i}") for lang, texts in table.items() for i, text in enumerate(texts)]


# ── the rule: two instants ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("made, read_until, unread", [
    (100.0, 100.5, False), (100.0, 100.0, False), (100, 100, False), (100.0, 99.9, True), (100.0, 0.0, True),
    (100.0, None, True), (100.0, True, True), (100.0, "101", True), (100.0, NAN, True), (100.0, INF, True),
    (None, 101.0, True), (True, 101.0, True), ("100", 101.0, True), (NAN, 101.0, True), (-INF, 101.0, True),
    (None, None, True), (100.0, 10 ** 400, True)], ids=lambda v: repr(v)[:12])
def test_the_rule_is_strict_where_an_instant_is_missing(made, read_until, unread):
    assert d.written_unread(made=made, read_until=read_until) is unread


def test_the_two_instants_are_told_apart_by_name():
    with pytest.raises(TypeError):
        d.written_unread(100.0, 101.0)


# ── the record: until when somebody had read ──────────────────────────────────────────────────

def record(made=None, seen=None, *, room=3, who="c"):
    shown = proposals.ShownProposals(max_conversations=room)
    if made is not None:
        shown.written(who, made=made)
    if seen is not None:
        shown.handed_over(who, made=made, now=seen)
    return shown


@pytest.mark.parametrize("made, seen, wrote, read", [
    (None, None, 7.0, 7.0), (5.0, None, 7.0, None), (5.0, 6.0, 7.0, 7.0), (5.0, 7.0, 7.0, 7.0),
    (5.0, 7.5, 7.0, None), (9.0, 6.0, 7.0, 9.0), (5.0, 6.0, None, None), (None, None, NAN, None),
    (None, None, True, None)], ids=repr)
def test_how_far_somebody_had_read_when_they_wrote(made, seen, wrote, read):
    """The sixth row: the clock that dates the proposals is ahead, and this one was in front of its author."""
    assert record(made, seen).read_by("c", wrote=wrote) == read
    assert record(made, seen, who="another").read_by("c", wrote=7.0) == 7.0


def test_a_proposal_is_in_front_of_somebody_from_the_first_time_it_is_handed_over():
    shown = record()
    for nothing in (None, 0.0, NAN, True):
        shown.written("c", made=nothing)
        shown.handed_over("c", made=nothing, now=6.0)
    assert len(shown) == 0, "a reply that shows none"
    shown.handed_over("c", made=5.0, now=6.0)
    assert len(shown) == 0, "one nobody said was written"
    shown.written("c", made=5.0)
    for another in (None, 0.0, 4.0):
        shown.handed_over("c", made=another, now=6.0)
    shown.handed_over("c", made=5.0, now=None)
    assert shown.read_by("c", wrote=50.0) is None, "the reply that was handed over showed another"
    for now in (6.0, 9.0):
        shown.handed_over("c", made=5.0, now=now)
        shown.written("c", made=5.0)
        assert (shown.read_by("c", wrote=5.9), shown.read_by("c", wrote=6.0)) == (None, 6.0)
    shown.written("c", made=8.0)
    assert len(shown) == 1 and shown.read_by("c", wrote=50.0) is None


def test_the_record_is_bounded_and_lets_go_of_what_was_shown_first():
    shown = record(room=3)
    for who, made in (("a", 1.0), ("b", 2.0), ("c", 3.0)):
        shown.written(who, made=made)
    shown.handed_over("c", made=3.0, now=4.0)
    shown.handed_over("b", made=2.0, now=5.0)
    shown.written("d", made=6.0)                             # "c" was handed over the longest ago
    assert len(shown) == 3 and shown.read_by("c", wrote=3.5) == 3.5
    assert shown.read_by("a", wrote=9.0) is None and shown.read_by("b", wrote=4.5) is None
    shown.written("e", made=7.0)
    shown.written("f", made=8.0)                             # nobody left who was shown: the oldest of the rest
    assert len(shown) == 3 and shown.read_by("a", wrote=9.0) == 9.0
    assert [shown.read_by(who, wrote=9.0) for who in "def"] == [None, None, None]
    shown.written("d", made=9.0)                             # a new proposal of one that is there takes no room
    assert len(shown) == 3 and shown.read_by("e", wrote=9.0) is None


@pytest.mark.parametrize("bad", [0, -1, True, None, 2.0, "3"], ids=repr)
def test_a_record_with_no_bound_is_refused(bad):
    with pytest.raises(ValueError):
        proposals.ShownProposals(max_conversations=bad)
    with pytest.raises(TypeError):
        proposals.ShownProposals()


# ── the fact, in the decision ─────────────────────────────────────────────────────────────────

LIVE = dict(fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)
#: What each kind of call goes ahead with, beside the bare yes.
HELD = {"send": POST, "entry": call("earn", description="aula", amount=80), "removal": call("erase", query="aula"),
        "booking": call("unbook", id="7"), "charge": call("bill", amount=80), "of no kind": call("ping")}


def asked(text, *held, st=None, **facts):
    st, kw = st or state(*held or (POST,)), {**LIVE, **facts}
    return (d.decide_hold(st, text, rules=RULES, **kw), d.hold_drop_reason(st, text, rules=RULES, **kw),
            d.hold_kept_reason(st, text, rules=RULES, **kw))


@pytest.mark.parametrize("kind", list(HELD))
@pytest.mark.parametrize("text", [t for t in cells(YES) if t.id != "pt-3"])
def test_an_early_yes_is_kept_and_a_yes_to_what_was_read_releases(text, kind):
    """The rule is of every proposal, and not of the ones that send a message."""
    assert asked(text, HELD[kind], unread=True) == (d.HOLD_CARRY, "", d.KEPT_WRITTEN_BEFORE)
    assert asked(text, HELD[kind], unread=False) == (d.HOLD_RELEASE, "", "")


@pytest.mark.parametrize("ask", [d.decide_hold, d.hold_drop_reason, d.hold_kept_reason], ids=lambda f: f.__name__)
def test_nobody_is_answered_who_does_not_say_it(ask):
    """Left out, it would release a yes nobody compared with the proposal, and the application would not know."""
    with pytest.raises(TypeError, match="unread"):
        ask(state(POST), "sim", rules=RULES, **{fact: value for fact, value in LIVE.items() if fact != "unread"})


def test_an_early_yes_that_names_what_is_held_is_kept_too():
    assert asked("sim, pode enviar o aviso para a Sala Azul", unread=True) == (
        d.HOLD_CARRY, "", d.KEPT_WRITTEN_BEFORE)


@pytest.mark.parametrize("text", cells(NO))
def test_an_early_refusal_still_drops(text):
    assert asked(text, unread=True) == asked(text) == (d.HOLD_DROP, d.DROP_NEGATIVE, "")


@pytest.mark.parametrize("text", cells(ASIDE))
def test_an_early_question_about_something_else_is_read_as_it_was(text):
    assert asked(text, unread=True) == asked(text) == (d.HOLD_CARRY, "", "")


def test_an_early_answer_with_another_time_or_value_still_drops():
    assert asked("sim, às 16h", unread=True)[1] == d.DROP_COUNTER_HOUR
    assert asked("ok 27/11", unread=True)[1] == d.DROP_COUNTER_NUMBER


@pytest.mark.parametrize("value", [None, 1, 0, "false", "", object()],
                         ids=["none", "one", "zero", "text", "empty", "object"])
def test_a_fact_that_is_no_boolean_never_releases(value):
    assert asked("sim", unread=value) == (d.HOLD_CARRY, "", d.KEPT_UNKNOWN_FACT)


def test_why_a_yes_was_kept():
    undelivered = state(POST, **{d.HELD_UNDELIVERED_KEY: True})
    assert asked("sim", reproposed=False)[2] == d.KEPT_NOT_SHOWN
    assert asked("sim", reproposed=False, unread=True)[2] == d.KEPT_WRITTEN_BEFORE
    assert asked("sim", st=undelivered, reproposed=False, unread=True)[2] == d.KEPT_NOT_DELIVERED
    assert asked("sim", st=undelivered) == (d.HOLD_CARRY, "", d.KEPT_NOT_DELIVERED), "whatever the application says of it"
    for fact in ("proactive", "asks_persona", "other_target", "reproposed"):
        assert asked("sim", **{fact: None})[2] == d.KEPT_UNKNOWN_FACT
    assert asked("sim", {"tool": "post"})[2] == d.KEPT_UNREADABLE_ROW
    # What is no yes to this call has no reason, and neither has a hold that is not there or is too old.
    for facts in (dict(proactive=True), dict(asks_persona=True), dict(other_target=True), dict(fresh=False)):
        assert asked("sim", unread=True, **facts)[2] == ""
    assert asked("sim", st=state(), unread=True) == (d.HOLD_DROP, d.DROP_NO_HOLD, "")
    assert d.HOLD_KEPT_REASONS == {d.KEPT_NOT_DELIVERED, d.KEPT_WRITTEN_BEFORE, d.KEPT_NOT_SHOWN,
                                   d.KEPT_UNKNOWN_FACT, d.KEPT_UNREADABLE_ROW}
    assert not d.HOLD_KEPT_REASONS & d.HOLD_DROP_REASONS


# ── a conversation ────────────────────────────────────────────────────────────────────────────

class Conversation:
    """One conversation of an invented host, on the test's own clock. ``ahead`` is how far the clock that dates the
    proposals is from the one that dates the messages."""

    def __init__(self, *, ahead=0.0, room=8):
        self.shown, self.ahead, self.state, self.ran = proposals.ShownProposals(max_conversations=room), ahead, {}, []

    def proposes(self, *held, at):
        self.state = {**state(*held), "made": at + self.ahead, d.HELD_TURNS_KEY: 0}
        self.shown.written("c", made=self.state["made"])

    def arrives(self, at, made=None):
        self.shown.handed_over("c", made=self.state["made"] if made is None else made, now=at)

    def says(self, text, *, wrote, read=None):
        """The message is read at ``read``, after the turns before it, over the state as it is by then."""
        unread = d.written_unread(made=self.state.get("made"), read_until=self.shown.read_by("c", wrote=wrote))
        verdict = d.decide_hold(self.state, text, rules=RULES, **{**LIVE, "unread": unread})
        if verdict == d.HOLD_RELEASE:
            self.ran += [c["tool"] for c in self.state["held"]]
        if verdict != d.HOLD_CARRY:
            self.state = d.clear_hold(self.state)
        elif unread:                                         # shown again, and this time it arrives
            self.arrives(wrote if read is None else read)
        return verdict


@pytest.mark.parametrize("ahead", [0.0, 60.0, -60.0], ids=["one-clock", "ahead", "behind"])
@pytest.mark.parametrize("kind", ["send", "entry", "booking"])
@pytest.mark.parametrize("text", [t for t in cells(YES) if t.id != "pt-3"])
def test_a_yes_written_while_the_proposal_is_made_runs_nothing_and_the_next_one_runs_it_once(text, kind, ahead):
    """…whatever the distance between the two clocks."""
    talk = Conversation(ahead=ahead)
    talk.proposes(HELD[kind], at=110.0)
    talk.arrives(112.0)
    assert talk.says(text, wrote=105.0, read=113.0) == d.HOLD_CARRY and talk.ran == []
    assert talk.says(text, wrote=120.0) == d.HOLD_RELEASE
    assert talk.says(text, wrote=121.0) == d.HOLD_DROP and talk.ran == [HELD[kind]["tool"]]


def test_a_yes_written_while_the_proposal_is_on_its_way_runs_nothing():
    """Its turn runs, and ends, before the channel took the proposal."""
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    assert talk.says("ok", wrote=111.0) == d.HOLD_CARRY and talk.ran == []
    talk.arrives(112.0)
    assert talk.says("sim", wrote=113.0) == d.HOLD_RELEASE and talk.ran == ["post"]


def test_a_yes_written_on_its_way_and_read_after_it_arrived_runs_nothing():
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    talk.arrives(112.0)
    assert talk.says("ok", wrote=111.0, read=113.0) == d.HOLD_CARRY and talk.ran == []


@pytest.mark.parametrize("ahead", [0.0, 60.0, -60.0], ids=["one-clock", "ahead", "behind"])
@pytest.mark.parametrize("text", cells(YES))
def test_a_yes_after_it_was_shown_runs_at_once(text, ahead):
    talk = Conversation(ahead=ahead)
    talk.proposes(POST, at=110.0)
    talk.arrives(112.0)
    assert talk.says(text, wrote=113.0) == d.HOLD_RELEASE and talk.ran == ["post"]


def test_a_proposal_that_replaced_another_is_one_nobody_saw():
    """The yes written before the new one was shown does not answer it, though the first one had been shown."""
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    talk.arrives(112.0)
    talk.proposes(call("post", room="Sala Azul", body="às 16h", at="2031-03-04 16:00"), at=120.0)
    assert talk.says("sim", wrote=121.0) == d.HOLD_CARRY and talk.ran == []
    assert talk.says("sim", wrote=125.0) == d.HOLD_RELEASE and talk.ran == ["post"]


def test_a_reply_that_does_not_show_the_proposal_is_no_showing_of_it():
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    for made in (0.0, 90.0):
        talk.arrives(112.0, made=made)
    assert talk.says("sim", wrote=113.0) == d.HOLD_CARRY and talk.ran == []


def test_a_yes_to_the_proposal_seen_runs_though_it_was_shown_again_before_its_turn():
    """The first showing counts, and not the last."""
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    talk.arrives(112.0)
    talk.arrives(120.0)
    assert talk.says("sim", wrote=115.0, read=121.0) == d.HOLD_RELEASE and talk.ran == ["post"]


@pytest.mark.parametrize("wrote, verdict", [(105.0, d.HOLD_CARRY), (115.0, d.HOLD_RELEASE)], ids=["before", "after"])
def test_with_no_record_there_is_the_hour_of_the_message_alone(wrote, verdict):
    """Another process, or the same one after a restart."""
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    talk.shown = proposals.ShownProposals(max_conversations=8)
    assert talk.says("sim", wrote=wrote) == verdict


@pytest.mark.parametrize("text, held", [("qual é o preço?", True), ("how much is it?", True), ("não", False),
                                        ("no, gracias", False)])
def test_only_a_yes_is_held_back(text, held):
    talk = Conversation()
    talk.proposes(POST, at=110.0)
    talk.says(text, wrote=105.0)
    assert talk.ran == [] and talk.state["awaiting_confirmation"] is held
