"""How this package reads a short message, a held row and a stored instant. Internal."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Collection, Mapping, Optional, Sequence, TypeGuard

from cogno_soma.holds.facts import FOUND, IN_DOUBT, NOT_FOUND, SearchName, Tokenizer

#: The letters the lexicons of this package are written in. A letter outside it is read by none of
#: them, so a message that has one says something nobody here understood.
WORD_RE = re.compile(r"[a-zà-ÿ]+")
#: A word of any script, as a person typed it.
TYPED_WORD_RE = re.compile(r"[^\W_]+")
TOOL_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
PERSONA_ID_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
NAME_MAX_CHARS = 120

# ── the words more than one module reads ──────────────────────────────────────────────────────

#: Words that say yes to a question. Broad, because people confirm casually, and safe to be broad
#: because a word of it is a yes only when it is ALL the message says. Requests are left out on
#: purpose ("quero", "agende", "por favor"): they would commit the old call over a new wish.
AFFIRMATIVE_WORDS = frozenset({
    "sim", "confirmo", "confirma", "confirmar", "confirmado", "confirmada", "pode", "isso", "claro",
    "ok", "okay", "yes", "exato", "certeza", "positivo", "correto", "ta", "tá", "beleza", "blz",
    "aceito", "aceitar", "combinado", "fechou", "fechado", "perfeito", "certo", "bora", "vamos",
    "manda", "uhum", "aham", "aceita", "confirme", "prossiga", "prossegue", "siga", "autorizo",
    "autoriza", "autorizado"})
#: The words a yes comes with, and that are not one by themselves.
YES_COMPANIONS = frozenset({"por", "favor", "obrigado", "obrigada", "então", "entao", "e", "é",
                            "mesmo", "já", "ja", "ser", "agora"})
#: Words that refuse. ANY of them, anywhere in the message, refuses.
NEGATIVE_WORDS = frozenset({
    "não", "nao", "recusar", "recuso", "recusa", "recuse", "cancelar", "cancela", "cancelo", "nega",
    "negar", "negativo", "jamais", "desmarcar", "desmarca", "pare", "parem", "esquece", "esqueça",
    "esqueca", "desisto"})
#: Marks that say no or stop.
NEGATIVE_EMOJI = ("👎", "❌", "🚫", "⛔", "🛑", "✋", "🙅", "✖", "✗", "✘", "✕", "☒", "×", "🖕", "🆖", "⏹",
                  "🚷", "📵", "🈲", "\u20e0", "\U0001faf7", "\U0001faf8")
#: Marks that say neither yes nor no: a doubt, a wait, another time, a face that is not one of yes. A
#: message with one of them is no yes, and is no refusal either.
DOUBT_EMOJI = ("🤔", "🤨", "🤷", "🤦", "😕", "🙁", "☹", "😟", "😬", "🙄", "😒", "😠", "😡", "🤬", "😤", "🤚",
               "🖐", "❎", "⏸", "⏳", "⌛", "⏰", "⏱", "⏲", "🔟", "‽", "🔜",
               "😐", "😑", "😶", "🙃", "🧐", "😵",
               "\U0001fae3", "\U0001fae4", "\U0001fae5",       # peeking, a crooked mouth, fading away
               "\u200d\u2194",                                 # the face that shakes its head
               *map(chr, range(0x1F550, 0x1F568)))        # the clock faces
#: The same said with characters: ":(", ":/", and a text struck out ("~sim~").
_DOUBT_RE = re.compile(r"[:=;]['’\-]?[(/\\|]|~[^~\n\w]*\w[^~\n]*~")
#: A letter that is a symbol: "ⓝⓐⓞ", a flag, a letter over another. None of the lexicons reads it, and what it
#: spells beside a yes may be a no.
_SYMBOL_LETTER_RE = re.compile(r"\bLETTER [A-Z]|^BRAILLE PATTERN")
#: What points a verb at somebody. "Para" is also "stop", so it points only at a name.
DIRECTIONS = frozenset({"para", "pra", "pro", "ao", "aos"})
#: What points at the thing itself: "manda essa".
THIS = frozenset({"essa", "esse", "esta", "este"})
#: What ties an object to its verb, folded ("à" is "a"). DEFINITE determiners only: "manda UMA
#: mensagem" opens another message, "manda A mensagem" is the one that is waiting. "Com" ties nothing:
#: "confirma com a Ana" has somebody else confirm.
OBJECT_LINKS = DIRECTIONS | {"a", "o", "as", "os", "de", "do", "da"} | THIS


def words_of(text: str) -> "list[str]":
    """The lower-cased words of ``text``, in the alphabet of the lexicons."""
    return WORD_RE.findall(text.lower())


def refusal_words(text: str) -> "set[str]":
    """The words a refusal is looked for in: as typed, and with every accent composed. A keyboard
    that sends "não" as "n", "a", a loose tilde and "o" still says no."""
    return {*words_of(text), *words_of(unicodedata.normalize("NFC", text))}


def has_question_mark(text: str) -> bool:
    """Is there a question mark in ``text``, in any script or as an emoji?"""
    return any("QUESTION" in unicodedata.name(ch, "") for ch in set(text))


#: The "?" of a link ("https://example.com/a?day=3") asks nothing.
_LINK_QUERY_RE = re.compile(r"\?(?=[\w.%\-]+=)")


def questions_in(text: str) -> int:
    """How many questions ``text`` asks. Marks with no letter between them are one ("?!", "?? ❓")."""
    marks = "".join("?" if "QUESTION" in (name := unicodedata.name(ch, "")) and "INVERTED" not in name
                    else "a" if ch.isalpha() else "" for ch in _LINK_QUERY_RE.sub(" ", text))
    return len(re.findall(r"\?+", marks))


def has_refusal_mark(text: str) -> bool:
    return any(mark in text for mark in NEGATIVE_EMOJI)


def has_symbol_letter(text: str) -> bool:
    """Is there a symbol in ``text`` that is read as a letter, and that nothing here reads?"""
    return any(_SYMBOL_LETTER_RE.search(unicodedata.name(ch, ""))
               or any(map(str.isalpha, unicodedata.normalize("NFKD", ch)))
               for ch in set(text) if not ch.isascii() and not ch.isalnum())


def has_held_back_mark(text: str) -> bool:
    """Is there a mark in ``text`` that refuses, doubts or spells something? The words beside it are then no
    yes."""
    return (has_refusal_mark(text) or any(mark in text for mark in DOUBT_EMOJI)
            or bool(_DOUBT_RE.search(text)) or has_symbol_letter(text))


def has_number(text: str) -> bool:
    """Is there a digit in ``text``, or any other character that stands for a number ("½", "③")?"""
    return any(ch.isnumeric() for ch in set(text))


def has_unread_letter(text: str) -> bool:
    """Is there a letter the lexicons cannot read? ``WORD_RE`` skips it in silence, and "ok" followed
    by a sentence in another script would be left as a bare "ok"."""
    return any(ch.isalpha() and not WORD_RE.fullmatch(ch) for ch in set(text.lower()))


def raw_parts(call: Any) -> "tuple[Any, Any]":
    """The tool and the arguments of a held call, a stored row or the executor's own object, as they
    are there."""
    if isinstance(call, Mapping):
        return call.get("tool"), call.get("arguments")
    return getattr(call, "tool", None), getattr(call, "arguments", None)


def call_parts(call: Any) -> "tuple[str, dict[str, Any]]":
    """:func:`raw_parts` as a text and a dict, both empty when they are something else."""
    tool, args = raw_parts(call)
    return str(tool or ""), (dict(args) if isinstance(args, Mapping) else {})


def held_rows(state: "Mapping[str, Any]") -> "list[Any]":
    """The held calls of a session state. What is not a list holds nothing."""
    held = state.get("held")
    return list(held) if isinstance(held, (list, tuple)) else []


#: On a held row: its proposal was shown with a warning (:mod:`cogno_soma.holds.reproposal`).
WARNED_KEY = "shown_with_a_warning"


def shown_with_a_warning(rows: Any) -> bool:
    """Was the proposal of one of these held rows shown with a warning? Only the literal ``True`` says so."""
    return any(isinstance(row, Mapping) and row.get(WARNED_KEY) is True
               for row in (rows if isinstance(rows, (list, tuple)) else ()))


def is_count(value: Any) -> "TypeGuard[int]":
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def instant(value: Any) -> "Optional[float]":
    """``value`` as a point in time, or ``None``. NaN and infinity are not one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def persona_of(value: Any, exempt: "Collection[str]") -> str:
    """The persona id in its stored form, or ``""`` when it is unreadable or ``exempt``."""
    pid = str(value or "").strip().upper()
    return pid if PERSONA_ID_RE.fullmatch(pid) and pid not in exempt else ""


