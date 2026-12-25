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
                                              depends_on_the_conversation, has_personal_data,
                                              safe_to_store, same_question, speaks_of_a_moment)
from tests.conftest import FakeNER
from tests.unit._dialogue import INF, NAN, finished_turn, fold

PARTS = ("tenant_id", "persona_id", "role", "contact_id", "room", "knowledge_version")


def scope(*parts):
    return AnswerScope(**dict(zip(PARTS, parts)))


ANA = scope("acme", "shop", "guest", "ana", "private", "v7")
VECTORS = {"when do you open": [1.0, 0.0], "when, do you open": [0.99, 0.05], "do you deliver": [0.0, 1.0]}
WRITE = ToolExecution(tool="book", ok=True, side_effect=True, args={}, result="ok")
PRICES = ToolExecution(tool="price_list", ok=True, args={}, result="50")
AGENDA = ToolExecution(tool="my_lessons", ok=True, args={}, result="Tuesday at ten")


async def embed(text):
    return VECTORS.get(text.strip().lower().rstrip("?"), [0.5, 0.5])


FREE = {"awaiting_confirmation": False, "context_dependent": False}


class Free(AnswerCache):
    """A cache asked at the start of a visit in which nothing waits, which is what most tests are about."""

    async def lookup(self, *given, **facts):
        return await super().lookup(*given, **{**FREE, **facts})

    async def store(self, *given, **facts):
        return await super().store(*given, **{**FREE, **facts})


NOW, HOUR = 1_900_000_000.0, 3600


class Shelf(InMemoryAnswerStore):
    """A store whose entries were put there now, unless a test says when."""

    async def put(self, *given, stored_at=NOW, **entry):
        await super().put(*given, stored_at=stored_at, **entry)


def shelf(*, max_per_scope=8, max_scopes=None):
    return Shelf(max_per_scope=max_per_scope, max_scopes=max_scopes)


def cache(store=None, *, kind=Free, **changes):
    kwargs = {"embed": embed, "threshold": 0.95, "cacheable": lambda ctx: True, "forbidden_keys": ("sent",),
              "max_age_s": HOUR, "clock": lambda: NOW, **changes}
    return kind(store or shelf(), **kwargs)


# ── whose answer it is ─────────────────────────────────────────────────────────────────────

async def test_an_answer_is_said_again_to_the_same_audience_only():
    mine = cache()
    assert await mine.store(ANA, "When do you open?", finished_turn("At nine.")) is True
    hit = await mine.lookup(ANA, "when, do you open?")
    assert (hit.response, hit.voice_gender, hit.text_only, hit.language) == ("At nine.", "", False, "")
    assert AnswerHit("r", 1.0, "q", "s").text_only is False
    for part, other in zip(PARTS, ("other", "clinic", "admin", "bruno", "the garden group", "v8")):
        assert await mine.lookup(replace(ANA, **{part: other}), "When do you open?") is None


# Each part with two that differ only in their case or in their edges, two that a separator could move
# into the part beside it, one that JSON writes as it writes the character beside it, and ones that
# name nobody.
SOMEBODY = ("a", "A", "a ", "a:a", 'a", "a', "\U0001f600a", "\ud83d\ude00a")
NOBODY = (None, "", " \t", "\u200b", "-", "None", " null", "chat:None", "undefined", 7, float("nan"))


def test_no_two_scopes_share_a_key():
    scopes = [scope(*six) for six in itertools.product(SOMEBODY[1:], repeat=6)]
    keys = {one.key for one in scopes}
    assert None not in keys and len(keys) == len(scopes) == 6 ** 6


async def test_whatever_the_parts_are_nobody_reads_the_answer_of_another():
    chosen = random.Random(7)
    everybody = {tuple(chosen.choice(SOMEBODY) for _ in PARTS) for _ in range(150)}
    mine = cache()
    for parts in everybody:
        assert await mine.store(scope(*parts), "When do you open?", finished_turn(ascii(parts))) is True
    asked = answered = 0
    for parts in everybody:
        for at, other in itertools.product(range(6), (*SOMEBODY, *NOBODY)):
            asking = (*parts[:at], other, *parts[at + 1:])
            hit = await mine.lookup(scope(*asking), "When do you open?")
            assert (hit.response if hit else None) == (ascii(asking) if asking in everybody else None)
            asked, answered = asked + 1, answered + (hit is not None)
    assert asked == len(everybody) * 108 and len(everybody) * 6 <= answered < asked


