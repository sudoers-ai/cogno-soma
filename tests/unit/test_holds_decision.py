"""``cogno_soma.holds.decision``: what releases a held action, and everything that must not."""

from __future__ import annotations

import dataclasses
import itertools
from types import SimpleNamespace

import pytest

from cogno_anima import metakeys as mk
from cogno_soma.holds import decision as d
from cogno_soma.holds.clock import NO_CLOCK, inside
from tests.unit._holds_kit import FACTS, POST, POST_NOW, RULES, Clock, call, clock_spans, state

LIVE = dict(fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True)


def step(text, *held, rules=RULES, st=None, **facts):
    st = state(*(held or (POST,))) if st is None else st
    kw = {**LIVE, **facts}
    verdict = d.decide_hold(st, text, rules=rules, **kw)
    reason = d.hold_drop_reason(st, text, rules=rules, **kw)
    assert bool(reason) == (verdict == d.HOLD_DROP)
    return reason or verdict


# ── the matrix ────────────────────────────────────────────────────────────────────────────────

YES = {"pt": ["sim", "Sim!", "ok, obrigado", "pode mandar", "sim, por favor", "isso mesmo", "tá", "👍",
              "sim, às 14h", "ok 12/11", "sim, 12/11 às 14:00", "manda a mensagem",
              "envie o aviso para a Sala Azul", "ok, pode enviar para a sala azul"],
       "en": ["yes", "Yes!", "yes, go ahead", "okay"],
       "es": ["sí", "Si.", "Sí, adelante"]}
NO = {"pt": ["não", "nao, obrigado", "ok mas não", "cancela", "jamais", "sim ❌", "👎", "na\u0303o"],
      "en": ["no", "No, thanks", "NO!"],
      "es": ["no, gracias", "No."]}
OTHER_TIME = {"pt": ["às 10", "sim, às 16h", "ok, às 14h30", "sim, às 14 e meia"],
              "en": ["yes, 16:00"], "es": ["sí, 10:30"]}
OTHER_VALUE = {"pt": ["ok 27/11", "sim, dia 16", "27/11"], "en": ["yes, 200"], "es": ["ok, 7"]}
NEITHER = {"pt": ["sim?", "pode ser amanhã", "manda uma mensagem à Sala Azul", "sim, para a Sala Verde",
                  "qual é o preço?", "ok mas mudei de ideia", "sim sim sim sim sim", "pode gerar", "",
                  "manda agora", "sim, agora mesmo pode enviar", "quero 20 caixas", "12/11?"],
           "en": ["yes, but tomorrow", "how much is it?", "no, don't send it", "send it"],
           "es": ["sí, mañana", "¿sí?", "cuánto cuesta"]}
CELLS = [pytest.param(text, expected, id=f"{lang}-{expected}-{i}")
         for table, expected in ((YES, d.HOLD_RELEASE), (NO, d.DROP_NEGATIVE),
                                 (OTHER_TIME, d.DROP_COUNTER_HOUR), (OTHER_VALUE, d.DROP_COUNTER_NUMBER),
                                 (NEITHER, d.HOLD_CARRY))
         for lang, texts in table.items() for i, text in enumerate(texts)]


@pytest.mark.parametrize("text, expected", CELLS)
def test_each_answer_in_each_language(text, expected):
    assert step(text) == expected


@pytest.mark.parametrize("text", ["sim", "yes", "sí"])
def test_a_yes_releases_on_one_combination_of_the_facts(text):
    for values in itertools.product((True, False), repeat=5):
        facts = dict(zip(LIVE, values))
        got = step(text, **facts)
        assert (got == d.HOLD_RELEASE) == (facts == LIVE), facts
        assert got == (d.DROP_STALE if not facts["fresh"] else d.HOLD_RELEASE if facts == LIVE
                       else d.HOLD_CARRY)


@pytest.mark.parametrize("fact", list(LIVE))
@pytest.mark.parametrize("value", [None, 1, 0, "true", "", object()],
                         ids=["none", "one", "zero", "text", "empty", "object"])
def test_a_fact_that_is_not_a_boolean_never_releases(fact, value):
    assert step("sim", **{fact: value}) in (d.HOLD_CARRY, d.DROP_STALE)


def test_every_fact_has_to_be_said():
    with pytest.raises(TypeError):
        d.decide_hold(state(POST), "sim", rules=RULES, fresh=True, proactive=False,
                      asks_persona=False, other_target=False)


