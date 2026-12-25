"""A stored reply: whose it is, which turns may leave one, and what a failure costs."""

from __future__ import annotations

import itertools
import logging
import random
from dataclasses import replace

import pytest

from cogno_anima.types import ToolExecution
from cogno_soma.dialogue.answer_cache import (FAILURE_STEPS, AnswerCache, AnswerHit, AnswerScope,
                                              AnswerStore, InMemoryAnswerStore,
                                              depends_on_the_conversation, safe_to_store)
from tests.unit._dialogue import INF, NAN, finished_turn

PARTS = ("tenant_id", "persona_id", "role", "contact_id", "room")


def scope(*parts):
    return AnswerScope(**dict(zip(PARTS, parts)))


ANA = scope("acme", "shop", "guest", "ana", "private")
VECTORS = {"when do you open": [1.0, 0.0], "opening hours": [0.99, 0.05], "do you deliver": [0.0, 1.0]}
WRITE = ToolExecution(tool="book", ok=True, side_effect=True, args={}, result="ok")


async def embed(text):
    return VECTORS.get(text.strip().lower().rstrip("?"), [0.5, 0.5])


class Free(AnswerCache):
    """A cache in a conversation where nothing waits for a "yes", which is what most tests are about."""

    async def lookup(self, *given, awaiting_confirmation=False, **facts):
        return await super().lookup(*given, awaiting_confirmation=awaiting_confirmation, **facts)

    async def store(self, *given, awaiting_confirmation=False, **facts):
        return await super().store(*given, awaiting_confirmation=awaiting_confirmation, **facts)


def cache(store=None, *, kind=Free, **changes):
    kwargs = {"embed": embed, "threshold": 0.95, "cacheable": lambda ctx: True, "forbidden_keys": ("sent",),
              **changes}
    return kind(store or InMemoryAnswerStore(max_per_scope=8, max_scopes=None), **kwargs)


# ── whose answer it is ─────────────────────────────────────────────────────────────────────

async def test_an_answer_is_said_again_to_the_same_audience_only():
    mine = cache()
    assert await mine.store(ANA, "When do you open?", finished_turn("At nine.")) is True
    hit = await mine.lookup(ANA, "opening hours")
    assert (hit.response, hit.voice_gender, hit.text_only, hit.language) == ("At nine.", "", False, "")
    assert AnswerHit("r", 1.0, "q", "s").text_only is False
    for part, other in zip(PARTS, ("other", "clinic", "admin", "bruno", "the garden group")):
        assert await mine.lookup(replace(ANA, **{part: other}), "When do you open?") is None


# Each part with two that differ only in their case or in their edges, two that a separator could move
# into the part beside it, one that JSON writes as it writes the character beside it, and ones that
# name nobody.
SOMEBODY = ("a", "A", "a ", "a:a", 'a", "a', "\U0001f600a", "\ud83d\ude00a")
NOBODY = (None, "", " \t", "\u200b", "-", "None", " null", "chat:None", "undefined", 7, float("nan"))


def test_no_two_scopes_share_a_key():
    scopes = [scope(*five) for five in itertools.product(SOMEBODY, repeat=5)]
    keys = {one.key for one in scopes}
    assert None not in keys and len(keys) == len(scopes) == 7 ** 5


async def test_whatever_the_parts_are_nobody_reads_the_answer_of_another():
    chosen = random.Random(7)
    everybody = {tuple(chosen.choice(SOMEBODY) for _ in PARTS) for _ in range(150)}
    mine = cache()
    for parts in everybody:
        assert await mine.store(scope(*parts), "When do you open?", finished_turn(ascii(parts))) is True
    asked = answered = 0
    for parts in everybody:
        for at, other in itertools.product(range(5), (*SOMEBODY, *NOBODY)):
            asking = (*parts[:at], other, *parts[at + 1:])
            hit = await mine.lookup(scope(*asking), "When do you open?")
            assert (hit.response if hit else None) == (ascii(asking) if asking in everybody else None)
            asked, answered = asked + 1, answered + (hit is not None)
    assert asked == len(everybody) * 90 and len(everybody) * 5 <= answered < asked


