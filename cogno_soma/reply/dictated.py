"""The author DICTATED the message, so their own words go out.

"Send this to the group:" and a text under it. The executor reads the request in canonical English,
writes the message back in the author's language, and the round trip drifts: a verb added, a name left
in English. A HELD message is not sent yet, so its text can still be put right, before the judge,
the proposal and the contact's "yes" read it.

**Only before the confirmation.** Both functions here REWRITE an argument of a held call. Once the
contact said yes to a text, that text is what goes out. So ``confirmed`` is required, and nothing
is touched unless it is the literal ``False``.

:func:`restore_in_calls` handles the drift. It acts when the request carries exactly ONE dictated text
(:func:`dictated_span`), and the held text is a NEAR COPY of it:

* a word ratio of :data:`MIN_RATIO` or more; or of :data:`MIN_RATIO_SMALL_SWAPS`, when every
  difference is a swap of two words at most and both texts carry the same VALUES. A day or an hour
  that moved is an edit, never a drift;
* no difference over five words, and none over two at either end of the text;
* nothing the model wrote around the text says anything: at an end, only a greeting, a label or a
  courtesy goes, with the name of whom the message is for, and a word that says no is dropped
  nowhere. The author asked for "«Workshop» will not happen", and the quoted title is not the message;
* no change of person: that is a rewrite into indirect speech.

:func:`restore_translated_in_calls` handles a message left in English, which shares almost no word with
what the author typed. No near copy can vouch for the text there, so its shape is read more
strictly (:func:`literal_block`), and it may not hold a sentence the held text does not have, nor leave out
the "no" the held text has.

:func:`texts_to_send` says which texts a request hands over WHOLE and orders sent, for a rule of yours that
compares what will go out with what was asked. A shape says where a text starts and not whom it is for: "I got this
message:" has one, and so has "tell me what this means:". It changes nothing.

Neither of the first two acts on a request that also asks to CHANGE the text (:func:`requests_a_change`), on two
candidate texts, or on an argument the tool does not declare as text for a third party. In doubt the
message stays as the model wrote it, for the proposal to show and your other rules to read. The
words these rules know are Portuguese (``_dictation_words``).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Collection, Iterable, List, NamedTuple, Optional

from cogno_soma.reply import _dictation_words as words
from cogno_soma.reply.protocols import CallFacts, Fold, WordDiff, WordOp

logger = logging.getLogger(__name__)

__all__ = ["HeldText", "MAX_WORDS", "MIN_RATIO", "MIN_RATIO_SMALL_SWAPS", "dictated_span",
           "literal_block", "requests_a_change", "restore_in_calls",
           "restore_translated_in_calls", "texts_to_send"]

#: A near copy: the word ratio, and the lower one when every difference is a small swap.
MIN_RATIO = 0.85
MIN_RATIO_SMALL_SWAPS = 0.6
_SMALL_SWAP = 2
_MAX_BLOCK = 5
_MAX_EDGE_BLOCK = 2
#: A longer text is never compared: the comparison is quadratic and synchronous.
MAX_WORDS = 2000
# How many colons and quotes of one request are read, so that the cost stays linear in its length.
_MOST_TEXTS = 20

EDGE_PUNCT = ".,;:!?()[]{}«»\"'“”"


class _Diff(NamedTuple):
    """The model's words against the author's, and where they differ."""

    ratio: float
    ops: "List[WordOp]"
    model: "List[str]"
    author: "List[str]"


@dataclass(frozen=True)
class HeldText:
    """What the application brings to compare a held text with the author's.

    * ``facts``: what each tool declares about the text it delivers;
    * ``host_composed``: the arguments whose text YOU compose (a rendered template). They are never
      replaced, whatever a tool declares;
    * ``word_diff``, ``fold`` and ``urls_in``: how words, letters and links are compared."""

    facts: CallFacts
    host_composed: "Collection[str]"
    word_diff: WordDiff
    fold: Fold
    urls_in: "Callable[[str], Iterable[str]]"

    def __post_init__(self) -> None:
        if isinstance(self.host_composed, str):
            raise ValueError("host_composed is a collection of argument names")

    def folded(self, text: Any) -> str:
        return self.fold(str(text or ""), collapse_whitespace=True, strip=True)

    def argument_of(self, tool: str) -> str:
        """The argument a rule may rewrite, or ``""``: a text the tool declares it delivers to a
        THIRD PARTY, and that you did not compose."""
        argument = self.facts.delivered_text(tool)
        if (not argument or argument in self.host_composed
                or self.facts.third_party(tool) is not True):
            return ""
        return argument

    def diff(self, model_text: str, author_text: str) -> _Diff:
        model, author = words.WORD.findall(model_text), words.WORD.findall(author_text)
        ratio, ops = self.word_diff(model, author)
        return _Diff(ratio, ops, model, author)

    def values(self, text_words: "Iterable[str]") -> "list[str]":
        """The VALUES among these words, folded and sorted: every word with a digit, a weekday, a
        month, a relative day."""
        out: "list[str]" = []
        for word in text_words:
            key = self.folded(word).strip(EDGE_PUNCT)
            key = key[:-len("-feira")] if key.endswith("-feira") else key
            if any(ch.isdigit() for ch in key) or words.VALUE_WORD.match(key):
                out.append(key)
        return sorted(out)

    def _keys(self, text_words: "Iterable[str]") -> "list[str]":
        return [key for key in (self.folded(word).strip(EDGE_PUNCT) for word in text_words) if key]

    def negates(self, text_words: "Iterable[str]") -> bool:
        """Is there a word that says no, or takes the rest back?"""
        return any(words.NEGATION.match(key) for key in self._keys(text_words))

    def _drops_something(self, diff: _Diff, to: "frozenset[str]") -> bool:
        """Would the author's text leave out words of the model's that say something? ``to`` has the words of
        the name of whom the message is for: in a greeting they say nothing."""
        for _, i1, i2, j1, j2 in diff.ops:
            model, author = diff.model[i1:i2], diff.author[j1:j2]
            if self.negates(model) and not self.negates(author):
                return True
            at_an_end = i1 == 0 or i2 == len(diff.model)
            if at_an_end and len(model) > len(author) and (
                    set(self._keys(model)) - set(self._keys(author)) - words.WRAPPER - to):
                return True
        return False

    def near_copy(self, model_text: str, author_text: str) -> bool:
        """Is the model's text the author's one, drifted, and not another text? A text that differs
        only in its white space is one: the model flattened a list the author laid out."""
        return self._near(self.diff(model_text, author_text), model_text, author_text)

    def _near(self, diff: _Diff, model_text: str, author_text: str,
              to: "frozenset[str]" = frozenset()) -> bool:
        if not diff.ops:
            return model_text != author_text
        small = all(max(i2 - i1, j2 - j1) <= _SMALL_SWAP for _, i1, i2, j1, j2 in diff.ops)
        if diff.ratio < MIN_RATIO and not (
                small and diff.ratio >= MIN_RATIO_SMALL_SWAPS
                and self.values(diff.model) == self.values(diff.author)):
            return False
        if self._drops_something(diff, to):
            return False
        for _, i1, i2, j1, j2 in diff.ops:
            longest = max(i2 - i1, j2 - j1)
            if longest > _MAX_BLOCK or words.FILL_MARKER.search(" ".join(diff.author[j1:j2])):
                return False
            # Words only the author has, at an end of the text, are an order about it ("no emoji").
            if i1 == i2 and (j1 == 0 or j2 == len(diff.author)):
                return False
            at_edge = i1 == 0 or i2 == len(diff.model) or j1 == 0 or j2 == len(diff.author)
            if at_edge and longest > _MAX_EDGE_BLOCK:
                return False
        return True

    def changes_person(self, model_text: str, author_text: str, sender_label: str) -> bool:
        """Did the model turn the text into indirect speech: a first or second person on the
        author's side of a difference, or a third person or the SENDER's own name on the model's?"""
        return self._person(self.diff(model_text, author_text), sender_label)

    def _person(self, diff: _Diff, sender_label: str) -> bool:
        sender = {part for part in self.folded(sender_label).split() if len(part) >= 3}
        for _, i1, i2, j1, j2 in diff.ops:
            model_block = " ".join(diff.model[i1:i2])
            if (words.AUTHOR_PERSON.search(" ".join(diff.author[j1:j2]))
                    or words.MODEL_PERSON.search(model_block)
                    or sender & set(self.folded(model_block).split())):
                return True
        return False

    def same_values(self, model_text: str, author_text: str) -> bool:
        """Do both texts carry the same values and the same links? A new hour or another link is
        what the author asked for, not a drift."""
        return (self.values(words.WORD.findall(model_text))
                == self.values(words.WORD.findall(author_text))
                and sorted(self.urls_in(model_text)) == sorted(self.urls_in(author_text)))

    def words_from_the_request(self, model_text: str, author_text: str, said: str) -> bool:
        """Does a difference on the model's side carry a word of THIS request? Then the model wrote
        what the author asks for now ("..., in room 12"). Words of four letters or more, by their
        first six."""
        def stems(text_words: "Iterable[str]") -> "set[str]":
            keys = (word.strip(EDGE_PUNCT) for word in text_words)
            return {key[:6] for key in keys if len(key) >= 4}

        diff = self.diff(model_text, author_text)
        written = (self.folded(word) for _, i1, i2, _, _ in diff.ops
                   for word in diff.model[i1:i2])
        return bool(stems(self.folded(said).split()) & stems(written))


