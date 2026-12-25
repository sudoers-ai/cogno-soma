"""``cogno_soma.holds.after_failure``: no confirmation question over an action that failed."""

from __future__ import annotations

import copy
import logging
from types import SimpleNamespace as NS

import pytest

from cogno_soma.holds import after_failure as f
from cogno_soma.holds.nothing_held import AWAITING_CONFIRMATION_KEY, HOLD_CARRIED_KEY, NothingHeldTexts

ASK = "Posso enviar o aviso?"
FAILED = NS(ok=False, error="timeout")


def boom(*_a, **_k):
    raise RuntimeError("a contact's own words")


def net(**change):
    seen = []
    kw = dict(section="NOTHING IS HELD", texts=NothingHeldTexts({"pt": "Nada pendente.", "en": "Nothing."}, "en"),
              executions=lambda ctx: ctx.executions, committed=lambda ctx: ctx.wrote,
              record=lambda ctx, name: seen.append(name))
    made = f.FailureNet(**{**kw, **change})
    return made, seen


def turn(**change):
    base = dict(metadata={}, ego_result=NS(draft="It failed.", pending_confirmation=None),
                executions=[NS(ok=True, error=""), FAILED], wrote=False, retry_metrics=[],
                force_language=None, noumeno=NS(language="pt"))
    return NS(**{**base, **change})


def said(response, **more):
    return NS(**{**dict(response=response, blocked=False, adjustments=None, metrics=None), **more})


class Inner:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []
        self.extra = "inner's"

    async def voice(self, ctx, backend, *, voice_prompt):
        self.prompts.append(voice_prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def evaluate(self, ctx, backend, *, limits_prompt):
        return ("evaluate", limits_prompt)

    async def check_input_scope(self, ctx, backend, *, scope_prompt):
        return ("scope", scope_prompt)


async def voice(ctx, *replies, **change):
    made, seen = net(**change)
    inner = Inner(*replies)
    result = await f.ConfirmAfterFailureVoiceNet(inner, made).voice(ctx, None, voice_prompt="PROMPT")
    return result, inner.prompts, seen


# ── what arms it ──────────────────────────────────────────────────────────────────────────────

def test_a_failure_with_nothing_written_arms_it():
    assert f.armed(turn(), net=net()[0]) and f.armed(turn(metadata=None), net=net()[0])


@pytest.mark.parametrize("change", [
    dict(ego_result=None), dict(ego_result=NS(draft="It failed.", pending_confirmation=1)),
    dict(ego_result=NS(draft="It failed. Post it again?", pending_confirmation=None)),
    dict(ego_result=NS(draft=" ", pending_confirmation=None)),
    dict(ego_result=NS(draft=None, pending_confirmation=None)), dict(executions=[NS(error="timeout")]),
    dict(metadata={AWAITING_CONFIRMATION_KEY: True}), dict(metadata={HOLD_CARRIED_KEY: True}),
    dict(wrote=True), dict(executions=[]), dict(executions=[NS(ok=True)]), dict(executions=None),
    dict(executions=[NS(ok=False, error="needs_confirmation")])],
    ids=["not-run", "pending", "asks", "empty", "no-draft", "no-verdict", "held", "carried", "wrote", "none", "worked", "unreadable",
         "proposal"])
async def test_what_does_not(change):
    ctx = turn(**change)
    assert not f.armed(ctx, net=net()[0])
    result, prompts, seen = await voice(ctx, said(ASK))
    assert result.response == ASK and prompts == ["PROMPT"] and seen == []


def test_a_reader_that_raises_arms_nothing():
    assert not f.armed(turn(), net=net(committed=boom)[0])
    assert not f.armed(turn(), net=net(executions=boom)[0])


@pytest.mark.parametrize("section", ["", "  ", None], ids=repr)
def test_a_second_voice_with_nothing_to_read_is_refused(section):
    with pytest.raises(ValueError):
        net(section=section)


# ── the voice ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("first", [said("Não deu certo."), said(ASK, blocked=True), None],
                         ids=["no-ask", "blocked", "none"])
async def test_a_reply_with_no_question_is_the_voices(first):
    result, prompts, seen = await voice(turn(), first)
    assert result is first and prompts == ["PROMPT"] and seen == []


