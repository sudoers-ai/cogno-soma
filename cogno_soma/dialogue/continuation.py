"""Which blocks of the scope guard may be LIFTED, by whom, and the record of each.

The scope guard reads one sentence and refuses what looks off-topic. Some of those refusals are known
to be wrong, and this module lets a host name them. The guard ALWAYS RUNS: its record (the prompt's
digest, how the verdict was read, the tokens) is complete, and only the verdict changes, from BLOCK
to ALLOW and never the other way.

**A block is lifted only when all of this holds** (:class:`ScopeOverrideNet`):

* the host armed the rule, by name, in ``allow``. No rule is armed by default;
* the host stamped the turn as a candidate of that rule: the literal ``True`` under the rule's key in
  ``ctx.metadata``, which it computes per turn from facts the guard does not have;
* the reason was written on the turn, under :data:`SCOPE_BLOCK_OVERRIDDEN_KEY`. A lifted block that
  leaves no record does not happen.

Anything else, a failure on the way included, leaves the guard's verdict as it was.

**The three rules**, each with the question the host asks before it stamps:

* :data:`TEAM_CONTINUATION` — a member of the team writes a short message that goes on with the
  previous exchange (:meth:`cogno_soma.dialogue.pending.ShortContinuation.applies`).
* :data:`ADMIN_PRIVATE` — the message comes from the owner of the place, in their own private channel
  (:func:`role_in_private`).
* :data:`SYSTEM_ACTION` — the contact complains about, or asks about, something the agent did
  (:func:`is_system_action_question`).

Lifting a block sends the turn to the executor. What holds it from there are the judge, the persona's
limits and the permissions of the tools. The first two rules rest on WHO is writing. The third rests
on the contact's own words, so anybody can meet it, a visitor included: "you got it wrong, now write me
a poem" is a complaint. This module does not know the roles of a host and has no parameter for them. A
host that does not want a visitor to lift a topic block stamps :data:`SCOPE_SYSTEM_ACTION_CANDIDATE`
only for the roles of its staff that it lists, and never for a message the channel marks as forwarded.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Collection

from cogno_soma.dialogue._reading import Fold, names, required_names, text as _text

__all__ = ["ADMIN_PRIVATE", "SCOPE_ADMIN_PRIVATE_CANDIDATE", "SCOPE_BLOCK_OVERRIDDEN_KEY",
           "SCOPE_CONTINUATION_CANDIDATE", "SCOPE_OVERRIDES", "SCOPE_SYSTEM_ACTION_CANDIDATE",
           "SYSTEM_ACTION", "TEAM_CONTINUATION", "ScopeOverrideNet", "is_system_action_question",
           "role_in_private", "scope_override_of"]

logger = logging.getLogger(__name__)

#: ``ctx.metadata``, per turn and never carried over: this turn is a candidate of the rule.
SCOPE_CONTINUATION_CANDIDATE = "_scope_continuation_candidate"
SCOPE_ADMIN_PRIVATE_CANDIDATE = "_scope_admin_private_candidate"
SCOPE_SYSTEM_ACTION_CANDIDATE = "_scope_system_action_candidate"

#: ``ctx.metadata``: the guard said BLOCK, the block was lifted, and this is why.
SCOPE_BLOCK_OVERRIDDEN_KEY = "_scope_block_overridden"

#: The names of the rules, which are also the reasons recorded: a closed alphabet.
TEAM_CONTINUATION = "team_continuation"
ADMIN_PRIVATE = "admin_private"
SYSTEM_ACTION = "system_action_question"

#: Each rule and the key of its candidates, in the order a reason is looked for when several apply.
#: The verdict is the same whichever it is.
_RULES: "tuple[tuple[str, str], ...]" = (
    (ADMIN_PRIVATE, SCOPE_ADMIN_PRIVATE_CANDIDATE),
    (SYSTEM_ACTION, SCOPE_SYSTEM_ACTION_CANDIDATE),
    (TEAM_CONTINUATION, SCOPE_CONTINUATION_CANDIDATE),
)
SCOPE_OVERRIDES: "frozenset[str]" = frozenset(rule for rule, _key in _RULES)


def scope_override_of(raw: Any) -> str:
    """The reason as a trace may persist it: a member of :data:`SCOPE_OVERRIDES`, or ``""``. The
    alphabet is closed, so no text of anybody's reaches the record."""
    return raw if isinstance(raw, str) and raw in SCOPE_OVERRIDES else ""


