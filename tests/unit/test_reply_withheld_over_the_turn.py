"""A turn may take several passes, and the contact reads the text of ONE. What the judge refused in any of them does not
go out: a refusal is not forgotten because the pass that brought it was discarded, or died.

Every name, price and day is invented."""

from __future__ import annotations

import copy
import logging

import pytest

from cogno_anima import metakeys as mk
from cogno_anima.types import EgoResult, EgoStep, StageMetrics

from cogno_soma.reply import withheld as wh
from cogno_soma.reply._whose_words import put_together, whose_words
from cogno_soma.reply.cuts import only_courtesy, without_numbering
from tests.unit._reply_fakes import broken, executions, read, reader, turn, write

NOTE, NO_READ = "Some figures could not be confirmed.", "I had nothing to confirm it with."
NOT_DONE, NOTHING_LEFT = "That was not done yet.", "I could not confirm that. One more detail, please?"
PRICE, TRUE = "The class is $ 45.", "The school is by the square."
REFUSED, ANOTHER = "The price of $ 45 is in no read of this turn.", "The price of $ 90 is in no read of this turn."
UNREAD = "call_failed"


def courtesy(text):
    return only_courtesy(text, courtesy_words={"good", "morning", "oi"}, closing_question=lambda asked: asked.strip() == "Anything else?")


def spec(**changes):
    return wh.WithholdingSpec(**{"reader": reader(), "executions": executions, "note_after_reads": NOTE, "note_without_reads": NO_READ,
                                 "max_chars": 100_000, "says_nothing": courtesy, "nothing_left": NOTHING_LEFT,
                                 "not_done": NOT_DONE, **changes})


def attempt(critique, approved=False, verdict_read="boolean"):
    return {"attempt": 1, "approved": approved, "critique": critique, "verdict_read": verdict_read}


def a_pass(reply="", *attempts, voice=None, draft="", calls=(), approved=None, said="", **metadata):
    """One pass. ``voice``: what the voice wrote in it, when it is not the whole reply."""
    ctx = turn(*calls, said=said, reply=reply, **{mk.JUDGE_ATTEMPTS: list(attempts), "voice": reply if voice is None else voice, **metadata})
    if approved is not None:
        ctx.metadata[mk.JUDGE_VERDICT] = {"approved": approved, "attempts": len(attempts)}
    if draft:
        ctx.ego_result = EgoResult(steps=[EgoStep(index=0, path="native", assistant_text=draft, tool_calls=[])], metrics=StageMetrics(
            stage="ego", elapsed_ms=0.0, tokens_in=1, tokens_out=1, model="m"))
    return ctx


def after(ctx, *others, use=None, asked=False, contact=None, **more):
    """What the contact reads. ``ctx`` is the pass whose text goes out, and it came before or after the ``others``."""
    wh.withhold_what_another_pass_refused(
        ctx, [ctx, *others], use or spec(), voiced=lambda one: one.metadata["voice"],
        contact=ctx.user_input if contact is None else contact, action_asked=asked, **more)
    return ctx.superego_result.response


# ── the text of one pass, and the refusal of another ──────────────────────────────────────────

def test_a_price_refused_in_a_pass_that_was_discarded_does_not_go_out_in_the_text_that_does():
    ctx, counted = a_pass(f"{TRUE} {PRICE}"), []
    before = ctx.superego_result.response
    assert after(ctx, a_pass("It is $ 45.", attempt(REFUSED)), record_net=lambda c, n: counted.append((c is ctx, n))) == TRUE
    assert ctx.metadata[wh.EXHAUSTION_RETENTION_KEY] == {"outcome": "rejected_claim_withheld", "withheld": 1}
    assert counted == [(True, "rejected_claim_withheld")] and wh.withheld_this_turn(ctx.metadata)
    ctx = a_pass(before)
    assert wh.withhold_what_another_pass_refused(ctx, [a_pass("", attempt(REFUSED))], spec(), voiced=lambda one: one.metadata["voice"],
                                                 contact="", action_asked=False) == (before, TRUE)


@pytest.mark.parametrize("order", ["Envie o valor para {}.", "Send the fee to {}.", "Manda el dinero al {}."])
def test_the_key_of_an_order_to_send_money_goes_with_what_the_judge_refused(order):
    sent, refused = order.format("11 97000-1111"), a_pass("", attempt(REFUSED))
    assert after(a_pass(f"{TRUE} {PRICE} {sent}"), refused) == TRUE
    assert after(a_pass(f"{TRUE} {PRICE} {sent}", calls=[read("pix: 11 97000-1111")]), refused) == f"{TRUE} {sent}\n\n{NOTE}"


