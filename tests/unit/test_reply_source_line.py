"""The line that names the document a reply came from, written by a rule and never by the model."""

from __future__ import annotations

import dataclasses
import logging
from types import SimpleNamespace

import pytest

from cogno_soma.reply import source_line as sl
from tests.unit._reply_fakes import Unreadable, broken, fold, read, turn

KEY = "_reads"
REPLY = "A queima começa às nove."
FACTS = sl.GuardFacts(readable=True, judge_approved=True, voiced=True, held=False, committed=False,
                      repaired=False)


def rule(facts=FACTS, **changes):
    return sl.SourceLine(**{
        "labels": {"pt": "Fonte: {title}", "en": "Source: {title}"}, "fallback_language": "en",
        "title_max": 40, "title_refused": lambda title: "@" in title,
        "affirms_send": lambda line, lang: "sent" in line,
        "promises_send": lambda line, lang: "will go" in line,
        "guards": lambda ctx: facts, "records_key": KEY, "tool": "ask_manual",
        "read_outcomes": ("hits", "nothing"), "fold": fold, **changes})


RULE = rule()


def shown(*documents, outcome="hits"):
    return SimpleNamespace(outcome=outcome, shown_documents=documents or (("d1", "Kiln guide"),))


def consulted(*records, calls=1, **more):
    ctx = turn(survived=[read("text", tool="ask_manual") for _ in range(calls)], said="x",
               reply=REPLY, **{KEY: list(records or [shown()])}, **more)
    ctx.stop_reason = "completed"
    return ctx


def decide(ctx=None, reply=REPLY, voiced=REPLY, proactive=False, language="pt-BR", use=RULE):
    return use.decide(ctx or consulted(), reply, voiced=voiced, proactive=proactive,
                      language=language)


def cite(ctx, enabled=True, wanted=True, use=RULE, **more):
    return use.cite(ctx, more.pop("reply", REPLY), voiced=REPLY, proactive=False, language="pt",
                    enabled=enabled, wanted=wanted)


# -- the decision ----------------------------------------------------------------------------------

def test_the_line_names_the_one_document_that_was_read():
    assert decide() == ("added", "Fonte: Kiln guide")
    assert decide(language="fr") == decide(language=None) == ("added", "Source: Kiln guide")
    ctx = consulted()
    ctx.stop_reason = ""
    assert decide(ctx)[0] == "added"
    assert decide(consulted(shown(), shown(("d1", "The guide"))))[1] == "Fonte: Kiln guide"


@pytest.mark.parametrize("ctx", [turn(), object(), turn(**{KEY: ()}), turn(**{KEY: []}),
                                 turn(**{KEY: "x"})], ids=["none", "no metadata", "tuple", "empty",
                                                           "text"])
def test_a_turn_that_read_no_document_has_no_outcome(ctx):
    assert decide(ctx) == ("", "") and cite(ctx) == ""
    assert sl.SOURCE_CITED_KEY not in getattr(ctx, "metadata", {})


def with_attribute(name, value, *records, **more):
    ctx = consulted(*records, **more)
    setattr(ctx, name, value)
    return ctx


def facts(**changes):
    return rule(dataclasses.replace(FACTS, **changes))


