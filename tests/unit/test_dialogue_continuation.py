"""Lifting a block of the scope guard: only an armed rule, only its candidate, never without a mark."""

from __future__ import annotations

import copy
import itertools
import logging

import pytest

from cogno_anima.types import PipelineContext, ScopeCheckResult
from cogno_soma import Pipeline, SuperegoStageProtocol, TurnConfig
from cogno_soma.dialogue import continuation as c
from cogno_soma.dialogue.continuation import ScopeOverrideNet
from tests.conftest import FakeEgo, FakeID, FakeNER, FakeNoumeno, FakeSuperego, RecordingDispatcher
from tests.unit._dialogue import METRICS, fold

KEYS = {c.TEAM_CONTINUATION: c.SCOPE_CONTINUATION_CANDIDATE, c.ADMIN_PRIVATE: c.SCOPE_ADMIN_PRIVATE_CANDIDATE,
        c.SYSTEM_ACTION: c.SCOPE_SYSTEM_ACTION_CANDIDATE}
ORDER = (c.ADMIN_PRIVATE, c.SYSTEM_ACTION, c.TEAM_CONTINUATION)


class Guard(FakeSuperego):
    def __init__(self, blocked=True, **changes):
        super().__init__()
        self.result = ScopeCheckResult(blocked=blocked, refusal_message="Not here.", metrics=METRICS,
                                       prompt_sha="abc", verdict_read="boolean")
        for name, value in changes.items():
            object.__setattr__(self.result, name, value)

    async def check_input_scope(self, ctx, backend, *, scope_prompt):
        return self.result


async def check(guard, metadata, allow=c.SCOPE_OVERRIDES):
    ctx = PipelineContext(user_input="q", metadata=metadata)
    return await ScopeOverrideNet(guard, allow=allow).check_input_scope(ctx, None, scope_prompt="p"), ctx


# ── which blocks ───────────────────────────────────────────────────────────────────────────

async def test_a_block_is_lifted_only_by_a_rule_that_is_armed_and_whose_candidate_the_turn_is():
    subsets = [set(s) for n in range(4) for s in itertools.combinations(ORDER, n)]
    lifted = 0
    for allow, candidates in itertools.product(subsets, repeat=2):
        guard, metadata = Guard(), {KEYS[rule]: True for rule in candidates}
        result, ctx = await check(guard, dict(metadata), allow)
        reason = next((rule for rule in ORDER if rule in allow & candidates), None)
        if reason is None:
            assert result is guard.result and ctx.metadata == metadata
            continue
        lifted += 1
        assert ctx.metadata == {**metadata, c.SCOPE_BLOCK_OVERRIDDEN_KEY: reason}
        assert (result.blocked, result.refusal_message) == (False, "")
        assert (result.prompt_sha, result.verdict_read, result.metrics) == ("abc", "boolean", METRICS)
        assert (guard.result.blocked, guard.result.refusal_message) == (True, "Not here.")
    assert lifted == 37


@pytest.mark.parametrize("stamp", [1, "true", "True", ["x"], None, False], ids=repr)
async def test_a_candidate_is_the_literal_true(stamp):
    guard = Guard()
    result, ctx = await check(guard, {key: stamp for key in KEYS.values()})
    assert result is guard.result and c.SCOPE_BLOCK_OVERRIDDEN_KEY not in ctx.metadata


async def test_an_allow_is_never_touched_and_a_mark_of_another_check_goes_away():
    guard = Guard(blocked=False)
    result, ctx = await check(guard, {**{key: True for key in KEYS.values()},
                                      c.SCOPE_BLOCK_OVERRIDDEN_KEY: c.ADMIN_PRIVATE})
    assert result is guard.result and c.SCOPE_BLOCK_OVERRIDDEN_KEY not in ctx.metadata


@pytest.mark.parametrize("allow", [("admin",), "admin_private", None, [c.ADMIN_PRIVATE, 3]], ids=repr)
def test_a_rule_that_is_none_cannot_be_armed(allow):
    with pytest.raises(ValueError, match="allow"):
        ScopeOverrideNet(Guard(), allow=allow)


# ── what fails keeps the block ─────────────────────────────────────────────────────────────

class NoCopy:
    blocked, refusal_message = True, "Not here."


class ReadOnly(dict):
    def __setitem__(self, key, value):
        raise PermissionError("the contact's words")


