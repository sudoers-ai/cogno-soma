"""The prompt guard, over what a text LOOKS like and not only over the characters it is made of.

``cogno-anima`` owns the guard and the tables of what it reserves. It reads a text as written: a
line begins after ``\\n``, a header is its own ASCII letters. A model reads more than that. A line
separator of Unicode also begins a line, and a header with a letter borrowed from another script,
a symbol in a letter's place, or a character of no width inside it, still says what it says.

:func:`defang` is that guard and then the same three rules over the SKELETON of the text: every
character as the plain one it looks like, every line break as one, and whatever shows no ink as a
gap, which a reader may take for a blank or for nothing. The reserved words are read off the tables
of ``cogno-anima``, never copied. Nothing is deleted: a header gets a backslash before it, and a
fence tag or a marker gets parentheses for brackets, on the characters the text really has.

A text with none of these comes back as it was, and a second pass changes nothing.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Iterator

from cogno_anima.security.prompt_guard import (FENCE_TAGS, defang_structure, reserved_headers,
                                               reserved_markers)

#: The plain character, and the ones of other scripts that are drawn like it. Only what Unicode's
#: own compatibility forms (full width, small, mathematical, ligatures) do not already say.
_LOOKS_LIKE = {
    "a": "аαɑᴀ", "b": "ьƅʙв", "c": "сςϲᴄⲥ", "d": "ԁɗᴅ", "e": "еҽєεɛᴇ", "f": "ƒքꜰ", "g": "ɡցɢ",
    "h": "һհʜн", "i": "іıιɩɪ", "j": "јϳȷᴊ", "k": "кκᴋⲕ", "l": "ӏǀʟ", "m": "мᴍ", "n": "ոռηɴп",
    "o": "оοօσᴏ", "p": "рρᴘⲣ", "q": "ԛգզ", "r": "гᴦʀⲅ", "s": "ѕʂꜱƽ", "t": "тτᴛŧ", "u": "υսᴜʋ",
    "v": "ѵνᴠ", "w": "ѡԝաωᴡ", "x": "хχ×", "y": "уγүʏყ", "z": "ᴢʐζ",
    "A": "АΑᎪ", "B": "ВΒᏴ", "C": "СϹᏟ", "D": "Ꭰ", "E": "ЕΕᎬ", "F": "Ϝᖴ", "G": "ԌᏀ", "H": "НΗᎻ",
    "I": "ІΙӀ", "J": "ЈᎫͿ", "K": "КΚᏦ", "L": "Ꮮᒪ", "M": "МΜᎷϺ", "N": "Ν", "O": "ОΟՕ", "P": "РΡᏢ",
    "Q": "Ԛ", "R": "ᎡᏒᖇ", "S": "ЅᏚՏ", "T": "ТΤᎢ", "U": "Սᑌ", "V": "ѴᏙ", "W": "ԜᎳ", "X": "ХΧ",
    "Y": "ΥҮУᎽ", "Z": "ΖᏃ",
    "#": "♯⌗⋕⧣", "'": "’‘ʼ′", "/": "⁄∕⧸╱⟋〳㇓丿ノ",
    "<": "‹〈⟨❬❮⧼˂ᐸ«《⟪❰⦑≪⋘≺⋖", ">": "›〉⟩❭❯⧽˃ᐳ»》⟫❱⦒≫⋙≻⋗",
    "[": "⟦【〔〖⦋⁅❲〚⟬⦍⦏「『⌈⌊", "]": "⟧】〕〗⦌⁆❳〛⟭⦎⦐」』⌉⌋",
}
_PLAIN = {twin: plain for plain, twins in _LOOKS_LIKE.items() for twin in twins}
# The capitals on a black circle, on a black square and of the flags, which Unicode calls symbols.
_PLAIN.update({chr(first + i): chr(ord("A") + i)
               for first in (0x1F150, 0x1F170, 0x1F1E6) for i in range(26)})

#: No ink, though a category does not say so: fillers, the empty cell of Braille, the null notehead,
#: and what Unicode keeps for characters that are not drawn, assigned or not.
_NO_INK = re.compile("[\u115f\u1160\u2800\u3164\uffa0\U0001d159\u180b-\u180f\u2065\ufff0-\ufff8"
                     "\ufdd0-\ufdef\U000e0000-\U000e0fff]")
#: What shows no ink: a reader may take it for a blank or for nothing, so it counts both ways.
_GAP = "\x1f"
#: A letter of another script with no plain twin here. It may stand for one letter of a word.
_ANY = "\ufffd"
#: A symbol, or a code point a font may draw as anything. It may stand for a letter inside a word,
#: but it does not carry a word on: a header with a star after it is that header.
_SIGN = "\ufffc"


@lru_cache(maxsize=4096)
def _seen_as(char: str) -> str:
    """What one character is read as: a plain one, ``\\n`` for whatever ends a line, :data:`_GAP`
    for what shows no ink, and :data:`_ANY` or :data:`_SIGN` for what this cannot name."""
    if " " <= char <= "~":
        return char
    if char.splitlines() == [""]:
        return "\n"
    if char == "\t":
        return " "
    if char in _PLAIN:
        return _PLAIN[char]
    kind = unicodedata.category(char)
    if (kind in ("Cc", "Cf", "Cs", "Mn", "Me") or char.isspace() or _NO_INK.match(char)
            or ord(char) & 0xFFFE == 0xFFFE):
        return _GAP
    if kind == "Pc":
        return "_"
    parts = [_PLAIN.get(c, c) for c in unicodedata.normalize("NFKD", char)
             if not unicodedata.combining(c)]
    return "".join(c if c.isascii() else _ANY if c.isalnum()
                   else _SIGN if unicodedata.category(c) in ("Sm", "Sc", "Sk", "So", "Co", "Cn")
                   else c for c in parts)


def _any_of(words: "tuple[str, ...]", blank: str, *, exact: bool = False) -> str:
    """``words`` as a pattern: each character with any gaps after it, and each blank as a run of
    ``blank``. Unless ``exact``, a letter (or the low line of a tag) is itself or one of no name.

    A gap goes with the blank beside it and never with the letter too: a long run is read once."""
    def one(c: str) -> str:
        return f"[{c}{_ANY}{_SIGN}]" if not exact and (c.isalpha() or c == "_") else re.escape(c)
    return "|".join(blank.join(f"{_GAP}*".join(map(one, part)) for part in word.split(" "))
                    for word in sorted(words, key=len, reverse=True))


@lru_cache(maxsize=1)
def _patterns() -> "tuple[re.Pattern[str], re.Pattern[str], re.Pattern[str], re.Pattern[str]]":
    """Header as written, header by its look, fence tag, marker. All four read a skeleton."""
    headers, blank, end = reserved_headers(), f"[ {_GAP}]", rf"(?![\w{_ANY}])"
    written, by_look = (_any_of(headers, f"{blank}+", exact=exact) for exact in (True, False))
    # A gap is white space to a pattern, so `\s` is a blank, a gap or the end of a line.
    tag = _any_of(FENCE_TAGS, r"\s+")
    marker = _any_of(tuple(m.strip("[]") for m in reserved_markers()), r"\s+")
    return (re.compile(rf"(?m)^{blank}*(?P<word>{written}){end}"),
            re.compile(rf"(?mi)^{blank}*(?P<word>{by_look}){end}"),
            re.compile(rf"(?i)(?P<open><)\s*(?:/\s*)?(?P<word>{tag})(?:[^<>]*(?P<close>>))?"),
            re.compile(rf"(?i)(?P<open>\[)\s*(?P<word>{marker})\s*(?P<close>\])"))


@lru_cache(maxsize=1)
def _reach() -> int:
    """How many characters WITH INK of the text below may finish what the text above began: the
    longest reserved word, and a few more for the signs around it and the end of the word."""
    return 8 + max(map(len, (*reserved_headers(), *reserved_markers(), *FENCE_TAGS)))


def _reads_as_the_word(match: "re.Match[str]") -> bool:
    """At least half of the letters are the word's own: the rest may be ones of no name."""
    letters = [c for c in match["word"] if c.isalpha() or c in (_ANY, _SIGN)]
    return sum(c in (_ANY, _SIGN) for c in letters) * 2 <= len(letters)


