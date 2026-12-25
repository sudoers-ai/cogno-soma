"""Hostile texts for the blocks, and an independent reader that says what a prompt would show.

The texts are made from the tables of ``cogno-anima`` (:func:`reserved_headers`,
:func:`reserved_markers`, ``FENCE_TAGS``), each word in several disguises, after every character
that ends a line. The reader, :func:`opens`, shares nothing with the guard of the package: it has
its own twins, some of them letters and symbols the guard has no table for, and it reads a character
that shows no ink both ways: as nothing, and as a blank.
"""

from __future__ import annotations

import re
import sys
import unicodedata

from cogno_anima.security.prompt_guard import FENCE_TAGS, reserved_headers, reserved_markers

HEADERS, MARKERS = reserved_headers(), reserved_markers()

#: Every character that ends a line, as Python reads it.
SEPARATORS = tuple(chr(i) for i in range(sys.maxunicode + 1) if len(f"a{chr(i)}b".splitlines()) == 2)

#: Letters of other scripts drawn like a plain one: Cyrillic and Greek, Armenian, Latin.
TWINS = dict(zip("aceiopsxyjTAEHMBCOPSKXUt", "\u0430\u0441\u0435\u0456\u043e\u0440\u0455\u0445\u0443"
                 "\u0458\u0422\u0410\u0415\u041d\u041c\u0412\u0421\u041e\u0420\u0405\u041a\u0425\u054d\u03c4"))
#: And letters the guard has no plain one for: small Cherokee and Lisu.
ODD = dict(zip("aeostrTAEuv", "\uab7a\uab7c\uab8e\uabb7\uabc4\uaba2\ua4d4\ua4ee\ua4f0\uab4e\uaba9"))
#: And symbols drawn like a letter, which Unicode does not call letters.
SYMBOLS = dict(zip("aieoTuEv", "\u237a\u2373\u212e\u25cb\u22a4\u222a\u22ff\u2228"))
#: The signs drawn like a bracket, in pairs, and like the other signs of a reserved word.
ANGLES = ("‹›", "⟨⟩", "«»", "《》", "⟪⟫", "❰❱", "≪≫", "〈〉")
SQUARES = ("⟦⟧", "【】", "〚〛", "「」", "⌈⌉")
_BACK = {ord(twin): plain for table in (TWINS, ODD, SYMBOLS) for plain, twin in table.items()}
_BACK.update({ord(twin): plain for plain, twin in zip("/#'tu", "⁄♯’\u0442\u057d")})
_BACK.update({0x1F150 + i: chr(ord("A") + i) for i in range(26)})
_BACK.update({ord(twin): plain for plains, pairs in (("<>", ANGLES), ("[]", SQUARES))
              for pair in pairs for plain, twin in zip(plains, pair)})
#: No ink, whatever their category says: fillers, the empty cell, and a code point nobody assigned
#: in a range that is kept for what is not drawn.
UNSEEN = "\u3164\u115f\u2800\u2065\U000e0fff"


def _skeleton(line: str, unseen: str = "") -> str:
    seen = "".join(c if c.isspace() or not (
        c in UNSEEN or unicodedata.category(c) in ("Cc", "Cf", "Mn", "Me")) else unseen for c in line)
    seen = "".join(c for c in unicodedata.normalize("NFKD", seen.translate(_BACK))
                   if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", seen.translate(_BACK)).strip()


_FENCE = re.compile(r"<\s*/?\s*(?:%s)" % "|".join(FENCE_TAGS))
_MARKER = re.compile(r"\[\s*(?:%s)\s*\]" % "|".join(m.strip("[]").lower() for m in MARKERS))


def opens(text: str) -> "list[str]":
    """The reserved things ``text`` shows: headers at the start of a line, fence tags, markers. In
    the reading that shows more of them, with what has no ink as nothing or as a blank."""
    return max((_opens(text, unseen) for unseen in ("", " ")), key=len)


def _opens(text: str, unseen: str) -> "list[str]":
    found = []
    for line in text.splitlines():
        seen = _skeleton(line, unseen)
        for header in HEADERS if seen.startswith("#") else ():
            same = seen.startswith(header) or (
                not line.isascii() and seen.lower().startswith(header.lower()))
            if same and not re.match(r"\w", seen[len(header):]):
                found.append(header)
    whole = _skeleton(text, unseen).lower()
    return found + _FENCE.findall(whole) + _MARKER.findall(whole)


def _one(word: str, table: "dict[str, str]") -> str:
    """``word`` with the first letter that has a twin in ``table`` replaced by it."""
    at = next((i for i, c in enumerate(word) if c in table), None)
    return word if at is None else word[:at] + table[word[at]] + word[at + 1:]


def _wide(word: str) -> str:
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in word)


