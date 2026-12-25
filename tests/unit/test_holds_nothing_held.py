"""``cogno_soma.holds.nothing_held``: a yes when nothing is held, and what it may do."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from cogno_soma.holds import nothing_held as n
from cogno_soma.holds.clock import NO_CLOCK
from tests.unit._holds_kit import RULES, WORDS, call, names_search

TEXTS = n.NothingHeldTexts({"pt": "Nada pendente.", "en": "Nothing pending."}, "en")
NONE = frozenset({"INTAKE"})
OWN = dict(persona_id="CLERK", live_hold=False, agent_opened=False, other_owner=False)
CLOCK = dict(now=1000.0, ttl_s=60, exempt_personas=NONE)


def boom(*_a, **_k):
    raise RuntimeError("no")


def turn(response="Posso enviar o aviso?", **more):
    ctx = dict(superego_result=NS(response=response, blocked=False), ego_result=None, turn_executions=[],
               metadata={}, stop_reason="needs_clarification")
    return NS(**{**ctx, **more})


# ── the net ───────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("reply", [
    "Posso enviar a mensagem?", "Confirme se posso seguir.", "Autoriza o envio?", "Confirme o agendamento.",
    "Quer que eu marque às 9?", "Queres que envie já?", "Gostaria que eu publicasse?", "Shall I send it?",
    "Please confirm that I may go on.", "Do you want me to book it?", "¿Puedo enviar el aviso?",
    "Confirma si puedo."])
def test_a_reply_that_asks_for_a_confirmation(reply):
    assert n.asks_to_confirm(reply)
    ctx = turn(reply)
    assert n.apply_nothing_held_net(ctx, texts=TEXTS, lang="pt-BR", exempt=False)
    assert ctx.superego_result.response == "Nada pendente."
    assert n.nothing_held_trace_section(ctx.metadata[n.NOTHING_HELD_TRACE_KEY]) == {
        "rule": n.RULE, "replaced": True}


@pytest.mark.parametrize("reply", ["Posso ajudar em algo mais?", "Está enviado.", "Qual é o nome?",
                                   "Can I help you?", "", None])
def test_a_reply_that_does_not(reply):
    ctx = turn(reply)
    assert not n.apply_nothing_held_net(ctx, texts=TEXTS, lang="pt", exempt=False)
    assert ctx.superego_result.response == reply and ctx.metadata == {}


@pytest.mark.parametrize("change", [
    dict(ego_result=NS()), dict(turn_executions=[1]), dict(superego_result=None),
    dict(superego_result=NS(response="Posso enviar?", blocked=True)),
    dict(metadata={n.AWAITING_CONFIRMATION_KEY: True}), dict(metadata={n.HOLD_CARRIED_KEY: True}),
    dict(metadata={"grounding_rewrite": "x"}), dict(metadata=5)],
    ids=["executor", "executions", "no-reply", "blocked", "held", "carried", "rewritten", "unreadable"])
def test_a_turn_the_net_leaves_alone(change):
    assert not n.apply_nothing_held_net(turn(**change), texts=TEXTS, lang="pt", exempt=False)


def test_an_exempt_turn_and_a_language_nobody_wrote():
    ctx = turn()
    assert not n.apply_nothing_held_net(ctx, texts=TEXTS, lang="pt", exempt=True)
    assert n.apply_nothing_held_net(ctx, texts=TEXTS, lang="fr", exempt=False)
    assert ctx.superego_result.response == "Nothing pending."
    assert TEXTS.text("") == TEXTS.text(None) == "Nothing pending."
    assert n.NothingHeldTexts({"en": "Nothing.", "no": "Ingenting."}, "en").text(None) == "Nothing."


@pytest.mark.parametrize("change", [dict(metadata=None), dict(superego_result=NS(response="Posso enviar?"))],
                         ids=["no-carrier", "says-nothing-of-a-block"])
def test_a_turn_that_records_less_is_still_corrected(change):
    ctx = turn(**change)
    assert n.apply_nothing_held_net(ctx, texts=TEXTS, lang="pt", exempt=False)
    assert ctx.superego_result.response == "Nada pendente."


@pytest.mark.parametrize("texts, lang", [({}, "pt"), ({"pt": "x"}, "en"), ({"pt": " "}, "pt"),
                                         ({"pt": "x", "en": None}, "pt")], ids=repr)
def test_texts_that_say_nothing_are_refused(texts, lang):
    with pytest.raises(ValueError):
        n.NothingHeldTexts(texts, lang)


def test_the_trace_of_the_net():
    for raw in ({"replaced": 1, "rule": n.RULE}, {"replaced": True, "rule": "x"}, None):
        assert n.nothing_held_trace_section(raw) == {}


def test_a_bare_yes_in_a_group():
    def yes(said="sim", held=False, previous="Está feito."):
        return n.group_yes_with_nothing_held(said=said, held_at_start=held, previous_reply=previous)
    assert yes() and yes(previous=None)
    assert not yes(held=True) and not yes(previous="Posso?") and not yes(said="sim, às 9")


# ── who may answer, for all of them ───────────────────────────────────────────────────────────

def answers(**own):
    """Every reader, over a record it would read, with the same guards."""
    kw = {**OWN, **own}
    base = {"persona": "CLERK", "at": 1000.0}
    held = call("post", room="?", body="oi")
    return [n.answers_text_proposal("sim", {**base, "writes": ["post"]}, rules=RULES, **kw),
            n.answers_read("sim", {**base, "read_tool": "look"}, **kw),
            n.service_choice_rearm("corte", {**base, "call": held}, items=[("s:1", "corte")], **kw)[1],
            n.group_choice_rearm("Sala Azul", {**base, "call": held, "names": ["Sala Azul"]},
                                 offered=["post"], words=WORDS, recipient_args={"post": "room"},
                                 max_names=9, **kw)[1]]


def test_the_record_is_read_by_its_persona():
    assert all(answers()) and all(answers(persona_id=" clerk "))
    assert not any(answers(persona_id="TUTOR")) and not any(answers(persona_id=None))


@pytest.mark.parametrize("guard", ["live_hold", "agent_opened", "other_owner"])
@pytest.mark.parametrize("value", [True, None, 0, "no"], ids=repr)
def test_only_false_reads_the_record(guard, value):
    assert not any(answers(**{guard: value}))


def test_no_record_is_answered():
    for rec in (None, {}, {"persona": ""}, 5):
        kw = {**OWN, "persona_id": ""}
        assert not n.answers_read("sim", rec, **kw)
        assert not n.answers_text_proposal("sim", rec, rules=RULES, **kw)
    assert n.service_choice_rearm("corte", None, items=ITEMS, **OWN) == ("", None)
    assert n.group_choice_rearm("Sala Azul", None, offered=["post"], words=WORDS, **OWN, **GROUP) == ("", None)
    assert not n.answers_read("sim", {"persona": "NONE"}, **{**OWN, "persona_id": None})


# ── who may leave one ─────────────────────────────────────────────────────────────────────────

def ego(draft="Shall I post it?", offered=("post", "look"), ran=(), pending=None):
    return NS(draft=draft, tools_offered=offered, tools_executed=ran, pending_confirmation=pending)


def ran(tool="look", mutating=False, ok=True, result=""):
    return NS(tool=tool, tool_mutating=mutating, ok=ok, result=result)


def leave(ctx, persona="clerk", awaiting=False, replaced=False, gated=("post", "other"), now=1000):
    kw = dict(persona_id=persona, awaiting=awaiting, replaced=replaced, exempt_personas=NONE, now=now)
    return (n.text_proposal_record(ctx, gated=gated, **kw), n.read_offer_record(ctx, **kw))


def test_a_turn_that_asked_leaves_both_facts():
    assert leave(turn(ego_result=ego(ran=[ran()]))) == (
        {"persona": "CLERK", "at": 1000.0, "writes": ["post"]},
        {"persona": "CLERK", "at": 1000.0, "read_tool": "look"})


@pytest.mark.parametrize("ctx, kw", [
    (dict(stop_reason="completed"), {}), (dict(response="Feito."), {}), (dict(ego_result=None), {}),
    (dict(ego_result=ego(ran=[ran()], pending=1)), {}), (dict(superego_result=None), {}),
    ({}, dict(awaiting=True)), ({}, dict(awaiting=None)), ({}, dict(replaced=True)), ({}, dict(replaced=0)),
    ({}, dict(persona="intake")), ({}, dict(persona="a b")), ({}, dict(persona=None)),
    ({}, dict(now=float("nan")))], ids=lambda v: repr(v)[:40])
def test_a_turn_that_leaves_neither(ctx, kw):
    assert leave(turn(**{"ego_result": ego(ran=[ran()]), **ctx}), **kw) == (None, None)


def test_what_only_a_text_proposal_needs():
    def left(draft="Shall I post it?", **kw):
        return leave(turn(ego_result=ego(draft)), **kw)[0]
    assert left() and not left("I looked.") and not left(None)
    assert not left(gated=None) and not left(gated=["other"]) and not left(gated=["Not A Name"])
    many = [f"w{i}" for i in range(12)]
    rec = n.text_proposal_record(turn(ego_result=ego(offered=many)), persona_id="CLERK", gated=many,
                                 awaiting=False, replaced=False, exempt_personas=NONE, now=1)
    assert rec["writes"] == sorted(many)[:n.TEXT_PROPOSAL_MAX_WRITES]
    assert left(gated=5) is None


def test_the_last_read_that_gave_nothing():
    def last(*rows):
        return n.empty_read_executed(ego(ran=rows))
    assert last(ran("a_read"), ran("b_read", ok=False, result="x"), ran("c_read", result="x")) == "b_read"
    assert last(ran("a_read"), ran("Bad Name")) == "a_read"
    assert last(ran(mutating=True)) == last(ran(mutating=None)) == last(ran("Bad Name")) == last() == ""
    assert n.empty_read_executed(None) == ""
    broken = turn(ego_result=NS(pending_confirmation=None, tools_executed=5, draft="x?"))
    assert leave(broken)[1] is None


def test_the_draft_ends_by_asking():
    assert n.draft_ends_asking("Post it? 🙂") and not n.draft_ends_asking("Post it? I will wait.")
    assert not n.draft_ends_asking("") and not n.draft_ends_asking(5)


def test_the_gated_writes_are_the_policys_word():
    class Policy:
        table = {"post": (True, True), "tell": (True, False), "look": (False, True), "itself": (True, False),
                 "Bad Name": (True, True)}

        def is_mutating(self, name):
            return self.table[name][0]

        def requires_confirmation(self, name):
            return self.table[name][1]

        def confirms_itself(self, name):
            return name == "itself"

        def tools_schema(self):
            return []

        async def execute(self, *a, **k):
            return None
    offered = ["post", "tell", "look", "itself", "unknown", "Bad Name", None]
    assert n.gated_writes(Policy(), offered) == {"post", "itself"}
    half = NS(is_mutating=lambda _name: True, requires_confirmation=lambda _name: True)
    assert n.gated_writes(half, offered) == frozenset()
    assert n.gated_writes(Policy(), None) == n.gated_writes(object(), offered) == frozenset()


# ── the records come back checked ─────────────────────────────────────────────────────────────

HELD = call("post", room="?", body="oi")
GROUP = dict(recipient_args={"post": "room"}, max_names=3)
READERS = {
    n.TEXT_PROPOSAL_STATE_KEY: ("pending_text_proposal", {"writes": ["post"]}, {},
                                [{"writes": []}, {"writes": ["A b"]}, {"writes": "post"}]),
    n.READ_OFFER_STATE_KEY: ("pending_read_offer", {"read_tool": "look"}, {}, [{"read_tool": 5}]),
    n.READ_FIRST_STATE_KEY: ("pending_read_first", {"read_tool": "look"}, {}, [{"read_tool": "A b"}]),
    n.SERVICE_CHOICE_STATE_KEY: (
        "pending_service_choice", {"call": HELD, "item_ids": ["service:cut"]}, {},
        [{"item_ids": []}, {"item_ids": "service:cut"}, {"item_ids": ["cut", 5]}, {"call": None},
         {"call": {"tool": "post"}}, {"call": {"tool": "A b", "arguments": {}}}]),
    n.GROUP_CHOICE_STATE_KEY: (
        "pending_group_choice", {"call": HELD, "names": ["Sala Azul"]}, GROUP,
        [{"names": []}, {"names": ["a", "b", "x", "y"]}, {"names": ["Sala Azul", "…"]}, {"call": call("tell")},
         {"call": 5}])}


@pytest.mark.parametrize("key", list(READERS))
def test_a_stored_record_is_checked(key):
    name, body, more, broken = READERS[key]
    read = getattr(n, name)
    rec = {"persona": "CLERK", "at": 1000.0, **body}

    def back(**change):
        return read({key: {**rec, **change}}, **{**CLOCK, **more})
    assert back() == rec and back(extra=1) == rec
    for change in ({"persona": "INTAKE"}, {"persona": "clerk"}, {"persona": None}, {"at": 900.0},
                   {"at": 1001.0}, {"at": True}, {"at": None}, *broken):
        assert back(**change) is None, change
    assert read({key: rec}, **{**CLOCK, **more, "now": 9e9, "ttl_s": NO_CLOCK}) == rec
    for state in (None, {}, {key: 5}, 5):
        assert read(state, **{**CLOCK, **more}) is None


def test_the_markers_become_records():
    def ctx(key, marker):
        return NS(metadata={key: marker})
    kw = dict(persona_id="clerk", exempt_personas=NONE, now=5)
    own = {"persona": "CLERK", "at": 5.0}
    assert n.read_first_record(ctx(n.READ_FIRST_MARKER_KEY, {"read_tool": "look"}), **kw) == {
        **own, "read_tool": "look"}
    assert n.service_choice_record(
        ctx(n.SERVICE_CHOICE_MARKER_KEY, {"call": HELD, "item_ids": ["service:cut", "x"]}), **kw) == {
        **own, "call": HELD, "item_ids": ["service:cut"]}
    assert n.group_choice_record(
        ctx(n.GROUP_CHOICE_MARKER_KEY, {"call": HELD, "names": ["Sala  Azul"]}), **kw, **GROUP) == {
        **own, "call": HELD, "names": ["Sala Azul"]}
    for marker in (None, 5, {}):
        assert n.read_first_record(ctx(n.READ_FIRST_MARKER_KEY, marker), **kw) is None
        assert n.service_choice_record(ctx(n.SERVICE_CHOICE_MARKER_KEY, marker), **kw) is None
        assert n.group_choice_record(ctx(n.GROUP_CHOICE_MARKER_KEY, marker), **kw, **GROUP) is None
    for marker in ({"call": HELD}, {"item_ids": ["service:cut"]}):
        assert n.service_choice_record(ctx(n.SERVICE_CHOICE_MARKER_KEY, marker), **kw) is None
    whole = ctx(n.SERVICE_CHOICE_MARKER_KEY, {"call": HELD, "item_ids": ["service:cut"]})
    assert n.service_choice_record(whole, **{**kw, "persona_id": "intake"}) is None
    ok = ctx(n.READ_FIRST_MARKER_KEY, {"read_tool": "look"})
    assert n.read_first_record(ok, **{**kw, "persona_id": "intake"}) is None
    assert n.read_first_record(NS(metadata=None), **kw) is None


# ── the answers ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, writes, expected", [
    ("sim", ["earn"], True), ("sim, pode registrar", ["earn"], True), ("sim, pode apagar", ["earn"], False),
    ("sim, pode apagar", ["earn", "erase"], True), ("não", ["earn"], False), ("sim?", ["earn"], False),
    ("sim, pode registrar", None, False), ("sim", None, True)])
def test_the_yes_to_a_text_proposal(text, writes, expected):
    rec = {"persona": "CLERK", "at": 1.0, "writes": writes}
    assert n.answers_text_proposal(text, rec, rules=RULES, **OWN) is expected


@pytest.mark.parametrize("text, expected", [("sim", True), ("yes", True), ("sí", True), ("pode mandar", True),
                                            ("sim, pode registrar", False), ("sim, na terça", False),
                                            ("não", False), ("", False)])
def test_the_yes_to_a_read(text, expected):
    assert n.answers_read(text, {"persona": "CLERK", "read_tool": "look"}, **OWN) is expected


ITEMS = [("service:cut", "corte"), ("service:wash", "lavagem")]


def test_a_catalog_item_is_picked():
    rec = {"persona": "CLERK", "at": 1.0, "call": HELD}

    def pick(text, items=ITEMS, rec=rec, **kw):
        return n.service_choice_rearm(text, rec, items=items, **OWN, **kw)
    assert pick("corte") == ("service:cut", HELD)
    for text in ("Corte!", "o corte", "corte 9", "corte?", "", "barba"):
        assert pick(text) == ("", None), text
    assert pick("corte", items=[*ITEMS, ("product:cut", "Corte")]) == ("", None)
    assert pick("corte", items=None) == ("", None)
    search = names_search({"o corte": "service:cut", "lava": "ask", "barba": "service:beard"})
    assert pick("O corte!", search_name=search) == ("service:cut", HELD)
    assert search.asked == [("o corte", ITEMS, "O corte!")]
    assert pick("lava", search_name=search) == pick("barba", search_name=search) == ("", None)
    assert pick("corte 9", search_name=search) == ("", None) and len(search.asked) == 3
    assert pick("corte", search_name=boom) == ("", None)
    assert pick("corte", rec={**rec, "call": {"tool": "post"}}) == ("", None)


def test_a_seed_is_one_held_call_and_the_names_it_showed():
    def seed(*held, tool="post", names=("Sala Azul", "Sala Verde"), **kw):
        return n.group_choice_seed(held, recipient_tool=tool, names=list(names), **{**GROUP, **kw})
    held = NS(tool="post", arguments={"room": "Azulejo", "body": "oi"})
    assert seed(held, NS(tool="tell", arguments={})) == {
        "call": call("post", room="Azulejo", body="oi"), "names": ["Sala Azul", "Sala Verde"]}
    assert seed(held, held) is None and seed() is None and seed(held, tool="tell") is None
    assert seed(NS(tool="tell", arguments={"person": "x"}), tool="tell") is None
    assert seed(held, names=[]) is None and seed(held, max_names=1) is None
    assert n.group_choice_seed(None, recipient_tool="post", names=["a"], **GROUP) is None


def test_a_destination_is_picked():
    rec = {"persona": "CLERK", "call": HELD, "names": ["Sala Azul", "Sala Verde"]}

    def pick(text, offered=("post",), rec=rec, **kw):
        return n.group_choice_rearm(text, rec, offered=offered, words=WORDS, **OWN, **{**GROUP, **kw})
    armed = call("post", room="Sala Verde", body="oi")
    assert pick("Sala Verde") == ("Sala Verde", armed) == pick("a segunda")
    assert HELD["arguments"]["room"] == "?"
    assert pick("Verde") == ("", None)
    assert pick("Verde", search_name=names_search({"Verde": "Sala Verde"})) == ("Sala Verde", armed)
    assert pick("Sala Verde", offered=None) == pick("Sala Verde", offered=["tell"]) == ("", None)
    assert pick("Sala Verde", recipient_args={}) == ("", None)
    assert pick("Sala Verde", rec={**rec, "names": None}) == ("", None)
    assert pick("Sala Verde", rec={**rec, "call": None}) == ("", None)


# ── the route and the trace ───────────────────────────────────────────────────────────────────

def test_the_first_fact_of_the_table_wins():
    table = ("mine", n.FACT_TEXT_PROPOSAL, n.FACT_READ_OFFER)

    def fact(**pending):
        return n.executor_route_fact(pending, table=table)
    assert fact(read_offer_without_hold=True, text_proposal_without_hold=True) == n.FACT_TEXT_PROPOSAL
    assert fact(mine=True, text_proposal_without_hold=True) == "mine"
    assert fact(mine=1) == fact(stranger=True) == fact() == ""
    assert n.executor_route_trace_section({"fact": "mine", "rerouted": 1}, table=table) == {
        "fact": "mine", "rerouted": False}
    assert n.executor_route_trace_section({"fact": "mine", "rerouted": True}, table=table)["rerouted"]
    assert n.executor_route_trace_section({"fact": ["mine"]}, table=frozenset(table)) == {}
    for raw in ({"fact": "stranger"}, {"fact": None}, {}, None):
        assert n.executor_route_trace_section(raw, table=table) == {}


def test_a_trace_block_has_closed_words_only():
    assert n.left_section({"left": True, "text": "x"}) == {"left": True}
    assert n.left_section({"left": 1}) == {} == n.left_section(None)
    assert n.outcome_section({"outcome": "armed", "text": "x"}, n.CHOICE_OUTCOMES) == {"outcome": "armed"}
    assert n.outcome_section({"outcome": ["armed"]}, frozenset(n.CHOICE_OUTCOMES)) == {}
    for raw in ({"outcome": "x"}, {"outcome": ["armed"]}, None):
        assert n.outcome_section(raw, n.CHOICE_OUTCOMES) == {}
