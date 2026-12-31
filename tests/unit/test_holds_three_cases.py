"""The voice asks to confirm what nothing holds, and the application says WHICH of three things is true.

One fixed sentence answered all of them, and it was false in two: the proposal the contact answers was shown and
is too old, and the contact answered a question of the assistant's own. Every name and sentence is invented.
"""

from __future__ import annotations

import itertools
import random
from types import SimpleNamespace as NS

import pytest

from cogno_soma.holds import decision as d
from cogno_soma.holds import nothing_held as n
from tests.unit._holds_kit import POST, RULES, state

ALWAYS = n.NothingHeldTexts({"pt": "Nada preparado para confirmar.", "en": "Nothing is prepared.",
                             "es": "No hay nada preparado."}, "pt")
EXPIRED = {"pt": "Aquela proposta venceu e nada saiu. Quer que eu monte outra?",
           "en": "That proposal is too old and nothing went out. Do you want me to put it together again?",
           "es": "Esa propuesta venció y no salió nada. ¿Quieres que la prepare de nuevo?"}
PHANTOM = {"pt": "Confirme se posso enviar o aviso à Sala Azul.", "en": "Shall I send the note to the Sala Azul?",
           "es": "¿Puedo enviar el aviso a la Sala Azul?"}
WHOM = {"pt": "Para quem é o recado?", "en": "Who is it for?", "es": "¿Para quién es?"}
LANGS = tuple(EXPIRED)


def expired_texts():
    return n.ExpiredTexts(EXPIRED, "pt")


def turn(reply, said="", **more):
    base = dict(user_input=said, metadata={}, ego_result=None, turn_executions=[], stop_reason="completed",
                superego_result=NS(response=reply, blocked=False))
    return NS(**{**base, **more})


# ── a refusal is not an answer ────────────────────────────────────────────────────────────────

REFUSALS = ("não", "agora não", "na\u0303o", "nunca", "👎", "👎🏽", "❌", "🚫", "no", "No, thanks!", "no gracias",
            "no, déjalo", "ahora no", "not now", "don't send it", "deixa", "Deixa pra lá.", "ah, esquece",
            "obrigado, era só isso", "nada", "n", "nãoo", "nem precisa", "nope", "never mind", "olvídalo", "parem")
ANSWERS = ("no grupo dos pais", "é no sábado", "Sala Azul", "sim", "turma da manhã", "deixa eu ver, a das 9h",
           "deixa como mensagem: chego às 10h", "nada de recado, marca a consulta", "pode deixar para as 15h",
           "esquece a de ontem, é a de hoje", "nenhum deles serve, procura outro", "cancele a das 9h", "pare às 10")


@pytest.mark.parametrize("lang", ["pt-BR", "en", "es-MX", ""])
def test_a_refusal_in_any_form_is_one_in_every_conversation(lang):
    for said in REFUSALS:
        assert n.refuses(said, lang=lang), said


def test_an_answer_that_has_a_word_of_a_refusal_in_it_is_an_answer():
    for said in (*ANSWERS, "", None, "👍", "?"):
        assert not n.refuses(said, lang="pt"), said


def test_the_no_of_the_other_two_languages_is_read_and_the_portuguese_preposition_is_not():
    for said in ("no thank you", "no quiero", "no lo envíes", "no grupo dos pais"):
        assert n.refuses(said, lang="en") and n.refuses(said, lang="es-MX") and not n.refuses(said, lang="pt-BR")
    assert not n.refuses("nota para o nono andar", lang="es"), "a piece of a word"


# ── which of the three ────────────────────────────────────────────────────────────────────────

FACTS = dict(expired=False, previous_reply="", agent_opened=False, lang="pt")


def case(said, **facts):
    return n.nothing_held_case(said, **{**FACTS, **facts})


