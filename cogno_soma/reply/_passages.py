"""Where a reply may be CUT, for every rule of this package that takes a part of it out.

A cut in the wrong place changes what is left. "No payment from Mrs. Lima was confirmed" cut at the
title leaves "Lima was confirmed", and "Cancelled:" taken from over a list leaves the list. So a
boundary is only drawn where it is SURE, and everything between two boundaries is one PASSAGE, which
stays or goes whole:

* the dot of a title, an abbreviation, an initial or a list number closes nothing, and neither does
  one with no capital after it (or a number, after a whole word, a date or an hour), or inside quotes or
  brackets that are still open;
* a line that ends with no final punctuation goes on in the next one;
* what follows a colon belongs to it: to the end of the line, or to the end of the paragraph when
  the colon ends the line;
* an enumeration is one passage, with what announces it. A question is no item of one, and a greeting
  ("Good morning!") before a blank line announces none.

Two short sentences taken for one cost a sentence more than was needed. The other mistake costs the
meaning of the reply.

The words are LANGUAGE data, in Portuguese, English and Spanish, lower case and without accents.
"""

from __future__ import annotations

import re
import unicodedata

# Before a dot, none of these ends a sentence.
ABBREVIATIONS = frozenset(
    "sr sra srs sras srta srtas sto sta dr dra drs dras prof profa profs mr mrs ms mx messrs st rev "
    "fr pe ir eng enga arq adv exmo exma ilmo ilma cel cap capt col maj sgt cb gal gen gov pres "
    "pref ver dep sen min des hon jr snr dna dn coord dir psic enf ud uds vd vds lic ing "
    "av ave blvd rd al trav tv pca pc rod est bl apt apto ap cj conj lt qd km no nr num art inc pag "
    "pg pp vol ed fig sec ref proc tel cel fax ext ram obs ex aprox approx max med qtd qt vs etc cf "
    "ca cia ltda ltd corp co dept depto univ esc hosp mens venc doc "
    "jan feb fev mar apr abr jun jul aug sep sept oct nov dec dic ene "
    "mon tue tues wed thu thur thurs fri sat sun seg ter qua qui sex sab dom".split())
