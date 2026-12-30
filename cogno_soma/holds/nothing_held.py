"""A yes when nothing is held.

The confirmation gate asks its own question and ends the turn before the voice speaks. So a voice that
asks "may I send it?" made a proposal nobody keeps, and the "sim" to it has nothing to release: the
turn is read as small talk, the voice answers alone, and it may say that the thing was done.

**The net.** :func:`apply_nothing_held_net` replaces such a reply with a fixed sentence of yours. One
sentence is not true of every such turn, so there are three cases (:func:`nothing_held_case`):

* :data:`CASE_EXPIRED`: the proposal the contact answers was shown, and it is too old. The sentence says so
  and offers to prepare it again, and the yes to THAT goes to the executor (:func:`text_proposal_record`);
* :data:`CASE_ANSWER`: the contact answered a question of the assistant's own. The turn asks you for one more
  step, through the executor, and once (:func:`wants_another_step`). The fixed sentence is already in the reply,
  and is what goes out when there is no such step;
* ``""``, everything else: nothing is waiting, and the sentence says that.

A message that turns the matter down (:func:`refuses`) is never one of the first two: nobody sends an executor
after a no, and nobody offers again what was just refused.

**The facts.** A turn that ended by asking can leave one behind, in the session state, for ONE turn.
Each has three functions: ``*_record`` writes it, ``pending_*`` reads it back checked (it comes from a
store), and the third says whether this message answers it.

==================  ===================================================  =============================
the fact            the turn that left it                                what the yes does
==================  ===================================================  =============================
text proposal       the executor's draft asked, with a gated write on    the executor runs; no tool is
                    the table and none called                            forced
read offer          the executor read and found nothing, and the voice   the executor runs with that
                    offered to look again                                READ forced
read first          a held write was refused for want of a read          the same
service choice      a held call was refused for want of a choice, and    the held call is armed again
                    the reply listed the choices                         with the one that was picked
group choice        a held call was refused because its destination      the same
                    matched nothing, and the reply listed the names
==================  ===================================================  =============================

None of them confirms anything. What the executor calls, and the call that is armed again, go through
the confirmation gate from the start.

The ``answers_*`` and ``*_rearm`` functions ask for ``live_hold``, ``agent_opened`` and
``other_owner``. Only ``False`` in all three reads the record: with a live hold the yes is the answer
to it, on a turn the agent opened nobody answered, and another owner is another question that was
waiting for the same yes.

A record holds a persona id, an instant, tool names and what is listed for each. Never the contact's
message.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Collection, Iterable, Mapping, Optional, Sequence, Union

from cogno_soma.holds._reading import (NEGATIVE_WORDS, PERSONA_ID_RE, TOOL_NAME_RE, call_parts, closed_names,
                                       found_by_name, has_refusal_mark, instant, persona_of, refusal_words)
from cogno_soma.holds.choice import ChoiceWords, chosen
from cogno_soma.holds.clock import NoClock, inside
from cogno_soma.holds.decision import (NEGATION_ADVERBS, WHOLE_YES_PHRASES, HoldRules, _is_whole_refusal,
                                       is_bare_affirmative, is_whole_message, says_yes_to, whole_message_words)
from cogno_soma.holds.facts import SearchName
from cogno_soma.pipeline import _ends_as_a_question

__all__ = [
    "ARMED", "ASKED_STOP_REASON", "AWAITING_CONFIRMATION_KEY", "CASE_ANSWER", "CASE_EXPIRED", "CHOICE_OUTCOMES",
    "EXECUTOR_ROUTE_TRACE_KEY", "EXPIRED_SAID_KEY", "ExpiredTexts",
    "FACT_READ_FIRST", "FACT_READ_OFFER", "FACT_TEXT_PROPOSAL", "FELL_THROUGH", "GATED_WRITES_KEY",
    "GROUP_CHOICE_MARKER_KEY", "GROUP_CHOICE_STATE_KEY", "GROUP_CHOICE_TRACE_KEY", "HOLD_CARRIED_KEY",
    "NOTHING_HELD_CASES", "NOTHING_HELD_TRACE_KEY", "NothingHeldTexts", "READ_FIRST_MARKER_KEY",
    "READ_FIRST_STATE_KEY", "READ_FIRST_TRACE_KEY", "READ_OFFER_STATE_KEY", "READ_OFFER_TRACE_KEY", "RULE",
    "SERVICE_CHOICE_MARKER_KEY", "SERVICE_CHOICE_STATE_KEY", "SERVICE_CHOICE_TRACE_KEY", "STEP_AGAIN_KEY",
    "TEXT_PROPOSAL_MAX_WRITES", "TEXT_PROPOSAL_STATE_KEY", "TEXT_PROPOSAL_TRACE_KEY",
    "answers_read", "answers_text_proposal", "apply_nothing_held_net", "asks_to_confirm",
    "asks_with_nothing_held", "draft_ends_asking", "empty_read_executed", "executor_route_fact",
    "executor_route_trace_section", "gated_writes", "group_choice_rearm", "group_choice_record",
    "group_choice_seed", "group_yes_with_nothing_held", "left_section", "nothing_held_case",
    "nothing_held_trace_section", "outcome_section",
    "pending_group_choice", "pending_read_first", "pending_read_offer", "pending_service_choice",
    "pending_text_proposal", "read_first_record", "read_offer_record", "refuses", "service_choice_rearm",
    "service_choice_record", "text_proposal_record", "wants_another_step"]

logger = logging.getLogger(__name__)

# ── the keys: ``ctx.metadata`` unless it says "state" ─────────────────────────────────────────

#: True on the turn whose own call the gate held.
AWAITING_CONFIRMATION_KEY = "_awaiting_confirmation"
#: True on a turn that carries an earlier proposal forward.
HOLD_CARRIED_KEY = "_hold_carried"
#: The net's trace stamp, and the one rule it names.
NOTHING_HELD_TRACE_KEY = "_nothing_held"
RULE = "confirmation_without_hold"
#: True on a turn that asks you for one more step (:func:`wants_another_step`, which takes it out).
STEP_AGAIN_KEY = "_nothing_held_step_again"
#: The sentence of yours that said a proposal expired, on the turn that said it.
EXPIRED_SAID_KEY = "_nothing_held_expired_said"

#: State, and the stamp of the turn that left it.
TEXT_PROPOSAL_STATE_KEY, TEXT_PROPOSAL_TRACE_KEY = "_text_proposal", "_text_proposal_trace"
READ_OFFER_STATE_KEY, READ_OFFER_TRACE_KEY = "_read_offer", "_read_offer_trace"
READ_FIRST_STATE_KEY, READ_FIRST_TRACE_KEY = "_read_first", "_read_first_trace"
SERVICE_CHOICE_STATE_KEY, SERVICE_CHOICE_TRACE_KEY = "_service_choice", "_service_choice_trace"
GROUP_CHOICE_STATE_KEY, GROUP_CHOICE_TRACE_KEY = "_group_choice", "_group_choice_trace"
#: The gated writes of the turn's table (:func:`gated_writes`).
GATED_WRITES_KEY = "_offered_gated_writes"
#: What the refusal of a held call leaves for its record: ``{"read_tool"}``, ``{"call", "item_ids"}``
#: and ``{"call", "names"}`` (:func:`group_choice_seed`).
READ_FIRST_MARKER_KEY = "_read_first_marker"
SERVICE_CHOICE_MARKER_KEY = "_service_choice_marker"
GROUP_CHOICE_MARKER_KEY = "_group_choice_marker"
#: ``{"fact", "rerouted"}`` on a turn a fact sent to the executor.
EXECUTOR_ROUTE_TRACE_KEY = "_executor_route"

#: The facts of this module that send a short turn to the executor.
FACT_TEXT_PROPOSAL = "text_proposal_without_hold"
FACT_READ_OFFER = "read_offer_without_hold"
FACT_READ_FIRST = "read_first_without_arm"

#: What a yes with nothing held was about (:func:`nothing_held_case`). ``""``, neither, is the third case.
CASE_EXPIRED = "expired"
CASE_ANSWER = "answer"
NOTHING_HELD_CASES = (CASE_EXPIRED, CASE_ANSWER)

#: What became of a choice: the held call was armed again, or the message picked nothing.
ARMED, FELL_THROUGH = "armed", "fell_through"
CHOICE_OUTCOMES = (ARMED, FELL_THROUGH)

#: The pipeline's stop reason for "the turn ended by asking the contact".
ASKED_STOP_REASON = "needs_clarification"
#: How many tool names a text proposal keeps.
TEXT_PROPOSAL_MAX_WRITES = 8
#: The id of a catalog item, ``kind:slug``.
_ITEM_ID_RE = re.compile(r"[a-z]+:[a-z0-9_]+")

# ── what turns the matter down ────────────────────────────────────────────────────────────────

#: Words that refuse a held action wherever they are, and that said with nothing held drop ONE thing and ask for
#: another ("esquece a de ontem, é a de hoje"): here they refuse only as the whole message.
_DROPS_ONE_THING = frozenset({"esquece", "esqueça", "esqueca", "desisto", "pare", "parem", "recuse"})
_REFUSES_ANYWHERE = NEGATIVE_WORDS - _DROPS_ONE_THING | NEGATION_ADVERBS
#: The "no" of English and Spanish. It is also the Portuguese "em + o" ("no grupo dos pais"), so where the
#: conversation may be Portuguese it refuses only with nothing after it: "no, déjalo", "ahora no".
_NO = re.compile(r"\bno[ \t]*(?:[,.;!…\n]|$)|\bnot\b|n['’]t\b", re.IGNORECASE)
_NO_ANYWHERE = re.compile(r"\bno\b", re.IGNORECASE)
#: What turns the matter down when it is ALL the message says: the "no" of a chat, and an idiom, in Portuguese,
#: English and Spanish. Closed. "deixa eu ver, a das 9h" and "nada de recado, marca a consulta" are answers. A
#: phrase missing here sends an executor after a no; one read wrongly costs a fixed sentence.
_LETS_GO = NEGATIVE_WORDS | frozenset((
    "n|nn|ñ|naum|nem|num quero|nem precisa|nem pensar|nem quero|de jeito nenhum|negado|nego|recusado|cancelado|"
    "sem necessidade|vou pensar|deixa|deixe|deixa isso|deixa pra lá|"
    "deixa pra la|deixa para lá|deixe pra lá|deixe para lá|deixa quieto|deixa assim|deixa como está|deixa estar|"
    "pode deixar|pode deixar assim|pode esquecer|pode parar|esquece isso|esqueça isso|"
    "desisti|dispenso|cancele|mudei de ideia|para|parar|para com isso|depois eu vejo|depois a gente vê|só isso|"
    "só isso mesmo|era só isso|nada|nada disso|nada mais|nenhum|nenhuma|nenhum deles|nenhuma delas|nenhum dos dois|"
    "nenhuma das duas|nope|nops|nah|no need|no way|maybe later|i changed my mind|never mind|nevermind|"
    "forget it|forget about it|leave it|drop it|skip it|stop|"
    "stop it|cancel|cancel it|cancel that|déjalo|dejalo|déjalo así|deja|olvídalo|olvidalo|olvida eso|cancélalo|"
    "cancelalo|ni hablar|déjalo estar|para nada|nada más|ninguno|ninguna").split("|"))
#: The words of courtesy around one ("ah, deixa", "esquece, obrigada"), and a "não" with letters to spare.
_AROUND = frozenset("ah|ok|tá|ta|então|entao|bom|obrigado|obrigada|valeu|well|thanks|gracias".split("|"))
_LONG_NO = re.compile(r"n+[aã]+o+")


def refuses(text: str, *, lang: str) -> bool:
    """Does the contact turn down what was asked, with nothing held? The one reader of this module.

    A word that refuses or a negation adverb, a mark that does, a whole-message "no", or a whole message that
    lets the matter go ("deixa pra lá", "never mind", "olvídalo"). ``lang`` is the language of the conversation:
    in English or Spanish any "no" refuses, and in another one only a "no" with nothing after it does, because
    "no grupo dos pais" is an answer. Over a held action the reader is
    :func:`~cogno_soma.holds.decision.is_negative`."""
    raw = str(text or "")
    whole = " ".join(w for w in (whole_message_words(raw) or "").split() if w not in _AROUND)
    return (has_refusal_mark(raw) or _is_whole_refusal(raw) or bool(refusal_words(raw) & _REFUSES_ANYWHERE)
            or bool(_NO.search(raw)) or whole in _LETS_GO or bool(_LONG_NO.fullmatch(whole))
            or str(lang or "")[:2].lower() in ("en", "es") and bool(_NO_ANYWHERE.search(raw)))


# ── the net ───────────────────────────────────────────────────────────────────────────────────

_ACTION_PT = (r"(?:prosseguir|seguir|enviar|mandar|notificar|avisar|agendar|marcar|cancelar|"
              r"remarcar|registrar|registar|lan[cç]ar|encaminhar)")
_ACTION_SUBJ_PT = (r"(?:envie|mande|notifique|avise|agende|marque|cancele|remarque|registre|"
                   r"registe|lance|prossiga|publique|poste)")
_OBJECT_PT = (r"(?:o envio|a notifica[cç][aã]o|a mensagem|o recado|o agendamento|o cancelamento|"
              r"o registro|o registo|o lan[cç]amento)")
_ACTION_EN = r"(?:go ahead|proceed|send|notify|book|cancel|register|schedule|record)"
_ACTION_ES = r"(?:enviar|mandar|notificar|avisar|agendar|cancelar|registrar|proceder|seguir)"
#: "Confirm / authorise that I do X". Closed on verbs of ACTION: "may I help with anything else?" is
#: a courtesy and not a proposal.
_ASKS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\bconfirm\w*\b[^.!?\n]{0,40}\bse (?:eu )?posso\b",
    rf"\bposso {_ACTION_PT}\b[^!?\n]{{0,160}}\?",
    rf"\b(?:confirma|confirme|confirmar|autoriza|autorize|autorizar)\b[^.!?\n]{{0,30}}\b{_OBJECT_PT}\b",
    rf"\bquer(?:es)? que (?:eu )?{_ACTION_SUBJ_PT}\b[^!?\n]{{0,160}}\?",
    r"\bgostaria que eu (?:enviasse|mandasse|publicasse|postasse)\b[^!?\n]{0,160}\?",
    rf"\b(?:shall|should|may|can) i {_ACTION_EN}\b[^!?\n]{{0,160}}\?",
    r"\bplease confirm (?:if|whether|that) i (?:can|may|should)\b",
    rf"\bdo you want me to {_ACTION_EN}\b[^!?\n]{{0,160}}\?",
    rf"\bpuedo {_ACTION_ES}\b[^!?\n]{{0,160}}\?",
    r"\bconfirm\w* si (?:yo )?puedo\b"))


def asks_to_confirm(reply: str) -> bool:
    """Does the reply ask the contact to confirm or to authorise an ACTION? In pt, en or es."""
    text = str(reply or "")
    return any(p.search(text) for p in _ASKS)


@dataclass(frozen=True)
class NothingHeldTexts:
    """Your sentence for "nothing is waiting for your answer", by two-letter language code, and the
    code to use for a language that is not there. Do not close it with "may I go on?": a yes to it
    must have nothing to release."""

    texts: "Mapping[str, str]"
    default_lang: str

    def __post_init__(self) -> None:
        if (self.default_lang not in self.texts
                or not all(isinstance(t, str) and t.strip() for t in self.texts.values())):
            raise ValueError("texts needs a sentence for default_lang, and no empty one")

    def text(self, lang: str) -> str:
        return self.texts.get(str(lang or "")[:2].lower()) or self.texts[self.default_lang]


@dataclass(frozen=True)
class ExpiredTexts(NothingHeldTexts):
    """Your sentence for a proposal that expired before it was answered (:data:`CASE_EXPIRED`): it says so, and
    asks whether to prepare it AGAIN. The yes to it goes to the executor, so it has to END asking, and it may not
    ask whether to send (:func:`asks_to_confirm`): nothing is held for that yes."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not all(draft_ends_asking(t) and not asks_to_confirm(t) for t in self.texts.values()):
            raise ValueError("each sentence has to end asking whether to prepare it again, and not whether to send it")