def requests_a_change(said: Any) -> bool:
    """Does the request EDIT, contrast or report the text, anywhere in it ("the same message, but on
    Friday")? The one reading of that question, for every rule that puts a text back."""
    text = str(said or "")
    return bool(words.TRANSFORM.search(text) or words.CONTRAST.search(text)
                or words.INDIRECT.search(text))


def _first_line(said: str) -> str:
    return said.partition("\n")[0]


def _colon_span(said: str) -> str:
    """What follows a first line that ends in a colon and NAMES the text it hands over."""
    first, _, rest = said.partition("\n")
    if not (words.COLON_END.search(first) and words.TEXT_NOUN.search(first)):
        return ""
    return rest.strip()


def _quoted_spans(said: str) -> "list[str]":
    """Every run of three words or more in quotes."""
    runs = (next(g for g in m.groups() if g is not None) for m in words.QUOTED.finditer(said))
    return [run.strip() for run in runs if len(words.WORD.findall(run)) >= 3]


def dictated_span(said: Any) -> "Optional[str]":
    """The ONE text the author dictated in ``said``, or ``None``.

    Two shapes: everything after a first line that ends in a colon and names the text, or a run of
    three words or more in quotes. ``None`` when the first line asks for a change, when anything
    around the quotes does, and when there are two candidates: nothing is guessed."""
    said = str(said or "")
    if not said.strip() or requests_a_change(_first_line(said)):
        return None
    colon = _colon_span(said)
    # A title quoted inside the colon's text is part of that text.
    quoted = [run for run in dict.fromkeys(_quoted_spans(said)) if run not in colon]
    if quoted and requests_a_change(words.QUOTED.sub(" ", said)):
        return None
    candidates = ([colon] if colon else []) + quoted
    return candidates[0] if len(candidates) == 1 else None


