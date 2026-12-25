"""A held write refused only because its fact was not read this turn: read it now, then decide."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import pytest
from cogno_anima.types import PipelineContext, ToolExecution, ToolResult

from cogno_soma import Hooks, Pipeline, StopPipeline, TurnConfig
from cogno_soma.self_reads import SelfReadProbe, SelfReadSkip, SelfReadSpec, run_self_read
from tests.conftest import FakeEgo, FakeID, FakeNER, FakeNoumeno, FakeSuperego

LOG = logging.getLogger("an.application")
STOCK = "On shelf B2: lamp, chair"


class _Access:
    """The turn's own access, and a record of everything done through it."""

    def __init__(self, result=None, *, raises=None, on="execute"):
        self.result = result if result is not None else ToolResult(output=STOCK, ok=True)
        self.raises, self.on, self.steps = raises, on, []

    def _step(self, name, *detail):
        self.steps.append((name, *detail))
        if self.raises is not None and self.on == name:
            raise self.raises

    async def open(self):
        self._step("prepare")
        return self._dispatcher()

    @asynccontextmanager
    async def _dispatcher(self):
        self._step("open")
        yield _Dispatcher(self, "whole")
        self._step("close")

    def scope(self, dispatcher):
        self._step("scope")
        return _Dispatcher(self, f"scoped {dispatcher.view}")


class _Dispatcher:
    def __init__(self, access, view):
        self.access, self.view = access, view

    async def execute(self, tool, arguments):
        self.access._step("execute", self.view, tool, dict(arguments))
        return self.access.result


def _spec(*steps, scoped=False, **over):
    return SelfReadSpec(**{
        "event": "stock_check", "trace_key": "_stock_check", "skipped": "skipped",
        "armed": "armed", "stop_outcome": "sold_out", "failed": "failed", "tool": "read_stock",
        "scoped": scoped, "trigger": lambda: iter(steps),
        "classify": lambda want, output: want in output,
        "stop_phrase": lambda ctx, want, output: f"{want} is sold out. {output}", **over})


PROBE = SelfReadProbe(read_args={"shelf": "B2"}, want="lamp")
MISSING = SelfReadProbe(read_args={"shelf": "B2"}, want="desk")


async def _run(access, spec, ctx=None):
    ctx = ctx or PipelineContext(user_input="order it")
    await run_self_read(ctx, spec, open_dispatcher=access.open, scope=access.scope, log=LOG)
    return ctx


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger=LOG.name)
    return lambda: [(r.levelname, r.getMessage()) for r in caplog.records if r.name == LOG.name]


# ── the four outcomes ──────────────────────────────────────────────────────────────────────

async def test_armed_the_read_joins_the_turn_and_the_turn_goes_on(lines):
    access = _Access()
    ctx = PipelineContext(user_input="order it")
    earlier = ToolExecution(tool="earlier", arguments={}, result="x", ok=True)
    ctx.turn_executions = [earlier]
    await _run(access, _spec(PROBE), ctx)
    assert access.steps == [("prepare",), ("open",),
                            ("execute", "whole", "read_stock", {"shelf": "B2"}), ("close",)]
    assert ctx.turn_executions[0] is earlier
    read = ctx.turn_executions[1]
    assert (read.tool, read.arguments, read.result, read.ok, read.tool_mutating) == (
        "read_stock", {"shelf": "B2"}, STOCK, True, False)
    assert ctx.metadata["_stock_check"] == {"outcome": "armed"}
    assert lines() == [("INFO", "event=stock_check outcome=armed")]


async def test_not_supported_the_turn_ends_with_the_callers_phrase(lines):
    ctx = PipelineContext(user_input="order it")
    with pytest.raises(StopPipeline) as stop:
        await _run(_Access(), _spec(MISSING), ctx)
    assert stop.value.reason == "completed" and stop.value.blocked is False
    assert stop.value.response == f"desk is sold out. {STOCK}"
    assert ctx.metadata["_stock_check"] == {"outcome": "sold_out"}
    assert [e.tool for e in ctx.turn_executions] == ["read_stock"]     # the read is on record
    assert lines() == [("INFO", "event=stock_check outcome=sold_out")]