@pytest.mark.parametrize("broken, error", [
    ("result", "AttributeError"), ("mark", "PermissionError"), ("metadata", "AttributeError")])
async def test_a_failure_on_the_way_keeps_the_block_and_no_block_is_lifted_without_a_mark(
        broken, error, caplog):
    guard, ctx = Guard(), PipelineContext(user_input="q")
    marks = {key: True for key in KEYS.values()}
    ctx.metadata = {"mark": ReadOnly(marks), "metadata": None}.get(broken, marks)
    if broken == "result":
        guard.result = NoCopy()
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        result = await ScopeOverrideNet(guard, allow=ORDER).check_input_scope(ctx, None, scope_prompt="p")
    assert result is guard.result and result.blocked is True
    assert c.SCOPE_BLOCK_OVERRIDDEN_KEY not in (ctx.metadata or {})
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", f"scope_override_failed error={error}")]


async def test_a_verdict_that_is_no_boolean_is_not_this_modules_to_read():
    guard = Guard(blocked=True)
    object.__setattr__(guard.result, "blocked", "true")
    result, ctx = await check(guard, {key: True for key in KEYS.values()})
    assert result is guard.result and c.SCOPE_BLOCK_OVERRIDDEN_KEY not in ctx.metadata


async def test_what_the_guard_raises_goes_through():
    class Down(Guard):
        async def check_input_scope(self, ctx, backend, *, scope_prompt):
            raise TimeoutError

    with pytest.raises(TimeoutError):
        await check(Down(), {key: True for key in KEYS.values()})


async def test_a_lifted_block_is_one_line_with_the_reason(caplog):
    with caplog.at_level(logging.DEBUG, logger="cogno_soma"):
        await check(Guard(), {c.SCOPE_ADMIN_PRIVATE_CANDIDATE: True})
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("INFO", "scope_block_overridden reason=admin_private")]


# ── inside a turn ──────────────────────────────────────────────────────────────────────────

async def turn(superego, metadata, stub_embedder, stub_backend, pii=None):
    ner = FakeNER()
    if pii:
        inner = ner.process

        async def process(ctx, backend):
            ctx = await inner(ctx, backend)
            ctx.intent.pii_risk = pii
            return ctx
        ner.process = process
    pipe = Pipeline(embedder=stub_embedder, noumeno=FakeNoumeno(), ner=ner,
                    id_stage=FakeID(blocked=pii == "CRITICAL"), ego=FakeEgo(), superego=superego)
    cfg = TurnConfig(gen_backend=stub_backend, ego_backend=stub_backend, ego_prompt="e", scope_prompt="s")
    return await pipe.run_turn(PipelineContext(user_input="and June", metadata=metadata), cfg,
                               dispatcher=RecordingDispatcher())


async def test_a_whole_turn_goes_on_only_when_the_block_was_lifted(stub_embedder, stub_backend):
    team = {c.SCOPE_CONTINUATION_CANDIDATE: True}
    for allow, metadata, stop in (((c.TEAM_CONTINUATION,), team, "completed"), ((), team, "scope_blocked"),
                                  ((c.ADMIN_PRIVATE,), team, "scope_blocked"),
                                  (ORDER, {}, "scope_blocked")):
        ctx = await turn(ScopeOverrideNet(Guard(), allow=allow), dict(metadata), stub_embedder, stub_backend)
        assert ctx.stop_reason == stop
        assert ctx.superego_result.response == ("final reply" if stop == "completed" else "Not here.")


async def test_a_turn_refused_for_another_reason_is_not_this_modules_to_lift(stub_embedder, stub_backend):
    ctx = await turn(ScopeOverrideNet(Guard(), allow=ORDER), {key: True for key in KEYS.values()},
                     stub_embedder, stub_backend, pii="CRITICAL")
    assert ctx.stop_reason == "pii_blocked" and ctx.superego_result.response == "blocked"


async def test_everything_else_is_the_stage_inside():
    guard = Guard()
    guard.extra = 5
    net = ScopeOverrideNet(guard, allow=())
    assert isinstance(net, SuperegoStageProtocol)
    assert (net.name, net.extra, net.result) == ("superego", 5, guard.result)
    assert (await net.evaluate(None, None, limits_prompt="l")).approved is True
    assert (await net.voice(None, None, voice_prompt="v")).response == "final reply"
    assert net._blocked_response(None, block_message="No.").response == "No."
    with pytest.raises(AttributeError):
        net.absent
    assert copy.copy(net).extra == 5
    assert ScopeOverrideNet(object(), allow=()).name == "superego"