def test_a_scope_is_written_with_the_names_of_all_its_parts():
    with pytest.raises(TypeError):
        AnswerScope(tenant_id="acme", persona_id="shop", role="guest", contact_id="ana", room="private")
    with pytest.raises(TypeError):
        AnswerScope("acme", "shop", "guest", "ana", "private", "v7")


@pytest.mark.parametrize("asking, part", [
    *[(replace(ANA, **{part: nobody}), part) for part in PARTS for nobody in NOBODY],
    (scope("acme", "", "", "", "", ""), "persona_id"), ("acme:ana", "scope"), (None, "scope")], ids=str)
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
    ({"response": " "}, "empty"), ({"response": None}, "empty"),
    *[({"stored_at": unread}, "stored_at") for unread in (0.0, None, NAN, INF, -1, True, "1900000000")]],
    ids=str)
async def test_a_store_that_returns_another_answer_is_not_believed(change, reason, caplog):
    good = {"response": "At nine.", "similarity": 0.95, "question": "opening hours", "scope": ANA.key,
            "stored_at": NOW}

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


# ── for how long ───────────────────────────────────────────────────────────────────────────

async def intent_of(ctx):
    return (await FakeNER().process(ctx, None)).intent


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


async def test_an_answer_made_from_other_knowledge_is_not_found_and_comes_back_with_it():
    mine = cache()
    await mine.store(ANA, "how much is the apron?", finished_turn("Fifty."))
    risen = replace(ANA, knowledge_version="v8")
    assert await mine.lookup(risen, "how much is the apron?") is None
    await mine.store(risen, "how much is the apron?", finished_turn("Sixty."))
    for asking, price in ((risen, "Sixty."), (ANA, "Fifty.")):
        assert (await mine.lookup(asking, "how much is the apron?")).response == price


async def test_an_answer_lives_as_long_as_the_host_says_and_no_longer(caplog):
    clock = Clock()
    mine = cache(clock=clock)
    await mine.store(ANA, "opening hours", finished_turn("Nine."))
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        for at, there in ((0, True), (HOUR - 1, True), (HOUR, False), (HOUR + 1, False), (HOUR * 900, False),
                          (-1, False), (NAN, False), (None, False)):
            clock.now = at if at is None else NOW + at
            assert (await mine.lookup(ANA, "opening hours") is not None) is there, at
    assert caplog.records == []
    clock.now = NOW + HOUR
    await mine.store(ANA, "opening hours", finished_turn("Ten."))
    clock.now += HOUR - 1
    hit = await mine.lookup(ANA, "opening hours")
    assert (hit.response, hit.stored_at) == ("Ten.", NOW + HOUR)


async def test_the_age_counts_from_before_the_embedder_and_until_after_it():
    clock = Clock()

    async def slow(text):
        clock.now += HOUR / 2
        return await embed(text)

    mine = cache(clock=clock, embed=slow)
    assert await mine.store(ANA, "opening hours", finished_turn()) is True
    assert await mine.lookup(ANA, "opening hours") is None


@pytest.mark.parametrize("unread", [None, 0, -5, NAN, INF, True, "noon"], ids=repr)
async def test_without_the_time_nothing_is_stored_and_nothing_is_young_enough(unread):
    held = shelf()
    assert await cache(held, clock=lambda: unread).store(ANA, "opening hours", finished_turn("Ten.")) is False
    await cache(held).store(ANA, "opening hours", finished_turn("Nine."))
    assert await cache(held, clock=lambda: unread).lookup(ANA, "opening hours") is None
    assert (await cache(held).lookup(ANA, "opening hours")).response == "Nine."


@pytest.mark.parametrize("age", [0, -1, NAN, INF, True, None, "60"], ids=repr)
def test_an_age_that_is_no_length_of_time_is_refused(age):
    with pytest.raises(ValueError, match="max_age_s"):
        cache(max_age_s=age)


def test_the_age_and_the_clock_are_required():
    for left_out in ("max_age_s", "clock"):
        given = {"embed": embed, "threshold": 0.95, "cacheable": lambda ctx: True, "forbidden_keys": (),
                 "max_age_s": HOUR, "clock": lambda: NOW}
        del given[left_out]
        with pytest.raises(TypeError, match=left_out):
            AnswerCache(shelf(), **given)


