"""Whether the words of a yes are the yes, or part of another request. Internal.

Every word of "a Ana confirma" and of "manda para a Ana" (over a removal) is one a yes may have, and
neither is a yes to what is held. The lists of :mod:`cogno_soma.holds._reading` say which WORDS there are;
:func:`asks_another_thing` reads the PART each one plays (:data:`GO` to :data:`BESIDE`): who does the verb,
and what its object is. It answers ``True`` when the sentence is another request, or may be one. The
contact is then asked."""

from __future__ import annotations

from typing import Sequence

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
IS, BESIDE = "is", "beside"                    # "ser", "tá"; the rest

SENDING_WORDS = frozenset({"manda", "mandar", "enviar"})
CONFIRMING_WORDS = frozenset({"confirma", "confirme", "confirmar"})
AGREEING_WORDS = frozenset({"confirmo", "aceito", "autorizo", "combinado", "fechado"})
MOVING_WORDS = frozenset({"confirmado", "confirmada", "autorizado", "aceita", "aceitar", "autoriza", "fechou",
                          "bora", "vamos", "prossiga", "prossegue", "siga", "seguir", "prosseguir",
                          "continuar", "fazer"})


def asks_another_thing(parts: "Sequence[str]", *, delivers: bool, to_somebody: bool) -> bool:
    """Is the sentence whose words play ``parts`` another request?

    ``delivers`` says that every held call sends something to somebody, or charges them.
    ``to_somebody`` says that the held name is whom or where the ONE held call goes to. Without it, a
    direction ("para a Ana") is a new request.

    * Somebody else does it: a name before a verb ("a Ana confirma").
    * The verb is not the held call's: "manda", "confirma" or "vamos" with an object, over a call that
      delivers nothing. Over one that does, "manda a Ana" is it only when it goes to her: "a" is also
      "to"."""
    verb, noun, name = "", False, False
    for part in parts:
        thing = part in (NAME, NOUN, THAT)
        if name and (part in (IS, THAT) or part in VERBS and not (delivers and part == AGREES)):
            return True
        if part == DIRECTION and not to_somebody:
            return True
        if thing and verb and not delivers and verb != ACTS:
            return True
        if part == NAME and not noun and verb not in ("", ACTS) and not to_somebody:
            return True
        if part in VERBS:
            verb, noun = part, False
        noun = noun or part in (NOUN, THAT)
        name = name or part == NAME
    # "Pode cancelar, manda" are two orders, and only one of them is held.
    return not delivers and SENDS in parts and (name or noun or ACTS in parts)
