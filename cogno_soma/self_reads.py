"""Read the missing fact NOW, instead of asking the contact to wait for it.

A gate refuses a held write when the fact it rests on was not read this turn: the id of the record
to cancel, the hour to book. The refusal is right and the question it leads to ("may I check
now?") is wasted, because the agent can check in the same turn, through the same access. So the
host reads the fact itself, in ``after_ego``, before the gate decides, and lets the gate decide on
the read.

:func:`run_self_read` is the skeleton of such a hook, and a :class:`SelfReadSpec` is what one type
of self-read carries into it. The skeleton:

* runs the ``trigger``, which looks at each held call and yields a :class:`SelfReadSkip` (this one
  is not read, and why) or a :class:`SelfReadProbe` (read this). The FIRST probe ends the run,
  whatever it finds: one read per type per turn;
* opens a dispatcher, narrows it to what the contact may see when the read is ``scoped``, and
  executes the tool;
* on success adds the read to ``ctx.turn_executions``, so the gates read it like any other read of
  the turn, and asks ``classify`` whether it supports the write. If it does, the turn goes on. If
  it does not, :class:`~cogno_soma.errors.StopPipeline` ends the turn with the ``stop_phrase``;
* on a failure (an exception, or a result that is not ``ok``) leaves the turn as it was: the
  gate refuses, as it would have without this module.

The outcome is left on ``ctx.metadata[spec.trace_key]`` and on one INFO line of the caller's own
``event`` and logger. Neither carries text of a tool, a person or an exception: the outcomes and
the skip reasons are the caller's closed tokens, and an exception is named by its class.
"""

from __future__ import annotations

import logging
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Iterator, Mapping, Union

from cogno_anima.types import PipelineContext, ToolExecution

from cogno_soma.errors import StopPipeline

__all__ = ["DispatcherOpener", "SelfReadProbe", "SelfReadSkip", "SelfReadSpec", "SelfReadStep",
           "run_self_read"]

#: Prepares the turn's own access and returns the context manager that opens a dispatcher over it.
DispatcherOpener = Callable[[], Awaitable["AbstractAsyncContextManager[Any]"]]


@dataclass(frozen=True)
class SelfReadSkip:
    """A held call that is NOT read. ``reason`` is a token of the caller's closed alphabet."""

    reason: str


@dataclass(frozen=True)
class SelfReadProbe:
    """A held call that IS read: ``read_args`` go to the tool, and ``want`` is whatever the type
    needs to find the answer in the result (an id; an hour with its day)."""

    read_args: Mapping[str, Any]
    want: Any


SelfReadStep = Union[SelfReadSkip, SelfReadProbe]


@dataclass(frozen=True)
class SelfReadSpec:
    """What ONE type of self-read carries into :func:`run_self_read`.

    ``event`` names the log line and ``trace_key`` the metadata key. ``skipped``, ``armed``,
    ``stop_outcome`` and ``failed`` are the four outcomes, in the caller's words. ``tool`` is the
    read, and ``scoped`` says whether it goes through the contact's own access rule. ``trigger``
    yields one :data:`SelfReadStep` per held call. ``classify(want, output)`` is ``True`` when the
    read supports the write, and ``stop_phrase(ctx, want, output)`` is the reply when it does
    not."""

    event: str
    trace_key: str
    skipped: str
    armed: str
    stop_outcome: str
    failed: str
    tool: str
    scoped: bool
    trigger: Callable[[], Iterator[SelfReadStep]]
    classify: Callable[[Any, str], bool]
    stop_phrase: Callable[[PipelineContext, Any, str], str]


async def run_self_read(ctx: PipelineContext, spec: SelfReadSpec, *,
                        open_dispatcher: DispatcherOpener, scope: "Callable[[Any], Any]",
                        log: logging.Logger) -> None:
    """Drive one self-read over the turn's held calls. Meant for ``after_ego``.

    ``open_dispatcher`` is awaited only when there is something to read. It has to give the access
    the executor had this turn, never a wider one. What it raises while PREPARING goes to the
    caller; what opening, scoping or executing raises is a failed read.

    ``scope`` narrows an opened dispatcher to what this contact may see, and is applied to every
    ``scoped`` read. It has no default, so that a host cannot run a scoped read unscoped by
    leaving it out. For a host with no such rule it is the identity.

    Raises :class:`StopPipeline` when the read does not support the write, and otherwise only what
    the caller's own ``trigger``, ``classify`` or ``stop_phrase`` raise."""
    for step in spec.trigger():
        if isinstance(step, SelfReadSkip):
            log.info("event=%s outcome=%s reason=%s", spec.event, spec.skipped, step.reason)
            continue
        arguments = dict(step.read_args)
        opening = await open_dispatcher()
        error = ""
        try:
            async with opening as opened:
                target = scope(opened) if spec.scoped else opened
                result = await target.execute(spec.tool, arguments)
        except Exception as exc:          # noqa: BLE001 — the read failed; the gate still decides
            error = type(exc).__name__
        else:
            if not getattr(result, "ok", False):
                error = "not_ok"          # the class only: the text is the tool's own
        if error:
            log.info("event=%s outcome=%s error=%s", spec.event, spec.failed, error)
            ctx.metadata[spec.trace_key] = {"outcome": spec.failed}
            return
        output = str(getattr(result, "output", "") or "")
        ctx.turn_executions = list(getattr(ctx, "turn_executions", None) or []) + [
            ToolExecution(tool=spec.tool, arguments=dict(arguments), result=output, ok=True,
                          tool_mutating=False)]
        supported = spec.classify(step.want, output)
        outcome = spec.armed if supported else spec.stop_outcome
        log.info("event=%s outcome=%s", spec.event, outcome)
        ctx.metadata[spec.trace_key] = {"outcome": outcome}
        if supported:
            return
        raise StopPipeline(reason="completed", response=spec.stop_phrase(ctx, step.want, output))