async def test_a_company_can_take_back_everything_that_was_said_in_its_name():
    mine, tenants = cache(), ("acme", "acme shop", 'acme", "shop', "acm", "acme%", "Acme")
    scopes = [replace(ANA, tenant_id=tenant, contact_id=contact, knowledge_version=version)
              for tenant in tenants for contact in ("ana", "bruno") for version in ("v7", "v8")]
    for gone in tenants:
        for one in scopes:
            assert await mine.store(one, "opening hours", finished_turn(one.tenant_id)) is True
        await mine.invalidate(gone)
        assert {one.tenant_id for one in scopes if await mine.lookup(one, "opening hours")} == (
            set(tenants) - {gone})


async def test_a_store_forgets_the_scopes_that_start_with_the_text_and_no_other():
    store = shelf()
    for scope in ("ab", "a", "ba", "b"):
        await store.put(scope, [1.0], text="opening hours", response="r")
    await store.invalidate("a")
    there = [scope for scope in ("ab", "a", "ba", "b")
             if await store.lookup(scope, [1.0], text="opening hours", threshold=0.5)]
    assert there == ["ba", "b"]


@pytest.mark.parametrize("nobody", NOBODY, ids=repr)
async def test_nobody_is_no_company_to_take_anything_back(nobody):
    with pytest.raises(ValueError, match="tenant_id"):
        await cache().invalidate(nobody)


async def test_an_answer_that_could_not_be_taken_back_is_not_a_silence():
    seen = []
    with pytest.raises(OSError):
        await cache(Down(), on_failure=lambda *told: seen.append(told)).invalidate("acme")
    assert seen == []


async def test_of_two_equally_close_answers_the_later_one():
    for first, second in ((1, 2), (2, 1)):
        store = shelf()
        await store.put("s", [1.0], text="minha avó vem", response="1", stored_at=NOW + first)
        await store.put("s", [1.0], text="minha avô vem", response="2", stored_at=NOW + second)
        hit = await store.lookup("s", [1.0], text="minha avo vem", threshold=0.5)
        assert hit.stored_at == NOW + 2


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
    held = shelf()
    await held.put(ANA.key, [0.5, 0.5], text=message or "", response="Booked.")      # by an older release
    mine = cache(held)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(ANA, message) is None
        assert await mine.store(ANA, message, finished_turn("Sent.")) is False
    kept = await held.lookup(ANA.key, [0.5, 0.5], text=message or "", threshold=0.5)
    assert (kept.response if kept else None) == ("Booked." if same_question(message, message) else None)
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


HOLD, CONTEXT = "answer_cache_hold_unknown", "answer_cache_context_unknown"


@pytest.mark.parametrize("facts, told", [
    ({}, [HOLD, CONTEXT]), ({"context_dependent": False}, [HOLD]),
    ({"awaiting_confirmation": False}, [CONTEXT]),
    *[({**FREE, "awaiting_confirmation": unread}, [HOLD]) for unread in (None, 0)],
    *[({**FREE, "context_dependent": unread}, [CONTEXT]) for unread in (None, 0, "false")],
    ({**FREE, "awaiting_confirmation": True}, []), ({**FREE, "context_dependent": True}, [])], ids=repr)
async def test_a_message_nobody_spoke_for_is_not_stored_and_not_answered(facts, told, caplog):
    held = shelf()
    await cache(held).store(ANA, "opening hours", finished_turn("Nine."))
    mine = cache(held, kind=AnswerCache)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(ANA, "opening hours", **facts) is None
        assert await mine.store(ANA, "opening hours", finished_turn("Ten."), **facts) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [("WARNING", line) for line in told] * 2
    assert (await mine.lookup(ANA, "opening hours", **FREE)).response == "Nine."


async def test_how_much_is_it_is_not_answered_with_the_price_of_the_last_subject():
    mine = cache(kind=AnswerCache)
    first = {"awaiting_confirmation": False}
    for asked in ("quanto custa?", "quanto custa a consulta?", "qual o valor da matrícula?", "tem desconto?"):
        assert await mine.store(ANA, asked, finished_turn("Fifty."), **first) is False
        assert await mine.lookup(ANA, asked, **first) is None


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


def ran(*calls, by="the executor"):
    ctx = finished_turn(executions=calls if by == "the executor" else ())
    if by == "an earlier attempt":
        ctx.turn_executions = list(calls)
    if by == "a second agent":
        ctx.consult_result = finished_turn(executions=calls).ego_result
    return ctx


