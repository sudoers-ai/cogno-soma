"""``cogno_soma.holds.decision``: a sentence made of the words of a yes that is another request.

Each class is written in the three languages and run over a held call of every kind. A wrong release does
something the contact did not confirm; asking again costs one message."""

from __future__ import annotations

import dataclasses
import itertools
import re

import pytest

from cogno_soma.holds import decision as d
from tests.unit._holds_kit import RULES, call, state

#: "email" is a noun of this deployment's proposals, and "client" is whom its charges go to.
RULED = dataclasses.replace(RULES, object_args={"bill": "client", "earn": "source", "erase": "name"},
                            message_nouns=("mensagem", "aviso", "email"))
HELD = {"tell": call("tell", person="Ana Reis", body="oi"), "bill": call("bill", client="Ana Reis", amount=90),
        "earn": call("earn", source="aula da Ana Reis", amount=90), "erase": call("erase", name="Ana Reis"),
        "unbook": call("unbook", who="Ana Reis"), "ping": call("ping", who="Ana Reis")}
DELIVERS = ("tell", "bill")
ACTION = {"bill": "gerar", "earn": "registrar", "erase": "apagar", "unbook": "cancelar"}


def step(text, held, rules=RULED):
    return d.decide_hold(state(*(held if isinstance(held, list) else [held])), text, rules=rules, fresh=True,
                         proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)


def released(text, rules=RULED):
    """The kinds of held call this message releases."""
    return [kind for kind, held in HELD.items() if step(text, held, rules) == d.HOLD_RELEASE]


# ── somebody else ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    *(f"{lead}{verb} com {who}" for lead in ("", "ok, ", "sim, pode ") for who in ("a Ana", "Ana Reis", "a mensagem")
      for verb in ("confirma", "confirme", "confirmar", "manda", "combinado", "vamos")),
    "sim, com a Ana", "pode registrar com a Ana", "pode apagar com a Ana", "pode gerar com a Ana",
    "confirm with Ana", "yes, with Ana", "ok, check with Ana", "confirma con Ana", "sí, con Ana", "ok, con la Ana"])
def test_with_somebody_is_not_a_yes(text):
    assert released(text) == [] and all(step(text, held) == d.HOLD_CARRY for held in HELD.values())


@pytest.mark.parametrize("lead", ["", "ok, ", "ok, a ", "sim, a ", "claro, essa ", "isso, a mensagem a ", "manda, a ", "yes, "])
def test_a_name_before_a_verb_is_somebody_else(lead):
    verbs = [w for w in sorted(d.AFFIRMATIVE_WORDS) if w in """confirma confirmar confirmado confirmada pode tá ta aceita
        aceitar autoriza autorizado bora confirme fechou manda prossegue prossiga siga vamos""".split()]
    for name, verb in itertools.product(("Ana", "Ana Reis"), [
            *verbs, "envie", "pode mandar", "pode confirmar", "já confirma", "vai confirmar", "ser", "está", "confirms",
            "will confirm", "confirma ella", "manda a mensagem", *(f"pode {v}" for v in ACTION.values() if v != "cancelar")]):
        assert released(f"{lead}{name} {verb}") == [], (name, verb)
    assert len(verbs) == 19 and released("sim, a Ana pode cancelar") == []


# ── a destination ─────────────────────────────────────────────────────────────────────────────

DESTINATIONS = ["manda para a Ana", "sim, manda para a Ana Reis", "pode mandar para a Ana", "ok, pode enviar pra Ana",
                "pode mandar para a Ana, por favor", "sim, para a Ana", "manda à Ana", "manda ao Ana Reis", "ok, manda a Ana",
                "confirma para a Ana", "manda agora para a Ana", "manda para a Ana, confirmo"]