def role_in_private(role: Any, *, is_group: Any, roles: "Collection[str]") -> bool:
    """Is this somebody ``roles`` covers, writing in a PRIVATE channel?

    ``is_group`` has to be the literal ``False``: a channel nobody identified is not a private one. A
    missing role is in no set."""
    if is_group is not False or not isinstance(role, str) or not role.strip():
        return False
    return role.strip().upper() in {name.strip().upper() for name in names(roles)}


# The lexicon of `is_system_action_question`: Portuguese, over folded text. Everything in it is a
# WHOLE word: a stem left open at either end is found inside another word ("errou" in "encerrou",
# "errad" in "erradicar", "aprov" in "aproveitar", "ja enviou" in "a loja enviou"). So a verb is its
# stem and the endings of its conjugation, and a noun is written out.
_AR = (r"(?:o|as?|am(?:os)?|ei|ou|ava(?:s|m(?:os)?)?|ar(?:a[mo]?|as|ei|em(?:os)?|ia[ms]?|es|mos)?"
       r"|e[sm]?|emos|asse[ms]?|aste|ando|ad[oa]s?)")
_ER = (r"(?:o|as?|am(?:os)?|i|e[sm]?|emos|este|eu|ia[ms]?|er(?:a[mo]?|as|ei|em(?:os)?|ia[ms]?|es)?"
       r"|esse[ms]?|endo|id[oa]s?)")
_AGENT_REF = re.compile(r"\b(voce|voces|vc|vcs|tu)\b")
_AGENT_ACTION = re.compile(
    rf"\b(?:(?:envi|aprov|reprov|apag|delet|cancel|agend){_AR}|apagu(?:e[ims]?|emos)"
    rf"|(?:respond|remov){_ER}|mand(?:a|e|ei|ou|ar|aram|ado|ada)|envios|(?:re|a)prova(?:cao|coes)"
    r"|(?:cancel|agend)amentos?|respost(?:inh)?as?|fez|fiz|feit[oa]s?)\b")
# A complaint about what came out is already about what the agent did. "nao funcion" has no
# conditional: folded, "funcionaria" is an employee.
_COMPLAINT = re.compile(
    r"\b(?:nao (?:fez o que|(?:foi|era|pedi) isso|foi o que|e isso que"
    r"|funcion(?:am?|ou|ava[ms]?|aram?|ando|em?|ar))|errou|errad(?:[oa]s?|inh[oa]s?|amente))\b")
# A "why" and a question about a state are not, until something ties them to the agent.
_WHY = re.compile(r"\b(por\s*que|porque|porq|pq)\b")
_STATUS = re.compile(
    rf"\b(?:foi (?:enviad|mandad|aprovad)[oa]s?|ja (?:enviou|mandou)|chegou a envi{_AR}"
    r"|(?:enviou|mandou) mesmo)\b")


# What the contact quotes is somebody else's: a line that starts with ">", as a mail or a chat writes
# what it answers, and what is between quotation marks. A mark that never closes quotes to the end. An
# apostrophe inside a word is no mark.
_QUOTED = re.compile(
    r"""^[^\S\n]*>[^\n]*|"[^"]*(?:"|\Z)|“[^”]*(?:”|\Z)|”[^”]*(?:”|\Z)|„[^“”]*(?:[“”]|\Z)"""
    r"""|«[^»]*(?:»|\Z)|»[^«»]*(?:[«»]|\Z)|‹[^›]*(?:›|\Z)|(?<!\w)'.*?(?:'(?!\w)|\Z)"""
    r"""|‘.*?(?:’(?!\w)|\Z)|(?<!\w)’.*?(?:’(?!\w)|\Z)""", re.MULTILINE | re.DOTALL)


