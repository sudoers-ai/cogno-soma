"""The contact's emotional NEUTRAL: a moving average per contact, with no model in it.

A person who complains by temperament has FRUSTRATED as a baseline, and a person who writes in
exclamation marks is not shouting. Read in the absolute, every message of theirs is an
emergency. So the host keeps, per contact, a moving average of the NER's sentiment (valence) and
of the message's intensity (arousal), and hands it to the turn as ``mk.CONTACT_STATE``: the voice
of ``cogno-anima`` then reads the turn as a DELTA against that contact's own normal, and ignores
the state while it is younger than the core's ``CONTACT_STATE_MIN_TURNS``.

One step, after each turn the contact spoke in::

    state = update_baseline(state, ctx.intent.sentiment, ctx.user_input, alpha=ALPHA)

Pure functions. The host owns the record: where the dict is kept, when it is read and written.

``valence_ema`` is what the voice reads. ``arousal_ema`` is the contact's habitual intensity, kept
for a delivery profile (energy, pace) and for whoever reads the series; no text branches on it.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from cogno_anima import vocab

__all__ = ["DEFAULT_ALPHA", "arousal_of", "update_baseline", "valence_of"]

#: How much ONE turn weighs in the average: the last ~10 messages make the neutral. A bad day
#: does not rewrite a temperament, and a real change shows within a week.
DEFAULT_ALPHA = 0.2

# How much each cue contributes to a message's intensity. Sentiments of high activation (pressed,
# playful, upset) are the strongest signal the pipeline already has; punctuation and capitals are
# the contact's own emphasis; length is read against the contact's OWN mean (a talkative person
# is not agitated, a terse one writing a wall of text is).
_ACTIVATION = {"URGENT": 0.9, "FRUSTRATED": 0.9, "PLAYFUL": 0.7, "NEGATIVE": 0.6,
               "POSITIVE": 0.6, "CURIOUS": 0.4, "NEUTRAL": 0.2}
_CAPS_WORD = re.compile(r"\b[A-ZÀ-Ý]{4,}\b")     # 4 letters up: a shorter one is an acronym
_BANG_RUN = re.compile(r"!+")                       # "!!!" and "?!" are ONE emphasis each


def valence_of(sentiment: str) -> float:
    """The NER sentiment as -1…+1 (the core's ``SENTIMENT_VALENCE``; unknown is 0)."""
    return vocab.SENTIMENT_VALENCE.get((sentiment or "").upper(), 0.0)


def arousal_of(text: str, sentiment: str, len_mean: float) -> float:
    """The message's intensity, 0…1.

    ``len_mean`` is the contact's own running mean length in characters; 0 means there is none
    yet, and length contributes nothing."""
    tokens = text.split()
    words = max(1, len(tokens))
    bangs = len(_BANG_RUN.findall(text))
    # Shouting is a property of the MESSAGE: half the words in capitals, not one acronym in a
    # calm sentence.
    caps_words = len(_CAPS_WORD.findall(text))
    shouting = 1.0 if words >= 2 and caps_words / words >= 0.5 else 0.0
    emphasis = min(1.0, bangs / words * 3.0 + shouting)
    activation = _ACTIVATION.get((sentiment or "").upper(), 0.3)
    if len_mean > 0:
        ratio = len(text) / len_mean
        length = min(1.0, max(0.0, (ratio - 1.0) / 2.0))       # 3x the usual length is 1.0
    else:
        length = 0.0
    return round(min(1.0, 0.5 * activation + 0.3 * emphasis + 0.2 * length), 3)


def update_baseline(prev: Optional[dict], sentiment: str, text: str, *,
                    alpha: float = DEFAULT_ALPHA, now: Optional[str] = None) -> "dict[str, Any]":
    """One step of the average: ``prev`` (``None`` on a first turn) and this turn give the new
    state. ``prev`` is not touched.

    The state is ``valence_ema`` (-1…1), ``arousal_ema`` (0…1), ``len_mean`` (characters, the
    length cue of :func:`arousal_of`), ``n`` (turns observed), ``schema`` and, when ``now`` is
    given, ``updated_at``. A ``prev`` that cannot be read (edited by hand, an older shape)
    restarts from this turn; it never raises.

    ``alpha`` has to be in (0, 1], and a host that takes it from its configuration checks it
    there. Both ends go wrong in silence and for good: 0 freezes the neutral on the contact's
    first message, and above 1 the average overshoots the samples instead of converging on them.
    One value for the whole deployment, too: the window is what "this contact's normal" means."""
    v = valence_of(sentiment)
    try:
        p_v = float((prev or {}).get("valence_ema", v))
        p_a = float((prev or {}).get("arousal_ema", 0.5))
        p_len = float((prev or {}).get("len_mean", 0.0))
        n = int((prev or {}).get("n", 0))
        if p_v != p_v or p_a != p_a or n < 0:                  # NaN or negative: restart
            raise ValueError
    except (TypeError, ValueError, AttributeError):
        p_v, p_a, p_len, n = v, 0.5, 0.0, 0
    a = arousal_of(text or "", sentiment, p_len)
    if n == 0:
        new_v, new_a, new_len = v, a, float(len(text or ""))
    else:
        new_v = (1 - alpha) * p_v + alpha * v
        new_a = (1 - alpha) * p_a + alpha * a
        new_len = (1 - alpha) * p_len + alpha * len(text or "")
    state: "dict[str, Any]" = {
        "schema": 1,                 # the valence scale is the core's; bump if it ever changes
        "valence_ema": round(max(-1.0, min(1.0, new_v)), 4),
        "arousal_ema": round(max(0.0, min(1.0, new_a)), 4),
        "len_mean": round(new_len, 1),
        "n": n + 1,
    }
    if now:
        state["updated_at"] = now
    return state
