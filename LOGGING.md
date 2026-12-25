# Logging in cogno-soma

This library follows the Cogno house rule: **libraries emit, the host configures.**

- These modules log: `cogno_soma.pipeline`, `cogno_soma.nets`, `cogno_soma.degradations` and, in
  `cogno_soma.blocks`, the modules `inventory`, `original`, `discipline`, `waived` and `arc`. Each takes
  its logger from `logging.getLogger(__name__)` and emits lazy `key=value` messages. The library
  installs **no** handlers/formatters and never calls `basicConfig`.
- The host attaches its handler and sets the level per package, e.g.
  `logging.getLogger("cogno_soma").setLevel(logging.INFO)`.

## Level policy

- **ERROR** — never emitted. soma propagates stage/backend exceptions to the host;
  `SessionRunner` raises `SomaError` for a missing dispatcher. The host decides how
  to surface failures.
- **WARNING** — a question of `cogno_soma.blocks` that is not asked, a stored state it cannot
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
- **INFO** — one line, and it is rare: `scope_block_lifted`. The scope guard refused
  the turn and the turn went on anyway, which a host wants to count.
- **DEBUG** — everything else, in four families:
  - how a turn ENDED when it did not simply complete: `turn_blocked`, `turn_exhausted`,
    `turn_handoff`, `turn_clarify`, `turn_stopped`;
  - what the correction loop DECIDED: `judge_skipped`, `judge_escalated`,
    `extra_pass_granted`;
  - bookkeeping that FAILED and was survived: `stage_stamp_failed`,
    `attempt_prompt_failed`, `ego_pass_record_failed`;
  - a block of the context, or its record, that could not be made and was left out:
    `context_block_unrecorded`, `context_block_record_failed`, `context_digests_failed`,
    `context_section_failed`, `original_block_failed`, `name_question_unreadable`,
    `name_question_choice_failed`, `link_ask_unreadable`.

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
- `cogno_soma.dialogue.visit`
- `cogno_soma.errors`
- `cogno_soma.hooks`
- `cogno_soma.judge_shadow`
- `cogno_soma.opening`
- `cogno_soma.repeated_question`
- `cogno_soma.self_reads`
- `cogno_soma.session`
- `cogno_soma.session_ids`
- `cogno_soma.session_state`
- `cogno_soma.stages`
- `cogno_soma.trace_cuts`

## What a line carries

No message formats user text, a prompt, a tool argument or gathered data.

- The values are closed tokens (`stop_reason`, `kind`, `reason`), an attempt number, tool
  NAMES (`tools`) and a model name (`fast_model`).
- `stop_reason` on `turn_stopped` is whatever the hook that stopped the turn passed as its
  reason. A host that puts free text there is logging it.
- The lines of `cogno_soma.blocks` carry two booleans; `error`, the CLASS of an exception; or
  `found`, the CLASS of a stored value that cannot be read, with the `part` of the arc it was in.
  A block, a name, a link or a message is never in them.
- Three DEBUG lines carry a traceback. It is the exception of soma's own bookkeeping, and
  it says what that exception says.
- The nets/degradations WARNING lines carry only closed tokens: a net or exemption `name`, a
  degradation `name`. `record_degradation` can ALSO write a line on the caller's own `event` and
  logger (the `event=%s degraded=%s …` form, absent from the table above because it rides the
  caller's event, not soma's): every `key=value` field on it is first put through a closed
  alphabet (letters, digits, `_ . : -`, ≤ 64 chars) and anything else becomes `<redacted:TYPE>`,
  so a sentence, a path or a secret passed as a field never reaches the log.
- `run_self_read` writes INFO lines on the caller's own `event` and logger, absent from the table
  for the same reason: `event=%s outcome=%s`, with `reason=` on a skip and `error=` on a failure.
  The outcomes and the reasons are the caller's tokens. `error` is the CLASS of the exception, or
  `not_ok`, never what the tool or the exception said.

Per-turn telemetry (tokens, latency) lives on `ctx`'s `StageMetrics`, not in logs.