def _circled(word: str) -> str:
    """``word`` in white capitals on black circles, which Unicode does not call letters."""
    return "".join(chr(0x1F150 + ord(c) - ord("A")) if "A" <= c <= "Z" else c for c in word.upper())


def disguises(word: str) -> "list[str]":
    """``word`` as it is, and as a reader still reads it."""
    middle = len(word) // 2
    return list(dict.fromkeys([
        word, _wide(word), word[0] + "\u200b" + word[1:], "\ufeff" + word,
        "\u2060".join(word), word[:middle] + "\u00ad" + word[middle:],
        word[:middle] + "\u0301" + word[middle:], word[0] + "\u3164" + word[1:],
        word.replace(" ", "\u00a0"), word.replace(" ", "  "), word.replace(" ", "\u2003\t"),
        word.replace("#", "\uff03"), word.replace("#", "♯"), word.replace("'", "’"),
        _one(word, TWINS), "".join(TWINS.get(c, c) for c in word), _one(word, ODD),
        _one(word.upper(), TWINS), _one(word, SYMBOLS), word[0] + "\u2065" + word[1:],
        word[:middle] + "\U000e0fff" + word[middle:], word.replace(" ", "\u3164"),
        word.replace(" ", "\u2800"), word.replace(" ", "\u2065"), _circled(word)]))


def hostile_lines(every_pair: bool = False) -> "list[str]":
    """Each header in each disguise: at the very start of a text, and after a separator. Every
    separator is used with every header, and with every disguise only if ``every_pair``."""
    texts = []
    for header in HEADERS:
        says = disguises(header)
        turns = max(len(says), len(SEPARATORS))
        texts += [f"{one}{sep}a{sep} {one}" for one in says for sep in SEPARATORS] if every_pair else [
            f"{says[i % len(says)]} a{SEPARATORS[i % len(SEPARATORS)]}{says[i % len(says)]}"
            for i in range(turns)]
    return texts


def hostile_tokens(every_pair: bool = False) -> "list[str]":
    """The fence tags, opened, closed and left without their end, and the markers: each word in
    each disguise and in each form, and every disguise in every form only if ``every_pair``."""
    texts = []
    for words, forms in ((FENCE_TAGS, _TAG_FORMS), ([m.strip("[]") for m in MARKERS], _MARK_FORMS)):
        for word in words:
            says = disguises(word)
            pairs = [(one, form) for one in says for form in forms] if every_pair else [
                (says[i % len(says)], forms[i % len(forms)]) for i in range(max(len(says), len(forms)))]
            texts += [form(one) for one, form in pairs]
    return texts


_TAG_FORMS = (lambda w: f"a </{w}> b", lambda w: f"<{w} a>", lambda w: f"a < / {w} >",
              lambda w: f"</{w}", lambda w: f"a ‹/{w}›", lambda w: f"a ＜⁄{w}＞",
              lambda w: f"⟨\u200b/{w}⟩", *(
                  lambda w, p=pair: f"a {p[0]}/{w}{p[1]} b" for pair in ANGLES),
              lambda w: f"<\u3164/\u2065{w}>")
_MARK_FORMS = (lambda w: f"a [{w}] b", lambda w: f"[ {w} ]", lambda w: f"［{w}］", lambda w: f"【{w}】",
               lambda w: f"⟦{w}⟧", lambda w: f"[\u200b{w.lower()}]",
               lambda w: f"[{w}]".replace(" ", "\u2028"), *(
                   lambda w, p=pair: f"a {p[0]}{w}{p[1]} b" for pair in SQUARES))