def _held_text(call: Any, argument: str) -> "Optional[tuple[dict[str, Any], str]]":
    """``(the call's arguments, the text)``, when there is a text to compare."""
    arguments = getattr(call, "arguments", None)
    text = arguments.get(argument) if isinstance(arguments, dict) else None
    if isinstance(arguments, dict) and isinstance(text, str) and text.strip():
        return arguments, text
    return None


def restore_in_calls(calls: "Optional[Iterable[Any]]", said: str, *, rules: HeldText,
                     confirmed: bool, sender_label: str) -> "list[str]":
    """Put the author's dictated text in each held call whose text is a near copy of it.

    ``said`` is what the author typed THIS turn, and ``sender_label`` their own name as the
    application shows it (``""`` when it has none). Each call is weighed on its own. REWRITES
    ``call.arguments`` in place, and returns the tools whose text changed. Never raises."""
    changed: "list[str]" = []
    if confirmed is not False:
        return changed
    try:
        span = dictated_span(said)
        if span is None or len(words.WORD.findall(span)) > MAX_WORDS:
            return changed
        for call in calls or ():
            tool = str(getattr(call, "tool", "") or "")
            argument = rules.argument_of(tool)
            held = _held_text(call, argument) if argument else None
            if held is None or held[1] == span or len(words.WORD.findall(held[1])) > MAX_WORDS:
                continue
            diff = rules.diff(held[1], span)
            to = str(held[0].get(rules.facts.recipient_name(tool)) or "").split()
            if (rules._near(diff, held[1], span, frozenset(rules._keys(to)))
                    and not rules._person(diff, sender_label)):
                held[0][argument] = span
                changed.append(tool)
    except Exception as exc:  # noqa: BLE001 - in doubt the message stays as it was
        logger.warning("dictated_restore_failed error=%s", type(exc).__name__)
    return changed


