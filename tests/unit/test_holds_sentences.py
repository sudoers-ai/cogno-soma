"""``cogno_soma.holds``: families of sentences that look like a yes, or like a pick, and are neither.

Each class is a seeded generator over ONE family. In every one of them a doubt asks again: a wrong release does
something the contact did not confirm."""

from __future__ import annotations

import dataclasses
import itertools
import random
from types import SimpleNamespace

import pytest

from cogno_soma.holds import choice as c
from cogno_soma.holds import decision as d
from cogno_soma.holds import reproposal as r
from tests.unit._holds_kit import WORDS, call, fold, names_search, state, tokens
from tests.unit.test_holds_another_request import NAMED, PLAIN, RULED
from tests.unit.test_holds_another_request import HELD as KINDS
from tests.unit.test_holds_choice import by_rare_words, by_words

#: The argument that names a held call of each kind.
NAMED_BY = {"tell": "person", "bill": "client", "earn": "source", "erase": "name", "unbook": "who", "ping": "who"}


def held_for(kind, name):
    row = KINDS[kind]
    return call(kind, **{**row["arguments"], NAMED_BY[kind]: name})


def step(text, *held, rules=RULED, **facts):
    known = dict(fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)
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


class TestAYesAfterTwoQuestionsReleasesNothing:
    """The reply asks something else beside the proposal, and nobody knows which one a "sim" answers."""

    LINE = "Ainda falta confirmar: aviso para Ana Reis. Posso seguir?"
    OWN = ["Vou avisar a Ana Reis: chego às 9. Posso enviar?", "Posso mandar para a Ana Reis?", "Mando assim para a Ana Reis??",
           "Vou mandar para a Ana Reis: «{body}» Posso enviar?", "Para a Ana Reis:\n{body}\nPosso enviar?!", "¿Envío el aviso a Ana Reis?"]
    PLAIN = ["", "A aula custa 90.", "O salão abre às 9, de segunda a sexta.", "Está em https://example.com/a?day=3&room=2",
             "Entendi. Anotei aqui."]
    OTHER = ["Quer que eu mande o endereço também?", "Prefere de manhã ou à tarde?", "Você já é aluna？", "Seu nome é Bia❓",
             "Posso ajudar em algo mais ?", "¿Quieres la dirección?", "Would you like the address?", "Quer o link https://example.com/a?"]
    YES = ["sim", "ok", "pode", "👍", "sim, pode mandar", "claro, por favor", "sim, manda para a Ana Reis"]
    HELD = call("tell", person="Ana Reis", body="Oi! Você vem amanhã? E a Bia?")

    def said_yes(self, reply, line, yes, turn=4):
        """The turn that shows the proposal, and the answer to it: ``(what the contact reads, the state, the verdict)``."""
        ctx = SimpleNamespace(metadata={r.LINE_KEY: line} if line else {}, stop_reason="completed", needs_handoff=False)
        after = state(self.HELD)
        assert r.stamp(after, turn=turn)
        below = r.settle(ctx, reply, step_reply=reply, voiced=True, new_state=after, handoff_refused=False)
        assert r.trace_section(ctx.metadata.get(r.TRACE_KEY)) == (
            {"line": "added" if r.shown(after, turn=turn) else "unmarked"} if line else {})
        return r.place(reply, below), after, step(yes, self.HELD, reproposed=r.shown(after, turn=turn))

    def cells(self, seed, n, others):
        rnd = random.Random(seed)
        for _ in range(n):
            line = rnd.choice([self.LINE, ""])
            own = [] if line else [rnd.choice(self.OWN).format(body=self.HELD["arguments"]["body"])]
            parts = [rnd.choice(self.PLAIN), *own, *rnd.sample(self.OTHER, others)]
            rnd.shuffle(parts)
            yield rnd.choice([" ", "\n", "\n\n"]).join(filter(None, parts)), line, rnd.choice(self.YES)

    @pytest.mark.parametrize("others", [1, 2])
    def test_beside_another_question_the_yes_shows_it_again(self, others):
        for reply, line, yes in self.cells(21 + others, 700, others):
            read, after, verdict = self.said_yes(reply, line, yes)
            assert verdict == d.HOLD_CARRY and read == r.place(reply, line), (reply, yes)
            assert self.said_yes("", self.LINE, yes, turn=5)[2] == d.HOLD_RELEASE           # and alone it releases

    def test_with_no_other_question_the_yes_releases(self):
        for reply, line, yes in self.cells(23, 700, 0):
            assert self.said_yes(reply, line, yes)[2] == d.HOLD_RELEASE, (reply, yes)

    def test_a_question_of_the_held_text_is_not_one_more(self):
        text = "Para a Ana Reis: Oi!  Você vem\namanhã? E a Bia? Posso enviar?"
        assert not r.asks_something_else(text, held=[self.HELD], line="")
        assert r.asks_something_else(text, held=[], line="") and r.asks_something_else(text, held=[self.HELD], line=self.LINE)
        # Said by the voice, and not as what is held.
        assert r.asks_something_else("Posso enviar para a Ana? Quer o link?", held=[call("tell", body="Ana?")], line="")
        assert r.asks_something_else("Oi, você vem amanhã? Posso enviar?", held=[self.HELD], line="")
        assert not r.asks_something_else(None, held=[5, call("tell", body=5)], line=self.LINE)


