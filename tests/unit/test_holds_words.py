"""The word lists of ``cogno_soma.holds``, a word at a time: each one is written here again, with what
it does to a message. A word taken out of a list turns its own test red, and one put in has to be put
here too."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cogno_soma.holds import _clause as cl
from cogno_soma.holds import _reading as r
from cogno_soma.holds import decision as d
from cogno_soma.holds import immediacy as im
from cogno_soma.holds import reproposal as rp
from cogno_soma.holds.after_failure import strip_confirmation_asks
from cogno_soma.holds.nothing_held import asks_to_confirm
from tests.unit._holds_kit import FACTS, POST_NOW, RULES, call, clock_spans, fold, state

YES = """sim confirmo confirma confirmar confirmado confirmada pode isso claro ok okay yes exato certeza
    positivo correto ta tá beleza blz aceito aceitar combinado fechou fechado perfeito certo bora vamos manda
    uhum aham aceita confirme prossiga prossegue siga autorizo autoriza autorizado""".split()
YES_EMOJI = ["👍", "✅", "🆗", "👌", "🙏", "✔️", "☑️"]
COMPANIONS = "favor obrigado obrigada então entao e é mesmo já ja ser agora".split()
DETERMINERS = "a o as os de do da essa esse esta este".split()
DIRECTIONS = "para pra pro ao aos".split()
NO = """não nao recusar recuso recusa recuse cancelar cancela cancelo nega negar negativo jamais desmarcar
    desmarca pare parem esquece esqueça esqueca desisto""".split()
NO_EMOJI = [*"👎❌🚫⛔🛑✋🙅✖✗✘✕☒×🖕🆖⏹🚷📵🈲", "\u20e0", "\U0001faf7", "\U0001faf8"]
DOUBT_EMOJI = [*"🤔🤨🤷🤦😕🙁☹😟😬🙄😒😠😡🤬😤🤚🖐❎⏸⏳⌛⏰⏱⏲🔟‽🔜😐😑😶🙃🧐😵", "\U0001fae3", "\U0001fae4",
               "\U0001fae5", "\u200d\u2194", *(chr(c) for c in range(0x1F550, 0x1F568))]
GO_AHEAD = "mandar enviar seguir prosseguir continuar confirmar fazer".split()
NEVER_A_NAME = """no nem sem se mas porém talvez acho quase exceto menos espera espere peraí aguarda aguarde
    segura calma deixa deixe cancele desmarque antes depois ainda outro outra outros outras errado errada troca
    troque trocar muda mude mudar hoje amanhã ontem segunda terça quarta quinta sexta sábado domingo semana mês
    dia feriado cedo tarde noite manhã madrugada janeiro fevereiro março abril maio junho julho agosto setembro
    outubro novembro dezembro um uma dois duas três quatro cinco seis sete oito nove dez onze doze treze catorze
    quatorze quinze dezesseis dezessete dezoito dezenove vinte trinta quarenta cinquenta sessenta setenta oitenta
    noventa cem cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos mil
    meia metade dobro""".split()


def step(text, held=POST_NOW):
    kw = dict(rules=RULES, fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)
    return d.hold_drop_reason(state(held), text, **kw) or d.decide_hold(state(held), text, **kw)


def test_every_word_of_the_lists_is_here():
    assert r.AFFIRMATIVE_WORDS == set(YES) and list(d.AFFIRMATIVE_EMOJI) == YES_EMOJI
    assert r.YES_COMPANIONS == {"por", *COMPANIONS} and step("sim, por") == d.HOLD_CARRY
    assert r.DIRECTIONS == set(DIRECTIONS) and r.OBJECT_LINKS == {*DIRECTIONS, *DETERMINERS}
    assert r.NEGATIVE_WORDS == set(NO) and list(r.NEGATIVE_EMOJI) == NO_EMOJI and list(r.DOUBT_EMOJI) == DOUBT_EMOJI
    assert d.NEGATION_ADVERBS == {"não", "nao", "nunca", "jamais"}
    assert cl.SENDING_WORDS == {"manda", "mandar", "enviar"} and cl.CONFIRMING_WORDS == {"confirma", "confirme", "confirmar"}
    assert cl.AGREEING_WORDS == set("confirmo aceito autorizo combinado fechado".split())
    assert cl.MOVING_WORDS == set("""confirmado confirmada autorizado aceita aceitar autoriza fechou bora vamos prossiga
        prossegue siga seguir prosseguir continuar fazer""".split())
    assert set(YES) - cl.SENDING_WORDS - cl.CONFIRMING_WORDS - cl.AGREEING_WORDS - cl.MOVING_WORDS == set(
        "sim pode isso claro ok okay yes exato certeza positivo correto ta tá beleza blz perfeito certo uhum aham".split())
    assert d._GO_AHEAD_VERBS == set(GO_AHEAD) and d._NEVER_A_NAME == set(NEVER_A_NAME)


@pytest.mark.parametrize("word", YES + YES_EMOJI, ids=ascii)
def test_a_word_that_says_yes(word):
    assert step(word) == step(word.upper()) == d.HOLD_RELEASE
    assert d.has_affirmative(f"{word} preço") and step(f"{word} preço") == d.HOLD_CARRY


@pytest.mark.parametrize("word", COMPANIONS)
def test_a_word_a_yes_comes_with(word):
    assert step(f"sim, {word}") == d.HOLD_RELEASE and step(word) == d.HOLD_CARRY


@pytest.mark.parametrize("word", DETERMINERS)
def test_a_word_that_ties_the_object(word):
    assert step(f"sim, {word} mensagem") == d.HOLD_RELEASE and step(f"sim, {word}") == d.HOLD_CARRY


@pytest.mark.parametrize("word", DIRECTIONS)
def test_a_word_that_points_at_somebody(word):
    assert step(f"manda {word} Sala Azul") == step(f"manda {word} a Sala") == d.HOLD_RELEASE
    assert step(f"manda {word} a Azul") == step(f"manda {word} mensagem") == step(f"sim, {word}") == d.HOLD_CARRY
    assert step(f"sim, para, {word} a Sala Azul") == d.HOLD_CARRY


@pytest.mark.parametrize("word", NO + NO_EMOJI, ids=ascii)
def test_a_word_that_refuses(word):
    assert d.is_negative(word) and step(word) == step(f"sim, {word}") == d.DROP_NEGATIVE


@pytest.mark.parametrize("mark", DOUBT_EMOJI, ids=ascii)
def test_a_mark_of_doubt(mark):
    assert not d.is_negative(mark) and step(mark) == step(f"sim {mark}") == d.HOLD_CARRY


@pytest.mark.parametrize("word", ["não", "nao", "nunca", "jamais"])
def test_an_adverb_that_turns_the_sentence_round(word):
    assert not d.has_affirmative(f"ok {word}") and not d.only_closed_words(f"ok {word}", {"ok", word})


@pytest.mark.parametrize("text, yes", [
    ("no", False), ("no gracias", False), ("no thanks", False), ("sí", True), ("si", True), ("yes", True),
    ("yes go ahead", True), ("sí adelante", True), ("si adelante", True)])
def test_a_whole_message_in_another_language(text, yes):
    assert d.is_whole_message(text, d.WHOLE_YES_PHRASES) is yes and d.is_negative(text) is not yes
    assert step(text) == (d.HOLD_RELEASE if yes else d.DROP_NEGATIVE)
    assert len(d.WHOLE_YES_PHRASES) == 6 and len(d.WHOLE_NO_PHRASES) == 3


@pytest.mark.parametrize("verb", GO_AHEAD)
def test_a_verb_that_goes_ahead(verb):
    held = call("ping")
    assert step(f"pode {verb}", held) == step(f"sim, já pode {verb}, por favor", held) == d.HOLD_RELEASE
    assert step(f"sim, {verb}", held) == (d.HOLD_RELEASE if verb == "confirmar" else d.HOLD_CARRY)


@pytest.mark.parametrize("word", NEVER_A_NAME)
def test_a_word_of_a_name_that_is_not_the_name(word):
    held = call("post", room=f"Turma {word} Lorn")
    assert step(f"sim, {word}", held) == step(f"sim, a turma, {word}", held) == d.HOLD_CARRY
    assert step(f"sim, manda para a Turma {word} Lorn", held) == step("sim, a turma", held) == d.HOLD_RELEASE


# ── times ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [f"sim {p} 14:00" for p in ("às", "as", "das", "dàs", "até", "ate", "pelas", "pras",
                                                             "at", "around", "ao", "à")]
                         + [f"sim 14:00 {p}" for p in ("da tarde", "de tarde", "da noite", "da manhã", "da manha",
                                                       "da madrugada", "of the evening", "in the afternoon",
                                                       "in the night", "in the morning")])
def test_the_frame_of_a_time(text):
    assert d.without_the_clock(text, clock_spans=clock_spans).split() == ["sim"]


@pytest.mark.parametrize("text, hours", [("14:00", {14}), ("14h30", {14}), ("14 h", {14}), ("às 14", {14}),
                                         ("as 14", {14}), ("14", set()), ("14 horas", set()), ("14:0", set())])
def test_the_hours_a_text_has(text, hours):
    assert d.clock_hours(text) == hours


# ── "now" ─────────────────────────────────────────────────────────────────────────────────────

ORDERS = """envia envie enviem enviar manda mande mandem mandar dispara dispare disparar avisa avise avisar notifica
    notifique notificar""".split()
NOWS = ["agora", "imediatamente", "neste momento", "nesse momento"]


def now(text):
    return im.asks_immediate(text, has_written_clock=False, ego_confirmed=False, fold=fold)


@pytest.mark.parametrize("verb", ORDERS)
def test_a_verb_that_orders_a_send(verb):
    assert im._SEND_ORDERS == set(ORDERS)
    assert now(f"{verb} já") and now(f"pode {verb} agora") and not now(f"{verb} já já") and not now(verb)
    assert now(f"{verb} já o convite")


@pytest.mark.parametrize("word", NOWS)
def test_a_word_for_now(word):
    assert im.asks_now(word) and now(word) and now(f"{word}, melhor") and now(f"avisa a turma {word}")
    assert not now(f"o preço {word}")
    held = [call("post", room="Sala Azul", at="9")]
    assert im.overrides_the_schedule(f"sim, {word}", held, facts=FACTS, fold=fold)


@pytest.mark.parametrize("text", [f"{v} o convite agora" for v in ("envia", "manda", "dispara", "avisa", "notifica")]
                         + [f"{n} {v} o convite" for n in ("agora", "imediatamente", "agora mesmo")
                            for v in ("envia", "manda", "dispara", "avisa", "notifica")])
def test_a_verb_of_sending_beside_now(text):
    assert now(text) and not now(text.replace("convite", "convite?"))


@pytest.mark.parametrize("text", ["agora não", "não agora", "por agora", "até agora", "a partir de agora", "agora sim",
                                  "agora que", "agora pouco", "agora há pouco"])
def test_a_form_of_agora_that_is_not_now(text):
    assert not im.asks_now(text) and im.asks_now(f"{text}, agora")


@pytest.mark.parametrize("text", [
    "às 15", "de manhã", "de tarde", "à noite", "de madrugada", "cedo", "meio-dia", "meio dia", "meia-noite",
    "meia noite", "hoje", "amanhã", "ontem", "na segunda", "na terça", "na quarta", "na quinta", "na sexta",
    "no sábado", "no domingo", "na semana", "no mês", "no próximo", "na próxima", "nos próximos", "no feriado",
    "no dia", "nos dias", "de novo", "outra vez", "novamente", "repete", "repita", "também",
    *(f"{p} duas" for p in ("às", "pras", "pelas", "das")),
    *(f"às {h}" for h in """uma dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze catorze quinze
        dezesseis dezessete dezoito dezenove vinte""".split())])
def test_a_time_or_a_day(text):
    assert im.names_a_time_or_day(f"manda agora {text}", fold=fold) and not now(f"manda agora {text}")


@pytest.mark.parametrize("text", ["bom dia", "boa tarde", "boa noite", "bom tarde"])
def test_a_greeting_is_no_time(text):
    assert now(f"{text}, manda agora") and not im.names_a_time_or_day(text, fold=fold)


@pytest.mark.parametrize("word", ["nunca", "nem", "sem", "se", "quando", "caso", "até", "evita", "evite", "cancele",
                                  "espera", "aguarda", "segura", "deixa", "ainda", "daqui", "logo", "outro", "outra",
                                  "outros", "outras", *NO])
def test_a_word_that_holds_the_order_back(word):
    assert not now(f"manda agora, {word}") and not now(f"{word} manda agora")


@pytest.mark.parametrize("text", ["agenda", "agende", "programa", "programe", "deixa marcado", "deixar marcada",
                                  "mais tarde", "depois"])
def test_a_word_that_schedules(text):
    assert im.schedules_later(text) and not now(f"manda agora, {text}")


@pytest.mark.parametrize("start", [":", "«", "“", "\"", "\n", " que "])
def test_where_the_content_begins(start):
    assert not im.asks_now(f"diz{start}agora") and im.asks_now(f"agora mesmo{start}oi")


# ── the questions of a voice ──────────────────────────────────────────────────────────────────

ASKS = [
    *(f"posso {v} o convite?" for v in """prosseguir seguir enviar mandar notificar avisar agendar marcar cancelar
        remarcar registrar registar lançar lancar encaminhar""".split()),
    *(f"quer que eu {v} o convite?" for v in """envie mande notifique avise agende marque cancele remarque registre
        registe lance prossiga publique poste""".split()),
    *(f"confirma {o}" for o in ("o envio", "a notificação", "a notificacao", "a mensagem", "o recado", "o agendamento",
                                "o cancelamento", "o registro", "o registo", "o lançamento", "o lancamento")),
    *(f"{v} o envio" for v in ("confirme", "confirmar", "autoriza", "autorize", "autorizar")),
    *(f"gostaria que eu {v} o convite?" for v in ("enviasse", "mandasse", "publicasse", "postasse")),
    *(f"shall i {v} it?" for v in ("go ahead", "proceed", "send", "notify", "book", "cancel", "register", "schedule",
                                   "record")),
    *(f"{v} i send it?" for v in ("should", "may", "can")),
    *(f"please confirm {c} i can" for c in ("if", "whether", "that")),
    *(f"please confirm if i {v}" for v in ("may", "should")),
    *(f"puedo {v} la nota?" for v in """enviar mandar notificar avisar agendar cancelar registrar proceder
        seguir""".split()),
    "confirme se posso", "confirma se eu posso", "quieres? confirme si puedo", "confirma si yo puedo",
    "queres que envie a nota?", "do you want me to send it?"]


@pytest.mark.parametrize("text", ASKS)
def test_a_question_that_asks_to_confirm(text):
    assert asks_to_confirm(text) and asks_to_confirm(text.upper())
    assert not asks_to_confirm(text.replace("?", "").replace(" ", " x "))


@pytest.mark.parametrize("title", ["Sr", "Sra", "Dr", "Dra", "Prof"])
def test_a_title_ends_no_sentence(title):
    asks = f"Posso avisar a {title}. Lorn?"
    assert strip_confirmation_asks(f"Feito. {asks}") == "Feito."


@pytest.mark.parametrize("text", [f"Posso {v}?" for v in ("prosseguir", "seguir")]
                         + ["Posso enviar para continuar?"]
                         + [f"Confirma o envio de {d} mensagem?" for d in ("essa", "esta", "esse", "este")]
                         + [f"Posso enviar essa {n}?" for n in ("notificação", "mensagem", "recado", "envio",
                                                                "agendamento", "marcação")])
def test_a_question_about_what_is_pending(text):
    def cut(question):
        ctx = SimpleNamespace(metadata={rp.LINE_KEY: "ainda por enviar"},
                              superego_result=SimpleNamespace(response=f"Feito. {question}"))
        return rp.drop_confirmation_question(ctx, fold=fold, own_words=()), ctx.superego_result.response
    assert cut(text) == (True, "Feito.")
    assert cut("Posso enviar o convite?") == (False, "Feito. Posso enviar o convite?")


def test_why_a_proposal_was_not_shown():
    assert rp.REASONS == ("proactive", "persona_request", "unnamed", "swapped", "handoff")
