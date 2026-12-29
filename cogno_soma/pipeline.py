"""``Pipeline`` — the reference orchestrator, promoted to a shippable lib.

This is the "host glue" the ``cogno-anima`` library deliberately does NOT ship:
control flow (stage sequence + routing + the EGO⇄SUPEREGO correction loop + the
PII/scope/handoff gates + the atomicity and interception seams). It is the keystone
that imports the cognitive stages and wires them end-to-end — infra-agnostic: the
host injects backends, the dispatcher, and the prompt strings; soma never touches a
DB, an MCP client, billing, or a persona store.

    NOUMENO → NER → ID → [PII gate] → [scope gate] → EGO ⇄ SUPEREGO(judge) →
    SUPEREGO(voice) → (drift is computed inside the ID/SUPEREGO stages)

Compared to the parent ``PipelineRunner`` (1.6k lines soldered to CoreDB / MCP /
OpenTelemetry / RBAC / BudgetGuard), this keeps only the orchestration: memory,
safety, audit and atomicity become host ``Hooks``; persona selection and metering
stay at the host. The single-turn ``run_turn`` is stateless across turns (all
cross-turn state rides in ``ctx.metadata["id_state"]``); ``SessionRunner`` threads
that state for a multi-turn session.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
from pathlib import Path
from typing import Optional

from cogno_anima import EGO_PROMPT_BLOCKS, VALID_EGO_PROMPT_PATHS
from cogno_anima import metakeys as mk
from cogno_anima.types import (committed_this_turn, held_delivered_texts,
                               source_reads_not_called, wrote_for_the_contact)
from cogno_anima.stages.base import BaseStage
from cogno_anima.stages.ego import EgoStage
from cogno_anima.stages.id import IDStage
from cogno_anima.stages.ner import IntentAnalyzer
from cogno_anima.stages.noumeno import Noumeno
from cogno_anima.stages.scope_options import OUTCOME_COVERED as SELECTION_COVERED
from cogno_anima.stages.scope_options import select_scope_options
from cogno_anima.stages.superego import (JUDGE_CONVERSATIONAL_BRANCH, JUDGE_EXECUTION,
                                         JUDGE_READONLY, SuperegoStage)
from cogno_anima.tools import ToolDispatcher, ToolPolicyDispatcher
from cogno_anima.repairs import closed_repairs
from cogno_anima.verdict import VALID_VERDICT_READS
from cogno_anima.types import (IntentResult, NoumenoResult, PipelineContext,
                               StageMetrics, SuperegoResult)
from cogno_synapse import Embedder

from cogno_soma.config import TurnConfig
from cogno_soma.errors import StopPipeline
from cogno_soma.hooks import Hooks, HookFn
from cogno_soma.stages import EgoStageProtocol, IDStageProtocol, SuperegoStageProtocol
from cogno_soma.trace_cuts import ToolResultLimitFn, cut_with_mark, resolve_limit
# Judge critiques are model prose; the whole point is to make a red check explainable, and a
# couple of sentences does that. Unbounded, they ride into whatever the host persists.
_CRITIQUE_CHARS = 400

# Same bound, same reason, for what each attempt EXECUTED: a tool result is model-facing prose
# and the arguments can embed user text, so both are stringified and cut before they ride in
# persisted metadata. Small on purpose — the question this answers is "which rows did the
# rejected attempt touch", not "what did the tool say in full".
#
# The RESULT's ceiling left this file: it is one half of a pair with the host reader's, the pair
# was 200-against-240 (the writer BELOW the reader, so the reader's ceiling never bit on the
# ledger and its cut mark never appeared there), and the two halves now share one home —
# ``cogno_soma.trace_cuts``, whose docstring carries the argument. The arguments' ceiling stays
# here: it answers a different question (the argument NAMES the row; 160 characters of JSON is
# the deliberate answer), the host applies no mark of its own to that field, and marking one
# side of an unmarked pair would rebuild the asymmetry in mirror image.
_TOOL_ARGS_CHARS = 160
# Entries per attempt. The per-field cuts bound each entry; nothing bounded the LIST — and the
# real ceiling is not the default max_steps: premium plans inject ego_max_steps=25, calls per
# step are uncapped, and blocked/duplicate calls are recorded too. Review measured the worst
# case at ~375 entries (~160 KB) for ONE turn. Enough survives to answer "which rows"; the
# overflow is counted, never silent.
_TOOLS_PER_ATTEMPT = 30

# The DRAFT this attempt was judged on. Wider than the critique because it is the thing the
# critique is ABOUT — a couple of sentences explains a verdict, but only the full text lets a
# reader decide whether the verdict was right. The number is the SAME as the host's
# ``trace["ego"]["draft"]`` cut (``cogno_host/trace.py::_DRAFT_CHARS``, raised from 1200 to 4000
# in the twin PR) on purpose: the two are a PAIR — "what the judge read on attempt N" against
# "what the turn kept" — and a pair cut at two different lengths differs by the CUT, not by the
# turn. The host re-cuts what arrives here at its own constant, so a soma running ahead of the
# host is bounded by the host and never the other way round.
_DRAFT_CHARS = 4000

# ── the correction loop ran out: a fact about US, not about the CONTACT ──────────────────
#
# This name exists because ``needs_clarification`` was carrying two facts at once, and only
# one of them was ever true.
#
#   fact 1 — the name's promise, and what every consumer reads it as: this turn ends by
#            ASKING THE CONTACT something. N of those in a row is a conversation going
#            nowhere, which is exactly what a host-side cap is for.
#   fact 2 — what the branch below actually knows: the EGO⇄SUPEREGO correction budget ran
#            out and NOTHING was committed. Sometimes that also asks the contact something
#            ("that slot was just taken — want another?"); very often it is a complete,
#            correct answer the judge simply would not sign.
#
# Measured on the demo box 2026-09-03 04:32Z, over the 406 persisted turns that carry a
# ``guards`` block: 92 turns exhausted the loop, and NOT ONE of them carried NER intent
# ``CLARIFICATION``. So 92 of 92 ``needs_clarification`` signals were fact 2 wearing fact 1's
# name, and the host cap that counts them was counting only the thing it was never built to
# catch. The visible cost, from the same rows: 21 turns whose voice had already RUN and was
# thrown away for the tenant's "não consegui concluir isso agora". The clearest of them needs
# no context at all — trace 692: the owner asks "quais foram as duas reuniões que o Tony
# montou com a Mercearia Lua Cheia?" and is answered "pode reformular?", while trace 685 (the
# SAME question, one company over, three minutes earlier) got the honest answer. Nothing about
# that question is ambiguous; the counter ate the reply.
#
# So fact 2 gets its own name and stops borrowing. ``needs_clarification`` keeps its meaning,
# its consumers (the host's clarification cap and ``cogno_host.proactive._DELIVERABLE``) and
# — this is the half that makes it a SEPARATION rather than a removal — a producer of its
# own: see ``_clarification_asked_by_the_contact`` just below.
#
# The signal is still TERMINAL and still the host's to act on: the turn falls through to
# ``voice()`` exactly as before, and what the contact gets is a decision the host makes with
# the rest of the trace in hand (the anti-fabrication nets, whether a voice exists at all).
STOP_JUDGE_EXHAUSTED = "judge_exhausted"

# ── the other half: a clarification the CONTACT asked for ────────────────────────────────
#
# Renaming fact 2 only SEPARATES if fact 1 gets a producer. Otherwise the host's cap counts
# nothing, and "we separated what it counts" is just "we took the ceiling away" with better
# wording — from the contact it was built to protect.
#
# A real clarification is defined by WHO ASKED for it: the contact sent an ACTION request with
# a referent this system cannot resolve ("cancela aquela consulta que eu marquei", with no
# appointment on file), the executor could not act on it, and the VOICE came back with a
# question. Two of those in a row is a conversation that cannot move — that is the cap's job.
# It is NOT the judge refusing an honest draft three times over a request that was never
# ambiguous: that one is born of OUR loop, and `_clarification_asked_by_the_contact` is only
# consulted on a turn that is otherwise `completed`, so an exhausted turn can never acquire
# this name however its voice happens to be worded.
#
# Measured 2026-09-03 04:32Z, replayed over the 406 persisted turns of the demo box that carry
# a `guards` block (the replay reproduces this rule plus the host's per-session counter, and
# agrees 11/11 with the `exhaustion_outcome`/`exhaustion_reason` the box itself stamped):
#
#            stop_reason=needs_clarification      cap fired      exhausted turns capped
#   before                              92               25                          25
#   after                               24                3                           0
#
# The cap does not go quiet — it starts firing on the thing it was built for. All 3 are the
# SECOND consecutive "monta uma agenda de duas reuniões com … na próxima semana" answered with
# "preciso que você me diga o dia e o horário". Before this it could not see one at all: the
# judge APPROVES that honest question, so the turn ended `completed` and was never counted.
#
# Deliberately strict, because the cap's failure mode is expensive in both directions — it
# either deletes a written answer or takes a human away. Three exclusions, and two of them
# were paid for:
#
#   * a reply whose last sentence ends in anything but "?" is not counted;
#   * a Gate-B/C proposal ("Agendar amanhã 10h. Posso seguir?") asks BY DESIGN and is waiting
#     on a "yes" — the opposite of stuck. Counting it would hand off every 2nd confirmation;
#   * an executor that was offered NO TOOL could not have acted whatever the referent, so
#     nothing got stuck. This is the consultative persona (the CLOSER: a seller, an SDR) whose
#     whole job is asking, and it is the SAME carve-out the host's cap already makes by
#     `JUDGE_CONVERSATIONAL` — made here so the signal is never emitted rather than emitted
#     and then carved out again downstream. Caught by `test_arc_state.py`, not by review: the
#     first cut labelled every CLOSER question a clarification, and `service._apply_arc` folds
#     nothing on a non-`completed` terminal — so the lead's answers stopped being recorded and
#     the persona would re-ask them, which is the exact loop that arc state exists to stop.
#     Costs nothing on the measured rows: all 24 already had a tool surface.
_SENTENCE_ENDINGS = "?!."


def _ends_as_a_question(text: str) -> bool:
    """Does the reply CLOSE by asking? The last sentence-ending mark is the one that decides,
    so a trailing emoji or whitespace is ignored and "Prefere 10h ou 11h? 😊" still counts,
    while "Que tal? Vou deixar reservado." does not."""
    for ch in reversed((text or "").strip()):
        if ch in _SENTENCE_ENDINGS:
            return ch == "?"
    return False


def _clarification_asked_by_the_contact(ctx: PipelineContext) -> bool:
    """The contact's own request is what could not be resolved — see the block above."""
    intent = ctx.intent
    if intent is None or intent.intent_class != "ACTION_REQUEST":
        return False                       # only an ACTION can be blocked on a missing referent
    if wrote_for_the_contact(ctx):
        return False                       # it DID act; nothing is pending on the contact
    ego = ctx.ego_result
    if ego is None or not ego.tools_offered:
        return False                       # nothing was ever actionable → nothing got stuck
    if ego.pending_confirmation:
        return False                       # a proposal awaiting "yes" is not a stuck turn
    voiced = ctx.superego_result.response if ctx.superego_result else ""
    return _ends_as_a_question(voiced)


