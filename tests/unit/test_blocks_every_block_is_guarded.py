"""No module of ``cogno_soma.blocks`` builds a ``Block`` around the prompt guard.

A block carries what other people wrote, so each ``Block(…)`` of the package is the first argument
of ``guarded(…)``, whose second argument is the builder's own ``unguarded`` parameter, or absent.
Read from the source by AST: a new builder that forgets the guard fails here on the day it is
written, whatever its own tests say.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from cogno_soma.blocks import _text

PACKAGE = Path(_text.__file__).parent

#: The body of the guard itself, which rebuilds the block out of its three guarded texts.
THE_GUARD = ("_text.py", "guarded")


def _names_of(tree: ast.AST, name: str) -> "set[str]":
    """What ``name`` is called in this module: itself, and what it was imported as."""
    return {name} | {alias.asname for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                     for alias in node.names if alias.name == name and alias.asname}


def _is(node: ast.AST, names: "set[str]") -> bool:
    return (isinstance(node, ast.Name) and node.id in names) or (
        isinstance(node, ast.Attribute) and node.attr in names)


def unguarded_blocks(source: str, *, skip: str = "") -> "tuple[int, list[int]]":
    """``(built, lines)``: how many blocks ``source`` builds, and the lines of those that do not
    go through the guard. ``skip`` names the one function that is not read."""
    tree = ast.parse(source)
    block, guard = _names_of(tree, "Block"), _names_of(tree, "guarded")
    left_out = {id(n) for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.name == skip
                for n in ast.walk(f)}
    ok: "set[int]" = set()
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and _is(call.func, guard) and call.args):
            continue
        switch = [*call.args[1:], *(k.value for k in call.keywords)]
        if all(isinstance(s, ast.Name) and s.id == "unguarded" for s in switch):
            ok.add(id(call.args[0]))
    built = [n for n in ast.walk(tree) if id(n) not in left_out and isinstance(n, ast.Call)
             and (_is(n.func, block) or (isinstance(n.func, ast.Attribute)
                                         and n.func.attr == "__new__"
                                         and any(_is(a, block) for a in n.args)))]
    # A block handed over by its class (`make = Block`, `map(Block, …)`) is one nobody can follow.
    called = {id(n.func) for n in built}
    loose = [n for n in ast.walk(tree) if id(n) not in left_out and id(n) not in called
             and isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in block
             and _is_handed_over(tree, n)]
    return len(built), sorted({n.lineno for n in built if id(n) not in ok}
                              | {n.lineno for n in loose})


def _is_handed_over(tree: ast.AST, name: ast.Name) -> bool:
    """Is this use of the class a value: assigned, returned, or an argument of a call that is not
    ``isinstance``?"""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.Return)) and node.value is name:
            return True
        if (isinstance(node, ast.Call) and name in node.args
                and not _is(node.func, {"isinstance"})):
            return True
    return False


def test_every_block_of_the_package_goes_through_the_guard():
    built = 0
    for path in sorted(PACKAGE.glob("*.py")):
        count, lines = unguarded_blocks(path.read_text(encoding="utf-8"),
                                        skip=THE_GUARD[1] if path.name == THE_GUARD[0] else "")
        assert not lines, f"{path.name}: a Block that is not guarded, on lines {lines}"
        built += count
    assert built >= 6, "the reader found fewer blocks than the package builds"


@pytest.mark.parametrize("line", [
    "Block(text)", "Block(guarded(text))", "split.Block(text, data=text)", "B(text)",
    "guarded(text, Block(text))", "guarded(Block(text), True)", "str.__new__(Block, text)",
    "guarded(Block(text), unguarded=True)", "list(map(Block, texts))"])
def test_control_a_planted_block_is_found(line):
    source = ("from cogno_soma.blocks._block import Block, Block as B\n"
              f"def builder(text, texts, unguarded=False):\n    return {line}\n")
    assert unguarded_blocks(source)[1] == [3]


@pytest.mark.parametrize("line", [
    "guarded(Block(text))", "guarded(Block(text, notes=text), unguarded)",
    "guarded(split.Block(text), unguarded=unguarded)", "_text.guarded(Block(text))",
    "isinstance(text, Block)"])
def test_control_a_guarded_block_is_not(line):
    source = f"def builder(text, unguarded=False):\n    return {line}\n"
    assert unguarded_blocks(source) == (0 if "isinstance" in line else 1, [])
