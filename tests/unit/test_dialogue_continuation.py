"""Lifting a block of the scope guard: only an armed rule, only its candidate, never without a mark."""

from __future__ import annotations

import copy
import itertools
import logging

import pytest

from cogno_anima.types import PipelineContext, ScopeCheckResult
from cogno_soma import Pipeline, SuperegoStageProtocol, TurnConfig
from cogno_soma.dialogue import continuation as c
from cogno_soma.dialogue.continuation import ScopeOverrideNet
from tests.conftest import FakeEgo, FakeID, FakeNER, FakeNoumeno, FakeSuperego, RecordingDispatcher
from tests.unit._dialogue import METRICS, fold

KEYS = {c.TEAM_CONTINUATION: c.SCOPE_CONTINUATION_CANDIDATE, c.ADMIN_PRIVATE: c.SCOPE_ADMIN_PRIVATE_CANDIDATE,
        c.SYSTEM_ACTION: c.SCOPE_SYSTEM_ACTION_CANDIDATE}
ORDER = (c.ADMIN_PRIVATE, c.SYSTEM_ACTION, c.TEAM_CONTINUATION)


class Guard(FakeSuperego):
    def __init__(self, blocked=True, **changes):
        super().__init__()
        self.result = ScopeCheckResult(blocked=blocked, refusal_message="Not here.", metrics=METRICS,
                                       prompt_sha="abc", verdict_read="boolean")
        for name, value in changes.items():
            object.__setattr__(self.result, name, value)

    async def check_input_scope(self, ctx, backend, *, scope_prompt):
        return self.result


async def check(guard, metadata, allow=c.SCOPE_OVERRIDES):
    ctx = PipelineContext(user_input="q", metadata=metadata)
    return await ScopeOverrideNet(guard, allow=allow).check_input_scope(ctx, None, scope_prompt="p"), ctx


# ── which blocks ───────────────────────────────────────────────────────────────────────────

async def test_a_block_is_lifted_only_by_a_rule_that_is_armed_and_whose_candidate_the_turn_is():
    subsets = [set(s) for n in range(4) for s in itertools.combinations(ORDER, n)]
    lifted = 0
    for allow, candidates in itertools.product(subsets, repeat=2):
        guard, metadata = Guard(), {KEYS[rule]: True for rule in candidates}
        result, ctx = await check(guard, dict(metadata), allow)
        reason = next((rule for rule in ORDER if rule in allow & candidates), None)
        if reason is None:
            assert result is guard.result and ctx.metadata == metadata
            continue
        lifted += 1
        assert ctx.metadata == {**metadata, c.SCOPE_BLOCK_OVERRIDDEN_KEY: reason}
        assert (result.blocked, result.refusal_message) == (False, "")
        assert (result.prompt_sha, result.verdict_read, result.metrics) == ("abc", "boolean", METRICS)
        assert (guard.result.blocked, guard.result.refusal_message) == (True, "Not here.")
    assert lifted == 37


@pytest.mark.parametrize("stamp", [1, "true", "True", ["x"], None, False], ids=repr)
async def test_a_candidate_is_the_literal_true(stamp):
    guard = Guard()
    result, ctx = await check(guard, {key: stamp for key in KEYS.values()})
    assert result is guard.result and c.SCOPE_BLOCK_OVERRIDDEN_KEY not in ctx.metadata


async def test_an_allow_is_never_touched_and_a_mark_of_another_check_goes_away():
    guard = Guard(blocked=False)
    result, ctx = await check(guard, {**{key: True for key in KEYS.values()},
                                      c.SCOPE_BLOCK_OVERRIDDEN_KEY: c.ADMIN_PRIVATE})
    assert result is guard.result and c.SCOPE_BLOCK_OVERRIDDEN_KEY not in ctx.metadata


@pytest.mark.parametrize("allow", [("admin",), "admin_private", None, [c.ADMIN_PRIVATE, 3]], ids=repr)
def test_a_rule_that_is_none_cannot_be_armed(allow):
    with pytest.raises(ValueError, match="allow"):
        ScopeOverrideNet(Guard(), allow=allow)


# ── what fails keeps the block ─────────────────────────────────────────────────────────────

class NoCopy:
    blocked, refusal_message = True, "Not here."


class ReadOnly(dict):
    def __setitem__(self, key, value):
        raise PermissionError("the contact's words")


@pytest.mark.parametrize("broken, error", [
    ("result", "AttributeError"), ("mark", "PermissionError"), ("metadata", "AttributeError")])
async def test_a_failure_on_the_way_keeps_the_block_and_no_block_is_lifted_without_a_mark(
        broken, error, caplog):
    guard, ctx = Guard(), PipelineContext(user_input="q")
    marks = {key: True for key in KEYS.values()}
    ctx.metadata = {"mark": ReadOnly(marks), "metadata": None}.get(broken, marks)
    if broken == "result":
        guard.result = NoCopy()
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        result = await ScopeOverrideNet(guard, allow=ORDER).check_input_scope(ctx, None, scope_prompt="p")
    assert result is guard.result and result.blocked is True
    assert c.SCOPE_BLOCK_OVERRIDDEN_KEY not in (ctx.metadata or {})
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", f"scope_override_failed error={error}")]