@pytest.mark.parametrize("lang", LANGS)
def test_the_three_cases(lang):
    assert case("sim", expired=True, lang=lang) == n.CASE_EXPIRED
    assert case("sim", expired=True, previous_reply=WHOM[lang], lang=lang) == n.CASE_EXPIRED
    assert case("Sala Azul", previous_reply=WHOM[lang], lang=lang) == n.CASE_ANSWER
    assert case("Sala Azul", previous_reply=f"{WHOM[lang]} 😊", lang=lang) == n.CASE_ANSWER
    for nothing in ("", "Pronto.", "É hoje? Não, amanhã.", None, 5):
        assert case("Sala Azul", previous_reply=nothing, lang=lang) == ""
    for said in ("", "  ", None, 5):
        assert case(said, previous_reply=WHOM[lang], lang=lang) == ""
    assert n.NOTHING_HELD_CASES == (n.CASE_EXPIRED, n.CASE_ANSWER)


def test_an_answer_that_only_looks_like_a_refusal_is_the_answer():
    for said in ANSWERS:
        assert case(said, previous_reply=WHOM["pt"]) == n.CASE_ANSWER, said


def test_a_refusal_is_neither_and_nobody_answers_a_turn_the_agent_opened():
    for said in REFUSALS:
        assert case(said, expired=True, previous_reply=WHOM["pt"]) == "", said
    for opened in (True, None, 1):
        assert case("sim", expired=True, previous_reply=WHOM["pt"], agent_opened=opened) == ""
    for value in (None, 1, "stale"):
        assert case("sim", expired=value) == "", "only the literal says that it expired"


# ── the net: what is said changes, and never whether the reply is replaced ────────────────────

def _before(ctx, *, lang, exempt):
    """The decision as it was with one sentence: did it replace, and with what."""
    sr, meta = ctx.superego_result, ctx.metadata
    if (sr.blocked or ctx.ego_result is not None or ctx.turn_executions or meta.get(n.AWAITING_CONFIRMATION_KEY)
            or meta.get(n.HOLD_CARRIED_KEY) or meta.get("grounding_rewrite") or exempt
            or not n.asks_to_confirm(sr.response)):
        return False, sr.response
    return True, ALWAYS.text(lang)


REPLIES = (*PHANTOM.values(), "Quer que eu envie agora?", "Confirma o envio, por favor.", "Pronto, já avisei.",
           "Posso ajudar em mais alguma coisa?", "A aula é às 19h.", "", *EXPIRED.values())
SAID = ("sim", "confirmar", "não", "👍", "turma da manhã", "é para o grupo dos pais, às 10h", "", "  ", "yes", "sí")
READ = ("", *WHOM.values(), "Posso ajudar em mais alguma coisa? 😊", "Pronto, avisei.", "É hoje? Não, amanhã.")


@pytest.mark.parametrize("lang", LANGS)
def test_every_other_turn_is_decided_as_before_and_no_phantom_question_ever_stands(lang):
    rng, seen = random.Random(7), {"same": 0, n.CASE_EXPIRED: 0, n.CASE_ANSWER: 0}
    for reply, said, before, expired, _again in itertools.product(REPLIES, SAID, READ, (True, False), range(2)):
        meta = {k: True for k in (n.AWAITING_CONFIRMATION_KEY, n.HOLD_CARRIED_KEY, "grounding_rewrite")
                if rng.random() < .1}
        opened, exempt, redone = rng.random() < .1, rng.random() < .1, rng.random() < .2
        ctx = turn(reply, said, metadata=meta, ego_result=NS() if rng.random() < .1 else None,
                   superego_result=NS(response=reply, blocked=rng.random() < .05))
        replaced, text = _before(ctx, lang=lang, exempt=exempt)
        assert n.apply_nothing_held_net(ctx, texts=ALWAYS, lang=lang, exempt=exempt, expired_texts=expired_texts(),
                                        expired=expired, previous_reply=before, agent_opened=opened,
                                        redone=redone) is replaced
        got, stamp = ctx.superego_result.response, n.nothing_held_trace_section(meta.get(n.NOTHING_HELD_TRACE_KEY))
        which = stamp.get("case", "")
        assert bool(stamp) is replaced and not (replaced and n.asks_to_confirm(got))
        assert got == (EXPIRED[lang] if which == n.CASE_EXPIRED else text)
        assert (which == "") or not opened
        assert n.wants_another_step(ctx) is (which == n.CASE_ANSWER and not redone)
        assert not n.wants_another_step(ctx), "it is asked once"
        seen[which or "same"] += 1
    assert min(seen.values()) > 100, seen