def test_a_refusal_holds_when_the_yes_would_not_be_read():
    assert step("não", reproposed=False) == d.DROP_NEGATIVE
    assert step("não", other_target=True) == d.DROP_NEGATIVE
    assert step("não", proactive=True) == d.HOLD_CARRY
    assert step("não", asks_persona=True) == d.HOLD_CARRY


def test_the_order_of_the_rules():
    assert step("às 10", other_target=True) == d.DROP_COUNTER_HOUR
    assert step("ok 27/11", other_target=True) == d.HOLD_CARRY


# ── the state ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("st", [None, {}, 5, state(), {"awaiting_confirmation": False, "held": [POST]},
                                {"awaiting_confirmation": 1, "held": [POST]},
                                {"awaiting_confirmation": True, "held": POST}],
                         ids=["none", "empty", "number", "no-row", "not-waiting", "truthy", "mapping"])
def test_nothing_is_held(st):
    assert step("sim", st=st if st is not None else {}) == d.DROP_NO_HOLD
    assert d.decide_hold(st, "sim", rules=RULES, **LIVE) == d.HOLD_DROP


@pytest.mark.parametrize("st", [None, 5, {}, state(), {"held": [POST]}], ids=repr)
def test_no_hold_is_live(st):
    assert not d.live_hold(st, fresh=True, max_turns=3)
    assert d.live_hold(state(POST), fresh=True, max_turns=3)
    assert not d.live_hold(state(POST), fresh=1, max_turns=3)


@pytest.mark.parametrize("turns, live", [(None, True), (0, True), (3, True), (4, False), (-1, False),
                                         (True, False), ("0", False), (2.0, False)],
                         ids=lambda v: repr(v))
def test_how_many_turns_a_hold_lives(turns, live):
    st = state(POST, held_turns=turns)
    assert d.live_hold(st, fresh=True, max_turns=3) is live
    assert step("sim", st=st) == (d.HOLD_RELEASE if live else d.DROP_STALE)


@pytest.mark.parametrize("row", [call(""), call("  "), {"tool": None, "arguments": {}}, {"tool": 5},
                                 {"tool": "post", "arguments": "x"}, {"tool": "post", "arguments": [1]},
                                 "post", None],
                         ids=["empty", "blank", "no-tool", "number", "text", "list", "string", "none"])
def test_a_row_that_cannot_be_read_is_never_released(row):
    assert step("sim", row) == d.HOLD_CARRY
    assert step("sim", POST, row) == d.HOLD_CARRY
    assert step("não", row) == d.DROP_NEGATIVE


def test_the_executors_own_objects_are_read_like_rows():
    held = SimpleNamespace(tool="post", arguments=POST["arguments"])
    assert step("sim, às 14h", held) == d.HOLD_RELEASE
    assert step("sim, às 15h", held) == d.DROP_COUNTER_HOUR
    assert step("sim", {"tool": "ping"}) == d.HOLD_RELEASE


# ── what is not a yes ─────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["ok？", "sim ؟", "ok ❓", "sim ⁉", "ok, но завтра", "sim 好", "sí, но", "sí 好", "ok ½",
                                  "sim ③", "ok 5", "sim -14", "ok .5", "sim\u200b? "],
                         ids=lambda t: t.encode("unicode_escape").decode())
def test_what_the_lexicons_cannot_read_does_not_release(text):
    assert step(text) in (d.HOLD_CARRY, d.DROP_COUNTER_NUMBER)


def test_a_long_message_is_never_a_yes():
    assert step("sim" + " " * d.MAX_READ_CHARS) == d.HOLD_CARRY
    assert step("sim" + " " * (d.MAX_READ_CHARS - 3)) == d.HOLD_RELEASE


@pytest.mark.parametrize("text", [None, 5, ["sim"], b"sim"], ids=repr)
def test_what_is_not_a_text_says_nothing(text):
    assert step(text) == step(text, POST_NOW) == d.HOLD_CARRY


def boom(*_a, **_k):
    raise RuntimeError("no")


class Broken:
    about = "context"
    delivered_text = third_party = recipient_name = composed_when = schedule_when = boom


@pytest.mark.parametrize("field, value", [("facts", Broken()), ("clock_spans", boom), ("fold", boom)],
                         ids=["facts", "clock_spans", "fold"])