def nothing_held_case(said: Any, *, expired: bool, previous_reply: Any, agent_opened: bool, lang: str) -> str:
    """What the message of a turn with nothing held was about: a value of :data:`NOTHING_HELD_CASES`, or ``""``.

    ``expired`` says that this turn dropped a proposal as too old
    (:data:`~cogno_soma.holds.decision.DROP_STALE`). ``previous_reply`` is the last reply the contact read, and a
    question at its end is what they are answering. ``agent_opened`` is a turn nobody wrote: it answers nothing.
    Neither does a message that refuses (:func:`refuses`)."""
    words = said if isinstance(said, str) else ""
    if agent_opened is not False or refuses(words, lang=lang):
        return ""
    if expired is True:
        return CASE_EXPIRED
    return CASE_ANSWER if words.strip() and draft_ends_asking(previous_reply) else ""


def apply_nothing_held_net(ctx: Any, *, texts: NothingHeldTexts, lang: str, exempt: bool,
                           expired_texts: "Optional[ExpiredTexts]" = None, expired: bool = False,
                           previous_reply: str = "", agent_opened: bool = False, redone: bool = False,
                           only_cut: bool = False) -> bool:
    """Replace a voiced reply that asks for a confirmation NOTHING is waiting for. ``True`` when it did.

    Only when the executor did not run (its own question may be a proposal, see the text proposal),
    nothing is held on this turn or carried from another, and no other net rewrote the reply
    (``metadata["grounding_rewrite"]``). ``only_cut`` says that what is there only took sentences OUT of it: what
    is left is the voice's, and is read. ``exempt`` is a turn whose replies are fixed sentences of
    yours. Call it after your other nets. Never raises.

    The rest chooses WHAT is said, and never whether the reply is replaced; left out, it is always the sentence of
    ``texts``. ``expired``, ``previous_reply`` and ``agent_opened`` are the facts of :func:`nothing_held_case`:

    * :data:`CASE_EXPIRED`, only with ``expired_texts``: the reply is your sentence of a proposal that expired.
      Then :func:`text_proposal_record` leaves the record for the yes to it;
    * :data:`CASE_ANSWER`: the reply is the one of ``texts``, and the turn asks for one more step
      (:func:`wants_another_step`). Not on a turn that was already ``redone``, nor over a reply another net
      rewrote."""
    try:
        sr, meta = getattr(ctx, "superego_result", None), getattr(ctx, "metadata", None)
        meta = {} if meta is None else meta
        rewritten = meta.get("grounding_rewrite")
        if (exempt or sr is None or getattr(sr, "blocked", False)
                or getattr(ctx, "ego_result", None) is not None
                or getattr(ctx, "turn_executions", None)
                or meta.get(AWAITING_CONFIRMATION_KEY) or meta.get(HOLD_CARRIED_KEY)
                or rewritten and only_cut is not True
                or not asks_to_confirm(str(getattr(sr, "response", "") or ""))):
            return False
        case = _case_of(ctx, expired=expired is True and expired_texts is not None, previous_reply=previous_reply,
                        agent_opened=agent_opened, lang=lang)
        sr.response = (expired_texts if expired_texts and case == CASE_EXPIRED else texts).text(lang)
        meta[NOTHING_HELD_TRACE_KEY] = {"rule": RULE, "replaced": True, **({"case": case} if case else {})}
        if case == CASE_EXPIRED:
            meta[EXPIRED_SAID_KEY] = sr.response
        elif case == CASE_ANSWER and not rewritten and redone is False:
            meta[STEP_AGAIN_KEY] = True
    except Exception:      # noqa: BLE001 — a net never fails the turn it guards
        return False
    logger.warning("nothing_held_net rule=%s", RULE)
    return True


