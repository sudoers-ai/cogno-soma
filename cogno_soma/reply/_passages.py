"""Where a reply may be CUT, for every rule of this package that takes a part of it out.

A cut in the wrong place changes what is left. "No payment from Mrs. Lima was confirmed" cut at the
title leaves "Lima was confirmed", and "Cancelled:" taken from over a list leaves the list. So a
boundary is only drawn where it is SURE, and everything between two boundaries is one PASSAGE, which
stays or goes whole:

* the dot of a title, an abbreviation, an initial or a list number closes nothing, and neither does
  one with no capital after it, or inside quotes or brackets that are still open;
* a line that ends with no final punctuation goes on in the next one;
* what follows a colon belongs to it: to the end of the line, or to the end of the paragraph when
  the colon ends the line;
* an enumeration is one passage, with what announces it.

Two short sentences taken for one cost a sentence more than was needed. The other mistake costs the
meaning of the reply.

The words are LANGUAGE data, in Portuguese, English and Spanish, lower case and without accents.
"""

from __future__ import annotations

import re
import unicodedata

# Before a dot, none of these ends a sentence.
_ABBREVIATIONS = frozenset(
    "sr sra srs sras srta srtas sto sta dr dra drs dras prof profa profs mr mrs ms mx messrs st rev "
    "fr pe ir eng enga arq adv exmo exma ilmo ilma cel cap capt col ten maj sgt cb gal gen gov pres "
    "pref ver dep sen min des hon jr snr dna dn coord dir psic enf ud uds vd vds lic ing "
    "av ave blvd rd al trav tv pca pc rod est bl apt apto ap cj conj lt qd km no nr num art inc pag "
    "pg pp vol ed fig sec ref proc tel cel fax ext ram obs ex aprox approx max med qtd qt vs etc cf "
    "ca cia ltda ltd corp co dept depto univ esc hosp mens venc doc "
    "jan feb fev mar apr abr jun jul aug ago sep sept set oct out nov dec dez dic ene "
    "mon tue tues wed thu thur thurs fri sat sun seg ter qua qui sex sab dom".split())
_LETTERS_WITH_DOTS = re.compile(r"(?:[^\W\d_]{1,2}\.)+[^\W\d_]{1,2}")       # a.m, S.A, Ph.D
_LAST_TOKEN = re.compile(r"[^\W_](?:[\w.]*[^\W_])?$")
_MARKER = re.compile(r"(?:[-–—•*·▪●◦‣✓✔✅➜→]|\d{1,2}[.)]|\(?[a-z]\)|\d\ufe0f?\u20e3)$", re.IGNORECASE)
_OPENS, _CLOSES = "([“«", ")]”»"
_AFTER_A_STOP = "\"'”’»)]*_~"
_BEFORE_A_WORD = "\"'“‘«([*_~¿¡#`"
_SMILEY = re.compile(r"[:;=]-?[()\[\]]+$")
_RUN = re.compile(r"\S+|\s+")
_LONGEST_WORD = 40
_SHORT_ITEM = 5                # words

# The first word of a passage that LEANS on the one before: a connective, a pronoun, or a verb with
# its subject left out. Alone it would say something else, or say it of somebody else.
_LEANS = frozenset(
    "e and y or ou mas but porem however contudo entretanto todavia pero nem nor neither tampoco "
    "tambem also too additionally alem besides entao so therefore portanto assim otherwise senao "
    "it its this that these those they them their he him his she her ele ela eles elas dele dela "
    "deles delas isso isto esse essa esses essas este esta estes estas aquele aquela aqueles aquelas "
    "aquilo ello ella ellos ellas eso esto ese esos both ambos ambas "
    "sao foi foram sera serao era eram estao estara fica ficam ficou comeca comecam termina terminam "
    "custa custam vai vao tem dura duram acontece acontecem inclui vale es son fue seran cuesta "
    "cuestan empieza empiezan only somente apenas except exceto excepto menos salvo unless".split())
# One of these among the first three words points back at something ("the other one").
_POINTS_BACK = frozenset(
    "other others another outro outra outros outras otro otra otros otras same mesmo mesma mesmos "
    "mesmas mismo misma rest resto demais latter former".split())
# The first word of a passage that takes back or narrows the one BEFORE it.
_NARROWS = frozenset(
    "mas but porem however contudo entretanto todavia pero only so somente apenas except exceto "
    "excepto menos salvo unless desde contanto provided actually correcao correction ops oops errata "
    "wait though although embora yet nem nor".split())