_LETTERS_WITH_DOTS = re.compile(r"(?:[^\W\d_]{1,2}\.)+[^\W\d_]{1,2}")       # a.m, S.A, Ph.D
_A_DATE_OR_AN_HOUR = re.compile(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{1,2}[:h]\d{2}")
_LAST_TOKEN = re.compile(r"\d{1,2}(?:[/:]\d{1,4})+$|[^\W_](?:[\w.]*[^\W_])?$")
_MARKER = re.compile(r"(?:[-–—•*·▪●◦‣✓✔✅➜→]|\d{1,2}[.)]|\(?[a-z]\)|\d\ufe0f?\u20e3)$", re.IGNORECASE)
_OPENS, _CLOSES = "([“«", ")]”»"
AFTER_A_STOP = "\"'”’»)]*_~"
_BEFORE_A_WORD = "\"'“‘«([*_~¿¡#`"
_SMILEY = re.compile(r"[:;=]-?[()\[\]]+$")
_RUN = re.compile(r"\S+|\s+")
_LONGEST_WORD = 40
SHORT_ITEM = 5                # words


def plain(text: str) -> str:
    """Lower case and no accents: how the tables of this package are written."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def is_marker(word: str) -> bool:
    """Is this the mark of a list item: a bullet, "2.", "b)"?"""
    return _MARKER.match(word) is not None


def _dot_closes(body: str, first: bool) -> bool:
    """Is the dot after ``body`` a full stop, and not part of the word? ``first``: the word opens
    its passage, where a capital says nothing."""
    found = _LAST_TOKEN.search(body[-_LONGEST_WORD:])
    if found is None:                                      # "10%.", and not a dot on its own
        return bool(body)
    token = found.group(0)
    if body.lstrip(_BEFORE_A_WORD) != token:               # "example.com/a.", "14:30."
        return plain(token) not in ABBREVIATIONS
    if len(token) == 1 and not token.isdigit() or _LETTERS_WITH_DOTS.fullmatch(token):
        return False
    folded = plain(token)
    if folded in ABBREVIATIONS:
        return False
    if not token.isalpha():
        return not (first and is_marker(f"{token}."))
    if not set(folded) & set("aeiouy"):
        return False
    # A short capitalised word may be a title nobody listed here: one that ends in a consonant, or has two letters.
    return not (not first and token[0].isupper() and len(token) <= 4
                and (len(token) == 2 or folded[-1] not in "aeiouy"))


def _a_whole_word(body: str) -> bool:
    """A word long enough to be no abbreviation, or a date or an hour, so that a number after its dot
    starts a sentence."""
    found = _LAST_TOKEN.search(body[-_LONGEST_WORD:])
    token = plain(found.group(0)) if found else ""
    if _A_DATE_OR_AN_HOUR.fullmatch(token):                            # "Class on 3/10. 5/10 is a holiday."
        return True
    return token.isalpha() and (len(token) > 4 or len(token) > 2 and token[-1] in "aeiou")


def _closes(word: str, following: str, *, first: bool, new_line: bool) -> bool:
    """Does the sentence end with ``word``, whose follower is ``following``?"""
    body = word.rstrip(AFTER_A_STOP)
    stopped = body.rstrip(".!?…")
    stops = body[len(stopped):]
    if not stops:
        return False
    start = following.lstrip(_BEFORE_A_WORD)[:1]
    capital = start.isupper() or unicodedata.category(start or " ") == "So" or (
        start.isdigit() and _a_whole_word(stopped))
    if not capital and not new_line:
        return False
    return _dot_closes(stopped, first) if stops == "." else True


class _Marks:
    """The quotes and brackets that are open."""

    def __init__(self) -> None:
        self.depth = 0
        self.quoted = False

    def read(self, word: str) -> None:
        if _SMILEY.search(word):
            return
        for char in word:
            if char in _OPENS:
                self.depth += 1
            elif char in _CLOSES:
                self.depth = max(0, self.depth - 1)
            elif char == '"':
                self.quoted = not self.quoted

    @property
    def open(self) -> bool:
        return self.depth > 0 or self.quoted


def _numbered(line: str) -> bool:
    """Does the line count its items: "1. Glazing 2. Kilns"?"""
    items = [word for word in line.split() if is_marker(word) and word[0].isdigit()]
    return any(word[:-1] == "1" for word in items) and any(word[:-1] == "2" for word in items)


def without_numbering(text: str) -> str:
    """``text`` without the numbers of its list items, which are no values: read it for its figures, and never
    send it, because the spaces inside its lines are not kept. The number of an item comes after the one before
    (1, then 2). It opens a line that goes on, or stands anywhere in a line that counts its items. So the "45." of
    "1. The class is 45. 2. The kit is free." is a value, and so is a "95." alone on its line, which is what the
    line above was about to say."""
    out: "list[str]" = []
    last = 0
    for line in text.split("\n"):
        words, kept = line.split(), []
        counted = _numbered(line)
        for n, word in enumerate(words):
            number = int(re.match(r"\d+", word)[0]) if word[0].isdigit() and is_marker(word) else 0  # type: ignore[index]
            if number and number in (1, last + 1) and (counted or n == 0 and len(words) > 1):
                last = number
            else:
                kept.append(word)
        out.append(" ".join(kept))
    return "\n".join(out)


def _an_item(words: "list[str]", gaps: "list[str]", at: int) -> bool:
    """Does the paragraph that starts at ``at`` read as one more item of a list: a few words, or no
    sentence at all? A question is no item."""
    end = at
    while end < len(gaps) and gaps[end].count("\n") < 2:
        end += 1
    last = words[min(end, len(words) - 1)].rstrip(AFTER_A_STOP)
    return not last.endswith((".", "!", "?", "…")) or end - at < SHORT_ITEM and not last.endswith("?")


def passages(text: str) -> "list[tuple[str, str]]":
    """``text`` cut where a sentence surely ends: ``[(passage, the white space after it)]``.

    Joined, they are ``text`` again. A passage stays or goes whole: it is a sentence, or several of them
    where the end of one is not sure, or a list with what announces it. Blanks before the first word are the
    space of an empty passage, and an empty text has none."""
    runs = _RUN.findall(text)
    out: "list[tuple[str, str]]" = []
    lead = runs.pop(0) if runs and runs[0].isspace() else ""
    if lead:
        out.append(("", lead))
    words, gaps = runs[0::2], runs[1::2]
    lines = iter(text[len(lead):].split("\n"))
    counted = _numbered(next(lines, ""))
    piece: "list[str]" = []
    marks = _Marks()
    held = ""                          # "", or how far a colon or a list reaches: "line", "list"
    bullets = False
    for i, word in enumerate(words):
        first = not piece
        if first and is_marker(word):
            held, bullets = "list", True
        piece.append(word)
        marks.read(word)
        if i >= len(gaps):
            break
        gap = gaps[i]
        following = words[i + 1] if i + 1 < len(words) else ""
        breaks = gap.count("\n")
        for _ in range(breaks):
            counted = _numbered(next(lines, ""))
        ends = True
        if following:
            colon = word.rstrip("*_~\"”»").endswith(":")
            item = breaks > 0 and is_marker(following)
            if colon and not held:
                held = "line"
            if breaks and held == "line":
                held = "list" if colon else ""
            greeted = (breaks > 1 and not held and len(piece) < 2 * SHORT_ITEM - 1
                       and word.rstrip(AFTER_A_STOP).endswith("!"))
            if item and not greeted:                       # "Good morning!" announces no list
                held, bullets, ends = "list", True, False
            elif breaks > 1:
                # A list with no bullets goes on over the blank lines between its items.
                ends = not (colon or word.rstrip(AFTER_A_STOP)[-1:] in ",;" or (
                    held == "list" and not bullets and _an_item(words, gaps, i + 1)))
            else:
                ends = not held and not marks.open and not (counted and not breaks) and _closes(
                    word, following, first=first, new_line=breaks > 0)
        if ends:
            out.append(("".join(piece), gap))
            piece, marks, held, bullets = [], _Marks(), "", False
        else:
            piece.append(gap)
    if piece:
        out.append(("".join(piece), ""))
    return out