@pytest.mark.parametrize("lang", LANGS)
def test_with_none_of_the_facts_the_net_is_the_one_before(lang):
    for said in SAID:
        ctx = turn(PHANTOM[lang], said)
        assert n.apply_nothing_held_net(ctx, texts=ALWAYS, lang=lang, exempt=False)
        assert ctx.superego_result.response == ALWAYS.text(lang)
        assert ctx.metadata == {n.NOTHING_HELD_TRACE_KEY: {"rule": n.RULE, "replaced": True}}
        # A proposal that expired, and no sentence of yours that says so.
        ctx = turn(PHANTOM[lang], said)
        assert n.apply_nothing_held_net(ctx, texts=ALWAYS, lang=lang, exempt=False, expired=True)
        assert ctx.superego_result.response == ALWAYS.text(lang) and n.EXPIRED_SAID_KEY not in ctx.metadata


def test_a_reply_that_was_only_cut_is_read_and_never_asks_for_another_step():
    def net(only_cut, **facts):
        ctx = turn(PHANTOM["pt"], "Sala Azul", metadata={"grounding_rewrite": {"rule": "x"}})
        return n.apply_nothing_held_net(ctx, texts=ALWAYS, lang="pt", exempt=False, only_cut=only_cut,
                                        expired_texts=expired_texts(), **facts), ctx
    for unsure in (False, None, 1):
        assert not net(unsure, previous_reply=WHOM["pt"])[0]
    replaced, ctx = net(True, previous_reply=WHOM["pt"])
    assert replaced and ctx.metadata[n.NOTHING_HELD_TRACE_KEY]["case"] == n.CASE_ANSWER
    assert not n.wants_another_step(ctx), "another net already decided what happens to this reply"
    replaced, ctx = net(True, expired=True)
    assert replaced and ctx.superego_result.response == EXPIRED["pt"]


def test_facts_nobody_can_read_are_the_sentence_of_always(monkeypatch):
    monkeypatch.setattr(n, "refuses", lambda *a, **k: 1 / 0)
    ctx = turn(PHANTOM["pt"], "Sala Azul")
    assert n.apply_nothing_held_net(ctx, texts=ALWAYS, lang="pt", exempt=False, previous_reply=WHOM["pt"])
    assert ctx.superego_result.response == ALWAYS.text("pt") and not n.wants_another_step(ctx)


@pytest.mark.parametrize("raw", ["other", "", None, 1, ["expired"]], ids=repr)
def test_the_trace_takes_a_case_of_the_closed_list_only(raw):
    assert n.nothing_held_trace_section({"rule": n.RULE, "replaced": True, "case": raw}) == {
        "rule": n.RULE, "replaced": True}


@pytest.mark.parametrize("text", ["Venceu.", "Venceu. Posso enviar o aviso?", "Shall I send it again?", " "], ids=repr)
def test_the_sentence_of_an_expired_proposal_asks_to_prepare_it_and_never_to_send_it(text):
    with pytest.raises(ValueError):
        n.ExpiredTexts({"pt": text}, "pt")
    assert expired_texts().text("es-MX") == EXPIRED["es"] and expired_texts().text("xx") == EXPIRED["pt"]


# ── one more step ─────────────────────────────────────────────────────────────────────────────

def test_a_request_for_one_more_step_is_taken_once():
    ctx = turn("", metadata={n.STEP_AGAIN_KEY: True})
    assert n.wants_another_step(ctx) and not n.wants_another_step(ctx) and ctx.metadata == {}
    for nobody in (NS(), NS(metadata=None), NS(metadata=5), turn("", metadata={n.STEP_AGAIN_KEY: "yes"})):
        assert not n.wants_another_step(nobody)


@pytest.mark.parametrize("lang", LANGS)
def test_a_second_pass_that_asks_with_nothing_held_is_read_from_the_turn(lang):
    ctx = turn(PHANTOM[lang], ego_result=NS())
    assert n.asks_with_nothing_held(ctx, voiced=True)
    assert not n.asks_with_nothing_held(ctx, voiced=False), "a question of the application's own says what is missing"
    assert not n.asks_with_nothing_held(ctx, voiced=None)
    ctx.metadata[n.AWAITING_CONFIRMATION_KEY] = True
    assert not n.asks_with_nothing_held(ctx, voiced=True)
    assert not n.asks_with_nothing_held(NS(), voiced=True) and not n.asks_with_nothing_held(turn("Pronto."), voiced=True)
    assert n.asks_with_nothing_held(turn(PHANTOM[lang], metadata=None), voiced=True)