@pytest.mark.parametrize("text", DESTINATIONS)
def test_a_destination_is_the_yes_to_what_goes_there(text):
    assert released(text) == list(DELIVERS)
    assert step(text, call("tell", person="Bia Lorn", body="oi")) == d.HOLD_CARRY
    # Named by something that is not whom it goes to, or by an argument nobody said that of.
    about = dataclasses.replace(RULED, object_args={"tell": "title"})
    assert step(text, call("tell", person="Bia Lorn", title="Ana Reis", body="oi"), about) == d.HOLD_CARRY
    assert step(text, call("bill", item="aula da Ana Reis", amount=90), about) == d.HOLD_CARRY


@pytest.mark.parametrize("text", ["send it to Ana", "yes, to Ana", "ok, send Ana", "sí, para Ana", "envía a Ana", "ok, para la Ana"])
def test_a_destination_in_another_language_asks(text):
    assert set(released(text)) <= set(DELIVERS)


# ── another channel, a reason, a while ────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    *(f"{lead} por {what}" for lead in ("manda", "sim, pode mandar", "ok", "envie a mensagem", "manda para a Ana")
      for what in ("email", "mensagem", "aviso", "isso", "agora", "certo", "WhatsApp")),
    "sim, por", "por confirmar, ok", "send it by email", "yes, by email", "ok via email", "sí, por email", "manda via email"])
def test_por_is_only_that_of_por_favor(text):
    assert released(text) == [] and not d.is_bare_affirmative(text)
    assert not any(d.restates_the_hold(text, [held], rules=RULED) for held in HELD.values())
    assert released("manda, por favor") == released("por favor, pode mandar") == list(HELD)
    assert released("manda o email, por favor") == ["tell"]


# ── thanks, and in a while ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["obrigada 🙏", "🙏 obrigado", "Obrigada! 🙏🏽", "obrigado 👍", "por favor, obrigada 🙏", "thank you 🙏",
                                  "thanks 👍", "gracias 🙏", "muito obrigada 🙏", "valeu 🙏"])
def test_a_thank_you_is_not_a_yes(text):
    assert released(text) == [] and not d.is_bare_affirmative(text)
    assert released("ok, obrigada 🙏") == released("🙏") == released("sim, obrigado") == list(HELD)


@pytest.mark.parametrize("text", [
    *(f"{lead}{later}" for lead in ("", "ok, ", "sim, ", "claro, ") for later in (
        "já já", "ja ja", "já-já", "já, já", "JÁ JÁ", "ja\u0301 ja\u0301", "jajá", "daqui a pouco", "mais tarde", "depois",
        "in a bit", "in a while", "later", "ahorita", "en un rato", "luego", "já já mando", "já já confirmo",
        "já confirmo", "ja\u0301 confirmo", "já aceito", "já autorizo", "já vamos", "já combinado")),
    "já já manda", "manda a mensagem já já", "já, pode mandar, já", "sim, manda para a Ana já já"])
def test_in_a_while_is_not_now(text):
    assert released(text) == [] and not d.is_bare_affirmative(text)
    assert not any(d.restates_the_hold(text, [held], rules=RULED) for held in HELD.values())
    assert released("sim, já") == released("já pode mandar") == released("já manda") == list(HELD)


@pytest.mark.parametrize("mark", ["\U0001fae4", "😐", "😶", "🙃", "🧐", "😵‍💫", "🔜", "\U0001fae3", "🙂‍↔️"], ids=ascii)
def test_a_face_that_hesitates_is_no_yes(mark):
    assert released(f"sim {mark}") == released(f"{mark} ok") == released(f"manda para a Ana {mark}") == []


# ── the words of a yes that belong to another request ─────────────────────────────────────────