# ── the exception to the one-attempt budget: "you did not act" is not fixable by re-voicing ──
#
# The host cut ``max_self_corrections`` to 1 on every plan and the cost half of that cut holds
# (measured over the box's fixed 11-turn scenario, `host 9a3e104` n=1 → `host 13b4c1d` n=4:
# 368.481 tokens → 287.018 mean, −22%). What it also did, on 1 of those 4 runs, is lose a write
# the contact had asked for — and the shape of that loss is the whole reason this branch exists:
#
#   X06  "registra uma despesa de R$45"
#        the EGO called only `resolve_date` and asked for confirmation IN PROSE, touching no tool
#        the judge rejected it, and the critique was RIGHT: "only asked for confirmation
#        without recording"
#        budget 1 → no pass left in which to obey the critique
#        the voice shipped "não consegui registrar a despesa"; the expense was never recorded
#
# A rejection about the TEXT can be answered by the voice, which already runs with the critique
# in hand. A rejection that says *nothing was done* cannot: the only thing that answers it is
# DOING it, and doing happens in the EGO. That asymmetry — not the size of the budget — is what
# this exception is scoped to, and it is why the gate below is about tools and not about words.
#
# The matched pair is on the box, same day, same persona, same goal, same critique, differing
# only in how many EGO passes the budget allowed (both verified intact by the `xmin` era filter):
#
#   `turn_traces` id=1183 (host 9a3e104, budget ≥2)  attempt 1 = `resolve_date` only, rejected;
#                                                     attempt 2 called `add_outcome`, the
#                                                     confirmation gate HELD it → correct proposal
#   `turn_traces` id=1198 (host 13b4c1d, budget 1)    attempt 1 identical, rejected,
#                                                     `exhaustion_reason=judge_rejected_all`
#
# **Reach, measured before this was written, because a rule that fires everywhere is not a rule.**
# Over the 1094 persisted traces (44 era-unverifiable by `xmin`, 757 carrying a judge ledger):
# this gate fires on 149 of those 757 (19,7%), i.e. on 149 of the 347 attempt-1 rejections
# (42,9%). In tokens that is 24,3% of what the cut saved handed back — the saving survives at
# roughly three quarters, it does not evaporate. Historical yield on the same corpus: of the 145
# firing turns that did get a second pass back then, 5 reached a task-mutating tool on it that
# attempt 1 had not, and all 5 were proposals held by the confirmation gate. The live
# calibration says the same thing from the other side: the "asked in prose instead of calling
# the tool" shape is 1 run in 4. Frequent enough to be worth code, rare enough that ONE pass is
# the right size of net.
#
# WHAT IT DELIBERATELY DOES NOT DO, and each of these is a twin in
# `tests/unit/test_one_turn_to_act.py`:
#
#   * a turn that COMMITTED and was rejected gets NOTHING. Re-running after a write is the
#     dangerous branch the cut closed, and it stays closed: that turn hands off, as before;
#   * a rejected READ (no write on the table, or the EGO already reached for one) gets nothing —
#     it voices with the critique, which is what a text rejection needs;
#   * it never takes a turn past TWO EGO passes. So it is inert wherever the budget already
#     allows a retry, which is the composition rule with a per-persona budget: the exception
#     RAISES a budget of 1 to 2 and adds nothing to a budget of 2 or more.
_ACTION_RETRY_CEILING = 2


def _reached_for_a_write(ctx: PipelineContext) -> bool:
    """Did the EGO CALL a tool the host declares mutating, on any pass of this turn?

    Not "did it commit" — `ok` is deliberately absent. A write that was attempted and FAILED,
    or was held at the confirmation gate, is still an executor that reached for the right
    thing; the critique it drew is then about the attempt, not about its absence, and re-running
    would re-issue a call the trace already shows. This is also the clause that answers the
    escape hatches: a turn whose legitimate action WAS `transfer_persona` executed it, so it is
    excluded here rather than by any judgement about what was on the table (measured over the
    corpus: of the 40 turns whose first pass called `transfer_persona`, 0 reach this exception).

    ``turn_executions`` accumulates across passes and ``ego_result`` is the single-shot floor —
    the same two on-context sources, and the same failure discipline, as `committed_this_turn`.
    """
    for read in (lambda: getattr(ctx, "turn_executions", None) or [],
                 lambda: getattr(getattr(ctx, "ego_result", None), "tools_executed", None) or []):
        try:
            if any(getattr(t, "tool_mutating", None) is True for t in read()):
                return True
        except Exception:      # noqa: BLE001 — a source that breaks must not cost the turn
            continue
    return False


def _a_write_was_on_the_table(ctx: PipelineContext, dispatcher) -> bool:
    """Was a host-declared mutating tool actually OFFERED on the pass that was rejected?

    Read off ``EgoResult.tools_offered`` and not off ``dispatcher.tools_schema()``, because the
    offered list is what the EGO could see AFTER the read-only mask: on a propose turn (gate A)
    the writes were removed on purpose, the executor was RIGHT not to act, and re-running it
    would only produce the same proposal a second time.

    Fail-safe in the same direction as the confirmation gate: a dispatcher that declares no
    policy classifies nothing, so nobody said a write was available and no pass is granted.
    """
    policy = dispatcher if isinstance(dispatcher, ToolPolicyDispatcher) else None
    if policy is None:
        return False
    for name in (getattr(getattr(ctx, "ego_result", None), "tools_offered", None) or []):
        try:
            if policy.is_mutating(str(name)):
                return True
        except Exception:      # noqa: BLE001 — a policy that raises must not cost the turn
            continue
    return False


def _owes_an_action(ctx: PipelineContext, dispatcher) -> bool:
    """The judge rejected an ACTION the executor never reached for, and one was available.

    ``committed_this_turn`` and not ``wrote_for_the_contact``: the question here is *"is
    re-running this turn safe?"*, which is that predicate's own summary line. It is called
    rather than re-derived even though `_reached_for_a_write` already excludes every mutating
    call this turn's record shows, because it carries the one fact the record cannot: the host's
    cross-context declaration for an attempt whose context died mid-turn — and, second, a host
    whose ``side_effect`` and ``is_mutating`` disagree on a tool would otherwise slip past.
    """
    intent = ctx.intent
    if intent is None or intent.intent_class != "ACTION_REQUEST":
        return False
    if committed_this_turn(ctx):
        return False
    if _reached_for_a_write(ctx):
        return False
    return _a_write_was_on_the_table(ctx, dispatcher)


# ── the sibling: "there is no X" over a source nobody read ─────────────────────────────────
#
# Same asymmetry as the block above, on the READ side. Measured on a rehearsal tenant (the
# shape, never its data):
#
#   an INFORMATION_REQUEST to a bookkeeping persona, the document-reading tool on the table
#   the EGO called only the ledger summary, which came back empty
#   the draft asserted ABSENCE: "there are no rent entries for that property"
#   the judge REJECTED it, rightly, and its critique proposed repeating the negative
#   budget 1 → no pass left; the voice shipped the same "there are no records", and it was
#   FALSE: the documents held the four values
#
# The voice cannot read. Re-voicing rewrites the words over the same empty evidence, so the
# only thing that answers this rejection is a pass that CALLS the tool, and calling happens in
# the EGO. That is the precedent `_owes_an_action` set: a debt the judge cannot settle and the
# executor can.
#
# THREE conditions, in conjunction, all deterministic, and each one is a control in
# `tests/unit/test_one_turn_to_read.py`:
#
#   1. an INFORMATION_REQUEST that the judge rejected (the call site is the rejected branch);
#   2. a host-DECLARED source read (`mk.SOURCE_READS`) was OFFERED and NO pass of the turn
#      called ANY of them: `cogno_anima.types.source_reads_not_called`, over the anima's shared
#      execution walk (the consult included), never re-derived here and never guessed from a
#      tool name;
#   3. the draft asserts ABSENCE, by one closed list (`_ABSENCE`).
#
# Plus the guard the sibling already carries: a turn that COMMITTED gets nothing, because
# re-running after a write commits a second time, whatever the intent class said.
#
# **Reach, measured before this was written.** Over 244 production turns (01/09→29/09, a judge
# block and a table): the wide shape (any of four read tools on the table, not called) is 20;
# with the negative it is 4, and none of the 4 is this defect (two were an empty ledger before
# any document existed, with no document read on the table; two were pay estimates with another
# knowledge read on the table). With the declared set of ONE tool the host starts with, the
# production reach is 0, and the rehearsal tenant's is 4 of 4.
#
# The count is of the list as it was then. "I have no access to it" joined it later, and its reach
# is not measured.
#
# What the extra pass carries: the critique PLUS one closed sentence of this module that NAMES
# the tool (`_READ_OWED_NOTE`). Without it the executor receives only the critique, and the
# measured critique told it to repeat the negative.
#
# WHAT IT DELIBERATELY DOES NOT DO:
#
#   * a read that was MADE and found nothing is a true negative and passes as today (the
#     anima's predicate is all-or-nothing on the called side, `ok` absent);
#   * an ACTION_REQUEST never reaches here: `_owes_an_action` is asked first and keeps its
#     precedence, and the intent classes are disjoint anyway;
#   * no declaration, no pass: a host reverts the feature by not stamping `mk.SOURCE_READS`;
#   * it never takes a turn past `_ACTION_RETRY_CEILING` EGO passes, the same ceiling as the
#     sibling, so the two can never add up to a third pass;
#   * the sentence rides ONLY on the granted extra pass. A budget of 2 or more already retries,
#     and its retry keeps the critique alone, byte for byte as before.

# ONE definition, with its own twin (`test_the_absence_list_*`). Plural and gender inflections
# of the listed words match (the left edge is a word boundary, the right edge is not, where the
# word inflects), because "não existem registros" is the same claim as "não existe registro".
#
# "I do not have access to that" is the same claim, made about the speaker: with the source on the
# table and unread, nobody looked. It is read for the SPEAKER only ("you don't have access yet" is
# an answer), and only over what a source holds: access, information, data, a record. The noun is a
# whole word ("accesorios" is not "acceso"). This claim is read in Portuguese, Spanish and English,
# with or without accents. The other forms of the list are Portuguese and English, as written.
#
# What may stand between the verb and that noun is closed as well (`_SLOT_*`), because any other
# word there makes another sentence: a means ("não tenho como enviar dados"), a certainty
# ("não tenho dúvida dos dados"), a duty ("I don't have to access it"). English takes ONE free word,
# the one that says which data it is ("attendance records"). A bare "dado" is a participle ("não
# tenho dado conta"), so the singular is read only with an article or the like before it.
#
# The list reads the claim and not its object: "I have no access to the internet, but the document
# says 30 days" is read, as "there is no internet" always was. Over a document nobody opened this
# turn that is a read owed too, and over one that was opened condition 2 has already said no.
_SLOT_PT = (r"(?:(?:d?[ao]s?|de|d?ess[ae]s?|d?est[ae]s?|d?aquel[ae]s?|uma?|seus?|suas?|qualquer"
            r"|quaisquer|outr[ao]s?|tod[ao]s?|muit[ao]s?|mais|maiores|suficientes?|ainda|aqui)\s+)")
_SLOT_ES = (r"(?:(?:el|l[ao]s?|una?|del?|es[ae]|es[ao]s|est[ae]|est[ao]s|aquel(?:l[ao]s?)?|sus?"
            r"|cualquier|ning[úu]n|ninguna|otr[ao]s?|tod[ao]s?|much[ao]s?|m[áa]s|mayor(?:es)?"
            r"|suficientes?|a[úu]n|todav[íi]a|aqu[íi])\s+)")
_SLOT_EN = (r"(?:(?:an?|any|all|the|th(?:is|at|ese|ose)|my|our|your|his|her|its|their|enough|much"
            r"|more)\s+)?(?:(?!to\b)\w+\s+)?")
_ABSENCE = re.compile(
    r"\bnão\s+(?:há\b|existe|encontrei\b|consta|temos\b|está\s+disponível\b"
    r"|estão\s+disponíveis\b)"
    r"|\bnenhum"
    r"|\bsem\s+(?:registro|dado|informaç)"
    r"|\bn[ãa]o\s+(?:tenho|possuo|possu[íi]mos|disponho|dispomos)\s+" + _SLOT_PT + r"{0,3}"
    r"(?:acessos?|informa[çc](?:[ãa]o|[õo]es)|dados|registros?"
    r"|(?:d?(?:o|esse|este|aquele)|de|um|seu|outro|qualquer)\s+dado)\b"
    r"|\bno\s+(?:tengo|tenemos|poseo|poseemos|dispongo|disponemos)\s+" + _SLOT_ES + r"{0,3}"
    r"(?:accesos?|informaci(?:[óo]n|ones)|datos?|registros?)\b"
    r"|\b(?:i|we)\s+(?:\w+\s+)?(?:do\s+not|don['’]?t)\s+have\s+" + _SLOT_EN +
    r"(?:access|information|data|records?)\b"
    r"|\b(?:i|we)\s+(?:\w+\s+)?have\s+no\s+(?:access|information)\b"
    r"|\bthere\s+(?:is|are)\s+no\b"
    r"|\bno\s+(?:records?|entry|entries|data)\b"
    r"|\bnot\s+(?:found|available)\b",
    re.IGNORECASE,
)

