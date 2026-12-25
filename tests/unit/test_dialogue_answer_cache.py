"""A stored reply: whose it is, which turns may leave one, and what a failure costs."""

from __future__ import annotations

import itertools
import logging
import random
import re
import textwrap
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from cogno_anima.security.detector import BRAZIL_PATTERNS, INTERNATIONAL_PATTERNS, US_PATTERNS
from cogno_anima.types import ToolExecution
from cogno_soma.dialogue import answer_cache
from cogno_soma.dialogue.answer_cache import (FAILURE_STEPS, SERVED_AT_KEY, AnswerCache, AnswerHit,
                                              AnswerScope, AnswerStore, InMemoryAnswerStore,
                                              depends_on_the_conversation, has_personal_data,
                                              question_key, safe_to_store, speaks_of_a_moment)
from cogno_soma.dialogue.visit import VISIT_AT_KEY, new_visit
from cogno_soma.session_state import append_exchange
from tests.conftest import FakeNER
from tests.unit._dialogue import INF, NAN, finished_turn

PARTS = ("tenant_id", "persona_id", "role", "contact_id", "room", "knowledge_version")


def scope(*parts):
    return AnswerScope(**dict(zip(PARTS, parts)))


ANA = scope("acme", "shop", "guest", "ana", "private", "v7")
WRITE = ToolExecution(tool="book", ok=True, side_effect=True, args={}, result="ok")
PRICES = ToolExecution(tool="price_list", ok=True, args={}, result="50")
AGENDA = ToolExecution(tool="my_lessons", ok=True, args={}, result="Tuesday at ten")


def free(**changes):
    """What is true of a message of text alone, the first of a visit, in a conversation where nobody has
    spoken and nothing waits. Every message has a state of its own."""
    return {"awaiting_confirmation": False, "context_dependent": False, "attached_or_quoted": False,
            "agent_sent": (), "state": {}, **changes}


class Free(AnswerCache):
    """A cache whose messages are all like that, which is what most tests are about."""

    async def lookup(self, *given, **facts):
        return await super().lookup(*given, **free(**facts))

    async def store(self, *given, **facts):
        return await super().store(*given, **free(**facts))


NOW, HOUR = 1_900_000_000.0, 3600


class Shelf(InMemoryAnswerStore):
    """A store whose entries were put there now, unless a test says when."""

    async def put(self, *given, stored_at=NOW, **entry):
        await super().put(*given, stored_at=stored_at, **entry)


def shelf(*, max_per_scope=8, max_scopes=None):
    return Shelf(max_per_scope=max_per_scope, max_scopes=max_scopes)


def cache(store=None, *, kind=Free, **changes):
    kwargs = {"cacheable": lambda ctx: True, "forbidden_keys": ("sent",), "max_age_s": HOUR,
              "visit_s": HOUR / 6, "clock": lambda: NOW, **changes}
    return kind(store or shelf(), **kwargs)


# ── whose answer it is ─────────────────────────────────────────────────────────────────────

async def test_an_answer_is_said_again_to_the_same_audience_only():
    mine = cache()
    assert await mine.store(ANA, "Do you sell pots?", finished_turn("Clay pots.")) is True
    hit = await mine.lookup(ANA, "do you sell  pots")
    assert (hit.response, hit.voice_gender, hit.text_only, hit.language) == ("Clay pots.", "", False, "")
    assert AnswerHit("r", "q", "s").text_only is False
    for part, other in zip(PARTS, ("other", "clinic", "admin", "bruno", "the garden group", "v8")):
        assert await mine.lookup(replace(ANA, **{part: other}), "Do you sell pots?") is None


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
        assert await mine.store(scope(*parts), "Do you sell pots?", finished_turn(ascii(parts))) is True
    asked = answered = 0
    for parts in everybody:
        for at, other in itertools.product(range(6), (*SOMEBODY, *NOBODY)):
            asking = (*parts[:at], other, *parts[at + 1:])
            hit = await mine.lookup(scope(*asking), "Do you sell pots?")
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
        assert await mine.lookup(asking, "Do you sell pots?") is None
        assert await mine.store(asking, "Do you sell pots?", finished_turn()) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", f"answer_cache_scope_refused part={part}")] * 2


@pytest.mark.parametrize("change, reason", [
    ({"scope": replace(ANA, contact_id="bruno").key}, "scope"), ({"scope": ""}, "scope"),
    ({"question": "price of a po"}, "question"), ({"question": "Price of a pot"}, "question"),
    ({"question": "príce of a pot"}, "question"), ({"question": None}, "question"),
    ({"response": " "}, "empty"), ({"response": None}, "empty"),
    *[({"stored_at": unread}, "stored_at") for unread in (0.0, None, NAN, INF, -1, True, "1900000000")]],
    ids=str)
async def test_a_store_that_returns_another_answer_is_not_believed(change, reason, caplog):
    good = {"response": "Clay pots.", "question": "price of a pot", "scope": ANA.key, "stored_at": NOW}

    class Store:
        hit = AnswerHit(**good)

        async def lookup(self, scope, question):
            return self.hit

    store = Store()
    assert await cache(store).lookup(ANA, "Price of a pot") is store.hit
    store.hit = AnswerHit(**{**good, **change})
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(store).lookup(ANA, "Price of a pot") is None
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
    await mine.store(ANA, "price of a pot", finished_turn("Clay."))
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        for at, there in ((0, True), (NAN, False), (None, False), (HOUR - 1, True), (HOUR, False),
                          (HOUR + 1, False)):
            clock.now = at if at is None else NOW + at
            assert (await mine.lookup(ANA, "price of a pot") is not None) is there, at
    assert caplog.records == []
    clock.now = NOW + HOUR * 900
    assert await mine.lookup(ANA, "price of a pot") is None
    await mine.store(ANA, "price of a pot", finished_turn("Glass."))
    clock.now += HOUR - 1
    hit = await mine.lookup(ANA, "price of a pot")
    assert (hit.response, hit.stored_at) == ("Glass.", NOW + HOUR * 900)


async def test_an_answer_from_the_future_is_not_served():
    held = shelf()
    await held.put(ANA.key, "price of a pot", response="Fifty.", stored_at=NOW + 1)
    for now, there in ((NOW, False), (NOW + 0.5, False), (NOW + 1, True), (NOW + HOUR, True)):
        assert (await cache(held, clock=lambda: now).lookup(ANA, "price of a pot") is not None) is there


