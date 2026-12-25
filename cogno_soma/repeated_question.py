"""Drop the question a reply REPEATS from the agent's previous reply.

A persona that closes every reply with the same diagnosis question ends up asking it over and
over, whatever the contact answered. A guard against a repeated REPLY does not see it: the reply
answers afresh and only its last sentence is old.

The rule, once the voice has written:

* An interrogative sentence of the reply (a run that ends in ``?``) with at least
  :data:`MIN_CONTENT_WORDS` content words is dropped when those words overlap with ANY question of
  the previous reply at :data:`JACCARD` or more.
* The first occurrence stays, because there is no earlier question to match it. A real follow-up
  stays too: it shares too few content words.
* A reply that was ONLY the repeated question comes back empty with ``dropped=True``, and the
  caller decides: sending nothing is worse than asking twice.

What a word is, and which words carry no meaning, belong to the language and to the application's
own ranking, so ``tokens`` and ``stopwords`` are parameters with no default. Pass the pair the rest
of your deployment uses (``cogno_engram.lexical`` has one): two definitions of a word disagree
about the same sentence.

Pure. Where the previous reply comes from (:func:`cogno_soma.session_state.last_reply`, a room's
buffer) is the caller's.
"""

from __future__ import annotations

import re
from typing import Callable, Collection, Iterable

__all__ = ["JACCARD", "MIN_CONTENT_WORDS", "QUESTION_SEGMENT", "Tokenizer",
           "drop_repeated_question", "tidy_after_cut"]

#: A text's words, in order, folded the way the caller compares words.
Tokenizer = Callable[[str], Iterable[str]]

#: A question with fewer content words than this is a courtesy ("All good?"), not a question worth
#: weighing.
MIN_CONTENT_WORDS = 4
#: Two questions are the same one at this overlap of their content words (Jaccard) or more. 0.8
#: keeps a reworded follow-up out.
JACCARD = 0.8

#: One interrogative sentence: the run since the last sentence terminator, up to and including the
#: first ``?``. The greeting before a question is not part of it.
QUESTION_SEGMENT = re.compile(r"[^.!?\n]*\?")


def _question_spans(text: str, tokens: Tokenizer,
                    stopwords: "Collection[str]") -> "list[tuple[int, int, frozenset[str]]]":
    """Every question of ``text`` worth weighing, as ``(start, end, content words)`` over the
    original string, so the caller can cut it out."""
    out: "list[tuple[int, int, frozenset[str]]]" = []
    for m in QUESTION_SEGMENT.finditer(text or ""):
        words = frozenset(w for w in tokens(m.group(0)) if w not in stopwords)
        if len(words) >= MIN_CONTENT_WORDS:
            out.append((m.start(), m.end(), words))
    return out


def tidy_after_cut(text: str) -> str:
    """Close the gap a removed sentence leaves: runs of spaces collapse, the spaces around a
    newline go, three or more newlines become a blank line, and the whole is stripped. Public so
    that everything that cuts a sentence out of a reply closes the gap the same way."""
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def drop_repeated_question(reply: str, previous_reply: str, *, tokens: Tokenizer,
                           stopwords: "Collection[str]") -> "tuple[str, bool]":
    """``(the reply without its repeated questions, tidied; whether anything was dropped)``.

    With ``False`` the reply is the one handed in, byte for byte. With ``True`` and a blank text
    the reply was nothing but the repeated question."""
    previous = [words for _, _, words in _question_spans(previous_reply, tokens, stopwords)]
    if not previous:
        return reply, False
    # Neither side is ever empty (MIN_CONTENT_WORDS), so neither is the union.
    repeated = [(start, end) for start, end, words in _question_spans(reply, tokens, stopwords)
                if any(len(words & p) / len(words | p) >= JACCARD for p in previous)]
    if not repeated:
        return reply, False
    out = reply
    for start, end in reversed(repeated):
        out = out[:start] + out[end:]
    return tidy_after_cut(out), True