def test_a_pass_that_died_is_heard_too_and_the_order_of_the_passes_says_nothing():
    died = a_pass("", attempt(REFUSED), draft="It is $ 45.")
    died.superego_result = None
    for approved in (None, True):
        ctx = a_pass(f"{TRUE} {PRICE}", approved=approved)
        wh.withhold_what_another_pass_refused(ctx, [died, ctx], spec(), voiced=lambda one: one.metadata["voice"], contact="", action_asked=False)
        assert ctx.superego_result.response == TRUE


def test_every_pass_is_read_and_not_the_last_one_alone():
    said = f"{TRUE} {PRICE} The kit is $ 90."
    first, second = a_pass("", attempt(REFUSED)), a_pass("", attempt(ANOTHER))
    assert after(a_pass(said), first, second) == after(a_pass(said), second, first) == TRUE
    assert after(a_pass(said), second, a_pass("", attempt("The tone is wrong."))) == f"{TRUE} {PRICE}"


def test_the_text_that_a_later_repair_brings_is_read_again():
    """What is left may be the reply of before, and the pass that avoids that one hands back another text."""
    refused, first = a_pass("", attempt(REFUSED)), a_pass(f"{TRUE} {PRICE}")
    assert after(first, refused) == TRUE
    assert after(a_pass(f"The school is by the square, with a blue door. {PRICE}"), refused, first) == "The school is by the square, with a blue door."


def test_a_refusal_that_a_later_attempt_of_that_pass_made_good_still_counts():
    assert after(a_pass(f"{TRUE} {PRICE}"), a_pass("", attempt(REFUSED), attempt("", approved=True), approved=True)) == TRUE


@pytest.mark.parametrize("price", ["$ 45", "$45", "45.00", "45", "forty-five", "quarenta e cinco", "cuarenta y cinco"])
def test_the_refused_price_is_found_in_every_form(price):
    assert after(a_pass(f"{TRUE} The class is {price}."), a_pass("", attempt(REFUSED))) == TRUE


KINDS = [("The discount is 15%.", "15%"), ("The discount is 15 percent.", "15%"), ("O desconto é de 15 por cento.", "15%"),
         ("El descuento es del 15 por ciento.", "15%"), ("The discount is 15%.", "15"), ("The class is at 19h30.", "19:30"),
         ("A aula é às 7 da noite.", "19h"), ("La clase es a las 19:00.", "7 de la noche"), ("The test is on 23/09.", "September 23"),
         ("A prova é no dia 23.", "23 de setembro"), ("El examen es el día 23.", "23/09"), ("The test is on 23-09.", "23-09"),
         ("The telephone is (11) 97000-1111.", "11 97000-1111"), ("The telephone is (11) 97000-1111.", "+55" "119" "70001111"),
         ("The number is 2031-000123.", "2031-000123"), ("The document is 12.345.678/0001-95.", "12.345.678/0001-95"),
         ("See https://school.example.test/enrol.", "https://school.example.test/enrol"), ("Write to desk@example.com.", "desk@example.com")]


@pytest.mark.parametrize("says,value", KINDS, ids=[f"{n}-{value}" for n, (_, value) in enumerate(KINDS)])
def test_every_kind_of_value_leaves_with_its_refusal(says, value):
    assert after(a_pass(f"{TRUE} {says}"), a_pass("", attempt(f"{value} is in no read of this turn."))) == TRUE


@pytest.mark.parametrize("critique", ["The reply says 45. Nothing read holds it.", "The price (45) is in no read.",
                                      "1) The price is 45. 2) Nothing read says it.", "1. A aula custa 45. 2. Nada lido diz isso.",
                                      "It says $ 30-45, and nothing holds it."])
def test_a_price_the_critique_writes_alone_or_in_a_list_is_found(critique):
    assert after(a_pass(f"{TRUE} {PRICE}"), a_pass("", attempt(critique))) == TRUE


def test_the_number_that_starts_the_next_sentence_of_a_critique_is_no_piece_of_the_document_before_it():
    critique = attempt("No tool confirmed 12.345.678/0001-95. 7 is in no read.")
    assert after(a_pass(f"{TRUE} Each class has 7 students."), a_pass("", critique)) == TRUE
    assert after(a_pass(f"{TRUE} The document is 12.345.678/0001-95."), a_pass("", critique)) == TRUE


def test_a_price_a_long_critique_names_at_its_end_is_found():
    """The row of an attempt keeps the beginning of its critique, and the correction it became has the rest."""
    late = "The reply goes on about things that nobody asked. " * 10 + REFUSED
    for key in (mk.VOICE_CORRECTION, mk.EGO_CORRECTION):
        assert after(a_pass(f"{TRUE} {PRICE}"), a_pass("", attempt(late[:120]), **{key: {"reason": late}})) == TRUE
    assert after(a_pass(f"{TRUE} {PRICE}"), a_pass("", attempt(late[:120]), **{mk.VOICE_CORRECTION: {"reason": REFUSED}})) == f"{TRUE} {PRICE}"


# ── the pass whose text it is ─────────────────────────────────────────────────────────────────