# ── the questions behind the candidates ────────────────────────────────────────────────────

@pytest.mark.parametrize("role, is_group, private", [
    (" owner", False, True), ("OWNER", True, False), ("OWNER", None, False), ("OWNER", 0, False),
    ("STAFF", False, False), ("", False, False), ("  ", False, False), (None, False, False)], ids=repr)
def test_who_writes_in_private(role, is_group, private):
    assert c.role_in_private(role, is_group=is_group, roles=("Owner ", "")) is private


def test_one_text_is_no_set_of_roles():
    assert c.role_in_private("O", is_group=False, roles="OWNER") is False


@pytest.mark.parametrize("text, about", [
    ("não fez o que pedi", True), ("Isso está errado!", True), ("foi enviado mesmo?", True),
    ("por que você respondeu isso?", True), ("Por  que mandou para a Lia?", True), ("pq cancelou?", True),
    ("por que fez assim?", True), ("por que você disse isso?", True),
    ("por que o céu é azul?", False), ("porque a demanda por feijão caiu?", False),
    ("por que o mandato acaba em maio?", False), ("por que o efeito demora?", False),
    ("você vende vasos?", False), ("bom dia", False), ("", False), (None, False)], ids=repr)
def test_a_question_about_what_the_agent_did(text, about):
    assert c.is_system_action_question(text, fold=fold) is about
    assert c.is_system_action_question(None, fold=str.lower) is False


# Ordinary sentences with a piece of the lexicon INSIDE another word, or cut out of two.
INSIDE_ANOTHER_WORD = [
    "a loja encerrou?", "O expediente já encerrou?", "as inscrições estão encerradas?",
    "o prazo foi encerrado ontem?", "onde o pirata enterrou o tesouro?", "o cabo fica enterrado?",
    "o avião já aterrou?", "o terreno foi aterrado?", "a tábua vem serrada?", "ele serrou o galho todo",
    "o cachorro berrou a noite toda", "o portão emperrou", "a gaveta está emperrada",
    "o cavalo foi ferrado hoje", "o deslizamento soterrou a casa", "o rei foi desterrado",
    "quais frutas nascem no Cerrado?", "como erradicar formigas do jardim?",
    "a erradicação da pólio foi em que ano?", "tem ferradura para vender?", "o derradeiro capítulo saiu?",
    "é aberto para não funcionários?", "tem desconto para não funcionárias?",
    "o que é um requisito não funcional?", "o confeiteiro não fez o queijo hoje?",
    "não foi o queijo que estragou?", "a loja enviou o pacote?", "a igreja mandou o convite?",
    "por que aproveitar a promoção?", "por que teve apagão no bairro?", "por que o apagador sumiu?",
    "por que a varanda é envidraçada?", "por que a pesquisa é enviesada?", "por que ela enviuvou cedo?",
    "por que o sal é deletério?", "por que o removedor mancha?", "porque a bateria é removível?",
    "por que ninguém demandou isso?",
    # the word goes on after the last letter of the entry
    "você chegou a enviesar?", "vc chegou a enviuvar?", "tu já enviouse?", "você: foi enviadora?",
    "você enviou mesmos?", "por que enviesar a costura?", "tudo que ele errouxe", "não foi issoqueiro",
    "por que tudo é caro?", "o porquinho que você vende é grande?"]
WHOLE_WORDS = [
    "você errou", "Errou de novo!", "isso está errado", "a data ficou errada", "tudo errado", "deu errado",
    "vieram dois nomes errados", "respondeu erradamente", "não funcionou", "o link não funciona",
    "não está certo, não funcionava ontem", "não fez o que eu pedi", "não foi isso que pedi",
    "não era isso", "eu não pedi isso", "não foi o que combinamos", "não é isso que eu quero",
    "foi enviado?", "foram eles, mas já foi enviada?", "o recado foi mandado mesmo?", "já foi aprovado?",
    "já enviou?", "ja mandou para a Lia?", "chegou a enviar?", "chegou a enviá-lo?", "chegou a enviou?",
    "enviou mesmo?",
    "por que apagou minha lista?", "por que não apaguei nada e sumiu?", "por que o envio falhou?",
    "por que a aprovação demorou?", "por que o cancelamento saiu?", "por que esse agendamento?",
    "por que essa resposta?", "por que removeu a Lia?", "pq deletou?", "por que reprovaram?",
    "por que estava enviando?", "por que não foi respondido?", "por que feito assim?", "porque vc sumiu?"]