class TestAStatementIsNotAYes:
    """"Isso é da Ana" says whose it is and "e agora?" asks what comes next. "Isso, é a Ana" is the yes."""

    LEADS = ["", "sim, ", "ok, ", "claro, ", "OK. ", "beleza, "]
    SAYS = ["{it} é {thing}", "{it} e {thing}", "{it} É {thing}", "{it} e\u0301 {thing}", "{it} já é {thing}", "{it} mesmo é {thing}",
            "{it} então é {thing}", "{it} agora é {thing}", "{it} tá {thing}", "agora é {thing}", "já é {thing}", "isso {of}"]
    THINGS = ["da Ana", "a Ana", "Ana Reis", "a mensagem da Ana", "para a Ana", "a mensagem", "o certo", "da mensagem", "de Ana Reis, obrigada",
              "a Ana mesmo"]
    NEXT = ["e agora", "e agora {thing}", "e agora, {thing}", "e agora sim", "e agora pode", "e agora pode mandar", "e então",
            "e então {thing}", "e já", "e já {thing}", "E AGORA", "então e agora"]
    ELSEWHERE = ["this is Ana's", "that is for Ana", "and now Ana", "and now", "eso es de Ana", "y ahora", "y ahora Ana"]
    #: The same words, and the yes.
    YES = ["isso, é a Ana", "isso. É a Ana Reis", "é isso", "é isso mesmo", "sim, é isso", "isso mesmo", "isso tá certo", "isso tá ok",
           "isso, pode mandar", "isso pode mandar", "isso e pode mandar", "agora sim", "isso, agora", "sim, agora", "ok, então", "sim, é a Ana",
           "isso mesmo, é a Ana", "sim, já", "já pode", "isso, a Ana", "sim, então pode mandar", "isso confirmo", "claro, isso mesmo"]

    def cells(self, seed, n):
        rnd = random.Random(seed)
        rows = [lead + says.format(it=it, thing=thing, of=thing if thing[0] == "d" else "do Ana") for lead in self.LEADS for says in self.SAYS
                for it in ("isso", "essa", "esse", "Isso") for thing in self.THINGS]
        rows += [lead + after.format(thing=thing) for lead in self.LEADS for after in self.NEXT for thing in self.THINGS]
        rows += [lead + says for lead in self.LEADS for says in self.ELSEWHERE]
        return rnd.sample(sorted(set(rows)), n)

    def test_a_statement_releases_nothing(self):
        assert [(text, kind) for text in self.cells(31, 900) for kind, held in KINDS.items() if releases(text, held)] == []

    def test_a_statement_is_no_bare_yes(self):
        assert [text for text in self.cells(32, 900) if d.is_bare_affirmative(text)] == []

    def test_the_yes_made_of_the_same_words_still_releases(self):
        assert [(text, kind) for text in self.YES for kind, held in KINDS.items() if not releases(text, held)] == []


