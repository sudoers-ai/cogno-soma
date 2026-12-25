"""A stored reply: whose it is, which turns may leave one, and what a failure costs."""

from __future__ import annotations

import itertools
import logging

import pytest

from cogno_anima.types import ToolExecution
from cogno_soma.dialogue.answer_cache import (FAILURE_STEPS, AnswerCache, AnswerHit, AnswerScope,
                                              AnswerStore, InMemoryAnswerStore, safe_to_store)
from tests.unit._dialogue import INF, NAN, finished_turn

ANA = AnswerScope("acme", "shop", "ana")
VECTORS = {"when do you open": [1.0, 0.0], "opening hours": [0.99, 0.05], "do you deliver": [0.0, 1.0]}
WRITE = ToolExecution(tool="book", ok=True, side_effect=True, args={}, result="ok")


async def embed(text):
    return VECTORS.get(text.strip().lower().rstrip("?"), [0.5, 0.5])


def cache(store=None, **changes):
    kwargs = {"embed": embed, "threshold": 0.95, "cacheable": lambda ctx: True, "forbidden_keys": ("sent",),
              **changes}
    return AnswerCache(store or InMemoryAnswerStore(max_per_scope=8, max_scopes=None), **kwargs)


# ── whose answer it is ─────────────────────────────────────────────────────────────────────

async def test_an_answer_is_said_again_to_the_same_audience_only():
    mine = cache()
    assert await mine.store(ANA, "When do you open?", finished_turn("At nine.")) is True
    hit = await mine.lookup(ANA, "opening hours")
    assert (hit.response, hit.voice_gender, hit.text_only, hit.language) == ("At nine.", "", False, "")
    assert AnswerHit("r", 1.0, "q", "s").text_only is False
    for other in (AnswerScope("acme", "shop", "bruno"), AnswerScope("other", "shop", "ana"),
                  AnswerScope("acme", "clinic", "ana"), AnswerScope("acme", "", "ana", any_persona=True),
                  AnswerScope("acme", "shop", "ana:admin")):
        assert await mine.lookup(other, "When do you open?") is None


def test_no_two_scopes_share_a_key():
    parts = ["a", "b", "a:b", 'a", "b', "a,b", "null", "[", "a b"]
    scopes = [AnswerScope(*three) for three in itertools.product(parts, repeat=3)]
    shared = [AnswerScope(t, p, u, any_persona=True) for t, u in itertools.product(parts, repeat=2)
              for p in ("", "a")]
    keys = {scope.key for scope in scopes}
    assert None not in keys and len(keys) == len(scopes)
    assert len({scope.key for scope in shared}) == len(shared) // 2          # the persona is ignored
    assert not keys & {scope.key for scope in shared}


@pytest.mark.parametrize("scope", [
    AnswerScope("", "shop", "ana"), AnswerScope("acme", "", "ana"), AnswerScope("acme", "shop", ""),
    AnswerScope("acme", "shop", " "), AnswerScope("acme", None, "ana"), AnswerScope("acme", "shop", 7),
    AnswerScope("acme", "", "ana", any_persona="yes"), AnswerScope("", "", "ana", any_persona=True),
    AnswerScope("acme", "", "", any_persona=True), "acme:ana", None], ids=str)
async def test_a_scope_with_a_part_missing_stores_and_finds_nothing(scope, caplog):
    class Untouched:
        def __getattr__(self, name):
            raise AssertionError(name)

    mine = cache(Untouched())
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(scope, "When do you open?") is None
        assert await mine.store(scope, "When do you open?", finished_turn()) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", "answer_cache_scope_refused")] * 2


@pytest.mark.parametrize("change, reason", [
    ({"scope": AnswerScope("acme", "shop", "bruno").key}, "scope"), ({"scope": ""}, "scope"),
    ({"similarity": 0.94}, "similarity"), ({"similarity": NAN}, "similarity"),
    ({"similarity": 97.0}, "similarity"), ({"similarity": 1.5}, "similarity"),
    ({"similarity": INF}, "similarity"),
    ({"response": " "}, "empty"), ({"response": None}, "empty")], ids=str)
async def test_a_store_that_returns_another_answer_is_not_believed(change, reason, caplog):
    good = {"response": "At nine.", "similarity": 0.95, "question": "q", "scope": ANA.key}

    class Store:
        hit = AnswerHit(**good)

        async def lookup(self, scope, embedding, *, text, threshold):
            return self.hit

    store = Store()
    assert await cache(store).lookup(ANA, "q") is store.hit
    store.hit = AnswerHit(**{**good, **change})
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store).lookup(ANA, "q") is None
    assert [r.getMessage() for r in caplog.records] == [f"answer_cache_hit_refused reason={reason}"]