@pytest.mark.parametrize("access,error", [
    (_Access(ToolResult(output="", ok=False, error="a private detail")), "not_ok"),
    (_Access(raises=TimeoutError("a private detail")), "TimeoutError"),
    (_Access(raises=OSError("a private detail"), on="open"), "OSError"),
    (_Access(raises=OSError("a private detail"), on="close"), "OSError"),
    (_Access(raises=LookupError("a private detail"), on="scope"), "LookupError"),
    (_Access(raises=StopPipeline(reason="a private detail")), "StopPipeline"),
], ids=["not ok", "raised", "open", "close", "scope", "a stop inside the read"])
async def test_failed_leaves_the_gate_to_decide_as_before(access, error, lines):
    ctx = await _run(access, _spec(PROBE, scoped=True))
    assert ctx.metadata["_stock_check"] == {"outcome": "failed"}
    assert not ctx.turn_executions
    assert lines() == [("INFO", f"event=stock_check outcome=failed error={error}")]


async def test_skipped_reads_nothing_and_leaves_no_trace(lines):
    access = _Access()
    ctx = await _run(access, _spec(SelfReadSkip("not_an_order"), SelfReadSkip("no_item")))
    assert access.steps == [] and "_stock_check" not in ctx.metadata
    assert lines() == [("INFO", "event=stock_check outcome=skipped reason=not_an_order"),
                       ("INFO", "event=stock_check outcome=skipped reason=no_item")]


# ── the skeleton's own rules ───────────────────────────────────────────────────────────────

async def test_one_read_per_run():
    """The first probe ends it; the trigger is not even asked for the next step."""
    asked = []

    def trigger():
        for step in (SelfReadSkip("no"), PROBE, MISSING):
            asked.append(step)
            yield step

    access = _Access()
    await _run(access, _spec(trigger=trigger))
    assert asked == [SelfReadSkip("no"), PROBE]
    assert [s[0] for s in access.steps].count("execute") == 1


async def test_nothing_held_does_nothing(lines):
    access = _Access()
    ctx = await _run(access, _spec())
    assert access.steps == [] and lines() == [] and ctx.metadata == {}


@pytest.mark.parametrize("scoped,view", [(True, "scoped whole"), (False, "whole")])
async def test_a_scoped_read_sees_only_what_the_contact_may(scoped, view):
    access = _Access()
    await _run(access, _spec(PROBE, scoped=scoped))
    assert [s[1] for s in access.steps if s[0] == "execute"] == [view]
    assert (("scope",) in access.steps) is scoped


async def test_the_scope_cannot_be_left_out():
    with pytest.raises(TypeError, match="scope"):
        await run_self_read(PipelineContext(user_input="x"), _spec(PROBE, scoped=True),
                            open_dispatcher=_Access().open, log=LOG)


async def test_what_breaks_before_the_read_is_the_callers():
    """Preparing the access is not the read: hiding its failure as one would blame the tool."""
    ctx = PipelineContext(user_input="x")
    with pytest.raises(PermissionError):
        await _run(_Access(raises=PermissionError("no"), on="prepare"), _spec(PROBE), ctx)
    assert ctx.metadata == {}


async def test_a_result_with_no_output_is_an_empty_read():
    class Bare:
        ok = True

    ctx = await _run(_Access(Bare()), _spec(PROBE, classify=lambda want, output: output == ""))
    assert ctx.turn_executions[0].result == ""
    assert ctx.metadata["_stock_check"] == {"outcome": "armed"}


# ── through a turn ─────────────────────────────────────────────────────────────────────────

async def test_as_an_after_ego_hook_the_stop_is_the_reply(stub_embedder, stub_backend, dispatcher):
    async def hook(ctx):
        await run_self_read(ctx, _spec(MISSING), open_dispatcher=_Access().open,
                            scope=lambda opened: opened, log=LOG)

    voice = FakeSuperego()
    pipe = Pipeline(embedder=stub_embedder, noumeno=FakeNoumeno(), ner=FakeNER(),
                    id_stage=FakeID(route="EGO"), ego=FakeEgo(), superego=voice)
    cfg = TurnConfig(gen_backend=stub_backend, ego_backend=stub_backend, ego_prompt="x",
                     hooks=Hooks().chain("after_ego", hook))
    ctx = await pipe.run_turn(PipelineContext(user_input="order it"), cfg, dispatcher=dispatcher)
    assert ctx.superego_result.response == f"desk is sold out. {STOCK}"
    assert ctx.stop_reason == "completed"
    assert [e.tool for e in ctx.turn_executions if e.tool == "read_stock"] == ["read_stock"]
