"""``Hooks.of`` / ``Hooks.chain``: several behaviours on one hook point, in a known order."""

from __future__ import annotations

import inspect
from dataclasses import fields

import pytest
from cogno_anima.types import PipelineContext

from cogno_soma import Hooks, Pipeline, StopPipeline, TurnConfig
from tests.conftest import FakeEgo, FakeID, FakeNER, FakeNoumeno, FakeSuperego

POINTS = [f.name for f in fields(Hooks)]


def _ctx():
    return PipelineContext(user_input="hi")


def _plain(seen, tag):
    def hook(ctx):
        seen.append(tag)
    return hook


def _slow(seen, tag):
    async def hook(ctx):
        seen.append(f"{tag} starts")
        seen.append(f"{tag} ends")
    return hook


# ── of ─────────────────────────────────────────────────────────────────────────────────────

def test_of_none_is_an_empty_hooks():
    assert Hooks.of(None) == Hooks()


def test_of_hooks_is_a_copy_with_the_same_links():
    held = Hooks(after_id=print, on_commit=repr)
    copied = Hooks.of(held)
    assert copied == held and copied is not held


# ── the copy ───────────────────────────────────────────────────────────────────────────────

def test_chain_returns_a_copy_and_the_original_keeps_its_hook():
    """A config built before the chain grew keeps the chain it was built with."""
    seen: list[str] = []
    before = Hooks(after_id=_plain(seen, "old"), after_turn=print)
    after = before.chain("after_id", _plain(seen, "new"))
    before.after_id(_ctx())
    assert seen == ["old"]
    assert after is not before and after.after_turn is print
    after.after_id(_ctx())
    assert seen == ["old", "old", "new"]


@pytest.mark.parametrize("point", POINTS)
def test_every_field_is_a_point_and_an_empty_one_takes_the_hook_itself(point):
    hook = _plain([], "x")
    chained = Hooks().chain(point, hook)
    assert getattr(chained, point) is hook
    assert all(getattr(chained, other) is None for other in POINTS if other != point)


def test_an_unknown_point_is_an_error_that_names_the_real_ones():
    with pytest.raises(ValueError, match="after_idd.*after_id"):
        Hooks().chain("after_idd", print)
    with pytest.raises(ValueError):
        Hooks().chain("chain", print)      # an attribute of the class is not a point either


# ── the order ──────────────────────────────────────────────────────────────────────────────

def test_the_existing_link_runs_first_unless_first():
    seen: list[str] = []
    hooks = (Hooks().chain("after_id", _plain(seen, "1"))
             .chain("after_id", _plain(seen, "2"))
             .chain("after_id", _plain(seen, "0"), first=True))
    hooks.after_id(_ctx())
    assert seen == ["0", "1", "2"]


@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("held,added", [("plain", "slow"), ("slow", "plain"), ("slow", "slow")])
async def test_an_awaitable_link_is_finished_before_the_next_one_starts(held, added, first):
    seen: list[str] = []
    make = {"plain": _plain, "slow": _slow}
    hooks = Hooks(after_id=make[held](seen, "held")).chain(
        "after_id", make[added](seen, "added"), first=first)
    result = hooks.after_id(_ctx())
    assert inspect.isawaitable(result)
    await result
    order = [tag.split()[0] for tag in seen]
    assert order == sorted(order, key=(["added", "held"] if first else ["held", "added"]).index)
    assert set(order) == {"held", "added"}


# ── plain stays plain ──────────────────────────────────────────────────────────────────────

def test_a_chain_of_plain_links_has_run_when_the_call_returns():
    """Whoever fires it without awaiting loses nothing, and is handed nothing to await — even
    when a link returns a value of its own."""
    seen: list[str] = []
    hooks = Hooks(after_ner=lambda ctx: seen.append("a") or "a value").chain(
        "after_ner", lambda ctx: seen.append("b") or "another")
    assert not inspect.iscoroutinefunction(hooks.after_ner)
    assert hooks.after_ner(_ctx()) is None
    assert seen == ["a", "b"]


# ── the stop goes through ──────────────────────────────────────────────────────────────────

def test_a_stop_from_the_first_link_leaves_the_second_unrun():
    def stop(ctx):
        raise StopPipeline(reason="human_handoff")

    seen: list[str] = []
    with pytest.raises(StopPipeline) as caught:
        Hooks(after_id=stop).chain("after_id", _plain(seen, "never")).after_id(_ctx())
    assert caught.value.reason == "human_handoff" and seen == []


async def test_a_stop_from_an_awaitable_link_goes_through_too():
    async def stop(ctx):
        raise StopPipeline(reason="semantic_cache")

    seen: list[str] = []
    hooks = Hooks(after_id=stop).chain("after_id", _slow(seen, "never"))
    with pytest.raises(StopPipeline):
        await hooks.after_id(_ctx())
    hooks = Hooks(after_id=_slow(seen, "ran")).chain("after_id", stop)
    with pytest.raises(StopPipeline):
        await hooks.after_id(_ctx())
    assert seen == ["ran starts", "ran ends"]


# ── through a real turn ────────────────────────────────────────────────────────────────────

async def test_the_pipeline_fires_a_chain_like_any_hook(stub_embedder, stub_backend, dispatcher):
    seen: list[str] = []

    def stop(ctx):
        raise StopPipeline(reason="completed", response="from the last link")

    hooks = (Hooks.of(None).chain("after_id", _slow(seen, "slow"))
             .chain("after_id", _plain(seen, "plain")).chain("after_id", stop))
    ego = FakeEgo()
    pipe = Pipeline(embedder=stub_embedder, noumeno=FakeNoumeno(), ner=FakeNER(),
                    id_stage=FakeID(route="EGO"), ego=ego, superego=FakeSuperego())
    cfg = TurnConfig(gen_backend=stub_backend, ego_backend=stub_backend, ego_prompt="x",
                     hooks=hooks)
    ctx = await pipe.run_turn(_ctx(), cfg, dispatcher=dispatcher)
    assert seen == ["slow starts", "slow ends", "plain"]
    assert ctx.superego_result.response == "from the last link" and ego.invocations == 0
