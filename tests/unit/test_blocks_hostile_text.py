"""No text a person wrote opens a piece of the prompt, through any public function of the package.

Every public function is in one of two lists here: the ones that WRITE a text somebody else had a
part in, each called with hostile values in every slot, and the ones that do not, with the reason.
A function that is in neither fails this file, so a new block cannot be left out of it.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import time
from dataclasses import replace
from datetime import date, datetime
from string import ascii_letters

import pytest

from cogno_anima import metakeys as mk
from cogno_anima.security.prompt_guard import FENCE_TAGS

from cogno_soma import blocks
from cogno_soma.blocks import (_guard, _text, arc, did_you_mean, environment, inventory, next_step, original,
                               split, waived)
from cogno_soma.config import TurnConfig
from tests.unit import _blocks_hostile as hostile
from tests.unit import _blocks_kit as kit
from tests.unit.test_blocks_discipline import ASK, KNOWN, _miss

SLUGS = frozenset({"x"})
LIMIT = 100_000


def _raw(value, limit):
    """The worst ``name_form`` a host can bring: it changes nothing."""
    return str(value)


#: The kit's wordings, and the same with each value at the very start of its sentence.
ENVIRONMENTS = (kit.ENVIRONMENT, replace(
    kit.ENVIRONMENT, persona="{name}", time="{zone} {time}", contact="{name} {role}",
    contact_by_reference="{role} {ref}", channel="{channel}", company="{name}"))
NEXTS = (kit.NEXT, replace(kit.NEXT, company="{subject}", schedule="{subject} then"))
ORIGINALS = (kit.ORIGINAL, replace(kit.ORIGINAL, shown="{message}"))
QUESTIONS = (kit.QUESTION, replace(kit.QUESTION, question="{options} {what}"))
WAIVEDS = (kit.WAIVED, replace(kit.WAIVED, shown="{request}"))
ASKS = tuple(replace(ASK, name_form=_raw, name_limit=LIMIT, max_name_chars=LIMIT,
                     max_asked_chars=LIMIT, wording=wording, search_name=None)
             for wording in (ASK.wording, replace(ASK.wording, offered="{options}", picked="{pick}")))


def _parts(block):
    return [str(block), *split.halves(block)]


def _state(t):
    return {"asked": {"area": 1}, "answered": {"crop": t}, "pending": t}


def _environment(t):
    for wording in ENVIRONMENTS:
        for by_reference in (True, False):
            yield environment.environment_block(
                persona_label=t, persona_id=t, day=date(2031, 5, 6), now=datetime(2031, 5, 6, 7, 8),
                tz_name=t, contact_label=t, contact_role=t, channel=t, lang="xx", company=t,
                contact_by_reference=by_reference, wording=wording, format_date=lambda d, lang: "a day",
                name_form=_raw, name_limit=LIMIT)


def _arc(t):
    stamp = arc.render_arc_stamp(_state(t), questions=kit.QUESTIONS, wording=kit.ARC)
    yield from _parts(stamp)
    yield from (arc.arc_voice_section(stamp, heading="Now", split=half) for half in (True, False))
    yield arc.arc_voice_section(t, heading="Now")


def _next_step(t):
    hooks = [next_step.Hook(kind, t) for kind in (next_step.HOOK_COMPANY, next_step.HOOK_SCHEDULE)]
    for wording in NEXTS:
        yield from _parts(next_step.next_step_block(hooks, wording=wording, name_form=_raw,
                                                    name_limit=LIMIT))


class _Offers:
    def free_tags_offered(self):
        return [("greeting", "")]


def _original(t):
    for wording in ORIGINALS:
        yield from _parts(original.original_message_block(_Offers(), t, wording=wording, limit=LIMIT))


def _waived(t):
    for wording in WAIVEDS:
        yield from _parts(waived.link_waived_block({"request": t}, wording=wording, limit=LIMIT))


def _judge_rule(t):
    cfg = TurnConfig(gen_backend=None, ego_backend=None, ego_prompt="", limits_prompt="Be brief.")
    yield waived.with_link_waived_rule(cfg, {waived.LINK_WAIVED_KEY: True}, rule=t).limits_prompt


def _question_text(t):
    for wording in QUESTIONS:
        yield did_you_mean.did_you_mean_text(t, [t, "b"], wording=wording)


def _ego_block(t):
    for ask in ASKS:
        for options, pick in (((t, "b"), t), ((t,), ""), (("b",), t)):
            yield from _parts(ask.ego_block(options, pick))


def _pending(t):
    metadata: dict = {}
    for ask in ASKS:
        yield ask.pending_ask((t, "b"))
        ask.stamp_pending_ask((t,), metadata)
    yield from metadata[mk.SCOPE_PENDING_REQUEST]


def _name_question(t):
    ask = replace(ASK, max_name_chars=LIMIT, max_asked_chars=LIMIT)
    for wording in QUESTIONS:
        got = ask.question([_miss(t, (t, "b"))], t, wording=wording)
        yield from got[:1] if got else ()
        yield ask.stamp_question(kit.turn("Ok.", text=t), [_miss(t, (t, "b"))], wording=wording)


def _by_the_door(t):
    for block in (split.Block(t, notes=t, data=t), split.as_data(t), t):
        for half in (True, False):
            metadata: dict = {}
            split.stamp(metadata, block, slug="x", slugs=SLUGS, split=half)
            yield from (metadata.get(key, "") for key in (mk.EGO_CONTEXT, mk.EGO_CONTEXT_UNTRUSTED))
    metadata = {}
    split.prepend(metadata, mk.EGO_CONTEXT, t, slug="x", slugs=SLUGS)
    yield metadata[mk.EGO_CONTEXT]


#: Function -> what it writes with ``t`` in every slot a person's text can reach.
WRITES = {
    "arc.arc_voice_section": _arc, "arc.render_arc_stamp": _arc,
    "did_you_mean.did_you_mean_text": _question_text,
    "discipline.NameQuestion.ego_block": _ego_block,
    "discipline.NameQuestion.pending_ask": _pending,
    "discipline.NameQuestion.question": _name_question,
    "discipline.NameQuestion.stamp_question": _name_question,
    "discipline.NameQuestion.stamp_pending_ask": _pending,
    "environment.environment_block": _environment,
    "next_step.next_step_block": _next_step,
    "original.original_message_block": _original,
    "split.as_data": lambda t: _parts(split.as_data(t)),
    "split.contact_entry": lambda t: [split.contact_entry(t, tag="WHO", limit=LIMIT)],
    "split.data_name": lambda t: [split.data_name(t, LIMIT)],
    "split.entry": lambda t: [split.entry("WHO", t)],
    "split.inline": lambda t: ["About " + split.inline(t, LIMIT, name_form=_raw)],
    "split.prepend": _by_the_door, "split.stamp": _by_the_door,
    "waived.link_waived_block": _waived, "waived.with_link_waived_rule": _judge_rule,
}

#: Function -> why no text of a person goes to a prompt out of it.
DOES_NOT = {
    "arc.asserted": "a yes or a no", "arc.fold_turn": "the state, which render_arc_stamp writes",
    "arc.ArcChecker.run": "a report of turns and of acts",
    "did_you_mean.closed_options": "the list a selector compares with",
    "did_you_mean.quotable": "the words, for did_you_mean_text",
    "did_you_mean.rendered": "the names, for did_you_mean_text",
    "did_you_mean.safe_asked": "the words, for did_you_mean_text",
    "did_you_mean.trace_entry": "counts",
    "discipline.NameQuestion.chosen": "one of the options it was given",
    "discipline.NameQuestion.offered": "the names, for the three that write them",
    "discipline.NameQuestion.pick": "the names, for question",
    "discipline.NameQuestion.safe_asked": "the words, for question",
    "discipline.NameQuestion.state_record": "the state, which offered reads",
    "discipline.NameQuestion.unmatched": "what the tool answered, for question",
    "discipline.trace_entry": "counts",
    "discipline.with_question": "a reply and a question already made, put together",
    "environment.date_anchor": "the day, and the host's words",
    "inventory.carrier_of": "a closed alphabet", "inventory.live_proposal_digests": "digests",
    "inventory.record": "a length", "inventory.trace_section": "slugs, lengths and digests",
    "inventory.unaccounted": "lengths",
    "next_step.company_candidates": "names, to be looked up",
    "next_step.detect_hooks": "the findings, which next_step_block writes",
    "original.conversation_tags_offered": "names of tags",
    "split.contact_by_reference": "a yes or a no",
    "split.context_text": "the carriers as they are, for a reader that looks a value up",
    "split.fits_inline": "a yes or a no", "split.halves": "the two halves of a block already made",
    "split.ref": "a tag of the host", "split.reference_leaks": "flags of the host",
    "waived.has_url": "a yes or a no", "waived.note": "two booleans",
    "waived.requester_turns_text": "what the contact wrote, for a reader that looks a value up",
    "waived.trace_section": "two booleans",
    "waived.LinkWaiver.answers_with_waiver": "a yes or a no",
    "waived.LinkWaiver.asked_record": "the state, which link_waived_block writes",
    "waived.LinkWaiver.asks_to_include_a_link": "a yes or a no",
    "waived.LinkWaiver.pending": "the state, which link_waived_block writes",
    "waived.LinkWaiver.reply_asks_for_a_link": "a yes or a no",
    "waived.LinkWaiver.says_already_has_it": "a yes or a no",
}


def _public_functions():
    for info in pkgutil.iter_modules(blocks.__path__):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"cogno_soma.blocks.{info.name}")
        for name in module.__all__:
            thing = getattr(module, name)
            if inspect.isfunction(thing):
                yield f"{info.name}.{name}"
            elif inspect.isclass(thing) and thing.__module__ == module.__name__ and not getattr(
                    thing, "_is_protocol", False):
                yield from (f"{info.name}.{name}.{method}" for method, f in vars(thing).items()
                            if inspect.isfunction(f) and not method.startswith("_"))


def test_every_public_function_is_classified():
    assert sorted(_public_functions()) == sorted([*WRITES, *DOES_NOT])


@pytest.mark.parametrize("writer", sorted({f.__name__: f for f in WRITES.values()
                                           if f.__name__ != "<lambda>"}.items())
                         + [(k, f) for k, f in sorted(WRITES.items()) if f.__name__ == "<lambda>"],
                         ids=lambda w: w[0].strip("_"))
def test_no_hostile_text_opens_a_piece_of_the_prompt(writer):
    escaped = [(found[0], text[:40]) for text in (*hostile.hostile_lines(), *hostile.hostile_tokens())
               for written in writer[1](text) if (found := hostile.opens(written))]
    assert not escaped, f"{len(escaped)} open one, such as {escaped[:3]}"


def _stacked(top, below, sep, **kw):
    metadata: dict = {}
    for text in (below, top):
        split.stamp(metadata, split.as_data(text, **kw), slug="x", slugs=SLUGS, sep=sep, **kw)
    return metadata


@pytest.mark.parametrize("sep", ["\n\n", "\n", " ", ""])
def test_two_blocks_open_nothing_across_their_border(sep):
    """Each half is harmless; the second one, below, would finish what the first one opens."""
    opened, crossed = [], 0
    for text in (*hostile.hostile_tokens(), *(f"a\n{header}" for header in hostile.HEADERS)):
        for at in range(1, len(text)):
            metadata = _stacked(text[:at], text[at:], sep)
            shown, rows = metadata[mk.EGO_CONTEXT_UNTRUSTED], metadata[inventory.CONTEXT_BLOCKS_KEY]
            assert sum(row["chars"] + row["joined"] for row in rows) == len(shown)
            opened += [(text[:at], text[at:])] if hostile.opens(shown) else []
            crossed += bool(hostile.opens(split.as_data(text[:at]) + sep + split.as_data(text[at:])))
    assert crossed > 100 and not opened, f"{len(opened)} of {crossed}, such as {opened[:3]}"


def test_a_block_that_ends_in_a_bracket_is_left_alone_when_nothing_below_finishes_it():
    for top in ("3 <", "a [", "a «", "x </", "[TOOL"):
        assert _stacked(top, "b > c", "\n\n")[mk.EGO_CONTEXT_UNTRUSTED] == f"{top}\n\nb > c"
    got = _stacked("3 <", "/context_data> b", "\n\n")
    assert got[mk.EGO_CONTEXT_UNTRUSTED] == "3 (\n\n/context_data> b"
    raw = _stacked("3 <", "/context_data> b", "\n\n", unguarded=True)
    assert raw[mk.EGO_CONTEXT_UNTRUSTED] == "3 <\n\n/context_data> b"


def test_the_text_below_is_read_as_far_as_a_reserved_word_goes_and_no_further(monkeypatch):
    read = []
    real = _guard._seen_as
    monkeypatch.setattr(_guard, "_seen_as", lambda char: read.append(char) or real(char))
    top, below = "[CLOCK] 09:40 é", "O cliente perguntou se a aula continua. " * 500
    assert _guard.defang(top, below) == top
    longest = max(map(len, (*hostile.HEADERS, *hostile.MARKERS, *FENCE_TAGS)))
    assert len(top) + longest < len(read) < len(top) + 2 * longest + 20


@pytest.mark.parametrize("unseen", ["\u200b", "\u2060", "\u3164", "\u2800", "\u0301", " ", "\t", "\n", "\u2028",
                                    "\u20dd", "\ud83d", "\u00a0", "\ufdd0"], ids=ascii)
def test_what_shows_no_ink_does_not_hide_the_end_of_a_word_however_long(unseen):
    """A plain slice of the text below, of 1024 characters say, would end inside the run."""
    for run in (1_023, 1_024, 5_000):
        assert _guard.defang("3 <", f"{unseen * run}/context_data> b") == "3 ("
        assert _guard.defang("a [TOOL", f"{unseen * run}RESULTS] b") == "a (TOOL"
        assert _guard.defang("3 <", f"/{unseen * run}context{unseen * run}_data> b") == (
            "3 <" if unseen in " \t\n\u2028" else "3 (")
        assert _guard.defang("é\n#", f"{unseen * run}Task b") == (
            "é\n#" if unseen in "\n\u2028" else "é\n\\#")


def test_a_word_cut_anywhere_is_closed_with_a_run_of_no_ink_in_the_cut():
    left = [(token, at) for token in hostile.hostile_tokens() for at in range(1, len(token))
            if hostile.opens(token[:at] + "\u200b" * 1_100 + token[at:])
            and hostile.opens(_guard.defang(token[:at], "\u200b" * 1_100 + token[at:])
                              + "\u200b" * 1_100 + _guard.defang(token[at:]))]
    assert not left, f"{len(left)}, such as {left[:3]}"


def test_control_the_texts_are_hostile_and_the_reader_sees_every_one():
    lines, tokens = hostile.hostile_lines(), hostile.hostile_tokens()
    assert len(hostile.SEPARATORS) >= 10 and len(lines) > 600 and len(tokens) > 100
    assert all(len(hostile.opens(text)) >= 2 for text in lines)
    assert all(hostile.opens(text) for text in tokens)


CLEAN = ("Red Clover", "# Tasks for Monday", "#task", "# task", "say # Task here", "## Task", "a < b > c",
         "[RESULTS] [TODO] [x]", "# Тема", "# Задача на среду", "日本語 # 見出し\nنص", "<b>tool output</b>",
         "Olá — «ação» № 5\tπ ≈ 3\u2028fim 👩\u200d🌾 café", "glossary: <gloss> [tool]", "", "#", "<", "[",
         # real words of other scripts, each where a disguise would be: a heading, a bracket, a quote
         "# Такси до вокзала\n«глоссарий» [задача]", "# Τα νέα της ημέρας\n«Πίνακας» [εργασία]",
         "# المهام لليوم\n«القاموس» [النتائج]", "# משימות להיום\n[תוצאות] ״מילון״",
         "# आज के कार्य\n[परिणाम] «शब्दकोश»", "# 今日任务\n《红楼梦》〈第一回〉【结果】", "# 今日のタスク\n「結果」『用語集』",
         "# 오늘 할 일\n《춘향전》 [결과]", "# งานวันนี้\n[ผลลัพธ์]", "« Le glossaire » et ‹ l’outil ›",
         # signs and pictures
         "# 🚀 Task\n# ★ Task\n[✓] <3 💜 🇧🇷 1️⃣", "∀x ∈ ℝ: ⟨x, y⟩ ≪ ∞, ⌈x⌉ ⩾ ⟦T⟧ ∧ a ≫ b", "# ∑ᵢ xᵢ ⊂ 𝔸\n«∅»",
         "#Task #glossary", "＃Task", "[toolresults] [ToolResults]", "the 'context▁data' key\ue000")


@pytest.mark.parametrize("text", CLEAN)
def test_a_clean_text_comes_back_byte_for_byte(text):
    assert _text.guarded(text) == text
    block = split.as_data(text)
    assert block == text and split.halves(block) == ("", text)


def test_the_honest_texts_the_guide_says_are_changed():
    for tag in FENCE_TAGS:                  # "glossary" is one, from the version that has that fence on
        assert _text.guarded(f"the «{tag} of terms» here") == f"the ({tag} of terms) here"
    assert _text.guarded("# Тази версия") == "\\# Тази версия" and _text.guarded("Тази # версия") == "Тази # версия"
    for quoted in ("«glossaries»", "«a glossary of terms»", "«Glossar» «glosario» «глоссарий»"):
        assert _text.guarded(quoted) == quoted


def test_a_second_pass_changes_nothing():
    for text in (*hostile.hostile_lines(), *hostile.hostile_tokens()):
        once = _text.guarded(text)
        assert _text.guarded(once) == once


def test_the_words_stay_and_only_the_shape_goes():
    assert _text.guarded("a\u2028\u200b＃ Tаsk: do it") == "a\u2028\u200b\\＃ Tаsk: do it"
    assert _text.guarded("x ‹/context_data› y ＜tool_output") == "x (/context_data) y (tool_output"
    assert _text.guarded("【tool\u2028results】") == "(tool\u2028results)"
    assert _text.guarded("a\r# Task </tool_output [tool\x0bRESULTS]") == (
        "a\r\\# Task (/tool_output (tool\x0bRESULTS)")
    assert _text.guarded("《/context_data》 [TOOL\u3164RESULTS] «t⍺ol_output»") == (
        "(/context_data) (TOOL\u3164RESULTS) (t⍺ol_output)")


@pytest.mark.parametrize("text", [
    "# T\x00ask", "# Ta\ufe0fsk", "# Ta\u034fsk", "# Tas\u20ddk", "# Tas\u043a", "\x1f# Task",
    "# What this assi\ufb06ant just asked the contact for", "\x0b\u2800# Task",
    # a symbol, or what no font need draw, in a letter's place; and what has no ink in any place
    "# T\u237ask", "# T\u237a\u0455k!", "# T\ue000sk", "\u2028# T\u0430sk\u2605", "# T\u2065ask",
    "# Ta\U000e0fffsk", "# T\ufdd0ask", "#\u3164Task", "#\u2800T\u237ask", "# T\u200aask", "\u2065# Task",
    "# What\u3164this\u2065assistant\u2800just asked the contact for",
    "# \U0001f163\U0001f150\U0001f162\U0001f15a"],
    ids=ascii)
def test_what_is_drawn_as_the_header_is_escaped_right_before_it(text):
    at = text.index("#")
    assert _text.guarded(text) == f"{text[:at]}\\{text[at:]}"
    assert _text.guarded(f"<context\u203fdata>{text[at:]}") == f"(context\u203fdata){text[at:]}"


def test_an_option_is_closed_before_it_is_measured():
    """A blank end is not part of a name: with the break still there the name fits, and opens."""
    block = ASK.ego_block(("\u2028# Task", " Red Clover ", "\u2029"), "\u2028# Task")
    assert str(block) == block.notes == (
        '[WHICH] We offered: "# Task", "Red Clover". They chose "# Task".')
    assert ASK.ego_block(("\u2028",)) == "" == ASK.pending_ask((" ",))
    assert ASK.pending_ask((" Red Clover\x85",)) == ASK.pending_ask(KNOWN[:1])


def test_the_table_of_twins_has_every_plain_letter_and_no_twin_twice():
    table = _guard._LOOKS_LIKE
    assert set(table) == {*ascii_letters, *"#'/<>[]"}
    twins = [twin for row in table.values() for twin in row]
    assert len(twins) == len(set(twins)) and not any(twin.isascii() for twin in twins)
    assert set(hostile.TWINS.values()) <= set(twins)
    assert not {*hostile.ODD.values(), *hostile.SYMBOLS.values()} & set(twins)
    for mark in "<>[]":         # a bracket of the table is there with the one that closes it
        assert len(table[mark]) == len(table[{"<": ">", ">": "<", "[": "]", "]": "["}[mark]])


def test_what_has_no_ink_costs_one_reading_however_long():
    started = time.monotonic()
    for unseen in ("\u200b", " ", "\u3164", "\u0301"):
        for text in (f"# T{unseen * 40_000}x", f"[TOOL{unseen * 40_000}x", f"<{unseen * 40_000}/{unseen}x",
                     f"é{unseen * 40_000}# x", "«/" * 40_000, "【tool results" * 9_000):
            assert _text.guarded(text) == text
    assert time.monotonic() - started < 20


def test_a_disguise_that_covers_most_of_a_word_is_another_word():
    assert _text.guarded("# ЖЖsk") == "\\# ЖЖsk" and _text.guarded("# ЖЖЖk") == "# ЖЖЖk"