# ── the record of the yes to it ───────────────────────────────────────────────────────────────

LEAVES = dict(persona_id="CLERK", gated={"post", "book", "Bad Name"}, awaiting=False, replaced=True,
              exempt_personas=frozenset({"INTAKE"}), now=50.0)


def said_expired(**more):
    ctx = turn(PHANTOM["pt"], "sim")
    assert n.apply_nothing_held_net(ctx, texts=ALWAYS, lang="pt", exempt=False, expired_texts=expired_texts(),
                                    expired=True)
    return n.text_proposal_record(ctx, **{**LEAVES, **more}), ctx


def test_the_turn_that_said_it_leaves_the_record_of_a_proposal_in_text():
    record, ctx = said_expired()
    assert record == {"persona": "CLERK", "at": 50.0, "writes": ["book", "post"]}
    assert n.answers_text_proposal("sim", record, persona_id="CLERK", live_hold=False, agent_opened=False,
                                   other_owner=False, rules=RULES)
    for gone in (dict(gated=()), dict(gated=None), dict(persona_id="intake"), dict(awaiting=True), dict(awaiting=None)):
        assert said_expired(**gone)[0] is None
    ctx.superego_result.response += " E mais isto."
    assert n.text_proposal_record(ctx, **LEAVES) is None, "it is not what the contact read"


# ── a conversation ────────────────────────────────────────────────────────────────────────────

class Host:
    """An invented application: the voice alone asks to confirm, and the executor proposes what it is asked for."""

    def __init__(self, *, proposes=("Sala Azul",), second_asks=False, dies=False):
        self.state, self.last, self.ran, self.passes, self.now = {}, "", [], [], 0.0
        self.proposes, self.second_asks, self.dies = proposes, second_asks, dies

    def _executor(self, said):
        """``(reply, held)``: a call goes to the gate, and with none the voice says what it says."""
        self.passes.append(said)
        if self.dies:
            raise RuntimeError("planted")
        if said in self.proposes:
            return "Aviso para a Sala Azul. Posso seguir?", [POST]
        return (PHANTOM["pt"] if self.second_asks else "Feito o que dava."), []

    def turn(self, said, *, hours=0.0, voice=PHANTOM["pt"], lang="pt"):
        self.now += hours * 3600 + 1
        facts = dict(rules=RULES, fresh=hours < 1, proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)
        verdict, why = (f(self.state, said, **facts) for f in (d.decide_hold, d.hold_drop_reason))
        pending = n.pending_text_proposal(self.state, now=self.now, ttl_s=1800, exempt_personas=())
        routed = n.answers_text_proposal(said, pending, persona_id="CLERK", live_hold=verdict != d.HOLD_DROP,
                                         agent_opened=False, other_owner=False, rules=RULES)
        held, ctx = [], turn(voice, said)
        if verdict == d.HOLD_RELEASE:
            self.ran += self.state["held"]
            ctx.superego_result.response = "Enviado."
        elif routed or said in self.proposes and not self.last.endswith("?"):
            ctx.superego_result.response, held = self._executor("Sala Azul" if routed else said)
        else:
            n.apply_nothing_held_net(ctx, texts=ALWAYS, lang=lang, exempt=False, expired_texts=expired_texts(),
                                     expired=why == d.DROP_STALE, previous_reply=self.last)
            for step in (1, 2):
                if not n.wants_another_step(ctx):
                    break
                assert step == 1, "one more step, and only one"
                try:
                    reply, held = self._executor(said)
                except RuntimeError:
                    break
                second = turn(reply, said, ego_result=NS(), metadata={n.AWAITING_CONFIRMATION_KEY: bool(held)})
                if not n.asks_with_nothing_held(second, voiced=True):
                    ctx = second
        record = n.text_proposal_record(ctx, persona_id="CLERK", gated={"post"}, awaiting=bool(held), replaced=False,
                                        exempt_personas=(), now=self.now)
        self.state = {**(state(*held) if held else {}), **({n.TEXT_PROPOSAL_STATE_KEY: record} if record else {})}
        self.last = ctx.superego_result.response
        return self.last


