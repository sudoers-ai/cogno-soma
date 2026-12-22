"""The fourth sibling: a CONVERSATIONAL turn the judge rejected is redrafted ONCE.

`test_one_turn_to_read.py` pins the read sibling and the shared-ceiling contract the whole
extra-pass table obeys. This file pins the fourth row (`_owes_a_rewrite`), its switch
(`TurnConfig.conversational_retry`, OFF by default) and the ways it must NOT fire.

The shape (invented): a persona with no tool to execute (`mk.JUDGE_CONVERSATIONAL`), whose draft
the judge rejected and nothing was committed. Re-voicing cannot answer it — the missing thing is
a better DRAFT, and the EGO drafts — so, with the feature on, the rejection buys ONE more EGO
pass, under the same `_ACTION_RETRY_CEILING` as its three siblings. The critique rides back
through the `# Correction requested` seam the executor already reads; the rejected draft is not
handed to the voice, and nothing new a model reads is introduced.

THE CONTROLS (none of them fires):

  (a) the switch OFF (the default) — the table's fourth row never fires, byte-for-byte the loop
      that held only the three siblings;
  (b) a turn that COMMITTED — re-running after a write writes twice, the siblings' guard;
  (c) a non-conversational branch — no `mk.JUDGE_CONVERSATIONAL`, the row is scoped to the branch
      the host declares;
  (d) an APPROVED turn never enters the rejected branch at all.

Plus precedence: when an earlier sibling ALSO fires, it keeps the vote, because the table's order
IS its precedence and the conversational row is asked LAST.

MUTATIONS (each named with what dies):

  * drop the conversational row from `_REFUSAL_PASSES`      -> the ON property dies;
  * drop the `cfg.conversational_retry` gate on that row    -> control (a) dies (it redrafts off);
  * drop `committed_this_turn` from `_owes_a_rewrite`        -> control (b) dies;
  * drop the `mk.JUDGE_CONVERSATIONAL` check                 -> control (c) dies;
  * ask the conversational row FIRST                         -> the precedence test dies;
  * give the row a ceiling of its own                        -> the one-pass-not-two test dies.
"""

import pytest

from cogno_anima import metakeys as mk
from cogno_anima.types import PipelineContext, ToolExecution

from cogno_soma import (EXTRA_PASS_ACTION, EXTRA_PASS_CONVERSATIONAL, EXTRA_PASS_HELD_MESSAGE,
                        EXTRA_PASS_READ, EXTRA_PASSES, Pipeline, STOP_JUDGE_EXHAUSTED, TurnConfig)
from cogno_soma import pipeline as soma_pipeline

from tests.conftest import FakeEgo, FakeID, FakeNER, FakeNoumeno, FakeSuperego

PLAN_LIMITS_ONE_ATTEMPT = {"max_self_corrections": 1}

DRAFT = "Acho que sim, mas não tenho certeza."          # a conversational draft, no tool call
CRITIQUE = "a resposta está fria e evasiva; responda de forma calorosa e direta"
CONVERSATIONAL = {mk.JUDGE_CONVERSATIONAL: True}
WROTE = ToolExecution(tool="add_outcome", ok=True, side_effect=True, tool_mutating=True)


def _pipeline(embedder, ego, *, intent="SOCIAL", approve=False, approve_after=None):
    return Pipeline(embedder=embedder, noumeno=FakeNoumeno(), ner=FakeNER(intent_class=intent),
                    id_stage=FakeID(route="EGO"), ego=ego,
                    superego=FakeSuperego(approve=approve, approve_after=approve_after,
                                          critique=CRITIQUE))


async def _run(embedder, backend, ego, *, intent="SOCIAL", metadata=CONVERSATIONAL,
               conversational_retry=False, approve=False, approve_after=None,
               plan=PLAN_LIMITS_ONE_ATTEMPT, dispatcher=None):
    ctx = PipelineContext(user_input="você acha que vale a pena?")
    ctx.metadata["plan_limits"] = dict(plan)
    ctx.metadata.update(metadata or {})
    pipe = _pipeline(embedder, ego, intent=intent, approve=approve, approve_after=approve_after)
    return await pipe.run_turn(
        ctx, TurnConfig(gen_backend=backend, ego_backend=backend, ego_prompt="exec",
                        max_corrections=3,              # the plan cap must beat this
                        conversational_retry=conversational_retry),
        dispatcher=dispatcher)