def test_a_pass_never_approved_is_read_for_what_every_attempt_of_it_was_refused():
    """The rule over one pass reads the last critique. The attempts before it are read here."""
    said = f"{TRUE} {PRICE} The kit is $ 90."
    ctx = a_pass(said, attempt(REFUSED), attempt(ANOTHER), approved=False, **{mk.VOICE_CORRECTION: {"reason": ANOTHER}})
    assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="")
    assert ctx.superego_result.response == f"{TRUE} {PRICE}" and after(ctx) == TRUE
    assert ctx.metadata[wh.EXHAUSTION_RETENTION_KEY] == {"outcome": "rejected_claim_withheld", "withheld": 2}


def test_the_last_attempt_is_read_when_the_rule_over_one_pass_stood_aside():
    ctx = a_pass(f"{TRUE} {PRICE}", attempt("The tone is wrong."), attempt(REFUSED), approved=False, **{mk.VOICE_CORRECTION: {"reason": REFUSED}})
    assert not wh.withhold_rejected_claims(ctx, spec(), already_replaced=True, contact="")
    assert after(ctx) == TRUE


def test_an_approval_answers_what_the_same_pass_was_refused_before_it():
    ctx = a_pass(f"{TRUE} {PRICE}", attempt(REFUSED), attempt("", approved=True), approved=True)
    assert after(ctx) == f"{TRUE} {PRICE}" and wh.EXHAUSTION_RETENTION_KEY not in ctx.metadata


# ── a verdict nobody could read ───────────────────────────────────────────────────────────────

LOST = attempt("The judge gave no answer.", verdict_read=UNREAD)


@pytest.mark.parametrize("first,second,stays", [
    ((), {"reply": "It is $ 45.", "attempts": (LOST,)}, False),
    ((), {"draft": "It is $ 45.", "attempts": (LOST,)}, False),
    ((), {"reply": "Nothing else.", "attempts": (LOST,)}, True),
    ((), {"reply": "It is $ 45.", "attempts": (LOST, attempt("", approved=True))}, True),
    ((attempt("The tone is wrong."),), {"reply": "It is $ 45.", "attempts": (LOST,)}, True),
    ("approved", {"reply": "It is $ 45.", "attempts": (LOST,)}, True),
], ids=["the voice says the price", "the executor hands it over", "the pass never says it", "a later attempt was approved",
        "the judge of this text named something else", "the judge of this text approved it"])
def test_a_verdict_nobody_could_read_refuses_what_its_pass_wrote_in_a_text_no_judge_read(first, second, stays):
    ctx = a_pass(f"{TRUE} {PRICE}", *(() if first == "approved" else first), approved=True if first == "approved" else None)
    other = a_pass(second.get("reply", ""), *second["attempts"], draft=second.get("draft", ""))
    assert after(ctx, other) == (f"{TRUE} {PRICE}" if stays else TRUE)
    assert ctx.metadata.get(wh.EXHAUSTION_RETENTION_KEY) == (None if stays else {"outcome": "unjudged_value_withheld", "withheld": 1})


def test_it_refuses_nothing_that_another_pass_wrote():
    lost, other = a_pass("The kit is $ 90.", LOST), a_pass("It is $ 45.")
    assert after(a_pass(f"{TRUE} {PRICE} The kit is $ 90."), lost, other) == f"{TRUE} {PRICE}"


def test_when_nobody_knows_which_words_of_that_pass_are_the_voices_its_whole_reply_is_what_it_wrote():
    lost = a_pass("It is $ 45.", LOST)
    for heard, left in ((None, TRUE), ("It is $ 45.", TRUE), ("", f"{TRUE} {PRICE}")):
        lost.metadata["voice"] = heard
        assert after(a_pass(f"{TRUE} {PRICE}"), lost) == left, heard


# ── what stays ────────────────────────────────────────────────────────────────────────────────

LISTING = read("single class: $ 45")


@pytest.mark.parametrize("first,second", [
    ({}, {"attempts": ()}),
    ({}, {"attempts": (attempt(ANOTHER),)}),
    ({}, {"attempts": (attempt("The tone is wrong."),)}),
    ({"calls": (LISTING,)}, {"attempts": (attempt(REFUSED),)}),
    ({}, {"attempts": (attempt(REFUSED),), "calls": (LISTING,)}),
    ({mk.PERSONA_RULES: "A single class is $ 45."}, {"attempts": (attempt(REFUSED),)}),
    ({}, {"attempts": (attempt(REFUSED),), "calls": (write("booked", price="$ 45"),)}),
], ids=["nothing was refused", "a price this text does not say", "no value", "this pass read it", "the other pass read it",
        "the application declared it", "a write that was done was made with it"])
def test_CONTROL_the_reply_goes_out_whole(first, second):
    ctx = a_pass(f"{TRUE} {PRICE}", **first)
    assert after(ctx, a_pass("", *second["attempts"], calls=second.get("calls", ()))) == f"{TRUE} {PRICE}"
    assert wh.EXHAUSTION_RETENTION_KEY not in ctx.metadata