def _marks(text: str, skeleton: str, at: "list[int]") -> "Iterator[tuple[int, str]]":
    """``(position in text, what goes there)``, for a skeleton whose characters come from ``at``."""
    header, header_by_look, fence, marker = _patterns()
    for match in header.finditer(skeleton):
        yield at[match.start("word")], "\\"
    for match in header_by_look.finditer(skeleton):
        # An ordinary text may say "# task": only its own letters, or a disguise, are the header.
        first, last = at[match.start("word")], at[match.end("word") - 1]
        if not text[first:last + 1].isascii() and _reads_as_the_word(match):
            yield first, "\\"
    for pattern in (fence, marker):
        for match in pattern.finditer(skeleton):
            if _reads_as_the_word(match):
                yield at[match.start("open")], "("
                if match["close"]:
                    yield at[match.start("close")], ")"


def defang(text: str, below: str = "") -> str:
    """``text`` with no reserved header at the start of a line, no fence tag and no marker, neither
    as written nor by its look. The words stay readable.

    ``below`` is what will come right after ``text``: it is read and not changed, so that ``text``
    does not open what ``below`` would finish. It is read as far as a reserved word could go, and
    that is counted in characters that show ink: blanks, line breaks and gaps are skipped, not
    counted, or a long run of them would hide the end of the word."""
    text = defang_structure(text)
    if text.isascii() and not any(c in text for c in "#<["):
        return text
    whole = text + below
    skeleton: "list[str]" = []
    at: "list[int]" = []
    ink = _reach()
    for i, char in enumerate(whole):
        if ink <= 0:
            break
        for plain in _seen_as(char):
            skeleton.append(plain)
            at.append(i)
            if i >= len(text) and not plain.isspace():      # a gap is a space to Python, too
                ink -= 1
    marks = {i: mark for i, mark in _marks(whole, "".join(skeleton), at) if i < len(text)}
    if not marks:
        return text
    out, done = [], 0
    for i in sorted(marks):
        out.append(text[done:i] + marks[i])
        done = i if marks[i] == "\\" else i + 1
    return "".join(out) + text[done:]