FAILED = PRICES.model_copy(update={"ok": False})


@pytest.mark.parametrize("by", ["the executor", "an earlier attempt", "a second agent"])
async def test_a_turn_that_called_a_tool_is_stored_only_when_the_host_listed_it_and_it_worked(by):
    for calls, listed, stored in (
            ((), (), True), ((PRICES,), (), False), ((PRICES,), ("price_list",), True),
            ((PRICES, PRICES), ("price_list", "hours"), True), ((AGENDA,), ("price_list",), False),
            ((PRICES, AGENDA), ("price_list",), False), ((AGENDA, PRICES), ("price_list",), False),
            ((FAILED,), ("price_list",), False), ((PRICES, FAILED), ("price_list",), False),
            ((WRITE,), ("book",), False)):
        ctx = ran(*calls, by=by)
        assert safe_to_store(ctx, forbidden_keys=(), cacheable_tools=listed) is stored, (calls, listed)
        assert await cache(cacheable_tools=listed).store(ANA, "opening hours", ctx) is stored
        assert await cache().store(ANA, "opening hours", ctx) is (stored and not calls)


@pytest.mark.parametrize("carrier", ["turn_executions", "ego_result", "consult_result"])
def test_calls_that_cannot_be_read_allow_nothing(carrier):
    ctx = finished_turn()
    object.__setattr__(ctx, carrier, 7)
    if carrier == "ego_result":          # what the rest of the rule reads of it is there
        object.__setattr__(ctx, carrier, type("Ego", (), {"pending_confirmation": []})())
    assert safe_to_store(ctx, forbidden_keys=(), cacheable_tools=("price_list",)) is False


# Invented numbers. The documents have the check digits of a document, unless it is said that not.
PERSONAL = ["529.982.247-25", "52998224725", "529 982 247 25", "529.982.247/25", "529.982.247-26",
            "10/12 529 982 247 25", "529 982 247 25 10 30", "5 2 9 9 8 2 2 4 7 2 5", "11 222 333 0001 81",
            "11.222.333/0001-81", "219-09-9999", "ana@example.com", "(11) 97000-1111",
            "97000-1111", "11970001111", "01310-100", "4111 1111 1111 1111", "senha: girassol",
            "123e4567-e89b-42d3-a456-426614174000"]
NOBODYS = ["The shop opens at nine.", "R$ 1.500,00 em 12 vezes", "de 10/12/2030 a 15/12/2030, das 10h às 12h",
           "sala 204, 3 alunos", "529 982 247 26", "10/12/2030 - 15/12/2030",
           "1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11", "", None, "a loja da Ana"]


@pytest.mark.parametrize("value", PERSONAL)
async def test_personal_data_is_not_stored_in_the_reply_nor_in_the_question(value):
    assert has_personal_data(value) is has_personal_data(f"(o número é {value}, viu?)") is True
    held = shelf()
    assert await cache(held).store(ANA, "opening hours", finished_turn(f"It is {value}.")) is False
    question = f"qual a matrícula de {value}"
    assert await cache(held).store(ANA, question, finished_turn()) is False
    typed = finished_turn()
    typed.user_input = question
    assert await cache(held).store(ANA, "opening hours", typed) is False
    assert await held.lookup(ANA.key, [0.5, 0.5], text="opening hours", threshold=0.1) is None
    await held.put(ANA.key, [0.5, 0.5], text=question, response="r")          # by an older release
    assert await cache(held).lookup(ANA, question) is None


@pytest.mark.parametrize("value", NOBODYS, ids=repr)
async def test_a_number_that_is_nobodys_is_no_personal_data(value):
    assert has_personal_data(value) is False
    assert await cache().store(ANA, "opening hours", finished_turn(value or "Nine.")) is True


@pytest.mark.parametrize("risk, stored", [("NONE", True), ("LOW", False), ("MEDIUM", False), ("HIGH", False),
                                          ("CRITICAL", False), ("", False), (None, False)], ids=repr)
async def test_a_question_the_ner_found_personal_data_in_leaves_no_answer(risk, stored):
    ctx = finished_turn()
    ctx.intent = await intent_of(ctx)
    object.__setattr__(ctx.intent, "pii_risk", risk)
    assert await cache().store(ANA, "opening hours", ctx) is stored