def test_CONTROL_a_number_with_no_unit_is_held_by_any_number_the_application_declared():
    says, refused = f"{TRUE} We have 15 students.", a_pass("", attempt("15 students is in no read of this turn."))
    assert after(a_pass(says, **{mk.PERSONA_RULES: "A class has 15 places."}), refused) == says
    assert after(a_pass(says, **{mk.PERSONA_RULES: "A class has 12 places, on 15/8."}), refused) == TRUE
    for says, reads in (("The class costs 45.", f"{TRUE} The class costs 45."), (PRICE, TRUE)):
        assert after(a_pass(f"{TRUE} {says}", **{mk.PERSONA_RULES: '{"class": 45}'}), a_pass("", attempt(REFUSED))) == reads


def test_a_write_that_failed_and_a_read_that_failed_hold_nothing_in_a_text_nobody_approved():
    for call in (write("price $ 45", ok=False, price="$ 45"), read("price $ 45", ok=False)):
        assert after(a_pass(f"{TRUE} {PRICE}"), a_pass("", attempt(REFUSED), calls=(call,))) == TRUE


@pytest.mark.parametrize("says,critique", [
    ("Each class has 7 students.", "No tool confirmed the appointment of 08/07."),
    ("The class is at 19h30.", "No tool confirmed the appointment of 08/07."),
    ("We have 15 students.", "Nobody booked the class at 15h."), ("We have 15 students.", "Nothing read says that it takes 15 days."),
    ("We have 2 classes, and the first is at 13h.", "1) Nothing read says $ 45. 2) No tool cancelled anything."),
    ("It is $ 11.", "Nothing read says 11 97000-1111."), ("It is $ 12.", "The document 12.345.678/0001-95 is in no read."),
    ("The class is on Friday, with Carla.", "Carla and Friday are in no read."),
])
def test_CONTROL_a_number_that_is_something_else_in_the_refusal_is_no_amount(says, critique):
    assert after(a_pass(says), a_pass("", attempt(critique))) == says


@pytest.mark.parametrize("says,found,critique", [
    ("The discount is 15%.", "discount: 15 percent", "15% is in no read."), ("O desconto é de 15 por cento.", "15%", "15% não foi lido."),
    ("The telephone is (11) 97000-1111.", "phone: +55" " 11 97000-1111", "Nothing read says 11 97000-1111."),
    ("A prova é no dia 23.", '{"exam": "2031-09-23"}', "Nada lido diz 23/09."), ("El examen es el 23 de septiembre.", "23/09", "Nada dice 23/09."),
    ("The number is 2031-000123.", "number 2031-000123", "Nothing read says 2031-000123."),
    ("Your number is 2031-000123.", "number 2031-000123", "Nothing says 2031, nor 123."),
    ("The class is forty-five dollars.", '{"price": 45}', "Nothing read says $ 45."),
])
def test_CONTROL_what_was_read_stays_in_whatever_form_each_one_writes_it(says, found, critique):
    assert after(a_pass(says), a_pass("", attempt(critique), calls=(read(found),))) == says


@pytest.mark.parametrize("found", ["our key: 45.123.456/0001-95", "call (45) 900" "00-1111", "call 11 900" "45-0045", "number 2031-000045",
                                   "open on 4/5 at 10:45", "the 45th edition", '{"hour": 4, "minute": 45}'])
def test_a_read_that_only_has_the_digits_of_another_thing_holds_no_amount(found):
    """The document, the telephone and the day of somebody else have a "45" in them."""
    for says, critique in ((PRICE, REFUSED), ("The class is 45.", "Nothing read says 45.")):
        assert after(a_pass(f"{TRUE} {says}"), a_pass("", attempt(critique), calls=(read(found),))) == f"{TRUE}\n\n{NOTE}"


def test_a_total_goes_with_the_part_another_pass_was_refused():
    ctx = a_pass(f"{TRUE} {PRICE} The kit is $ 40. In all, $ 85.", calls=[read("$ 40")])
    assert after(ctx, a_pass("", attempt(REFUSED))) == f"{TRUE} The kit is $ 40.\n\n{NOTE}"


def test_the_days_and_the_hour_of_a_read_are_no_price_and_no_count():
    for found, critique, says in (("nos dias 13, 14 e 15", "Nothing read says 15.", "We have 15 students."), ("dias 13, 14 e 15", "$ 15 is in no read.", "It is $ 15."),
                                  ("it opens at 15h30", "Nothing read says 15.", "We have 15 students.")):
        assert after(a_pass(f"{TRUE} {says}"), a_pass("", attempt(critique), calls=(read(found),))) == f"{TRUE}\n\n{NOTE}", found
    for says, stays in (("nos dias 14 e 15", True), ("nos dias 14 e 16", False)):
        kept = after(a_pass(f"{TRUE} A prova é {says}."), a_pass("", attempt("days 14, 15 and 16 are in no read"), calls=(read("14/8, 15/8"),)))
        assert kept == (f"{TRUE} A prova é {says}." if stays else f"{TRUE}\n\n{NOTE}")