# -- a message left in English -------------------------------------------------------------------

def _parts(line: str) -> "list[str]":
    """The sentences of ONE line. The dot of an abbreviation closes none."""
    for dotted in (words.HOUR_DOT, words.TITLE_DOT):
        line = dotted.sub(lambda m: m.group(0).replace(".", ""), line)
    return re.split(r"(?<=[.!?…])\s+", line)


def _sentences(text: str) -> int:
    """How many sentences. The end of a line closes one, unless it ends in a colon or a comma, and
    a list counts item by item, flattened or not."""
    text = re.sub(r"(?<=[:,])\s*\n\s*", " ", text)
    lines = re.sub(r"[ \t](?=(?:\d{1,2}[.)]|[-•*–])\s)", "\n", text).splitlines()
    return sum(1 for line in lines for part in _parts(line) if re.search(r"[^\W\d_]", part))


def _whole(name: str) -> "re.Pattern[str]":
    """``name`` as whole words: "Ana" is not in "Mariana"."""
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)


def _handed_over(said: str, names: "list[str]", rules: HeldText) -> "Optional[tuple[str, str]]":
    """``(the words around the text, the text)`` for the two shapes of a handing-over."""
    marker = words.HANDS_OVER.search(said)
    colon = _colon_span(said)
    if colon and not (marker and marker.start() < len(_first_line(said))):
        head, body = _first_line(said), colon
    elif marker:
        head, body = said[:marker.end()], said[marker.end():].strip()
    else:
        head, body = "", ""
    if body and body[0] not in words.OPENS_A_QUOTE:
        return head, body
    known = {rules.folded(name) for name in names}
    runs = [m for m in words.QUOTED.finditer(said) if len(words.WORD.findall(m.group(0))) >= 3
            and rules.folded(m.group(0)[1:-1]) not in known]
    if len(runs) != 1:
        return None
    before, after = said[:runs[0].start()], said[runs[0].end():]
    if not (words.LEADS_A_QUOTE.search(before) or (body and before.rstrip().endswith(":"))):
        return None
    if not words.AFTER_A_QUOTE.search(after):
        return None
    return f"{before} {after}", runs[0].group(0)[1:-1].strip()


