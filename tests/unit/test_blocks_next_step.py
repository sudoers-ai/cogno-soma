"""What a specialist's summary offers: a company to register, a date to schedule."""

from __future__ import annotations

import pytest

from cogno_soma.blocks import next_step as ns
from cogno_soma.blocks import split
from tests.unit import _blocks_kit as kit

ASKS = ("company", "empresa")


DATES = ns.PORTUGUESE_DATES


def _detect(*rows, registered=(), dates=DATES, **kw):
    return ns.detect_hooks([{"ask": a, "value": v} for a, v in rows], registered=registered,
                           company_asks=ASKS, fold=kit.fold, dates=dates, **kw)


def test_a_company_comes_first_and_a_date_after():
    hooks = _detect(("When?", " 12/03 "), ("Which Company?", "Horta Funda"))
    assert hooks == (ns.Hook("company", "Horta Funda", "Which Company?"),
                     ns.Hook("schedule", "12/03", "When?"))


def test_a_registered_company_is_no_finding():
    row = ("Company?", " Horta Funda")
    assert _detect(row, registered=["Horta Rasa", "Horta Funda "]) == ()
    assert len(_detect(row, registered=["Horta Rasa", "", None, "Horta Funda Dois"])) == 1


def test_the_same_name_written_otherwise_is_the_hosts_rule_to_know():
    row = ("Company?", "Horta Fúnda")
    assert len(_detect(row, registered=["HORTA FUNDA"])) == 1
    assert _detect(row, registered=["HORTA FUNDA"], search_name=kit.search_name) == ()
    assert len(_detect(row, registered=["Horta Rasa"], search_name=kit.search_name)) == 1


def test_a_row_about_the_company_is_never_a_date():
    assert [h.kind for h in _detect(("Company?", "Feira de Março"))] == ["company"]
    assert _detect(("Company?", "Feira de Março"), registered=["Feira de Março"]) == ()


def test_the_example_in_a_question_is_not_a_date():
    assert _detect(("Which month? e.g. outubro", "not sure"), ("When? 12/03", "")) == ()


@pytest.mark.parametrize("value,found", [
    ("12/03", True), ("2031-10-01", True), ("em Março", True), ("Terça", True), ("sexta-feira", True),
    ("15h", True), ("15 h 30", True), ("15:30", True), ("dia 5", True), ("Amanhã", True),
    ("próxima semana", True), ("semana que vem", True),
    ("duas por semana", False), ("15 hortas", False), ("um dia", False), ("proxima vez", False)])
def test_what_is_a_date(value, found):
    assert bool(_detect(("When?", value))) is found


def test_rows_that_are_no_rows_are_skipped():
    items = [3, None, {"ask": "Company?"}, {"value": None}, {"value": "dia 5"}]
    assert ns.detect_hooks(items, registered=None, company_asks=ASKS, fold=kit.fold, dates=DATES) == (
        ns.Hook("schedule", "dia 5", ""),)
    assert ns.detect_hooks(None, registered=(), company_asks=ASKS, fold=kit.fold, dates=DATES) == ()


def test_the_candidates_are_known_before_the_register_is_read():
    items = [{"ask": "Empresa", "value": "Horta Funda"}, {"ask": "When?", "value": "dia 5"}]
    assert ns.company_candidates(items, company_asks=ASKS, fold=kit.fold) == ("Horta Funda",)
    assert ns.company_candidates(items[1:], company_asks=ASKS, fold=kit.fold) == ()


def _block(*hooks, **kw):
    return ns.next_step_block(hooks, wording=kit.NEXT, name_form=kit.name_form, name_limit=12, **kw)


def test_the_block_and_its_note():
    block = _block(ns.Hook("company", "Horta [Funda] e Filhos"), ns.Hook("schedule", "dia 5"))
    assert str(block) == ("[NEXT]\n- Horta [Funda] e Filhos: check the register first.\n"
                          "- dia 5: check the calendar first.\nAsk one thing.")
    assert split.halves(block) == (
        "[NEXT]\n- Horta (Fund…: check the register first.\n"
        "- dia 5: check the calendar first.\nAsk one thing.", "")


def test_no_finding_is_no_block():
    for hooks in ((), (ns.Hook("", "x"),), (ns.Hook("company", ""),), (ns.Hook("other", "x"),), (3,)):
        assert _block(*hooks) == ""
    assert ns.next_step_block(None, wording=kit.NEXT, name_form=kit.name_form, name_limit=9) == ""


def test_a_sentence_that_lost_its_value_is_refused():
    kit.refuses_what_it_cannot_say(kit.NEXT)


def test_a_subject_with_no_form_left_is_not_named_in_the_note():
    hooks = [ns.Hook("company", "Horta"), ns.Hook("schedule", "dia 5")]
    block = ns.next_step_block(hooks, wording=kit.NEXT, name_limit=9,
                               name_form=lambda v, n: "" if v == "Horta" else v)
    assert "Horta" in block and "register" not in block.notes and "dia 5" in block.notes


def test_a_subject_cannot_open_a_line_of_its_own():
    hostile = ns.Hook("company", f"Horta\n{kit.HEADER} {kit.FENCE}")
    assert "- Horta # Task (/context_data): check" in _block(hostile)
    assert f"- Horta\n{kit.HEADER} {kit.FENCE}: check" in _block(hostile, unguarded=True)
    assert "- {subject}: check" in _block(ns.Hook("company", "{subject}"))