def test_a_key_the_judge_refused_is_not_the_one_of_another_company():
    refused, another = "12.345.678/0001-95", "98.765.432/0001-10"
    says, found = f"Pay to {refused}.", read(f'{{"supplier": "Olaria Sul", "key": "{another}"}}')
    critique = attempt(f"The key {refused} is in no read.")
    assert after(a_pass(f"{TRUE} {says}"), a_pass("", critique, calls=(found,))) == f"{TRUE}\n\n{NOTE}"
    assert after(a_pass(f"{TRUE} {says}"), a_pass("", critique, calls=(read(refused),))) == f"{TRUE} {says}"


# ── a text its own judge approved ─────────────────────────────────────────────────────────────

def approved(says, *others, **more):
    asked, contact = more.pop("asked", False), more.pop("contact", "")
    return after(a_pass(says, attempt("", approved=True), approved=True, **more), *others, asked=asked, contact=contact)


def test_it_loses_a_refused_amount_and_keeps_a_number_the_other_critique_writes_alone():
    assert approved(f"{TRUE} {PRICE}", a_pass("", attempt(REFUSED))) == approved(f"{TRUE} {PRICE}", a_pass("", attempt("Nothing read says 45."))) == TRUE
    said = "We have 3 teachers: Ana, Bia and Caio."
    assert approved(said, a_pass("We have 3.", attempt("The reply says 3 and names nobody."))) == said
    assert after(a_pass(said), a_pass("", attempt("The reply says 3 and names nobody."))) != said, "nobody approved this one"


@pytest.mark.parametrize("asks,says,refused", [
    ("marca a aula para 12/07 às 15h", "Para marcar no dia 12/07 às 15h, preciso do nome do aluno.", "12/07 at 15h was booked by no tool."),
    ("book the class for 12/07 at 15h", "To book 12/07 at 15h I need a name.", "12/07 at 15h was booked by no tool."),
    ("reserva la clase para el 12/07 a las 15h", "Para reservar el 12/07 a las 15h necesito un nombre.", "Nadie reservó 12/07 a las 15h."),
])
def test_it_keeps_the_day_and_the_hour_that_were_asked_for(asks, says, refused):
    """A repair that ends well: the first judge names what was asked for, and the second reply speaks of it, approved."""
    for asked in (True, False):
        assert approved(says, a_pass("", attempt(refused)), contact=asks, asked=asked) == says
    assert approved(says, a_pass("", attempt(refused)), contact="oi") == NOTHING_LEFT


def test_what_the_contact_asks_about_is_nobodys_word_and_what_they_ask_to_be_done_is():
    asks, says = "Is the class $ 45?", f"{TRUE} {PRICE}"
    assert approved(says, a_pass("", attempt(REFUSED)), contact=asks) == TRUE
    assert approved(says, a_pass("", attempt(REFUSED)), contact="Charge $ 45.", asked=True) == says
    assert after(a_pass(says), a_pass("", attempt(REFUSED)), contact="Charge $ 45.", asked=True) == TRUE, "nobody approved this one"
    phone = "The telephone of the school is (11) 97000-1111."
    assert approved(f"{TRUE} {phone}", a_pass("", attempt("Nothing read says 11 97000-1111.")), contact="Is it (11) 97000-1111?") == TRUE


def test_it_keeps_what_the_context_said_and_what_a_call_was_made_for_or_answered():
    says, refused = "We are closed that day. Shall I see 13/07 at 16h?", a_pass("", attempt("Nothing read says 13/07 at 16h."))
    failed = read("closed that day; the next one is 13/07 at 16h", ok=False)
    assert approved(says, refused) == "We are closed that day."
    assert approved(says, refused, calls=(failed,)) == says
    assert approved(says, refused, calls=(read("closed", ok=False, day="2031-07-13T16:00:00"),)) == says
    for key in (mk.EGO_CONTEXT, mk.EGO_CONTEXT_UNTRUSTED):
        assert approved(says, refused, **{key: "They spoke of 13/07 at 16h."}) == says
    assert after(a_pass(says, calls=(failed,)), refused) == "We are closed that day.", "nobody approved this one"


def test_a_key_the_contact_wrote_is_no_place_to_send_money_to():
    document = "12.345.678/0001-95"
    says, other = f"{TRUE} {PRICE} Pay to {document}.", a_pass("", attempt(REFUSED))
    assert approved(says, other, contact=f"Charge it to {document}.", asked=True) == TRUE
    assert approved(says, other, **{mk.EGO_CONTEXT: f"The school's document is {document}."}) == f"{TRUE} Pay to {document}."