def test_a_rule_of_the_host_that_raises_releases_nothing(field, value):
    rules = dataclasses.replace(RULES, **{field: value})
    assert step("sim", rules=rules) == d.HOLD_CARRY
    assert step("manda agora", rules=rules) == d.HOLD_CARRY
    assert step("sim, manda a mensagem", rules=dataclasses.replace(RULES, tokens=boom)) == d.HOLD_CARRY
    assert step("não", rules=rules) == d.DROP_NEGATIVE


def test_a_tokenizer_that_returns_a_text_restates_nothing():
    letters = dataclasses.replace(RULES, tokens=str.lower)
    assert step("sim, mudei", rules=letters) == d.HOLD_CARRY
    assert step("sim", rules=letters) == d.HOLD_RELEASE


class Unreadable:
    def __str__(self):
        raise RuntimeError("no")


def test_a_held_value_that_cannot_be_read_releases_nothing():
    assert step("ok 5", call("earn", amount=Unreadable())) == d.HOLD_CARRY
    assert not d.says_yes_to("ok 5", [call("earn", amount=Unreadable())], rules=RULES)
    silent = dataclasses.replace(RULES, clock_spans=boom)
    assert step("sim, pode cancelar", call("unbook"), rules=RULES) == d.HOLD_RELEASE
    assert step("sim, pode cancelar", call("unbook"), rules=silent) == d.DROP_NEGATIVE


def test_a_word_the_tokenizer_drops_is_not_restated():
    deaf = dataclasses.replace(RULES, tokens=lambda t: [w for w in RULES.tokens(t) if w != "verde"])
    assert step("sim, manda a mensagem", rules=deaf) == d.HOLD_RELEASE
    assert step("sim, manda a mensagem verde", rules=deaf) == d.HOLD_CARRY


# ── the yes that names what is held ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("tool, verb", [("earn", "registrar"), ("earn", "lançar"), ("erase", "apagar"),
                                        ("unbook", "cancelar"), ("unbook", "desmarcar"), ("bill", "gerar")])
def test_an_action_verb_goes_ahead_with_its_own_kind_only(tool, verb):
    for held in ("post", "earn", "erase", "unbook", "bill", "ping"):
        got = step(f"sim, pode {verb}", call(held))
        refusal = verb in d.NEGATIVE_WORDS
        assert got == (d.HOLD_RELEASE if held == tool else d.DROP_NEGATIVE if refusal else d.HOLD_CARRY)
    assert step(f"pode {verb}", call(tool), call("ping")) != d.HOLD_RELEASE
    assert d.HOLD_RELEASE not in (step(verb, call(tool)), step(f"sim, {verb}", call(tool)))


@pytest.mark.parametrize("text", ["cancela", "não pode cancelar", "pode cancelar ❌", "sim, cancelar",
                                  "pode cancelar às 10", "pode cancelar e nega", "pode cancelar tudo"])
def test_a_refusal_word_over_a_held_cancellation(text):
    assert step(text, call("unbook", day="2031-03-04")) == d.DROP_NEGATIVE


def test_the_object_and_the_imperative_need_one_call():
    assert step("manda a mensagem", POST_NOW) == d.HOLD_RELEASE
    assert step("manda para a Sala Azul", POST_NOW) == d.HOLD_RELEASE
    assert step("manda para a Sala Azul", POST_NOW, call("post", room="Sala Azul")) == d.HOLD_CARRY
    assert step("envie a mensagem", POST_NOW, POST_NOW) == d.HOLD_CARRY
    assert step("envie", POST_NOW, POST_NOW) == d.HOLD_CARRY
    assert step("sim, pode mandar", POST_NOW, POST_NOW) == d.HOLD_RELEASE
    assert step("sim, pode mandar, por favor, obrigado", POST_NOW, POST_NOW) == d.HOLD_RELEASE
    assert step("envie", call("earn", source="feira")) == d.HOLD_CARRY
    assert step("sim, a feira", call("earn", source="feira")) == d.HOLD_RELEASE
    assert step("sim, a mensagem", call("earn", source="feira")) == d.HOLD_CARRY


@pytest.mark.parametrize("text", ["sim, pode esquecer", "pode esperar", "pode deixar", "ok, pode parar",
                                  "sim, mandar a mensagem", "ok, seguir"])
def test_only_a_verb_of_the_closed_set_goes_ahead(text):
    assert step(text, POST_NOW) == d.HOLD_CARRY


def test_a_restated_yes_opens_with_the_yes():
    for text in ("a mensagem, sim", "a mensagem pode mandar", "Sala Azul, ok", "por favor, manda a mensagem"):
        assert step(text, POST_NOW) == d.HOLD_CARRY, text


