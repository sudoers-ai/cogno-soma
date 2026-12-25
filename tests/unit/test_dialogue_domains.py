"""Skipping the scope guard for a domain that a tool of this turn declares."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from cogno_soma.dialogue.domains import declared_domains, openable_domains, opens_by_domain


def row(name, domains, tools):
    return NS(name=name, domains=domains, domain_tools=tools)


TABLE = (row("clinic", ("HEALTH", "BOOKING"), ("book_visit",)),
         row("desk", ("BOOKING",), ("find_slot", "book_visit")),
         row("payroll", ("FINANCE",), ()), row("garden", ("PLANTS",), ("water",)))


def opens(domains, **changes):
    kwargs = {"intent_class": "ACTION_REQUEST", "intents": {"ACTION_REQUEST"},
              "offered_tools": ["book_visit", "read_docs"], "reach_modules": ("garden", "payroll"),
              "reach_speakers": ("read_docs",), "table": TABLE, **changes}
    return opens_by_domain(domains, **kwargs)


def test_the_guard_is_skipped_when_every_domain_is_declared():
    assert opens(["HEALTH"]) == ("HEALTH",)
    assert opens([" plants", "GENERAL", "health", "PLANTS"]) == ("PLANTS", "HEALTH")
    assert opens(["HEALTH"], intent_class="action_request") == ("HEALTH",)


@pytest.mark.parametrize("domains", [None, [], ["GENERAL"], ["LAW"], ["HEALTH", "LAW"], ["FINANCE"],
                                     ["HEALTH", ""], ["HEALTH", None], ["HEALTH", 3], "HEALTH"], ids=str)
def test_one_domain_that_is_not_declared_is_enough_for_the_guard_to_run(domains):
    assert opens(domains) == ()


@pytest.mark.parametrize("changes", [
    {"intent_class": "SOCIAL"}, {"intent_class": None}, {"intent_class": ""}, {"intents": ()},
    {"intents": "ACTION_REQUEST"}, {"offered_tools": None}, {"offered_tools": []},
    {"offered_tools": "book_visit"}, {"offered_tools": ["read_docs"]}, {"table": ()}], ids=str)
def test_each_condition_that_fails_runs_the_guard(changes):
    assert opens(["HEALTH"], **changes) == ()


def test_a_tool_without_a_domain_speaks_only_for_the_modules_in_reach():
    assert opens(["PLANTS"]) == ("PLANTS",)
    for changes in ({"reach_modules": ()}, {"reach_speakers": ()}, {"offered_tools": ["book_visit"]},
                    {"reach_modules": "garden"}, {"reach_modules": ("clinic",)}):
        assert opens(["PLANTS"], **changes) == ()


def test_a_module_with_no_tool_that_speaks_for_it_is_closed():
    assert openable_domains(["payroll", "garden", "none"], table=TABLE) == {"PLANTS"}
    assert openable_domains([], table=TABLE) == frozenset()


def test_a_row_that_cannot_be_read_declares_nothing():
    letters, blank = row("a", "LAW", ("read",)), row("b", ("", "LAW"), ("read",))
    kwargs = {"offered_tools": ["read"], "reach_modules": ("a", "c"), "reach_speakers": ("read",)}
    assert opens(["L"], table=(letters,), **kwargs) == ()
    assert opens(["", "LAW"], table=(blank,), **kwargs) == ()          # a blank domain is no domain
    assert opens(["LAW"], table=(blank,), **kwargs) == ("LAW",)
    assert opens("L", table=(row("b", ("L",), ("read",)),), **kwargs) == ()
    one_text = row("c", ("TAX",), "read")
    assert openable_domains(["c", "a"], table=(one_text, letters)) == frozenset()


def test_what_each_offered_tool_declares():
    assert declared_domains(["book_visit", "read_docs", "other"], reach_modules=["desk"],
                            reach_speakers=["read_docs", "absent"], table=TABLE) == {
        "book_visit": {"HEALTH", "BOOKING"}, "read_docs": {"BOOKING"}}
    assert declared_domains(["read_docs"], reach_modules=[], reach_speakers=["read_docs"], table=TABLE) == {}
