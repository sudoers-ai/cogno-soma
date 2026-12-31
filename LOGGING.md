# Logging in cogno-soma

This library follows the Cogno house rule: **libraries emit, the host configures.**

- The modules that log are the ones with a row in the table below: `cogno_soma.pipeline`,
  `cogno_soma.nets`, `cogno_soma.degradations` and modules of `cogno_soma.blocks` and
  `cogno_soma.dialogue`. Each takes
  its logger from `logging.getLogger(__name__)` and emits lazy `key=value` messages. The library
  installs **no** handlers/formatters and never calls `basicConfig`.
  So do modules of `cogno_soma.holds`.
  And modules of `cogno_soma.reply`.
- The host attaches its handler and sets the level per package, e.g.
  `logging.getLogger("cogno_soma").setLevel(logging.INFO)`.

## Level policy

- **ERROR** — never emitted. soma propagates stage/backend exceptions to the host;
  `SessionRunner` raises `SomaError` for a missing dispatcher. The host decides how
  to surface failures.
- **WARNING** — two families. The first is a question of `cogno_soma.blocks` that is not asked, a stored state it cannot
  read, and the recording machinery's fail-soft paths, in two modules (the pattern of
  sync/homeo's own exception sections: a primitive that sits off the hot path but must leave a
  mark when it is not doing its job). The stages emit their own warnings (e.g. the SUPEREGO judge
  rejection) and soma does not duplicate those; what soma emits is the recorders catching an
  undeclared name or swallowing their own bookkeeping error, never a stage's:
  - `cogno_soma.nets`: `net_undeclared`, `net_record_failed`, `net_carry_failed`,
    `suppression_undeclared`, `suppression_record_failed`, `suppression_carry_failed`.
  - `cogno_soma.degradations`: `degradation_undeclared`, `degradation_record_failed`.
  - `cogno_soma.blocks.discipline`: `name_question_failed`, `name_question_stamp_failed`. The
    question is not asked and the reply is the one the voice wrote.
  - `cogno_soma.blocks`, a stored state that is there and cannot be read, and is read as empty:
    `name_question_state_damaged`, `link_ask_state_damaged`, `requester_turns_damaged`,
    `arc_state_damaged`.

  The second is a rule of `cogno_soma.dialogue` that could not be decided, or a store's answer it
  did not accept. The rule took its safe side, and the line says that it did:
  - `cogno_soma.dialogue.checklist`: `checklist_request_unread`.
  - `cogno_soma.dialogue.satisfaction`: `closing_question_unread`.
  - `cogno_soma.dialogue.answer_cache`: `answer_cache_failed`, `answer_cache_scope_refused`,
    `answer_cache_fact_unknown`, `answer_cache_delivery_refused`, `answer_cache_hit_refused`,
    `answer_cache_clock_went_back`.
  - `cogno_soma.dialogue.consult`: `consult_undecided`.
  - `cogno_soma.dialogue.continuation`: `scope_override_failed`.

  A third family is a rule of `cogno_soma.holds` that CHANGED the reply, or could not run:
  - `cogno_soma.holds.decision`: `hold_row_unreadable`.
  - `cogno_soma.holds.nothing_held`: `nothing_held_net`.
  - `cogno_soma.holds.after_failure`: `confirm_after_failure_net`,
    `confirm_after_failure_revoice_failed`.
  - `cogno_soma.holds.reproposal`: `hold_reproposal_failed`,
    `hold_reproposal_question_drop_failed`.

  A fourth is a rule of `cogno_soma.reply` that took something out of a reply, `rejected_claim_withheld` and
  `false_read_failure_opening`, or that could not do its job: `withheld_check_failed`,
  `provenance_failed`, `provenance_declare_failed`, `dictated_restore_failed`,
  `dictated_translation_failed`, `same_text_restore_failed`, `source_line_voiced_view_failed` and
  `net_counter_failed`.
- **INFO** — two lines, and both are rare: `scope_block_lifted` and `scope_block_overridden`.
  The scope guard refused the turn and the turn went on anyway, which a host wants to count.
  `cogno_soma.holds` adds what became of a held proposal on a turn that carried it:
  `hold_reproposal` and `hold_reproposal_question_dropped`.
  `cogno_soma.reply` adds `source_line`, what was decided about naming the document, once per turn that read
  one, and `superseded_miss_suppressed`.