# ── a link and a payment key nobody read ──────────────────────────────────────────────────────

def test_a_link_no_source_has_goes_with_a_refused_value_and_never_alone():
    link = "See https://school.example.test/new."
    assert after(a_pass(f"{TRUE} {PRICE} {link}"), a_pass("", attempt(REFUSED))) == TRUE
    assert after(a_pass(f"{TRUE} {link}"), a_pass("", attempt(REFUSED))) == f"{TRUE} {link}"


def test_a_link_only_your_context_has_stays_when_you_say_so_and_no_address_was_refused():
    link, critique = "https://school.example.test/new", f"{REFUSED} So is https://other.example.test/x."
    says, context = f"{TRUE} {PRICE} See {link}.", {mk.EGO_CONTEXT: f"Site: {link}"}
    for trust, refused, where, reads in ((True, REFUSED, context, f"{TRUE} See {link}."), (False, REFUSED, context, TRUE), (1, REFUSED, context, TRUE),
                                         (True, critique, context, TRUE), (True, REFUSED, {mk.EGO_CONTEXT_UNTRUSTED: f"Site: {link}"}, TRUE)):
        use = spec(trust_context_links=trust)
        assert after(a_pass(says, **where), a_pass("", attempt(refused)), use=use) == reads
        ctx = turn(reply=says, critique=refused, **where)
        assert wh.withhold_rejected_claims(ctx, use, already_replaced=False, contact="") and ctx.superego_result.response == reads
    left_out = turn(reply=says, critique=REFUSED, **context)
    assert wh.withhold_rejected_claims(left_out, spec(), already_replaced=False, contact="") and left_out.superego_result.response == TRUE
    assert after(a_pass(says, **context), a_pass("", attempt(REFUSED)), use=spec()) == TRUE
    nobody_said = turn(reply=says, critique=None, **context)
    assert wh.withhold_rejected_claims(nobody_said, spec(trust_context_links=True), already_replaced=False, contact="")
    assert nobody_said.superego_result.response == TRUE, "nobody can say what was refused"


# ── the words that are not the voice's ────────────────────────────────────────────────────────

OURS = "The desk answers again at 15h."


def test_a_sentence_of_the_application_is_neither_weighed_nor_cut():
    refused = a_pass("", attempt("Nothing says $ 45, nor 15h."))
    ctx = a_pass(f"{TRUE} {PRICE}\n\n{OURS}", voice=f"{TRUE} {PRICE}")
    assert after(ctx, refused) == f"{TRUE}\n\n{OURS}"
    first = copy.deepcopy(ctx.metadata)
    assert after(ctx, refused) == f"{TRUE}\n\n{OURS}" and ctx.metadata == first, "there is nothing left to take"
    assert after(a_pass(f"{PRICE}\n\n{OURS}", voice=PRICE), refused) == OURS


def test_with_nobody_to_say_whose_the_words_are_all_of_them_are_weighed():
    ctx = a_pass(f"{TRUE} {PRICE}\n\n{OURS}")
    ctx.metadata["voice"] = None
    assert after(ctx, a_pass("", attempt("Nothing says $ 45, nor 15h."))) == TRUE


def test_the_words_of_the_voice_are_told_from_the_ones_put_beside_them():
    list_of_hers = "We have:\n- blue\n- red"
    for reply, voice in ((f"{TRUE} {PRICE}\n\n{OURS}", f"{TRUE} {PRICE}"), (f"{list_of_hers}\n\n{OURS}", list_of_hers), (f"{OURS}\n\n{TRUE}", TRUE),
                         (TRUE, ""), ("", TRUE), (f"{TRUE}\n \n{PRICE}", f"{TRUE} {PRICE}"), (f"{TRUE}\n\n{OURS}", None)):
        pieces = whose_words(reply, voice)
        assert "".join(text + space for text, space, _ in pieces) == reply
        assert not any(hers for text, _, hers in pieces if OURS in text and voice is not None)
        assert all(hers for text, _, hers in pieces if text.strip() and (voice is None or text in voice))
        assert put_together(pieces, set(), "") == reply.strip()


def test_a_paragraph_ends_where_it_ended_and_the_note_goes_after_the_last_word_of_the_voice():
    said = f"Oi, Bia!\n\n{TRUE} {PRICE}\n\nThe uniform is blue."
    assert after(a_pass(said), a_pass("", attempt(REFUSED))) == f"Oi, Bia!\n\n{TRUE}\n\nThe uniform is blue."
    ctx = a_pass(f"{TRUE} {PRICE}\n\n{OURS}", voice=f"{TRUE} {PRICE}")
    assert after(ctx, a_pass("", attempt(REFUSED), calls=(read("nothing found"),))) == f"{TRUE}\n\n{NOTE}\n\n{OURS}"