@pytest.mark.parametrize("text, kinds", [
    # The verb is not the one of what is held.
    ("manda essa", ["tell"]), ("manda isso", ["tell", "bill"]), ("sim, pode enviar isso", ["tell", "bill"]), ("envie para a Ana", ["tell"]), ("confirma a Ana", []),
    ("pode confirmar a Ana", []), ("pode fazer a Ana", []), ("autoriza a Ana", []), ("vamos para a Ana", []), ("bora, a Ana", []),
    ("siga para a Ana", []), ("fechou a Ana", []), ("aceita a Ana", []), ("pode seguir para a Ana", []), ("combinado, a Ana", []),
    ("confirmada a Ana", []), ("vamos à aula", []), ("sim, pode registrar, manda", []), ("sim, pode registrar para a Ana", []),
    ("manda, sim, a Ana", ["tell", "bill"]), ("autorizo a mensagem para a Ana", ["tell"]), ("pode ser para a Ana", ["tell", "bill"]),
    # Somebody else does it, or one more thing.
    ("manda confirmar", []), ("vamos confirmar", []), ("pode mandar confirmar", []), ("ok, a mensagem confirma", []),
    ("ok, essa confirma", []), ("sim, e a Ana", []), ("ok, e para a Ana", []), ("sim, e a mensagem", []), ("ok, agora a Ana", []),
    ("sim, já a Ana", []), ("agora para a Ana, ok", []),
    # Another one.
    ("manda o certo", []), ("manda a confirmada", []), ("sim, o combinado", []), ("manda o mesmo", []), ("sim, manda o mesmo para a Ana", []),
    # The same words, and the yes.
    ("sim, é a Ana", list(HELD)), ("SIM, É A ANA", list(HELD)), ("sim, e\u0301 a Ana", list(HELD)), ("isso mesmo, a Ana", list(HELD)),
    ("sim, a mensagem pode mandar", ["tell"]), ("manda a mensagem, combinado", ["tell"]), ("manda a mensagem, fechou", ["tell"]),
    ("sim, manda essa mensagem para a Ana, obrigada", ["tell"]), ("ok, confirmar", list(HELD)),
    ("manda, confirmar", list(HELD)), ("sim, já. Confirmo", list(HELD)), ("sim, manda essa mesmo", ["tell"]),
    ("confirmo a mensagem da Ana", ["tell"]), ("aceita a mensagem da Ana", ["tell"]), ("pode confirmar", list(HELD)),
    ("sim, pode registrar a aula da Ana, por favor", ["earn"]), ("pode apagar a Ana", ["erase"]), ("sim, pode gerar para a Ana", ["bill"]),
    ("pode cancelar a Ana", ["unbook"]), ("pode cancelar essa", ["unbook"])], ids=lambda v: v if isinstance(v, str) else "")
def test_whose_words_they_are(text, kinds):
    assert released(text) == kinds


#: One word of each part a word plays, and the held name.
WORDS = """sim isso pode manda mandar envie confirma confirmar confirmo confirmado vamos {act} a para com e é por favor já agora
    essa ana mensagem obrigada mesmo""".split()
OBJECT = r"(?:(?:a|para|essa) )*(?:ana|mensagem|essa)\b"
VERB = r"(?:pode|manda|mandar|envie|confirma|confirmar|confirmado|vamos)"


def another_request(text: str, kind: str) -> bool:
    """The rule once more, over the sentence and not over its parts: what makes it another request."""
    act, delivers = ACTION.get(kind, "gerar"), kind in DELIVERS
    has = lambda pattern: re.search(rf"(?<!\S)(?:{pattern})(?!\S)", text)      # noqa: E731
    own = rf"pode {act}"
    if (has("com") or has("por(?! favor)") or has(r"já.* já") or has("e (?:a|para|ana|essa|mensagem)")
            or has("já (?:confirm\\S*|vamos|isso)") or has("(?:a|para) (?:sim|isso|pode|manda|confirm\\S*|vamos|mesmo)")
            or has("(?:manda|mandar|confirma|vamos) confirmar")):
        return True
    if has(rf"ana .*?(?:{VERB}|{act}|é|essa)") or has("ana confirmo") and not delivers:
        return True
    if has("para") and not delivers:
        return True
    last = [m.group() for m in re.finditer(rf"(?<!\S)(?:pode {act}|{VERB}|confirmo)(?!\S)", text.partition("ana")[0])]
    if has("ana") and last and not delivers and last[-1] != own:
        return True
    if not delivers and (has("(?:manda|mandar) isso") or has("(?:manda|mandar|envie)") and (has("ana") or has(own))):
        return True
    if has("ana") and last and not has("(?:mensagem|essa) .*ana"):
        if last[-1] in ("vamos", "confirmado") or last[-1].startswith("confirm") and not has("para (?:a )*ana"):
            return True
    return not has("(?:sim|ok|isso|pode|manda|envie|confirm\\S*|vamos)")