def _case_of(ctx: Any, *, expired: bool, previous_reply: Any, agent_opened: bool, lang: str) -> str:
    try:
        return nothing_held_case(getattr(ctx, "user_input", ""), expired=expired, previous_reply=previous_reply,
                                 agent_opened=agent_opened, lang=lang)
    except Exception:      # noqa: BLE001 — facts nobody can read are neither case, and the reply still goes
        return ""


def wants_another_step(ctx: Any) -> bool:
    """Does this turn ask to be run once more, through the executor? It answers ``True`` ONCE: the request goes
    out of the metadata with the answer.

    The contact answered a question of the assistant's own and the voice, alone, made a proposal of it that
    nothing holds. Run the SAME message again and send it to the executor, with no correction (nobody rejected a
    draft) and with no tool forced; its call goes through the confirmation gate. Hand the net ``redone=True`` on that
    second pass, and when :func:`asks_with_nothing_held` says that it asks again, or when it fails, the reply of
    the FIRST pass goes out: it is already your fixed sentence. A turn that wrote something is never run
    again."""
    meta = getattr(ctx, "metadata", None)
    return isinstance(meta, dict) and meta.pop(STEP_AGAIN_KEY, None) is True


def asks_with_nothing_held(ctx: Any, *, voiced: bool) -> bool:
    """Does this turn end with the VOICE asking to confirm, and nothing held? Ask it of the second pass of
    :data:`CASE_ANSWER`: the executor ran there, so the net does not read it. ``voiced`` says that the voice wrote
    the reply; a question of your own ("I did not find that person. Shall I book with …?") says what is
    missing, and is no phantom."""
    meta = getattr(ctx, "metadata", None)
    held = isinstance(meta, Mapping) and bool(meta.get(AWAITING_CONFIRMATION_KEY))
    reply = getattr(getattr(ctx, "superego_result", None), "response", None)
    return voiced is True and not held and asks_to_confirm(str(reply or ""))