class TestAYesBesideADisguisedNoOrAHedge:
    """A "não" in letters that are symbols is not read, so the "sim" beside it is no yes. Neither is "sim, 90%"."""

    #: Where each alphabet of symbols has its "A".
    ALPHABETS = {"circled": 0x24B6, "circled small": 0x24D0, "parenthesized": 0x249C, "squared": 0x1F130, "negative circled": 0x1F150,
                 "negative squared": 0x1F170, "regional": 0x1F1E6, "tag": 0xE0061}
    NO = ["nao", "no", "n", "nunca", "nem", "stop", "pare", "not"]
    YES = ["sim", "ok", "claro, pode mandar", "manda para a Ana", "sim, 90", "👍", "yes", "isso, a Ana Reis"]
    #: The held call has a 90, and none of these is that value.
    HEDGES = ["90%", "90 %", "90％", "90٪", "90‰", "~90", "~ 90", "≈90", "±90", "± 90", "<90", "> 90", "≤90", "90+", "90 +", "90~", "90*",
              "*90", "/90", "90/", "90-", "-90", "+90", "90 por cento", "90 percent", "uns 90", "90 e pouco", "quase 90", "90 talvez"]
    HELD = call("bill", client="Ana Reis", amount=90)

    def disguised(self, rnd):
        base, small = rnd.choice(list(self.ALPHABETS.items()))[1], "\u0303"
        word = "".join(chr(base + ord(ch) - ord("a")) for ch in rnd.choice(self.NO))
        return word[:2] + small + word[2:] if rnd.random() < 0.3 and len(word) > 1 else word

    def test_a_no_in_symbols_beside_a_yes_releases_nothing(self):
        rnd = random.Random(41)
        for _ in range(700):
            no, yes = self.disguised(rnd), rnd.choice(self.YES)
            for text in (f"{yes} {no}", f"{no}, {yes}", f"{yes}{no}", f"{yes}\n{no}!"):
                assert not releases(text, self.HELD) and not d.is_bare_affirmative(text), ascii(text)
                assert not d.says_yes_somewhere(text) and not d.restates_the_hold(text, [self.HELD], rules=RULED), ascii(text)
        for no in ("⠝⠁⠕", "№", "sim №", "\U0001f1f3\U0001f1f4", "n\u0363o"):
            assert not releases(f"sim {no}", self.HELD), ascii(no)

    def test_a_number_with_a_hedge_is_not_the_held_one(self):
        rnd = random.Random(42)
        rows = [(yes, hedge) for yes in ("sim", "ok", "claro", "pode", "sim, pode gerar", "manda para a Ana", "👍", "confirmo") for hedge in self.HEDGES]
        for yes, hedge in rnd.sample(rows, 200):
            for text in (f"{yes}, {hedge}", f"{hedge}, {yes}", f"{yes} {hedge}"):
                assert not releases(text, self.HELD), text

    def test_the_value_as_it_is_still_confirms(self):
        for text in ("sim, 90", "ok 90", "sim, $90", "sim (90)", "sim, 90!", "sim, 90. Pode gerar", "pode gerar, 90", "ok, 90 👍", "sim 💌",
                     "sim ✨", "sim 💯"):
            assert releases(text, self.HELD), text
        tenth = call("bill", client="Ana Reis", amount="10%")
        assert releases("sim, 10%", tenth) and releases("ok, 10 %", tenth) and releases("sim, 10", tenth)
        assert not releases("manda para a Sala 12%", held_for("tell", "Sala 12")) and releases("manda para a Sala 12", held_for("tell", "Sala 12"))