- **DEBUG** — everything else, in five families:
  - how a turn ENDED when it did not simply complete: `turn_blocked`, `turn_exhausted`,
    `turn_handoff`, `turn_clarify`, `turn_stopped`;
  - what the correction loop DECIDED: `judge_skipped`, `judge_escalated`,
    `extra_pass_granted`;
  - bookkeeping that FAILED and was survived: `stage_stamp_failed`,
    `attempt_prompt_failed`, `ego_pass_record_failed`;
  - a record of the previous turn that could not be read, and counts as nothing:
    `pending_ask_unread`, `previous_exchange_unread`;
  - a block of the context, or its record, that could not be made and was left out:
    `context_block_unrecorded`, `context_block_record_failed`, `context_digests_failed`,
    `context_section_failed`, `original_block_failed`, `name_question_unreadable`,
    `name_question_choice_failed`, `link_ask_unreadable`.

  `cogno_soma.reply` adds a turn that one of its rules could not read, and left alone: `source_line_unreadable`,
  `read_failure_unreadable`, `pii_send_unreadable`, `superseded_turn_unreadable`,
  `superseded_record_unreadable` and `superseded_restore_failed`.

An ordinary turn logs nothing: no gate fired, nobody stopped it, the judge that was asked
approved at once, and the reply did not end the turn as a clarification.

## Events

This table is the code's list. `tests/unit/test_logging_md_lists_what_the_code_emits.py`
reads every `logger.<level>(…)` call of the package and compares it with the rows below,
in both directions: the logger, the event, the level, the `key=` fields and whether the
line carries a traceback.

