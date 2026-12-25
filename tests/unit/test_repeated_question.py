"""A question the agent already asked in its previous reply is dropped from this one."""

from __future__ import annotations

import re

import pytest

from cogno_soma.repeated_question import (JACCARD, MIN_CONTENT_WORDS, QUESTION_SEGMENT,
                                          drop_repeated_question, tidy_after_cut)

STOPWORDS = {"the", "do", "you", "your", "to", "of", "in", "how", "what", "which", "are", "a"}


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def drop(reply, previous):
    return drop_repeated_question(reply, previous, tokens=tokens, stopwords=STOPWORDS)


CHANNELS = "Through which channels do your customers usually reach the shop today?"
DIAGNOSIS = "How are you attracting new customers in your business currently?"


def test_the_question_of_the_previous_reply_is_dropped():
    assert drop("Good, that works. " + CHANNELS, "Nice idea. " + CHANNELS) == (
        "Good, that works.", True)


def test_case_and_function_words_do_not_make_it_another_question():
    again = "And through WHICH channels do customers usually reach your shop today?"
    assert drop("Right. " + again, CHANNELS) == ("Right.", True)


def test_any_question_of_the_previous_reply_counts():
    previous = f"{DIAGNOSIS} Tell me more. {CHANNELS}"
    assert drop(f"One. {CHANNELS} Two. {DIAGNOSIS} Three.", previous) == ("One. Two. Three.", True)


def test_a_new_question_beside_the_repeated_one_stays():
    assert drop(f"{CHANNELS} {DIAGNOSIS}", CHANNELS) == (DIAGNOSIS, True)


@pytest.mark.parametrize("reply,previous", [
    ("Sure. " + CHANNELS, ""),                                      # nothing said before
    ("Sure. " + CHANNELS, "Welcome! Tell me what you need."),       # nothing asked before
    ("Perfect. " + DIAGNOSIS, CHANNELS),                            # another question
    ("Great, all set.  Two spaces  stay.", CHANNELS),               # nothing asked now
    ("Done. All good now?", "Done. All good now?"),                 # a courtesy, under the floor
], ids=["first turn", "first question", "another question", "no question", "courtesy"])
def test_anything_else_is_left_byte_for_byte(reply, previous):
    assert drop(reply, previous) == (reply, False)


def test_a_reply_that_was_only_the_question_comes_back_empty_and_says_so():
    assert drop(CHANNELS, "Welcome. " + CHANNELS) == ("", True)


def test_no_text_at_all():
    assert drop("", CHANNELS) == ("", False)
    assert drop(None, None) == (None, False)


# ── the two numbers ────────────────────────────────────────────────────────────────────────

def test_the_floor_is_on_content_words():
    at_floor = "red green blue black?"
    assert len(tokens(at_floor)) == MIN_CONTENT_WORDS
    assert drop("Ok. " + at_floor, at_floor) == ("Ok.", True)
    under = "are the red green blue?"
    assert drop("Ok. " + under, under) == ("Ok. " + under, False)


def test_the_overlap_is_measured_on_both_sides():
    previous = "one two three four five?"
    assert JACCARD == 0.8
    assert drop("one two three four?", previous) == ("", True)                    # 4 of 5
    assert drop("one two three four six?", previous)[1] is False                  # 4 of 6
    assert drop("one two three four five six seven?", previous)[1] is False       # 5 of 7


def test_the_callers_words_decide():
    """The same pair is a repeat under one tokenizer and not under the other, and the stop words
    are what puts a courtesy under the floor."""
    a, b = "Any allergies, dear guests?", "Any allergy, dear guest?"
    assert drop(a, b) == (a, False)
    singular = {"allergies": "allergy", "guests": "guest"}
    assert drop_repeated_question(a, b, stopwords=(),
                                  tokens=lambda t: [singular.get(w, w) for w in tokens(t)]) == (
        "", True)
    assert drop_repeated_question(b, b, tokens=tokens, stopwords=("any",)) == (b, False)


def test_the_words_have_no_default():
    with pytest.raises(TypeError):
        drop_repeated_question(CHANNELS, CHANNELS)


# ── the two pieces other cuts share ────────────────────────────────────────────────────────

def test_a_question_segment_starts_after_the_last_terminator():
    text = "Hello. Fine! Which one?\nThis one?? no"
    assert QUESTION_SEGMENT.findall(text) == [" Which one?", "This one?", "?"]


def test_the_gap_is_closed():
    assert tidy_after_cut("  a  \t b \n\n\n\n c\n d  ") == "a b\n\nc\nd"
