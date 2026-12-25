"""Finding a name: the caller's one rule, or an exactly equal name."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cogno_soma.blocks import _names
from tests.unit import _blocks_kit as kit

NAMES = ("Red Clover", "Sugar Beet")


def _answer(chosen=None, options=()):
    return lambda query, entries, said="": SimpleNamespace(outcome="sure", chosen=chosen, options=options)


def _entry(name):
    return SimpleNamespace(id=name, label="a label", score=1.0)


def test_with_no_rule_only_the_equal_name_counts():
    assert _names.the_one("Red Clover", NAMES, None) == "Red Clover"
    for query in ("red clover", "Red Clover ", "Red", ""):
        assert _names.the_one(query, (*NAMES, ""), None) == ""


def test_the_rule_is_called_in_the_frozen_shape():
    calls = []

    def rule(query, entries, said=""):
        calls.append((query, entries, said))
        return kit.search_name(query, entries, said=said)
    assert _names.the_one("RED clover", NAMES, rule, said="x") == "Red Clover"
    assert _names.suggested("beet", NAMES, rule) == ["Sugar Beet"]
    pairs = [(n, n) for n in NAMES]
    assert calls == [("RED clover", pairs, "x"), ("beet", pairs, "")]


@pytest.mark.parametrize("chosen", [None, _entry("Barley"), _entry(None), _entry(["Red Clover"]), "Red"],
                         ids=["none", "stranger", "nil", "list", "text"])
def test_an_answer_that_was_not_handed_in_is_none(chosen):
    assert _names.the_one("Red Clover", NAMES, _answer(chosen)) == ""
    assert _names.suggested("x", NAMES, _answer(options=[chosen, _entry("Red Clover")])) == ["Red Clover"]


def test_the_suggestions_keep_the_order_of_the_rule_with_no_repeats():
    options = [_entry(n) for n in ("Sugar Beet", "Red Clover", "Sugar Beet")]
    assert _names.suggested("x", NAMES, _answer(options=options)) == ["Sugar Beet", "Red Clover"]
    assert _names.suggested("x", NAMES, _answer(options=None)) == []
    assert _names.the_one("x", NAMES, lambda *a, **k: None) == ""
