"""The prompt guard, over what a text LOOKS like and not only over the characters it is made of.

``cogno-anima`` owns the guard and the tables of what it reserves. It reads a text as written: a
line begins after ``\\n``, a header is its own ASCII letters. A model reads more than that. A line
separator of Unicode also begins a line, and a header with a letter borrowed from another script,
or with a character of no width inside it, still says what it says.

:func:`defang` is that guard and then the same three rules over the SKELETON of the text: every
character as the plain one it looks like, every line break as one, and what cannot be seen left
out. The reserved words are read off the tables of ``cogno-anima``, never copied. Nothing is
deleted: a header gets a backslash before it, and a fence tag or a marker gets parentheses for
brackets, on the characters the text really has.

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
    "#": "♯⌗⋕⧣", "'": "’‘ʼ′", "/": "⁄∕⧸╱⟋",
    "<": "‹〈⟨❬❮⧼˂ᐸ", ">": "›〉⟩❭❯⧽˃ᐳ", "[": "⟦【〔〖⦋⁅❲", "]": "⟧】〕〗⦌⁆❳",
}
_PLAIN = {twin: plain for plain, twins in _LOOKS_LIKE.items() for twin in twins}

#: Drawn as nothing, though Unicode files them as letters or symbols.
_BLANK_LETTERS = "\u115f\u1160\u3164\uffa0\u2800"
#: A letter of another script with no plain twin here. It may stand for one letter of a word.
_ANY = "\ufffd"


@lru_cache(maxsize=4096)
def _seen_as(char: str) -> str:
    """What one character is read as: a plain one, ``\\n`` for whatever ends a line, a space for
    any blank, ``""`` for what is not drawn, and :data:`_ANY` for a letter this cannot name."""
    if " " <= char <= "~":
        return char
    if char.splitlines() == [""]:
        return "\n"
    if char.isspace():
        return " "
    if char in _PLAIN:
        return _PLAIN[char]
    if char in _BLANK_LETTERS or unicodedata.category(char) in ("Cc", "Cf", "Mn", "Me"):
        return ""
    if unicodedata.category(char) == "Pc":
        return "_"
    parts = [_PLAIN.get(c, c) for c in unicodedata.normalize("NFKD", char)
             if not unicodedata.combining(c)]
    return "".join(c if c.isascii() else _ANY if c.isalnum() else c for c in parts)


def _loose(word: str) -> str:
    """``word`` as a pattern: a blank is any run of them, a letter is itself or one of no name."""
    return "".join(" +" if c == " " else f"[{c}{_ANY}]" if c.isalpha() else re.escape(c)
                   for c in word)


def _any_of(words: "tuple[str, ...]", blank: str = " +") -> str:
    longest_first = sorted(words, key=len, reverse=True)
    return "|".join(_loose(w).replace(" +", blank) for w in longest_first)


@lru_cache(maxsize=1)
def _patterns() -> "tuple[re.Pattern[str], re.Pattern[str], re.Pattern[str], re.Pattern[str]]":
    """Header as written, header by its look, fence tag, marker. All four read a skeleton."""
    headers = reserved_headers()
    written = "|".join(re.escape(h).replace(r"\ ", " +")
                       for h in sorted(headers, key=len, reverse=True))
    end = rf"(?![\w{_ANY}])"
    by_look, tag = _any_of(headers), _any_of(FENCE_TAGS)
    marker = _any_of(tuple(m.strip("[]") for m in reserved_markers()), blank=r"\s+")
    return (re.compile(rf"(?m)^ *(?P<word>{written}){end}"),
            re.compile(rf"(?mi)^ *(?P<word>{by_look}){end}"),
            re.compile(rf"(?i)(?P<open><)\s*(?:/\s*)?(?P<word>{tag})(?:[^<>]*(?P<close>>))?"),
            re.compile(rf"(?i)(?P<open>\[)\s*(?P<word>{marker})\s*(?P<close>\])"))


def _reads_as_the_word(match: "re.Match[str]") -> bool:
    """At least half of the letters are the word's own: the rest may be ones of no name."""
    letters = [c for c in match["word"] if c.isalpha() or c == _ANY]
    return letters.count(_ANY) * 2 <= len(letters)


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


def defang(text: str) -> str:
    """``text`` with no reserved header at the start of a line, no fence tag and no marker, neither
    as written nor by its look. The words stay readable."""
    text = defang_structure(text)
    if text.isascii() and not any(c in text for c in "#<["):
        return text
    skeleton: "list[str]" = []
    at: "list[int]" = []
    for i, char in enumerate(text):
        for plain in _seen_as(char):
            skeleton.append(plain)
            at.append(i)
    marks = dict(_marks(text, "".join(skeleton), at))
    if not marks:
        return text
    out, done = [], 0
    for i in sorted(marks):
        out.append(text[done:i] + marks[i])
        done = i if marks[i] == "\\" else i + 1
    return "".join(out) + text[done:]
