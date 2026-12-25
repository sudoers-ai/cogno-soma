"""What the tests of ``cogno_soma.dialogue`` share: a fold of the shape the package asks for, values
that are none of the types a state should hold, and a finished turn."""

from __future__ import annotations

import unicodedata

from cogno_anima.types import (EgoResult, EgoStep, PipelineContext, StageMetrics,
                               SuperegoResult)

NAN, INF = float("nan"), float("inf")
HUGE = 10 ** 5000            # an int that is no float, and that `str` refuses to write out
METRICS = StageMetrics(stage="x", elapsed_ms=1, tokens_in=1, tokens_out=1, model="m")


class Unprintable:
    def __str__(self):
        raise RuntimeError("no text")


def fold(text, *, punctuation=False, apostrophes=False):
    flat = "".join(char for char in unicodedata.normalize("NFKD", text or "")
                   if not unicodedata.combining(char)).lower()
    if apostrophes:
        flat = flat.replace("\u2019", "'")
    if punctuation:
        flat = "".join(char if char.isalnum() or char.isspace() else " " for char in flat)
    return flat


def finished_turn(response="The shop sells clay pots.", *, metadata=None, executions=(), held=None,
                  blocked=False, stop_reason="completed"):
    ctx = PipelineContext(user_input="q", metadata=metadata or {})
    step = EgoStep(index=0, path="native", tool_calls=list(executions))
    ctx.ego_result = EgoResult(metrics=METRICS, steps=[step], pending_confirmation=held or [])
    ctx.superego_result = SuperegoResult(metrics=METRICS, response=response, blocked=blocked)
    ctx.stop_reason = stop_reason
    return ctx