async def test_a_clock_that_goes_back_takes_what_was_stored_with_it(caplog):
    clock, asked = Clock(), {name: f"price of a {name} pot" for name in ("clay", "glass", "iron", "stone")}
    mine = cache(clock=clock, max_age_s=2 * HOUR)
    await mine.store(ANA, asked["clay"], finished_turn("Fifty."))
    clock.now = NOW + HOUR
    await mine.store(ANA, asked["glass"], finished_turn("Sixty."))
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        for behind in (HOUR - 1, 0, -HOUR, HOUR - 0.5):
            clock.now = NOW + behind
            assert await mine.lookup(ANA, asked["clay"]) is await mine.lookup(ANA, asked["glass"]) is None
            assert await mine.store(ANA, asked["iron"], finished_turn("Seventy.")) is False
        clock.now = NOW + HOUR                    # the time it had already said: how long ago was that?
        assert await mine.lookup(ANA, asked["clay"]) is await mine.lookup(ANA, asked["glass"]) is None
        assert [r.getMessage() for r in caplog.records] == ["answer_cache_clock_went_back"]
        clock.now += 1
        assert await mine.store(ANA, asked["stone"], finished_turn("Eighty.")) is True
        clock.now += HOUR
        assert await mine.lookup(ANA, asked["glass"]) is await mine.lookup(ANA, asked["iron"]) is None
        assert (await mine.lookup(ANA, asked["stone"])).response == "Eighty."
        clock.now -= 1
        assert await mine.lookup(ANA, asked["stone"]) is None                              # and once more
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", "answer_cache_clock_went_back")] * 2


async def test_the_age_counts_from_before_the_store_and_until_after_it():
    clock = Clock()

    class Slow(InMemoryAnswerStore):
        async def put(self, *given, **entry):
            clock.now += HOUR / 2
            await super().put(*given, **entry)

        async def lookup(self, *given):
            clock.now += HOUR / 2
            return await super().lookup(*given)

    mine = cache(Slow(max_per_scope=8, max_scopes=None), clock=clock)
    assert await mine.store(ANA, "price of a pot", finished_turn()) is True
    assert await mine.lookup(ANA, "price of a pot") is None


@pytest.mark.parametrize("unread", [None, 0, -5, NAN, INF, True, "noon"], ids=repr)
async def test_without_the_time_nothing_is_stored_and_nothing_is_young_enough(unread):
    held = shelf()
    assert await cache(held, clock=lambda: unread).store(ANA, "price of a pot", finished_turn("Glass.")) is False
    await cache(held).store(ANA, "price of a pot", finished_turn("Clay."))
    assert await cache(held, clock=lambda: unread).lookup(ANA, "price of a pot") is None
    assert (await cache(held).lookup(ANA, "price of a pot")).response == "Clay."


@pytest.mark.parametrize("limit", ["max_age_s", "visit_s"])
@pytest.mark.parametrize("age", [0, -1, NAN, INF, True, None, "60"], ids=repr)
def test_an_age_that_is_no_length_of_time_is_refused(age, limit):
    with pytest.raises(ValueError, match=limit):
        cache(**{limit: age})


def test_the_age_the_visit_and_the_clock_are_required():
    for left_out in ("max_age_s", "visit_s", "clock"):
        given = {"cacheable": lambda ctx: True, "forbidden_keys": (), "max_age_s": HOUR,
                 "visit_s": HOUR, "clock": lambda: NOW}
        del given[left_out]
        with pytest.raises(TypeError, match=left_out):
            AnswerCache(shelf(), **given)


async def test_a_company_can_take_back_everything_that_was_said_in_its_name():
    mine, tenants = cache(), ("acme", "acme shop", 'acme", "shop', "acm", "acme%", "Acme")
    scopes = [replace(ANA, tenant_id=tenant, contact_id=contact, knowledge_version=version)
              for tenant in tenants for contact in ("ana", "bruno") for version in ("v7", "v8")]
    for gone in tenants:
        for one in scopes:
            assert await mine.store(one, "price of a pot", finished_turn(one.tenant_id)) is True
        await mine.invalidate(gone)
        assert {one.tenant_id for one in scopes if await mine.lookup(one, "price of a pot")} == (
            set(tenants) - {gone})


async def test_a_store_forgets_the_scopes_that_start_with_the_text_and_no_other():
    store = shelf()
    for scope in ("ab", "a", "ba", "b"):
        await store.put(scope, "price of a pot", response="r")
    await store.invalidate("a")
    there = [scope for scope in ("ab", "a", "ba", "b")
             if await store.lookup(scope, "price of a pot")]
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


# ── which messages, and when ───────────────────────────────────────────────────────────────

DEPENDENT = ["sim", "Sim!", "siiim", "não", "NAO, obrigado", "isso mesmo", "pode mandar", "ok", "kkkk", "s",
             "yes please", "No.", "sí", "dale", "\N{THUMBS UP SIGN}", "?", "", "  ", None,
             "esse", "aquele ali", "you", "ele", "la segunda", "quando?", "why?",
             "2", "três", "15h", "R$ 1.500,00", "12/05", "o segundo", "the second one", "amanhã às 10",
             "quanto custa esse?", "how much is that one?", "¿cuánto cuesta esta?",
             "Vocês entregam lá?", "tem outro horário?", "e no sábado?", "And on Saturday?",
             "e a matrícula?", "And the parking lot?", "correct", "All of them"]
ON_ITS_OWN = ["qual é o horário de sábado?", "a loja abre no domingo?", "quanto custa a matrícula?",
              "what time do you open?", "does the shop open on Sunday?", "price of a pot",
              "¿cuánto cuesta la matrícula?", "¿abren el sábado?", "tem estacionamento?",
              "vocês vendem vasos de 30 cm?", "simulado de matemática", "notícias da semana", "wi fi?"]


@pytest.mark.parametrize("message", DEPENDENT, ids=ascii)
async def test_a_message_that_needs_the_one_before_it_is_never_stored_and_never_answered(message, caplog):
    assert depends_on_the_conversation(message) is True
    held = shelf()
    await held.put(ANA.key, question_key(message), response="Booked.")          # by an older release
    mine = cache(held)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(ANA, message) is None
        assert await mine.store(ANA, message, finished_turn("Sent.")) is False
    assert (await held.lookup(ANA.key, question_key(message))).response == "Booked."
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


CLAIMS = ("awaiting_confirmation", "context_dependent", "attached_or_quoted")
UNREAD = [*[({claim: unread}, [claim]) for claim in CLAIMS for unread in (None, 0, "false")],
          *[({"agent_sent": unread}, ["agent_sent"]) for unread in (None, False, 0, "", b"", itertools.count())],
          *[({"state": unread}, ["state"]) for unread in (None, (), "", 7, MappingProxyType({}))],
          *[({"state": {SERVED_AT_KEY: unread}}, ["state"]) for unread in (None, 0, -1, "now", NAN, INF, True)]]
SAID = [*[({claim: True}, []) for claim in CLAIMS],
        *[({"agent_sent": sent}, []) for sent in (["We have a new course!"], [""], {"campaign": 1}, (None,))]]


