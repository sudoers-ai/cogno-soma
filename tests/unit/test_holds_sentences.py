"""``cogno_soma.holds``: families of sentences that look like a yes, or like a pick, and are neither.

Each class is a seeded generator over ONE family. In every one of them a doubt asks again: a wrong release does
something the contact did not confirm."""

from __future__ import annotations

import random

import pytest

from cogno_soma.holds import decision as d
from tests.unit._holds_kit import call, fold, state
from tests.unit.test_holds_another_request import NAMED, PLAIN, RULED
from tests.unit.test_holds_another_request import HELD as KINDS

#: The argument that names a held call of each kind.
NAMED_BY = {"tell": "person", "bill": "client", "earn": "source", "erase": "name", "unbook": "who", "ping": "who"}


def held_for(kind, name):
    row = KINDS[kind]
    return call(kind, **{**row["arguments"], NAMED_BY[kind]: name})


def step(text, *held, rules=RULED, **facts):
    known = dict(fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True)
    return d.decide_hold(state(*held), text, rules=rules, **{**known, **facts})


def releases(text, *held, **more):
    return step(text, *held, **more) == d.HOLD_RELEASE


def test_no_plain_yes_is_lost():
    """The other half of every class below."""
    lost = [(text, kind) for kind, held in KINDS.items() for text in [*PLAIN, *NAMED[kind]] if not releases(text, held)]
    assert lost == []


class TestANameSaidIsTheHeldOneFromItsFirstWord:
    """"Manda para a Ana" while the message is for "Mãe da Ana": Ana is somebody else."""

    LEADS = ["", "sim, ", "ok, ", "claro. ", "isso, ", "perfeito, ", "👍 "]
    ORDERS = {"tell": ["manda para {}", "pode mandar para {}", "manda a mensagem para {}", "envie o aviso para {}, por favor",
                       "sim, {}", "confirmo para {}", "ok, para {}", "manda, {}", "pode enviar a mensagem de {}"],
              "bill": ["manda para {}", "pode gerar para {}", "sim, {}", "pode gerar a de {}"],
              "erase": ["sim, {}", "pode apagar {}", "pode apagar a de {}"], "unbook": ["sim, {}", "pode cancelar {}"],
              "ping": ["sim, {}", "isso, a de {}"], "earn": ["sim, {}", "pode registrar {}", "pode registrar a de {}"]}
    #: A held name, what of it is somebody else, and what of it says who it is.
    NAMES = [("Mãe da Ana", ["Ana", "a Ana", "Ana mãe"], ["a mãe", "Mãe da Ana", "a mãe da Ana", "a MÃE DA ANA"]),
             ("Pai da Ana Reis", ["Ana", "Ana Reis", "a Reis", "Reis"], ["o pai", "o pai da Ana", "o pai da Ana Reis"]),
             ("Irmã do Bruno Lima", ["Bruno", "o Bruno", "Bruno Lima", "o Lima"], ["a irmã", "a irmã do Bruno"]),
             ("Esposa do Dr. Caio", ["Caio", "o Caio", "o Dr. Caio"], ["a esposa", "a esposa do Caio"]),
             ("Avó da Bia e do Caio", ["Bia", "a Bia", "o Caio"], ["a avó", "a avó da Bia"])]

    def cells(self, which, seed, n):
        rnd = random.Random(seed)
        rows = [(kind, lead + order.format(who), name) for kind, orders in self.ORDERS.items() for order in orders
                for lead in self.LEADS for name, *said in self.NAMES for who in said[which]
                if len(f"{lead}{order} {who}".split()) <= d.RESTATED_MAX_WORDS]
        return rnd.sample(rows, n)

    def test_a_name_inside_the_held_one_is_somebody_else(self):
        assert [cell for cell in self.cells(0, 11, 1500) if releases(cell[1], held_for(cell[0], cell[2]))] == []

    def test_the_held_name_from_its_first_word_is_the_held_one(self):
        """The same sentences. What they release is what they release over a name of one word."""
        gone = 0
        for kind, text, name in self.cells(1, 12, 1500):
            first = name.split()[0]
            short = text
            for of_it in sorted(dict((n, says) for n, _other, says in self.NAMES)[name], key=len, reverse=True):
                short = short.replace(of_it, "a " + first)
            got = releases(text, held_for(kind, name))
            assert got == releases(short, held_for(kind, first)), (kind, text, name)
            gone += got
        assert gone > 700, gone

    @pytest.mark.parametrize("name, yes, asks", [
        ("Ana Reis", ["a Ana", "Ana Reis", "a ana reis"], ["a Reis", "Reis Ana", "a Ana e a Reis"]),
        ("Turma Azul da Praia", ["a Turma Azul", "a turma", "a turma da praia"], ["a Praia", "a Azul", "a Azul da Praia"]),
        ("O Clube Azul", ["o clube", "O Clube Azul", "o clube azul"], ["o Azul"]),
        ("Segunda Turma", ["a segunda turma", "a turma"], ["a segunda"]),
        ("3 Amigos", ["os 3 amigos", "os amigos"], ["o 3"]), ("Grupo Aviso", ["o grupo", "o grupo aviso"], [])], ids=repr)
    def test_other_names(self, name, yes, asks):
        held = held_for("tell", name)
        assert [w for w in yes if not releases(f"manda para {w}", held)] == []
        assert [w for w in asks if releases(f"manda para {w}", held)] == []
        assert releases("manda o aviso", held) and releases("sim, pode mandar a mensagem", held)

    def test_a_record_is_named_by_any_word_of_its_description(self):
        """Nobody receives it, and "aula da Ana Reis" is no person."""
        assert releases("sim, a Ana", held_for("earn", "aula da Ana Reis"))
        assert releases("pode registrar a da Ana", held_for("earn", "Aula da Ana Reis"))
        relatives = """mãe pai filho filha irmão irmã avó avô tio tia primo prima neto neta sobrinho sobrinha esposo esposa marido mulher
            namorado namorada noivo noiva sogro sogra genro nora cunhado cunhada padrasto madrasta enteado enteada padrinho madrinha
            amigo amiga vizinho vizinha responsável mother father mom dad son daughter brother sister wife husband madre padre hijo
            hija hermano hermana abuelo abuela""".split()
        assert d._SOMEBODYS == {fold(w) for w in relatives}
        for word in relatives:
            held = held_for("earn", f"{word.title()} da Ana")
            assert not releases("sim, a Ana", held) and releases(f"sim, a {word}", held), word