@pytest.mark.parametrize("text", INSIDE_ANOTHER_WORD, ids=ascii)
def test_a_word_that_only_contains_one_of_the_lexicon_is_another_word(text):
    assert c.is_system_action_question(text, fold=fold) is False


@pytest.mark.parametrize("text", WHOLE_WORDS, ids=ascii)
def test_a_complaint_and_a_question_in_whole_words_are_read(text):
    assert c.is_system_action_question(text, fold=fold) is True


@pytest.mark.parametrize("stems, endings", [
    ("envi aprov reprov delet cancel agend",
     "o a as amos am ei aste ou aram ava avas avamos avam ara aras arei arao aremos aria ariam e es emos em "
     "asse assem ar ares arem armos ando ado ada ados adas"),
    ("respond remov",
     "o e es emos em i este eu eram ia iam erei erao eremos eria eriam a as amos am esse essem er eres erem "
     "endo ido ida idos idas"),
    ("apag", "o a am ou aram ava ar ando ado ada uei ue uem uemos"),
    ("mand", "a e ei ou ar aram ado ada")], ids=["ar", "er", "gu", "mand"])
def test_every_form_of_a_verb_ties_a_why_to_the_agent(stems, endings):
    for stem, ending in itertools.product(stems.split(), endings.split()):
        assert c.is_system_action_question(f"por que {stem}{ending} assim?", fold=fold) is True, stem + ending
        assert c.is_system_action_question(f"por que {stem}{ending}x assim?", fold=fold) is False


# A way to quote, with the quoted text in the place of the hole.
QUOTES = ['"{}"', "“{}”", "”{}”", "„{}“", "«{}»", "»{}«", "‹{}›", "'{}'", "‘{}’", "’{}’",
          '"{}', "“{}", "«{}", "'{}", "> {}", ">{}", "  > {}\n", ">> {}", "bom dia\n> {}\nquanto custa?",
          "“ele disse \"{}\" ontem”", "«a placa ‘{}’ caiu»", "'it's here, {}'", "‘it’s here, {}’",
          "'bom dia\n{}'"]


@pytest.mark.parametrize("quote", QUOTES, ids=ascii)
def test_what_is_quoted_is_not_a_complaint(quote):
    for text in ("você errou", "por que você apagou a lista?", "já foi enviado mesmo?", "isso está errado"):
        assert c.is_system_action_question(text, fold=fold) is True
        assert c.is_system_action_question(quote.format(text), fold=fold) is False
        assert c.is_system_action_question("olha: \n" + quote.format(text), fold=fold) is False


@pytest.mark.parametrize("text, about", [
    ('você errou o "nome"', True), ('o "nome" está errado', True), ('"nome" e "data" errados', True),
    ("> bom dia\nvocê errou", True), ("você errou\n> bom dia", True), ("a > b está errado", True),
    ("por que você apagou o «pedido 3»?", True), ("o copo d'água errado, né, d’água", True),
    ("'oi' não foi isso 'tchau'", True), ("errou “a” feio", True), ("it's errado", True),
    ("„oi“ você errou", True),
    ("o copo d’água está errado", True),
    ('não "abre a porta" funcionou', False), ("por 'x' que você apagou?", False),
    ("por que o «você» é azul?", False),
    ("bom dia\n> oi\n> errou", False), ('"a" errou "b"', True)], ids=ascii)
def test_what_is_written_around_a_quotation_is_read(text, about):
    assert c.is_system_action_question(text, fold=fold) is about


def test_a_message_of_nothing_but_quotation_marks_is_read_at_once():
    for mark in "\"“”„«»‹'‘’>":
        assert c.is_system_action_question(mark * 100_001, fold=str.lower) is False
        assert c.is_system_action_question((mark + " a ") * 30_000 + "errou", fold=str.lower) in (True, False)


def test_a_trace_keeps_only_a_reason_of_the_alphabet():
    assert [c.scope_override_of(raw) for raw in (*ORDER, "the contact's words", None, 3, ["x"])] == [
        *ORDER, "", "", "", ""]
    assert c.SCOPE_OVERRIDES == set(ORDER)