def points_elsewhere(words: "Sequence[str]", names: "Collection[str]") -> bool:
    """Is there a word of :data:`DIRECTIONS` with none of ``names`` right after its determiners? "Manda
    para a <somebody else>" is another request, and "para a mensagem" stops this one."""
    for i, word in enumerate(words):
        if word in DIRECTIONS:
            after = next((w for w in words[i + 1:] if w in DIRECTIONS or w not in OBJECT_LINKS), "")
            if after not in names:
                return True
    return False


def one_line(text: str) -> str:
    return " ".join(text.split())


def split(text: str, tokens: Tokenizer) -> "list[str]":
    """The words ``tokens`` gives. A tokenizer that returns a text is broken: read letter by letter,
    any message would be made of known words."""
    words = tokens(text)
    if isinstance(words, str):
        raise TypeError("the tokenizer returned a text, not its words")
    return list(words)


def typed_words(raw: str, tokens: Tokenizer) -> "list[str]":
    """The words of ``raw`` as ``tokens`` reads each of them, in order."""
    return [w for w in (" ".join(split(m, tokens)) for m in TYPED_WORD_RE.findall(raw)) if w]


def plain(text: str) -> str:
    """``text`` with case and accents out."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(ch))


def _loose(label: str) -> str:
    return plain(one_line(label))


def found_by_name(said: str, entries: "Sequence[tuple[str, str]]", *, query: str,
                  search_name: "Optional[SearchName]") -> "tuple[str, str]":
    """``(FOUND, id)``, ``(IN_DOUBT, "")`` or ``(NOT_FOUND, "")``.

    With no ``search_name`` only the entry whose label is exactly what was ``said`` is found, and not
    when another one differs from it by case or accents alone. Raises what ``search_name`` raises."""
    if search_name is None:
        same = [i for i, label in entries if one_line(label) == one_line(said)]
        alike = [i for i, label in entries if _loose(label) == _loose(said)]
        return (FOUND, same[0]) if same and len(alike) == 1 else (NOT_FOUND, "")
    result = search_name(query, list(entries), said=said)
    if result.outcome == NOT_FOUND:
        return NOT_FOUND, ""
    picked = getattr(result.chosen, "id", None)
    if result.outcome == FOUND and picked in [i for i, _label in entries]:
        return FOUND, str(picked)
    return IN_DOUBT, ""


def closed_names(raw: Any, *, max_names: int, min_names: int = 2) -> "list[str]":
    """A list of names the contact was shown: one line each, bounded, distinct, ``min_names`` to
    ``max_names`` of them, or ``[]``. A list with one bad row is no list: it is not the one they saw."""
    out: "list[str]" = []
    for item in raw if isinstance(raw, (list, tuple)) else ():
        flat = one_line(item) if isinstance(item, str) else ""
        if not flat or len(flat) > NAME_MAX_CHARS or flat in out or len(out) >= max_names:
            return []
        out.append(flat)
    return out if len(out) >= max(min_names, 1) else []