_READ_OWED_NOTE = ("Before stating that it does not exist, call {tools} — {verb} offered this "
                   "turn and not called.")

# WHICH exception granted the extra pass, written on the ledger entry of the REJECTED attempt
# whose rejection bought it (`judge_attempts[i]["extra_pass"]`). Closed alphabet, exported, so
# a host persisting the ledger closes it from these constants instead of spelling them again.
# ABSENT means no extra pass was granted on that rejection: the budget allowed a retry, or the
# loop ended there. Before this key the grant was a DEBUG log line, which a deployment may drop,
# so "the exception fired" could not be counted from anything persisted.
EXTRA_PASS_ACTION = "action_owed"
EXTRA_PASS_READ = "read_owed"
EXTRA_PASS_HELD_MESSAGE = "held_message_rejected"
EXTRA_PASS_CONVERSATIONAL = "conversational_rejected"
EXTRA_PASSES = frozenset({EXTRA_PASS_ACTION, EXTRA_PASS_READ, EXTRA_PASS_HELD_MESSAGE,
                          EXTRA_PASS_CONVERSATIONAL})


def _asserts_absence(text: Optional[str]) -> bool:
    """Does the draft claim that something is NOT there? The closed list above, nothing else."""
    return bool(text) and _ABSENCE.search(text or "") is not None


def _owes_a_read(ctx: PipelineContext) -> "list[str]":
    """The source reads this rejected INFORMATION_REQUEST owes, or ``[]``. See the block above.

    Returns the NAMES (sorted by the anima), because the sentence that goes to the executor has
    to say which tool it did not call. Any unreadable piece answers ``[]``: an extra pass is a
    grant, and nothing here may cost the turn.
    """
    intent = ctx.intent
    if intent is None or intent.intent_class != "INFORMATION_REQUEST":
        return []
    if committed_this_turn(ctx):   # the sibling's guard: re-running after a write commits twice
        return []
    owed = source_reads_not_called(ctx)
    if not owed:
        return []
    ego = ctx.ego_result
    if not _asserts_absence(ego.draft if ego is not None else ""):
        return []
    return owed


# ── the third sibling: a held MESSAGE the judge rejected is recomposed once ───────────────
#
# Measured live on a downstream host (the shape; the data stays there): the contact asked for a
# held message to be recomposed, the EGO composed a NEW one and the confirmation gate held it,
# the judge read the held text (the anima's held-message rule, criterion (a)) and REJECTED it
# with the right critique — "it must mention today's class" — and with a budget of 1 there was
# no pass left in which to obey it. Nothing was proposed and the contact read the host's neutral
# "the review did not approve the send". The critique said what to write and nobody used it.
#
# The voice cannot answer this one either: the held text is a tool ARGUMENT the EGO wrote, and
# the voice never writes it. So, like its two siblings, the rejection buys ONE more EGO pass with
# the critique in `mk.EGO_CORRECTION`, under the SAME ceiling (`_ACTION_RETRY_CEILING`).
#
# The detection is the judgement that already happens: a rejected attempt is a held-message
# proposal exactly when the loop judged it as one — `pending_confirmation` non-empty AND
# `held_delivered_texts` non-empty (any other proposal turn skips the judge, so it has no
# rejection to answer). Plus the siblings' guard: a turn that COMMITTED gets nothing, because
# re-running after a write writes twice.
#
# Asked FIRST of the three. On a held-message turn the trace shows the judge read a held text,
# so the critique is about that text; `_owes_an_action` reads "the executor never reached for a
# write", which a held mutating call contradicts, and the read sibling's sentence about a tool
# not called must not ride on a critique about a message. Precedence only decides the LABEL: all
# three grant the same single pass.
#
# WHAT IT DOES NOT DO:
#
#   * it never executes anything unconfirmed: the pass is an ordinary EGO pass on the SAME turn,
#     with the same `ego_confirmed` (none for the held tool — that is why it was held), so gates
#     B and C hold the recomposed message exactly as they held the first one;
#   * a second rejection ends the loop as today (the ceiling), with no third pass;
#   * on a budget of 2 or more it is inert: the ordinary retry already recomposes.


def _owes_a_held_rewrite(ctx: PipelineContext) -> bool:
    """The rejected attempt was a held-message proposal, and nothing was committed."""
    ego = ctx.ego_result
    if ego is None or not ego.pending_confirmation:
        return False
    if not held_delivered_texts(ctx):
        return False
    return not committed_this_turn(ctx)


def _read_owed_reason(critique: Optional[str], owed: "list[str]") -> str:
    """The critique, then the closed sentence naming the tool(s) the turn did not call."""
    tools = " or ".join(f"`{n}`" for n in owed)
    note = _READ_OWED_NOTE.format(tools=tools, verb="it was" if len(owed) == 1 else "they were")
    critique = (critique or "").strip()
    return f"{critique}\n\n{note}" if critique else note


# ── the fourth sibling: a CONVERSATIONAL turn the judge rejected is redrafted once ──────────
#
# The three siblings above answer a rejection the voice cannot: a missing tool call or a held
# tool ARGUMENT, which only the EGO writes. A conversational turn has no tool to call — a persona
# with none executes nothing by design (`mk.JUDGE_CONVERSATIONAL`), so the judge reads the
# EGO's draft as the whole answer. When it rejects that draft the missing thing is not a call but
# a better draft, and the EGO is what drafts. So, like its siblings, the rejection buys ONE more
# EGO pass with the critique fed back through the `# Correction requested` seam the executor
# already reads — no new bytes a model reads, and the rejected draft is NOT handed to the voice.
#
# Asked LAST of the four: the three above are scoped to turns that reached for a tool (or held
# one), and their precedence over this one only decides the LABEL — all four grant the same single
# pass under the same `_ACTION_RETRY_CEILING`, so a turn still gets one extra pass, never two.
#
# OFF unless the host sets `TurnConfig.conversational_retry` (the table gates the row on it). With
# it off the row never fires and the loop is byte-for-byte the one that held only the three.
#
# WHAT IT DOES NOT DO:
#   * it never raises the plan's correction budget: a budget of two or more already redrafts, and
#     its retry carries the critique alone, exactly as before;
#   * a turn that COMMITTED gets nothing, the siblings' guard: re-running after a write writes
#     twice;
#   * it never puts the judge to work classifying the failure, and the rejected draft stays out
#     of the voice (the prior rule that a rejected draft is not the executor's data still holds).


def _owes_a_rewrite(ctx: PipelineContext) -> bool:
    """A conversational-branch turn the judge rejected, with nothing committed. See the block above.

    The branch is the host's own ``mk.JUDGE_CONVERSATIONAL`` signal — the same seam the anima's
    judge reads to pick its conversational criteria — so the branch is never guessed from the turn.
    The judge rejection is the call site (the rejected branch of the loop), exactly as `_owes_a_read`
    relies on it. Guarded by `committed_this_turn` like its three siblings.
    """
    if not ctx.metadata.get(mk.JUDGE_CONVERSATIONAL):
        return False
    return not committed_this_turn(ctx)


# The "redo" questions as ONE ordered table, evaluated at a single point in `_run_ego_loop` under
# the one shared ceiling. A row is `(extra_pass label, predicate)`; the predicate takes the turn,
# its config and the dispatcher and answers truthy to CLAIM the pass (the read row answers with the
# tool NAMES it owes, which is also its truthiness). First match wins, so the order IS precedence —
# argued at each predicate's block. The fourth row is gated on `TurnConfig.conversational_retry`,
# so with that False the table is byte-for-byte the former if/elif/else over the first three.
_REFUSAL_PASSES = (
    (EXTRA_PASS_HELD_MESSAGE, lambda ctx, cfg, dispatcher: _owes_a_held_rewrite(ctx)),
    (EXTRA_PASS_ACTION, lambda ctx, cfg, dispatcher: _owes_an_action(ctx, dispatcher)),
    (EXTRA_PASS_READ, lambda ctx, cfg, dispatcher: _owes_a_read(ctx)),
    (EXTRA_PASS_CONVERSATIONAL,
     lambda ctx, cfg, dispatcher: cfg.conversational_retry and _owes_a_rewrite(ctx)),
)


# ── a held MESSAGE the judge already approved is not judged again once it is sent ───────────
#
# Measured on a downstream host (the shape; the data stays there): a staff reader said «sim» to a
# proposed `notify_user`, the confirmed replay DELIVERED it (`ok=True`, `side_effect=True`), and
# the judge then REJECTED the execution because the message carried a date, a class and a subject
# "with no schedule read THIS turn" — the read had been made on the PROPOSAL turn. Budget 1, so
# the turn ended in `human_handoff` before the voice, and the contact read the host's
# deterministic «já foi realizado» instead of the voice, with a human requested over a message
# that had gone out correctly.
#
# The judge was contradicting ITSELF, without new evidence: since M9 a proposal turn whose held
# call sends text to a person is judged (`held_delivered_texts`, the loop below), the host
# proposes such a message ONLY when that judge read it and approved it, and on the «sim» the
# host lets out only the byte-exact call that was proposed, once. The post-send judge was
# re-reading bytes it had already approved, against a turn that had no reason to read again —
# and its rejection un-sends nothing: it only trades the voice for a handoff.
#
# So attempt 1 of a confirmed turn SKIPS the judge when, and only when, all four hold:
#
#   (a) what the attempt executed is EXACTLY the multiset of `mk.EGO_CONFIRMED_CALLS` (tool +
#       canonical arguments) — a blocked re-issue of one of them (`duplicate`) executed nothing;
#   (b) every one of those tools is DECLARED this turn as sending text to a person
#       (`mk.HELD_DELIVERED_TEXT`, the declaration M9 already reads — never a tool name here);
#   (c) every one came back `ok` AND `side_effect`;
#   (d) every confirmed row carries the host's STAMP of that approval — the digest of the text
#       the judge approved on the proposal turn (:data:`PREJUDGED_TEXT_SHA`) — and it matches the
#       bytes that were SENT. No stamp, no skip: a host that does not stamp keeps today's judge.
#
# Anything else is judged exactly as today, and the ledger row is byte for byte what it was. The
# skip itself is RECORDED, never silent: a row `{"attempt": 1, "approved": True, "skipped":
# "prejudged_replay", …}` from the closed :data:`JUDGE_SKIPS`, exported so a host persisting the
# ledger closes it from these constants (the `extra_pass` lesson: a key the host does not copy is
# a key nobody can count).
#
# Scope, stated: this is the MINIMUM. The general form — carrying the PROPOSAL turn's reads to the
# post-send judge as evidence, for any confirmed write — is a separate, larger change (it puts a
# rule in the judge's prompt and tool results in the session state), and is not this one.

#: The field of an ``mk.EGO_CONFIRMED_CALLS`` row that carries the host's stamp: the
#: :func:`prejudged_digest` of the text the judge approved on the proposal turn. Written by the
#: host where it checks that approval (its held-message gate), carried in the hold, handed back
#: in the confirmed calls. The anima's replay reads ``tool`` and ``arguments`` only, so the field
#: rides through it untouched.
PREJUDGED_TEXT_SHA = "prejudged_text_sha"

JUDGE_SKIP_PREJUDGED_REPLAY = "prejudged_replay"
#: Why a ledger row records an attempt the judge did NOT read (``judge_attempts[i]["skipped"]``).
#: ABSENT means the judge read that attempt.
JUDGE_SKIPS = frozenset({JUDGE_SKIP_PREJUDGED_REPLAY})

# The blocked re-issues the anima records as executions that ran nothing (`EgoStage`): a model
# that calls the confirmed tool again after the replay is refused, not sent twice.
_DUPLICATE_ERRORS = frozenset({"duplicate", "duplicate_in_step"})