def test_a_refusal_word_that_is_also_a_held_value_still_refuses():
    held = call("unbook", note="cancela, cancelar, desmarca tudo")
    for text in ("sim, cancela", "ok, desmarca tudo", "sim, cancelar", "ok, pode cancela"):
        assert step(text, held) == d.DROP_NEGATIVE, text
    assert step("sim, pode cancelar tudo", held) == d.HOLD_RELEASE


def test_the_words_of_the_delivered_text_are_not_the_object():
    assert step("sim, chegaram as caixas", POST_NOW) == d.HOLD_CARRY
    assert step("sim, a feira", call("earn", source=["feira"])) == d.HOLD_CARRY
    assert step("sim, a true", call("earn", paid=True)) == d.HOLD_CARRY
    assert step("sim, a none", call("earn", paid=None)) == d.HOLD_CARRY


def test_a_negation_that_is_also_a_held_value_is_a_negation():
    held = call("post", room="Sala Nunca Azul")
    assert step("sim, manda para a Sala Azul", held) == d.HOLD_RELEASE
    assert step("sim, manda para a Sala Azul nunca", held) == d.HOLD_CARRY


def test_how_long_a_restated_yes_may_be():
    twelve = "sim, pode mandar a mensagem para a Sala Azul, por favor, obrigado"
    assert len(twelve.split()) == d.RESTATED_MAX_WORDS
    assert step(twelve, POST_NOW) == d.HOLD_RELEASE
    assert step(twelve + " mesmo", POST_NOW) == d.HOLD_CARRY


@pytest.mark.parametrize("held", [[], None, [call("")], [call(None)]],
                         ids=["empty", "none", "no-tool", "tool-none"])
def test_nothing_is_restated_with_nothing_held(held):
    assert not d.restates_the_hold("sim, manda a mensagem", held, rules=RULES)
    assert not d.restates_the_hold("sim, pode mandar", held, rules=RULES)
    assert not d.restates_the_hold("", [POST], rules=RULES)
    assert not d.restates_the_hold("sim", [POST], rules=RULES)
    assert not d.restates_the_hold("sim, a mensagem?", [POST], rules=RULES)
    assert not d.restates_the_hold("sim, a mensagem nunca", [POST], rules=RULES)
    assert not d.restates_the_hold("sim, a mensagem 15", [POST], rules=RULES)
    assert d.says_yes_to("sim", held or [], rules=RULES)


# ── numbers and times ─────────────────────────────────────────────────────────────────────────

def test_a_value_is_restated_whole_or_not_at_all():
    held = call("earn", amount=150, day="2031-07-09")
    assert step("ok 150", held) == step("ok 150", call("earn", amount=150)) == d.HOLD_RELEASE
    assert step("ok 2031-07-09", held) == d.HOLD_RELEASE
    assert step("ok 09/07", held) == d.HOLD_CARRY            # the same day, written another way
    assert step("ok 150 200", held) == d.DROP_COUNTER_NUMBER
    assert step("-150", held) == d.HOLD_CARRY
    assert step("ok -150", held) == d.HOLD_CARRY


def test_a_number_nobody_can_convert_is_no_value():
    huge = "9" * 5000
    assert 7 in d._digit_groups([huge, "7"])
    assert step(f"ok {huge}", call("earn", amount=5)) == d.DROP_COUNTER_NUMBER
    assert not d.names_another_number("quero 9 caixas", [POST])
    assert not d.names_another_number("ok 9?", [POST])
    assert not d.names_another_number("ok", [POST])
    assert d.names_another_number("ok 5", None) and not d.names_another_time("sim", None, clock_spans=clock_spans)


@pytest.mark.parametrize("text, other", [
    ("às 2", False), ("às 14", False), ("às 14:00", False), ("às 15", True), ("às 14h15", True),
    ("às 2 e meia", True), ("às 2 e quinze", True), ("às 2 45", True), ("às 2 12/11", False),
    ("14h", False), ("sem hora", False), ("ao meio dia", False)])
def test_another_time(text, other):
    held = [call("post", at="2031-03-04 14:00")]
    assert d.names_another_time(text, held, clock_spans=clock_spans) is other