@pytest.mark.parametrize("facts, told", UNREAD + SAID, ids=repr)
async def test_a_message_that_is_no_first_word_or_that_nobody_spoke_for_is_not_used(facts, told, caplog):
    held = shelf()
    await cache(held).store(ANA, "price of a pot", finished_turn("Clay."))
    mine = cache(held, kind=AnswerCache)
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await mine.lookup(ANA, "price of a pot", **free(**facts)) is None
        assert await mine.store(ANA, "price of a pot", finished_turn("Glass."), **free(**facts)) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", f"answer_cache_fact_unknown fact={fact}") for fact in told] * 2
    assert (await mine.lookup(ANA, "price of a pot", **free())).response == "Clay."


async def test_every_fact_has_to_be_there(caplog):
    mine = cache(kind=AnswerCache)
    assert await mine.store(ANA, "price of a pot", finished_turn("Clay."), **free()) is True
    for left_out in free():
        facts = free()
        del facts[left_out]
        with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
            assert await mine.lookup(ANA, "price of a pot", **facts) is None
            assert await mine.store(ANA, "price of a pot", finished_turn("Glass."), **facts) is False
        assert [r.getMessage() for r in caplog.records] == [f"answer_cache_fact_unknown fact={left_out}"] * 2
        caplog.clear()
    assert await mine.lookup(ANA, "price of a pot") is None
    assert [r.getMessage() for r in caplog.records] == [
        f"answer_cache_fact_unknown fact={fact}" for fact in free()]


async def test_the_message_after_a_hit_is_about_the_reply_the_hit_gave():
    clock = Clock()
    mine, session = cache(kind=AnswerCache, clock=clock, max_age_s=9 * HOUR, visit_s=HOUR), {"turn": 3}
    for asked, reply in (("quanto custa a aula de barro?", "Fifty."), ("tem desconto?", "Five off a pot.")):
        assert await mine.store(ANA, asked, finished_turn(reply), **free()) is True
    assert await mine.lookup(ANA, "tem estacionamento?", **free(state=session)) is None
    assert session == {"turn": 3}                                                    # a miss leaves nothing
    assert (await mine.lookup(ANA, "quanto custa a aula de barro?", **free(state=session))).response == "Fifty."
    assert session == {"turn": 3, SERVED_AT_KEY: NOW}
    # The host saved the state, no turn ran, and it takes the next message for the first of a visit.
    for later in (0, 1, HOUR - 1):
        clock.now = NOW + later
        assert await mine.lookup(ANA, "tem desconto?", **free(state=session)) is None
        assert await mine.store(ANA, "tem desconto?", finished_turn("Ten off a class."),
                                **free(state=session)) is False
    clock.now = NOW + HOUR
    assert (await mine.lookup(ANA, "tem desconto?", **free(state=session))).response == "Five off a pot."
    assert session[SERVED_AT_KEY] == NOW + HOUR
    ahead = {SERVED_AT_KEY: clock.now + 5}                                       # by another clock than ours
    assert await mine.lookup(ANA, "tem desconto?", **free(state=ahead)) is None


async def test_how_much_is_it_is_not_answered_with_the_price_of_the_last_subject():
    mine = cache(kind=AnswerCache)
    first = {name: value for name, value in free().items() if name != "context_dependent"}
    for asked in ("quanto custa?", "quanto custa a consulta?", "qual o valor da matrícula?", "tem desconto?"):
        assert await mine.store(ANA, asked, finished_turn("Fifty."), **first) is False
        assert await mine.lookup(ANA, asked, **first) is None


class Shop:
    """A host that is wired with the block of the guide, whatever the block says, and nothing else."""

    def __init__(self):
        guide = (Path(__file__).parents[2] / "docs" / "HOST_INTEGRATION.md").read_text(encoding="utf-8")
        block = re.search(r"^```python\n(cache = AnswerCache\(.*?)^```$", guide, re.MULTILINE | re.DOTALL).group(1)
        once, turn = block.split("# When the turn begins", 1)
        self.ran, self.saved, self.sent = [], {}, []
        self.names = {
            "AnswerCache": AnswerCache, "AnswerScope": AnswerScope, "InMemoryAnswerStore": InMemoryAnswerStore,
            "new_visit": new_visit, "append_exchange": append_exchange, "VISIT_AT_KEY": VISIT_AT_KEY,
            "VISIT": 4 * HOUR, "time": SimpleNamespace(time=lambda: self.now), "my_policy": lambda ctx: True,
            "tenant": "acme", "persona": "shop", "role": "guest", "contact": "ana", "channel": "chat",
            "language": "en", "local_date": "2030-03-17", "shop": SimpleNamespace(is_open=True),
            **{part: SimpleNamespace(revision="1") for part in ("knowledge", "permissions", "contact_card")},
            "proposal_is_held": False, "message": SimpleNamespace(has_media=False, is_reply=False),
            "answers_in_text": True, "session": self, "save": self.save}
        exec(once, self.names)
        exec("async def turn(text, now, state, sent_since_yesterday):\n" + textwrap.indent("#" + turn, "    "),
             self.names)

    def save(self, state):
        self.saved = state

    async def run(self, text, *_):
        self.ran.append(text)
        ctx = finished_turn("Fifty.")
        ctx.user_input = text
        self.saved, _ = append_exchange(self.saved, text, "Fifty.", at=self.now)
        self.saved[VISIT_AT_KEY] = self.now
        return ctx

    async def says(self, text, *, at):
        """The contact writes, and the reply goes out: it is in what was sent, like everything else."""
        self.now = NOW + at
        reply = await self.names["turn"](text, self.now, self.saved, list(self.sent))
        self.sends("Fifty.", is_answer=True)
        return reply

    def sends(self, text, *, is_answer=False):
        self.sent.append(SimpleNamespace(text=text, is_answer=is_answer))


async def test_the_block_of_the_guide_serves_the_second_visit():
    shop = Shop()
    assert await shop.says("How much is a pot?", at=0) is None
    assert await shop.says("How much is a pot?", at=60) is None                         # the same visit
    assert shop.ran == ["How much is a pot?"] * 2
    assert await shop.says("How much is a pot?", at=5 * HOUR) == "Fifty."
    assert await shop.says("How much is a pot?", at=10 * HOUR) == "Fifty."               # a hit is no send
    assert len(shop.ran) == 2 and shop.saved["turn_number"] == 4


async def test_the_block_of_the_guide_does_not_answer_after_a_campaign():
    shop = Shop()
    await shop.says("Is there a discount?", at=0)
    shop.sends("We have a new course!")
    assert await shop.says("Is there a discount?", at=5 * HOUR) is None
    assert shop.ran == ["Is there a discount?"] * 2


# ── which turns leave an answer ────────────────────────────────────────────────────────────

def verdict_with(**values):
    ctx = finished_turn()
    for name, value in values.items():
        object.__setattr__(ctx.superego_result, name, value)
    return ctx


