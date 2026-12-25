"""The interception seam: optional per-stage hooks + atomicity callbacks.

These mirror the parent ``PipelineRunner``'s ``InterceptorChain`` (``after_noumeno``
/ ``after_ner`` / ``after_id``) and ``StopPipeline`` mechanism, but infra-agnostic:
a hook is just a callable handed the live ``PipelineContext``. It may inspect or
mutate the context (e.g. inject retrieved memories into ``ctx.metadata``), or raise
``StopPipeline`` to halt the turn. Hooks may be sync **or** async (a memory store
lookup is naturally async) — the orchestrator awaits the result when it is awaitable.

Typical wiring at the host:
  * ``after_ner``    → persist the turn + inject episodic memory (cogno-engram),
                       run a crisis/safety screen (cogno-aegis) that may StopPipeline.
  * ``after_id``     → audit the route / attach tracing spans.
  * ``on_rollback``  → open/rollback the DB tx or write-behind buffer before a retry.
  * ``on_commit``    → flush the outbox once SUPEREGO approves the EGO execution.

A host that arms several independent behaviours on ONE point links them with
``Hooks.of(cfg.hooks).chain("after_id", fn)`` instead of wrapping the callable it finds by hand.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, fields, replace
from typing import Any, Awaitable, Callable, Optional, Union

from cogno_anima.types import PipelineContext

# A hook receives the live context; returns nothing (sync) or an awaitable (async).
HookFn = Callable[[PipelineContext], Union[None, Awaitable[None]]]


async def _await_then(pending: Awaitable[None], later: HookFn, ctx: PipelineContext) -> None:
    """Finish a chain whose earlier link is awaitable: await it, then run ``later``."""
    await pending
    result = later(ctx)
    if inspect.isawaitable(result):
        await result


def _in_order(earlier: HookFn, later: HookFn) -> HookFn:
    """ONE hook that runs ``earlier`` and then ``later``.

    It is a plain function on purpose. Two plain links have both run when the call returns, and
    the call returns ``None``: a caller that fires the hook without awaiting it loses nothing.
    Only when a link hands back an awaitable does the call hand one back. Nothing is caught
    here, so a link that raises (``StopPipeline`` included) stops the chain where it stands."""
    def chained(ctx: PipelineContext) -> Any:
        result = earlier(ctx)
        if inspect.isawaitable(result):
            return _await_then(result, later, ctx)
        result = later(ctx)
        return result if inspect.isawaitable(result) else None
    return chained


@dataclass
class Hooks:
    """Optional callbacks fired at fixed points around the stages.

    Every field defaults to ``None`` (no-op). Fire order within a turn:
    ``before_turn`` → NOUMENO → ``after_noumeno`` → NER → ``after_ner`` → ID →
    ``after_id`` → [gates] → EGO⇄SUPEREGO loop → ``after_ego`` → SUPEREGO.voice →
    ``after_superego`` → ``after_turn``. ``on_rollback`` fires before each EGO retry;
    ``on_commit`` fires once the judge approves.

    Inside the loop, ``after_ego_attempt`` fires after EVERY executor pass that returned —
    the first and each correction — and BEFORE that attempt is judged (or skipped as a held
    proposal, or as a pre-judged replay). What it changes on ``ctx.ego_result`` is what the
    judge reads; it may raise ``StopPipeline`` like any hook, and the pass is already recorded
    on the turn when it fires. It is the seam a host needs to correct an executor's output
    deterministically before the judge sees it (a held recipient aligned to the name the
    contact wrote); ``after_ego`` fires once, after the loop, and is too late for that.
    """

    before_turn: Optional[HookFn] = None
    after_noumeno: Optional[HookFn] = None
    after_ner: Optional[HookFn] = None
    after_id: Optional[HookFn] = None
    after_ego_attempt: Optional[HookFn] = None   # per executor pass, before its judgement
    after_ego: Optional[HookFn] = None
    after_superego: Optional[HookFn] = None
    after_turn: Optional[HookFn] = None
    # atomicity (the host opens/commits/rolls back its own tx / outbox here)
    on_commit: Optional[HookFn] = None
    on_rollback: Optional[HookFn] = None

    @classmethod
    def of(cls, hooks: "Optional[Hooks]") -> "Hooks":
        """``hooks`` as something :meth:`chain` can start from: a copy of it, or an empty
        ``Hooks`` for ``None`` — the default of ``TurnConfig.hooks``."""
        return cls() if hooks is None else replace(hooks)

    def chain(self, field: str, fn: HookFn, *, first: bool = False) -> "Hooks":
        """A COPY of these hooks with ``fn`` linked at the point ``field``.

        The link already there runs first and ``fn`` after it; ``first=True`` inverts that, for
        a hook whose work the existing link has to see. With nothing there, ``fn`` itself is the
        hook. ``self`` never changes, so a config that kept the old object keeps the old chain.

        The result is awaitable only when a link is (see :func:`_in_order`), and an exception
        of either link goes through: a ``StopPipeline`` from the first one means the second
        never runs. A ``field`` that is not a hook point is a ``ValueError`` — armed on a name
        nobody fires, the hook would be silently off."""
        points = [f.name for f in fields(self)]
        if field not in points:
            raise ValueError(f"no hook point {field!r}: expected one of {', '.join(points)}")
        current: Optional[HookFn] = getattr(self, field)
        if current is not None:
            fn = _in_order(fn, current) if first else _in_order(current, fn)
        return replace(self, **{field: fn})