# ── the property ──────────────────────────────────────────────────────────────────────────────
async def test_a_rejected_conversational_turn_is_redrafted_once(stub_embedder, stub_backend,
                                                                dispatcher):
    """Switch ON, the branch conversational, nothing committed, the judge rejected: the executor
    runs again, and the turn stops at two passes."""
    ego = FakeEgo(tool_calls=[[]], tools_offered=[[]], drafts=[DRAFT, DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, conversational_retry=True,
                     approve_after=2, dispatcher=dispatcher)
    assert ego.invocations == 2                                   # the row fired
    assert ctx.metadata[mk.JUDGE_VERDICT] == {"approved": True, "attempts": 2}
    ledger = ctx.metadata[mk.JUDGE_ATTEMPTS]
    assert ledger[0]["extra_pass"] == EXTRA_PASS_CONVERSATIONAL
    assert "extra_pass" not in ledger[1], "the approved attempt bought nothing"
    # the critique rode back ALONE, through the seam the executor already reads
    assert ctx.metadata[mk.EGO_CORRECTION]["reason"] == CRITIQUE


async def test_the_exception_grants_ONE_pass_not_two(stub_embedder, stub_backend, dispatcher):
    """The second pass is rejected exactly like the first, and the turn still stops at two: the
    row shares `_ACTION_RETRY_CEILING` with its siblings."""
    ego = FakeEgo(tool_calls=[[]], tools_offered=[[]], drafts=[DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, conversational_retry=True,
                     dispatcher=dispatcher)
    assert ego.invocations == 2
    assert ctx.metadata[mk.JUDGE_VERDICT]["attempts"] == 2
    assert ctx.stop_reason == STOP_JUDGE_EXHAUSTED


# ── the controls ────────────────────────────────────────────────────────────────────────────
async def test_a_the_switch_OFF_is_byte_for_byte_the_old_loop(stub_embedder, stub_backend,
                                                              dispatcher):
    """(a) The default. The same rejected conversational turn gets NO extra pass."""
    ego = FakeEgo(tool_calls=[[]], tools_offered=[[]], drafts=[DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, conversational_retry=False,
                     dispatcher=dispatcher)
    assert ego.invocations == 1
    assert ctx.stop_reason == STOP_JUDGE_EXHAUSTED
    assert all("extra_pass" not in e for e in ctx.metadata[mk.JUDGE_ATTEMPTS])


async def test_b_a_turn_that_COMMITTED_gets_nothing(stub_embedder, stub_backend, dispatcher):
    """(b) Re-running after a write commits a second time. It takes the rejected-commit branch
    even with the switch on."""
    ego = FakeEgo(tool_calls=[[WROTE]], tools_offered=[[]], drafts=[DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, conversational_retry=True,
                     dispatcher=dispatcher)
    assert ego.invocations == 1
    assert ctx.needs_handoff is True


async def test_c_a_non_conversational_branch_gets_nothing(stub_embedder, stub_backend, dispatcher):
    """(c) No `mk.JUDGE_CONVERSATIONAL`: the row is scoped to the branch the host declares."""
    ego = FakeEgo(tool_calls=[[]], tools_offered=[[]], drafts=[DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, metadata={}, conversational_retry=True,
                     dispatcher=dispatcher)
    assert ego.invocations == 1
    assert ctx.stop_reason == STOP_JUDGE_EXHAUSTED


async def test_d_an_APPROVED_turn_never_enters(stub_embedder, stub_backend, dispatcher):
    """(d) The row lives on the rejected branch. An approved conversational draft ships."""
    ego = FakeEgo(tool_calls=[[]], tools_offered=[[]], drafts=[DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, conversational_retry=True, approve=True,
                     dispatcher=dispatcher)
    assert ego.invocations == 1
    assert mk.EGO_CORRECTION not in ctx.metadata
    assert ctx.metadata[mk.JUDGE_VERDICT] == {"approved": True, "attempts": 1}


# ── precedence: an earlier sibling, if it also fires, keeps the vote ─────────────────────────
@pytest.mark.parametrize("sibling, label", [
    ("_owes_a_held_rewrite", EXTRA_PASS_HELD_MESSAGE),
    ("_owes_an_action", EXTRA_PASS_ACTION),
    ("_owes_a_read", EXTRA_PASS_READ),
], ids=["held", "action", "read"])
async def test_an_earlier_sibling_keeps_the_vote(stub_embedder, stub_backend, dispatcher,
                                                 monkeypatch, sibling, label):
    """The conversational row is asked LAST. Force an earlier sibling true on a turn that is also
    conversational with the switch on: the sibling's label wins, and the turn still gets one pass.

    The read sibling answers with a list; the other two with a bool — both truthy."""
    truthy = [soma_pipeline.EXTRA_PASS_READ] if sibling == "_owes_a_read" else True
    if sibling == "_owes_an_action":
        monkeypatch.setattr(soma_pipeline, sibling, lambda ctx, dispatcher: truthy)
    else:
        monkeypatch.setattr(soma_pipeline, sibling, lambda ctx: truthy)
    ego = FakeEgo(tool_calls=[[]], tools_offered=[[]], drafts=[DRAFT])
    ctx = await _run(stub_embedder, stub_backend, ego, conversational_retry=True,
                     dispatcher=dispatcher)
    assert ego.invocations == 2
    ledger = ctx.metadata[mk.JUDGE_ATTEMPTS]
    assert ledger[0]["extra_pass"] == label
    assert ctx.stop_reason == STOP_JUDGE_EXHAUSTED


# ── the predicate, in isolation ──────────────────────────────────────────────────────────────
def test_owes_a_rewrite_reads_the_branch_and_the_commit_guard():
    """Conversational + nothing committed → True; drop either and it is False. No judge object:
    the rejection is the call site, as the read sibling relies on it too."""
    conv = PipelineContext(user_input="x")
    conv.metadata.update(CONVERSATIONAL)
    assert soma_pipeline._owes_a_rewrite(conv) is True

    plain = PipelineContext(user_input="x")
    assert soma_pipeline._owes_a_rewrite(plain) is False


def test_the_conversational_label_is_in_the_closed_alphabet():
    assert EXTRA_PASS_CONVERSATIONAL == "conversational_rejected"
    assert EXTRA_PASS_CONVERSATIONAL in EXTRA_PASSES