class TestTheWholeNameAndThenTheGoAhead:
    """"Sim, Ana Reis. Pode enviar" is a yes; "sim, a Ana Reis pode enviar" may have her do it."""

    YES = ["sim", "ok", "isso", "claro", "perfeito", "yes", "sim, manda", "isso mesmo"]
    WHO = ["Ana Reis", "a Ana Reis", "para a Ana Reis", "é a Ana Reis", "ANA REIS", "à Ana Reis"]
    BREAKS = [". ", ", ", "\n", "! ", "; ", " - ", ".\n\n", "... "]
    GO = ["Pode {}", "pode {}.", "PODE {}!", "pode {}, por favor", "pode {}, obrigada", "pode {} 👍"]
    VERBS = {"tell": ["enviar", "mandar"], "bill": ["enviar", "mandar", "gerar"], "earn": ["registrar", "lançar"], "erase": ["apagar"],
             "unbook": ["cancelar", "desmarcar"], "ping": []}

    def cells(self, seed, n, *parts):
        rnd = random.Random(seed)
        return [tuple(rnd.choice(part) for part in parts) for _ in range(n)]

    def test_a_sentence_of_its_own_is_the_contacts_go_ahead(self):
        verbs = sorted(set().union(*self.VERBS.values()))
        for yes, who, stop, go, verb in self.cells(51, 1200, self.YES[:-2], self.WHO[:2], self.BREAKS, self.GO, verbs):
            for kind, own in self.VERBS.items():
                text = f"{yes}, {who}{stop}{go.format(verb)}"
                assert releases(text, held_for(kind, "Ana Reis")) is (verb in own), (text, kind)
        for yes, who, stop, go in self.cells(54, 500, self.YES, self.WHO, self.BREAKS, self.GO):
            assert releases(f"{yes}, {who}{stop}{go.format('enviar')}", KINDS["tell"]), (yes, who, stop, go)

    def test_with_no_break_somebody_else_is_to_do_it(self):
        for yes, who, go, (kind, verbs) in self.cells(52, 600, self.YES, self.WHO, self.GO, list(self.VERBS.items())[:-1]):
            assert not releases(f"{yes}, {who} {go.format(verbs[0])}", held_for(kind, "Ana Reis")), (yes, who, go, kind)

    def test_another_name_another_verb_or_one_more_word_asks(self):
        rows = [(who, "pode enviar") for who in ("Ana", "a Reis", "Bia Lorn", "a mãe da Ana Reis", "e a Ana Reis", "com a Ana Reis", "Ana Reis e Bia",
                                                 "Ana Reis Lima")]
        rows += [("Ana Reis", go) for go in ("pode confirmar", "ela pode enviar", "confirma", "pode enviar amanhã", "pode enviar e avisar",
                                             "pode enviar para a Bia", "pode enviar 90%", "pode enviar por email", "pode enviar 🤔", "não pode enviar",
                                             "e agora pode enviar", "isso é dela, pode enviar", "pode enviar?")]
        for yes, (who, go), stop in self.cells(53, 700, self.YES, rows, self.BREAKS):
            assert not releases(f"{yes}, {who}{stop}{go}", KINDS["tell"]), (yes, who, stop, go)
        assert not releases("sim, Ana. Pode enviar", held_for("tell", "Mãe da Ana"))
        assert releases("sim, Mãe da Ana. Pode enviar", held_for("tell", "Mãe da Ana"))

    def test_a_tokenizer_that_splits_at_the_spaces(self):
        """It reads a mark with no word beside it as a word of its own."""
        spaces = dataclasses.replace(RULED, tokens=lambda text: [w.strip(".,;:!") or w for w in fold(text).split()])
        assert spaces.tokens(". Oi, Ana!") == [".", "oi", "ana"]
        assert [(text, kind) for kind, held in KINDS.items() for text in NAMED[kind] if not releases(text, held, rules=spaces)] == []
        for text in ("sim, Ana Reis. Confirmo", "sim, Ana Reis, obrigada", "Sim! Ana Reis!", "sim, para a Ana Reis, por favor", "sim, Ana Reis. Pode enviar"):
            assert releases(text, KINDS["tell"], rules=spaces), text
        for text in ("sim, Ana Reis. Bia", "sim, Ana Reis 👍 .", "sim - Ana Reis"):
            assert not releases(text, KINDS["tell"], rules=spaces), text