def test_a_scope_is_written_with_the_names_of_all_its_parts():
    with pytest.raises(TypeError):
        AnswerScope(tenant_id="acme", persona_id="shop", role="guest", contact_id="ana")
    with pytest.raises(TypeError):
        AnswerScope("acme", "shop", "guest", "ana", "private")


@pytest.mark.parametrize("asking, part", [
    *[(replace(ANA, **{part: nobody}), part) for part in PARTS for nobody in NOBODY],
    (scope("acme", "", "", "", ""), "persona_id"), ("acme:ana", "scope"), (None, "scope")], ids=str)
async def test_a_scope_with_a_part_missing_stores_and_finds_nothing(asking, part, caplog):
    class Untouched:
        def __getattr__(self, name):
            raise AssertionError(name)

    mine = cache(Untouched())
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(asking, "When do you open?") is None
        assert await mine.store(asking, "When do you open?", finished_turn()) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", f"answer_cache_scope_refused part={part}")] * 2


@pytest.mark.parametrize("change, reason", [
    ({"scope": replace(ANA, contact_id="bruno").key}, "scope"), ({"scope": ""}, "scope"),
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
    assert await cache(store).lookup(ANA, "Opening hours") is store.hit
    store.hit = AnswerHit(**{**good, **change})
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store).lookup(ANA, "Opening hours") is None
    assert [r.getMessage() for r in caplog.records] == [f"answer_cache_hit_refused reason={reason}"]


# ── which messages, and when ───────────────────────────────────────────────────────────────

DEPENDENT = ["sim", "Sim!", "siiim", "não", "NAO, obrigado", "isso mesmo", "pode mandar", "ok", "kkkk", "s",
             "yes please", "No.", "sí", "dale", "\N{THUMBS UP SIGN}", "?", "", "  ", None,
             "esse", "aquele ali", "you", "ele", "la segunda", "quando?", "why?",
             "2", "três", "15h", "R$ 1.500,00", "12/05", "o segundo", "the second one", "amanhã às 10",
             "quanto custa esse?", "how much is that one?", "¿cuánto cuesta esta?",
             "Vocês entregam lá?", "tem outro horário?", "e no sábado?", "And on Saturday?",
             "e a matrícula?", "And the parking lot?", "correct", "All of them"]
ON_ITS_OWN = ["qual é o horário de sábado?", "a loja está aberta no domingo?", "quanto custa a matrícula?",
              "what time do you open?", "is the shop open on Sunday?", "opening hours",
              "¿cuánto cuesta la matrícula?", "¿está abierto el sábado?", "tem estacionamento?",
              "vocês vendem vasos de 30 cm?", "simulado de matemática", "notícias da semana", "wi fi?"]


@pytest.mark.parametrize("message", DEPENDENT, ids=ascii)
async def test_a_message_that_needs_the_one_before_it_is_never_stored_and_never_answered(message, caplog):
    assert depends_on_the_conversation(message) is True
    held = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    await held.put(ANA.key, [0.5, 0.5], text=message or "", response="Booked.")      # by an older release
    mine = cache(held)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(ANA, message) is None
        assert await mine.store(ANA, message, finished_turn("Sent.")) is False
    assert (await held.lookup(ANA.key, [0.5, 0.5], text="", threshold=0.5)).response == "Booked."
    assert caplog.records == []


@pytest.mark.parametrize("message", ON_ITS_OWN, ids=ascii)
async def test_a_question_that_stands_alone_is_answered_unless_the_caller_knows_better(message):
    assert depends_on_the_conversation(message) is False
    mine = cache()
    for flag in (True, None, 1, "false"):
        assert await mine.store(ANA, message, finished_turn(), context_dependent=flag) is False
    assert await mine.store(ANA, message, finished_turn()) is True
    for flag in (True, None, 0, "false"):
        assert await mine.lookup(ANA, message, context_dependent=flag) is None
    assert (await mine.lookup(ANA, message)).response == finished_turn().superego_result.response


def test_accents_decomposed_and_long_messages_read_the_same():
    assert depends_on_the_conversation("Vocês entregam la\u0301?") is True
    assert depends_on_the_conversation("na\u0303o") is True
    assert depends_on_the_conversation("sim " * 50_000) is True
    assert depends_on_the_conversation("s" * 200_000) is True
    assert depends_on_the_conversation("sim " * 50_000 + "matrícula") is False


@pytest.mark.parametrize("facts, told", [
    ({}, ["answer_cache_hold_unknown"]), ({"awaiting_confirmation": None}, ["answer_cache_hold_unknown"]),
    ({"awaiting_confirmation": 0}, ["answer_cache_hold_unknown"]), ({"awaiting_confirmation": True}, [])],
    ids=["left out", "none", "no boolean", "one waits"])
async def test_nothing_is_stored_or_answered_while_a_proposal_waits(facts, told, caplog):
    held = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    await cache(held).store(ANA, "opening hours", finished_turn("Nine."))
    mine = cache(held, kind=AnswerCache)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(ANA, "opening hours", **facts) is None
        assert await mine.store(ANA, "opening hours", finished_turn("Ten."), **facts) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [("WARNING", line) for line in told] * 2
    assert (await mine.lookup(ANA, "opening hours", awaiting_confirmation=False)).response == "Nine."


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


def test_one_of_the_forbidden_keys_is_enough_and_a_host_may_have_none():
    promised = finished_turn(metadata={"promised": True, "sent": None})
    assert safe_to_store(promised, forbidden_keys=("sent", "promised")) is False
    assert safe_to_store(promised, forbidden_keys=("sent", "asked")) is True
    assert safe_to_store(promised, forbidden_keys=()) is True


@pytest.mark.parametrize("answer", [False, None, 1, "yes"], ids=repr)
async def test_only_the_literal_true_of_the_policy_stores(answer):
    assert await cache(cacheable=lambda ctx: answer).store(ANA, "Opening hours", finished_turn()) is False


async def test_the_policy_cannot_allow_a_turn_that_wrote():
    asked = []
    mine = cache(cacheable=lambda ctx: asked.append(ctx) or True)
    assert await mine.store(ANA, "Opening hours", finished_turn(executions=[WRITE])) is False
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


@pytest.mark.parametrize("asked, stored, cosine", [
    ([3.0, 4.0], [4.0, 3.0], 0.96), ([30.0, 40.0], [0.4, 0.3], 0.96), ([0.03, 0.04], [0.04, 0.03], 0.96),
    ([5.0, 0.0], [0.5, 0.0], 1.0), ([1.0, 1.0], [1.0, 0.0], 0.5 ** 0.5), ([2.0, 0.0], [-3.0, 0.0], None),
    ([2.0, 0.0], [0.0, 9.0], None)], ids=str)
async def test_how_long_a_vector_is_says_nothing_about_the_question(asked, stored, cosine):
    store = InMemoryAnswerStore(max_per_scope=8, max_scopes=None)
    await store.put("s", stored, text="stored", response="r")
    hit = await store.lookup("s", asked, text="asked", threshold=0.7)
    assert (hit.similarity if hit else None) == (None if cosine is None else pytest.approx(cosine))
    assert await store.lookup("s", asked, text="asked", threshold=0.7072) is None or cosine >= 0.96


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
    await cache(store).store(ANA, "Opening hours", finished_turn())
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store, embed=none).lookup(ANA, "Opening hours") is None
        assert await cache(store).lookup(ANA, "do you deliver") is None              # an ordinary miss
        assert await cache(store, embed=none).store(ANA, "Opening hours", finished_turn("other")) is False
    assert (await cache(store).lookup(ANA, "Opening hours")).response == finished_turn().superego_result.response
    assert caplog.records == []