@pytest.mark.parametrize("text", [
    "a loja abre HOJE?", "o que tem amanha", "Amanhã abrimos às dez.", "Ontem fechou.", "Tem vaga agora.",
    "qual é a próxima aula?", "is the shop open today?", "Tomorrow, at ten.", "We are open now",
    "the next class",
    "¿la tienda abre mañana?", "Hoy no abrimos.", "ama\u0301nha"], ids=ascii)
async def test_what_is_true_of_a_day_is_not_said_again_on_another(text):
    assert speaks_of_a_moment(text) is True
    held = shelf()
    assert await cache(held).store(ANA, text, finished_turn()) is False
    assert await cache(held).store(ANA, "opening hours", finished_turn(text)) is False
    await held.put(ANA.key, [0.5, 0.5], text=text, response="r")          # by an older release
    assert await cache(held).lookup(ANA, text) is None


@pytest.mark.parametrize("text", ["a loja abre de manhã?", "Abrimos no sábado.", "do you know?", "", None],
                         ids=ascii)
def test_what_is_true_of_every_day_does_not_speak_of_a_moment(text):
    assert speaks_of_a_moment(text) is False


async def test_a_message_too_long_to_come_back_is_not_read():
    seen = []

    async def told(text):
        seen.append(text)
        return [1.0]

    mine, longest = cache(embed=told), "vaso " * 100
    assert await mine.store(ANA, longest, finished_turn()) is True
    assert await mine.lookup(ANA, longest) is not None
    assert await mine.store(ANA, longest + "s", finished_turn()) is False
    assert await mine.lookup(ANA, longest + "s") is await mine.lookup(ANA, "a." * 100_000) is None
    assert seen == [longest] * 2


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


# ── the same question ──────────────────────────────────────────────────────────────────────

# Sentences with a hole, and the words of one kind that fill it. Two fillers of a kind are two questions.
KINDS = [
    (("tem desconto para {} alunos?", "a room for {} people", "a sala {} tem janela?"),
     ("2", "3", "23", "32", "2 3", "2,3", "2.3", "2-3", "2/3", "2+3", "-2", "dois", "três", "1.500", "1500",
      "1,500", "15,00", "½", "²")),
    (("a aula da {} é boa?", "quanto cobra o professor {}?", "is {} a good teacher?"),
     ("Ana", "Anna", "Bruno", "Bruna", "Ana Lima", "Ana Luz", "Lima Ana", "Inês", "Zoë",
      "мой", "мои", "が", "か")),
    (("a aula {} tem prova?", "a loja {} abre no feriado?", "the course does {} have a test"),
     ("", "não", "nunca", "sem", "nem", "jamais", "no", "not", "never", "without", "sim")),
    (("a loja abre em {}?", "is the shop open on {}?"),
     ("10/12", "10/11", "12/10", "10/12/2030", "10-12", "10 12", "1012", "10h", "10h30", "10:30", "10.30",
      "10:30h", "22h", "10 am", "10 pm", "sábado", "domingo", "maio", "junho")),
    (("o vaso de 30 {} é bom?", "a pot of 30 {} is good?"),
     ("cm", "mm", "m", "m²", "m³", "kg", "g", "%", "$", "€", "reais", "dias", "horas", "'", '"', "°")),
    (("a loja {} no feriado?", "o preço {} da prova?", "the price {} the test"),
     ("abre", "fecha", "antes", "depois", "sobe", "desce", "before", "after", "with", "without", "up", "down",
      "+", "-1", "😀", "😢", ":)", ":(")),
]


async def test_two_questions_that_differ_in_one_word_never_share_an_answer():
    async def alike(text):          # the worst embedder there is: every question is the same to it
        return [1.0]

    asked = 0
    for holes, fillers in KINDS:
        for hole in holes:
            questions = [hole.format(filler) for filler in fillers]
            for stored in questions:
                mine = cache(embed=alike)
                assert await mine.store(ANA, stored, finished_turn("Yes.")) is True
                answered = [other for other in questions if await mine.lookup(ANA, other)]
                assert answered == [stored]
                asked += len(questions)
    assert asked > 2_500


def worn(question, chosen):
    """The question as somebody types it again: other case, spaces and marks, without its accents."""
    if chosen.random() < 0.5:
        question = fold(question)
    question = "".join(chosen.choice((char.upper(), char)) for char in question)
    words = [word + chosen.choice(("", "", ",", "...", "!", ";")) for word in question.rstrip("?").split()]
    text = chosen.choice((" ", "  ", "\n")).join(words) + chosen.choice(("", "?", " ?", "?!", "!!", "..."))
    return chosen.choice(("{}", " {} ", "¿{}", "“{}”", "*{}*", "«{}»")).format(text)