def prejudged_digest(text: object) -> "Optional[str]":
    """The ONE digest of a delivered text for :data:`PREJUDGED_TEXT_SHA`: sha256 of its UTF-8
    bytes, exactly as they are — no strip, no normalisation, because the question is whether the
    bytes SENT are the bytes approved. ``None`` for anything that is not a string."""
    if not isinstance(text, str):
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_call(tool: object, arguments: object) -> "Optional[tuple[str, str]]":
    """``(tool, canonical JSON of the arguments)`` — sorted keys, no ASCII escaping, the same
    identity the host's third-party gate uses for "the byte-exact call the user said yes to"."""
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return None
    try:
        return (str(tool or ""), json.dumps(arguments, sort_keys=True, ensure_ascii=False,
                                            default=repr))
    except Exception:      # noqa: BLE001 — unreadable arguments match nothing
        return None


def _prejudged_replay(ctx: PipelineContext) -> bool:
    """Is this attempt ONLY the replay of held messages the judge already approved? See above.

    Every unreadable piece answers ``False`` — the judge of today. A skip is the exception here,
    and nothing may be skipped on evidence that could not be read."""
    try:
        meta = ctx.metadata or {}
        if not meta.get(mk.EGO_CONFIRMED):
            return False
        rows = meta.get(mk.EGO_CONFIRMED_CALLS)
        declared = meta.get(mk.HELD_DELIVERED_TEXT)
        ego = ctx.ego_result
        if (not isinstance(rows, list) or not rows or not isinstance(declared, dict)
                or ego is None or ego.pending_confirmation
                or getattr(ctx, "consult_result", None) is not None):
            return False
        confirmed: "dict[tuple[str, str], list[str]]" = {}
        for row in rows:
            if not isinstance(row, dict):
                return False
            key = _canonical_call(row.get("tool"), row.get("arguments"))
            stamp = row.get(PREJUDGED_TEXT_SHA)
            arg = declared.get(key[0]) if key else None
            if key is None or not isinstance(arg, str) or not arg:         # (b)
                return False
            if not isinstance(stamp, str) or not stamp:                    # (d) no stamp
                return False
            confirmed.setdefault(key, []).append(stamp)
        executed = []
        for t in ego.tools_executed:
            key = _canonical_call(t.tool, t.arguments)
            if key is None:
                return False
            if t.ok is False and (t.error or "") in _DUPLICATE_ERRORS and key in confirmed:
                continue                                  # a refused re-issue ran nothing
            executed.append((key, t))
        # (a) counts every call: each confirmed call executed exactly ONCE and nothing else. A
        # multiset (sorted lists), never a set — a set would let a DOUBLE delivery through.
        if sorted(k for k, _ in executed) != sorted(
                k for k, stamps in confirmed.items() for _ in stamps):     # (a)
            return False
        for key, t in executed:
            if t.ok is not True or t.side_effect is not True:              # (c)
                return False
            sent = prejudged_digest((t.arguments or {}).get(declared[key[0]]))
            if sent is None or sent not in confirmed[key]:                 # (d) the bytes sent
                return False
        return True
    except Exception:      # noqa: BLE001 — a skip needs evidence; none readable → the judge
        return False


def _cut(text: str, limit: int) -> str:
    """Truncate WITH a marker. A cut JSON string without one renders as broken-but-plausible
    JSON presented as if complete — the reader cannot tell truncation from corruption."""
    return text if len(text) <= limit else text[:limit] + "…"


def _outcome(exec_) -> str:
    """What the call came back with. `result or error` alone drops the error TAXONOMY whenever
    both are set — anima's synthesized blocked/duplicate executions carry error="blocked_retry"
    /"duplicate" PLUS model-facing prose — so both travel when they say different things."""
    result = (exec_.result or "").strip()
    error = (exec_.error or "").strip()
    if error and error not in result:
        return f"{error}: {result}" if result else error
    return result


# ── per-call identity: the orchestrator is the only layer that SEQUENCES the stages ──
#
# `PipelineContext.stage_metrics` is composed as "the populated canonical slots, then
# `retry_metrics`", and each canonical slot holds the value that SURVIVED — so the list is not
# call order, and reading it as one attributes a retried turn backwards (the `ego` among the
# canonical slots is the LAST attempt; the one further down is the first). Nobody downstream
# can recover the order by inference, because the information is not there. Here it is.
#
# `prompt_sha` labels the CONFIGURATION a call ran under. The digest is NOT computed here: by
# the time a prompt reaches this layer it has been RENDERED, and the host substitutes the
# contact's name and e-mail into the system/scope/limits/voice slots before handing them over
# (`cogno_host.persona.render_slot` → `identity_context`). Digesting that would produce a
# different sha per CONTACT — one row per conversation in a content-addressed store, which is
# the opposite of the point — and any text stored behind it would carry a name and an e-mail
# into a table the identity purge does not know about.
#
# So the host digests its TEMPLATES (where `{identity_label}` is literal and stable) and hands
# the map down as `mk.PROMPT_SHAS`; this layer only says which slot each call used. The layer
# that AUTHORS a text owns its identity; this one sequences.
#
# First cut hashed the rendered text right here and claimed it was PII-free by construction.
# It was PII by construction — found by asking a peer to refute it before the store existed,
# which is the only reason it cost a revert instead of a migration.
_SEQ_KEY = "_call_seq"          # private to this module; popped on both exits of `run_turn`


def _sha_for(ctx, kind: str) -> str:
    """The host's digest for this prompt slot, or "" when the host supplied none — an empty
    sha says "unlabelled", never "no prompt". Total: a malformed map degrades to unlabelled
    rather than killing a turn."""
    shas = ctx.metadata.get(mk.PROMPT_SHAS)
    if not isinstance(shas, dict):
        return ""
    value = shas.get(kind)
    return value if isinstance(value, str) else ""


def _judge_sha(ctx) -> str:
    """The judge's slot, plus the flag that swaps its whole criteria set
    (`JUDGE_CONVERSATIONAL`: a persona with no tool executes nothing by design, so the
    execution criteria are unsatisfiable and the judge rejected 100% of turns). Same limits
    text under different criteria is a different configuration, so the flag rides in the
    label — appended, since the host cannot know it at template time."""
    base = _sha_for(ctx, "judge")
    if not base:
        return ""
    return f"{base}+conv" if ctx.metadata.get(mk.JUDGE_CONVERSATIONAL) else base


def _stamp(ctx, metrics, *, attempt: Optional[int] = None,
           prompt: Optional[str] = None) -> None:
    """Mark one executed stage with its place in the turn. Never raises: telemetry must not be
    the reason a turn dies, and an unstamped metric degrades to the old behaviour exactly.

    **The stamp FILLS; a keyword left out erases nothing.** Three fields are written here and
    they are not the same kind of thing:

    * ``seq`` — always. Only this layer knows the call order, so no stage has a value to lose.
    * ``attempt`` — only when the caller is on the correction loop's axis and PASSES its count
      (the EGO and the judge). "Passes" is literal: ``None`` — the keyword left out — writes
      nothing, and any value that was passed is written, an explicit ``0`` included. Whether a
      value was given is not a question about its truthiness. The EGO stamps its own, read from the metakey this loop writes,
      so inside the loop the two are the same number; where a host seeded that metakey with
      another one before the turn, the LOOP's count is what the row carries — it is the axis
      the judge ledger and every other row of the turn are on.
    * ``prompt_sha`` — only when the HOST labelled the slot this call ran (``mk.PROMPT_SHAS``:
      scope, ego, judge, voice). A stage that authors its own template has stamped the digest
      of it already, and there is no host label for a text the host did not write.

    Both of the last two used to be assigned unconditionally from keyword DEFAULTS (``0`` and
    ``""``), and the second one was a live defect: NOUMENO and NER are stamped with no label,
    so the default overwrote the digest each of them had just written. Measured downstream,
    ``stages[noumeno|ner].prompt_sha`` was empty on 141 of 141 traces over three days. The
    first had the same shape and no victim — no call reached it with a stage that had set its
    own — and is closed with the same rule rather than left for the next call site to find.
    """
    try:
        seq = int(ctx.metadata.get(_SEQ_KEY, 0)) + 1
        ctx.metadata[_SEQ_KEY] = seq
        if metrics is None:
            return
        metrics.seq = seq
        if attempt is not None:
            metrics.attempt = attempt
        if prompt:
            metrics.prompt_sha = prompt
    except Exception:  # noqa: BLE001 — see above
        logger.debug("stage_stamp_failed", exc_info=True)


def _record_ego_pass(ctx, attempt: int) -> None:
    """What ONE executor pass leaves on the turn: its place in the call order, and what it ran.

    The ONE place both are written, because the correction loop reaches it by two roads — the
    line after ``self._ego.process`` returned, and the ``except StopPipeline`` around that call
    (a host wraps the executor, and its wrapper may stop the turn after the inner stage has
    built its result). A second copy on the second road is how the two would drift apart.

    The executions join the turn HERE, before any exit of the loop. The gate-B ``break`` once
    skipped this record together with the judge, and an attempt that EXECUTED writes and only
    then held a destructive call left no trace at all — a hole in the ledger exactly where there
    had been a write. The stop from inside the executor was the same hole by another door.
    """
    _stamp(ctx, ctx.ego_result.metrics if ctx.ego_result else None, attempt=attempt,
           prompt=_sha_for(ctx, "ego"))
    if ctx.ego_result:
        ctx.turn_executions.extend(ctx.ego_result.tools_executed)


def _attempt_tools(ego_result, limit_fn: "Optional[ToolResultLimitFn]" = None) -> dict:
    """One attempt's executions: the POLICY bit, then the bounded display list.

    `committed` is deliberately computed FIRST, outside the try, over the FULL list: it is the
    only field this turn's routing depends on (see `wrote_for_the_contact`), so it must not inherit
    the display path's failure modes — not the per-attempt cap, not the truncation, not a
    `json.dumps` that raises. Reading `t.side_effect`/`t.ok` cannot raise; serializing the
    arguments can.

    The rest is wrapped whole because this runs inside the PRODUCTION correction loop and
    telemetry must never be the reason a turn dies. `default=str` closes only one of
    json.dumps's raise paths — a `__str__` that itself raises unwinds too. A degraded entry
    beats a dead turn."""
    execs = list(ego_result.tools_executed) if ego_result else []
    # Per-attempt, for the reader of the evidence. The TURN's answer comes from
    # `wrote_for_the_contact(ctx)` over `turn_executions` — one definition, in anima.
    committed = any(t.side_effect and t.ok for t in execs)
    # What the attempt was OFFERED, after every mask (tenant allow-list, the identity's RBAC
    # scope, gate A's read-only filter). It lives on `EgoResult`, which the correction loop
    # REPLACES on every retry, so only the surviving attempt's surface reached a reader — a
    # turn whose attempt 1 was offered `book_appointment` and whose attempt 2 ran masked read
    # as "that tool was never on the table". `tools` alone cannot answer it: an empty list is
    # "the model declined" and "the model was never given the option" at once, and those have
    # OPPOSITE fixes (a prompt problem vs a wiring problem).
    #
    # Computed OUTSIDE the try, like `committed`, and for a sharper reason than symmetry: the
    # degraded return below yields `tools: []`, which is byte-identical to "called nothing" —
    # the exact ambiguity this field exists to end. Dropping it precisely when the display
    # path failed would leave the reader the ambiguous half and none of the answer. Safe here:
    # anima types the field `list[str]`, so slicing cannot raise the way `json.dumps` of a
    # tool's arguments can.
    offered = list(getattr(ego_result, "tools_offered", None) or []) if ego_result else []
    # O corte é calculado AQUI, com o `offered`, e não dentro do try — porque os DOIS retornos o
    # devem. A primeira versão só o emitia no caminho saudável: a entrada degradada cortava em
    # silêncio, e um nome ausente lê-se como "nunca foi ofertado". O campo existe exatamente
    # para acabar com essa leitura, portanto reintroduzi-la no ramo degradado é pior do que não
    # ter campo — tem a forma de uma resposta. (`/code-review` pós-merge do #33.)
    offered_shown = offered[:_TOOLS_PER_ATTEMPT]
    offered_cut = len(offered) - len(offered_shown)
    try:
        entry: dict = {"committed": committed,
                       "tools_offered": offered_shown, "tools": [
            {"tool": t.tool,
             "args": _cut(json.dumps(t.arguments or {}, ensure_ascii=False, default=str),
                          _TOOL_ARGS_CHARS),
             "ok": bool(t.ok), "side_effect": bool(t.side_effect),
             # Per TOOL, because the ceiling is: the host's policy gives the schedule reads a
             # bigger one, and this is the same function it will apply when it re-cuts what
             # arrives — so the two halves of the pair land at the same number by construction
             # instead of by a test. Unset → `trace_cuts.TOOL_RESULT_CHARS`.
             "result": cut_with_mark(_outcome(t), resolve_limit(t.tool, limit_fn))}
            for t in execs[:_TOOLS_PER_ATTEMPT]
        ]}
        if len(execs) > _TOOLS_PER_ATTEMPT:
            entry["tools_dropped"] = len(execs) - _TOOLS_PER_ATTEMPT
        # Same cap and the same reason as the executions: this rides in metadata a host
        # persists per turn, and an unbounded list in a JSONB row is how tables rot.
        if offered_cut:
            entry["tools_offered_dropped"] = offered_cut
        return entry
    except Exception as exc:  # noqa: BLE001 — degraded telemetry, never a dead turn
        # The display list is what degrades. `committed` survives — a turn must never route
        # on a missing bit because a tool argument would not serialize.
        degraded: dict = {"committed": committed, "tools_offered": offered_shown,
                          "tools": [], "tools_error": type(exc).__name__}
        if offered_cut:
            degraded["tools_offered_dropped"] = offered_cut
        return degraded


