""""The same message" goes out in the words that were sent before.

"Send the same message to the other group." The author does not repeat the text, so there is nothing
to dictate from: the executor writes it again from what it sees of the conversation, and it drifts.
This rule puts the EARLIER text back in the held call, byte for byte.

It decides and reads nothing: the candidate texts are ``sources``, which the application reads. Give
it only what THIS author sent, recently, and that really went out or still will. Never a text that
was refused, or somebody else's.

It acts when ALL of these hold, and for all the held calls or for none:

* the request points at an earlier message (:func:`references_prior_message`), asks for no change
  (:func:`~cogno_soma.reply.dictated.requests_a_change`) and dictates no text of its own;
* EXACTLY ONE source is a near copy of the held text, with no change of person, the same values
  and the same links, and no word this request brought in;
* that source went to ANOTHER destination. The same text to the same place is a repeat, and it is
  for your guard against repeats to answer;
* it does not speak to somebody else. "Ana, the kiln opens today" was written for Ana: it does not go
  to Bia in those words when it holds the name of where it went, opens by calling a name the
  destination does not have, has a name in it that the held text has not, or lacks the name of the
  destination when the held text has it.

**Only before the confirmation**, as in ``dictated``: ``confirmed`` has to be the literal ``False``.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Iterable, Mapping, Optional, Tuple

from cogno_soma.reply import _dictation_words as words
from cogno_soma.reply.dictated import (EDGE_PUNCT, MAX_WORDS, HeldText, _held_text, dictated_span,
                                       requests_a_change)
from cogno_soma.reply.protocols import SearchName

logger = logging.getLogger(__name__)

__all__ = ["SentText", "references_prior_message", "restore_in_calls"]

#: One text the author sent before: ``(text, id of the destination, its name)``.
SentText = Tuple[str, str, str]

# "The same message", "that text", "what I sent". Portuguese, like the words of `dictated`.
_MARKER = re.compile(
    r"\ba\s+mesma\s+mensagem\b"
    r"|\bo\s+mesmo\s+(?:texto|aviso|recado|comunicado)\b"
    r"|\b(?:essa|aquela)\s+mensagem\b"
    r"|\b(?:esse|aquele)\s+(?:texto|aviso|recado|comunicado)\b"
    r"|\b(?:a\s+mensagem|o\s+(?:texto|aviso|recado))\s+anterior\b"
    r"|\bo\s+que\s+(?:eu\s+)?(?:mandei|enviei|enviou|mandou)\b",
    re.IGNORECASE)


# How a text opens before it calls somebody, and the one word it calls them by. Two names with a
# capital are seen by comparing the texts.
_GREETING = re.compile(
    r"^\W*(?:(?:oi|ol[áa]|opa|bom\s+dia|boa\s+(?:tarde|noite)|prezad[oa]s?|car[oa]s?|querid[oa]s?|"
    r"hi|hello|hey|dear|good\s+(?:morning|afternoon|evening)|hola|"
    r"buen[oa]s\s+(?:d[ií]as|tardes|noches))\b[\s,!.]*)*", re.IGNORECASE)
_CALLED = re.compile(r"(?:(?:sra?|dra?|profa?|mrs?|ms|dona|seu)\.?\s+)?([^\W\d_]+)\s*[,!:;.–—-]",
                     re.IGNORECASE)
# Who anybody may be called, folded. Not one of them is a name.
_EVERYBODY = frozenset(
    "pessoal gente turma equipe equipa time galera todos todas alunos alunas amigos amigas colegas "
    "familia grupo senhores senhoras atencao aviso recado lembrete importante urgente all everyone "
    "everybody team folks class friends guys attention reminder notice important".split())
# How a text thanks and says goodbye: a capital and a comma make no name of these.
_COURTESY = frozenset(
    "obrigado obrigada obrigados obrigadas grato grata abraco abracos beijo beijos atenciosamente cordialmente "
    "valeu sim nao ok certo combinado thanks thank regards cheers yes gracias saludos cordiales si bom boa "
    "otimo oi ola hi hello hey hola".split())
_PARTICLES = frozenset("a o as os e da de do das dos the of and to for in na no em".split())
_A_NAME = re.compile(r"[^\W\d_]{2,}")
_AFTER_A_NAME = frozenset(",!:;.–—")
_EDGE = EDGE_PUNCT + "*_~"


def references_prior_message(said: Any) -> bool:
    """Does ``said`` point at an EARLIER message? Ask it before reading the sources."""
    return _MARKER.search(str(said or "")) is not None


def _elsewhere(held: str, sent_to: "list[tuple[str, str]]", said: str, *, rules: HeldText,
               unknown_is_elsewhere: bool, search_name: "Optional[SearchName]") -> bool:
    """Is the held call going somewhere the source did NOT go? A destination nobody can name may
    be the same one, and so may one your search finds among the source's."""
    going = rules.fold(held)
    if going and any(going in (rules.fold(dest_id), rules.fold(name))
                     for dest_id, name in sent_to):
        return False
    if not going.strip():
        return unknown_is_elsewhere is True
    if search_name is None:
        return True
    found = search_name(held, sent_to, said=said)
    return found.chosen is None and not found.options