async def test_the_same_words_are_the_same_question_however_they_are_typed():
    chosen, mine = random.Random(11), cache()
    questions = [hole.format(filler) for hole, filler in (
        ("tem desconto para {} alunos?", "23"), ("a aula da {} é boa?", "Inês"),
        ("a loja {} abre cedo?", "já"),
        ("the shop does {} open early", "ever"), ("a loja abre em {}?", "maio às 10h30"),
        ("o vaso de {} é bom?", "30 cm"), ("quem {} matrícula?", "paga a"),
        ("¿cuánto cuesta {}?", "la matrícula"))]
    for question in questions:
        await mine.store(ANA, question, finished_turn(question))
    for question in questions * 50:
        hit = await mine.lookup(ANA, worn(question, chosen))
        assert hit is not None and hit.response == question


@pytest.mark.parametrize("one, other", [
    ("minha avó vem", "minha avô vem"), ("no, open the shop", "no open the shop"),
    ("não. Abre?", "Não abre?"),
    ("its price", "it's price"), ("aulas 5 - 8", "aulas 5, 8"), ("aulas 5 - 8", "aulas 5 8"),
    ("aulas 5 , - 8", "aulas 5 8"),
    ("sala -5", "sala 5"), ("dose .5 mg", "dose 5 mg"), ("tela 5'", "tela 5"), ("tela 5'", 'tela 5"'),
    ("a b", "b a"), ("a b", "a"), ("a", "a a"), ("", ""), ("?", "?"), (None, None), ("...", ""), ("a", None)],
    ids=ascii)
def test_what_changes_the_question_changes_the_answer(one, other):
    assert same_question(one, other) is same_question(other, one) is False


@pytest.mark.parametrize("one, other", [
    ("minha avó vem", "minha avo vem"), ("aulas 5-8", "aulas 5 - 8"), ("aulas 5 , - 8", "aulas 5,-8"), ("sala 5?", "Sala 5"),
    ("30cm", "30 CM"),
    ("oi, no sábado abre?", "oi no sabado abre"), ("a aula é boa? não", "a aula é boa, não?"),
    ("Voce\u0302 vende", "você vende"), ("wi-fi", "WI FI"), ("aula 'boa'", "aula boa")], ids=ascii)
def test_what_says_nothing_does_not(one, other):
    assert same_question(one, other) is same_question(other, one) is True


async def test_a_store_that_only_compares_vectors_is_no_fault_and_no_answer(caplog):
    class Closest(InMemoryAnswerStore):
        async def lookup(self, scope, embedding, *, text, threshold):
            return AnswerHit("Two lessons a week.", 0.99, "2 students", scope, stored_at=NOW)

    store = Closest(max_per_scope=8, max_scopes=None)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store).lookup(ANA, "room for 3 students") is None
        assert await cache(store).lookup(ANA, "3 students") is None
    assert (await cache(store).lookup(ANA, "2 Students!")).response == "Two lessons a week."
    assert caplog.records == []


# ── the match ──────────────────────────────────────────────────────────────────────────────

async def test_the_closest_question_answers_and_a_far_one_does_not():
    mine = cache()
    await mine.store(ANA, "opening hours", finished_turn("Nine to five."))
    await mine.store(ANA, "when do you open", finished_turn("At nine."))
    hit = await mine.lookup(ANA, " When do you open ")
    assert (hit.response, hit.similarity, hit.question) == ("At nine.", 1.0, "when do you open")
    assert await mine.lookup(ANA, "do you deliver") is None
    assert await cache(threshold=1).lookup(ANA, "opening, hours") is None
    await mine.store(ANA, "a question with no vector of its own", finished_turn())
    for blank in ("", "  ", None):
        assert await mine.lookup(ANA, blank) is None
        assert await mine.store(ANA, blank, finished_turn()) is False


async def test_a_vector_of_another_size_or_with_no_length_matches_nothing():
    store = shelf()
    await store.put("s", [0.0, 0.0], text="zero", response="z")
    await store.put("s", [], text="none", response="n")
    await store.put("s", [1.0, 1.0, 0.0], text="three", response="t")
    for vector in ([1.0], [1.0, 0.0], []):
        for text in ("zero", "none", "three"):
            assert await store.lookup("s", vector, text=text + "?", threshold=0.5) is None