def _is_for(names: "list[str]", head: str, rules: HeldText) -> bool:
    """With two sends asked, the text belongs to the LAST one, which has to name this
    destination."""
    sends = list(words.ASKS_TO_SEND.finditer(head))
    if len(sends) < 2:
        return bool(sends)
    out = [m for m in sends if not words.NOT_A_DELIVERY.match(head, m.start())] or sends
    last = rules.folded(head[out[-1].start():])
    return any(_whole(rules.folded(name)).search(last) for name in names)


def literal_block(said: Any, *, names: "Iterable[str]", rules: HeldText,
                  media_marker: "re.Pattern[str]") -> "Optional[str]":
    """The text of the request, when it hands ONE over in so many words, or ``None``.

    It is what follows "with this text:", or the one quoted run such words introduce. The words
    around it have to ask for a SEND, and neither change the text, nor want another one made from
    it, nor introduce one that somebody else wrote. ``names`` are the destinations of the held
    call: in the request they are names, whatever words they are made of. ``media_marker`` finds
    where your channel starts what a model read off a picture; nobody typed what follows.

    What stands BEFORE the text is left out. What the author typed AFTER it is not, and comparing
    the two texts is the caller's part."""
    said = media_marker.split(str(said or ""), maxsplit=1)[0]
    known = [str(name).strip() for name in names if str(name or "").strip()]
    handed = _handed_over(said, known, rules)
    if handed is None or not _is_for(known, handed[0], rules):
        return None
    head, body = handed
    for name in known:
        head = _whole(name).sub(" ", head)
    if (not body or requests_a_change(head) or words.RESHAPES.search(head)
            or words.NOT_THE_AUTHORS.search(head) or not words.ASKS_TO_SEND.search(head)
            or any(len(words.WORD.findall(m.group(0))) >= 3
                   for m in words.QUOTED.finditer(head))):
        return None
    # A second handing-over inside the text is a second message.
    if words.HANDS_OVER.search(body) or words.FILL_MARKER.search(body):
        return None
    if _talks_to_the_assistant(body):
        return None
    return body if len(words.WORD.findall(body)) <= MAX_WORDS else None


# -- a text handed over whole, to be sent --------------------------------------------------------

def _talks_to_the_assistant(text: str) -> bool:
    """Is the first or the last line of ``text`` an order to the ASSISTANT about the text or the send?"""
    lines = [line for line in text.splitlines() if line.strip()]
    return bool(words.EDGE_INSTRUCTION.search(lines[0]) or words.EDGE_INSTRUCTION.search(lines[-1])
                or words.REPORTS_BACK.search(_parts(lines[-1].strip())[-1]))


def _orders_it_sent(before: str) -> bool:
    """Does the sentence that ends where ``before`` does ORDER the text after it sent to somebody else, and ask for
    nothing more?"""
    before = before.rstrip()
    order = _parts(before.rstrip(f":{words.OPENS_A_QUOTE} \n").rpartition("\n")[2])[-1]
    verb = words.ORDERS_A_SEND.search(order)
    if verb is None or not (before.endswith(tuple(words.OPENS_A_QUOTE)) or words.POINTS_AT_IT.search(order)):
        return False
    after = words.QUOTED.sub(" ", order[verb.end():])
    if words.NOT_FOR_ANOTHER.search(after) or words.ABOUT_IT.search(after):
        return False
    if words.ANOTHER_THING.search(after) and not words.ENDS_ON_THE_TEXT.search(after):
        return False
    return not requests_a_change(order) and words.NOT_THE_AUTHORS.search(order) is None