def _attempt_draft(ego_result) -> dict:
    """The TEXT this attempt was judged on — the critique's missing half.

    The ledger has recorded the verdict and the critique PER ATTEMPT since #30, and what the
    judge READ was never recorded per attempt at all: ``ctx.ego_result`` is REPLACED on every
    retry, so the only draft that survives a turn is the LAST attempt's (the host persists it
    as ``trace["ego"]["draft"]``). Every join of "verdict" to "text judged" therefore paired
    attempt 1's critique with attempt 3's draft — silently, and with no field anywhere saying
    the pair was false.

    Measured on the demo box 2026-09-06, over the whole ``turn_traces`` table as it then stood
    (1043 rows — it is a live table): 1294 ledger entries, 837 rejections, and **583 of those rejections (69.7%) belong to an
    attempt whose draft is not persisted anywhere**. That artefact is not hypothetical either:
    reading the survivor as if it were the judged text is what produced the finding "the judge
    contradicts itself across attempts" — of 35 apparent contradictions, 25 (71%) were this
    join and not the judge. The finding shrank from ~12-17% to ~1% once the pairs were dropped.

    ``draft_len`` is the length of the ORIGINAL text, always, cut or not. A reader who cannot
    tell "the executor wrote three lines" from "we kept the first 4000 characters of what it
    wrote" has to assume the worst of every entry, which costs the same as having no field.
    The one thing it does NOT measure is the host's own redaction (``redact_credentials``
    replaces a live media token with a digest, which can shorten the text before it is cut):
    this length is of the draft the EGO produced, so on such a turn ``len(draft) < draft_len``
    can be a redaction rather than a cut.

    Both keys are emitted on EVERY attempt, including one with no draft at all. An ABSENT key
    means "a soma that predates this field" and an EMPTY string means "the executor produced
    no text" — the same distinction ``tools_offered`` is documented to keep, for the same
    reason: defaulting one to the other rebuilds the ambiguity the field exists to remove.

    Deliberately NOT inside :func:`_attempt_tools`: that one wraps its display list in a
    ``try`` because ``json.dumps`` of a tool's arguments genuinely raises, and a draft lost to
    a neighbour's serialization failure would put the ledger straight back where it started.
    Reading the property cannot raise (it is ``steps[-1].assistant_text`` on a pydantic model),
    exactly like the ``committed`` bit that is computed outside that same ``try``.
    """
    draft = str(getattr(ego_result, "draft", "") or "")
    return {"draft": draft[:_DRAFT_CHARS], "draft_len": len(draft)}


# The alphabet `SuperegoStage._judge_branch` answers in, taken from the module that produces it.
_JUDGE_BRANCHES = frozenset({JUDGE_EXECUTION, JUDGE_CONVERSATIONAL_BRANCH, JUDGE_READONLY})


def _attempt_branch(judge) -> dict:
    """Which CRITERIA this attempt's judge was given: the label the judge RETURNED, re-derived
    by nobody.

    ``SuperegoStage.evaluate`` picks the criteria block per call (``execution`` |
    ``conversational`` | ``readonly``, from ``_judge_branch``) and hands the label back on
    ``SuperegoResult.judge_branch``. This loop kept the result and dropped the label, so the only
    branch a host could persist was the classifier run AGAIN over the context as the turn ENDED.
    That is not the same fact. The clean-loop half of ``_is_readonly_turn`` reads the SURVIVING
    attempt, so the branch can walk back between attempts: an attempt 1 that was cut (execution)
    followed by a clean attempt 2 reads ``readonly`` at the end. And the write half only
    accumulates, so an attempt 1 that only READ, rejected, followed by an attempt 2 that WROTE
    reads ``execution`` at the end — although attempt 1 was judged as a clean read.

    The second shape is the one that matters for a decision about attempt 1 itself: "could the
    synchronous judge have been skipped on this clean read?" is asked BEFORE the first verdict,
    so it is answered by attempt 1's branch and by nothing else. Read from the verdict, per
    attempt, it needs no second copy of the precedence.

    Closed alphabet. The ledger rides in metadata a host persists, so a label from outside the
    three (a stand-in stage returning its own text) is dropped, never written. The key is ABSENT
    when the judge said nothing — a stand-in that does not classify, or the no-execution path of
    ``evaluate``, which returns before choosing — because an absent key ("not on record") and an
    ``execution`` label are different answers, and a default would merge them.
    """
    branch = getattr(judge, "judge_branch", "")
    return {"branch": branch} if isinstance(branch, str) and branch in _JUDGE_BRANCHES else {}


# ── HOW the judge's verdict was READ, per attempt ─────────────────────────────────────────
#
# `SuperegoStage.evaluate` reads its verdict strictly (cogno-anima 0.1.3: only a JSON boolean
# counts) and says how the read went on `SuperegoResult.verdict_read`, from the closed
# `cogno_anima.verdict.VALID_VERDICT_READS`. `boolean` means `approved` is what the judge SAID;
# every other value is the fail-CLOSED fallback — a rejection this loop cannot tell from one
# the judge gave unless the read travels with it. The loop kept the result and dropped the
# field, exactly as it once dropped `judge_branch`, so the rate of non-boolean verdicts per
# model could not be counted from anything a host persists.
#
# The KEYS are exported: a host that persists the ledger reads them from here and closes the
# values with anima's alphabet — neither is retyped downstream.
LEDGER_VERDICT_READ = "verdict_read"
LEDGER_FAST_VERDICT_READ = "fast_verdict_read"


def _verdict_read(judge) -> str:
    """The read a verdict reports, when it is one of the closed alphabet — ``""`` otherwise.

    ``""`` is what a stand-in judge that reports nothing gives (and what anima gives on the
    path that asked no verdict); a label from outside the alphabet is dropped, never written,
    for the reason ``_attempt_branch`` states: the ledger rides in metadata a host persists."""
    read = getattr(judge, "verdict_read", "")
    return read if isinstance(read, str) and read in VALID_VERDICT_READS else ""


def _attempt_read(judge, fast_read: str = "") -> dict:
    """The ledger fields for how this attempt's verdict was read.

    ``verdict_read`` is the read of the verdict that DECIDED the attempt. ``fast_verdict_read``
    is present only when a fast judge ran first AND the attempt escalated past it: then the
    deciding verdict is the strong judge's, and without this second key an unreadable reply of
    the FAST model would be counted nowhere — the escalation that repairs it also hides it.
    When the fast judge approved, its verdict is the deciding one and its read is
    ``verdict_read``.

    Both keys are ABSENT when there is nothing to say — a stand-in that reports no read, an
    attempt the judge did not read — because absent ("not on record") and ``boolean`` are
    different answers and a default would merge them."""
    out: dict = {}
    read = _verdict_read(judge)
    if read:
        out[LEDGER_VERDICT_READ] = read
    if fast_read:
        out[LEDGER_FAST_VERDICT_READ] = fast_read
    return out


# ── WHAT the judge's reply needed REPAIRED, per attempt ───────────────────────────────────
#
# `SuperegoStage.evaluate` (cogno-anima 0.1.9) says what it had to repair in the judge's reply
# before it could use it — a chain-of-thought block or a fence stripped, the object dug out of
# prose, a critique that was missing on a rejection — on `SuperegoResult.repairs`, a list of
# marks from the closed `cogno_anima.repairs.VALID_JUDGE_REPAIRS`. The list is per `evaluate`
# call and this loop keeps one result per attempt, so it is copied here for the same reason
# `verdict_read` is: the field would otherwise reach no reader. It never repeats the read —
# anima keeps the two apart, and so does the ledger.
#
# The KEYS are exported; the VALUES are closed with anima's own `closed_repairs`, by the judge's
# stage, so nothing but a mark of that alphabet is ever written to metadata a host persists.
LEDGER_REPAIRS = "repairs"
LEDGER_FAST_REPAIRS = "fast_repairs"
#: The ``StageMetrics.stage`` of a judge call — the key of its alphabet in anima's table.
_JUDGE_STAGE = "superego_judge"


def _judge_repairs(judge) -> "Optional[list[str]]":
    """The repair marks a verdict reports, closed — or ``None`` when it has nothing on record.

    ``None`` when the judge reported no READ (a stand-in that classifies nothing, or anima's
    path that asked no verdict) or carries no list at all (an anima before 0.1.9): absent is
    "not on record", and ``[]`` is a different answer — the judge was asked and its reply
    needed nothing. A mark from outside the judge's alphabet is dropped, never written."""
    if not _verdict_read(judge):
        return None
    marks = getattr(judge, "repairs", None)
    return closed_repairs(marks, _JUDGE_STAGE) if isinstance(marks, (list, tuple)) else None


def _attempt_repairs(judge, fast_repairs: "Optional[list[str]]" = None) -> dict:
    """The ledger fields for what this attempt's judge reply needed repaired.

    ``repairs`` is the list of the verdict that DECIDED the attempt. ``fast_repairs`` is present
    only when a fast judge ran first AND the attempt escalated past it — the same rule, for the
    same reason, as ``fast_verdict_read``: the strong judge's clean reply would otherwise be the
    only one on record. Both keys are ABSENT when there is nothing to say (see
    ``_judge_repairs``); a present ``[]`` means the reply was read as it came."""
    out: dict = {}
    marks = _judge_repairs(judge)
    if marks is not None:
        out[LEDGER_REPAIRS] = marks
    if fast_repairs is not None:
        out[LEDGER_FAST_REPAIRS] = fast_repairs
    return out


# ── WHAT the executor's prompt carried, per attempt ───────────────────────────────────────
#
# `EgoStage.process` (cogno-anima 0.1.5) records its own prompt on the `EgoResult`: which PARTS
# it carried and how long each was (`prompt_blocks`, slugs from the closed
# `cogno_anima.EGO_PROMPT_BLOCKS`), a digest of what the attempt started from (`prompt_sha`) and
# the path the catalogue took (`prompt_path`). The record is per `process` call — and this loop
# REPLACES `ctx.ego_result` on every retry, so only the surviving attempt's reached a reader.
# A retry's prompt is not the first attempt's (it gains `correction`, and `actions_done` when
# the rejected attempt wrote), which is exactly the difference a reader of a rejected turn asks
# about. Same shape as `tools_offered` and the draft before it: the fact is per attempt, so the
# ledger is where it has to be copied, before the next attempt runs.
#
# Never the prompt's TEXT: `EgoResult.prompt_text` is in memory only and nothing here reads it.
#
# **The hole this does not close.** A gate-B or gate-C hold with no delivered text leaves the
# loop BEFORE any ledger row is written (the `break` in `_run_ego_loop`): that turn has no row,
# so the only record of its executor prompt is the surviving `ctx.ego_result` itself.
#
# The KEYS are exported; the VALUES are closed by anima's two alphabets.
LEDGER_EGO_PROMPT_BLOCKS = "ego_prompt_blocks"
LEDGER_EGO_PROMPT_BLOCKS_DROPPED = "ego_prompt_blocks_dropped"
LEDGER_EGO_PROMPT_SHA = "ego_prompt_sha"
LEDGER_EGO_PROMPT_PATH = "ego_prompt_path"

