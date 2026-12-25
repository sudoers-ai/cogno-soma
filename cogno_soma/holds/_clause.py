"""Whether the words of a yes are the yes, or part of another request. Internal.

Every word of "confirma com a Ana", "a Ana confirma", "manda para a Ana" (over a removal), "manda por
email" and "ok, já já" is one a yes may have, and none of the five is a yes to what is held. The lists of
:mod:`cogno_soma.holds._reading` say which WORDS there are; this module says what each one is tied to:

* :func:`ties_another_thing` reads the words as they were typed, one beside the other. It needs nothing
  that is held.
* :func:`asks_another_thing` reads the PART each word plays (:data:`GO` to :data:`BESIDE`): who does the
  verb, and what its object is.

Both answer ``True`` when the sentence is another request, or may be one. The contact is then asked."""

from __future__ import annotations

import re
import unicodedata
from typing import Sequence

from cogno_soma.holds._reading import AFFIRMATIVE_WORDS, OBJECT_LINKS, THIS, plain

#: The part of a word in the sentence. A verb is one of the first six.
GO = "go"                  # "pode"
SENDS = "sends"            # "manda", "pode enviar", the imperatives of the deployment
ACTS = "acts"              # "pode cancelar": the verb of the held call's own kind
CONFIRMS = "confirms"      # "confirma"
AGREES = "agrees"          # "confirmo", "combinado": it can only be said by the contact
MOVES = "moves"            # "vamos", "aceita", "siga"
VERBS = frozenset({GO, SENDS, ACTS, CONFIRMS, AGREES, MOVES})
NAME, NOUN, THAT = "name", "noun", "that"      # what is held: its name, "a mensagem", "essa"
LINK, DIRECTION = "link", "direction"          # "a", "da"; "para", "ao"
JOINS, NOW, IS, BESIDE = "joins", "now", "is", "beside"      # "e"; "agora", "já"; "ser", "tá"; the rest

SENDING_WORDS = frozenset({"manda", "mandar", "enviar"})
CONFIRMING_WORDS = frozenset({"confirma", "confirme", "confirmar"})
AGREEING_WORDS = frozenset({"confirmo", "aceito", "autorizo", "combinado", "fechado"})
MOVING_WORDS = frozenset({"confirmado", "confirmada", "autorizado", "aceita", "aceitar", "autoriza", "fechou",
                          "bora", "vamos", "prossiga", "prossegue", "siga", "seguir", "prosseguir",
                          "continuar", "fazer"})

_PAIR_RE = re.compile(r"(?<![^\W_])([^\W_]+)(?=([^\w]*)([^\W_]*))")
_FOLDED_YES = frozenset(map(plain, AFFIRMATIVE_WORDS))
#: "Já pode" and "já manda" give the word now; "já confirmo" says it comes in a while.
_AFTER_ALREADY = frozenset({"pode", "manda", "sim"})
_INFINITIVES = frozenset({"confirmar", "aceitar"})
#: "Manda confirmar" has somebody else confirm. "Pode confirmar" and "ok, confirmar" do not.
_BEFORE_INFINITIVE = (SENDING_WORDS | CONFIRMING_WORDS | MOVING_WORDS | {"aceito"}) - {
    "confirmado", "confirmada", "autorizado"}


#: What says something ABOUT a thing, or asks what comes next. Read on a text whose accents are composed: "é"
#: is not "e". A comma makes the first of them a yes: "isso, é a Ana".
_IT = r"(?<![^\W_])(?:isso|ess[ae]|est[ae])(?:\s+(?:mesmo|j[áa]|agora|ent[ãa]o))*\s+"
_STATES_RE = re.compile(
    rf"{_IT}é(?![^\W_])"                                                       # "isso é da Ana"
    rf"|{_IT}e(?![^\W_])(?!\s+(?:pode|manda|confirm[ao])\b)"                   # the same, typed with no accent
    rf"|{_IT}(?:t[áa]|está)\s+(?!(?:{'|'.join(sorted(_FOLDED_YES))})\b)\w"     # "isso tá para a Ana"
    r"|(?<![^\W_])isso\s+d[aeo](?![^\W_])"                                   # "isso da Ana"
    r"|(?<![^\W_])(?:agora|j[áa])\s+é\s+\w"                                  # "agora é a Ana"
    r"|(?<![^\W_])e[,\s]+(?:agora|j[áa]|ent[ãa]o)(?![^\W_])")                # "e agora?", with no mark