def turn_with(*path, value):
    """A finished turn with one value changed, whatever its type says."""
    ctx = finished_turn(executions=())
    ctx.consult_result = finished_turn().ego_result
    held = ctx
    for name in path[:-1]:
        held = getattr(held, name)
    object.__setattr__(held, path[-1], value)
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
    verdict_with(response=None),
    *[turn_with("needs_handoff", value=unread) for unread in (True, None)],
    *[turn_with("superego_result", "approved", value=unread) for unread in (False, None)],
    *[turn_with(who, "interrupted", value=unread) for who in ("ego_result", "consult_result")
      for unread in (True, None)]],
    ids=["wrote", "wrote on an earlier attempt", "holds a proposal", "blocked", "empty", "blank",
         "no verdict", "no metadata", "stopped", "forbidden key", "unread verdict",
         "no text", "handed to a person", "handed or not", "not approved", "approved or not", "cut short",
         "cut short or not", "a second agent cut short", "a second agent cut short or not"])
async def test_a_turn_that_did_something_leaves_no_answer(ctx):
    assert safe_to_store(ctx, forbidden_keys=("sent",)) is False
    mine = cache()
    assert await mine.store(ANA, "Do you sell pots?", ctx) is False
    assert await mine.lookup(ANA, "Do you sell pots?") is None


@pytest.mark.parametrize("ctx", [
    finished_turn(), finished_turn(stop_reason=None), finished_turn(stop_reason=""),
    finished_turn(metadata={"sent": None, "other": 1}), without("ego_result"),
    turn_with("needs_handoff", value=False)],
    ids=["completed", "no reason", "empty reason", "falsy key", "no executor", "a second agent"])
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
        assert await cache(cacheable_tools=listed).store(ANA, "price of a pot", ctx) is stored
        assert await cache().store(ANA, "price of a pot", ctx) is (stored and not calls)


@pytest.mark.parametrize("carrier", ["turn_executions", "ego_result", "consult_result"])
def test_calls_that_cannot_be_read_allow_nothing(carrier):
    ctx = finished_turn()
    object.__setattr__(ctx, carrier, 7)
    assert safe_to_store(ctx, forbidden_keys=(), cacheable_tools=("price_list",)) is False
    if carrier != "turn_executions":          # and when what the rest of the rule reads of it is there
        object.__setattr__(ctx, carrier, type("Ego", (), {"pending_confirmation": [], "interrupted": False})())
    assert safe_to_store(ctx, forbidden_keys=(), cacheable_tools=("price_list",)) is False


# Invented, every one. The documents have the check digits of a document, unless it is said that not.
PERSONAL = {
    "document": ["529.982.247-25", "52998224725", "529 982 247 25", "529.982.247/25", "529.982.247-26",
                 "529 982 247 26", "10/12 529 982 247 25", "529 982 247 25 10 30", "5 2 9 9 8 2 2 4 7 2 5",
                 "11 222 333 0001 81", "11.222.333/0001-81", "11/222/333/0001/81", "219-09-9999",
                 "12.345.678-9", "RG 1234567", "passaporte AB 123456", "passport no. X123456",
                 "DNI 1234567", "conta 12345-6", "account 443322", "senha: girassol", "código 4821",
                 "12/05/1990", "nascida em 12/05", "pedido 4432", "cartão final 1111", "BRA2E19",
                 "born on 12/05/1990", "placa ABC1D23", "4111 1111 1111 1111",
                 "123e4567-e89b-42d3-a456-426614174000"],
    "phone": ["(11) 97000-1111", "97000-1111", "11970001111", "11 970001111", "11 97000 1111",
              "9 7000 1111", "11.97000.1111", "+55 11 9 7000 - 1111", "11 – 97000 – 1111", "11/97000/1111",
              "11_97000_1111", "1 1 9 7 0 0 0 1 1 1 1", "+1 (555) 010 0199", "555 010 0199",
              "+34 600 00 11 22", "9700 0111", "10/12/2030 11 97000 1111", "555-0199", "tel. 555 01",
              "ramal 21", "nove sete zero zero zero um um um um"],
    "address": ["Rua das Flores, 120", "rua das flores 120", "R. das Flores, 120", "Av. Brasil 1500",
                "Avenida Sol, nº 8", "RUA DAS FLORES, 120", "Travessa do Sol, 4", "Praça da Paz, 10",
                "Rua Sete de Setembro", "na Rua do Sol", "Rodovia do Sol, km 12", "km 12",
                "Quadra 3, casa 12", "bloco 2", "apto 42", "casa 12", "Edifício Lua, 501",
                "Jardim das Rosas 45", "R Azul 12", "nº 120", "3º andar", "PO Box 55",
                "meu endereço é Flores 120", "01310-100", "12 Garden Street", "12B Old Garden Road",
                "221 Baker St", "Garden Street 12", "5 Oak Avenue", "apt 4", "calle Mayor 5",
                "Calle del Sol", "carrera 7 # 12", "Avda. Mayor, 5"],
    "machine": ["192.0.2.7", "token: abcd1234", "sk-abcdefghij0123456789"],
    "e-mail": ["ana@example.com", "ana @ example.com", "@ana.pots", "ana arroba example ponto com"],
}
NOBODYS = ["The shop sells clay pots.", "R$ 1.500,00 em 12 vezes", "R$ 1.500.000,00", "sala 204, 3 alunos",
           "10/12/2030 - 15/12/2030", "10/12/2030, 15/12/2030", "1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11",
           "vasos de 10, 20, 30 e 40 cm", "$10 $20 $30 $45", "tem vaga na rua?", "o vaso avulso", "a casa",
           "", None, "a loja da Ana"]


@pytest.mark.parametrize("value", [value for kind in PERSONAL.values() for value in kind])
async def test_personal_data_is_not_stored_in_the_reply_nor_in_the_question(value):
    assert has_personal_data(value) is has_personal_data(f"(anote: {value}, viu?)") is True
    held = shelf()
    assert await cache(held).store(ANA, "price of a pot", finished_turn(f"It is {value}.")) is False
    question = f"qual a matrícula de {value}"
    assert await cache(held).store(ANA, question, finished_turn()) is False
    typed = finished_turn()
    typed.user_input = question
    assert await cache(held).store(ANA, "price of a pot", typed) is False
    assert await held.lookup(ANA.key, "price of a pot") is None
    await held.put(ANA.key, question_key(question), response="r")          # by an older release
    assert await cache(held).lookup(ANA, question) is None


@pytest.mark.parametrize("value", NOBODYS, ids=repr)
async def test_a_number_that_is_nobodys_is_no_personal_data(value):
    assert has_personal_data(value) is False
    assert await cache().store(ANA, "price of a pot", finished_turn(value or "Clay.")) is True


# How the documents call what the detector finds. A type that is not here is one they do not tell of.
FORMATS = {"EMAIL": "e-mail address", "IP_ADDRESS": "IP address", "CREDIT_CARD": "card", "CREDENTIAL": "password",
           "NATIONAL_ID": "document", "COMPANY_ID": "document", "PHONE": "telephone", "ADDRESS": "postal code",
           "BANK_ACCOUNT": "account"}