# Rows per attempt. The executor's prompt has eight parts and renders each at most once; twice
# that is room for a future part and still a bound on what rides in persisted metadata.
_PROMPT_BLOCKS_PER_ATTEMPT = 16
_PROMPT_SHA_RE = re.compile(r"[0-9a-f]{8,64}")


def _attempt_prompt(ego_result) -> dict:
    """The ledger fields for what this attempt's executor prompt carried.

    Every key is ABSENT when there is nothing on record, and never defaulted: an `EgoResult`
    without the fields (a cogno-anima that predates them), a stand-in executor that builds its
    own result, or anima's own "not on record" (an empty inventory, a `None` digest, a blank
    path). ``[]`` would read as "a prompt with no parts", which no built prompt is.

    A row is written only when its slug is in ``EGO_PROMPT_BLOCKS`` and its length is a
    non-negative integer; anything else is dropped and COUNTED
    (``ego_prompt_blocks_dropped``), because a reader adding the lengths up has to know the
    list is short. The ledger rides in metadata a host persists, so nothing from outside the
    closed alphabets is ever copied into it.

    Never raises: telemetry must not be the reason a turn dies in the correction loop."""
    out: dict = {}
    try:
        raw = getattr(ego_result, "prompt_blocks", None)
        if isinstance(raw, (list, tuple)) and raw:
            rows = [{"block": row["block"], "chars": row["chars"]} for row in raw
                    if isinstance(row, dict) and row.get("block") in EGO_PROMPT_BLOCKS
                    and type(row.get("chars")) is int and row["chars"] >= 0]
            kept = rows[:_PROMPT_BLOCKS_PER_ATTEMPT]
            out[LEDGER_EGO_PROMPT_BLOCKS] = kept
            if len(raw) - len(kept):
                out[LEDGER_EGO_PROMPT_BLOCKS_DROPPED] = len(raw) - len(kept)
        sha = getattr(ego_result, "prompt_sha", None)
        if isinstance(sha, str) and _PROMPT_SHA_RE.fullmatch(sha):
            out[LEDGER_EGO_PROMPT_SHA] = sha
        path = getattr(ego_result, "prompt_path", None)
        if isinstance(path, str) and path in VALID_EGO_PROMPT_PATHS:
            out[LEDGER_EGO_PROMPT_PATH] = path
    except Exception:  # noqa: BLE001 — degraded telemetry, never a dead turn
        logger.debug("attempt_prompt_failed", exc_info=True)
    return out


logger = logging.getLogger(__name__)


def _seat_noumeno(result: NoumenoResult, ctx: PipelineContext) -> NoumenoResult:
    """A caller-supplied NOUMENO result, seated on THIS turn.

    Copied, never aliased: a config is built once and reused, so seating the caller's object
    would let one turn's stamped ``seq`` and one turn's text leak into the next.

    Three fields are taken from the context rather than from the result, because they are
    facts about the turn and not decisions the caller gets to make: ``original`` IS
    ``ctx.user_input`` (that is what the real stage sets it to), ``rewritten`` falls back to
    it the way the stage falls back when the rewriter returns nothing, and ``language``
    honours ``ctx.force_language``. A stand-in that hardcoded them could claim the turn
    carried text nobody put in it — and everything downstream, including the stored
    transcript, would believe it. A non-empty value the caller DID set is kept: the fallback
    fills a gap, it does not overrule.
    """
    seated = result.model_copy(deep=True)
    seated.original = ctx.user_input
    seated.rewritten = seated.rewritten or ctx.user_input
    seated.language = seated.language or (ctx.force_language or "")
    return seated


def _seat_intent(result: IntentResult, ctx: PipelineContext) -> IntentResult:
    """A caller-supplied NER result, seated on THIS turn — copied for the same reason.

    ``langue`` is inherited from the NOUMENO exactly as the real stage inherits it, so the two
    stand-ins cannot disagree about the language of a turn they both describe.
    """
    seated = result.model_copy(deep=True)
    seated.langue = seated.langue or (ctx.noumeno.language if ctx.noumeno else "")
    return seated


def _clear_the_guards_record(ctx: PipelineContext) -> None:
    """Remove the five per-turn facts the scope guard and its selector leave on
    ``ctx.metadata``.

    How the guard's verdict was read (``mk.SCOPE_VERDICT_READ``), what its reply needed
    repaired (``mk.SCOPE_REPAIRS``, cogno-anima 0.1.9), the digest of the prompt it sent
    (``mk.SCOPE_PROMPT_SHA``) and that prompt's inventory (``mk.SCOPE_PROMPT_BLOCKS``) are
    PER-TURN. The guard keeps them honest itself — it removes the first two on the paths where
    it asks no verdict, and writes the other two again (``[]`` for the inventory when it
    bypasses) — but only when it is CALLED. So ABSENT has to mean "the guard was not called
    this turn", and a value a carrier left on the metadata would describe a prompt that was
    never rendered and a verdict nobody asked for.

    The fifth is the selector's record (``mk.SCOPE_OPTIONS_SELECTION``): what anima's
    ``select_scope_options`` picked on a turn the guard BLOCKED, which the host reads to render
    its closed question. It is written only when the selector runs, so a carried one would
    offer this turn's contact the options of another question.

    ``run_turn`` calls this TWICE, and each call covers an exit the other cannot:

    * at the TOP, before any hook fires. A hook that raises ``StopPipeline`` before the gates
      (``before_turn``, ``after_noumeno``, ``after_ner``, ``after_id``) ends the turn before
      the guard, and before the second call;
    * again BEFORE THE GATES, where the clearing always was. Two exits there never call the
      guard (the PII gate, a turn with no scope prompt), and a host that restores a session's
      metadata from inside one of those hooks puts the keys back AFTER the first call.

    Both calls are BEFORE the guard and the selector, never after: a turn that runs either
    leaves with what it wrote. Never raises: five ``dict.pop`` with a default.
    """
    ctx.metadata.pop(mk.SCOPE_VERDICT_READ, None)
    ctx.metadata.pop(mk.SCOPE_REPAIRS, None)
    ctx.metadata.pop(mk.SCOPE_PROMPT_SHA, None)
    ctx.metadata.pop(mk.SCOPE_PROMPT_BLOCKS, None)
    ctx.metadata.pop(mk.SCOPE_OPTIONS_SELECTION, None)


def _zero_metrics(stage: str = "superego_voice") -> StageMetrics:
    """A no-cost metrics row for a synthesized (non-LLM) terminal response."""
    return StageMetrics(stage=stage, elapsed_ms=0.0, tokens_in=0, tokens_out=0, model="none")