def ties_another_thing(text: str, *, delivers: bool = True) -> bool:
    """Is a word of a yes tied, in ``text``, to one that makes it say something else?

    * "por" before anything but "favor": a channel, a reason, a while ("por email", "por agora");
    * "já" twice, or before a word that promises: "já já", "já confirmo";
    * an infinitive after another verb: "manda confirmar", "vamos confirmar";
    * an article before a word of a yes: "manda o certo" asks for another one;
    * a statement, or the next question: "isso é da Ana", "e agora";
    * "manda isso", over a held call that delivers nothing (``delivers``)."""
    low = unicodedata.normalize("NFC", text.lower())
    typed = [(plain(a), gap, plain(b)) for a, gap, b in _PAIR_RE.findall(low)]
    if sum(word == "ja" for word, _gap, _after in typed) > 1 or _STATES_RE.search(low):
        return True
    for word, gap, after in typed:
        if word == "por" and after != "favor":
            return True
        if gap.strip() or not after:
            continue
        if word == "ja" and after in _FOLDED_YES - _AFTER_ALREADY:
            return True
        if after in _INFINITIVES and word in _BEFORE_INFINITIVE:
            return True
        if word in SENDING_WORDS and after == "isso" and not delivers:
            return True
        if word in OBJECT_LINKS - THIS and (after in _FOLDED_YES or after == "mesmo"):
            return True
    return False


def asks_another_thing(parts: "Sequence[str]", *, delivers: bool, to_somebody: bool) -> bool:
    """Is the sentence whose words play ``parts`` another request?

    ``delivers`` says that every held call sends something to somebody, or charges them.
    ``to_somebody`` says that the held name is whom or where the ONE held call goes to. Without it, a
    direction ("para a Ana") is a new request.

    * Somebody else does it: a name before a verb ("a Ana confirma").
    * The verb is not the held call's: "manda", "confirma" or "vamos" with an object, over a call that
      delivers nothing. Over one that does, "confirma a Ana" and "vamos para a Ana" are not it either, and
      "manda a Ana" is only when it goes to her: "a" is also "to".
    * One more thing: "e a Ana", "agora a Ana"."""
    verb, noun, name, directed = "", False, False, False
    for part, after in zip(parts, [*parts[1:], ""]):
        thing = part in (NAME, NOUN, THAT)
        opens = after in (NAME, NOUN, THAT, LINK, DIRECTION)
        if name and (part in (IS, THAT) or part in VERBS and not (delivers and part == AGREES)):
            return True
        if noun and not verb and part in (CONFIRMS, MOVES):
            return True
        if part == JOINS and opens or part == NOW and opens and verb not in (SENDS, ACTS):
            return True
        if part == DIRECTION and not to_somebody:
            return True
        if thing and verb and not delivers and verb != ACTS:
            return True
        if part == NAME and not noun and (verb == MOVES or verb in (CONFIRMS, AGREES) and not directed
                                          or verb not in ("", ACTS) and not to_somebody):
            return True
        if part in VERBS:
            verb, noun, directed = part, False, False
        directed = directed or part == DIRECTION
        noun = noun or part in (NOUN, THAT)
        name = name or part == NAME
    # "Pode cancelar, manda" are two orders, and only one of them is held.
    return not delivers and SENDS in parts and (name or noun or ACTS in parts)
