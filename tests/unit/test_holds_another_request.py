"""``cogno_soma.holds.decision``: a sentence made of the words of a yes that is another request.

Each class is written in the three languages and run over a held call of every kind. A wrong release does
something the contact did not confirm; asking again costs one message."""

from __future__ import annotations

import dataclasses
import itertools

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
                         proactive=False, asks_persona=False, other_target=False, reproposed=True)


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


def test_two_held_calls():
    both = [HELD["tell"], HELD["earn"]]
    assert step("sim, pode mandar", both) == step("ok", both) == d.HOLD_RELEASE
    for text in ("ok, a Ana confirma"):
        assert step(text, both) == d.HOLD_CARRY, text