@pytest.mark.parametrize("reason,change", [
    ("nothing_shown", {"ctx": consulted(shown("ab", (1, 2), ("a",)))}),
    ("nothing_shown", {"ctx": consulted(SimpleNamespace(shown_documents="ab"))}),
    ("several", {"ctx": consulted(shown(("d1", "A"), ("d2", "A")))}),
    ("several", {"ctx": consulted(shown(("", "A")), shown(("", "B")))}),
    ("untitled", {"ctx": consulted(shown(("d1", " # ** ")))}),
    ("title_refused", {"ctx": consulted(shown(("d1", "ana@example.com")))}),
    ("title_refused", {"use": rule(title_refused=lambda title: None)}),
    ("proactive", {"proactive": True}), ("proactive", {"proactive": None}),
    ("scope_refusal", {"ctx": with_attribute("stop_reason", "scope_blocked")}),
    ("handoff", {"ctx": with_attribute("stop_reason", "human_handoff")}),
    ("handoff", {"ctx": with_attribute("needs_handoff", True)}),
    ("unreadable", {"use": facts(readable=False)}), ("unreadable", {"use": facts(readable=None)}),
    ("unreadable", {"use": rule(guards=broken)}),
    ("exhausted", {"use": facts(judge_approved=False)}),
    ("stop_reason", {"ctx": with_attribute("stop_reason", "timeout")}),
    ("swapped", {"voiced": "another"}), ("swapped", {"voiced": None}), ("swapped", {"voiced": 5}),
    ("swapped", {"reply": "", "voiced": ""}), ("swapped", {"reply": None}),
    ("not_voiced", {"use": facts(voiced=False)}), ("not_voiced", {"use": facts(voiced=None)}),
    ("held", {"use": facts(held=True)}), ("committed", {"use": facts(committed=True)}),
    ("net", {"use": facts(repaired=True)}),
    ("consulted", {"ctx": with_attribute("consult_result", object())}),
    ("discarded_read", {"ctx": consulted(calls=0)}),
    ("discarded_read", {"ctx": consulted(shown(), SimpleNamespace(outcome="nothing"))}),
    ("discarded_read", {"ctx": consulted(shown(outcome="failed"))}),
    ("negative", {"reply": "Não encontrei isso.", "voiced": "Não encontrei isso."}),
    ("title_reads_as_claim", {"ctx": consulted(shown(("d1", "Notes sent")))}),
    ("title_reads_as_claim", {"ctx": consulted(shown(("d1", "What will go")))}),
    ("title_reads_as_claim", {"use": rule(affirms_send=lambda line, lang: None)}),
    ("title_reads_as_claim", {"use": rule(promises_send=lambda line, lang: 0)}),
], ids=lambda value: value if isinstance(value, str) else "+".join(value))
def test_every_reason_to_leave_the_line_out(reason, change, caplog):
    caplog.set_level(logging.DEBUG)
    assert decide(**change) == (f"skipped:{reason}", "")
    assert sl.source_cited_of(f"skipped:{reason}") and "secret" not in caplog.text


def test_only_the_reads_of_the_attempt_that_stayed_count():
    first, second = shown(), SimpleNamespace(outcome="nothing")
    assert decide(consulted(first, second, calls=2))[0] == "added"
    failed = consulted(calls=1)
    failed.ego_result.steps[0].tool_calls[0].ok = False
    assert decide(failed)[0] == "skipped:discarded_read"
    other = consulted(calls=1)
    other.ego_result.steps[0].tool_calls[0].tool = "x"
    assert decide(other)[0] == "skipped:discarded_read"


@pytest.mark.parametrize("value,outcome", [(True, "added"), ("yes", "skipped:swapped"),
                                           (1, "skipped:swapped")], ids=repr)
def test_a_caller_without_the_reply_of_the_voice(value, outcome):
    assert decide(voiced=None, use=rule(trust_unknown_voice=value))[0] == outcome
    assert decide(voiced="x", use=rule(trust_unknown_voice=value))[0] == "skipped:swapped"


def test_a_reply_that_names_the_title_needs_no_line():
    said = "Segundo o KILN GUIDE, às nove."
    assert decide(reply=said, voiced=said) == ("already", "")
    assert RULE.names_title("the kiln guides", "Kiln guide") is False
    assert RULE.names_title(said, "!") is False


@pytest.mark.parametrize("reply,negative", [
    ("Não tenho essa informação.", True), ("Nenhum documento fala disso.", True),
    ("I couldn't find it.", True), ("There is no class.", True), ("No hay clases.", True),
    ("Não esqueça a peça.", False), ("Bring no more than two pieces.", False), (None, False),
], ids=str)
def test_a_reply_that_says_it_found_nothing(reply, negative):
    assert RULE.says_not_found(reply) is negative