# ── which turns leave an answer ────────────────────────────────────────────────────────────

def verdict_with(**values):
    ctx = finished_turn()
    for name, value in values.items():
        object.__setattr__(ctx.superego_result, name, value)
    return ctx


def superseded_write():
    ctx = finished_turn()
    ctx.turn_executions = [WRITE]          # the surviving attempt ran no tool
    return ctx


def without(name):
    ctx = finished_turn()
    setattr(ctx, name, None)
    return ctx


@pytest.mark.parametrize("ctx", [
    finished_turn(executions=[WRITE]), superseded_write(), finished_turn(held=[WRITE]),
    finished_turn(blocked=True), finished_turn(""), finished_turn("  "), without("superego_result"),
    without("metadata"), finished_turn(stop_reason="human_handoff"),
    finished_turn(metadata={"sent": {"to": "x"}}), verdict_with(blocked=None),
    verdict_with(response=None)],
    ids=["wrote", "wrote on an earlier attempt", "holds a proposal", "blocked", "empty", "blank",
         "no verdict", "no metadata", "stopped", "forbidden key", "unread verdict",
         "no text"])
async def test_a_turn_that_did_something_leaves_no_answer(ctx):
    assert safe_to_store(ctx, forbidden_keys=("sent",)) is False
    mine = cache()
    assert await mine.store(ANA, "When do you open?", ctx) is False
    assert await mine.lookup(ANA, "When do you open?") is None


@pytest.mark.parametrize("ctx", [
    finished_turn(), finished_turn(stop_reason=None), finished_turn(stop_reason=""),
    finished_turn(metadata={"sent": None, "other": 1}), without("ego_result")],
    ids=["completed", "no reason", "empty reason", "falsy key", "no executor"])
def test_a_turn_that_did_nothing_may(ctx):
    assert safe_to_store(ctx, forbidden_keys=("sent",)) is True


@pytest.mark.parametrize("answer", [False, None, 1, "yes"], ids=repr)
async def test_only_the_literal_true_of_the_policy_stores(answer):
    assert await cache(cacheable=lambda ctx: answer).store(ANA, "q", finished_turn()) is False


async def test_the_policy_cannot_allow_a_turn_that_wrote():
    asked = []
    mine = cache(cacheable=lambda ctx: asked.append(ctx) or True)
    assert await mine.store(ANA, "q", finished_turn(executions=[WRITE])) is False
    assert asked == []


async def test_what_is_stored_is_the_reply_that_was_allowed():
    ctx = finished_turn("At nine.")

    async def slow(text):
        ctx.superego_result = finished_turn("I sent it.").superego_result
        return await embed(text)

    mine = cache(embed=slow)
    assert await mine.store(ANA, "when do you open", ctx) is True
    assert (await mine.lookup(ANA, "when do you open")).response == "At nine."


# ── the match ──────────────────────────────────────────────────────────────────────────────

async def test_the_closest_question_answers_and_a_far_one_does_not():
    mine = cache()
    await mine.store(ANA, "opening hours", finished_turn("Nine to five."))
    await mine.store(ANA, "when do you open", finished_turn("At nine."))
    hit = await mine.lookup(ANA, " When do you open ")
    assert (hit.response, hit.similarity, hit.question) == ("At nine.", 1.0, "when do you open")
    assert await mine.lookup(ANA, "do you deliver") is None
    await mine.store(ANA, "a question with no vector of its own", finished_turn())
    for blank in ("", "  ", None):
        assert await mine.lookup(ANA, blank) is None
        assert await mine.store(ANA, blank, finished_turn()) is False


async def test_a_vector_of_another_size_or_with_no_length_matches_nothing():
    store = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    await store.put("s", [0.0, 0.0], text="zero", response="z")
    await store.put("s", [], text="none", response="n")
    await store.put("s", [1.0, 1.0, 0.0], text="three", response="t")
    for vector in ([1.0], [1.0, 0.0], []):
        assert await store.lookup("s", vector, text="q", threshold=0.5) is None


async def test_a_question_is_the_same_whatever_its_case_and_its_edges():
    store = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    await store.put("s", [1.0], text=" One ", response="first")
    await store.put("s", [0.0], text="oNE  ", response="second")
    assert (await store.lookup("s", [0.0], text="ONE\n", threshold=1.0)).response == "second"
    assert await store.lookup("s", [1.0], text="other", threshold=0.5) is None      # one entry, refreshed