_NARROWS_IN_TWO = frozenset({"na verdade", "a menos", "a nao", "ou melhor", "or rather",
                             "en realidad", "a excecao", "com excecao"})
_LEANS_IN_TWO = frozenset({"por isso", "caso contrario", "por eso", "de lo", "por tanto"})
_AN_ANSWER = re.compile(r"^\W*(?:no|nope|yes|n[aã]o|sim|s[ií])\W*(?:[,.!;:]|$)", re.IGNORECASE)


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
        return plain(token) not in _ABBREVIATIONS
    if len(token) == 1 and not token.isdigit() or _LETTERS_WITH_DOTS.fullmatch(token):
        return False
    folded = plain(token)
    if folded in _ABBREVIATIONS:
        return False
    if not token.isalpha():
        return not (first and is_marker(f"{token}."))
    if not set(folded) & set("aeiouy"):
        return False
    # A short capitalised word that ends in a consonant may be a title nobody listed here.
    return not (not first and token[0].isupper() and len(token) <= 4
                and folded[-1] not in "aeiouy")


def _closes(word: str, following: str, *, first: bool, new_line: bool) -> bool:
    """Does the sentence end with ``word``, whose follower is ``following``?"""
    body = word.rstrip(_AFTER_A_STOP)
    stopped = body.rstrip(".!?…")
    stops = body[len(stopped):]
    if not stops:
        return False
    start = following.lstrip(_BEFORE_A_WORD)[:1]
    capital = start.isupper() or unicodedata.category(start or " ") == "So"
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
    """``text`` without the numbers of its list items, which are no values."""
    out: "list[str]" = []
    for line in text.split("\n"):
        words = line.split()
        counted = _numbered(line)
        out.append(" ".join(word for n, word in enumerate(words)
                            if not (word[0].isdigit() and is_marker(word) and (n == 0 or counted))))
    return "\n".join(out)


def _an_item(words: "list[str]", gaps: "list[str]", at: int) -> bool:
    """Does the paragraph that starts at ``at`` read as one more item of a list: a few words, or no
    sentence at all?"""
    end = at
    while end < len(gaps) and gaps[end].count("\n") < 2:
        end += 1
    last = words[min(end, len(words) - 1)].rstrip(_AFTER_A_STOP)
    return end - at < _SHORT_ITEM or not last.endswith((".", "!", "?", "…"))


def passages(text: str) -> "list[tuple[str, str]]":
    """``[(passage, the white space after it)]``. Joined, they are ``text``."""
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
            if item:
                held, bullets, ends = "list", True, False
            elif breaks > 1:
                # A list with no bullets goes on over the blank lines between its items.
                ends = not (colon or word.rstrip(_AFTER_A_STOP)[-1:] in ",;" or (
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


def _head(passage: str) -> "list[str]":
    return re.findall(r"[^\W\d_]+", plain(passage[:200]))[:3]


def leans(passage: str) -> bool:
    """Does it need the passage before it to say what it says?"""
    head = _head(passage)
    return bool(head) and (head[0] in _LEANS or " ".join(head[:2]) in _LEANS_IN_TWO
                           or bool(_POINTS_BACK & set(head))
                           or _AN_ANSWER.match(passage) is not None)


def narrows(passage: str) -> bool:
    """Does it take back, or put a condition on, the passage before it?"""
    head = _head(passage)
    return bool(head) and (head[0] in _NARROWS or " ".join(head[:2]) in _NARROWS_IN_TWO
                           or _AN_ANSWER.match(passage) is not None)


def asks(passage: str) -> bool:
    """Is it a question?"""
    return passage.rstrip(_AFTER_A_STOP).endswith("?")


def with_what_goes(parts: "list[str]", gone: "list[bool]") -> "list[bool]":
    """``gone`` and every passage that would say something else without the ones that go: one that
    leans on them, the answer to a question that goes, the question of an answer that goes, and
    the statement that a passage that goes was taking back."""
    out = list(gone)
    for i in range(1, len(parts)):
        out[i] = out[i] or out[i - 1] and (leans(parts[i]) or asks(parts[i - 1]))
    for i in range(len(parts) - 1, 0, -1):
        out[i - 1] = out[i - 1] or out[i] and (narrows(parts[i]) or asks(parts[i - 1]))
    return out
