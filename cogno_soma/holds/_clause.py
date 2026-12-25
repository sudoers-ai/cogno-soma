"""Whether the words of a yes are the yes, or part of another request. Internal.

Every word of "a Ana confirma" is one a yes may have, and it is no yes: somebody else confirms. The lists
of :mod:`cogno_soma.holds._reading` say which WORDS there are; :func:`asks_another_thing` reads the PART
each one plays (:data:`GO` to :data:`BESIDE`): who does the verb. It answers ``True`` when the sentence is
another request, or may be one. The contact is then asked."""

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


def asks_another_thing(parts: "Sequence[str]", *, delivers: bool) -> bool:
    """Is the sentence whose words play ``parts`` another request?

    ``delivers`` says that every held call sends something to somebody, or charges them.
    It is when somebody else does it: a name before a verb ("a Ana confirma"). "Confirmo" can only be the
    contact's own."""
    name = False
    for part in parts:
        if name and (part in (IS, THAT) or part in VERBS and not (delivers and part == AGREES)):
            return True
        name = name or part == NAME
    return False