class Pipeline:
    """NOUMENO → NER → ID → [guard] → EGO ⇄ SUPEREGO(judge) → SUPEREGO(voice)."""

    def __init__(
        self,
        *,
        embedder: Embedder,
        prompts_dir: Optional[Path] = None,
        slangs=None,
        noumeno: Optional[BaseStage] = None,
        ner: Optional[BaseStage] = None,
        id_stage: Optional[IDStageProtocol] = None,
        ego: Optional[EgoStageProtocol] = None,
        superego: Optional[SuperegoStageProtocol] = None,
    ) -> None:
        # Stages default to the cogno-anima implementations; a host (or a test) may
        # inject its own — e.g. a cheaper NER, or a fake stage with no LLM. The params are
        # typed STRUCTURALLY (`cogno_soma.stages`), and the attributes below carry the same
        # protocols, so the type checker holds the anima defaults to the contract too.
        self._embedder = embedder
        self._noumeno: BaseStage = noumeno or Noumeno(
            embedder=embedder, prompts_dir=prompts_dir, slangs=slangs or {})
        self._ner: BaseStage = ner or IntentAnalyzer(prompts_dir=prompts_dir)
        self._id: IDStageProtocol = id_stage or IDStage()
        self._ego: EgoStageProtocol = ego or EgoStage()
        self._superego: SuperegoStageProtocol = superego or SuperegoStage()

    async def run_turn(
        self,
        ctx: PipelineContext,
        cfg: TurnConfig,
        *,
        dispatcher: ToolDispatcher,
    ) -> PipelineContext:
        """Run one full turn. Returns the same (mutated) ``ctx``.

        A host hook may raise :class:`StopPipeline` at any fire point to halt early;
        the partial ``ctx`` is returned with ``stop_reason`` set (and a terminal
        ``superego_result`` when the hook supplied a ``response``).
        """
        hooks = cfg.hooks or Hooks()
        voice_backend = cfg.voice_backend or cfg.ego_backend
        # Before ANY hook can stop the turn: see `_clear_the_guards_record` for the two calls.
        _clear_the_guards_record(ctx)
        try:
            await self._fire(hooks.before_turn, ctx)

            # ── perception + routing ──────────────────────────────────
            # A precomputed result on the config replaces the stage entirely (see
            # `TurnConfig.noumeno_result`): the turn the AGENT opens has no utterance to
            # perceive, so there is nothing for a model — or an embedder — to be asked about.
            if cfg.noumeno_result is not None:
                ctx.noumeno = _seat_noumeno(cfg.noumeno_result, ctx)
            else:
                ctx = await self._noumeno.process(ctx, cfg.noumeno_backend or cfg.gen_backend)
            _stamp(ctx, ctx.noumeno.metrics if ctx.noumeno else None)
            await self._fire(hooks.after_noumeno, ctx)
            if cfg.intent_result is not None:
                ctx.intent = _seat_intent(cfg.intent_result, ctx)
            else:
                ctx = await self._ner.process(ctx, cfg.ner_backend or cfg.gen_backend)
            _stamp(ctx, ctx.intent.metrics if ctx.intent else None)
            await self._fire(hooks.after_ner, ctx)
            ctx = await self._id.process(ctx, self._embedder)
            _stamp(ctx, ctx.id_result.metrics if ctx.id_result else None)
            await self._fire(hooks.after_id, ctx)

            # The five per-turn facts the guard and its selector leave: how the guard's verdict
            # was read, what its reply needed repaired, the digest and the inventory of its
            # prompt, and the selector's record.
            # The SECOND call of the two (`_clear_the_guards_record`): two exits below never
            # call the guard (the PII gate, a turn with no scope prompt), and a hook above may
            # have put a carried value back after the first call. A guard that IS called writes
            # its own a few lines down, so absent keeps meaning "never called" and `[]` keeps
            # meaning "called, built nothing"; a selector that runs writes its record after it.
            _clear_the_guards_record(ctx)

            # ── PII-CRITICAL gate (from ID) ───────────────────────────
            if ctx.id_result and ctx.id_result.blocked:
                ctx.superego_result = self._superego._blocked_response(
                    ctx, block_message=cfg.block_message.strip() or None)
                ctx.stop_reason = "pii_blocked"
                logger.debug("turn_blocked stop_reason=pii_blocked")
                return await self._finish(ctx, hooks)

            # ── early scope guard (optional, cheap ALLOW/BLOCK) ───────
            if cfg.scope_prompt:
                scope = await self._superego.check_input_scope(
                    ctx, cfg.scope_backend or cfg.gen_backend, scope_prompt=cfg.scope_prompt)
                _stamp(ctx, scope.metrics, prompt=_sha_for(ctx, "scope"))
                ctx.retry_metrics.append(scope.metrics)
                if scope.blocked and await self._refusal_was_false(ctx, cfg):
                    logger.info("scope_block_lifted reason=selector_covered")
                elif scope.blocked:
                    ctx.superego_result = SuperegoResult(
                        response=scope.refusal_message, blocked=True, metrics=_zero_metrics())
                    ctx.stop_reason = "scope_blocked"
                    logger.debug("turn_blocked stop_reason=scope_blocked")
                    return await self._finish(ctx, hooks)

            # ── EGO route: execute + correction loop ──────────────────
            # A confirmed action (gate-B completion) MUST run through the EGO to be executed,
            # even when the user's bare "sim" would otherwise route to the SUPEREGO — otherwise
            # the approved call is never dispatched (and its side effects never fire).
            force_ego = bool(ctx.metadata.get(mk.EGO_CONFIRMED) and ctx.metadata.get(mk.EGO_CONFIRMED_CALLS))
            if force_ego or (ctx.id_result and ctx.id_result.triad_route == "EGO"):
                judge = await self._run_ego_loop(ctx, cfg, dispatcher, hooks)
                await self._fire(hooks.after_ego, ctx)
                if judge is not None and not judge.approved:
                    ego = ctx.ego_result
                    # ACROSS EVERY ATTEMPT, not just the last one — `ctx.ego_result` is
                    # replaced on each retry, and a write the judge refused does not un-happen
                    # because a later attempt only read. The definition of a commit lives in
                    # anima, beside the type it reads: three repos must agree on it, and this
                    # orchestrator is only one of six places that were getting it wrong.
                    # `wrote_for_the_contact` e não `committed_this_turn`: a pergunta aqui é
                    # se o CONTACTO ficou com alguma coisa feita. Um turno cuja única chamada
                    # com efeito foi transferir a conversa entre as NOSSAS personas não fez
                    # nada por ele — e terminar num handoff em vez de continuar a conversa
                    # seria fechar a porta por causa de uma escrita que ele não veria nunca.
                    committed = wrote_for_the_contact(ctx)
                    if ego is not None and not committed:
                        # The judge rejected, but nothing was actually COMMITTED — the EGO only
                        # READ, or every mutating call failed. Rather than dead-end in a human
                        # handoff, keep the conversation alive: signal STOP_JUDGE_EXHAUSTED and
                        # fall through to voice() below, which grounds a truthful continuation
                        # in the trace (e.g. "I found your appointment — change it to 11:00?"
                        # or "that slot was just taken — want another?"). Fail-closed is
                        # preserved: a SUCCESSFUL-but-rejected mutation still hands off (never
                        # voice an unverified commit as done) — and since `wrote_for_the_contact`
                        # reads every attempt, the "NOTHING was committed" the voice renders
                        # below as a HARD RULE is TRUE of the whole turn, not just of the
                        # surviving attempt. E desde 2026-09-01 a regra fala do mundo DO
                        # CONTACTO: um turno que só transferiu a conversa entre as NOSSAS
                        # personas renderiza "nada foi comitado" e está a dizer a verdade — não
                        # fez nada por ele. O encaminhamento não desaparece do traço; muda é
                        # quem responde a seguir, e isso ele vê sem precisar que a voz o diga.
                        # attempt that happened to be last. The HOST owns the escalation
                        # policy on this signal — and now it can, because the signal finally
                        # says what happened instead of guessing what the reply will be like
                        # (see STOP_JUDGE_EXHAUSTED at the top of this module for the 87/87).
                        ctx.stop_reason = STOP_JUDGE_EXHAUSTED
                        # The voice must know the execution was rejected — otherwise it only
                        # sees the successful reads and the upbeat draft and happily narrates
                        # the goal as done ("Prontinho! confirmados") while the DB never
                        # changed. Hand it the judge's critique so it grounds a truthful
                        # continuation instead of claiming completion (anima renders this as
                        # a hard rule in the voice prompt).
                        # Two different rejections wear the same signal. When the EGO ran
                        # tools, the verdict is about an ACTION that fell short and the voice
                        # grounds a continuation in the trace. When NOTHING ran (a persona
                        # with no tools — a seller, an SDR), there is no trace to ground in:
                        # the draft is an unverified CLAIM, and re-voicing it ships exactly
                        # what review just refused. Name the kind so the voice can tell them
                        # apart — and so the HOST can act on an unverified turn (it could
                        # previously only infer `needs_clarification`, which a legitimate
                        # mid-flow question raises too). That inference is what this branch
                        # stopped making of ITSELF: the `kind` below is about the TRACE (did
                        # anything run), the stop reason is about the LOOP (the budget ran
                        # out) — neither is a claim about what the contact needs next.
                        # …e POR TURNO pela mesma razão do `committed` acima: a tentativa
                        # sobrevivente pode voltar com trace VAZIO (a re-chamada dela é
                        # bloqueada por duplicata — rotineiro), e ler isso como "nada executou"
                        # marcaria como AFIRMAÇÃO NÃO VERIFICADA um turno que reuniu dados de
                        # verdade: a voz DESCARTA o rascunho, o host mede como unverified_claim
                        # e, com a flag ligada, encerra num humano.
                        ran = ctx.turn_executions or ego.tools_executed
                        kind = "unverified_claim" if not ran else "not_executed"
                        ctx.metadata[mk.VOICE_CORRECTION] = {
                            "reason": (judge.critique or "").strip() or
                                      "the execution did not accomplish the user's goal",
                            "kind": kind,
                        }
                        logger.debug("turn_exhausted stop_reason=%s kind=%s",
                                     STOP_JUDGE_EXHAUSTED, kind)
                        # no on_commit: nothing was committed
                    else:
                        # ── A REJECTED COMMIT GOES TO A HUMAN, AND THE REASON IS THAT WE
                        #    CANNOT TELL A BAD WRITE FROM A BAD SENTENCE ────────────────
                        #
                        # The obvious loosening is to split this branch in two: a rejection
                        # about the TEXT ("you should have offered an alternative") lets the
                        # voice run like the branch above, and only a rejection that names a
                        # WRONG WRITE — wrong object, wrong value — burns a human. The saving
                        # is real in principle: this turn already has a voiced continuation
                        # available and hands off instead.
                        #
                        # It is not built, and the reason is COUNTED rather than argued.
                        #
                        # Deciding which kind of rejection this is means classifying
                        # `judge.critique`, and how well that prose describes the execution
                        # it judged is UNMEASURED — in either direction. An earlier version
                        # of this comment claimed the opposite, citing seven hand-checked
                        # pairs; that reading was WITHDRAWN by its own author on 2026-09-06,
                        # because the pair could not be formed from what was persisted:
                        # critiques were kept PER ATTEMPT and the draft only for the LAST
                        # one, so a critique and the draft it judged were not in the same
                        # record (`_attempt_draft`, added by #41, is what closes that — from
                        # now ON; it builds no history for the turns already run).
                        #
                        # Nothing replaces the withdrawn number, because nothing legitimate
                        # has been measured — not for the claim and not against it. So an
                        # escalation decision here would rest on an artefact whose fitness
                        # for the job nobody has established. That is not a claim that the
                        # critique is bad; it is a reason not to put it in charge of whether
                        # a person is called.
                        #
                        # The alternative the coordinator named — take the discrimination
                        # from the TRACE (the call arguments in `ctx.turn_executions` against
                        # what was asked: `noumeno.preserved_terms`, `intent.constraints`,
                        # `intent.negation`) — was evaluated and DEGENERATES here. The trace
                        # records what was written, never whether it was the right thing to
                        # write; the only comparison available is vacuous on the turns it
                        # would have to decide (most carry no preserved term at all), and a
                        # vacuous guard green-lights everything, which is the one failure this
                        # branch exists to prevent.
                        #
                        # And the decisive count, which needs no reading of anybody's prose:
                        # there is NO POPULATION to validate a classifier against. Over the
                        # 750 persisted turns that carry a judge verdict, rejected-AND-
                        # committed is **1**. A classifier validated against n=1 does not
                        # produce a decision, it produces false confidence — and it would be
                        # placed on the path that calls a human.
                        #
                        # So the default is the safe one, and it is the same one as before:
                        # ambiguity hands off. The saving lives entirely in the branch above
                        # (no commit → voice), which is where the correction budget was cut;
                        # nothing had to be risked here to collect it.
                        #
                        # `committed` here is `wrote_for_the_contact`, so a turn whose only
                        # side-effecting call was routing between OUR personas is NOT in this
                        # branch — it voices. That is why the population is 1 and not 7.
                        ctx.needs_handoff = True
                        ctx.stop_reason = "human_handoff"
                        logger.debug("turn_handoff stop_reason=human_handoff")
                        return await self._finish(ctx, hooks)
                else:
                    await self._fire(hooks.on_commit, ctx)

            # ── voice (writes the final response; EGO and non-task paths) ──
            ctx.superego_result = await self._superego.voice(
                ctx, voice_backend, voice_prompt=cfg.voice_prompt)
            _stamp(ctx, ctx.superego_result.metrics if ctx.superego_result else None,
                   prompt=_sha_for(ctx, "voice"))
            # Fact 1, and it can only be decided HERE: whether the reply asks the contact
            # something is not knowable until the voice has written it. Guarded on
            # `== "completed"` and not on `!= STOP_JUDGE_EXHAUSTED`, so the promotion can
            # never overwrite a terminal another gate already decided — a judge-exhausted
            # turn keeps its own name whatever the voice happens to end with, which is the
            # whole point of the split.
            if ctx.stop_reason == "completed" and _clarification_asked_by_the_contact(ctx):
                ctx.stop_reason = "needs_clarification"
                logger.debug("turn_clarify stop_reason=needs_clarification")
            await self._fire(hooks.after_superego, ctx)
            return await self._finish(ctx, hooks)

        except StopPipeline as stop:
            ctx.stop_reason = stop.reason
            if stop.response is not None:
                ctx.superego_result = SuperegoResult(
                    response=stop.response, blocked=stop.blocked, metrics=_zero_metrics())
            # A stopped turn does not go through `_finish`, so the stamp counter is removed
            # here too: it is bookkeeping, and `ctx.metadata` is what a host persists. Left
            # behind, a carrier that hands the metadata on would start the next turn's
            # numbering from it. (`after_turn` is NOT fired on a stop; that is unchanged.)
            ctx.metadata.pop(_SEQ_KEY, None)
            logger.debug("turn_stopped stop_reason=%s", stop.reason)
            return ctx

    # ── internals ─────────────────────────────────────────────────────
    async def _refusal_was_false(self, ctx: PipelineContext, cfg: TurnConfig) -> bool:
        """On a turn the scope guard BLOCKED: ask the host-injected selector whether one of the
        host's closed options is the very thing the contact asked (``covered``). True → the
        refusal was FALSE and the turn goes on. A false refusal is corrected by LETTING IT
        THROUGH, never by answering it with a question — the question (``suggested``) is the
        host's to render, over the record this leaves on ``mk.SCOPE_OPTIONS_SELECTION``.

        Nothing is called unless BOTH the backend and a non-empty list are set. The selector
        never raises (an error is ``error``, i.e. the refusal of today); its call gets its own
        ledger line, stamped and folded into ``retry_metrics`` like the guard's."""
        backend = cfg.scope_selector_backend
        if backend is None or not cfg.scope_options:
            return False
        selection = await select_scope_options(ctx, backend, options=cfg.scope_options)
        if selection.called:
            _stamp(ctx, selection.metrics)
            ctx.retry_metrics.append(selection.metrics)
        return selection.outcome == SELECTION_COVERED

    async def _run_ego_loop(self, ctx, cfg: TurnConfig, dispatcher, hooks: Hooks):
        """The EGO⇄SUPEREGO correction loop; returns the last judge result."""
        attempt = 1
        judge = None
        # The correction budget is per-plan: the host's BudgetGuard injects ``plan_limits`` into
        # ctx.metadata, so a Free tenant caps at fewer EGO attempts than a paid one (was ignored —
        # the loop always used cfg.max_corrections). Falls back to cfg.max_corrections when no plan
        # is present (host without a subscription store); clamped to >= 1 (always one attempt).
        max_corrections = max(1, int(
            (ctx.metadata.get("plan_limits") or {}).get("max_self_corrections") or cfg.max_corrections
        ))
        while True:
            # Complexity escalation: after the ID, a hard task can bump the EGO onto a stronger
            # model for this turn (the host's ladder policy); None keeps the configured backend.
            ego_backend = (cfg.escalate(ctx, "ego") if cfg.escalate else None) or cfg.ego_backend
            produced_before = ctx.ego_result
            try:
                ctx = await self._ego.process(ctx, ego_backend, dispatcher,
                                              system_prompt=cfg.ego_prompt)
            except StopPipeline:
                # The stage is the host's to wrap, and a wrapper may stop the turn from INSIDE
                # ``process``, after the inner stage built its result and ran its tools. The
                # record below this ``try`` is then never reached: the pass kept a cost row
                # with ``seq == 0`` and no host label, and what it executed never joined
                # ``turn_executions``. So the pass is recorded here, by the same function, and
                # the stop goes on.
                #
                # Only for a result THIS call produced. A stage that stopped before replacing
                # it left the PREVIOUS attempt's on the context, already recorded; doing it
                # again would list those executions twice and re-stamp that row as this attempt.
                #
                # ``StopPipeline`` and nothing wider: it is the one signal ``run_turn`` turns
                # into a returned context. ``asyncio.CancelledError`` and every error unwind as
                # before. And a record that cannot be made must not turn a stop into a crash.
                if ctx.ego_result is not produced_before:
                    try:
                        _record_ego_pass(ctx, attempt)
                    except Exception:  # noqa: BLE001 — telemetry never costs the turn its stop
                        logger.debug("ego_pass_record_failed", exc_info=True)
                raise
            _record_ego_pass(ctx, attempt)
            # THE SEAM BETWEEN THE EXECUTOR AND THE JUDGE (`Hooks.after_ego_attempt`), once per
            # pass and BEFORE everything below reads the attempt — the held-proposal skip, the
            # pre-judged replay and the judge itself. A host that corrects the executor's output
            # deterministically (a held recipient aligned to the name the contact wrote) must do
            # it HERE: `after_ego` fires after the loop, when the judge has already read the
            # uncorrected attempt. After the record above, so a stop raised from the hook leaves
            # what this pass executed on the turn, exactly as a stop from inside the stage does.
            await self._fire(hooks.after_ego_attempt, ctx)
            # Gate B held a destructive call → a PROPOSE turn: the action was deliberately NOT
            # executed (the host runs the confirmation UX next; ``_awaiting_confirmation`` is set
            # independently in the assembler). There is nothing to judge-and-retry — the booking is
            # intentionally incomplete — so skip the judge: it would false-reject "booking not
            # completed" and burn a wasteful EGO retry on EVERY confirmation turn (measured:
            # the gpt-4o-mini judge rejects the [PENDING CONFIRMATION] hold 3/3). Voice grounds it.
            # (What this attempt EXECUTED is already on the turn — `_record_ego_pass` above runs
            # before any exit of the loop, this one included.)
            # …EXCEPT when a held call SENDS TEXT TO A PERSON (declared by the host,
            # `mk.HELD_DELIVERED_TEXT`). That text is final at the hold — the confirmed replay
            # sends those exact bytes — so skipping the judge here meant its only review ran
            # AFTER delivery, where a correct critique un-sends nothing (measured downstream: 3
            # of 4 messages delivered to staff were wrong). Such a proposal turn is judged like
            # any other: approved → the host proposes it; rejected → the EGO rewrites it within
            # the same budget; still rejected → the loop ends unapproved and nothing is proposed.
            if (ctx.ego_result and ctx.ego_result.pending_confirmation
                    and not held_delivered_texts(ctx)):
                judge = SuperegoResult(approved=True, metrics=_zero_metrics())
                break
            # …and the other end of the same message: the «sim» that REPLAYED it. A held message is
            # proposed only after the judge approved those exact bytes, and the replay sends those
            # bytes and nothing else — so, with the host's stamp of that approval in hand, a
            # second read would judge the same text again with no new evidence (see
            # `_prejudged_replay`). Recorded, never silent: the row says it was not read.
            if attempt == 1 and _prejudged_replay(ctx):
                judge = SuperegoResult(approved=True, metrics=_zero_metrics("superego_judge"))
                ledger = ctx.metadata.get(mk.JUDGE_ATTEMPTS)
                if not isinstance(ledger, list):
                    ledger = []
                    ctx.metadata[mk.JUDGE_ATTEMPTS] = ledger
                ledger.append({"attempt": attempt, "approved": True, "critique": "",
                               **_attempt_draft(ctx.ego_result),
                               **_attempt_tools(ctx.ego_result, cfg.tool_result_limit),
                               **_attempt_prompt(ctx.ego_result),
                               "skipped": JUDGE_SKIP_PREJUDGED_REPLAY})
                logger.debug("judge_skipped reason=%s", JUDGE_SKIP_PREJUDGED_REPLAY)
                break
            judge, fast_read, fast_repairs = await self._judge(ctx, cfg, attempt=attempt)
            # Record WHY, not just how many. The rejected attempts' critiques were fed into
            # EGO_CORRECTION.reason (overwritten each attempt) and then dropped, so after the
            # turn the only surviving fact was the count — and a red bench check could not be
            # explained without attaching a debugger to the judge. Truncated: this rides in
            # metadata the host persists, and a full critique per attempt is unbounded text.
            # …and record what this attempt EXECUTED, because the verdict alone hides the
            # dangerous half. `ctx = await self._ego.process(...)` REPLACES ctx.ego_result on
            # every retry, so a write made by a rejected attempt vanished from everything
            # downstream — the voice, the after-turn hooks, the bench evidence — while the
            # write itself had COMMITTED (nothing here rolls back). Measured long before this
            # fix (doctor-notify, 2026-08): attempt 1 wrongly confirmed all three rows, the
            # judge rightly rejected it, attempt 2 truthfully said "no pendings", and the turn
            # shipped hiding three commits. The critiques became data in #30; this closes the
            # other eye. Rollback / judge-aware voicing remain deliberately OUT of scope: this
            # makes the writes VISIBLE, it does not undo them.
            # `setdefault(...).append(...)` mata o turno se o host tiver semeado a chave com
            # algo que não é lista (AttributeError sai do laço de correção de PRODUÇÃO, e só
            # StopPipeline é capturada). Telemetria nunca pode ser o motivo de perder um turno.
            ledger = ctx.metadata.get(mk.JUDGE_ATTEMPTS)
            if not isinstance(ledger, list):
                ledger = []
                ctx.metadata[mk.JUDGE_ATTEMPTS] = ledger
            # The draft goes in BESIDE the critique, from the SAME `ctx.ego_result` this
            # attempt's judge was handed a moment ago — because the two are one fact, and
            # recording half of it is what made every reading of the other half unreliable
            # (see `_attempt_draft`).
            entry = {
                "attempt": attempt,
                "approved": bool(judge.approved),
                "critique": (judge.critique or "")[:_CRITIQUE_CHARS],
                **_attempt_draft(ctx.ego_result),
                **_attempt_tools(ctx.ego_result, cfg.tool_result_limit),
                **_attempt_prompt(ctx.ego_result),
                **_attempt_branch(judge),
                **_attempt_read(judge, fast_read),
                **_attempt_repairs(judge, fast_repairs),
            }
            ledger.append(entry)
            if judge.approved:
                break
            owed_read: "list[str]" = []
            if attempt >= max_corrections:
                # The budget is spent. ONE more pass, and only for a rejection that no amount of
                # re-voicing can answer — see `_owes_an_action` and the block above it. The
                # ceiling is what keeps this a single extra pass rather than a loop, and what
                # makes the exception inert on any budget that already allowed a retry.
                if attempt >= _ACTION_RETRY_CEILING:
                    break
                # The ordered "redo" table, evaluated at this one point (see `_REFUSAL_PASSES`).
                # First match wins and its order is its precedence; a row that does not fire is
                # inert, so for the three it already held this is byte-for-byte the former
                # if/elif/else. The read row answers with the tool names it owes — captured here,
                # because the correction sentence names them.
                granted = None
                for label, fires in _REFUSAL_PASSES:
                    result = fires(ctx, cfg, dispatcher)
                    if result:
                        granted = label
                        if isinstance(result, list):   # the read row: the names it owes
                            owed_read = result
                        break
                if granted is None:
                    break
                entry["extra_pass"] = granted
                logger.debug("extra_pass_granted pass=%s attempt=%s", granted, attempt)
            # rejected → this EGO attempt becomes retry history; feed the critique back
            if ctx.ego_result:
                ctx.retry_metrics.append(ctx.ego_result.metrics)
            await self._fire(hooks.on_rollback, ctx)
            reason = _read_owed_reason(judge.critique, owed_read) if owed_read else judge.critique
            ctx.metadata[mk.EGO_CORRECTION] = {"reason": reason, "attempt": attempt + 1}
            # Gate-B replay is once-only: the confirmed calls were already executed on this
            # attempt (their outcome is in the trace) — a correction re-run must NOT replay
            # them, or a rejected-but-successful call would execute twice (double booking).
            ctx.metadata.pop(mk.EGO_CONFIRMED_CALLS, None)
            attempt += 1
        # Record the outcome so it can be COUNTED. Only rejections were ever observable (logged
        # at WARNING; approvals go to INFO, which a deployment's handlers may drop), so "no
        # approvals in the log" read identically to "the judge approves nothing" — the host had
        # no denominator and no way to tell a healthy judge from one rejecting 100% of turns.
        if judge is not None:
            ctx.metadata[mk.JUDGE_VERDICT] = {"approved": bool(judge.approved),
                                              "attempts": attempt}
        return judge

    async def _judge(self, ctx, cfg: TurnConfig, *, attempt: int = 0,
                     ) -> "tuple[SuperegoResult, str, Optional[list[str]]]":
        """One judge verdict, optionally two-tier (``judge_fast_backend``) — and, beside it, how
        the FAST judge's verdict was read when the attempt escalated past it (``""`` otherwise)
        and what that reply needed repaired (``None`` otherwise).

        The fast judge screens every attempt; only its REJECTIONS escalate to the
        strong judge, whose verdict is authoritative. A fast approve is final (the
        cost bet), and fail-CLOSED is preserved: nothing gets approved that neither
        judge approved. Every call's metrics land in ``retry_metrics`` (the judge is
        never the "main" superego — voice is), distinguished by the model field.

        A fast verdict that could not be READ is a fast rejection (anima fails closed), so it
        escalates like any other — which is the right repair, and would also erase the only
        record that the fast model answered in something other than a JSON boolean. Hence the
        second element: the read of the verdict that was escalated past, for the ledger. The
        third is the same rule for its repair marks (``_judge_repairs``).
        """
        strong = cfg.judge_backend or cfg.gen_backend
        fast = cfg.judge_fast_backend
        fast_read = ""
        fast_repairs: "Optional[list[str]]" = None
        if fast is not None and fast is not strong:
            verdict = await self._superego.evaluate(ctx, fast, limits_prompt=cfg.limits_prompt)
            _stamp(ctx, verdict.metrics, attempt=attempt, prompt=_judge_sha(ctx))
            ctx.retry_metrics.append(verdict.metrics)
            if verdict.approved:
                return verdict, "", None
            fast_read = _verdict_read(verdict)
            fast_repairs = _judge_repairs(verdict)
            logger.debug("judge_escalated fast_model=%s", getattr(fast, "model", "unknown"))
        verdict = await self._superego.evaluate(ctx, strong, limits_prompt=cfg.limits_prompt)
        _stamp(ctx, verdict.metrics, attempt=attempt, prompt=_judge_sha(ctx))
        ctx.retry_metrics.append(verdict.metrics)
        return verdict, fast_read, fast_repairs

    async def _finish(self, ctx, hooks: Hooks) -> PipelineContext:
        # The stamp counter is bookkeeping, not a contract: every exit goes through here, so
        # it never reaches the metadata a host persists (the seq itself lives on the metrics).
        ctx.metadata.pop(_SEQ_KEY, None)
        await self._fire(hooks.after_turn, ctx)
        return ctx

    @staticmethod
    async def _fire(fn: Optional[HookFn], ctx: PipelineContext) -> None:
        """Invoke a hook (if set); await it when it returns an awaitable."""
        if fn is None:
            return
        result = fn(ctx)
        if inspect.isawaitable(result):
            await result