class TestAShortWordOfAnAnswer:
    """"Turma b" with no Turma B is not Turma A, "n é a 2" is a no, and "a 1" over an option called "A 1" may be the first."""

    POOL = ["Turma A", "Turma B", "Turma E", "Turma O", "Turma N", "Sala 1", "Sala 12", "A 1", "O 2", "Runo", "Bia Lorn", "A", "2", "Sala da Bia"]
    LEADS = ["", "a ", "o ", "é a ", "e a ", "eh a ", "sim, a ", "ok, ", "isso, é a ", "na ", "ah, a ", "la ", "es la "]
    NOES = ["n é a ", "n, a ", "n a ", "ñ é a ", "no, a ", "no a ", "no é a ", "No. A ", "nem a ", "não, a ", "nao é a ", "nunca a ", "N É A ", "sim n a ",
            "ⓝ a "]
    LABELS = ["a", "b", "c", "e", "é", "n", "o", "1", "2", "3", "12", "21", "ab", "b1", "segunda"]
    SEARCHES = (None, names_search({}), by_words, by_rare_words)

    def lists(self, rnd):
        return rnd.sample(self.POOL, rnd.choice((2, 2, 3, 4)))

    @staticmethod
    def right(names, room, label):
        """What this answer may pick: the option called that; or, for a number alone, the one that has it or the one in its place."""
        if room or label.isalpha() and label != "segunda":
            return {n for n in names if tokens(n) == [*filter(None, [room]), *tokens(label)]}
        has = {n for n in names if tokens(label)[0] in tokens(n)}
        has |= set(names[WORDS.ordinals.get(label, 99):][:1])
        return has if len(has) == 1 else set()

    def test_no_label_falls_back_to_another_option(self):
        rnd, picked = random.Random(61), 0
        for _ in range(12000):
            names, lead, room, label = self.lists(rnd), rnd.choice(self.LEADS), rnd.choice(["", "turma", "sala", "Turma"]), rnd.choice(self.LABELS)
            text = f"{lead}{room} {label}".strip() if room else lead + label
            for search in self.SEARCHES:
                got = c.chosen(text, names, words=WORDS, max_names=4, search_name=search)
                picked += bool(got)
                assert got == "" or {got} == self.right(names, room.lower(), label), (text, names, got)
        assert picked > 2000, picked

    def test_a_no_before_the_choice_is_a_no(self):
        rnd = random.Random(62)
        for _ in range(1500):
            names, lead = self.lists(rnd), rnd.choice(self.NOES)
            for body in ("1", "2", "segunda", "turma a", names[0], names[1]):
                for search in self.SEARCHES:
                    assert c.chosen(lead + body, names, words=WORDS, max_names=4, search_name=search) == "", (lead + body, names)

    def test_the_little_words_that_only_introduce_it(self):
        plain_names = ["Runo", "Bia Lorn", "Turma Azul", "Grupo Verde"]
        for lead in ("", "a ", "o ", "é a ", "e a ", "eh a ", "ok, ", "ok, a ", "na ", "ah, a ", "la ", "es la ", "do ", "da ", "é: ", "é na ", "a «"):
            for names in itertools.permutations(plain_names, 3):
                for word, at in (("1", 0), ("2", 1), ("terceira", 2)):
                    for search in self.SEARCHES:
                        assert c.chosen(lead + word, names, words=WORDS, max_names=4, search_name=search) == names[at], (lead + word, names)

    def test_a_label_that_is_no_option_is_asked_again(self):
        ask = dict(words=WORDS, max_names=4)
        for text in ("turma b", "a turma b", "Turma C", "turma e", "turma 2", "a 9"):
            for search in self.SEARCHES:
                assert c.asks_again(text, ["Turma A", "Runo"], search_name=search, **ask), text
        for text in ("n é a 2", "as 2", "os 2", "às 2", "x 2", "um 2", "pq a 2", "2 a", "a 2 né", "n 2", "no 2", "no segunda",
                     "na a 2", "no é 2"):
            assert c.chosen(text, ["Runo", "Bia Lorn"], **ask) == "" and not c.asks_again(text, ["Runo", "Bia Lorn"], **ask), text

    @pytest.mark.parametrize("text, names, got", [
        ("a 1", ["Runo", "A 1"], ""), ("A 1", ["A 1", "Runo"], "A 1"), ("a 3", ["Runo", "A 3"], "A 3"), ("a 1", ["Sala 1", "A 1"], ""),
        ("a", ["Runo", "A"], "A"), ("é a A", ["Runo", "A"], "A"), ("o", ["A", "O"], "O"), ("a 2", ["A", "Runo"], ""), ("a turma a", ["Turma A", "Runo"], "Turma A"),
        ("turma, a 2", ["Turma A", "Runo"], ""), ("a, turma", ["Turma B", "Runo"], ""), ("n é a turma", ["Turma N", "Runo"], ""),
        ("turma n", ["Turma N", "Runo"], "Turma N"), ("a sala 1", ["Runo", "Sala 1"], "Sala 1"), ("a sala da bia", ["Sala da Bia", "Runo"], "Sala da Bia"),
        ("no grupo verde", ["Grupo Verde", "Runo"], "Grupo Verde"), ("no, grupo verde", ["Grupo Verde", "Runo"], ""),
        ("os 2", ["Sala O", "Runo"], ""), ("a segunda turma", ["Segunda Turma", "Runo"], "Segunda Turma")], ids=repr)
    def test_names_made_of_little_words(self, text, names, got):
        assert c.chosen(text, names, words=WORDS, max_names=4, search_name=by_words) == got
