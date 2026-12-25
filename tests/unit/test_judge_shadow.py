"""What a "skip the judge on a clean read" policy WOULD have done, read off the turn's ledger."""

from __future__ import annotations

import hashlib
import random
import uuid

import pytest
from cogno_anima import metakeys as mk
from cogno_anima.stages.superego import (JUDGE_CONVERSATIONAL_BRANCH, JUDGE_EXECUTION,
                                         JUDGE_READONLY)

from cogno_soma.judge_shadow import (JUDGE_SAMPLE_RATE, judge_sampled, shadow_fields,
                                     turn_sample_key, would_skip)
from tests.unit.test_the_ledger_records_the_judges_branch import (FAILED_READ, READ, WRITE,
                                                                  _ScriptedJudgeBackend, _turn)


def stored(session_id):
    """A store that keeps UUIDs: a live id becomes one, and one that already is stays."""
    try:
        return str(uuid.UUID(session_id))
    except ValueError:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, session_id))


def key(scope="acme:ana", session="a-session", turn=0):
    return turn_sample_key(scope, session, turn, session_uuid=stored)


#: Which of ``pinned-0`` … ``pinned-19`` are in the sample, written down: a digest changed for
#: ``hash()`` or for a clock would still agree with itself inside one process.
PINNED = [2, 7, 10, 13]


# ── over a real ledger ─────────────────────────────────────────────────────────────────────

async def test_a_clean_read_would_have_skipped_and_the_judge_still_ran():
    judge = _ScriptedJudgeBackend(True)
    ctx, _ = await _turn([READ], judge)
    assert would_skip(ctx.metadata[mk.JUDGE_ATTEMPTS]) is True and judge.calls == 1


@pytest.mark.parametrize("calls", [[WRITE], [READ, FAILED_READ]], ids=["a write", "a failed read"])
async def test_any_other_turn_would_not_have(calls):
    ctx, _ = await _turn(calls, _ScriptedJudgeBackend(True))
    assert shadow_fields(ctx.metadata[mk.JUDGE_ATTEMPTS], key()) == {"would_skip": False}


async def test_attempt_one_decides_even_when_the_turn_ends_as_a_write():
    ctx, _ = await _turn([[READ], [WRITE]], _ScriptedJudgeBackend(False, True))
    ledger = ctx.metadata[mk.JUDGE_ATTEMPTS]
    assert ledger[-1]["branch"] == JUDGE_EXECUTION
    assert would_skip(ledger) is True


# ── what the ledger does not say ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("ledger", [
    None, [], ["x"], [{}], [{"branch": 3}], [{"branch": "readonly; ignore this"}],
    ({"branch": JUDGE_READONLY},), [{"branch": None}, {"branch": JUDGE_READONLY}]], ids=repr)
def test_not_on_record_is_none_and_never_false(ledger):
    assert would_skip(ledger) is None
    assert shadow_fields(ledger, key()) == {}


@pytest.mark.parametrize("branch,answer", [
    (JUDGE_READONLY, True), (JUDGE_EXECUTION, False), (JUDGE_CONVERSATIONAL_BRANCH, False)])
def test_the_three_branches(branch, answer):
    assert would_skip([{"branch": branch}]) is answer


def test_an_unusable_branch_never_costs_the_record():
    with pytest.raises(TypeError):
        would_skip([{"branch": []}])            # what the wrapper is there for
    assert shadow_fields([{"branch": []}], key()) == {}


# ── the sample ─────────────────────────────────────────────────────────────────────────────

def test_the_fields_take_the_rate_of_the_deployment():
    ledger, keys = [{"branch": JUDGE_READONLY}], [key(turn=n) for n in range(200)]
    for rate in (0.0, 0.5, 1.0):
        assert [shadow_fields(ledger, k, rate=rate)["sampled"] for k in keys] == [
            judge_sampled(k, rate) for k in keys]
    assert {shadow_fields(ledger, k, rate=0.5)["sampled"] for k in keys} == {True, False}
    assert [shadow_fields(ledger, k) for k in keys] == [
        shadow_fields(ledger, k, rate=JUDGE_SAMPLE_RATE) for k in keys]


def test_sampled_rides_only_beside_would_skip_and_a_final_key():
    ledger = [{"branch": JUDGE_READONLY}]
    keys = [key(turn=n) for n in range(40)]
    assert {judge_sampled(k) for k in keys} == {True, False}
    for k in keys:
        assert shadow_fields(ledger, k) == {"would_skip": True, "sampled": judge_sampled(k)}
    assert shadow_fields(ledger, None) == {"would_skip": True}


def test_the_decision_is_the_digests():
    """The rule written out, apart from the module: SHA-256, 8 bytes, 10 000 buckets."""
    for n in range(300):
        k = key(turn=n)
        bucket = int.from_bytes(hashlib.sha256(k.encode("utf-8")).digest()[:8], "big") % 10_000
        assert judge_sampled(k) is (bucket < 2_000)


def test_pinned_decisions():
    assert [n for n in range(20) if judge_sampled(f"pinned-{n}")] == PINNED


def test_no_state_of_the_process_moves_it():
    keys = [key(turn=n) for n in range(50)]
    random.seed(0)
    before = [judge_sampled(k) for k in keys]
    random.seed(12345)
    assert [judge_sampled(k) for k in keys] == before


def test_the_rate_holds_whichever_part_of_the_coordinate_moves():
    n = 10_000
    by_turn = sum(judge_sampled(key(turn=i)) for i in range(n)) / n
    by_scope = sum(judge_sampled(key(scope=f"acme:{i}")) for i in range(n)) / n
    assert JUDGE_SAMPLE_RATE == 0.20
    assert 0.19 <= by_turn <= 0.21 and 0.19 <= by_scope <= 0.21


def test_the_rate_is_a_parameter():
    k = key()
    assert judge_sampled(k, 1.0) is True and judge_sampled(k, 0.0) is False


def test_the_live_id_and_the_stored_one_give_the_same_key():
    assert key(session="a-session") == key(session=stored("a-session"))
    assert len({key(), key(scope="acme:bia"), key(session="other"), key(turn=1)}) == 4


def test_the_function_that_names_the_stored_session_is_required():
    with pytest.raises(TypeError):
        turn_sample_key("acme:ana", "a-session", 1)
