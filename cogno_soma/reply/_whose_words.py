"""Which words of a reply the voice wrote, for a rule that may take out only those.

What the person reads may have sentences of the application's beside the words of the model: a correction, a
note, a line about what is pending. A rule that weighs what the MODEL says has no business in them.
"""

from __future__ import annotations

import re
from typing import Collection, Optional, Sequence

from cogno_soma.reply._passages import passages

_BLANK_LINE = re.compile(r"(\n[^\S\n]*\n\s*)")
_A_SENTENCE_ENDS = re.compile(r"(?<=[.!?…])\s+|\n")


def whose_words(reply: str, voice: Optional[str]) -> "list[tuple[str, str, bool]]":
    """``[(passage, the white space after it, is it the voice's)]``. Joined, they are ``reply``.

    ``voice`` is all it wrote. With ``None`` nobody kept it, and every passage is read as the voice's. What an
    application adds is a paragraph of its own, so the paragraphs are told apart first: read together, a sentence
    of the application's after a list of the voice's would be the last item of it."""
    if voice is None:
        return [(passage, space, True) for passage, space in passages(reply)]

    def _hers(text: str) -> bool:
        return bool(text.strip()) and all(part.strip() in voice for part in _A_SENTENCE_ENDS.split(text))

    parts = _BLANK_LINE.split(reply)
    runs: "list[tuple[str, str, bool]]" = []
    for text, space in zip(parts[0::2], [*parts[1::2], ""]):
        hers = any(_hers(passage) for passage, _space in passages(text))
        if runs and hers and runs[-1][2]:
            text = runs[-1][0] + runs[-1][1] + text
            runs.pop()
        runs.append((text, space, hers))
    out: "list[tuple[str, str, bool]]" = []
    for text, space, hers in runs:
        pieces = passages(text) if hers else [(text, "")]
        out += [(passage, gap, hers and _hers(passage)) for passage, gap in pieces]
        if pieces:
            out[-1] = (out[-1][0], out[-1][1] + space, out[-1][2])
    return out


def put_together(pieces: "Sequence[tuple[str, str, bool]]", gone: "Collection[int]", note: str) -> str:
    """``pieces`` (:func:`whose_words`) without the ones in ``gone``, and ``note`` after the last word of the
    voice's. A paragraph still ends where the one that ended it went."""
    out: "list[list[str]]" = []
    last = -1
    for at, (text, space, hers) in enumerate(pieces):
        if at not in gone:
            out.append([text, space])
            last = len(out) - 1 if hers and text.strip() else last
        elif out and space.count("\n") > out[-1][1].count("\n"):
            out[-1][1] = space
    if note and last >= 0:
        out.insert(last + 1, [note, out[last][1] if last + 1 < len(out) else ""])
        out[last][1] = "\n\n"
    return "".join(text + space for text, space in out).strip()
