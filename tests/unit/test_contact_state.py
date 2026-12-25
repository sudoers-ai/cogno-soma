"""The contact's emotional neutral: a moving average with no model, that never raises."""

import copy
import json
import math

import pytest
from cogno_anima import vocab

from cogno_soma.contact_state import DEFAULT_ALPHA, arousal_of, update_baseline, valence_of


def test_valence_follows_the_core_vocabulary():
    assert valence_of("POSITIVE") == 1.0 and valence_of("FRUSTRATED") == -1.0
    assert valence_of("frustrated") == -1.0            # case does not matter
    assert valence_of("") == 0.0 and valence_of("WHATEVER") == 0.0
    assert all(valence_of(s) == v for s, v in vocab.SENTIMENT_VALENCE.items())


def test_the_first_turn_seeds_the_state_and_later_turns_move_it_by_alpha():
    first = update_baseline(None, "POSITIVE", "hello there!!")
    assert first == {"schema": 1, "valence_ema": 1.0, "n": 1, "len_mean": 13.0,
                     "arousal_ema": arousal_of("hello there!!", "POSITIVE", 0.0)}
    second = update_baseline(first, "FRUSTRATED", "it does not work")
    assert second["n"] == 2
    assert second["valence_ema"] == pytest.approx(
        (1 - DEFAULT_ALPHA) * 1.0 + DEFAULT_ALPHA * -1.0, abs=1e-4)
    assert second["len_mean"] == pytest.approx(0.8 * 13 + 0.2 * 16, abs=0.05)
    # about ten messages weigh: after ten of them a POSITIVE seed is mostly forgotten
    state = first
    for _ in range(10):
        state = update_baseline(state, "FRUSTRATED", "again")
    assert state["valence_ema"] < -0.7 and state["n"] == 11


def test_who_always_complains_settles_at_a_low_neutral():
    state = None
    for _ in range(20):
        state = update_baseline(state, "FRUSTRATED", "this is absurd, again!!")
    assert state["valence_ema"] == pytest.approx(-1.0, abs=1e-3)
    assert state["arousal_ema"] > 0.5                  # loud by temperament, not by the day


def test_a_smaller_alpha_moves_the_neutral_less():
    seed = update_baseline(None, "POSITIVE", "hello")
    assert update_baseline(seed, "FRUSTRATED", "x", alpha=0.1)["valence_ema"] == 0.8
    assert update_baseline(seed, "FRUSTRATED", "x", alpha=0.5)["valence_ema"] == 0.0
    # 1.0 is the edge that is allowed: only the last message counts
    assert update_baseline(seed, "FRUSTRATED", "x", alpha=1.0)["valence_ema"] == -1.0


# ── the intensity ──────────────────────────────────────────────────────────────────────────

def test_arousal_reads_emphasis_and_length_against_the_contacts_own_mean():
    quiet = arousal_of("can you book thursday", "NEUTRAL", 20.0)
    loud = arousal_of("NEED IT BOOKED TODAY!!! URGENT!!!", "URGENT", 20.0)
    assert 0.0 <= quiet < loud <= 1.0
    # the same text is MORE intense from a terse contact than from a talkative one
    text = "look, I would like to understand how all of this works before I decide"
    assert arousal_of(text, "NEUTRAL", 15.0) > arousal_of(text, "NEUTRAL", 200.0)
    assert arousal_of("", "NEUTRAL", 0.0) == 0.1       # no text, no mean: the activation alone


def test_the_weights_of_the_three_cues():
    assert arousal_of("again", "NEUTRAL", 0) == 0.1                 # 0.5 * 0.2
    assert arousal_of("again", "UNHEARD OF", 0) == 0.15             # 0.5 * 0.3, the unknown
    assert arousal_of("again!", "NEUTRAL", 0) == 0.4                # + 0.3 * emphasis
    assert arousal_of("again", "NEUTRAL", 5 / 3) == 0.3             # + 0.2 * length, at 3x


def test_emphasis_is_not_counted_twice_and_acronyms_are_not_shouting():
    assert arousal_of("really?!", "NEUTRAL", 0) == arousal_of("really!", "NEUTRAL", 0)
    assert arousal_of("come!!!", "NEUTRAL", 0) == arousal_of("come!", "NEUTRAL", 0)
    calm = arousal_of("are the PDF and the CSV in the ZIP?", "NEUTRAL", 0)
    loud = arousal_of("TROQUEM ESSA LÂMPADA AMANHÃ", "NEUTRAL", 0)      # accented capitals count
    assert calm == 0.1 and loud == 0.4
    assert arousal_of("AGORA", "NEUTRAL", 0) == 0.1                     # one word is not a message


@pytest.mark.parametrize("text,arousal", [
    ("come AGORA", 0.4),                              # half the words in capitals: shouting
    ("please do come here AGORA", 0.1),               # one in five is not
    ("CSV ZIP", 0.1),                                 # three letters are an acronym
    ("one two three four five six!", 0.25),           # one mark in six words: half the emphasis
])
def test_where_emphasis_begins(text, arousal):
    assert arousal_of(text, "NEUTRAL", 0) == arousal


# ── the state ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [{"valence_ema": "x"}, {"valence_ema": math.nan, "n": 3},
                                 {"arousal_ema": math.nan, "n": 3}, {"n": -1},
                                 {"len_mean": None, "n": 2}, "not a dict", 42], ids=repr)
def test_an_unreadable_state_restarts_instead_of_raising(bad):
    assert update_baseline(bad, "NEUTRAL", "hi") == update_baseline(None, "NEUTRAL", "hi")


def test_the_values_stay_in_range_and_the_previous_state_is_untouched():
    prev = {"valence_ema": 5.0, "arousal_ema": -3.0, "n": 7, "len_mean": 10}
    before = copy.deepcopy(prev)
    state = update_baseline(prev, "POSITIVE", "!!!!!!!!", now="2030-01-02T12:00:00+00:00")
    assert state["valence_ema"] == 1.0 and state["arousal_ema"] == 0.0 and state["n"] == 8
    assert state["updated_at"] == "2030-01-02T12:00:00+00:00"
    assert json.loads(json.dumps(state)) == state and prev == before
    assert "updated_at" not in update_baseline(prev, "POSITIVE", "x")


def test_no_text_is_a_turn_of_length_zero():
    assert update_baseline(None, "NEUTRAL", None)["len_mean"] == 0.0


def test_the_core_takes_the_state_once_it_is_old_enough():
    """The contract with the reader: the voice validates the carrier with this same function and
    reads the persona as declared until the neutral has enough turns behind it."""
    state = None
    for turn in range(1, vocab.CONTACT_STATE_MIN_TURNS + 1):
        assert vocab.sanitize_contact_state(state) is None
        state = update_baseline(state, "FRUSTRATED", "again")
    read = vocab.sanitize_contact_state(state)
    assert read["valence_ema"] == state["valence_ema"] == -1.0