async def test_a_verdict_that_is_no_boolean_is_not_this_modules_to_read():
    guard = Guard(blocked=True)
    object.__setattr__(guard.result, "blocked", "true")
    result, ctx = await check(guard, {key: True for key in KEYS.values()})
    assert result is guard.result and c.SCOPE_BLOCK_OVERRIDDEN_KEY not in ctx.metadata


async def test_what_the_guard_raises_goes_through():
    class Down(Guard):
        async def check_input_scope(self, ctx, backend, *, scope_prompt):
            raise TimeoutError

    with pytest.raises(TimeoutError):
        await check(Down(), {key: True for key in KEYS.values()})


async def test_a_lifted_block_is_one_line_with_the_reason(caplog):
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        await check(Guard(), {c.SCOPE_ADMIN_PRIVATE_CANDIDATE: True})
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("INFO", "scope_block_overridden reason=admin_private")]


# ── inside a turn ──────────────────────────────────────────────────────────────────────────

async def turn(superego, metadata, stub_embedder, stub_backend, pii=None):
    ner = FakeNER()
    if pii:
        inner = ner.process

        async def process(ctx, backend):
            ctx = await inner(ctx, backend)
            ctx.intent.pii_risk = pii
            return ctx
        ner.process = process
    pipe = Pipeline(embedder=stub_embedder, noumeno=FakeNoumeno(), ner=ner,
                    id_stage=FakeID(blocked=pii == "CRITICAL"), ego=FakeEgo(), superego=superego)
    cfg = TurnConfig(gen_backend=stub_backend, ego_backend=stub_backend, ego_prompt="e", scope_prompt="s")
    return await pipe.run_turn(PipelineContext(user_input="and June", metadata=metadata), cfg,
                               dispatcher=RecordingDispatcher())


async def test_a_whole_turn_goes_on_only_when_the_block_was_lifted(stub_embedder, stub_backend):
    team = {c.SCOPE_CONTINUATION_CANDIDATE: True}
    for allow, metadata, stop in (((c.TEAM_CONTINUATION,), team, "completed"), ((), team, "scope_blocked"),
                                  ((c.ADMIN_PRIVATE,), team, "scope_blocked"),
                                  (ORDER, {}, "scope_blocked")):
        ctx = await turn(ScopeOverrideNet(Guard(), allow=allow), dict(metadata), stub_embedder, stub_backend)
        assert ctx.stop_reason == stop
        assert ctx.superego_result.response == ("final reply" if stop == "completed" else "Not here.")


async def test_a_turn_refused_for_another_reason_is_not_this_modules_to_lift(stub_embedder, stub_backend):
    ctx = await turn(ScopeOverrideNet(Guard(), allow=ORDER), {key: True for key in KEYS.values()},
                     stub_embedder, stub_backend, pii="CRITICAL")
    assert ctx.stop_reason == "pii_blocked" and ctx.superego_result.response == "blocked"


async def test_everything_else_is_the_stage_inside():
    guard = Guard()
    guard.extra = 5
    net = ScopeOverrideNet(guard, allow=())
    assert isinstance(net, SuperegoStageProtocol)
    assert (net.name, net.extra, net.result) == ("superego", 5, guard.result)
    assert (await net.evaluate(None, None, limits_prompt="l")).approved is True
    assert (await net.voice(None, None, voice_prompt="v")).response == "final reply"
    assert net._blocked_response(None, block_message="No.").response == "No."
    with pytest.raises(AttributeError):
        net.absent
    assert copy.copy(net).extra == 5
    assert ScopeOverrideNet(object(), allow=()).name == "superego"


# ── the questions behind the candidates ────────────────────────────────────────────────────

@pytest.mark.parametrize("role, is_group, private", [
    (" owner", False, True), ("OWNER", True, False), ("OWNER", None, False), ("OWNER", 0, False),
    ("STAFF", False, False), ("", False, False), ("  ", False, False), (None, False, False)], ids=repr)
def test_who_writes_in_private(role, is_group, private):
    assert c.role_in_private(role, is_group=is_group, roles=("Owner ", "")) is private


def test_one_text_is_no_set_of_roles():
    assert c.role_in_private("O", is_group=False, roles="OWNER") is False


@pytest.mark.parametrize("text, about", [
    ("não fez o que pedi", True), ("Isso está errado!", True), ("foi enviado mesmo?", True),
    ("por que você respondeu isso?", True), ("Por  que mandou para a Lia?", True), ("pq cancelou?", True),
    ("por que fez assim?", True), ("por que você disse isso?", True),
    ("por que o céu é azul?", False), ("porque a demanda por feijão caiu?", False),
    ("por que o mandato acaba em maio?", False), ("por que o efeito demora?", False),
    ("você vende vasos?", False), ("bom dia", False), ("", False), (None, False)], ids=repr)
def test_a_question_about_what_the_agent_did(text, about):
    assert c.is_system_action_question(text, fold=fold) is about
    assert c.is_system_action_question(None, fold=str.lower) is False


def test_a_trace_keeps_only_a_reason_of_the_alphabet():
    assert [c.scope_override_of(raw) for raw in (*ORDER, "the contact's words", None, 3, ["x"])] == [
        *ORDER, "", "", "", ""]
    assert c.SCOPE_OVERRIDES == set(ORDER)