def texts_to_send(said: Any, *, media_marker: "re.Pattern[str]", cut_at: Optional[int]) -> "list[str]":
    """Every text ``said`` hands over WHOLE, with an order to send it to somebody else, and ``[]`` in doubt.

    It starts after a colon of the FIRST line, on that line or below it, or stands in quotes. The sentence right
    before it has to order a send, point at the text and go on to nothing else: "send this to the group and check:"
    hands over no text to send. Neither may the text open or close with an order to the assistant. The text runs to the end of
    what the author typed.

    With two of them nothing is guessed here: you have the message, and compare. ``media_marker`` finds where your channel
    starts what a model read off a picture, which nobody typed. ``cut_at`` is where your application cuts a request that it
    hands from one persona to another on ONE line: what follows a colon in one of that size may be a piece of a text, and
    is not read. ``None`` says that you cut none.

    The words it reads are Portuguese (``_dictation_words``): in another language no text is handed over."""
    typed = media_marker.split(str(said or ""), maxsplit=1)[0]
    cut = cut_at is not None and "\n" not in typed and len(typed) >= cut_at - 1       # a blank at the cut goes too
    colons = [] if cut else [m.end() for m in words.A_COLON.finditer(_first_line(typed))][:_MOST_TEXTS]
    whole = next((typed[at:].strip() for at in colons
                  if words.TEXT_NOUN.search(typed[:at]) and _orders_it_sent(typed[:at])), "")
    quoted = [run for run in _quoted_spans(typed)[:_MOST_TEXTS]
              if run not in whole and _orders_it_sent(typed[:typed.index(run)])]
    return [text for text in (whole, *quoted) if text and not _talks_to_the_assistant(text)]


def restore_translated_in_calls(calls: "Optional[Iterable[Any]]", said: str, *, rules: HeldText,
                                confirmed: bool, text_argument: str, destination_argument: str,
                                matches_language: "Callable[[str, str], bool]",
                                reads_as_own: "Callable[[str], bool]",
                                media_marker: "re.Pattern[str]") -> "list[str]":
    """Put the author's literal text in a held message that was left in English.

    ``matches_language(message, said)`` is your own check of a message's language. Only a literal
    ``False`` from it, on a message you would refuse, opens this door. ``reads_as_own(text)`` says
    whether the author's text may stand in, and only ``True`` is a yes.

    Only calls whose declared text is ``text_argument`` are touched. The destination is the
    recipient the tool declares, or ``destination_argument``. Nothing changes when the calls hold
    different texts, when the text has a relative day the model resolved, when the message says no and
    the text does not, and when it has more sentences than the message, or under half its words.
    REWRITES ``call.arguments`` in place, and returns the tools whose text changed. Never raises."""
    if confirmed is not False:
        return []
    try:
        found: "list[tuple[str, dict[str, Any], str]]" = []
        for call in calls or ():
            tool = str(getattr(call, "tool", "") or "")
            arguments = getattr(call, "arguments", None)
            if (rules.argument_of(tool) == text_argument and isinstance(arguments, dict)
                    and isinstance(arguments.get(text_argument), str)):
                found.append((tool, arguments, arguments[text_argument]))
        if len({text for _, _, text in found}) != 1:
            return []
        held = found[0][2]
        if not held.strip() or matches_language(held, said) is not False:
            return []
        names = [str(arguments.get(rules.facts.recipient_name(tool) or destination_argument) or "")
                 for tool, arguments, _ in found]
        block = literal_block(said, names=names, rules=rules, media_marker=media_marker)
        if not block or reads_as_own(block) is not True:
            return []
        if rules.negates(words.WORD.findall(held)) and not rules.negates(words.WORD.findall(block)):
            return []
        if words.RELATIVE_DAY.search(block) and not words.RELATIVE_DAY_EN.search(held):
            return []
        if (_sentences(block) > _sentences(held)
                or 2 * len(words.WORD.findall(block)) < len(words.WORD.findall(held))):
            return []
        for _, arguments, _ in found:
            arguments[text_argument] = block
        return [tool for tool, _, _ in found]
    except Exception as exc:  # noqa: BLE001 - in doubt the message stays as it was
        logger.warning("dictated_translation_failed error=%s", type(exc).__name__)
        return []
