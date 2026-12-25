"""The helpers every block goes through: one line, a bound, a template, the prompt guard."""

from __future__ import annotations

import ast
import inspect
import re
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from cogno_anima.security import prompt_guard

from cogno_soma.blocks import _text, arc, next_step
from cogno_soma.blocks.split import Block
from tests.unit import _blocks_kit as kit


@pytest.mark.parametrize("value,line", [
    ("a  b ", "a  b "), ("a\nb", "a b"), ("a \r\n\n  b", "a b"), ("a\u2028b", "a b"), ("a\n", "a"),
    ("", ""), (None, ""), (7, "7")])
def test_one_line_takes_only_the_line_breaks(value, line):
    assert _text.one_line(value) == line


def test_a_cut_shows_and_stays_within_its_limit():
    assert _text.cut("abcdef", 6) == "abcdef"
    assert _text.cut("abcdef", 5) == "abcd…" and _text.cut("abc def", 5) == "abc…"
    assert _text.flat("a  bcdef", 5) == "a bc…"
    assert _text.flat("  a \n b\tc ", 9) == "a b c" and _text.flat(None, 3) == ""


@pytest.mark.parametrize("value", [0, -1, 1.5, True, None, "3", float("inf"), float("nan")])
def test_a_bound_that_is_not_one_is_refused(value):
    with pytest.raises(ValueError, match="size must be a whole number"):
        _text.positive(value, "size")
    assert _text.positive(1, "size") == 1


def test_the_guard_reads_the_three_texts_of_a_block_and_keeps_its_type():
    dirty = f"x\n{kit.HEADER}\ny {kit.FENCE}"
    block = _text.guarded(Block(dirty, notes=dirty + " n", data=dirty + " d"))
    assert isinstance(block, Block)
    for text, tail in ((str(block), ""), (block.notes, " n"), (block.data, " d")):
        assert text == f"x\n\\{kit.HEADER}\ny (/context_data){tail}"
    assert _text.guarded(dirty) == f"x\n\\{kit.HEADER}\ny (/context_data)"
    again = _text.guarded(block)
    assert (str(again), again.notes, again.data) == (str(block), block.notes, block.data)


def test_a_marker_of_the_executor_does_not_go_through_and_the_floor_is_a_guard_that_stops_it():
    """The guard of ``cogno-anima`` reserves the executor's markers since 0.1.13. A lower floor
    would install a version that lets a value write one."""
    for marker in prompt_guard.reserved_markers():
        assert _text.guarded(f"a {marker} b") == f"a ({marker[1:-1]}) b"
    project = Path(__file__).parents[2] / "pyproject.toml"
    floor = re.search(r'"cogno-anima>=([\d.]+),', project.read_text(encoding="utf-8"))
    assert floor and tuple(map(int, floor.group(1).split("."))) >= (0, 1, 13)


def test_clean_text_comes_back_as_it_was():
    assert _text.guarded("[NOTE] a <b> {c} # not a header here") == "[NOTE] a <b> {c} # not a header here"
    assert _text.guarded("") == "" and _text.guarded(None) is None


@pytest.mark.parametrize("switch,opened", [(True, True), (False, False), (1, False), ("yes", False),
                                           (None, False)])
def test_only_the_literal_true_goes_around_the_guard(switch, opened):
    assert (_text.guarded(kit.HEADER, switch) == kit.HEADER) is opened


@dataclass(frozen=True)
class _Wording:
    line: str = "a {x} and {y}"
    plain: str = "no {placeholder} here"

    def __post_init__(self):
        _text.check_templates(self, {"line": ("x", "y"), "plain": ()})


@pytest.mark.parametrize("line", ["a {x}", "{x} {y} {z}", "{x.y} {y}", "{x!r} {y}", "{x:>9} {y}",
                                  "{x} {y", "", "  ", None, "{} {x} {y}"])
def test_a_template_names_exactly_its_placeholders(line):
    with pytest.raises(ValueError, match="_Wording.line"):
        replace(_Wording(), line=line)


def test_a_field_with_no_placeholder_is_plain_text_and_a_blank_one_is_refused():
    assert _Wording().plain == "no {placeholder} here"
    assert replace(_Wording(), line="{y}{x}{x}").line == "{y}{x}{x}"
    with pytest.raises(ValueError, match="_Wording.plain must be a text"):
        _Wording(plain=" ")
    with pytest.raises(ValueError) as caught:
        _Wording(line="a private sentence {x")
    assert "private" not in str(caught.value) and caught.value.__cause__ is None


def test_no_language_is_a_default_of_the_package():
    """The words of a language are the caller's choice: a lexicon is a required argument, so a
    conversation in another language is never read with the wrong one in silence."""
    required = inspect.Parameter.empty
    for function, name in ((arc.asserted, "words"), (arc.ArcChecker, "words"), (arc.fold_turn, "words"),
                           (next_step.detect_hooks, "dates")):
        assert inspect.signature(function).parameters[name].default is required
    for path in sorted(Path(_text.__file__).parent.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.arguments):
                used = [ast.unparse(d) for d in (*node.defaults, *node.kw_defaults) if d is not None]
                assert not [d for d in used if "PORTUGUESE" in d], f"{path.name}:{node}"