async def test_of_two_equally_close_questions_the_older_answers():
    store = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    for text in ("one", "two"):
        await store.put("s", [1.0], text=text, response=text)
    assert (await store.lookup("s", [1.0], text="q", threshold=0.5)).response == "one"


async def test_an_answer_keeps_how_it_is_delivered():
    mine = cache()
    voice = {"voice_gender": "f", "text_only": True, "language": "en"}
    await mine.store(ANA, "opening hours", finished_turn("Nine."), delivery=voice)
    await mine.store(ANA, "Opening hours", finished_turn("At ten."))
    hit = await mine.lookup(ANA, "opening hours")
    assert (hit.response, hit.voice_gender, hit.text_only, hit.language) == ("At ten.", "f", True, "en")
    await mine.store(ANA, "opening hours", finished_turn("Ten."), delivery={"voice_gender": None})
    hit = await mine.lookup(ANA, "opening hours")
    assert (hit.voice_gender, hit.text_only, hit.language) == ("", False, "")


async def test_the_oldest_answer_and_the_oldest_scope_go_first():
    store = InMemoryAnswerStore(max_per_scope=2, max_scopes=2)

    async def there(scope, text):
        return await store.lookup(scope, [0.0], text=text, threshold=1.0) is not None

    for text in ("one", "two", "three"):
        await store.put("a", [1.0], text=text, response="r")
    assert [await there("a", t) for t in ("one", "two", "THREE ")] == [False, True, True]
    await store.put("b", [1.0], text="one", response="r")
    await store.put("a", [1.0], text="two", response="r")            # `a` is written again
    await store.put("c", [1.0], text="one", response="r")
    assert [await there(s, "two" if s == "a" else "one") for s in "abc"] == [True, False, True]


# ── configuration and failure ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("threshold", [0, -1, 1.01, NAN, INF, True, None, "0.9"], ids=repr)
def test_a_threshold_that_is_no_cosine_is_refused(threshold):
    with pytest.raises(ValueError, match="threshold"):
        cache(threshold=threshold)
    assert cache(threshold=1)


def test_the_other_limits_are_refused_too():
    with pytest.raises(ValueError, match="forbidden_keys"):
        cache(forbidden_keys="sent")
    with pytest.raises(ValueError, match="max_per_scope"):
        InMemoryAnswerStore(max_per_scope=0, max_scopes=None)
    with pytest.raises(ValueError, match="max_scopes"):
        InMemoryAnswerStore(max_per_scope=1, max_scopes=0)
    assert isinstance(InMemoryAnswerStore(max_per_scope=1, max_scopes=1), AnswerStore)


class Down:
    async def lookup(self, *args, **kwargs):
        raise OSError("ana asked when do you open")

    put = lookup


async def broken_embed(text):
    raise ConnectionError(text)


def broken_policy(ctx):
    raise KeyError(ctx.user_input)


FAILURES = [({"embed": broken_embed}, "lookup_embed", "ConnectionError"),
            ({"embed": broken_embed}, "store_embed", "ConnectionError"),
            ({"store": Down()}, "lookup_store", "OSError"), ({"store": Down()}, "store_store", "OSError"),
            ({"cacheable": broken_policy}, "policy", "KeyError")]


@pytest.mark.parametrize("changes, step, error", FAILURES, ids=[step for _c, step, _e in FAILURES])
async def test_a_failure_is_a_miss_and_never_the_turn(changes, step, error, caplog):
    async def use(mine):
        if step.startswith("lookup"):
            return await mine.lookup(ANA, "when do you open")
        return await mine.store(ANA, "when do you open", finished_turn())

    seen = []
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert not await use(cache(**changes))
        assert not await use(cache(**changes, on_failure=lambda *told: seen.append(told)))
        assert not await use(cache(**changes, on_failure=lambda step, exc: 1 / 0))
    assert [r.getMessage() for r in caplog.records] == [
        f"answer_cache_failed step={step} error={error}",
        f"answer_cache_failed step={step} error=ZeroDivisionError"]
    assert [(at, type(exc).__name__) for at, exc in seen] == [(step, error)]
    assert {s for _c, s, _e in FAILURES} == set(FAILURE_STEPS)


async def test_an_embedder_that_is_not_available_is_a_quiet_miss(caplog):
    async def none(text):
        return None

    store = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    await cache(store).store(ANA, "q", finished_turn())
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store, embed=none).lookup(ANA, "q") is None
        assert await cache(store).lookup(ANA, "do you deliver") is None              # an ordinary miss
        assert await cache(store, embed=none).store(ANA, "q", finished_turn("other")) is False
    assert (await cache(store).lookup(ANA, "q")).response == finished_turn().superego_result.response
    assert caplog.records == []