# -- the switches ------------------------------------------------------------------------------------

@pytest.mark.parametrize("enabled,wanted,outcome,line", [
    (True, True, "added", "Fonte: Kiln guide"), (False, True, "would_add", ""),
    (None, True, "would_add", ""), ("1", True, "would_add", ""), (True, False, "disabled", ""),
    (True, None, "disabled", ""), (True, "yes", "disabled", ""), (False, False, "would_add", ""),
], ids=str)
def test_the_two_switches(enabled, wanted, outcome, line, caplog):
    caplog.set_level(logging.INFO)
    ctx = consulted()
    assert cite(ctx, enabled=enabled, wanted=wanted) == line
    assert ctx.metadata[sl.SOURCE_CITED_KEY] == outcome
    assert [r.getMessage() for r in caplog.records] == [f"source_line outcome={outcome}"]


def test_a_reason_is_stamped_whatever_the_switches_say():
    ctx = consulted(calls=0)
    assert cite(ctx, enabled=False, wanted=False) == ""
    assert ctx.metadata[sl.SOURCE_CITED_KEY] == "skipped:discarded_read"


@pytest.mark.parametrize("stamp,unset,wanted", [
    (True, False, True), (False, True, False), (None, True, True), ("no", True, True),
    (1, False, False), (None, 1, False)], ids=str)
def test_whether_the_persona_shows_it(stamp, unset, wanted):
    ctx = turn(**{sl.SOURCE_LINE_ENABLED_KEY: stamp})
    assert sl.line_wanted(ctx, when_unset=unset) is wanted
    assert sl.line_wanted(object(), when_unset=True) is True


OWN = REPLY + "\n\nFonte: outro guia"


def test_a_line_the_voice_wrote_leaves_when_the_persona_does_not_show_it():
    ctx = consulted()
    assert RULE.strip_if_disabled(ctx, OWN, enabled=True, wanted=False) == REPLY
    assert ctx.metadata[sl.SOURCE_CITED_KEY] == "disabled"
    assert cite(ctx) == "" and ctx.metadata[sl.SOURCE_CITED_KEY] == "disabled"


@pytest.mark.parametrize("ctx,reply,enabled,wanted", [
    (consulted(), OWN, True, True), (consulted(), OWN, False, False), (consulted(), OWN, "1", False),
    (consulted(), REPLY, True, False), (turn(), OWN, True, False), (object(), OWN, True, False),
    (consulted(), None, True, False), (turn(**{KEY: []}), OWN, True, False),
    (turn(**{KEY: "x"}), OWN, True, False),
], ids=["wanted", "shadow", "odd switch", "no line", "no read", "no metadata", "no reply",
        "empty", "text"])
def test_otherwise_the_reply_comes_back_as_it_is(ctx, reply, enabled, wanted):
    assert RULE.strip_if_disabled(ctx, reply, enabled=enabled, wanted=wanted) is reply
    assert sl.SOURCE_CITED_KEY not in getattr(ctx, "metadata", {})


# -- the title and the line --------------------------------------------------------------------------

@pytest.mark.parametrize("title,limit,form", [
    ("## *Kiln*  `guide`\n [v2]", 40, "Kiln guide (v2)"), ("_kiln_guide_ _", 40, "kiln_guide"),
    ("«Kiln» <b>", 40, '"Kiln" (b)'), ("k" * 12, 12, "k" * 12), ("k" * 13, 12, "k" * 11 + "…"),
    ("abc def ghi jkl", 13, "abc def ghi…"), (None, 5, ""), ("***", 5, ""),
], ids=str)
def test_the_title_as_a_person_reads_it(title, limit, form):
    assert sl.title_form(title, limit=limit) == form