def test_the_note_is_said_once_and_only_when_something_was_read():
    ctx = a_pass(f"{TRUE} {PRICE} The kit is $ 90.", attempt(ANOTHER), approved=False, calls=(read("nothing found"),),
                 **{mk.VOICE_CORRECTION: {"reason": ANOTHER}})
    wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="")
    assert after(ctx, a_pass("", attempt(REFUSED))) == f"{TRUE}\n\n{NOTE}"
    assert after(a_pass(f"{TRUE} {PRICE}"), a_pass("", attempt(REFUSED))) == TRUE


# ── nothing left ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("says", [PRICE, f"Good morning! {PRICE}", f"Oi, Bia! {PRICE} Anything else?"])
def test_with_nothing_left_the_reply_is_the_sentence_you_gave(says):
    refused = a_pass("", attempt(REFUSED), calls=(read("nothing found"),))
    ctx = a_pass(says)
    assert after(ctx, refused) == NOTHING_LEFT and wh.nothing_was_left(ctx.metadata)
    assert wh.retention_trace_section(ctx.metadata[wh.EXHAUSTION_RETENTION_KEY]) == {
        "outcome": "rejected_claim_withheld", "withheld": 1, "nothing_left": True}
    assert after(a_pass(says), refused, only_cut=True) == NOT_DONE
    assert after(a_pass(f"{says}\n\n{OURS}", voice=says), refused, only_cut=True) == f"{NOT_DONE}\n\n{OURS}"
    assert after(a_pass(PRICE), refused, use=spec(nothing_left="", says_nothing=None)) == NOTE
    assert after(a_pass(PRICE), a_pass("", attempt(REFUSED)), use=spec(nothing_left="", not_done="", says_nothing=None), only_cut=True) == NO_READ


def test_the_rule_over_one_pass_says_the_same_sentence_when_only_courtesy_is_left():
    for says in (PRICE, f"Good morning! {PRICE}"):
        for calls in ((), (read("nothing found"),)):
            ctx = turn(*calls, reply=says, critique=REFUSED)
            assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="")
            assert ctx.superego_result.response == NOTHING_LEFT and wh.nothing_was_left(ctx.metadata)
    ctx = turn(reply=f"{TRUE} {PRICE}", critique=REFUSED)
    assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="")
    assert ctx.superego_result.response == TRUE and not wh.nothing_was_left(ctx.metadata)


def test_CONTROL_a_spec_that_does_not_say_what_nothing_is_keeps_the_greeting_and_the_record_of_always():
    plain = spec(says_nothing=None, nothing_left="", not_done="")
    ctx = turn(reply=f"Good morning! {PRICE}", critique=REFUSED)
    wh.withhold_rejected_claims(ctx, plain, already_replaced=False, contact="")
    assert ctx.superego_result.response == "Good morning!"
    ctx = turn(reply=PRICE, critique=REFUSED)
    wh.withhold_rejected_claims(ctx, plain, already_replaced=False, contact="")
    assert (ctx.superego_result.response, ctx.metadata[wh.EXHAUSTION_RETENTION_KEY]) == (
        NO_READ, {"outcome": "rejected_claim_withheld", "withheld": 1})


@pytest.mark.parametrize("name", ["nothing_left", "not_done"])
def test_a_sentence_of_blanks_is_refused_and_one_left_out_is_not(name):
    for blank in (" ", "\n", None, 3):
        with pytest.raises(ValueError, match=name):
            spec(**{name: blank})
    assert getattr(spec(**{name: ""}), name) == ""
    for meta in (None, {}, {wh.EXHAUSTION_RETENTION_KEY: {"nothing_left": True}}, {wh.EXHAUSTION_RETENTION_KEY: {
            "outcome": "rejected_claim_withheld", "withheld": 1, "nothing_left": 1}}):
        assert wh.nothing_was_left(meta) is False


# ── it never costs a turn, and the log carries no word of it ──────────────────────────────────

def test_a_check_that_could_not_be_made_withholds_the_reply_unless_you_chose_to_send_it(caplog):
    refused = a_pass("", attempt(REFUSED))
    for use in (spec(reader=reader(as_money=broken)), spec(executions=broken), spec(says_nothing=broken), spec(max_chars=10)):
        ctx = a_pass(f"{TRUE} {PRICE}", calls=(read("room 12"),))
        assert after(ctx, refused, use=use) == NOTHING_LEFT
        assert ctx.metadata[wh.EXHAUSTION_RETENTION_KEY] == {"outcome": "unchecked_reply_withheld", "withheld": None}
        assert wh.nothing_was_left(ctx.metadata), "not a word of the voice's is in it"
    with caplog.at_level(logging.INFO, logger="cogno_soma.reply.withheld"):
        caplog.clear()
        ctx = a_pass(f"{TRUE} {PRICE}")
        assert after(ctx, refused, use=spec(executions=broken, ship_unchecked=True)) == f"{TRUE} {PRICE}"
        assert after(a_pass(f"{TRUE} {PRICE}"), refused) == TRUE
    assert [record.getMessage() for record in caplog.records] == [
        "withheld_check_failed error=RuntimeError over=turn", "rejected_claim_withheld withheld=1 judged=True over=turn"]
    assert wh.EXHAUSTION_RETENTION_KEY not in ctx.metadata