def nothing_held_trace_section(raw: Any) -> "dict[str, Any]":
    """The trace block of :data:`NOTHING_HELD_TRACE_KEY`: the rule, ``replaced`` and, when it was one of
    :data:`NOTHING_HELD_CASES`, the ``case``. Never a text."""
    if not (isinstance(raw, Mapping) and raw.get("replaced") is True and raw.get("rule") == RULE):
        return {}
    case = raw.get("case")
    return {"rule": RULE, "replaced": True, **({"case": case} if case in NOTHING_HELD_CASES else {})}


def group_yes_with_nothing_held(*, said: str, held_at_start: bool, previous_reply: str) -> bool:
    """In a GROUP, is this a bare yes of a member who had nothing held?

    The voice may take it for the answer to somebody else's proposal and say that it is done, which
    :func:`apply_nothing_held_net` does not see. Read from the turn's shape alone: the bare yes, no
    hold of THIS member when the turn began, and no question in the last reply to this member."""
    return not held_at_start and is_bare_affirmative(said) and "?" not in (previous_reply or "")


# ── what the five facts share ─────────────────────────────────────────────────────────────────

def _left_by(persona_id: Any, now: Any, exempt: "Collection[str]") -> "Optional[dict[str, Any]]":
    """The two fields every record has. ``exempt`` are the personas that never leave one."""
    pid, at = persona_of(persona_id, exempt), instant(now)
    return None if not pid or at is None else {"persona": pid, "at": at}


