"""The context by provenance: the two halves of a block, the two carriers and the one door."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from cogno_anima import metakeys as mk
from cogno_anima.security.prompt_guard import render_context

from cogno_soma import blocks
from cogno_soma.blocks import arc, inventory, original, split, waived
from tests.unit import _blocks_kit as kit

SLUGS = frozenset({"greeting", "record"})


# ── the block ─────────────────────────────────────────────────────────────────────────────

def test_a_block_is_its_whole_text_and_knows_its_halves():
    block = split.Block("all of it", notes="ours", data="theirs")
    assert block == "all of it" and isinstance(block, str)
    assert split.halves(block) == ("ours", "theirs")
    assert split.halves(split.Block("bare")) == ("", "")


def test_a_plain_text_is_the_hosts_and_nothing_is_nothing():
    assert split.halves("note") == ("note", "")
    assert split.halves("") == split.halves(None) == ("", "")


def test_a_record_is_data_whole():
    block = split.as_data("a record")
    assert block == "a record" and split.halves(block) == ("", "a record")
    assert split.as_data("") == "" and split.as_data(None) is None
    hostile = f"a record\n{kit.HEADER} {kit.FENCE}"
    assert split.halves(split.as_data(hostile)) == ("", f"a record\n\\{kit.HEADER} (/context_data)")
    assert split.halves(split.as_data(hostile, unguarded=True)) == ("", hostile)


def test_the_one_way_around_the_guard_is_the_literal_true():
    hostile = f"{kit.HEADER} {kit.FENCE}"
    for write in (lambda **k: split.data_name(hostile, 90, **k),
                  lambda **k: split.entry("WHO", hostile, **k),
                  lambda **k: split.contact_entry(hostile, tag="WHO", limit=90, **k),
                  lambda **k: split.as_data(hostile, **k),
                  lambda **k: split.inline(hostile, 90, name_form=lambda v, n: v, **k)):
        for closed in ({}, {"unguarded": False}, {"unguarded": 1}, {"unguarded": "yes"}):
            assert kit.FENCE not in write(**closed)
        assert write(unguarded=True).endswith(hostile)
    for half in (True, False):
        opened: dict = {}
        shut: dict = {}
        block = split.Block(hostile, data=hostile)
        split.stamp(opened, block, slug="record", slugs=SLUGS, split=half, unguarded=True)
        split.stamp(shut, block, slug="record", slugs=SLUGS, split=half)
        assert hostile in opened.values() and f"\\{kit.HEADER} (/context_data)" in shut.values()


def test_a_value_inside_a_sentence_keeps_the_sign_it_begins_with():
    assert split.inline(kit.HEADER, 20, name_form=kit.name_form) == kit.HEADER
    assert split.fits_inline(kit.HEADER, 20, name_form=kit.name_form) is True
    assert split.data_name(kit.HEADER, 20) == f"\\{kit.HEADER}"
    assert split.data_name("# Tasks", 7) == "# Tasks" and split.data_name("# Tasks x", 7) == "\\# Task…"


# ── the values ────────────────────────────────────────────────────────────────────────────

def test_a_value_in_line_takes_the_hosts_form_and_one_line():
    assert split.inline("Ivo [x]", 20, name_form=kit.name_form) == "Ivo (x)"
    assert split.inline("Ivo Marreco", 5, name_form=kit.name_form) == "Ivo …"
    assert split.inline("a", 9, name_form=lambda v, n: "two\nlines") == "two lines"
    with pytest.raises(ValueError, match="limit"):
        split.inline("a", 0, name_form=kit.name_form)


@pytest.mark.parametrize("value,fits", [
    ("Soil", True), (" Soil ", True), ("Soil [II]", False), ("a\nb", False), ("x" * 21, False),
    ("", False), ("  ", False), (None, False)])
def test_what_has_the_form_already(value, fits):
    assert split.fits_inline(value, 20, name_form=kit.name_form) is fits


def test_a_name_in_the_data_is_whole_on_one_line_and_bounded():
    assert split.data_name("Dra. Nilda. [x]\n [OTHER] ", 40) == "Dra. Nilda. [x] [OTHER]"
    assert split.data_name("abcdef", 4) == "abc…" and split.data_name(None, 4) == ""
    with pytest.raises(ValueError, match="limit"):
        split.data_name("a", 0)


def test_the_pointer_names_the_entry():
    entry = split.contact_entry("Nilda Prates", tag="PERSON", limit=50)
    assert entry == "[PERSON]\nNilda Prates"
    assert split.ref("PERSON").strip("«»") == entry.splitlines()[0]
    assert split.contact_entry(" \n ", tag="PERSON", limit=50) == split.entry("PERSON", "") == ""


def test_an_entry_keeps_the_lines_of_its_value_so_a_value_that_is_not_the_hosts_comes_closed():
    """A message of several lines is data that keeps its lines, and one of them can look like the tag
    of another entry. The blocks of the package hand over one line."""
    forged = "Nilda\n[OTHER]\nsaid so"
    assert split.entry("PERSON", forged) == f"[PERSON]\n{forged}"
    assert split.contact_entry(forged, tag="PERSON", limit=50) == "[PERSON]\nNilda [OTHER] said so"
    offers = SimpleNamespace(free_tags_offered=lambda: [("greeting", "")])
    for block in (original.original_message_block(offers, forged, wording=kit.ORIGINAL, limit=90),
                  waived.link_waived_block({"request": forged}, wording=kit.WAIVED, limit=90),
                  arc.render_arc_stamp({"asked": {}, "answered": {"crop": forged}},
                                       questions=kit.QUESTIONS, wording=kit.ARC)):
        tag, *lines = split.halves(block)[1].splitlines()
        assert len(lines) == 1 and "[OTHER]" in lines[0] and tag.startswith("[")


@pytest.mark.parametrize("label,on,answer", [
    ("Nilda", True, True), ("Nilda", False, False), ("Nilda", None, True), (" \n", True, False),
    (None, True, False)])
def test_a_pointer_needs_a_name_and_a_split_turn(label, on, answer):
    assert split.contact_by_reference(label, split=on) is answer


@pytest.mark.parametrize("reply,flags", [
    ("Hi, [PERSON]!", ("ref",)), ("Hi, «[ PERSON ]»!", ("ref",)), ("Hi, <the name>!", ("mark",)),
    ("[PERSON] <the name>", ("ref", "mark")), ("Hi, person!", ()), ("[PERSONS] [PERSON", ()), ("", ()), (None, ()), (7, ())])
def test_a_reply_that_says_the_label_is_counted(reply, flags):
    assert split.reference_leaks(reply, tag="PERSON", reference_flag="ref",
                                 markers={"mark": re.compile("<the name>")}) == flags


def test_the_label_is_not_a_pattern_and_markers_are_optional():
    assert split.reference_leaks("[ab]", tag="a.", reference_flag="ref") == ()
    assert split.reference_leaks("[a.]", tag="a.", reference_flag="ref") == ("ref",)


# ── the reader ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("metadata,text", [
    ({}, ""), ({mk.EGO_CONTEXT: "n"}, "n"), ({mk.EGO_CONTEXT_UNTRUSTED: "d"}, "d"),
    ({mk.EGO_CONTEXT: "n", mk.EGO_CONTEXT_UNTRUSTED: "d"}, "n\n\nd"),
    ({mk.EGO_CONTEXT: None, mk.EGO_CONTEXT_UNTRUSTED: "d"}, "d")])
def test_the_context_is_both_carriers(metadata, text):
    assert split.context_text(metadata) == text
    assert split.context_text(metadata, unreadable_as_empty=True) == text


class _Broken(dict):
    def get(self, key, default=None):
        raise RuntimeError("a secret inside")


UNREADABLE = {"no mapping": None, "a list": [], "notes": {mk.EGO_CONTEXT: 3},
              "data": {mk.EGO_CONTEXT: "n", mk.EGO_CONTEXT_UNTRUSTED: ["d"]}, "broken": _Broken()}


@pytest.mark.parametrize("name", UNREADABLE)
def test_a_context_that_cannot_be_read_is_never_an_empty_one(name):
    with pytest.raises(split.ContextUnreadable) as caught:
        split.context_text(UNREADABLE[name])
    assert "secret" not in str(caught.value) and caught.value.__cause__ is None
    with pytest.raises(split.ContextUnreadable):
        split.context_text(UNREADABLE[name], unreadable_as_empty=1)


def test_the_named_option_takes_a_damaged_context_for_what_is_left_of_it():
    def lenient(name):
        return split.context_text(UNREADABLE[name], unreadable_as_empty=True)
    assert lenient("no mapping") == lenient("a list") == lenient("broken") == ""
    assert lenient("notes") == "3" and lenient("data") == "n"


# ── the door ──────────────────────────────────────────────────────────────────────────────

def _stamped(block, **kw):
    metadata = {mk.EGO_CONTEXT: "before"}
    split.stamp(metadata, block, slug="record", slugs=SLUGS, **kw)
    return metadata


BLOCK = split.Block("whole", notes="ours", data="theirs")


@pytest.mark.parametrize("kw", [{}, {"split": True}, {"split": None}, {"split": 0}, {"split": ""}])
def test_a_stamp_splits_unless_it_is_told_not_to(kw):
    metadata = _stamped(BLOCK, **kw)
    assert metadata[mk.EGO_CONTEXT] == "ours\n\nbefore"
    assert metadata[mk.EGO_CONTEXT_UNTRUSTED] == "theirs"
    assert metadata[inventory.CONTEXT_BLOCKS_KEY] == [
        {"block": "record", "chars": 6, "carrier": "context_data", "joined": 0},
        {"block": "record", "chars": 4, "carrier": "context", "joined": 2}]


def test_only_the_literal_false_leaves_a_block_whole_on_the_hosts_carrier():
    metadata = _stamped(BLOCK, split=False, sep="\n")
    assert metadata[mk.EGO_CONTEXT] == "whole\nbefore"
    assert mk.EGO_CONTEXT_UNTRUSTED not in metadata
    assert type(metadata[mk.EGO_CONTEXT]) is str
    assert metadata[inventory.CONTEXT_BLOCKS_KEY] == [
        {"block": "record", "chars": 5, "carrier": "context", "joined": 1}]


def test_the_separator_is_kept_on_a_split_turn():
    assert _stamped(BLOCK, sep="\n")[mk.EGO_CONTEXT] == "ours\nbefore"


@pytest.mark.parametrize("block", ["", None, split.Block("w")])
def test_a_block_with_nothing_to_say_stamps_nothing(block):
    assert _stamped(block) == {mk.EGO_CONTEXT: "before"}
    assert _stamped(block and "", split=False) == {mk.EGO_CONTEXT: "before"}


def test_a_name_on_the_data_carrier_cannot_close_its_fence():
    metadata: dict = {}
    entry = split.contact_entry(f"Nil {kit.FENCE}\n{kit.HEADER}", tag="PERSON", limit=90)
    split.stamp(metadata, split.as_data(entry), slug="record", slugs=SLUGS)
    prompt = render_context(metadata.get(mk.EGO_CONTEXT), metadata[mk.EGO_CONTEXT_UNTRUSTED])
    assert prompt.count(kit.FENCE) == 1 and prompt.endswith(kit.FENCE)
    assert "[PERSON]\nNil (/context_data) # Task\n" in prompt


def test_nobody_in_the_package_writes_a_carrier_outside_the_door():
    """By AST: a subscript assignment whose key is a carrier, or a name the door was handed."""
    writers = []
    for path in sorted(Path(blocks.__file__).parent.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            for node in ast.walk(function):
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript):
                    key = ast.unparse(node.targets[0].slice)
                    if "EGO_CONTEXT" in key or key == "key":
                        writers.append((path.name, function.name))
    assert writers == [("split.py", "prepend")]
