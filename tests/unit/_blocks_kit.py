"""Invented wording and small doubles shared by the tests of ``cogno_soma.blocks``."""

from __future__ import annotations

import unicodedata
from dataclasses import FrozenInstanceError, fields, replace
from types import SimpleNamespace

import pytest

from cogno_soma.blocks import arc, did_you_mean, environment, next_step, original, waived

#: What a hostile text carries: a header the prompt renders, and the end of the fence around data.
HEADER = "# Task"
FENCE = "</context_data>"


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def name_form(value, limit: int) -> str:
    """A host's form of a name: one line, no square bracket, cut at ``limit``."""
    text = " ".join(str(value or "").split()).replace("[", "(").replace("]", ")")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def search_name(query, entries, said=""):
    """A host's rule: the same name whatever its accents, or whole inside what was said; it
    suggests the names that share a word with either."""
    said, query = fold(said), fold(query)
    options = [SimpleNamespace(id=i, label=n, score=0.5) for i, n in entries
               if set(fold(n).split()) & set(f"{query} {said}".split())]
    sure = [o for o in options if fold(o.label) == query or fold(o.label) in said]
    return SimpleNamespace(outcome="sure" if len(sure) == 1 else "ask" if options else "none",
                           chosen=sure[0] if len(sure) == 1 else None, options=options)


def refuses_what_it_cannot_say(wording, optional=()):
    """Every sentence of a wording is checked when it is made: a blank one is refused, and so is
    one that lost, or gained, a placeholder. And it cannot be changed after that."""
    for field in fields(wording):
        text = getattr(wording, field.name)
        with pytest.raises(FrozenInstanceError):
            setattr(wording, field.name, text)
        if field.name in optional or not isinstance(text, str):
            continue
        for bad in (" ", *([text.replace("{", "("), text + "{more}"] if "{" in text else [])):
            with pytest.raises(ValueError, match=f"{type(wording).__name__}.{field.name} "):
                replace(wording, **{field.name: bad})


def turn(reply=None, *, text="", held=None, metadata=None):
    return SimpleNamespace(
        user_input=text, metadata={} if metadata is None else metadata,
        superego_result=None if reply is None else SimpleNamespace(response=reply),
        ego_result=SimpleNamespace(pending_confirmation=held or []))


ARC = arc.ArcWording(
    header="[PLAN] {answered} answered so far:", answered="ANSWERED", waiting="waiting for",
    next_question="next", order="Do not ask again.",
    order_by_reference="Do not ask again; the answers are in {answers}.",
    cadence=" Then sum up.", answers_tag="PLAN answers")

QUESTIONS = (arc.Question("crop", "what they grow", ("what do you grow",)),
             arc.Question("area", "how big the field is", ("how many acres", "how big")),
             arc.Question("water", "where the water comes from", ("the water",)))

ENVIRONMENT = environment.EnvironmentWording(
    header="[HERE] quote these.", persona="You: {name}", today="[DAY] {iso} ({weekday})",
    local_day="[SPOKEN] {date}", time="Clock: {time} ({zone})", contact="With: {name}, {role}",
    contact_by_reference="With: the name is in {ref}, {role}", contact_tag="PERSON",
    unknown_contact="somebody new", channel="By: {channel}", company="For: {name}",
    rule=("These are verified.", "Nothing else is."))

NEXT = next_step.NextStepWording(
    header="[NEXT]", company="- {subject}: check the register first.",
    schedule="- {subject}: check the calendar first.", closing="Ask one thing.")

ORIGINAL = original.OriginalWording(
    tag="ORIGINAL", shown="They wrote: «{message}».", by_reference="What they wrote is in {ref}.",
    instruction="Copy from it.")

QUESTION = did_you_mean.DidYouMeanWording("No {what} here. One of these: {options}?", "such thing")

WAIVED = waived.LinkWaivedWording(
    tag="NO LINK", data_tag="NO LINK request", shown="They asked («{request}»).",
    by_reference="The request is in {ref}.", instruction="Send it without.")