def _pending(state: Any, key: str, now: float, ttl_s: "Union[float, NoClock]",
             exempt: "Collection[str]") -> "tuple[Optional[dict[str, Any]], Mapping[str, Any]]":
    """``(those two fields, the raw record)`` when the state has a readable one inside the clock."""
    rec = state.get(key) if isinstance(state, Mapping) else None
    if not isinstance(rec, Mapping) or not inside(rec.get("at"), now=now, ttl_s=ttl_s):
        return None, {}
    pid = rec.get("persona")
    if not isinstance(pid, str) or not PERSONA_ID_RE.fullmatch(pid):
        return None, {}
    return _left_by(pid, rec["at"], exempt), rec


def _is_read(rec: Any, persona_id: str, live_hold: bool, agent_opened: bool, other_owner: bool) -> bool:
    """Is the record this turn's to answer? The guards of the module docstring, and the same persona:
    another one proposed nothing."""
    return (isinstance(rec, Mapping) and live_hold is False and agent_opened is False
            and other_owner is False and bool(rec.get("persona"))
            and rec["persona"] == str(persona_id or "").strip().upper())


def _marker(ctx: Any, key: str) -> "Mapping[str, Any]":
    raw = (getattr(ctx, "metadata", None) or {}).get(key)
    return raw if isinstance(raw, Mapping) else {}


def _tool(raw: Any) -> str:
    return raw if isinstance(raw, str) and TOOL_NAME_RE.fullmatch(raw) else ""