def _called(text: str, rules: HeldText) -> "set[str]":
    """The word a text calls its reader by when it opens, folded, or none."""
    greeting = _GREETING.match(text)
    found = _CALLED.match(text, greeting.end() if greeting else 0)
    return set(_A_NAME.findall(rules.folded(found[1]))) - _EVERYBODY if found else set()


def _for_somebody_else(text: str, held: str, sent_to: "list[tuple[str, str]]", going: str,
                       rules: HeldText) -> bool:
    """Does the earlier ``text`` speak to a reader who is not the one the ``held`` text goes to?"""
    destination = set(_A_NAME.findall(rules.folded(going)))
    went = {word for _, name in sent_to for word in _A_NAME.findall(rules.folded(name))}
    if (went - destination - _PARTICLES) & set(_A_NAME.findall(rules.folded(text))):
        return True
    called = _called(text, rules)
    if called - destination and called != _called(held, rules):
        return True
    held_words, text_words = (set(_A_NAME.findall(rules.folded(each))) for each in (held, text))
    if (destination - went - _PARTICLES - _EVERYBODY) & (held_words - text_words):
        return True                          # the held text names its reader, and the earlier one does not
    diff = rules.diff(held, text)
    for _, i1, i2, j1, j2 in diff.ops:
        kept = {rules.folded(word).strip(_EDGE) for word in diff.model[i1:i2]}
        for at in range(j1, j2):
            word = diff.author[at].strip(_EDGE)
            folded = rules.folded(word)
            if folded in kept | destination | _EVERYBODY | _PARTICLES | _COURTESY:
                continue
            # The first word of all may be the reader's name, and a sentence opens with a capital. After
            # a full stop it is a name when a comma or the end follows it: "Aviso: Ana, ...", "... Ana".
            opens = at > 0 and diff.author[at - 1].rstrip("\"')*_”»")[-1:] in ".!?…:"
            closed = diff.author[at].rstrip("*_\"'”»)")[-1:] in _AFTER_A_NAME or at + 1 == len(diff.author)
            inflected = folded[:3] in {other[:3] for other in kept}                  # "Traga", "Tragam"
            if word[:1].isupper() and (not opens or closed and not inflected):
                return True
            # With no name to go by, a word written over by a wholly different one may be a name.
            if not destination and i1 < i2 and not inflected:
                return True
    return False


def restore_in_calls(calls: "Optional[Iterable[Any]]", said: str,
                     sources: "Optional[Iterable[SentText]]", *, rules: HeldText,
                     confirmed: bool, sender_label: str,
                     destination_of: "Callable[[str, Mapping[str, Any]], str]",
                     unknown_is_elsewhere: bool = False,
                     search_name: "Optional[SearchName]" = None) -> "list[str]":
    """Put the author's earlier text in the held calls.

    ``destination_of(tool, arguments)`` is where a held call goes, as the author wrote it, or
    ``""`` when the call does not say. Without one nothing is restored, because the text may be
    going back to where it came from. ``unknown_is_elsewhere=True`` restores it anyway, and then a
    repeat to the same place looks like a new message.

    A destination is the source's when it equals its id or its name under ``rules.fold``. Pass
    ``search_name`` to count a name that comes close as the same place too. It can only keep a
    message as it was, never restore one more.

    ``sender_label`` is the author's own name (``""`` when there is none). REWRITES
    ``call.arguments`` in place, and returns the tools whose text changed. Never raises."""
    if confirmed is not False:
        return []
    try:
        said = str(said or "")
        if (not references_prior_message(said) or requests_a_change(said)
                or dictated_span(said) is not None):
            return []
        sent: "dict[str, list[tuple[str, str]]]" = {}
        for text, dest_id, name in sources or ():
            if not isinstance(text, str):
                return []                      # a source nobody can read may be the one meant
            if text.strip() and len(words.WORD.findall(text)) <= MAX_WORDS:
                sent.setdefault(text, []).append((str(dest_id or ""), str(name or "")))
        if not sent:
            return []
        plan: "list[tuple[dict[str, Any], str, str, str]]" = []
        for call in calls or ():
            tool = str(getattr(call, "tool", "") or "")
            argument = rules.argument_of(tool)
            held = _held_text(call, argument) if argument else None
            if held is None or len(words.WORD.findall(held[1])) > MAX_WORDS:
                continue
            arguments, raw = held
            # A text that is one of the author's already, byte for byte, is no copy that drifted from another of them.
            same = [text for text in sent if raw not in sent
                    and rules.near_copy(raw, text)
                    and not rules.changes_person(raw, text, sender_label)
                    and rules.same_values(raw, text)
                    and not rules.words_from_the_request(raw, text, said)]
            going = str(destination_of(tool, arguments) or "")
            if (len(same) != 1
                    or not _elsewhere(going, sent[same[0]], said, rules=rules,
                                      unknown_is_elsewhere=unknown_is_elsewhere, search_name=search_name)
                    or _for_somebody_else(same[0], raw, sent[same[0]], going, rules)):
                return []
            plan.append((arguments, argument, same[0], tool))
        for arguments, argument, text, _ in plan:
            arguments[argument] = text
        return [tool for _, _, _, tool in plan]
    except Exception as exc:  # noqa: BLE001 - in doubt the messages stay as they were
        logger.warning("same_text_restore_failed error=%s", type(exc).__name__)
        return []
