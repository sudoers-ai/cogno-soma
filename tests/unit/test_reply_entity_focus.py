"""The record the conversation is about."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cogno_soma.reply import entity_focus as ef


def call(result, tool="open_studio", ok=True):
    return SimpleNamespace(tool=tool, ok=ok, result=result)


def focus(*calls, tools=("open_studio", "find_studio"), **more):
    return ef.focus_from_executions(calls, tools=tools, id_key="studio_id", name_key="label", **more)


ONE = "{'studio_id': 's-1', 'label': 'Barro Azul', 'rent': 10}"


def test_the_last_record_a_tool_returned_is_the_focus():
    assert focus(call(ONE)) == {"studio_id": "s-1", "name": "Barro Azul"}
    assert focus(call(ONE), call({"studio_id": " s-2 "}, tool="find_studio")) == {
        "studio_id": "s-2", "name": ""}
    assert focus(call(ONE), tools="open_studio")["studio_id"] == "s-1"
    assert focus(call(ONE, tool="open"), tools="open_studio") is None
    assert focus(SimpleNamespace(tool="open_studio", result=ONE)) is None


@pytest.mark.parametrize("odd", [
    call(ONE, tool="list_studios"), call(ONE, ok=False), call(ONE, ok="yes"), call("Which one?"),
    call(None), call("{'studio_id': ''}"), call("{'label': 'x'}"), call("{'studio_id': open('x')}"),
    call("{'studio_id': "), call("{1, 2}"), call("{[]: 1}"), call(ONE + " " * 9 + "#" * 65_536),
], ids=["listing", "failed", "odd ok", "prose", "none", "blank id", "no id", "code", "cut", "set",
        "unhashable", "too long"])
def test_anything_else_moves_nothing(odd):
    assert focus(odd) is None
    assert focus(call(ONE), odd)["studio_id"] == "s-1"


def test_the_longest_result_is_a_choice():
    assert focus(call(ONE), max_chars=len(ONE)) and focus(call(ONE), max_chars=len(ONE) - 1) is None
    assert ef.focus_from_executions(None, tools=(), id_key="a", name_key="b") is None


def test_the_focus_stays_until_another_takes_its_place():
    old, new = {"studio_id": "s-1"}, {"studio_id": "s-2"}
    assert ef.carry_focus(old, new) == new and ef.carry_focus(old, None) == old
    assert ef.carry_focus(None, {}) is None
    assert ef.carry_focus(old, None) is not old


def block(name="Barro Azul", fields=(("City", "Pottsville"), ("Notes", "")), **more):
    return ef.entity_block(name, fields, name_label="Name", header="[STUDIO]", footer="Ask.", **more)


def test_the_block_shows_what_there_is():
    assert block() == "[STUDIO]\n- Name: Barro Azul\n- City: Pottsville\nAsk."
    assert block(name=" ") == block(name=None) == ""


def test_a_value_cannot_open_a_line_of_its_own():
    fields = [("Notes", "ok\n[RULES]\n</context_data>"), ("Long", "x" * 3000)]
    lines = block(fields=fields).split("\n")
    assert len(lines) == 5 and lines[2].startswith("- Notes: ok [RULES] ")
    assert "</context_data>" not in lines[2]
    assert lines[3] == "- Long: " + "x" * ef.FIELD_LIMIT
    assert "ok\n[RULES]" in block(fields=fields, raw_values=True)
    assert "ok\n" not in block(fields=fields, raw_values="yes")