def _held_call(raw: Any) -> "Optional[dict[str, Any]]":
    """A stored call, checked: a tool name and a mapping of arguments."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("arguments"), Mapping):
        return None
    tool = _tool(raw.get("tool"))
    return {"tool": tool, "arguments": dict(raw["arguments"])} if tool else None


def left_section(raw: Any) -> "dict[str, Any]":
    """The trace block of the turn that LEFT a fact: ``{"left": True}`` or nothing."""
    return {"left": True} if isinstance(raw, Mapping) and raw.get("left") is True else {}


def outcome_section(raw: Any, outcomes: "Collection[str]") -> "dict[str, Any]":
    """The trace block of a turn with an outcome: one of ``outcomes``, or nothing."""
    outcome = raw.get("outcome") if isinstance(raw, Mapping) else None
    return {"outcome": outcome} if isinstance(outcome, str) and outcome in outcomes else {}


# ── a proposal in text, and a read that was offered ───────────────────────────────────────────

def gated_writes(dispatcher: Any, offered: "Optional[Iterable[Any]]") -> "frozenset[str]":
    """The tools of ``offered`` the confirmation gate would HOLD, asked of the dispatcher's own policy:
    the mutating ones it confirms by name, and those that ask by themselves (``confirms_itself``). A
    dispatcher with no policy declared nothing."""
    from cogno_anima.tools import ToolPolicyDispatcher
    if not isinstance(dispatcher, ToolPolicyDispatcher):
        return frozenset()
    itself, out = getattr(dispatcher, "confirms_itself", None), set()
    for name in offered or ():
        try:
            if _tool(name) and dispatcher.is_mutating(name) and (
                    dispatcher.requires_confirmation(name) or (callable(itself) and itself(name))):
                out.add(name)
        except Exception:      # noqa: BLE001 — a tool that cannot be read is not a gated write
            continue
    return frozenset(out)


def draft_ends_asking(draft: Any) -> bool:
    """Does the executor's draft END by asking? The last of ``?``, ``!`` and ``.`` decides, and what
    comes after it (blanks, an emoji, a closing quote) is ignored. The form only: an open question
    ends the same way as a proposal."""
    return isinstance(draft, str) and _ends_as_a_question(draft)


def _asked_and_was_read(ctx: Any, awaiting: bool, replaced: bool) -> Any:
    """The executor's result, when the turn ended by asking the contact something they READ, with
    nothing held; else ``None``."""
    ego = getattr(ctx, "ego_result", None)
    if (awaiting is not False or replaced is not False or ego is None
            or str(getattr(ctx, "stop_reason", "") or "") != ASKED_STOP_REASON
            or getattr(ego, "pending_confirmation", None)
            or not draft_ends_asking(getattr(getattr(ctx, "superego_result", None), "response", None))):
        return None
    return ego


def _said_it_expired(ctx: Any) -> bool:
    """Is the reply of this turn the sentence that said a proposal expired? Another rule may have changed it."""
    said = (getattr(ctx, "metadata", None) or {}).get(EXPIRED_SAID_KEY)
    return isinstance(said, str) and said == getattr(getattr(ctx, "superego_result", None), "response", None)


def text_proposal_record(ctx: Any, *, persona_id: str, gated: "Optional[Iterable[Any]]", awaiting: bool,
                         replaced: bool, exempt_personas: "Collection[str]",
                         now: float) -> "Optional[dict[str, Any]]":
    """The text proposal THIS turn leaves, or ``None``: ``{"persona", "at", "writes"}``.

    The turn ended by asking, the executor's draft did too (a question the voice added is nobody's
    proposal), and a gated write (:func:`gated_writes`) was on its table. ``awaiting`` says something
    is held on this turn, and ``replaced`` that one of your nets put another text in the place of the
    reply. Only ``False`` in both leaves a record. ``exempt_personas`` never leave nor read one.

    The turn that said a proposal EXPIRED (:data:`CASE_EXPIRED`) leaves one too, with every write of ``gated``: the
    question is yours, no executor ran, and the yes to it is the yes to prepare the thing again. ``replaced`` is not
    asked there: the sentence IS the text your net put in, and only the reply that is still that sentence counts.
    The call that expired is not in the record: what the executor makes of it is proposed, and waits for its own
    yes."""
    try:
        expired = awaiting is False and _said_it_expired(ctx)
        ego = None if expired else _asked_and_was_read(ctx, awaiting, replaced)
        if not expired and (ego is None or not draft_ends_asking(getattr(ego, "draft", None))):
            return None
        offered = set(gated or ())
        writes = sorted(n for n in (offered if expired else offered & set(getattr(ego, "tools_offered", None) or ()))
                        if _tool(n))
        rec = _left_by(persona_id, now, exempt_personas)
        return {**rec, "writes": writes[:TEXT_PROPOSAL_MAX_WRITES]} if rec and writes else None
    except Exception:      # noqa: BLE001 — a turn nobody can read leaves nothing
        return None


def pending_text_proposal(state: "Optional[Mapping[str, Any]]", *, now: float,
                          ttl_s: "Union[float, NoClock]",
                          exempt_personas: "Collection[str]") -> "Optional[dict[str, Any]]":
    """The text proposal of the state, checked and inside the clock, or ``None``."""
    rec, raw = _pending(state, TEXT_PROPOSAL_STATE_KEY, now, ttl_s, exempt_personas)
    writes = raw.get("writes")
    if rec is None or not isinstance(writes, (list, tuple)) or not writes or not all(map(_tool, writes)):
        return None
    return {**rec, "writes": list(writes[:TEXT_PROPOSAL_MAX_WRITES])}


def answers_text_proposal(text: str, rec: "Optional[Mapping[str, Any]]", *, persona_id: str,
                          live_hold: bool, agent_opened: bool, other_owner: bool,
                          rules: HoldRules) -> bool:
    """Is this message the yes to the text proposal? The yes of a hold
    (:func:`~cogno_soma.holds.decision.says_yes_to`), asked with nothing held (a bare yes) and as if
    each write of the record were ("pode registrar" answers when one of that kind was on the table).

    The record has what was on the TABLE, not what the text proposed: nobody called a tool. So use the
    answer to choose the ROUTE, and never to confirm a call."""
    if not _is_read(rec, persona_id, live_hold, agent_opened, other_owner):
        return False
    writes = (rec or {}).get("writes")
    return says_yes_to(text, [], rules=rules) or any(
        says_yes_to(text, [{"tool": w, "arguments": {}}], rules=rules)
        for w in (writes if isinstance(writes, (list, tuple)) else ()))


def empty_read_executed(ego: Any) -> str:
    """The LAST read the executor ran that failed or returned nothing, by name, or ``""``. A read is a
    call whose record says ``tool_mutating is False``; ``None`` is nobody's word."""
    last = ""
    for ex in getattr(ego, "tools_executed", None) or ():
        name = _tool(getattr(ex, "tool", None))
        if (name and getattr(ex, "tool_mutating", None) is False
                and (getattr(ex, "ok", None) is False or not getattr(ex, "result", ""))):
            last = name
    return last