def test_no_sentence_made_only_of_the_words_of_a_yes_does_something_else():
    """Every sentence of one to three of those words, over every kind, and none of them releases as
    another request. The plain yeses among them all release."""
    cells = wrong = gone = 0
    for kind in ("tell", "bill", "erase"):
        held = HELD[kind]
        words = [w.format(act=ACTION.get(kind, "gerar")) for w in WORDS]
        for text in (" ".join(ws) for n in (1, 2, 3) for ws in itertools.product(words, repeat=n)):
            got = step(text, held) == d.HOLD_RELEASE
            cells, gone, wrong = cells + 1, gone + got, wrong + (got and another_request(text, kind))
            assert not (got and another_request(text, kind)), (text, kind)
    assert (cells, wrong) == (3 * (26 + 26 ** 2 + 26 ** 3), 0) and gone > 1000, gone


YES = ["sim", "ok", "claro", "isso", "certo", "beleza", "perfeito", "yes", "tá"]
PLAIN = [*sorted(d.AFFIRMATIVE_WORDS), *d.AFFIRMATIVE_EMOJI, "sí", "yes, go ahead", "sí, adelante", "isso mesmo", "pode ser", "ta certo",
         *(f"{y}, {tail}" for y in YES for tail in (
             "obrigada", "por favor", "pode", "pode mandar", "pode confirmar", "confirmo", "manda", "pode ser", "confirmado", "já",
             "pode fazer, por favor", "então", "👍", "🙏", "pode seguir", "fechado", "vamos", "a Ana", "Ana Reis", "é a Ana"))]
NAMED = {
    "tell": ["manda a mensagem", "envie o aviso", "pode mandar a mensagem para a Ana", "manda para a Ana Reis, por favor",
             "sim, pode enviar o aviso à Ana, obrigado", "confirmo a mensagem para a Ana", "sim, a mensagem da Ana", "manda essa mensagem"],
    "bill": ["sim, pode gerar", "pode gerar para a Ana", "ok, manda para a Ana", "claro, pode gerar a da Ana Reis"],
    "earn": ["pode registrar", "sim, pode lançar", "ok, pode registrar a aula", "sim, a aula da Ana", "pode registrar 90"],
    "erase": ["pode apagar, por favor", "sim, pode apagar a Ana Reis", "ok, pode apagar, obrigada"],
    "unbook": ["pode cancelar", "sim, pode desmarcar", "ok, pode cancelar a da Ana", "claro, pode cancelar, por favor"], "ping": []}


@pytest.mark.parametrize("kind", list(HELD))
def test_a_plain_yes_still_releases(kind):
    assert [text for text in [*PLAIN, *NAMED[kind]] if step(text, HELD[kind]) != d.HOLD_RELEASE] == []
    assert len(PLAIN) == 233


def test_two_held_calls():
    both = [HELD["tell"], HELD["earn"]]
    assert step("sim, pode mandar", both) == step("ok", both) == d.HOLD_RELEASE
    for text in ("manda isso", "sim, manda para a Ana", "sim, pode mandar essa", "ok, a Ana confirma", "ok, já já", "manda por email"):
        assert step(text, both) == d.HOLD_CARRY, text
    assert step("manda isso", [HELD["tell"], HELD["bill"]]) == d.HOLD_RELEASE