def test_a_yes_hours_later_is_told_that_it_expired_and_the_yes_to_that_makes_a_new_proposal():
    host = Host()
    assert host.turn("Sala Azul").endswith("Posso seguir?") and host.state["held"]
    assert host.turn("sim", hours=2) == EXPIRED["pt"]
    assert host.ran == [] and not host.state.get("held") and not host.state.get("awaiting_confirmation")
    # The next yes releases nothing: it sends the executor, whose call waits for a yes of its own.
    assert host.turn("sim").endswith("Posso seguir?") and host.ran == [] and host.state["held"] == [POST]
    assert host.turn("sim") == "Enviado." and host.ran == [POST]
    host.turn("sim")
    assert host.ran == [POST]


def test_a_proposal_that_is_alive_is_run_and_never_said_to_have_expired():
    host = Host()
    host.turn("Sala Azul")
    assert host.turn("sim") == "Enviado." and host.ran == [POST]


@pytest.mark.parametrize("said, lang", [("não", "pt"), ("👎", "pt"), ("no, thanks", "en"), ("no gracias", "es"),
                                        ("deixa pra lá", "pt")])
def test_a_no_to_an_expired_proposal_is_not_asked_whether_to_prepare_it_again(said, lang):
    host = Host()
    host.turn("Sala Azul")
    assert host.turn(said, hours=2, lang=lang) == ALWAYS.text(lang)
    assert n.TEXT_PROPOSAL_STATE_KEY not in host.state


@pytest.mark.parametrize("said", ["não", "👎", "no gracias", "no, déjalo"])
def test_after_a_no_to_the_sentence_of_the_expired_one_nothing_is_offered_again(said):
    host = Host()
    host.turn("Sala Azul")
    assert host.turn("sim", hours=2) == EXPIRED["pt"]
    passes = len(host.passes)
    for text in (said, "sim"):
        assert host.turn(text) == ALWAYS.text("pt") and n.TEXT_PROPOSAL_STATE_KEY not in host.state
    assert len(host.passes) == passes and host.ran == []


def test_a_turn_later_nobody_knows_that_it_expired_and_nobody_guesses():
    host = Host()
    host.turn("Sala Azul")
    assert host.turn("oi", hours=2, voice="Tudo certo por aqui.") == "Tudo certo por aqui."
    assert host.turn("sim") == ALWAYS.text("pt")


@pytest.mark.parametrize("lang", LANGS)
def test_an_answer_to_the_assistants_question_goes_to_the_executor_once(lang):
    host = Host()
    host.turn("oi", voice=WHOM[lang], lang=lang)
    assert host.turn("Sala Azul", voice=PHANTOM[lang], lang=lang).endswith("Posso seguir?")
    assert host.passes == ["Sala Azul"] and host.state["held"] == [POST] and host.ran == []
    assert host.turn("sim") == "Enviado." and host.ran == [POST]


@pytest.mark.parametrize("wrong", [dict(second_asks=True, proposes=()), dict(dies=True)], ids=["asks-again", "dies"])
def test_the_phantom_question_never_goes_out_when_the_second_pass_brings_nothing(wrong):
    host = Host(**wrong)
    host.turn("oi", voice=WHOM["pt"])
    assert host.turn("Sala Azul") == ALWAYS.text("pt")
    assert len(host.passes) == 1 and not host.state.get("held")


def test_a_second_pass_that_held_nothing_and_asks_nothing_is_what_the_contact_reads():
    host = Host(proposes=())
    host.turn("oi", voice=WHOM["pt"])
    assert host.turn("Sala Azul") == "Feito o que dava." and len(host.passes) == 1


def test_a_no_to_the_assistants_question_sends_no_executor():
    host = Host()
    host.turn("oi", voice=WHOM["pt"])
    assert host.turn("não") == ALWAYS.text("pt") and host.passes == []