def test_a_spoken_minute_names_the_held_one():
    said = {"e quarenta e cinco": 45, "45": 45, "e meia": 30, "e 30": 30, "e vinte": 20, "e quinze": 15,
            "e 15": 15, "e dez": 10}
    for text, minute in said.items():
        for held_minute in (45, 30, 20, 15, 10, 0):
            held = [call("post", at=f"2031-03-04 14:{held_minute:02}")]
            assert d.names_another_time(f"às 2 {text}", held, clock_spans=clock_spans) is (
                held_minute != minute), (text, held_minute)
    half = [call("post", at="2031-03-04 14:30")]
    assert not d.names_another_time("às 2 E MEIA", half, clock_spans=clock_spans)
    assert d.names_another_time("İ às 14 e meia", [POST], clock_spans=clock_spans)
    # A time that has its minutes takes no other.
    quarter = [call("post", at="2031-03-04 14:15")]
    assert not d.names_another_time("às 14:15 30", quarter, clock_spans=clock_spans)
    # A short hour inside the held text is that hour, and not twelve more.
    assert d.names_another_time("às 14h", [call("post", body="às 2")], clock_spans=clock_spans)


def test_twelve_may_be_midnight():
    def noon(text):
        return [(3, 5, Clock(12, 0, True))] if text.startswith("às") else clock_spans(text)
    midnight = [call("post", at="2031-03-04 00:00")]
    assert not d.names_another_time("às 12", midnight, clock_spans=noon)


def test_a_time_the_reader_misses_is_looked_for_by_its_hour():
    def deaf(_text):
        return []
    assert d.names_another_time("às 10", [POST], clock_spans=deaf)
    assert d.clock_hours("das 9h às 10:30, 14 caixas") == {9, 10}


@pytest.mark.parametrize("text, left", [
    ("sim, às 3 da tarde", "sim,"), ("ok 15h30", "ok"), ("sim às 3 e meia da tarde", "sim"),
    ("Sim", "sim"), ("das 14:00 até 16:00", "")])
def test_the_time_is_blanked_with_its_frame(text, left):
    assert d.without_the_clock(text, clock_spans=clock_spans).strip() == left


def test_every_time_is_blanked_in_its_place():
    left = d.without_the_clock("sim das 14:00 até 16:00 ok", clock_spans=clock_spans)
    assert left.split() == ["sim", "ok"] and len(left) == len("sim das 14:00 até 16:00 ok")
    full = "às 10".ljust(d.MAX_READ_CHARS)
    assert d.without_the_clock(full, clock_spans=clock_spans).strip() == ""


def test_a_text_that_cannot_be_indexed_keeps_its_time():
    long = "às 10 " + "x" * d.MAX_READ_CHARS
    assert d.without_the_clock(long, clock_spans=clock_spans) == long
    assert "10" in d.without_the_clock("İ às 10", clock_spans=clock_spans)
    assert d.names_another_time("İ às 10", [POST], clock_spans=clock_spans)


# ── the readers ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, bare", [
    ("sim", True), ("ok ok ok ok", True), ("ok ok ok ok ok", False), ("obrigado", False), ("", False),
    ("🙏", True), ("por favor 👍", True), ("pode mandar", True), ("mandar", False), ("pode ser", True),
    ("pode gerar", False), ("ok mandar", False), ("sim 2", False), ("nunca", False), ("...", False)])
def test_the_bare_yes(text, bare):
    assert d.is_bare_affirmative(text) is bare


def test_closed_words():
    words = frozenset({"corte", "sim"})
    assert d.only_closed_words("Sim, corte!", words)
    assert not d.only_closed_words("sim, barba", words)
    assert d.only_closed_words("sim, barba", words, also=lambda w: w == "barba")
    assert not d.only_closed_words("sim, barba", words, also=boom)
    assert not d.only_closed_words("sim corte", words, max_words=1)
    assert not d.only_closed_words("sim?", words)
    assert not d.only_closed_words("não", words | {"não"})
    assert d.only_closed_words("👍", words) and not d.only_closed_words("🤔", words)


def test_a_word_somewhere_is_not_a_confirmation():
    assert d.has_affirmative("manda o preço") and d.says_yes_somewhere("manda o preço")
    assert not d.says_yes_somewhere("o preço") and not d.says_yes_somewhere("manda o preço?") and not d.has_affirmative("ok, mas não")
    assert d.has_affirmative("sí") and d.has_affirmative("👌") and not d.has_affirmative("preço")
    assert d.is_decision("não") and d.is_decision("ok") and not d.is_decision("preço")
    assert d.is_negative("🚫") and d.is_negative("no") and not d.is_negative("marca no sábado")
    assert not d.is_negative("no?") and not d.is_negative("no 5")