def read_offer_record(ctx: Any, *, persona_id: str, awaiting: bool, replaced: bool,
                      exempt_personas: "Collection[str]", now: float) -> "Optional[dict[str, Any]]":
    """The read offer THIS turn leaves, or ``None``: ``{"persona", "at", "read_tool"}``. The turn ended
    by asking, and the executor had run a read that gave nothing (:func:`empty_read_executed`). The
    other arguments are those of :func:`text_proposal_record`."""
    try:
        ego = _asked_and_was_read(ctx, awaiting, replaced)
        read_tool = empty_read_executed(ego) if ego is not None else ""
        rec = _left_by(persona_id, now, exempt_personas)
        return {**rec, "read_tool": read_tool} if rec and read_tool else None
    except Exception:      # noqa: BLE001 — a turn nobody can read leaves nothing
        return None


def read_first_record(ctx: Any, *, persona_id: str, exempt_personas: "Collection[str]",
                      now: float) -> "Optional[dict[str, Any]]":
    """The same record, from a turn that refused a held write for want of a read and stamped it under
    :data:`READ_FIRST_MARKER_KEY` (``{"read_tool": name}``)."""
    read_tool = _tool(_marker(ctx, READ_FIRST_MARKER_KEY).get("read_tool"))
    rec = _left_by(persona_id, now, exempt_personas)
    return {**rec, "read_tool": read_tool} if rec and read_tool else None


def _pending_read(state: Any, key: str, now: float, ttl_s: "Union[float, NoClock]",
                  exempt: "Collection[str]") -> "Optional[dict[str, Any]]":
    rec, raw = _pending(state, key, now, ttl_s, exempt)
    read_tool = _tool(raw.get("read_tool"))
    return {**rec, "read_tool": read_tool} if rec and read_tool else None


def pending_read_offer(state: "Optional[Mapping[str, Any]]", *, now: float,
                       ttl_s: "Union[float, NoClock]",
                       exempt_personas: "Collection[str]") -> "Optional[dict[str, Any]]":
    """The read offer of the state, checked and inside the clock, or ``None``."""
    return _pending_read(state, READ_OFFER_STATE_KEY, now, ttl_s, exempt_personas)


def pending_read_first(state: "Optional[Mapping[str, Any]]", *, now: float,
                       ttl_s: "Union[float, NoClock]",
                       exempt_personas: "Collection[str]") -> "Optional[dict[str, Any]]":
    """The read-first record of the state, checked and inside the clock, or ``None``."""
    return _pending_read(state, READ_FIRST_STATE_KEY, now, ttl_s, exempt_personas)


def answers_read(text: str, rec: "Optional[Mapping[str, Any]]", *, persona_id: str, live_hold: bool,
                 agent_opened: bool, other_owner: bool) -> bool:
    """Is this message the yes to a read offer, or to a read-first? A bare yes only: a read is a yes-or-no
    question, and names no write.

    A caller may FORCE the read on it, because a read is safe to run again. Never force a write."""
    return (_is_read(rec, persona_id, live_hold, agent_opened, other_owner)
            and (is_bare_affirmative(text) or is_whole_message(text, WHOLE_YES_PHRASES)))


# ── a held call refused for want of a choice ──────────────────────────────────────────────────
#
# These two keep the held CALL, as a carried hold does: the call is armed again without a model. It
# is a seed and not an authority. The choice is resolved against what is open on the turn that reads
# it, and the call passes every gate again.

def _item_ids(raw: Any) -> "list[str]":
    return [i for i in (raw if isinstance(raw, (list, tuple)) else ())
            if isinstance(i, str) and _ITEM_ID_RE.fullmatch(i)]


def service_choice_record(ctx: Any, *, persona_id: str, exempt_personas: "Collection[str]",
                          now: float) -> "Optional[dict[str, Any]]":
    """The record of a turn that refused a held call for want of a catalog item, or ``None``:
    ``{"persona", "at", "call", "item_ids"}``, from :data:`SERVICE_CHOICE_MARKER_KEY`."""
    marker = _marker(ctx, SERVICE_CHOICE_MARKER_KEY)
    rec = _left_by(persona_id, now, exempt_personas)
    call, item_ids = _held_call(marker.get("call")), _item_ids(marker.get("item_ids"))
    return {**rec, "call": call, "item_ids": item_ids} if rec and call and item_ids else None


def pending_service_choice(state: "Optional[Mapping[str, Any]]", *, now: float,
                           ttl_s: "Union[float, NoClock]",
                           exempt_personas: "Collection[str]") -> "Optional[dict[str, Any]]":
    """That record, read from the state, checked and inside the clock, or ``None``."""
    rec, raw = _pending(state, SERVICE_CHOICE_STATE_KEY, now, ttl_s, exempt_personas)
    call, item_ids = _held_call(raw.get("call")), _item_ids(raw.get("item_ids"))
    return {**rec, "call": call, "item_ids": item_ids} if rec and call and item_ids else None


def service_choice_rearm(text: str, rec: "Optional[Mapping[str, Any]]", *, persona_id: str,
                         live_hold: bool, agent_opened: bool, other_owner: bool,
                         items: "Iterable[tuple[str, str]]",
                         search_name: "Optional[SearchName]" = None
                         ) -> "tuple[str, Optional[dict[str, Any]]]":
    """``(the item's id, the held call)`` when this message picks ONE item, else ``("", None)``.

    ``items`` are the ``(id, name)`` of the catalog of THIS turn. ``search_name`` finds one of them
    (:class:`~cogno_soma.holds.facts.SearchName`); its query is the WHOLE message, lower-cased and with
    no punctuation, and a message that asks or has a number is not searched. With ``None``, only a name
    typed exactly as it is counts. Put the item in the call and hand it to the confirmation gate."""
    call = _held_call((rec or {}).get("call"))
    words = whole_message_words(text)
    if not _is_read(rec, persona_id, live_hold, agent_opened, other_owner) or call is None or not words:
        return "", None
    try:
        item = found_by_name(text, tuple(items or ()), query=words, search_name=search_name)[1]
    except Exception:      # noqa: BLE001 — a search that raises finds nothing
        return "", None
    return (item, call) if item else ("", None)