@pytest.mark.parametrize("name, begins, ends", [
    ("docs/HOST_INTEGRATION.md", "**What is never stored.**", "**A store of your own**"),
    ("CHANGELOG.md", "  - `answer_cache`:", "  - `consult`:")], ids=["the guide", "the changelog"])
def test_the_documents_tell_which_formats_are_not_stored_and_that_the_rest_may_be(name, begins, ends):
    told = (Path(__file__).parents[2] / name).read_text(encoding="utf-8").split(begins, 1)[1].split(ends, 1)[0]
    told = " ".join(told.split())
    for kind in {pattern.pii_type for pattern in (*INTERNATIONAL_PATTERNS, *BRAZIL_PATTERNS, *US_PATTERNS)}:
        assert FORMATS[kind] in told, kind
    for shape in ("FORMATS", '"@"', "eight digits or more", "birth", "plate", "may be stored"):
        assert shape in told, shape


async def test_what_has_no_format_is_stored_for_the_person_who_asked_and_nobody_else():
    for reply in ("Your knee needs rest.", "Bruno owes $45.", "Yes, Carla is your sister."):
        mine = cache()
        assert await mine.store(ANA, "What did the notes say?", finished_turn(reply)) is True
        assert (await mine.lookup(ANA, "What did the notes say?")).response == reply
        assert await mine.lookup(replace(ANA, contact_id="bruno"), "What did the notes say?") is None


@pytest.mark.parametrize("risk, stored", [("NONE", True), ("LOW", False), ("MEDIUM", False), ("HIGH", False),
                                          ("CRITICAL", False), ("", False), (None, False)], ids=repr)
async def test_a_question_the_ner_found_personal_data_in_leaves_no_answer(risk, stored):
    ctx = finished_turn()
    ctx.intent = await intent_of(ctx)
    object.__setattr__(ctx.intent, "pii_risk", risk)
    assert await cache().store(ANA, "price of a pot", ctx) is stored


MOMENTS = {
    "pt": ["a loja abre HOJE?", "abre hj?", "o que tem amanha", "Amanhã abrimos cedo.", "Ontem fechou.",
           "Tem vaga agora.", "qual é a próxima aula?", "ama\u0301nha", "hoooje", "Abrimos em 40 minutos",
           "Abrimos em quarenta minutos", "Faltam 40 min.", "daqui a pouco", "Voltamos daqui a 2 dias",
           "em meia hora", "em uma hora", "Já abrimos", "Ainda não abriu", "Abre logo", "em breve",
           "num instante", "neste momento", "no momento não", "por enquanto não", "por ora, não",
           "mais tarde", "Fechamos mais cedo", "até as 18h", "até às seis", "até 18", "às 9", "as 9",
           "à uma", "ao meio-dia", "à meia-noite", "a partir das 8", "depois das 10", "antes das 10",
           "das 9h às 18h", "de 9 a 18", "nove da manhã", "9h30", "9:30", "9 h", "18.30h", "às 18.30",
           "Acabou de fechar", "Acabamos de vender", "esta semana", "nesta tarde", "essa noite",
           "neste sábado", "semana que vem", "semana passada", "no sábado que vem", "em 3 dias",
           "em quinze dias", "dentro de vinte e uma semanas", "em alguns dias", "há 2 semanas",
           "dois dias atrás", "Estamos abertos", "a loja está fechada", "estão abertos?",
           "Estamos quase fechando", "tá aberto?", "Restam 3 vagas", "Voltamos na segunda", "o preço atual",
           "atualmente não", "daqui a 40 metros", "recém chegou", "sala livre em ½ hora", "daqui 5 dias",
           "Falta pouco", "há pouco", "Esgotou", "Está esgotado", "Estamos sem estoque", "Resta 1 vaga",
           "Últimas vagas!", "Está chovendo", "O professor está em aula", "Estamos de férias", "Aberto!",
           "Fechou.", "A promoção termina domingo", "válido até sexta", "até sábado", "a partir de segunda",
           "Fechamos às dezoito", "até as vinte e duas", "São três e meia", "lá pelas 8", "umas 8",
           "entre 8 e 9", "Chego em cinco", "Fechamos em 15'", "tem horário disponível"],
    "en": ["is the shop open today?", "Tomorrow, we do.", "We are open now", "the next class",
           "in 40 minutes", "We open in forty minutes", "in an hour", "in half an hour", "in a moment",
           "in a few minutes", "in a while", "soon", "Shortly.", "We still have it", "It is already gone",
           "Not yet", "later", "right away", "until 6", "till six", "until six", "by 6", "at 9", "at nine",
           "at 9:30", "9am", "9 a.m.", "at 9 o'clock", "from 9 to 6", "nine to five", "9-18", "9 – 18",
           "after five", "before 10", "half past nine", "quarter to nine", "at noon", "at midnight",
           "nine in the morning", "this week", "this afternoon", "this Saturday", "last night",
           "two days ago", "in 3 days", "within forty days", "in a couple of days", "within two weeks",
           "We just closed", "It's just gone", "just arrived", "We are open", "We're closed",
           "is the shop open?", "are you open", "It is closing", "currently", "at the moment", "for now",
           "for the time being", "so far", "as of Monday", "any time", "no longer", "any more",
           "2 remaining", "We reopen on Monday", "We'll be back", "tonight", "by Monday", "until Friday",
           "Back in 5", "in ten", "in no time", "at present", "these days", "at this time", "Sold out",
           "We are out of stock", "We are fully booked", "Only 2 left", "Last 2 places", "It's raining",
           "He is out", "She is on vacation", "We're about to close", "It ended", "The sale ends Sunday",
           "It's ten", "6ish", "between 9 and 10", "Open."],
    "es": ["¿la tienda abre mañana?", "Hoy no abrimos.", "Abrimos en 40 minutos", "en un rato", "al rato",
           "Ahorita", "ya abrimos", "Todavía no", "Aún no", "pronto", "enseguida", "luego", "más tarde",
           "en una hora", "dentro de media hora", "dentro de dos días", "en cuarenta días", "hace un mes",
           "a las 9", "a las nueve", "a la una", "hasta las 6", "hasta las seis", "desde las 8",
           "de 9 a 18", "nueve de la mañana", "al mediodía", "esta semana", "este sábado",
           "la semana que viene", "el mes pasado", "anoche", "Acaba de cerrar", "Estamos abiertos",
           "está cerrado", "por ahora", "actualmente", "de aquí a dos meses", "Quedan 3 lugares",
           "Volvemos el lunes", "recién llegó", "hace poco", "Falta poco", "Queda 1 lugar", "Está agotado",
           "Está lloviendo", "hasta el lunes", "a las dieciocho", "a las 8 y media", "a eso de las 8",
           "en seguida", "en estos días", "La promo termina el domingo", "Cerrado."],
    "greetings with an hour or a day": [
        "Bom dia", "bom diaaa!", "Bomdia", "Boa tarde", "boa   tarde.", "Boa noite", "Bons dias", "Boa madrugada",
        "Tenha uma ótima tarde", "Bom fim de semana!", "Boa sexta", "Feliz Natal", "Feliz ano novo", "Good morning",
        "GOOD MORNING!", "Good afternoon", "good evening", "Goodnight", "Have a nice day", "Have a great weekend",
        "Happy Friday", "Happy New Year", "Buenos días", "Buen día", "Buenas tardes", "Buenas noches",
        "Buen fin de semana", "Feliz Navidad"],
}
# Said alone they ask nothing, and the reply to one is the greeting of that moment.
GREETINGS = [
    "Oi", "oi!", "Oiii", "Oi :)", "oie", "Olá", "ola", "Olá!!", "Bom dia", "Boa tarde!", "BOA NOITE", "bom diaaa",
    "Oi, bom dia!", "E aí", "e aí?", "eai", "Opa", "Alô?", "Tudo bem?", "Oi, tudo bem?", "tudo bom", "Olá, tudo bem com você?",
    "Oi, como vai?", "Oi, Ana!", "Olá, professora", "Bom dia, Ana", "Obrigado", "muito obrigada!", "Obrigada, Ana", "valeu!",
    "Tchau", "Hello", "hellooo", "Hi", "hi there!", "Hi, Ana", "Hey", "hey hey", "Good morning", "Good afternoon!",
    "good evening", "How are you?", "Hi, how are you doing?", "What's up?", "Hello again", "Thanks", "Thank you so much!",
    "thanks a lot, Ana", "Bye", "Hola", "¡Hola!", "Hola, ¿qué tal?", "¿Cómo estás?", "Buenos días", "Buenas tardes",
    "buenas", "Buenas noches", "Gracias", "Muchas gracias, Ana", "Adiós", "\N{WAVING HAND SIGN}", "Oi \N{WAVING HAND SIGN}"]