async def test_the_second_voice_reads_the_section():
    ctx = turn()
    result, prompts, seen = await voice(ctx, said(ASK, metrics="first"), said("Não deu.", adjustments=["x"]))
    assert result.response == "Não deu." and result.adjustments == ["x", f.FLAG_REVOICED]
    assert prompts == ["PROMPT", "PROMPT\n\nNOTHING IS HELD"]
    assert seen == [f.NET] and ctx.retry_metrics == ["first"]


async def test_a_result_that_says_nothing_of_a_block_was_not_blocked():
    ctx = turn()
    result, prompts, _ = await voice(ctx, NS(response=ASK), NS(response="Não deu."))
    assert result.response == "Não deu." and len(prompts) == 2 and ctx.retry_metrics == []


async def test_a_second_voice_that_asks_again_is_cut():
    result, prompts, _ = await voice(turn(), said(ASK), said(f"Não deu. {ASK}"))
    assert result.response == "Não deu." and len(prompts) == 2
    assert result.adjustments == [f.FLAG_REVOICED, f.FLAG_STRIPPED]


@pytest.mark.parametrize("second", [RuntimeError("a contact's own words"), None, said("x", blocked=True)],
                         ids=["raised", "none", "blocked"])
async def test_without_a_second_voice_the_first_is_cut(second, caplog):
    ctx = turn()
    with caplog.at_level(logging.DEBUG):
        result, _, _ = await voice(ctx, said(f"Falhou o envio. {ASK}", metrics="first"), second)
    assert result.response == "Falhou o envio." and result.adjustments == [f.FLAG_STRIPPED]
    assert ctx.retry_metrics == [] and "own words" not in caplog.text


@pytest.mark.parametrize("ctx, sentence", [
    (turn(), "Nada pendente."), (turn(force_language="en"), "Nothing."), (turn(noumeno=None), "Nothing.")],
    ids=["resolved", "forced", "unknown"])
async def test_a_reply_that_was_only_the_question(ctx, sentence):
    result, _, _ = await voice(ctx, said(ASK), said(ASK))
    assert result.response == sentence


async def test_a_carrier_with_no_ledger_loses_no_reply():
    result, _, _ = await voice(turn(retry_metrics=None), said(ASK, metrics="m"), said("Não deu."))
    assert result.response == "Não deu."


async def test_every_other_operation_is_the_inners():
    wrapped = f.ConfirmAfterFailureVoiceNet(Inner(), net()[0])
    assert await wrapped.evaluate(None, None, limits_prompt="L") == ("evaluate", "L")
    assert await wrapped.check_input_scope(None, None, scope_prompt="S") == ("scope", "S")
    assert wrapped.extra == "inner's" and wrapped.name == "superego"
    assert copy.copy(wrapped).extra == "inner's"
    with pytest.raises(AttributeError):
        wrapped.nothing_like_it


# ── the cut ───────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, kept", [
    (f"Falhou. {ASK} Até logo.", "Falhou. Até logo."),
    (f"São R$ 1.500,00 em 3.4. {ASK}", "São R$ 1.500,00 em 3.4."),
    ("Falei com o Sr. Brim. Posso avisar o Dr. Teske? Fim.", "Falei com o Sr. Brim. Fim."),
    ("- um\n- dois\nPosso enviar?", "- um\n- dois"), ("Posso enviar?✅ Pronto.", "✅ Pronto."),
    ("Posso avisar o Dr.\nPosso enviar? Fim.", "Posso avisar o Dr.\nFim."),
    ("Dr. Brim? Posso avisar o Dr? Fim.", "Dr. Brim? Fim."),
    ("Nada a fazer", "Nada a fazer"), (ASK, ""), ("", ""), (None, "")], ids=repr)
def test_the_sentences_that_ask_are_cut_and_nothing_else(text, kept):
    assert f.strip_confirmation_asks(text) == kept


@pytest.mark.parametrize("text, kept", [
    (f"Falhou.  {ASK} {ASK}", "Falhou."), (f"{ASK} Falhou. ", f"{ASK} Falhou. "), (ASK, ""), ("", ""), (None, "")],
    ids=repr)
def test_only_the_end_is_cut(text, kept):
    assert f.strip_trailing_confirmation_asks(text) == kept


def test_the_pieces_are_the_text():
    assert f._sentences("Dr. Brim caiu. Fim") == ["Dr. Brim caiu. ", "Fim"]
    text = "Um... dois?!  Três 1.5\n\n\nquatro. O Sr. X.😀 fim"
    assert "".join(f._sentences(text)) == text and len(f._sentences(text)) == 6