@pytest.mark.parametrize("asked, stored, cosine", [
    ([3.0, 4.0], [4.0, 3.0], 0.96), ([30.0, 40.0], [0.4, 0.3], 0.96), ([0.03, 0.04], [0.04, 0.03], 0.96),
    ([5.0, 0.0], [0.5, 0.0], 1.0), ([1.0, 1.0], [1.0, 0.0], 0.5 ** 0.5), ([2.0, 0.0], [-3.0, 0.0], None),
    ([2.0, 0.0], [0.0, 9.0], None)], ids=str)
async def test_how_long_a_vector_is_says_nothing_about_the_question(asked, stored, cosine):
    store = shelf()
    await store.put("s", stored, text="opening hours", response="r")
    hit = await store.lookup("s", asked, text="opening hours?", threshold=0.7)
    assert (hit.similarity if hit else None) == (None if cosine is None else pytest.approx(cosine))
    assert await store.lookup("s", asked, text="opening hours?", threshold=0.7072) is None or cosine >= 0.96


async def test_a_question_is_the_same_whatever_its_case_and_its_edges():
    store = shelf()
    await store.put("s", [1.0], text=" One ", response="first")
    await store.put("s", [0.0], text="oNE  ", response="second")
    assert (await store.lookup("s", [0.0], text="ONE\n", threshold=1.0)).response == "second"
    assert await store.lookup("s", [1.0], text="other", threshold=0.5) is None      # one entry, refreshed


async def test_a_question_asked_again_replaces_the_one_that_was_there():
    store = shelf(max_per_scope=2)
    for text in ("other", "quando você abre?", "Quando voce abre"):
        await store.put("s", [1.0], text=text, response=text)
    hit = await store.lookup("s", [1.0], text="quando você abre", threshold=0.5)
    assert (hit.question, hit.response) == ("Quando voce abre",) * 2
    assert await store.lookup("s", [1.0], text="other", threshold=0.5) is not None        # two, not three


async def test_a_word_without_accents_that_may_be_two_words_gets_the_closest_answer():
    store = shelf()
    await store.put("s", [1.0, 0.0], text="minha avó vem", response="she", stored_at=NOW - 1)
    await store.put("s", [0.0, 1.0], text="minha avô vem", response="he")
    for vector, response in (([0.9, 0.5], "she"), ([0.5, 0.9], "he")):
        assert (await store.lookup("s", vector, text="minha avo vem", threshold=0.5)).response == response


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
    store = shelf(max_per_scope=2, max_scopes=2)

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
    for tools in ("price_list", None, [3]):
        with pytest.raises(ValueError, match="cacheable_tools"):
            cache(cacheable_tools=tools)
    with pytest.raises(ValueError, match="max_per_scope"):
        InMemoryAnswerStore(max_per_scope=0, max_scopes=None)
    with pytest.raises(ValueError, match="max_scopes"):
        InMemoryAnswerStore(max_per_scope=1, max_scopes=0)
    assert isinstance(InMemoryAnswerStore(max_per_scope=1, max_scopes=1), AnswerStore)


class Down:
    async def lookup(self, *args, **kwargs):
        raise OSError("ana asked when do you open")

    put = invalidate = lookup


def broken_clock():
    raise TimeoutError("ana")


async def broken_embed(text):
    raise ConnectionError(text)


def broken_policy(ctx):
    raise KeyError(ctx.user_input)


FAILURES = [({"embed": broken_embed}, "lookup_embed", "ConnectionError"),
            ({"embed": broken_embed}, "store_embed", "ConnectionError"),
            ({"store": Down()}, "lookup_store", "OSError"), ({"store": Down()}, "store_store", "OSError"),
            ({"cacheable": broken_policy}, "policy", "KeyError"),
            ({"clock": broken_clock}, "clock", "TimeoutError")]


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

    store = shelf()
    await cache(store).store(ANA, "Opening hours", finished_turn())
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store, embed=none).lookup(ANA, "Opening hours") is None
        assert await cache(store).lookup(ANA, "do you deliver") is None              # an ordinary miss
        assert await cache(store, embed=none).store(ANA, "Opening hours", finished_turn("other")) is False
    assert (await cache(store).lookup(ANA, "Opening hours")).response == finished_turn().superego_result.response
    assert caplog.records == []