| Logger | Event | Level | When |
|---|---|---|---|
| `cogno_soma.pipeline` | `turn_blocked` (`stop_reason=pii_blocked\|scope_blocked`) | DEBUG | the PII gate or the scope guard ended the turn before the executor ran |
| `cogno_soma.pipeline` | `scope_block_lifted` (`reason=selector_covered`) | INFO | the scope guard blocked, the options selector answered that a listed option covers the request, and the turn goes on |
| `cogno_soma.pipeline` | `turn_exhausted` (`stop_reason=judge_exhausted`, `kind=unverified_claim\|not_executed`) | DEBUG | the correction budget ran out with nothing committed for the contact; the voice still writes a reply |
| `cogno_soma.pipeline` | `turn_handoff` (`stop_reason=human_handoff`) | DEBUG | the judge rejected an execution that committed something for the contact; the turn ends without a voiced reply |
| `cogno_soma.pipeline` | `turn_clarify` (`stop_reason=needs_clarification`) | DEBUG | a completed ACTION turn that wrote nothing for the contact, held nothing for confirmation, and whose reply ends as a question |
| `cogno_soma.pipeline` | `turn_stopped` (`stop_reason`) | DEBUG | a hook or a stage raised `StopPipeline`; `stop_reason` is the reason it gave |
| `cogno_soma.pipeline` | `judge_skipped` (`reason=prejudged_replay`) | DEBUG | the judge did not read this attempt: it replays a held message the judge already approved |
| `cogno_soma.pipeline` | `judge_escalated` (`fast_model`) | DEBUG | the fast judge rejected (or could not be read) and the strong judge is asked; `fast_model` is the backend's model name |
| `cogno_soma.pipeline` | `extra_pass_granted` (`pass`, `attempt`) | DEBUG | the budget was spent and the ordered table (`_REFUSAL_PASSES`) granted ONE more executor pass; `pass` is which exception bought it (`cogno_soma.EXTRA_PASSES`: a held message to rewrite, an action owed, a source read never called, or a rejected conversational turn) |
| `cogno_soma.pipeline` | `stage_stamp_failed` | DEBUG, with a traceback | a call could not be given its place in the turn (`seq`, `attempt`, the host's label); the turn goes on with that row unstamped |
| `cogno_soma.pipeline` | `attempt_prompt_failed` | DEBUG, with a traceback | the record of the executor's prompt could not be copied to one ledger row; the row is written without it |
| `cogno_soma.pipeline` | `ego_pass_record_failed` | DEBUG, with a traceback | a `StopPipeline` came from inside the executor and that pass could not be recorded; the stop goes on |
| `cogno_soma.nets` | `net_undeclared` (`net`) | WARNING | a net was recorded under a name the application's registry does not declare — kept, but flagged so a typo cannot ship silently |
| `cogno_soma.nets` | `net_record_failed` (`net`) | WARNING | stamping a firing on the turn raised and was swallowed; a counter must never cost a turn its reply |
| `cogno_soma.nets` | `net_carry_failed` | WARNING | folding a re-stepped turn's predecessor firings forward raised and was swallowed |
| `cogno_soma.nets` | `suppression_undeclared` (`suppression`) | WARNING | an exemption was recorded under a name the application's registry does not declare — kept, but flagged |
| `cogno_soma.nets` | `suppression_record_failed` (`suppression`) | WARNING | stamping an exemption on the turn raised and was swallowed |
| `cogno_soma.nets` | `suppression_carry_failed` | WARNING | folding a re-stepped turn's predecessor exemptions forward raised and was swallowed |
| `cogno_soma.degradations` | `degradation_undeclared` (`name`) | WARNING | a degradation was recorded under a name the application's registry does not declare — kept, but flagged |
| `cogno_soma.degradations` | `degradation_record_failed` (`name`) | WARNING | recording a degradation raised and was swallowed; a recorder must never cost a turn its reply |
| `cogno_soma.dialogue.checklist` | `checklist_request_unread` (`error`) | WARNING | the host's predicate "does this message ask for somebody else?" raised; the message closed no item |
| `cogno_soma.dialogue.satisfaction` | `closing_question_unread` (`error`) | WARNING | deciding whether to ask the closing question raised; the reply went out without it |
| `cogno_soma.dialogue.answer_cache` | `answer_cache_failed` (`step=lookup\|store\|policy\|clock\|stamp`, `error`) | WARNING | the store, the host's policy or clock, or the state a hit is stamped in raised, and it was a miss, or an answer not stored. With an `on_failure` hook the hook is told instead, and this line is about the hook that raised |
| `cogno_soma.dialogue.answer_cache` | `answer_cache_scope_refused` (`part=tenant_id\|persona_id\|role\|contact_id\|room\|knowledge_version\|scope`) | WARNING | a lookup or a store with that part of the scope missing (the first, when several are), or with something that is no scope; nothing was read or written |
| `cogno_soma.dialogue.answer_cache` | `answer_cache_fact_unknown` (`fact=awaiting_confirmation\|context_dependent\|attached_or_quoted\|agent_sent\|state`) | WARNING | the caller left out that fact about the message, or gave something of another type (for `state`, also a stamp that is no instant); nothing was read or written. One line per fact |
| `cogno_soma.dialogue.answer_cache` | `answer_cache_delivery_refused` | WARNING | the caller said how a reply is delivered with a part that does not exist or is of another type; the reply was not stored |
| `cogno_soma.dialogue.answer_cache` | `answer_cache_hit_refused` (`reason=scope\|question\|empty\|stored_at`) | WARNING | the store returned an answer of another scope, to another question, with no text, or that does not say when it was stored; the turn runs. An answer that has expired is an ordinary miss and has no line |
| `cogno_soma.dialogue.answer_cache` | `answer_cache_clock_went_back` | WARNING | the clock said less than it had already said; nothing is read or stored until it is past that time again, and what was stored before is not served. One line each time it goes back |
| `cogno_soma.dialogue.consult` | `consult_undecided` (`error`) | WARNING | the host's decision of whom to consult raised; nobody is consulted |
| `cogno_soma.dialogue.pending` | `pending_ask_unread` (`error`) | DEBUG | the turn's tool records could not be read; nothing is carried to the next turn |
| `cogno_soma.dialogue.pending` | `previous_exchange_unread` (`error`) | DEBUG | the previous exchange could not be read; the message is no continuation |
| `cogno_soma.dialogue.continuation` | `scope_block_overridden` (`reason=team_continuation\|admin_private\|system_action_question`) | INFO | the scope guard blocked, a rule the host armed lifted the block, and the turn goes on |
| `cogno_soma.dialogue.continuation` | `scope_override_failed` (`error`) | WARNING | looking for a rule that lifts the block, or recording it, raised; the guard's verdict stands |
| `cogno_soma.blocks.inventory` | `context_block_unrecorded` (`known`, `carrier`) | DEBUG | a block went in with a slug outside the closed list, or on a key that is no carrier; it is in the context and not in the record |
| `cogno_soma.blocks.inventory` | `context_block_record_failed` (`error`) | DEBUG | recording a block raised and was swallowed; the block is in the context |
| `cogno_soma.blocks.inventory` | `context_digests_failed` (`error`) | DEBUG | the held calls could not be read; the turn has no digest |
| `cogno_soma.blocks.inventory` | `context_section_failed` (`error`) | DEBUG | the trace section of the context could not be built; the trace goes without it |
| `cogno_soma.blocks.original` | `original_block_failed` (`error`) | DEBUG | the templates on offer could not be read; the turn has no such block |
| `cogno_soma.blocks.discipline` | `name_question_unreadable` (`error`) | DEBUG | the executions of the turn could not be read; no question is asked |
| `cogno_soma.blocks.discipline` | `name_question_failed` (`error`) | WARNING | the question could not be built; none is asked |
| `cogno_soma.blocks.discipline` | `name_question_stamp_failed` (`error`) | WARNING | the question could not be recorded on the turn; none is asked |
| `cogno_soma.blocks.discipline` | `name_question_state_damaged` (`found`) | WARNING | the names the last question offered do not read back whole; none is offered |
| `cogno_soma.blocks.discipline` | `name_question_choice_failed` (`error`) | DEBUG | the contact's pick could not be read; none is taken |
| `cogno_soma.blocks.waived` | `link_ask_unreadable` (`error`) | DEBUG | the turn could not be read; it leaves no pending ask |
| `cogno_soma.blocks.waived` | `link_ask_state_damaged` (`found`) | WARNING | the stored ask for a link has no moment, or no text; there is no pending ask |
| `cogno_soma.blocks.waived` | `requester_turns_damaged` (`found`) | WARNING | the transcript is there and is not one; no turn of the contact is read |
| `cogno_soma.blocks.arc` | `arc_state_damaged` (`part`, `found`) | WARNING | a part of the stored state of an arc is not what it should be; that part starts again |
| `cogno_soma.holds.decision` | `hold_row_unreadable` (`found`, `tools`) | WARNING | the contact said yes to a hold with a row that has no tool or no mapping of arguments: nothing is released, and no yes ever will; `found` is the CLASS of what is there, `tools` the names that can be read |
| `cogno_soma.holds.nothing_held` | `nothing_held_net` (`rule=confirmation_without_hold`) | WARNING | the voice asked for a confirmation nothing was waiting for, and the reply was replaced by the application's sentence |
| `cogno_soma.holds.after_failure` | `confirm_after_failure_net` (`step=revoice\|stripped`) | WARNING | the voice asked for a confirmation over an action that failed: it ran a second time (`revoice`), or the question was cut out of the reply (`stripped`) |
| `cogno_soma.holds.after_failure` | `confirm_after_failure_revoice_failed` (`error`) | WARNING | the second voice raised, and the first reply goes out without its question; `error` is the CLASS of the exception |
| `cogno_soma.holds.reproposal` | `hold_reproposal_question_dropped` | INFO | the voice's own question about the held proposal was cut from the end of a reply that shows the proposal again |
| `cogno_soma.holds.reproposal` | `hold_reproposal_question_drop_failed` (`error`) | WARNING | that cut raised, and the reply stays as it was; `error` is the CLASS of the exception |
| `cogno_soma.holds.reproposal` | `hold_reproposal` (`outcome=added\|unmarked\|skipped:swapped\|skipped:handoff`) | INFO | a turn that owed the proposal line, or carried its mark, was settled: the line goes out; or it goes out beside another question, with no mark, so that a yes shows it again (`unmarked`); or the contact did not read it and the mark was taken back |
| `cogno_soma.holds.reproposal` | `hold_reproposal_failed` (`error`) | WARNING | settling raised: no line goes out and the mark is taken back; `error` is the CLASS of the exception |
| `cogno_soma.reply.provenance` | `provenance_failed` (`error`) | WARNING | the record of where the reply's values came from could not be made; the turn carries `failed` instead |
| `cogno_soma.reply.provenance` | `provenance_declare_failed` (`error`) | WARNING | a declared source could not be read, and grounds nothing on this turn |
| `cogno_soma.reply.withheld` | `rejected_claim_withheld` (`withheld`, `judged`) | WARNING | sentences the judge contested and no read confirms were taken out of the reply; `withheld` is how many. `judged=False`: there was no critique to go by, so every value no read holds was contested |
| `cogno_soma.reply.withheld` | `rejected_claim_withheld` (`withheld`, `judged`, `over=turn`) | WARNING | the same, for what the judge refused in ANOTHER pass of the turn. `judged=False`: no verdict of the turn could be read |
| `cogno_soma.reply.withheld` | `withheld_check_failed` (`error`) | WARNING | a contested reply could not be checked; the note goes out in its place, unless the application chose to ship it |
| `cogno_soma.reply.withheld` | `withheld_check_failed` (`error`, `over=turn`) | WARNING | the reply could not be weighed against the other passes of the turn; your sentence goes out in its place, unless the application chose to ship it |
| `cogno_soma.reply.superseded` | `superseded_miss_suppressed` (`count`) | INFO | the misses that a later call resolved, taken out of what the voice reads |
| `cogno_soma.reply.superseded` | `superseded_turn_unreadable` (`error`) | DEBUG | the turn's calls could not be read; nothing is taken out |
| `cogno_soma.reply.superseded` | `superseded_record_unreadable` (`error`) | DEBUG | one call could not be read; it stays as it was |
| `cogno_soma.reply.superseded` | `superseded_restore_failed` (`error`) | DEBUG | the original results could not be put back |
| `cogno_soma.reply.source_line` | `source_line` (`outcome`) | INFO | what the rule decided on a turn that read a document |
| `cogno_soma.reply.source_line` | `source_line_unreadable` (`error`) | DEBUG | the turn could not be read; no line is added |
| `cogno_soma.reply.source_line` | `source_line_voiced_view_failed` (`error`) | WARNING | the traces of a conversation could not be read; its replies come back as they are stored |
| `cogno_soma.reply.read_failure` | `false_read_failure_opening` | WARNING | an opening that denied a read which came back was taken off the reply |
| `cogno_soma.reply.read_failure` | `read_failure_unreadable` (`error`) | DEBUG | the turn could not be read; the reply stays |
| `cogno_soma.reply.pii_send` | `pii_send_unreadable` (`error`) | DEBUG | the turn could not be read as a request to send |
| `cogno_soma.reply.dictated` | `dictated_restore_failed` (`error`) | WARNING | the held calls could not be compared with the dictated text |
| `cogno_soma.reply.dictated` | `dictated_translation_failed` (`error`) | WARNING | the held calls could not be compared with the literal text of the request |
| `cogno_soma.reply.same_text` | `same_text_restore_failed` (`error`) | WARNING | the held calls could not be compared with the earlier texts; none is changed |
| `cogno_soma.reply.protocols` | `net_counter_failed` (`error`) | WARNING | the application's counter raised after a rule changed the reply; the change stands |

`turn_blocked` is emitted from two places, the PII gate and the scope guard, with the same
fields. It has one row.

## Modules that log nothing

On a logger of their own. `cogno_soma.self_reads` writes on the logger it is handed (see "What a
line carries").

- `cogno_soma`
- `cogno_soma.blocks`
- `cogno_soma.blocks._block`
- `cogno_soma.blocks._guard`
- `cogno_soma.blocks._names`
- `cogno_soma.blocks._text`
- `cogno_soma.blocks.did_you_mean`
- `cogno_soma.blocks.environment`
- `cogno_soma.blocks.next_step`
- `cogno_soma.blocks.split`
- `cogno_soma.config`
- `cogno_soma.contact_state`
- `cogno_soma.dialogue`
- `cogno_soma.dialogue._reading`
- `cogno_soma.dialogue.domains`
- `cogno_soma.dialogue.sent_elsewhere`
- `cogno_soma.dialogue.unanswered`
- `cogno_soma.dialogue.visit`
- `cogno_soma.errors`
- `cogno_soma.holds`
- `cogno_soma.holds._clause`
- `cogno_soma.holds._reading`
- `cogno_soma.holds.carry`
- `cogno_soma.holds.choice`
- `cogno_soma.holds.clock`
- `cogno_soma.holds.date_resume`
- `cogno_soma.holds.facts`
- `cogno_soma.holds.immediacy`
- `cogno_soma.holds.proposals`
- `cogno_soma.holds.short_reply`
- `cogno_soma.holds.suggestion`
- `cogno_soma.hooks`
- `cogno_soma.judge_shadow`
- `cogno_soma.opening`
- `cogno_soma.repeated_question`
- `cogno_soma.reply`
- `cogno_soma.reply._dictation_words`
- `cogno_soma.reply._in_digits`
- `cogno_soma.reply._name_words`
- `cogno_soma.reply._notice_words`
- `cogno_soma.reply._passages`
- `cogno_soma.reply._references`
- `cogno_soma.reply._whose_words`
- `cogno_soma.reply.addressee`
- `cogno_soma.reply.cuts`
- `cogno_soma.reply.entity_focus`
- `cogno_soma.self_reads`
- `cogno_soma.session`
- `cogno_soma.session_ids`
- `cogno_soma.session_state`
- `cogno_soma.stages`
- `cogno_soma.trace_cuts`
- `cogno_soma.turn`
- `cogno_soma.turn.table`

## What a line carries

No message formats user text, a prompt, a tool argument or gathered data.

- The values are closed tokens (`stop_reason`, `kind`, `reason`), an attempt number, tool
  NAMES (`tools`) and a model name (`fast_model`).
- `stop_reason` on `turn_stopped` is whatever the hook that stopped the turn passed as its
  reason. A host that puts free text there is logging it.
- The lines of `cogno_soma.blocks` carry two booleans; `error`, the CLASS of an exception; or
  `found`, the CLASS of a stored value that cannot be read, with the `part` of the arc it was in.
  A block, a name, a link or a message is never in them.
- The lines of `cogno_soma.holds` carry closed tokens and the CLASS of an exception, never what it
  said: a rule that failed there was reading the contact's message.
- The lines of `cogno_soma.reply` carry a count, an outcome of a closed list, `over=turn`, or `error`: the CLASS
  of the exception. The values, titles and messages those rules compare are never written.
- Three DEBUG lines carry a traceback. It is the exception of soma's own bookkeeping, and
  it says what that exception says.
- The nets/degradations WARNING lines carry only closed tokens: a net or exemption `name`, a
  degradation `name`. `record_degradation` can ALSO write a line on the caller's own `event` and
  logger (the `event=%s degraded=%s …` form, absent from the table above because it rides the
  caller's event, not soma's): every `key=value` field on it is first put through a closed
  alphabet (letters, digits, `_ . : -`, ≤ 64 chars) and anything else becomes `<redacted:TYPE>`,
  so a sentence, a path or a secret passed as a field never reaches the log.
- The lines of `cogno_soma.dialogue` carry closed tokens (`step`, `reason`, `part`, `fact`) and `error`, the CLASS
  of an exception. Never what it said, a question, a reply, a scope or a name.
- `run_self_read` writes INFO lines on the caller's own `event` and logger, absent from the table
  for the same reason: `event=%s outcome=%s`, with `reason=` on a skip and `error=` on a failure.
  The outcomes and the reasons are the caller's tokens. `error` is the CLASS of the exception, or
  `not_ok`, never what the tool or the exception said.

Per-turn telemetry (tokens, latency) lives on `ctx`'s `StageMetrics`, not in logs.