@pytest.mark.parametrize("text", [text for language in MOMENTS.values() for text in language], ids=ascii)
async def test_what_is_true_for_a_while_is_not_said_again(text):
    assert speaks_of_a_moment(text) is speaks_of_a_moment(f"Oi, Ana! {text}, viu?") is True
    held = shelf()
    assert await cache(held).store(ANA, text, finished_turn()) is False
    assert await cache(held).store(ANA, "price of a pot", finished_turn(text)) is False
    await held.put(ANA.key, question_key(text), response="r")          # by an older release
    assert await cache(held).lookup(ANA, text) is None


@pytest.mark.parametrize("text", [
    "a loja abre de manhã?", "Abrimos no sábado.", "Sim.",
    "do you know?", "", None, "O vaso de barro custa R$ 45,00.", "Parcelamos em 12 vezes sem juros.",
    "A sala tem 40 lugares.", "As aulas são em grupo, à tarde.", "Desconto acima de R$ 1.500.",
    "São duas aulas por semana.", "Não entregamos fora da cidade.", "Aceitamos cartão, pix e dinheiro.",
    "O curso vai até 10/12/2030.", "Desconto até 150 reais.", "The clay pot costs $45.",
    "Yes, we deliver to the whole city.", "It is 30 cm tall and 1.5 kg.",
    "Classes are in groups, on Saturdays.", "Yes, there is parking.", "Children under 6 enter free.",
    "The course has two lessons a week.", "It's a gift for one or two people.",
    "La maceta cuesta 45 pesos.", "Las clases son en grupo, por la tarde.",
    "Los precios son iguales para todos.", "Se puede pagar con tarjeta.", "Oi, Ana! O vaso custa R$ 45,00.",
    "Hello, Ana! The pot costs $45.", "¡Hola, Ana! La maceta cuesta 45 pesos.", "Boa ideia!", "Good question.",
    "Evening classes cost $45.", "Morning and evening classes cost the same."], ids=ascii)
async def test_what_is_true_of_every_day_does_not_speak_of_a_moment(text):
    assert speaks_of_a_moment(text) is False
    assert await cache().store(ANA, "price of a pot", finished_turn(text or "Clay.")) is True


@pytest.mark.parametrize("text", GREETINGS, ids=ascii)
async def test_a_message_that_only_greets_is_never_stored_and_never_answered(text, caplog):
    held = shelf()
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(held).store(ANA, text, finished_turn("Hello, Ana! What can I do for you?")) is False
        assert held._by_scope == {}
        await held.put(ANA.key, question_key(text), response="Bom dia, Ana!")          # by an older release
        assert await cache(held).lookup(ANA, text) is None
    assert caplog.records == []


@pytest.mark.parametrize("text", [
    "Oi, tem estacionamento?", "Olá! Quanto custa a aula de barro?", "Oi Ana, vocês vendem vasos?",
    "Hi, do you sell clay pots?", "Hello, how much is a clay pot?", "Hola, ¿cuánto cuesta la clase de barro?",
    "Obrigado! E quanto custa o vaso de barro?", "Thanks. Do you deliver clay pots?"], ids=ascii)
async def test_a_question_that_begins_with_a_greeting_is_still_a_question(text):
    mine = cache()
    assert await mine.store(ANA, text, finished_turn("Fifty.")) is True
    assert (await mine.lookup(ANA, text)).response == "Fifty."


@pytest.mark.parametrize("reply", [
    "Bom dia, Ana! O vaso custa R$ 45,00.", "\N{WHITE SUN WITH RAYS} Bom dia! O vaso custa R$ 45,00.",
    "Oi, boa tarde! O vaso custa R$ 45,00.", "**Boa noite**, Ana. O vaso custa R$ 45,00.",
    "Good\nevening! The pot costs $45.", "Morning, Ana! The pot costs $45.", "Hi, evening! The pot costs $45.",
    "¡Buenas noches! La maceta cuesta 45 pesos.", "O vaso custa R$ 45,00. Tenha uma boa tarde!"], ids=ascii)
async def test_a_reply_that_greets_by_the_hour_is_never_stored(reply):
    held = shelf()
    assert await cache(held).store(ANA, "quanto custa o vaso?", finished_turn(reply)) is False
    assert held._by_scope == {}


async def test_the_day_and_the_open_door_are_of_the_version():
    mine = cache()
    morning = replace(ANA, knowledge_version="kb7/2030-03-17/open")
    assert await mine.store(morning, "dá para passar aqui na loja?", finished_turn("Dá, sim!")) is True
    assert (await mine.lookup(morning, "dá para passar aqui na loja?")).response == "Dá, sim!"
    for version in ("kb7/2030-03-17/closed", "kb7/2030-03-18/open"):
        assert await mine.lookup(replace(ANA, knowledge_version=version), "dá para passar aqui na loja?") is None


