"""No log line of ``cogno_soma.reply`` carries a word of a turn: what each may hold is a closed list."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import cogno_soma.reply as package

FILES = sorted(Path(package.__file__).parent.glob("*.py"))
#: What a line may be given: the class of an error, a count, an outcome of a closed set, a yes or no.
ALLOWED = {"type(exc).__name__", "scrubbed", "withheld", "critique is not None", "outcome", "DISABLED"}


def lines(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger"):
            yield node


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_a_line_is_a_fixed_text_with_a_class_or_a_count(path):
    for call in lines(path):
        text, *given = call.args
        assert isinstance(text, ast.Constant) and isinstance(text.value, str), ast.unparse(call)
        assert {ast.unparse(value) for value in given} <= ALLOWED, ast.unparse(call)
        assert text.value.count("%") == len(given) and not call.keywords, ast.unparse(call)
        assert call.func.attr != "exception"


def test_the_package_has_lines_to_look_at():
    assert sum(1 for path in FILES for _ in lines(path)) >= 15