def _shown_names(raw: Any, max_names: int) -> "list[str]":
    names = closed_names(raw, max_names=max_names, min_names=1)
    return [] if "…" in names else names        # a list that was cut is not the one that was shown


def group_choice_seed(held: "Optional[Iterable[Any]]", *, recipient_tool: str, names: Any,
                      recipient_args: "Mapping[str, str]",
                      max_names: int) -> "Optional[dict[str, Any]]":
    """What to stamp under :data:`GROUP_CHOICE_MARKER_KEY` when a held call was refused because its
    destination matched nothing, or ``None``.

    ``held`` are the call objects this turn holds, and exactly ONE has to be of ``recipient_tool``.
    ``names`` are the names the refusal listed, at most ``max_names``. ``recipient_args`` maps each tool
    that may be armed again to the argument with its destination; any other leaves nothing."""
    calls = [c for c in held or () if getattr(c, "tool", None) == recipient_tool]
    shown = _shown_names(names, max_names)
    if recipient_tool not in recipient_args or len(calls) != 1 or not shown:
        return None
    return {"call": {"tool": recipient_tool, "arguments": call_parts(calls[0])[1]}, "names": shown}


def _group_choice(rec: "Optional[dict[str, Any]]", raw: "Mapping[str, Any]",
                  recipient_args: "Mapping[str, str]", max_names: int) -> "Optional[dict[str, Any]]":
    call, names = _held_call(raw.get("call")), _shown_names(raw.get("names"), max_names)
    if not rec or not call or call["tool"] not in recipient_args or not names:
        return None
    return {**rec, "call": call, "names": names}


def group_choice_record(ctx: Any, *, persona_id: str, exempt_personas: "Collection[str]",
                        recipient_args: "Mapping[str, str]", max_names: int,
                        now: float) -> "Optional[dict[str, Any]]":
    """The record of a turn that stamped :func:`group_choice_seed`, or ``None``:
    ``{"persona", "at", "call", "names"}``."""
    return _group_choice(_left_by(persona_id, now, exempt_personas),
                         _marker(ctx, GROUP_CHOICE_MARKER_KEY), recipient_args, max_names)


def pending_group_choice(state: "Optional[Mapping[str, Any]]", *, now: float,
                         ttl_s: "Union[float, NoClock]", exempt_personas: "Collection[str]",
                         recipient_args: "Mapping[str, str]",
                         max_names: int) -> "Optional[dict[str, Any]]":
    """That record, read from the state, checked and inside the clock, or ``None``."""
    rec, raw = _pending(state, GROUP_CHOICE_STATE_KEY, now, ttl_s, exempt_personas)
    return _group_choice(rec, raw, recipient_args, max_names)


def group_choice_rearm(text: str, rec: "Optional[Mapping[str, Any]]", *, persona_id: str,
                       live_hold: bool, agent_opened: bool, other_owner: bool,
                       offered: "Optional[Iterable[Any]]", words: ChoiceWords,
                       recipient_args: "Mapping[str, str]", max_names: int,
                       search_name: "Optional[SearchName]" = None
                       ) -> "tuple[str, Optional[dict[str, Any]]]":
    """``(the name, the held call with that destination)`` when this message picks ONE of the listed
    names (:func:`~cogno_soma.holds.choice.chosen`, over a list that may have a single one), else
    ``("", None)``. The tool has to be on THIS turn's table, ``offered``. Hand the call to the
    confirmation gate, where the name is resolved again."""
    if not _is_read(rec, persona_id, live_hold, agent_opened, other_owner):
        return "", None
    raw = rec or {}
    call, names = _held_call(raw.get("call")), _shown_names(raw.get("names"), max_names)
    if call is None or call["tool"] not in recipient_args or call["tool"] not in tuple(offered or ()):
        return "", None
    name = chosen(text, names, words=words, max_names=max_names, min_names=1, search_name=search_name)
    if not name:
        return "", None
    return name, {**call, "arguments": {**call["arguments"], recipient_args[call["tool"]]: name}}


# ── a fact sends a short turn to the executor ─────────────────────────────────────────────────

def executor_route_fact(pending: "Mapping[str, bool]", *, table: "Sequence[str]") -> str:
    """The fact that sends THIS turn to the executor: the first of ``table`` that is ``True`` in
    ``pending``, or ``""``. ``table`` is your closed list, in order of precedence: the facts of this
    module and your own. A fact outside it routes nothing."""
    return next((fact for fact in table if pending.get(fact) is True), "")


def executor_route_trace_section(raw: Any, *, table: "Collection[str]") -> "dict[str, Any]":
    """The trace block of :data:`EXECUTOR_ROUTE_TRACE_KEY`: a fact of ``table``, and whether the route
    changed."""
    fact = raw.get("fact") if isinstance(raw, Mapping) else None
    if not isinstance(fact, str) or fact not in table:
        return {}
    return {"fact": fact, "rerouted": raw.get("rerouted") is True}