def test_the_words_of_a_whole_message():
    assert d.whole_message_words(" Corte, e BARBA! ") == "corte e barba"
    assert d.whole_message_words("corte 2") is None and d.whole_message_words("corte?") is None
    assert d.whole_message_words(None) == ""
    assert d.is_whole_message("Yes!", d.WHOLE_YES_PHRASES) and not d.is_whole_message("yes 2", {"yes"})


# ── what a turn leaves ────────────────────────────────────────────────────────────────────────

def test_only_a_refusal_is_a_refusal():
    kw = dict(rules=RULES, fresh=True, proactive=False, asks_persona=False)
    assert d.hold_refused(state(POST), "não", **kw)
    assert not d.hold_refused(state(POST), "às 10", **kw)
    assert not d.hold_refused(state(POST), "sim", **kw)
    assert not d.hold_refused(state(POST), "não", **{**kw, "fresh": False})
    assert not d.hold_refused(state(), "não", **kw)


def test_a_consumed_hold_leaves_nothing_to_run_again():
    before = state(POST, held_turns=1, held_reproposed_turn=4, held_undelivered=True, topic="x")
    after = d.clear_hold(before)
    assert after == {"awaiting_confirmation": False, "held": [], "topic": "x"}
    assert before["held"] == [POST]


def test_the_confirmation_names_the_calls_and_never_the_whole_turn():
    stamp = d.confirm_stamp([POST, call("earn", amount=1), POST, call(""), "post", {"tool": "ping"}])
    assert stamp == {mk.EGO_CONFIRMED: ["earn", "ping", "post"],
                     mk.EGO_CONFIRMED_CALLS: [POST, call("earn", amount=1), POST, {"tool": "ping"}]}
    unread = [{"tool": 5}, SimpleNamespace(tool="post", arguments={}), None]
    assert d.confirm_stamp(unread) == d.confirm_stamp(None) == d.confirm_stamp([])
    assert d.confirm_stamp([]) == {mk.EGO_CONFIRMED: [], mk.EGO_CONFIRMED_CALLS: []}


def test_a_log_line_gets_names_only():
    rows = [POST, call("earn", amount=99), call("free text, really"), call("post"), {"tool": 5}, None]
    assert d.held_tool_names(rows) == "earn,post"
    assert d.held_tool_names(None) == d.held_tool_names([]) == "-"


@pytest.mark.parametrize("bad", [dict(max_turns=-1), dict(max_turns=True), dict(max_turns=None),
                                 dict(max_turns=2.5), dict(tool_kinds={"earn": "money"}),
                                 dict(send_imperatives="manda"), dict(message_nouns="aviso")], ids=repr)
def test_rules_that_make_no_sense_are_refused(bad):
    with pytest.raises(ValueError):
        dataclasses.replace(RULES, **bad)


def test_the_rules_are_built_once():
    assert dataclasses.replace(RULES, tool_kinds={k: k for k in d.KINDS}).kind_of("charge") == d.CHARGE
    with pytest.raises(dataclasses.FrozenInstanceError):
        RULES.max_turns = 99


def test_a_deployment_with_no_words_of_its_own_still_reads_the_bare_yes():
    plain = dataclasses.replace(RULES, tool_kinds={}, send_imperatives=(), message_nouns=(), facts=FACTS)
    assert step("sim", rules=plain) == d.HOLD_RELEASE
    assert step("sim, a mensagem", rules=plain) == d.HOLD_CARRY
    assert step("envie", rules=plain) == d.HOLD_CARRY


# ── the clock ─────────────────────────────────────────────────────────────────────────────────

NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize("at, now, ttl, expected", [
    (100, 100, 10, True), (100, 110, 10, True), (100, 110.5, 10, False), (100, 100.2, 0.5, True), (100, 99, 10, False),
    (100, 100, 0, False), (100, 100, -1, False), (100, 100, NAN, False), (100, 100, INF, False),
    (NAN, 100, 10, False), (100, NAN, 10, False), (INF, INF, 10, False), (True, 1, 10, False),
    ("100", 100, 10, False), (None, 100, 10, False), (10 ** 400, 100, 10, False),
    (100, 10 ** 9, NO_CLOCK, True), (NAN, 100, NO_CLOCK, False)], ids=repr)
def test_the_clock(at, now, ttl, expected):
    assert inside(at, now=now, ttl_s=ttl) is expected


def test_no_clock_has_a_name():
    assert repr(NO_CLOCK) == "NO_CLOCK"