@pytest.mark.parametrize("changes", [
    {"title_max": 0}, {"title_max": True}, {"fallback_language": "es"},
    {"labels": {"en": "Source"}}, {"labels": {"en": "{title}"}}, {"labels": {"en": " {title}"}},
    {"labels": {"en": "A {title} {title}"}}, {"labels": {"en": "Source:\n{title}"}},
], ids=str)
def test_a_rule_that_could_not_find_its_own_line_is_refused(changes):
    with pytest.raises(ValueError):
        rule(**changes)


LINE = "Fonte: Kiln guide"


@pytest.mark.parametrize("reply,closed,placed", [
    ("Oi. \n", "Oi. \n", f"Oi.\n\n{LINE}"), ("Oi.", "Oi.\n\nTudo certo?", f"Oi.\n\n{LINE}\n\nTudo certo?"),
    ("Oi.", "Outra.", f"Outra.\n\n{LINE}"), ("", "", LINE), ("", "Olá ", f"Olá\n\n{LINE}"),
], ids=str)
def test_where_the_line_goes(reply, closed, placed):
    assert sl.place(reply, LINE, closed) == placed
    assert sl.place(reply, "", closed) is closed
    assert RULE.line_in(placed) == LINE and RULE.carries_line(placed)


def test_the_last_line_of_that_form_is_taken_off():
    text = f"Source: A\n\nOi.\n\n{LINE}\n\nTudo certo?"
    assert RULE.without_line(text) == "Source: A\n\nOi.\n\nTudo certo?"
    assert RULE.without_line("Oi. Fonte: x") == "Oi. Fonte: x" and RULE.without_line(None) == ""
    assert RULE.line_in(None) == "" and not RULE.carries_line("Oi.\nFonte: x")


def test_the_stored_outcome_is_one_of_the_list():
    assert sl.source_cited_of("added") == "added"
    assert sl.source_cited_of("Kiln guide") == sl.source_cited_of(["added"]) == ""


# -- the conversation read again -----------------------------------------------------------------------

@dataclasses.dataclass
class Turn:
    turn_n: int
    response: object


class Store:
    kind = "memory"

    def __init__(self, turns, outcomes):
        self.turns, self.outcomes, self.asked = turns, outcomes, []

    async def load_turns(self, session_id, *, scope):
        self.asked.append(("turns", session_id, scope))
        return self.turns

    async def traces_for_session(self, session_id, *, scope):
        self.asked.append(("traces", session_id, scope))
        return [SimpleNamespace(turn_n=n, cited=c) for n, c in self.outcomes.items()]


@pytest.mark.asyncio
async def test_the_line_the_application_added_is_not_read_as_the_persons_words(caplog):
    turns = [Turn(1, f"Oi.\n\n{LINE}"), Turn(2, f"Oi.\n\n{LINE}"), Turn(3, "Oi."), Turn(4, None)]
    store = Store(turns, {1: "added", 2: "already", 3: "added", 4: "added"})
    view = RULE.voiced_turns(store, outcome_of=lambda row: row.cited)
    got = await view.load_turns("s", scope="a")
    assert [t.response for t in got] == ["Oi.", f"Oi.\n\n{LINE}", "Oi.", None]
    assert turns[0].response == f"Oi.\n\n{LINE}" and view.kind == "memory"
    assert store.asked == [("turns", "s", "a"), ("traces", "s", "a")]
    with pytest.raises(TypeError):
        await view.load_turns("s")
    plain = Store([Turn(3, "Oi.")], {})
    assert await RULE.voiced_turns(plain, outcome_of=broken).load_turns("s", scope="a") == plain.turns
    assert plain.asked == [("turns", "s", "a")]
    unread = await RULE.voiced_turns(store, outcome_of=broken).load_turns("s", scope="a")
    assert unread == turns and "source_line_voiced_view_failed error=RuntimeError" in caplog.text
    assert "secret" not in caplog.text


def test_a_turn_that_cannot_be_read_costs_no_reply():
    assert decide(Unreadable()) == ("skipped:unreadable", "")