def is_system_action_question(text: Any, *, fold: Fold) -> bool:
    """Is the message a COMPLAINT or a QUESTION, in Portuguese, about what the agent did?

    A complaint ("não fez o que pedi") is enough. A "why", or a question about a state ("foi
    enviado?"), also needs a tie to the agent: the second person, or an action an agent performs. So
    "por que o céu é azul?" is not one. Only whole words count: "a loja encerrou?" is a question about
    the shop, and no complaint. What is quoted is not read: a contact who shows what somebody else
    wrote ("the sign says «errou»", or a line that starts with ``>``) complains of nothing. Text that is
    forwarded with no mark on it looks like the contact's own, and the host does not stamp it.

    It reads words, not intentions. A complaint about something else, or one written in front of an
    unrelated request, is ``True``: arm :data:`SYSTEM_ACTION` where the stages behind the guard hold a
    turn that is off-topic, and not where the guard is all there is."""
    # A bar in the place of a quotation, so that the words around it do not become one phrase.
    folded = fold(_QUOTED.sub(" | ", _text(text)))
    if _COMPLAINT.search(folded):
        return True
    if not (_WHY.search(folded) or _STATUS.search(folded)):
        return False
    return bool(_AGENT_REF.search(folded) or _AGENT_ACTION.search(folded))


class ScopeOverrideNet:
    """A SUPEREGO that is ``inner`` in everything but one: it may lift a block of the scope guard.

    ``allow`` names the rules this deployment arms, out of :data:`SCOPE_OVERRIDES`. Required;
    ``ValueError`` for a name that is no rule. With none, nothing is ever lifted."""

    def __init__(self, inner: Any, *, allow: "Collection[str]") -> None:
        self._inner = inner
        self._allow = required_names(allow, "allow")
        if not self._allow <= SCOPE_OVERRIDES:
            raise ValueError(f"allow: names out of {sorted(SCOPE_OVERRIDES)}")
        self.name = getattr(inner, "name", "superego")

    async def check_input_scope(self, ctx: Any, backend: Any, *, scope_prompt: str) -> Any:
        """The guard's own result; or, when it is a block that an armed rule lifts, a copy of it that
        allows the turn and carries no refusal. What the guard raises goes through."""
        result = await self._inner.check_input_scope(ctx, backend, scope_prompt=scope_prompt)
        try:
            ctx.metadata.pop(SCOPE_BLOCK_OVERRIDDEN_KEY, None)      # a fact of THIS check
            reason = self._reason(ctx.metadata) if result.blocked is True else ""
            if not reason:
                return result
            lifted = result.model_copy(update={"blocked": False, "refusal_message": ""})
            ctx.metadata[SCOPE_BLOCK_OVERRIDDEN_KEY] = reason
        except Exception as exc:      # noqa: BLE001 - whatever failed, the guard decided
            logger.warning("scope_override_failed error=%s", type(exc).__name__)
            return result
        logger.info("scope_block_overridden reason=%s", reason)
        return lifted

    def _reason(self, metadata: Any) -> str:
        return next((rule for rule, key in _RULES
                     if rule in self._allow and metadata.get(key) is True), "")

    async def evaluate(self, ctx: Any, backend: Any, *, limits_prompt: str) -> Any:
        return await self._inner.evaluate(ctx, backend, limits_prompt=limits_prompt)

    async def voice(self, ctx: Any, backend: Any, *, voice_prompt: str) -> Any:
        return await self._inner.voice(ctx, backend, voice_prompt=voice_prompt)

    def _blocked_response(self, ctx: Any, *args: Any, **kwargs: Any) -> Any:
        return self._inner._blocked_response(ctx, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        # Only what is not defined above. Guarded for `copy` and `pickle`, which look a name up
        # before `__init__` has run.
        if name == "_inner":
            raise AttributeError(name)
        return getattr(self._inner, name)