def test_with_nothing_refused_nothing_of_yours_is_even_called():
    ctx = a_pass(f"{TRUE} {PRICE}", attempt("", approved=True), approved=True)
    assert wh.withhold_what_another_pass_refused(ctx, [ctx, a_pass("")], spec(executions=broken), voiced=broken, contact="",
                                                 action_asked=False) is None


@pytest.mark.parametrize("change", [lambda c: setattr(c, "superego_result", None), lambda c: setattr(c.superego_result, "blocked", True),
                                    lambda c: setattr(c.superego_result, "response", " \n"), lambda c: setattr(c, "metadata", None)],
                         ids=["no result", "blocked", "an empty reply", "no metadata"])
def test_a_turn_with_no_reply_of_the_voice_is_left_alone(change):
    ctx = a_pass(f"{TRUE} {PRICE}")
    change(ctx)
    assert wh.withhold_what_another_pass_refused(ctx, [ctx, a_pass("", attempt(REFUSED))], spec(), voiced=lambda one: "", contact="",
                                                 action_asked=False) is None


def test_a_ledger_nobody_can_read_refuses_nothing():
    for ledger in (None, "x", {}, [None, 3], [{"approved": None, "critique": REFUSED}], [attempt("")], [attempt(None)]):
        other = a_pass("Nothing else.")
        other.metadata[mk.JUDGE_ATTEMPTS] = ledger
        assert after(a_pass(f"{TRUE} {PRICE}"), other) == f"{TRUE} {PRICE}"


# ── the rule over ONE pass, which gained some of these ────────────────────────────────────────

def test_a_total_goes_with_the_one_price_beside_it():
    says = f"{TRUE} It is 3 payments of $ 40. The total is $ 120."
    assert after(a_pass(says), a_pass("", attempt("$ 40 is in no result"))) == TRUE
    assert after(a_pass(says, calls=(read("$ 40"),)), a_pass("", attempt("$ 40 is in no result"))) == says


@pytest.mark.parametrize("claim,critique", [
    ("The class is on 20/09 {}.", "20/09 is in no result"), ("The fee is $ 1.200 {}.", "$ 1.200?"), ("It is on day 20 {}.", "day 20")])
def test_a_known_telephone_takes_nothing_that_is_written_before_it(claim, critique):
    for number in ("(11 97000-1111)", "11 97000-1111"):
        says, refused = f"{TRUE} {claim.format(number)}", a_pass("", attempt(critique))
        assert after(a_pass(says, calls=(read("tel 11 97000-1111"),)), refused) == f"{TRUE}\n\n{NOTE}"
        assert after(a_pass(says, approved=True, draft="tel 11 97000-1111"), refused) == TRUE


@pytest.mark.parametrize("says,value", [("The test is on 23/09.", "September 23"), ("The telephone is (11) 97000-1111.", "+55" "119" "70001111"),
                                        ("The document is 12.345.678/0001-95.", "12345678" "0001" "95")],
                         ids=["a date in words", "a telephone with no spaces", "a document with no marks"])
def test_the_rule_over_one_pass_finds_a_value_the_critique_writes_another_way(says, value):
    ctx = turn(reply=f"{TRUE} {says}", critique=f"{value} is in no read of this turn.")
    assert wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="") and ctx.superego_result.response == TRUE


@pytest.mark.parametrize("says,found", [("The telephone is (11) 97000-1111.", "phone (11) 97000-1111"),
                                        ("The number is 2031-000123.", "number 2031-000123")], ids=["a telephone", "a number"])
def test_CONTROL_a_value_that_is_cited_whole_and_was_read_stays_whatever_the_next_line_of_the_read_starts_with(says, found):
    """Read together, the number and the "7" below it were one longer number, that nobody wrote."""
    ctx = turn(read(f"{found}\n7 places\n19:30"), read("7 classes"), reply=f"{TRUE} {says}", critique=f"{found.split(' ', 1)[1]} is in no read.")
    assert not wh.withhold_rejected_claims(ctx, spec(), already_replaced=False, contact="")
    assert after(a_pass(f"{TRUE} {says}"), a_pass("", attempt(f"{found} is in no read."), calls=(read(f"{found}\n7 places"),))) == f"{TRUE} {says}"


@pytest.mark.parametrize("text,values", [
    ("1. A aula custa 45. 2. O kit custa 90.", "A aula custa 45. O kit custa 90."), ("1) Class 2) Kit\n3) Test", "Class Kit\nTest"),
    ("The kit is:\n95.", "The kit is:\n95.")])
def test_only_the_numbers_that_count_the_items_of_a_list_are_no_values(text, values):
    assert without_numbering(text) == values