async def test_a_message_too_long_to_come_back_is_not_read():
    mine, longest = cache(), "vaso " * 100
    assert await mine.store(ANA, longest, finished_turn()) is True
    assert await mine.lookup(ANA, longest) is not None
    assert await mine.store(ANA, longest + "s", finished_turn()) is False
    assert await mine.lookup(ANA, longest + "s") is await mine.lookup(ANA, "a." * 100_000) is None


async def test_a_reply_too_long_for_a_chat_is_not_examined_and_not_stored(monkeypatch):
    longest = "The shop sells clay pots. ".ljust(4096, "x")
    assert await cache().store(ANA, "price of a pot", finished_turn(longest)) is True

    class Untouched:
        def __getattr__(self, name):
            raise AssertionError(name)

    for rule in ("_WORD", "_FOR_A_WHILE", "_DETECTOR", "_DATE", "_LONG_NUMBER", "_WHERE_OR_WHO"):
        monkeypatch.setattr(answer_cache, rule, Untouched())
    for reply in (longest + "x", "." * 4097, "." * 16_000, "?!" * 500_000):
        assert speaks_of_a_moment(reply) is has_personal_data(reply) is True
        assert safe_to_store(finished_turn(reply), forbidden_keys=()) is False


def test_the_start_of_a_sentence_is_looked_for_once_in_a_run_of_marks():
    """From each mark on, up to the next one. With the marks inside the run, each of 16,000 dots was the start of
    a run of as many as were left."""
    assert r"\W*" not in answer_cache._FOR_A_WHILE.pattern
    for run in ("!" * 40, "." * 40, "\n" * 40, "\N{PARTY POPPER}" * 40, "?! \N{PARTY POPPER}, " * 9, "- * "):
        for text in (f"{run}Aberto!", f"{run} closed", f"The pot.{run}Open.", f"{run}Loja fechada{run}"):
            assert speaks_of_a_moment(text) is True, text


@pytest.mark.parametrize("answer", [False, None, 1, "yes"], ids=repr)
async def test_only_the_literal_true_of_the_policy_stores(answer):
    assert await cache(cacheable=lambda ctx: answer).store(ANA, "Price of a pot", finished_turn()) is False


async def test_the_policy_cannot_allow_a_turn_that_wrote():
    asked = []
    mine = cache(cacheable=lambda ctx: asked.append(ctx) or True)
    assert await mine.store(ANA, "Price of a pot", finished_turn(executions=[WRITE])) is False
    assert asked == []


# ── the same question ──────────────────────────────────────────────────────────────────────

# Sentences with a hole, and what may fill it. Two fillers of a class are two questions.
KINDS = {
    "sign of a sum": (("qual é o resultado de 6{}2?", "the result of 6 {} 2?", "faz {}5 graus na sala?"),
                      ("+", "-", "*", "/", "x", "X", "×", "÷", "^", "**", "//", ":", "=", "%", "±", "−", "–", "·",
                       "<", ">", "~", "")),
    "decimal": (("o vaso de {} kg cabe na sala?", "is {} m enough for the pot?"),
                ("1.5", "1,5", "15", "1.50", "1,50", "150", "1 5", "1'5", "0.15", ".15", "1.5.0", "01.5", "1·5",
                 "1-5", "1/5", "1:5", "1_5", "1. 5", "1 ,5")),
    "punctuation": (("não{} abre a loja?", "a loja vende vasos{} terra?", "a loja {} vende vasos?"),
                    ("", ",", ";", ":", "!", ".", "?", "...", "…", "/", "-", "–", "(", ")", "'", '"', "“", "&",
                     "*", "_", "#", "+")),
    "accent": (("minha {} faz vasos?", "o preço {} subiu?"),
               ("avó", "avô", "avo", "avò", "ávo", "avo\u0301", "avö", "coco", "cocô", "côco", "pais", "país", "sabia",
                "sábia", "sabiá", "ano", "año", "forma", "fôrma", "e", "é", "ê")),
    "case": (("o curso de {} vale?", "is the {} course good?", "a {} faz vasos?"),
             ("ti", "TI", "Ti", "tI", "us", "US", "Us", "rosa", "Rosa", "ROSA", "ana", "Ana", "ANA", "straße",
              "STRASSE", "strasse")),
    "number": (("tem desconto para {} alunos?", "a room for {} people", "a sala {} tem janela?"),
               ("2", "3", "23", "32", "2 3", "2,3", "2.3", "2-3", "2/3", "2+3", "-2", "dois", "três", "1.500",
                "1500", "1,500", "15,00", "½", "²", "٢")),
    "name": (("a aula da {} é boa?", "quanto cobra o professor {}?", "is {} a good teacher?"),
             ("Ana", "Anna", "Bruno", "Bruna", "Ana Lima", "Ana Luz", "Lima Ana", "Inês", "Zoë",
              "мой", "мои", "が", "か")),
    "negation": (("a aula {} tem prova?", "a loja {} abre no feriado?", "the course does {} have a test"),
                 ("", "não", "nunca", "sem", "nem", "jamais", "no", "not", "never", "without", "sim")),
    "day": (("a loja abre em {}?", "is there a class on {}?"),
            ("10/12", "10/11", "12/10", "10/12/2030", "10-12", "10 12", "1012", "10h", "10h30", "10:30", "10.30",
             "10:30h", "22h", "10 am", "10 pm", "sábado", "domingo", "maio", "junho")),
    "unit": (("o vaso de 30 {} é bom?", "a pot of 30 {} is good?"),
             ("cm", "mm", "m", "m²", "m³", "kg", "g", "%", "$", "€", "reais", "'", '"', "°")),
    "word": (("a loja {} no feriado?", "o preço {} da prova?", "the price {} the test"),
             ("abre", "fecha", "antes", "depois", "sobe", "desce", "before", "after", "with", "without", "up",
              "down", "+", "-1", "\N{GRINNING FACE}", "\N{CRYING FACE}", ":)", ":(")),
    "space inside a word": (("tem {} na sala?", "is there {} in the room?"),
                            ("wifi", "wi fi", "wi-fi", "Wi-Fi", "w i f i", "wi\u200bfi")),
}


@pytest.mark.parametrize("kind", KINDS)
async def test_a_question_that_differs_in_anything_never_gets_the_answer_of_another(kind):
    holes, fillers = KINDS[kind]
    asked = stored = 0
    for hole in holes:
        questions = [hole.format(filler) for filler in fillers]
        for question in questions:
            mine = cache()
            kept = await mine.store(ANA, question, finished_turn("Yes."))
            answered = [other for other in questions if await mine.lookup(ANA, other)]
            assert answered == [question] * kept
            asked, stored = asked + len(questions) - 1, stored + kept
    assert asked == len(holes) * len(fillers) * (len(fillers) - 1)
    assert stored > len(holes) * len(fillers) / 2


async def test_the_first_letter_the_spaces_and_the_marks_at_the_end_say_nothing():
    chosen, mine = random.Random(11), cache()
    questions = ["Tem desconto para 23 alunos?", "a aula da Inês é boa?", "The shop does not sell pots",
                 "o vaso de 1,5 kg é bom?", "quem paga a matrícula?", "¿Cuánto cuesta la matrícula?", "É de barro?"]
    for question in questions:
        await mine.store(ANA, question, finished_turn(question))
    for question in questions * 50:
        at = question.startswith("¿")
        typed = question[:at] + chosen.choice((str.upper, str.lower))(question[at]) + question[at + 1:].rstrip("?")
        spaced = "".join(chosen.choice((" ", "  ", "\n", "\t", "\u00a0")) if c == " " else c for c in typed)
        worn = chosen.choice(("{}", " {} ", "\n{}")).format(
            spaced + chosen.choice(("", "?", " ?", "??", ".", "...", " . ", "?.")))
        hit = await mine.lookup(ANA, worn)
        assert hit is not None and hit.response == question, worn


@pytest.mark.parametrize("text, key", [
    ("Abre?", "abre"), (" a  b\n c ", "a b c"), ("ANA vem", "aNA vem"), ("¿Cuánto es?", "¿cuánto es"),
    ("É boa", "é boa"), ("2 Vasos", "2 Vasos"), ("“Abre”", "“Abre”"), ("a.b?c", "a.b?c"), (".a", ".a"),
    ("abre!?", "abre!"), ("abre ? . ?", "abre"), ("Straße", "straße"),
    ("\u212a é boa", "\u212a é boa"), ("\u0130 é boa", "\u0130 é boa"),      # the kelvin, an i with its dot
    ("?.", ""), ("...", ""), ("", ""), ("  ", ""), (None, ""), ("¿?", "¿")], ids=ascii)
def test_the_key_of_a_question_is_its_text(text, key):
    assert question_key(text) == key and question_key(key) == key


# ── the store ──────────────────────────────────────────────────────────────────────────────

async def test_a_question_asked_again_replaces_the_one_that_was_there():
    store = shelf(max_per_scope=2)
    mine = cache(store)
    for text in ("Do you sell pots?", "quando você abre?", "Quando  você abre"):
        await mine.store(ANA, text, finished_turn(text))
    hit = await mine.lookup(ANA, "quando você abre")
    assert (hit.question, hit.response) == ("quando você abre", "Quando  você abre")
    assert await mine.lookup(ANA, "do you sell pots") is not None                          # two, not three
    assert await store.lookup(ANA.key, "Quando você abre") is None               # a store compares the text


async def test_a_message_with_no_question_in_it_is_not_stored():
    for blank in ("", "  ", None, "?", " . "):
        assert await cache().store(ANA, blank, finished_turn()) is False


async def test_an_answer_keeps_how_it_is_delivered():
    mine = cache()
    voice = {"voice_gender": "f", "text_only": True, "language": "en"}
    await mine.store(ANA, "price of a pot", finished_turn("Clay."), delivery=voice)
    await mine.store(ANA, "Price of a pot", finished_turn("Glass pots."))
    hit = await mine.lookup(ANA, "price of a pot")
    assert (hit.response, hit.voice_gender, hit.text_only, hit.language) == ("Glass pots.", "f", True, "en")
    await mine.store(ANA, "price of a pot", finished_turn("Glass."), delivery={
        "voice_gender": "", "text_only": False, "language": ""})
    hit = await mine.lookup(ANA, "price of a pot")
    assert (hit.voice_gender, hit.text_only, hit.language) == ("", False, "")


@pytest.mark.parametrize("delivery", [
    {"voice_gender": None}, {"voice_gender": 1}, {"text_only": None}, {"text_only": "yes"}, {"text_only": 1},
    {"language": None}, {"language": b"pt"}, {"voice": "f"}, {"response": "Sold."}, {"stored_at": NOW * 2},
    {"voice_gender": "f", "text_only": True, "language": 7}, {3: "f"}, "f", ["voice_gender"], 7, True, ()], ids=repr)
async def test_a_reply_nobody_knows_how_to_deliver_is_not_stored(delivery, caplog):
    held = shelf()
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache(held).store(ANA, "price of a pot", finished_turn(), delivery=delivery) is False
        assert await held.lookup(ANA.key, "price of a pot") is None
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [("WARNING", "answer_cache_delivery_refused")]
    for part in ({}, {"language": "pt"}, {"voice_gender": "f"}, {"text_only": True}):
        assert await cache(held).store(ANA, "price of a pot", finished_turn(), delivery=part) is True


async def test_the_oldest_answer_and_the_oldest_scope_go_first():
    store = shelf(max_per_scope=2, max_scopes=2)

    async def there(scope, *questions):
        return [await store.lookup(scope, question) is not None for question in questions]

    for text in ("one", "two", "three"):
        await store.put("a", text, response="r")
    assert await there("a", "one", "two", "three") == [False, True, True]
    await store.put("a", "two", response="r")                         # written again: `three` is the oldest
    await store.put("a", "four", response="r")
    assert await there("a", "two", "three", "four") == [True, False, True]
    await store.put("b", "one", response="r")
    await store.put("a", "two", response="r")                         # and so is the scope `b`
    await store.put("c", "one", response="r")
    assert await there("a", "two") + await there("b", "one") + await there("c", "one") == [True, False, True]


# ── configuration and failure ──────────────────────────────────────────────────────────────

def test_a_limit_that_is_none_is_refused():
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
        raise OSError("ana asked do you sell pots")

    put = invalidate = lookup


class Shut(dict):
    def __setitem__(self, key, value):
        raise PermissionError("ana")


def broken_clock():
    raise TimeoutError("ana")


def broken_policy(ctx):
    raise KeyError(ctx.user_input)


FAILURES = [({"store": Down()}, "lookup", "OSError"), ({"store": Down()}, "store", "OSError"),
            ({"cacheable": broken_policy}, "policy", "KeyError"),
            ({"clock": broken_clock}, "clock", "TimeoutError"), ({}, "stamp", "PermissionError")]


@pytest.mark.parametrize("changes, step, error", FAILURES, ids=[step for _c, step, _e in FAILURES])
async def test_a_failure_is_a_miss_and_never_the_turn(changes, step, error, caplog):
    async def use(mine):
        if step in ("lookup", "stamp"):
            if step == "stamp":
                await mine.store(ANA, "do you sell pots", finished_turn())
            return await mine.lookup(ANA, "do you sell pots", state=Shut())
        return await mine.store(ANA, "do you sell pots", finished_turn())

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


async def test_an_ordinary_miss_is_quiet(caplog):
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        assert await cache().lookup(ANA, "do you deliver") is None
    assert caplog.records == []


def test_the_cache_takes_no_model():
    for left in ("embed", "threshold"):
        with pytest.raises(TypeError, match=left):
            cache(**{left: 0.95})
