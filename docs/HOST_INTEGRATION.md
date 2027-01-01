# Host integration — cogno-soma

soma is the **orchestrator**: it sequences the `cogno-anima` stages and runs the
correction loop, but every side-effecting decision is the host's. This guide maps
the seams a host wires up.

## 1. What you inject

| Inject | Where | Notes |
|---|---|---|
| `gen_backend` | `TurnConfig` | JSON-capable `LLMBackend` for NOUMENO/NER/scope/judge. |
| `ego_backend` | `TurnConfig` | EGO executor; native FC (`ToolCallingBackend`) or text-fallback. |
| `voice_backend` | `TurnConfig` | optional; defaults to `ego_backend`. May be a smaller voicer. |
| `embedder` | `Pipeline(...)` | `Embedder` for NOUMENO subject-continuity + ID goal similarity. |
| `dispatcher` | `run_turn(...)` / `SessionRunner` | the host's `ToolDispatcher` — your DB/MCP/API hands. Build it per turn with the request's auth/tenant scope. |
| `ego_prompt` / `scope_prompt` / `limits_prompt` / `voice_prompt` | `TurnConfig` | the persona's four prompt slots, as plain strings. |
| `block_message` | `TurnConfig` | PII-CRITICAL block reply, in your tenant's language; unset → the core's English fallback reaches the contact. Keep it a static constant — it is the only outgoing message that never passes the outgoing-PII detector (the blocked branch returns before `voice()`). |
| `scope_selector_backend` / `scope_options` | `TurnConfig` | optional, per turn, and BOTH or nothing. On a turn the scope guard BLOCKED, the backend is asked which of the host's CLOSED options (the section titles this reader may read + the capability names on the turn's table) the message is about (`cogno_anima.stages.scope_options`). A `covered` pick (the very thing asked) means the refusal was FALSE: the turn goes on as if the guard had allowed it — a false refusal is never answered with a question. Anything else keeps the refusal byte for byte; the record on `ctx.metadata[mk.SCOPE_OPTIONS_SELECTION]` (popped at the start of every turn) is what you read to render a `suggested` one as your closed question. Unset → the selector is never called. |
| `tool_result_limit` | `TurnConfig` | optional `Callable[[str], int]` — how many characters of ONE tool's result survive into the per-attempt judge ledger, per tool NAME. See **§4.1** below: if you persist that ledger and re-cut it, pass the SAME function you re-cut it with. |
| `noumeno_backend` / `ner_backend` / `scope_backend` / `judge_backend` | `TurnConfig` | optional, one model per JSON stage; each unset one falls back to `gen_backend`. |
| `judge_fast_backend` | `TurnConfig` | optional two-tier judge: this backend reads every attempt first, a fast approval is final, and anything else (a rejection, a verdict it could not read) is judged again by `judge_backend` (or `gen_backend`), whose verdict decides. Unset, or the same object as the strong judge → one tier. |
| `max_corrections` | `TurnConfig` | how many EGO attempts the correction loop may make, default 2 (one correction). A non-zero `ctx.metadata["plan_limits"]["max_self_corrections"]` replaces it for that turn; the value is never below 1. §4.3 is the one exception that adds a pass. |
| `escalate` | `TurnConfig` | optional `Callable[[ctx, stage], LLMBackend \| None]`, consulted with `"ego"` before each EGO attempt, after the ID has set the complexity: return a stronger backend for that attempt, or `None` to keep `ego_backend`. The ladder is your policy. |
| `hooks` | `TurnConfig` | optional `Hooks` (§3). |
| `noumeno_result` / `intent_result` | `TurnConfig` | optional, PER TURN: a precomputed perception the pipeline seats instead of running that stage (no backend, no embedder, no tokens). The turn the agent opens is the one use this library ships (`opening_perception()`, README). |

soma does **not** select the persona. Resolve it at the host (e.g. with
[`cogno-persona`](https://github.com/sudoers-ai/cogno-persona)'s `PersonaSelector`)
and pass the four resolved strings in. Empty `scope_prompt` skips the pre-EGO scope
guard.

## 2. Single turn vs session

`Pipeline.run_turn(ctx, cfg, *, dispatcher)` runs one turn and is **stateless** —
all cross-turn state lives in `ctx.metadata["id_state"]`. For a conversation, use
`SessionRunner`, which threads `id_state` + history + NER carry-over and exposes a
serializable `.state`:

```python
sess = SessionRunner(pipe, cfg, dispatcher_factory=build_dispatcher,
                     persona_id=p.id, mcp_module=p.primary_module,
                     force_language=tenant.lang, state=load(session_id))
ctx = await sess.run(user_text, memories=retrieved_facts)
save(session_id, sess.state)
```

Persist `sess.state` (a plain dict) keyed by session id; reconstruct per request so
a multi-worker deployment stays correct (no pinned in-memory instance).

**The verbatim window is public.** Only the current time-burst of the transcript reaches the
model verbatim as `[RECENT CONVERSATION]`: at most `CONTEXT_WINDOW_EXCHANGES` (6) exchanges,
taken from the newest, stopping at the first one older than `CONTEXT_WINDOW_GAP_SECONDS` (4 h)
before the current turn. Both are exported from `cogno_soma` and are the defaults of
`SessionRunner(max_history=, burst_gap_seconds=)`. A host that writes rows into
`sess.state["transcript"]` itself (a proactive turn, a delivered message) reads them to know
whether its row is still in the window — never a copy of the numbers, and never the old private
`_DEFAULT_BURST_GAP_SECONDS` (kept as an alias, so nothing breaks).

**Asking the saved state a question.** `cogno_soma.session_state` reads and rewrites that dict
without a runner, so the host does not index its shape by hand. `state` is always what `.state`
returned, not the larger record you may keep it inside.

| function | answer | nothing readable |
|---|---|---|
| `transcript_rows(state)` | `[(user text, reply, epoch seconds)]`, oldest first; a damaged row keeps its place as empty texts | `[]` |
| `contact_lines(state)` | what the contact wrote, never a reply, blanks left out | `()` |
| `last_reply(state)` | the reply of the last exchange (`""` when that turn said nothing) | `None` |
| `turn_number(state)` | the number of the last turn | `None`; with `strict=True`, only where there is no counter |
| `id_state(state)` | what the ID left for the next turn, as a deep copy | `{}` |
| `replace_last_reply(state, said, shipped)` | IN PLACE: the last reply becomes what the contact read, only when it equals `said`; says whether it did | `False` |
| `without_conversation(state)` | a copy with no transcript and no rewrites; the carry and the counter stay | `None` |
| `with_conversation(state, earlier)` | a copy with the lines of `earlier` in front, cut to the window | `None` |
| `append_exchange(state, user, reply, at)` | `(copy with one more exchange, its turn number)`, for words delivered outside of a turn (`user=""`) | raises |

The two that cut use `CONTEXT_WINDOW_EXCHANGES`. A runner built with another `max_history` has
another window.

`None` from `turn_number` covers two cases: a state with no counter, and a counter that is there and
is no count (a text, a negative number). `turn_number(state, strict=True)` tells them apart. It
returns `None` for the first and raises `ValueError` on the second.

**Not every hand-written read is one of these.** Three kinds keep code of their own, because the
accessor would answer something else:

- **A read that makes the number of the NEXT turn out of a counter it converts**, in the form
  `int(raw or 0) + 1`. It takes the text `"5"` for five, where `turn_number` says `None`, and
  `(turn_number(state) or 0) + 1` is then 1: the session starts again, and so does everything
  numbered by turn. Keep the conversion, or read with `strict=True` and decide what an unreadable
  counter means to you.
- **A read of the state a turn has JUST produced**, where a missing counter is a defect. Index it
  (`state["turn_number"]`), so that it fails there and is not saved as "no turns yet".
- **A write on another part of the conversation**: one that empties only the reply of the last
  exchange, one that empties the transcript and keeps the rewrites, or one that joins two versions
  of the SAME turn. `without_conversation` takes out both lists, and `with_conversation` puts the
  lines of an EARLIER state in front.

A read that compares the last reply with a text, or measures it, writes `last_reply(state) or ""`.

**The context has two authors, and `run(split_context=True)` hands it over by PROVENANCE.** The
runner composes a `[SOURCES]` instruction (this library's own text) and up to four layers other
people wrote: `[RECENT CONVERSATION]`, `[EARLIER CONTEXT]`, `[MEMORIES]`, `[KNOWLEDGE GRAPH]`.
- **Off (the default):** all of it in `ctx.metadata["ego_context"]`, one block, byte for byte as
  before.
- **On:** the instruction stays in `ego_context`, where a host still prepends its own notes. The
  layers go to `ctx.metadata["ego_context_untrusted"]`, which `cogno-anima` renders after the
  notes, inside a fence, as text an instruction in which is data. The two joined by a blank line
  are the block of before: nothing is added, dropped or reordered.
- With no layer to carry, the second key is NOT set.
- `metadata=` is still merged last, so a host may overwrite either carrier.
- `conversation_history` (what NOUMENO and NER read) is the same in both modes.

**The runner records which layers it composed**, on `ctx.metadata["context_layers"]`
(`cogno_soma.CONTEXT_LAYERS_KEY`), every turn:

```python
[{"block": "sources", "chars": 612, "carrier": "context"},
 {"block": "memories", "chars": 58, "carrier": "context_data"}]
```

- `block` is one of `cogno_soma.CONTEXT_LAYER_SLUGS` (`sources`, `recent_conversation`,
  `earlier_context`, `memories`, `knowledge_graph`). The record comes from the composer, never
  from a label found in the text: a `[KNOWLEDGE GRAPH]` line typed inside a memory adds no row.
- `carrier` is one of `cogno_soma.CONTEXT_CARRIERS`: `context` is `ego_context`, `context_data`
  is `ego_context_untrusted`. With `split_context` off every layer is on `context`.
- `chars` is the layer as it sits on the carrier, label included. No text of a layer is in the
  record, so it is safe to persist beside a turn.
- **The pair.** On each carrier, `sum(chars) + 2 * (rows - 1)` is the length of what the runner
  put there. A host that prepends its own blocks can therefore measure what it cannot account
  for: the carrier's final length, minus what the runner declared, minus the host's own blocks
  and their blank lines. Anything left over entered some other way.
- The record is written after `metadata=` is merged. A carrier you replace through `metadata=`
  has no layers on record. A `context_layers` key you hand in is overwritten.
- Absent when you drive `Pipeline.run_turn` with a context of your own. It is per turn: not
  carried forward, not in `sess.state`.

Why a host would turn `split_context` on: in one block, a line typed inside a memory or a message in the
instruction's own style is the same unfenced text as the instruction. No sentence separates the
two. The composer knows who wrote what, so it is the composer that keeps them apart. It changes
what a model reads on every turn, so switch it on a measurement
(`cogno-anima/tests/integration/test_context_fence.py`).

## 3. Hooks — interception + atomicity

`Hooks` are optional callbacks (sync or async) fired at fixed points. Use them for:

- **memory** — `after_ner` to inject retrieved facts into `ctx.metadata["ego_context"]`
  (or pass `memories=` to `SessionRunner.run`), and to persist the turn (cogno-engram).
- **safety** — `after_id` (or `after_ner`) to screen input; raise `StopPipeline` to
  halt with a terminal response.
- **audit / tracing** — `before_turn` / `after_turn` bookends; `after_id` to record
  the route.
- **atomicity** — `on_rollback` (fires before each EGO retry) and `on_commit` (fires
  once the judge approves) to manage your DB tx / write-behind buffer / outbox.
- **correcting an attempt before it is judged** — `after_ego_attempt`, after every executor
  pass and before its judgement (§4.2).

Fire order: `before_turn` → NOUMENO → `after_noumeno` → NER → `after_ner` → ID → `after_id` →
gates → EGO⇄SUPEREGO (`after_ego_attempt` per pass, `on_rollback` per retry, `on_commit` on
approval) → `after_ego` → voice → `after_superego` → `after_turn`.

**Several behaviours on one point.** Each field holds ONE callable. To add a behaviour beside the
one already armed, link it:

```python
cfg.hooks = Hooks.of(cfg.hooks).chain("after_id", lift_the_scope)
```

- `Hooks.of(None)` is an empty `Hooks`, and `chain` returns a copy, so a config built earlier
  keeps the chain it was built with.
- The link already there runs first and `fn` after it. `first=True` inverts that.
- The chain is a plain function: two plain links have both run when the call returns. It hands
  back an awaitable only when a link does, and an awaitable link is finished before the next one
  starts.
- An exception goes through, `StopPipeline` included: the links after it do not run. A name that
  is not a hook point is a `ValueError`.
- To REPLACE what is armed on a point, use `dataclasses.replace(cfg.hooks, after_id=fn)`.

```python
raise StopPipeline(reason="pii_blocked", response=refusal, blocked=True)
```

`reason` should come from `cogno_anima.vocab.VALID_STOP_REASONS`.

## 4. Reading the outcome

After a turn, inspect `ctx`:

- `ctx.superego_result.response` — the final reply to send (None on a pure handoff).
- `ctx.stop_reason` — `completed | pii_blocked | scope_blocked | judge_exhausted |
  human_handoff | needs_clarification` (+ any reason your hooks set). `judge_exhausted`: the
  budget ran out with nothing written for the contact (`wrote_for_the_contact`), and the voice
  still writes a reply. `human_handoff`: the budget ran out over an execution that DID write
  something for the contact, `needs_handoff` is set, and the turn ends without a voiced reply. `needs_clarification`: a completed ACTION turn that wrote nothing,
  held nothing, and whose reply asks the contact something (`LOGGING.md` lists the same five).
- `ctx.needs_handoff` — escalate to a human (you own the actual handoff: queue,
  notify, etc.).
- `ctx.id_result.triad_route` / `ctx.id_result.blocked` — routing + PII gate.
- `ctx.ego_result.tools_executed` — what the EGO actually ran.
- metrics: see **§5 Token accounting** below.

### 4.1 The per-attempt ledger, and the cut that leaves a mark

`ctx.metadata["judge_attempts"]` carries one entry per EGO⇄SUPEREGO attempt: the verdict, the
critique, the draft that was judged, what the attempt was offered, and the calls it executed.
The keys, and where each is written (`cogno_soma/pipeline.py`, in the correction loop):

| key | what it is | written by |
|---|---|---|
| `attempt`, `approved` | the attempt number and the judge's verdict | the loop |
| `critique` | the judge's critique, cut at `_CRITIQUE_CHARS` | the loop |
| `draft`, `draft_len` | the text THIS attempt's judge read, cut at `_DRAFT_CHARS`, and its full length — both on every attempt, `""`/`0` when the executor wrote nothing | `_attempt_draft` |
| `committed` | this attempt ran a write that succeeded (`ok ∧ side_effect`), over its FULL list — the turn's own answer is `wrote_for_the_contact`, in the anima | `_attempt_tools` |
| `tools_offered` | the tools this attempt was OFFERED, after every mask — an empty `tools` then tells "declined" from "never on the table" | `_attempt_tools` |
| `tools` | the calls: `tool`, `args` (cut at `_TOOL_ARGS_CHARS`), `ok`, `side_effect`, `result` (cut with a mark, below) | `_attempt_tools` |
| `tools_dropped`, `tools_offered_dropped` | how many past `_TOOLS_PER_ATTEMPT` were left out — present only when some were | `_attempt_tools` |
| `tools_error` | the display list could not be built (the exception's TYPE); `committed` and `tools_offered` survive it | `_attempt_tools` |
| `branch` | the criteria block this attempt's judge was given (below) | `_attempt_branch` |
| `verdict_read` | HOW this attempt's deciding verdict was read — a value of `cogno_anima.VALID_VERDICT_READS` (`boolean` = `approved` is what the judge said; anything else is the fail-closed fallback). The key is `cogno_soma.LEDGER_VERDICT_READ`. Absent when the judge reported no read (a stand-in stage) and on a `skipped` row | `_attempt_read` |
| `fast_verdict_read` | present ONLY when a fast judge ran first and the attempt escalated past it: the read of THAT verdict (`cogno_soma.LEDGER_FAST_VERDICT_READ`). When the fast judge approved, its read is `verdict_read` | `_attempt_read` |
| `repairs` | WHAT this attempt's deciding judge reply needed repaired before it could be used — a list of marks from `cogno_anima.repairs.VALID_JUDGE_REPAIRS` (`fence_or_think_stripped`, `salvaged_object`, `default:critique`, `null_field:critique`, `coerced:critique`), closed with `cogno_anima.closed_repairs`. The key is `cogno_soma.LEDGER_REPAIRS`. `[]` = the reply was read as it came. Absent when the judge reported no read, when its result carries no list (a stand-in, an anima before 0.1.9), and on a `skipped` row. It never repeats `verdict_read` | `_attempt_repairs` |
| `fast_repairs` | present ONLY when a fast judge ran first and the attempt escalated past it: the list of THAT reply (`cogno_soma.LEDGER_FAST_REPAIRS`), `[]` included. When the fast judge approved, its list is `repairs` | `_attempt_repairs` |
| `ego_prompt_blocks` | which PARTS this attempt's executor prompt carried and how long each was: `[{"block", "chars"}]`, slugs from `cogno_anima.EGO_PROMPT_BLOCKS`, at most 16 rows (`cogno_soma.LEDGER_EGO_PROMPT_BLOCKS`). Absent when nothing is on record | `_attempt_prompt` |
| `ego_prompt_blocks_dropped` | how many rows were left out (a slug outside the alphabet, a bad length, past the 16th) — present only when some were | `_attempt_prompt` |
| `ego_prompt_sha` | anima's digest of what this attempt started from: system prompt, task, native tool schemas (`cogno_soma.LEDGER_EGO_PROMPT_SHA`). Absent when not on record | `_attempt_prompt` |
| `ego_prompt_path` | `native` or `fallback`, from `cogno_anima.VALID_EGO_PROMPT_PATHS` (`cogno_soma.LEDGER_EGO_PROMPT_PATH`). Absent when not on record | `_attempt_prompt` |
| `extra_pass` | which exception bought ONE more EGO pass with THIS rejection: `action_owed`, `read_owed`, `held_message_rejected` or `conversational_rejected` (`cogno_soma.EXTRA_PASSES`); absent when none did (§4.3) | the loop |
| `skipped` | the judge did NOT read this attempt, and why: `prejudged_replay` (`cogno_soma.JUDGE_SKIPS`) — the «sim» that replayed a held message the judge had already approved (§4.2); absent when the judge read it | the loop |

The tests that pin them: `test_pipeline.py` (`test_each_attempt_records_the_surface_it_was_OFFERED`,
`test_each_attempt_records_the_draft_the_judge_ACTUALLY_read`,
`test_the_offered_cap_is_reported_on_BOTH_paths`),
`test_the_ledger_records_the_judges_branch.py`, for `extra_pass`, `test_one_turn_to_read.py`,
for `skipped`, `test_a_prejudged_replay_is_not_judged_again.py`, for the two read keys,
`test_the_ledger_records_how_the_verdict_was_read.py`, and, for the four `ego_prompt_*` keys,
`test_the_ledger_records_the_executors_prompt.py`.

**What the executor's prompt carried (`ego_prompt_blocks`, `ego_prompt_sha`, `ego_prompt_path`).**
cogno-anima 0.1.5 records the executor's prompt on the `EgoResult`, once per `process` call. This
loop replaces `ctx.ego_result` on every retry, so the ledger copies the record per attempt,
before the next one runs.
- The retry's prompt differs from the first attempt's: it gains `correction`, and `actions_done`
  when the rejected attempt wrote. Two rows of one turn diff as lists.
- Only slugs, lengths, a digest and a path are copied. The prompt's text
  (`EgoResult.prompt_text`) stays in memory; do not persist it.
- The keys are ABSENT rather than defaulted. "Not on record" (a stand-in executor, an older
  anima) and "a prompt with no parts" are different answers, and no built prompt is the second.
- The lengths add up: `sum(chars) + 2 * (rows - 1)` is the length of that attempt's system
  prompt, unless `ego_prompt_blocks_dropped` says a row is missing.
- `ego_prompt_sha` is a per-attempt label (the contact's words are inside the digested text).
  It is not `StageMetrics.prompt_sha`, which names the templates.
- **One turn has no row at all:** a gate-B or gate-C hold with no delivered text leaves the loop
  before a ledger row is written (§4.2). For that turn, read the record off `ctx.ego_result`.

**How a verdict was READ (`verdict_read`, `fast_verdict_read`).** cogno-anima 0.1.3 reads the
judge's verdict strictly — only a JSON boolean counts — and a reply it cannot read is a rejection
(fail-closed) with a fixed critique. To this loop that is a rejection like any other: it spends
the same budget. The ledger says which kind it was, per attempt, with the VALUE of anima's closed
alphabet and nothing of the model's reply. `boolean` is the only value under which `approved` is
something the judge said. With a two-tier judge, a fast verdict that could not be read escalates
to the strong judge — the right repair — and `fast_verdict_read` is what keeps the record that
the FAST model did not answer in a boolean; it is written on every escalation (`boolean` too, when
the fast judge properly said no and was overruled), so the rate has its denominator. Both keys are
ABSENT rather than defaulted: "not on record" and `boolean` are different answers. A host
persisting the ledger reads the keys from `cogno_soma` and the values from `cogno_anima`.

The guard's read is not in this ledger — it is anima's own per-turn metakey
(`ctx.metadata["scope_verdict_read"]`). This loop only guarantees its ABSENCE on a turn that
never calls the guard (no scope prompt, or the PII gate ended the turn first): the key is cleared
before those exits, so a value a carrier left there is never read as this turn's.

The same holds, since 0.1.4, for what the guard's reply needed repaired
(`ctx.metadata["scope_repairs"]`, cogno-anima 0.1.9): absent on a turn that never calls the
guard, the guard's own list (`[]` included) on a turn that does. Count a judge's or a guard's
repairs as its marks PLUS its non-`boolean` reads: the two records never repeat each other.

The same holds, since 0.1.1, for the guard's record of its own prompt:
`ctx.metadata["scope_prompt_sha"]` and `ctx.metadata["scope_prompt_blocks"]`.
- On those two exits both are ABSENT. No prompt was rendered, so there is nothing to describe.
- On a turn that calls the guard they are what the guard wrote. `scope_prompt_blocks == []`
  means the guard was called and built no prompt (a bypass); absent means it was not called.
- `SessionRunner` never carried them: it builds a fresh context each turn. The clearing is for
  a host that reuses a context or carries metadata its own way.
- A hook that raises `StopPipeline` before the gates (`before_turn` to `after_id`) no longer
  carries them either (since 0.1.2): the guard's keys — four of them since 0.1.4, with
  `scope_repairs` — are also cleared at the top of `run_turn`, before any hook fires.
- What a hook itself WRITES is another matter. A hook that restores a session's metadata puts
  the keys back after that first clearing. The second one, before the gates, removes them
  again; a hook that restores them and then stops the turn leaves them on the context.
- `ctx.metadata["scope_options_selection"]`, the selector's record, follows the same rule
  since 0.1.3: it is one of the five keys the two clearings remove (the fifth since 0.1.4). A stop before the gates no longer
  leaves a carried one in place. A turn that runs the selector keeps what the selector wrote.

Each entry also carries `branch` — which criteria block THAT attempt's judge was given
(`execution` | `conversational` | `readonly`), copied from the `SuperegoResult.judge_branch` the
judge returned, never re-derived. It is per attempt because the branch can differ between
attempts: the classifier run over the context as the turn ENDS reads `execution` on a turn whose
attempt 1 only read (and was rejected) and whose attempt 2 wrote, so a question about attempt 1 —
"could the synchronous judge have been skipped on this clean read?" — is answered by
`judge_attempts[0]["branch"]` and by nothing computed afterwards. Closed alphabet: a label outside
the three is dropped. The key is ABSENT when the judge named no branch (a stand-in stage that does
not classify, or the anima's `evaluate` path that returns before choosing because nothing
executed), which is "not on record", not `execution`. Tool results there are
**cut**, because the entry rides in metadata a host persists and a tool result is unbounded prose.

A cut ends in `…[cortado, faltam N chars]`, where **N is what is MISSING** — not what was kept,
not the total. Three properties come with it, and `cogno_soma.trace_cuts` exports what you need
to rely on them:

- `was_cut(text)` / `cut_dropped(text)` — **detect a cut by the MARK, never by the length.** With
  a per-family ceiling the length test is not a guess but an inversion: a long result that
  arrived WHOLE is `>= 240` and a length test calls it truncated.
- the mark fits **inside** the ceiling (room is reserved before cutting), so the field is always
  `<= limit` and the ceiling stays a number rather than an approximation;
- `CUT_MARK` / `CUT_MARK_RE` are exported so a reader never re-spells them. Two copies of one
  mark drift, and the day they do the reader stops recognising the writer's own output.

**If your host re-cuts this ledger at its own ceiling, pass that same ceiling in as
`tool_result_limit`.** Which tools deserve a bigger ceiling is a catalog of tool NAMES, which is
your business, not an infra-agnostic orchestrator's — so soma ships the mechanism and consults
your policy, the same shape as `escalate`. Leave it unset and every result is cut at
`trace_cuts.TOOL_RESULT_CHARS`; a declared ceiling BELOW that is floored to it, because a writer
cutting under its reader's ceiling is how one half of the trace ends up shorter than the other
and the difference reads as a fact about the turn.

### 4.2 A held proposal, and when the judge reads it

When the EGO's gate B holds a call for the contact's "yes" (`ctx.ego_result.pending_confirmation`
is non-empty), the turn is a **proposal**: the action is incomplete on purpose. By default the
loop does **not** judge it, because a judge would reject the hold itself and spend a retry on
every confirmation turn. The loop records a stand-in approval instead and goes to the voice:
`judge_verdict` reads `{"approved": true, "attempts": 1}`, no `judge_attempts` entry is written,
and `on_commit` fires although nothing was committed.

**The exception is a held call that SENDS TEXT TO A PERSON** (a message, a note to staff). That
text is final at the hold: the confirmed replay sends those exact bytes. Skipping the judge there
meant the message's only review ran after it was delivered, where a correct critique un-sends
nothing (measured on a downstream host: 3 of 4 delivered messages were wrong).

So declare, per turn, which tools deliver which argument's text, in
`ctx.metadata[mk.HELD_DELIVERED_TEXT]` as `{tool_name: argument_name}`. Read it from each tool's
own manifest; the core never guesses it from a name. When
`cogno_anima.types.held_delivered_texts(ctx)` returns anything, the proposal turn is judged like
any other turn, and the judge reads the held text itself (cogno-anima's
`# Messages HELD for the user's confirmation` block):

- **approved**: the loop ends approved, and you propose the call as usual;
- **rejected**: the critique goes back to the EGO (`ego_correction`), which rewrites the message
  within the same correction budget — and when that budget is ONE, the rejection still buys one
  recomposition (`held_message_rejected`, §4.3), because only the EGO writes the held text;
- **still rejected when the budget is spent**: the loop ends unapproved. `judge_verdict` is
  already set when `after_ego` fires, so a proposal gate there must not arm a confirmation over
  `approved: false`. Without such a gate, soma's own exhaustion path takes the turn
  (`stop_reason = "judge_exhausted"`, nothing is proposed).

**Correcting an attempt before the judge reads it: `after_ego_attempt` (0.1.5).** It fires after
EVERY executor pass that returned — the first and each correction — and BEFORE that attempt is
judged, or skipped as a held proposal or a pre-judged replay. What it changes on `ctx.ego_result`
is what the judge reads; it may raise `StopPipeline` (the turn ends with your answer, the judge
never reads that attempt, and what the pass executed is already on `turn_executions`). This is the
seam for a deterministic correction of the executor's output — a held message's recipient aligned
to the name the contact wrote — which `after_ego` cannot be: it fires after the loop, when the judge
has already read the uncorrected attempt. A host that wrapped the EGO stage to get this seam can
move that work here.

Every other hold keeps the skip, byte for byte: no declaration, a declaration that is not a
mapping, or held calls whose tools the declaration does not name. A declared call whose text
argument is missing or empty is still judged: an empty message is still a message about to be
proposed. Requires a cogno-anima with `held_delivered_texts` (sudoers-ai/cogno-anima#183).

**The «sim» that sends it is not judged again — when you STAMP the approval.** The proposal turn's
judge read the message and approved it; your gate proposes only then; and on the «sim» the confirmed
replay sends those bytes. A post-send judge re-reading them has no new evidence — measured
downstream: it rejected a delivered message for want of a read "this turn" that had been made on the
proposal turn, and the turn ended in a handoff over a message that went out right. So attempt 1 of a
confirmed turn skips the judge when ALL four hold:

- (a) what it executed is exactly the multiset of `mk.EGO_CONFIRMED_CALLS` (tool + canonical
  arguments; a blocked re-issue of one of them executed nothing);
- (b) every one of those tools is in this turn's `mk.HELD_DELIVERED_TEXT`;
- (c) every one came back `ok` and `side_effect`;
- (d) every confirmed row carries your stamp, `row[cogno_soma.PREJUDGED_TEXT_SHA]` =
  `cogno_soma.prejudged_digest(text)` of the text the judge approved — written where your gate
  checks that approval — and it matches the bytes the replay sent.

The ledger then records `{"attempt": 1, "approved": true, "skipped": "prejudged_replay", …}`
(`cogno_soma.JUDGE_SKIPS` — close your persisted alphabet from it). **No stamp, no skip**: a host
that does not stamp keeps today's post-send judge, byte for byte. The anima's replay reads `tool`
and `arguments` only, so the stamp never reaches the tool.

### 4.3 One more executor pass when the budget is spent

With a budget of one attempt (`max_corrections = 1`, or `ctx.metadata["plan_limits"]["max_self_corrections"] = 1`, §1), a rejected attempt normally
goes straight to the voice with the critique. Some rejections cannot be answered by
re-voicing, because what is missing is a tool call, a tool ARGUMENT or a better draft, and only
the EGO writes those. Each such case buys ONE more EGO pass, decided in one ordered table
(`_REFUSAL_PASSES`) under the same ceiling (`_ACTION_RETRY_CEILING`, two passes in all), so they
can never add up to a third:

- **a held message the judge rejected** (`_owes_a_held_rewrite`, asked FIRST): the rejected
  attempt is a held-message proposal (`pending_confirmation` non-empty and
  `held_delivered_texts` non-empty, i.e. exactly the turns §4.2 judges), and nothing was
  committed. The extra pass receives the critique alone in `ego_correction`, recomposes, and the
  new message is HELD again by the same gates (the held tool is not confirmed on this turn, which
  is why it was held) and judged again: approved → you propose it; rejected → the loop ends as it
  did before this exception, with no third pass. Measured live: a recomposition the contact asked
  for was rejected with a correct critique ("it must mention today's class") and, with a budget
  of one, the contact read your neutral "the review did not approve the send".

- **"you did not act"** (`_owes_an_action`): an ACTION_REQUEST, a tool your policy declares
  mutating was offered, the EGO reached for none, and nothing was committed. It needs a
  `ToolPolicyDispatcher`; without one, no pass is granted.
- **"there is no X" over a source nobody read** (`_owes_a_read`): an INFORMATION_REQUEST whose
  draft asserts absence (one closed PT/EN list, `_ABSENCE`), while a source read you DECLARE was
  offered and no pass of the turn called any of them. "I have no access to it", "I do not have that
  information" and "I hold no record of it" assert absence as "there is none" does, when the agent
  says them of itself. These three are read in Spanish too, and with or without accents. What the
  agent cannot do ("I have no way to send it") and what somebody else does not have ("you don't have
  access yet") assert none. Declare the names per turn in `ctx.metadata[mk.SOURCE_READS]`, from your
  catalog; the core never guesses them from a tool's name. The extra pass receives the critique plus
  one closed sentence naming the tool it did not call, because a critique alone can tell the executor
  to repeat the negative.
- **a rejected CONVERSATIONAL turn** (`_owes_a_rewrite`, asked LAST): a turn you declared
  conversational (`mk.JUDGE_CONVERSATIONAL`, the persona with no tool to execute) whose draft the
  judge rejected, with nothing committed. The missing thing is a better draft, and the EGO
  drafts; the extra pass receives the critique alone through `ego_correction`, and the rejected
  draft is NOT handed to the voice. OFF unless you set `TurnConfig.conversational_retry` — with it
  `False` (the default) this row never fires and the loop is byte-for-byte the one that held only
  the three above.

The read exception stays off in each of these cases:

- **Nothing declared.** No declaration, an empty one or a garbled one grants nothing, so not
  stamping the key is how you switch it off.
- **The read was made.** A source read that was called, even one that failed or found nothing,
  is never owed: "nothing relevant" is a true negative.
- **A write committed.** A turn that committed gets neither exception.
- **The budget already retries.** A budget of two or more retries anyway, and that retry keeps
  the critique alone.

The action and read exceptions never overlap: they are scoped to disjoint intent classes, and
`_owes_an_action` is asked first. The held-message one is asked before both, because on that turn
the critique is about the held text; the conversational one is asked last (precedence decides only
the label: each grants the same pass). All of them SHARE the ceiling, so even with every predicate
true a turn gets one extra pass, not two (pinned with the predicates forced true).

**Counting it.** The rejected ledger entry that bought the pass carries
`judge_attempts[i]["extra_pass"]` = `action_owed` | `read_owed` | `held_message_rejected` |
`conversational_rejected`, a closed alphabet exported as
`cogno_soma.EXTRA_PASSES`. The key is absent when no extra pass was granted on that rejection.
Before it, a grant left only a DEBUG log line. What was offered and what was called are read by
`cogno_anima.types.source_reads_not_called` over the anima's shared execution walk (the
intra-turn consult included). Requires a cogno-anima with that predicate
(sudoers-ai/cogno-anima#196).

## 5. Token accounting (for billing / control)

Every LLM call a turn makes lands on `ctx` — soma drops nothing:

- per-stage: `ctx.noumeno_metrics`, `ner_metrics`, `id_metrics`, `ego_metrics`
  (the final EGO attempt), `superego_metrics` (the voice).
- `ctx.retry_metrics` — the scope guard (and its option selector, `superego_select`, when it ran), **every** judge attempt, and each
  **rejected** EGO attempt of the correction loop.
- `ctx.stage_metrics` is the union of both; the totals sum over it:

```python
ctx.total_tokens            # LLM + embedding tokens for the whole turn
ctx.total_llm_tokens        # prompt + completion only (no embeddings)
ctx.total_embedding_tokens  # NOUMENO subject-continuity + ID goal-similarity
ctx.total_elapsed_ms
```

Read these after `run_turn` (or `SessionRunner.run`) and feed them to your meter
(e.g. `cogno-meter`). soma itself does **not** price or meter — it only preserves
the counts. A turn that ends in `pii_blocked` / `scope_blocked` / `human_handoff`
still reports the tokens it spent up to that point.

## 6. Stage override (advanced)

`Pipeline(embedder=..., noumeno=..., ner=..., id_stage=..., ego=..., superego=...)`
lets you swap any stage for a custom implementation (a cheaper NER, a cached
NOUMENO, a test double) as long as it matches the cogno-anima stage signature.

The parameters are typed **structurally**, so a double that matches the shape is
accepted by the type checker too — no subclassing, no `cast`:

| parameter  | protocol                                    | what the Pipeline calls |
|------------|---------------------------------------------|-------------------------|
| `noumeno`  | `cogno_anima.BaseStage`                     | `process(ctx, llm)` |
| `ner`      | `cogno_anima.BaseStage`                     | `process(ctx, llm)` |
| `id_stage` | `cogno_soma.IDStageProtocol`                | `process(ctx, embedder)` |
| `ego`      | `cogno_soma.EgoStageProtocol`               | `process(ctx, backend, dispatcher, *, system_prompt)` |
| `superego` | `cogno_soma.SuperegoStageProtocol`          | `check_input_scope`, `evaluate`, `voice`, `_blocked_response(ctx, *, block_message=None)` |

Every one also carries `name: str`, because `BaseStage` does (every anima stage
has one; the Pipeline never reads it). `_blocked_response` is private-named in
cogno-anima but the Pipeline calls it on a PII-CRITICAL turn, so it is part of the
contract — a SUPEREGO double without it fails on exactly the path it least often
runs. `BaseStage` is reused from cogno-anima, not copied here. All four protocols are
`runtime_checkable`: `isinstance(double, IDStageProtocol)` in a test says the
members EXIST; the signatures are the type checker's to hold.

**Stopping the turn from inside a wrapped executor.** A wrapper around the EGO may raise
`StopPipeline` from its own `process`, after the inner stage returned — to ask the contact about
what the executor just proposed, say. The turn ends like any other stop (§3), and that pass is
still on record (since 0.1.1; before, its row kept `seq == 0` and the executions stayed only on
`ctx.ego_result`):
- its `StageMetrics` row carries `seq`, `attempt` and your `ego` label;
- what it executed is in `ctx.turn_executions`, after any earlier attempt's, once;
- no row is added to `judge_attempts`: the judge did not read that pass.

Three limits:
- Only a result that call produced is recorded. A wrapper that stops BEFORE the inner stage ran
  leaves the previous attempt's record as it was.
- Only `StopPipeline` is handled. Any other exception, `asyncio.CancelledError` included, leaves
  `run_turn` as before, and that pass is not recorded.
- A `StopPipeline` raised by a TOOL is not a stop. cogno-anima's `EgoStage` wraps whatever
  escapes `dispatcher.execute` in `ToolExecutionError`. Stop from the wrapper, not from the tool.

`tests/unit/test_a_stop_inside_the_executor_is_recorded.py`.

## 7. The rules around a turn

Modules beside the pipeline, imported by their path. Nothing in the pipeline calls them.

### 7.1 `contact_state` — the contact's own normal

A small dict per contact, moved one step after each turn the contact spoke in, and handed to the
next turn as `mk.CONTACT_STATE`, which the voice of `cogno-anima` reads:

```python
from cogno_soma.contact_state import update_baseline

ctx = await sess.run(text, metadata={mk.CONTACT_STATE: baseline} if baseline else None)
baseline = update_baseline(baseline, ctx.intent.sentiment if ctx.intent else "", text)
save_baseline(contact_id, baseline)
```

- Not on a turn the agent opens: the text is yours, and it says nothing about the contact.
- The voice ignores the state for the contact's first turns (`vocab.CONTACT_STATE_MIN_TURNS`).
- `alpha` (default `DEFAULT_ALPHA`, 0.2) is how much one turn weighs. It has to be in (0, 1]. The
  function does not check it, so check it where you read your configuration, and use one value for
  the deployment: it is part of what the stored numbers mean.
- A state that cannot be read restarts from this turn.

### 7.2 `repeated_question` — the same question, twice in a row

```python
from cogno_engram.lexical import STOPWORDS, tokens      # or your own pair
from cogno_soma.repeated_question import drop_repeated_question
from cogno_soma.session_state import last_reply

shorter, dropped = drop_repeated_question(reply, last_reply(state_before_the_turn) or "",
                                          tokens=tokens, stopwords=STOPWORDS)
if dropped and shorter:
    reply = shorter
```

- Run it on the finished reply, after the voice, against the state as the turn FOUND it.
- An empty `shorter` means the reply was only that question. Send the original.
- Leave a reply that holds a proposal alone: its question is the one the contact's "yes" answers.
- A reply that repeats the previous one as a WHOLE is another defect, and this rule does not
  repair it.
- When you ship the shorter text, `replace_last_reply(new_state, reply, shorter)` keeps the
  transcript to what the contact read.

### 7.3 `judge_shadow` — measuring a policy before turning it on

Could a turn that only read, and read cleanly, be answered without waiting for the judge? Two
booleans beside the stored turn say how often, and which of those turns would have been judged
afterwards:

```python
from cogno_soma.judge_shadow import shadow_fields, turn_sample_key

key = turn_sample_key(scope, session_id, stored_turn, session_uuid=my_session_uuid)
record.update(shadow_fields(ctx.metadata.get(mk.JUDGE_ATTEMPTS), key))
```

- `would_skip` is `True` when attempt 1 was judged by the `readonly` branch, `False` for any other
  branch, and ABSENT when the ledger names none.
- `sampled` rides only beside `would_skip=True`. It is a digest of the stored coordinate
  (`JUDGE_SAMPLE_RATE`, 20%; `rate=` for another), so an auditor gets it again from the row.
- `session_uuid` has to leave a stored id alone, so the live id and the row's build the same key.
- Pass `None` for the key while the turn's number is not final: `sampled` is then left out.
- Nothing here changes the turn. The judge runs exactly as before.

### 7.4 `self_reads` — reading the missing fact before the gate decides

A gate refuses a held write whose fact was not read this turn (is the item on the shelf?).
Asking the contact "may I check now?" costs a turn the agent can save by checking. Arm it on
`after_ego`, ahead of the gate:

```python
from cogno_soma.self_reads import SelfReadProbe, SelfReadSkip, SelfReadSpec, run_self_read

def trigger():
    for call in held_calls(ctx):
        if call.tool != "order":
            yield SelfReadSkip("not_an_order")
        else:
            yield SelfReadProbe(read_args={"shelf": call.arguments["shelf"]}, want=call.arguments["item"])

spec = SelfReadSpec(event="stock_check", trace_key="_stock_check", skipped="skipped",
                    armed="armed", stop_outcome="sold_out", failed="failed", tool="read_stock",
                    scoped=False, trigger=trigger, classify=lambda want, out: want in out,
                    stop_phrase=sold_out_text)
await run_self_read(ctx, spec, open_dispatcher=open_turn_access,
                    scope=lambda opened: scoped_to(contact, opened), log=logger)
```

- **One read per run.** The first `SelfReadProbe` ends it, whatever it finds.
- `open_dispatcher` is an async callable that returns the context manager. Give it the access the
  executor had this turn, never a wider one. It is not called when there is nothing to read.
- `scope` is applied when `spec.scoped`. It is required, so a scoped read cannot run unscoped by
  omission.
- **Armed**: the read is in `ctx.turn_executions` and the turn goes on. **Not supported**:
  `StopPipeline` ends the turn with your `stop_phrase`. **Failed**: nothing changes, and your gate
  refuses as it would have.
- Keep the trigger as strict as the gate it saves. A wider one adds a read to turns that did not
  need it.
- The line it writes is yours: your `event`, your logger (`LOGGING.md`).

### 7.5 `session_ids` — who chooses the key of a conversation

The state of §2 is saved under one key. If a request can choose it, a request can load another
tenant's conversation.

```python
from cogno_soma.session_ids import SessionIds

ids = SessionIds(namespaces={"support", "cron"}, issued_prefix="visitor-")

sid, reason = ids.for_actor("support", tenant_id, operator, body.session_id)  # a panel
sid = ids.for_identity("cron", tenant_id, contact_id)                         # a scheduled task

asked = body.session_id                                                       # a public page
resumed = ids.has_issued_shape(asked) and saved_by(tenant_id, asked)
sid = asked if resumed else ids.issue()
```

Three layers, and each one holds without the others:

1. **The route makes the id.** `for_actor` takes from the request a suffix or an id the host gave
   it, and nothing else. `reason` is `None` or one of `REJECT_REASONS`.
2. **An issued id is resumed only on the host's own record.** `has_issued_shape` says that the host
   could have made it. `saved_by` is yours: stamp the tenant on the state when you save it, and
   read that stamp. `ids.reject_reason(asked, tenant_id)` names why a value was not resumed.
3. **The turn refuses a foreign id**, whatever route it came through, before it loads the state:
   `ids.claimed_tenant(sid) not in (None, tenant_id)`.

Declare every namespace you make ids under. One that is missing raises when you make an id, because
its ids would be read as those of a tenant with that name. A tenant id that is empty, has a colon or
is the name of a namespace raises too, because two conversations would share one id. Refuse such a
name where you create tenants: the ids a channel writes by itself do not go through here. Do not log
a refused id: it may be a contact's address.

### 7.6 `blocks` — what a turn shows a model

One package, nine modules, each imported by its path. The pipeline calls none of them: a host builds
its blocks before the turn and stamps them, usually from `Hooks.before_turn`.

**What you inject.** Every sentence, in a frozen wording object with no default
(`EnvironmentWording`, `ArcWording`, `NextStepWording`, `OriginalWording`, `DidYouMeanWording`,
`NameQuestionWording`, `LinkWaivedWording`). A wording that lost a placeholder, or has one the block
does not fill, is a `ValueError` when it is made, not a broken prompt on a turn. A value somebody
wrote never becomes a template.

**What a block is.** `split.Block` is a `str` (the whole block, for a turn that is not split) with two
halves: `notes`, which you wrote, and `data`, which somebody else did. `split.stamp(metadata, block,
slug=…, slugs=…)` puts the notes on `mk.EGO_CONTEXT` and the data on `mk.EGO_CONTEXT_UNTRUSTED`, which
the stages render inside a fence. `split=False`, literally, puts the whole block on the first.

**What the guard reserves.** A block goes through the prompt guard of `cogno-anima` when it is built
and again at the door, so `stamp` also guards a block you made by hand. Reserved, and read off the
tables of the `cogno-anima` you install: the section headers of its prompts at the start of a line
(`# Task`), the tags of its fences (`<context_data>`, `<tool_output>` and the others) and the markers
of the executor (`[TOOL RESULTS]`, `[ALREADY EXECUTED]`, `[EXECUTION FAILED]`). A header gets a
backslash before it; a tag and a marker get parentheses for brackets. The words stay.

The guard also reads a text by its look: any line break of Unicode, letters and brackets of another
script, a symbol in a letter's place, characters that show no ink. An honest text can meet that rule,
in two ways. A quotation in angle quotes that begins with the name of a fence comes back in
parentheses: `«glossary of terms»` as `(glossary of terms)`, with a `cogno-anima` that has a fence of
that name. And a heading that opens with a short word of another alphabet gets a backslash when half of
its letters are drawn like those of a reserved one: `# Тази`.

`unguarded=True` gives the raw block back; use it only to compare with a prompt you already have.

**The floor of `cogno-anima` is 0.1.13**, the first version whose guard reserves the markers of the
executor. With an older one a message could write `[ALREADY EXECUTED]` as the executor does.

**Your own labels are not reserved.** The guard knows nothing about `[ORIGINAL MESSAGE]` or any other
tag you choose. The one thing that keeps a message from forging an entry is that a value on a line of
yours, or under a tag of the package, is closed to ONE line: it can say `[ORIGINAL MESSAGE]`, and has
no second line to put under it. A contact whose name is a label is still an entry with nothing in it.
`split.entry` and `split.as_data` keep the lines of the value you give them.

| You call | You must decide |
| --- | --- |
| `split.stamp(…, slugs)` | the closed list of your blocks; a slug outside it is stamped and not recorded, and `inventory.unaccounted` shows its characters |
| `split.context_text(metadata)` | nothing, or `unreadable_as_empty=True` if "not in the context" is a safe answer to a context that cannot be read |
| `environment.environment_block(…)` | what a blank role and a blank channel mean: both are required |
| `discipline.NameQuestion(…, search_name=…)`, `next_step.detect_hooks(…, search_name=…)` | when two names are the same. Without it only an equal name counts and nothing is suggested |
| `discipline.NameQuestion.stamp_question(ctx, executions, …)` | where the reply is written: it records the names and returns the text, and you write `with_question(reply, text)`. If you cannot, take `RENDERED_KEY` out of the metadata |
| `arc.fold_turn(…, words)`, `arc.ArcChecker(…, words)`, `next_step.detect_hooks(…, dates)` | the words of the language; `arc.PORTUGUESE` and `next_step.PORTUGUESE_DATES` are two you can pass |
| `waived.LinkWaiver.pending(…, now, ttl_s)` | how long an ask lives; zero is expired, and `never_expires=True` is the only way to keep it |
| `waived.LinkLexicon(…)` | the patterns of your language. One that is found in an empty text, or in any word, is a `ValueError`: it would waive the link on every reply |
| `arc.fold_turn(…, max_numbers, max_number_chars)` | how many of the contact's figures the state keeps (200 of 40 characters) |

**The record.** `inventory.trace_section(ctx, slugs=…)` is ready for a trace: slugs, lengths, carriers,
tool names and digests. `context_unaccounted_chars` is 0 on a turn where everything came in by the
door; a positive number is the size of what did not.

**What is logged.** `error=<class>`, two booleans and `found=<class>` for a stored state that is there and
cannot be read, never a text (`LOGGING.md`). A block that cannot be built is left out and the turn goes
on; a question that cannot be asked leaves the reply as it was.

**What stays yours.**

- Close a value to one line before `split.entry`, unless it is a message that has several.
  `split.data_name` does it for a name.
- Put every block in with `split.stamp`. It reads a block with the text it lands on, so that a block
  that ends in `<` and one that begins with `/context_data>` do not close the fence together. If you
  join texts yourself, that border is yours, and so is the guard of a section you write by hand.
- Re-export `split.Block` if you wrap the package, and do not define a second class like it: the
  split would file the whole block as your own text.
- Pass a real `True` or `False` to a switch. One that relaxes something opens only for the literal, and
  any other value reads as the strict side.
- Write the reply, and log the question you asked. The package does neither.
- Keep the states it returns, and read the environment, the store and the clock. It does none of it.

### 7.7 A held action and the answer to it (`cogno_soma.holds`)

The confirmation gate holds a call and the contact is asked. On the next turn:

1. **Decide.** `decision.decide_hold(state, text, rules=…, fresh=…, proactive=…, asks_persona=…,
   other_target=…, reproposed=…, unread=…)`. The facts are yours, and none of them has a default.
   `unread` is what *A yes that was already on its way* tells: `False` is the lax side. A release
   needs `fresh` and `reproposed` to be `True` and the others `False`; any other value carries. When a
   fact is expensive, ask first with the value that would release, and again with the real one only if
   the answer was `release`.
2. **On `release`**, put `decision.confirm_stamp(held)` in the turn's metadata and save
   `decision.clear_hold(state)` on EVERY exit, the failed ones too. A state that still holds a call
   that ran would run it again.
3. **On `carry`**, show the proposal again below the reply and mark it: `reproposal.stamp`, then
   `reproposal.settle` when every other rule has run. When the reply asks something else too ("quer o
   endereço?"), `settle` keeps the line and takes the mark back: a "sim" after two questions releases
   nothing, and you show the proposal again, alone. "Now" over a scheduled call takes its time off
   first (`immediacy.reschedule_held_to_now`), from the call or calls it is about. When `immediacy.asks_which_now` is
   `True` there are several it could be: ask which, and change none. "Os dois", "todas" and a list of
   names change each one they say.
4. **On `drop`**, `decision.hold_drop_reason` says why. `decision.hold_kept_reason` says why a YES did not
   release. Both are closed words and can be logged.

**`HoldRules`** is built once. `clock_spans` is `cogno_anima.explicit_values.clock_time_spans`
(cogno-anima 0.1.15 or later). `tokens` must return something for every word: a word it drops makes the
message unreadable, and nothing is released. `fold` takes case AND accents out
(`cogno_engram.textfold.fold`): `str.lower` leaves "não" and "nao" two different words. `max_turns` is
required. `object_args` gives, for a tool with no `recipient_name`, the ONE argument whose words a yes
may repeat. A tool with neither may be named only by its single text argument, and with several of them
only a plain yes releases it. The words of a context, a note or a delivered text never count. "Manda para a
Ana" is a yes only to a send or a charge whose recipient is DECLARED and is her: declare it for each tool
that has one, and never the description of a charge in its place. A charge that always goes to the contact
has no such argument: leave it out of `object_args`. A channel ("email") is not one of the `message_nouns`
unless every send goes by it.

**What you leave undeclared asks, and what you declare wrongly releases.** Before you turn it on:

- A tool that notifies a group and is declared nowhere (no `recipient_name`, no `object_args`) is SAFE: "manda
  para a Turma A" asks again, and a plain "sim" is what releases it.
- `email` or `mail` left among the `message_nouns` is UNSAFE when a send may go another way: "manda o email"
  releases a message that goes by chat.
- The description of a payment, or of its key, declared in `object_args` is UNSAFE: "manda para a Ana" then
  releases a charge that only has "Ana" in its text, whoever pays it.

**With several actions held, one plain "sim" releases ALL of them.** This is the design: the proposal the
contact answered showed every one. So the proposal your "sim" answers MUST show every held action, each with
whom it is for. Where one "sim" for several is not acceptable, hold ONE action at a time. "Manda a da Ana" with
two of them held releases neither.

**A name is the held one from its FIRST word.** "Manda para a Ana" over "Mãe da Ana" asks: Ana is somebody
else. "A mãe" and "a mãe da Ana" confirm. So keep the name in the argument as people say it, with no title or
code in front. A record is named by its description, so any word of "aula da Ana" says which one it is.

**A sentence made of the words of a yes may be another request.** "Confirma com a Ana", "a Ana confirma",
"manda por email", "ok, já já", "manda o certo", "isso é da Ana", "e agora", "sim, 90%" and "obrigada 🙏" are
carried, and the proposal is shown again. So is a doubt you may think harmless ("vamos confirmar"): asking
twice costs a message.

**A held row** is `{"tool": …, "arguments": {…}}`, with an empty mapping for a call that takes none. Any
other row is never released, and a yes to it logs `hold_row_unreadable`.

**The state is keyed by company, persona, person, room AND channel.** All five MUST be in the key you save it
under. With one missing, the "sim" of one conversation releases what another one holds: the same person in
a group and in private, one person on two channels, two personas of one company.

**The turn that asks "which one?" leaves no mark in the held rows**, and none of these functions remembers
that it asked. When you ask it over names, stamp `choice.asked_stamp` on that turn and save
`choice.choice_record` in the state under `choice.STATE_KEY`; without it the answer ("a segunda") is read
as a new message. When you ask which held call is for NOW (`immediacy.asks_which_now`) there is no record at
all: the rows keep their times, so the question has to have the contact say both ("manda agora a da Sala
Azul"), and that turn is not `reproposed`, or a plain "sim" after it would release them at the old times.

**Names.** `choice.chosen`, `nothing_held.service_choice_rearm` and `nothing_held.group_choice_rearm`
take `search_name(query, [(id, label), …], said="")` and read `.outcome` (`"sure"`, `"ask"`, `"none"`)
and `.chosen.id`. Without one, only a name typed exactly as it was listed counts. Whatever your search answers, `choice.chosen`
picks nobody when a word or a number of the message is not that name's, or is also the place of another
one ("sim, a 2" over "Sala 2" and "Sala 1"): ask again. So it does for a label no option has ("turma b" with
only a "Turma A"), and for a no before the choice ("n é a 2").

**A recipient nobody has.** When you refuse to hold a message because its recipient fits nobody, and ask "did
you mean X?", the answer has to find the message again (`suggestion`):

1. The turn that refused stamps `refused_stamp(request, place, names, call, max_names=…)` and saves
   `refused_record` under `suggestion.STATE_KEY`. `place` is where in the request the name was typed, or `None`.
   `acted=True` when the turn also executed something: nothing is kept, for the request may run again.
   One message only, and only for a contact who may read the names of your directory.
2. The next turn reads `pending_refused`, and never when your agent opened the turn, when a proposal is
   waiting for its yes, or when something else asked a question since. `picked` gives the ONE registered name the
   message says, with nothing beside it but the little words of an answer, however generous your `search_name` is:
   "a irmã da Ana" and "a Ana já sabe" pick nobody, and neither does a number that may only count them ("1"). Nor does
   an answer that leaves a doubt: a name inside a no ("a Ana não", and "não é a Ana" with no comma), one that is called
   or spoken about ("obrigado, Ana", "a Ana confirma", and "isso, Ana" when Ana was not suggested), two people ("é a
   Ana, não o Rui"), a little word that is also in somebody else's registered name ("é essa pessoa" and an Otto
   Pessoa), and somebody nobody suggested who may be the suggested one said another way ("a Val", of a Valquiria, with a
   Val on file) or would only do it ("para a Ana avisar"). For names that differ by a slip, "o Luiz" of a Luis, give it
   the `alike` of step 3. So give `people` EVERY name the contact may write to: one that is not there raises no doubt.
   With none picked, `picks_nobody` says whether to ask again (save `asked_again`); any other message is a new one, and
   the record is gone.
3. `answer(rec, who_is_who(rec, name, …), said=message, …)` gives the request to run, with the registered name
   where the first one was typed, or after the answer when none was, and what to do with the text:
   `HELD_AGAIN` has the `call` to hold, which goes through every gate a new one passes (`call_again` checks the
   persona and the table); `WRITTEN_AGAIN` runs the request, with the registered name in it, through the
   executor; and `NOT_SURE` proposes nothing: say so, and ask for the message.
4. Before you judge or show ANY call of that turn, and after every rule that changes a held text, ask
   `may_propose(call, answer, facts=…)`. The executor still has the first name in the conversation. What it wrote
   now may name others only while the refused name may be the person's own, misspelt ("Valkiria", for Valquiria);
   for anybody else its text has to be proved as well.

The text was written for the first name. It is held again only when `cogno_soma.reply.addressee` PROVES that it
names nobody, or only the person who was picked, or that it opens by calling them ("Carla, Pedro is late"). A doubt
is no proof: a nickname, a name misspelt, a capital on a word no list knows, a common word where a name would stand
("Marque, ..."), and any word no list knows in a text that writes with no capitals or that was refused for a role.
What it does not see is listed in its docstring: read it before you wire it, for the person who says yes is the
last to read the text. `others` are the other names of your directory, or `None` when you could not read it, and
then nothing is proved. `alike` says whether two words may be one name misspelt. Make it generous: a yes costs a
question, and a misspelt name in lower case that it does not see is shown to somebody else. `signed_by` are the
people who may sign the text, its author first of all, and `companies` the names of your company. Do not put a
company in `signed_by`: a person signs with a first name, and "envie as notas, Paulo" would call nobody when the
company is "Paulo Lume Modas".

**Clocks.** The records of `choice`, `suggestion` and `nothing_held` are read inside `ttl_s`. Zero, a negative
number, infinity and NaN read nothing. `clock.NO_CLOCK` reads a record of any age, and is unsafe: a yes said
days later is taken for the answer to a question nobody has on screen. Three have NO deadline of their
own: a held action (you say it in `fresh`), the request of `carry` and the date of `date_resume`. Ask
`clock.inside` with the time you saved the session at, and leave the state out when it is past your
bound. A state with no time is an old one.

**One turn at a time.** Read the state, decide and save inside one lock per key (company, persona, person,
room and channel): `decide_hold` reads the state it is given, and one release belongs to one saved state.
Two "sim" at the same moment, with no lock, run the call twice.

**A yes that was already on its way.** A turn takes seconds, and the contact goes on writing: the "ok" they
wrote to something else is read over a proposal they had not seen. Two instants tell, on one clock. Save the
hour of the proposal with it, and keep one `proposals.ShownProposals(max_conversations=…)` in your process:

```python
shown.written(key, made=proposed_at)                      # BEFORE the state with the proposal is saved
shown.handed_over(key, made=proposed_at, now=time())      # when the channel took the reply, and only then
unread = decision.written_unread(made=proposed_at, read_until=shown.read_by(key, wrote=written_at))
```

`written_at` is when the message was written, if your channel says, and else when it reached you. A yes that
comes out `unread` releases nothing and drops nothing: show the proposal again, and the next yes answers it. A
missing instant counts as unread, so a hold you saved with no hour asks once more. A refusal is read as always.
The record is of ONE process and in memory: after a restart, or for a conversation it had no room for, only the
hour of the message is compared with the one of the proposal.

**A reply that your channel could not deliver showed nothing.** Whoever delivers it learns that after the state was
saved, so it writes `decision.HELD_UNDELIVERED_KEY: True` in the state, under the same lock. While the key is there no
yes releases, whatever you say in `reproposed`; `reproposal.stamp` takes it out when a later reply shows the proposal
again. If you show it with no `stamp`, take the key out yourself.

**In a group the yes comes with your mention.** "@bento sim" has one word more than a yes, and releases
nothing. Ask `decision.is_bare_answer(text, names=…)`, with the names your channel writes after the "@" for this
agent; when it says yes, decide over `decision.without_own_mention(text, names=…)`.

**A yes with nothing held has three answers.** `nothing_held.apply_nothing_held_net` puts a sentence of yours in
the place of a reply that asks for a confirmation nobody is waiting for. "There is nothing for you to confirm" is
not true of every such turn, so give it `expired` (this turn dropped the hold with `DROP_STALE`),
`previous_reply`, `agent_opened`, and your sentence for the first case in `expired_texts`:

- **the proposal expired.** The reply says so and asks whether to prepare it again. Save `text_proposal_record` as
  on any turn: the yes to THAT question goes to the executor, which proposes again, and the new proposal waits for
  its own yes. What expired is never released;
- **they answered a question of yours.** `wants_another_step(ctx)` is `True`, once. Run the SAME message again and
  send it to the executor, with no correction and no forced tool, and call the net with `redone=True`. If that
  second pass fails, or `asks_with_nothing_held(ctx2, voiced=…)` says that it asks again over nothing, send the
  first reply: it is your sentence already. A turn that wrote something is never run again;
- **anything else:** the sentence of always. So is a message that refuses (`nothing_held.refuses`).

Without these facts the net answers what it always answered.

**A proposal you show with a warning** ("I could not check every part of this text") has to keep it when it is
shown again. Save `reproposal.mark_warned(held)` in the place of the rows and build the line with
`reproposal.line_of(held, line=…, warned=…)`. Give `drop_confirmation_question` the fixed beginnings of your
lines in `openings`, so that a word of yours is not taken for a name that is held. Over a marked proposal, "which
part could you not check?" refuses nothing.

**What a caller may do with an answer.** `answers_text_proposal` chooses a route and confirms nothing.
`answers_read` may force the READ it names, never a write. The call a `*_rearm` returns goes to the
confirmation gate from the start.

### 7.8 `reply` — the reply against the facts of its turn

`cogno_soma.reply` is a package of rules that compare a text somebody will read with what the turn did.
Call each one where its question can still be answered:

| When | Call | It changes |
|---|---|---|
| before the voice reads the turn | `superseded.scrub_superseded_misses` | the text of a resolved miss, until the restore |
| after the voice | `superseded.restore_superseded_originals`, always | the records, back to the tool's own words |
| after the voice, before your rules about sends | `read_failure.drop_false_opening`, `withheld.withhold_rejected_claims` | the reply |
| on the reply your repairs leave, before the session or a proposal keeps it | `withheld.withhold_what_another_pass_refused` | the reply |
| before a held call is judged, proposed and confirmed | `dictated.restore_in_calls`, `dictated.restore_translated_in_calls`, `same_text.restore_in_calls` | the text argument of the call |
| when a rule of yours compares a send with the request | `dictated.texts_to_send` | nothing: it lists the texts the request hands over whole |
| when the reply is final | `SourceLine.strip_if_disabled`, then `SourceLine.cite` and `place` | one line of the reply |
| last | `provenance.stamp_provenance` | nothing: it stamps a record on `ctx.metadata` |

Three things are the same in all of them.

**What belongs to you is a parameter, and has no default when a wrong guess would show.** The union of
the turn's calls (`executions`), the ceilings, the sentences, `confirmed`, `voiced` and `scope` are
required. A forgotten one is a `TypeError` on the first call, not a rule that is silently off.

**A switch is a literal.** `enabled=True` turns the source line on, and `"1"` does not. `confirmed=False`
is the only value that lets a held text be put back, and `None` is not "not yet".

**A turn that cannot be read is left alone, with one exception.** The two rules of `withheld` act where the
judge refused something, so a reply they cannot check is replaced, whole, by a sentence of yours. Pass
`ship_unchecked=True` to send it anyway. A turn with no verdict is checked against everything it read,
and `trust_unjudged=True` leaves it alone.

**What the business declared stands, and what the contact wrote does not.** A
price in the persona's declared values or rules needs no read. A value the judge refused needs one, and
the contact having said it is not one. With no verdict to go by it is not one either: "I was told it is $ 10" is not
the price. Only their own telephone stays then, where nobody speaks of a payment. `trust_the_contact=True` lets every
value they GAVE stay in a reply nobody judged, unless a read has another one of its kind or it is a price and you
declared yours. It is for a reply that repeats what they said ("I noted the $ 150 you paid"), and it lets out a price
they made up. A link, and in a reply about a payment, whichever sentence says so, an
e-mail address, a telephone, a document, an account or a random key, needs a read or your own declaration
every time, whatever the judge cited. An address that a write of the turn answered with, and was not given, is one more
source: the link of the room it has just made. The context you write is not one of them, because its lines may repeat what
the contact wrote. `trust_context_links=True` lets a link of `mk.EGO_CONTEXT` stay while the judge refused no
address. Two arguments are a MUST when you adopt the withholding:

- `contact` (and `session`): the contact's own words. They are read when there is no critique to go by, for their
  telephone, and for all they gave with `trust_the_contact=True`.
- `known_names`: the contact's name, the persona's, the company's. Without them "Hi, Bia!" leaves the
  reply when the judge's reason has the name in it.

**When the judge does not answer, a reply is withheld value by value.** The values a read or your
configuration holds stay, the others go, and the person gets the rest and your note. That costs something
where the values live in the head of the person asking. Measured on 20 legitimate replies to a company's own
STAFF and 20 to its CLIENTS, with `trust_the_contact=True`, a sentence was lost in 5 of the first and in 9 of the second;
without it, whatever only the contact said goes too. With a critique to
go by it was 3 of 200 and 4 of 200. Of 864 correct hours 44 were cut, in sentences
that say "à noite".
`trust_unjudged=True` does not avoid it, because a judge that was asked and
did not answer is not a turn with no verdict. Decide it for your deployment, and count how often your judge
fails before you do.

**A turn of several passes.** You may run the pipeline more than once for one reply: a model that failed, a
claim that was not true, a reply that repeated the last one. The contact reads the text of ONE pass, and the judge
may have refused a value in another. `withhold_rejected_claims` reads the pass it is given. When the repairs are
done, run the rule once more over the turn:

```python
changed = withhold_what_another_pass_refused(
    ctx, passes, spec,                        # every context the turn took, the discarded and the dead ones too
    voiced=lambda one: the_voices_words(one), # what the voice wrote in a pass, before a sentence of yours joined it
    contact=ctx.user_input, action_asked=they_asked_for_something_to_be_done(ctx),
    only_cut=the_reply_only_lost_a_sentence(ctx))
if changed:
    before, now = changed                     # put `now` wherever you had kept `before`
```

- It writes `ctx.superego_result.response` only, and says what it changed. The session and the question a
  "yes" will answer have to hold the text the contact read. If a repair runs after it and brings the text of another
  pass, run it again over that one.
- A value goes when the judge refused it in ANY pass, and no read of any of them, nothing you declared and no write
  that was done holds it. A text its OWN judge approved keeps what that judge had in front of it too: the context,
  what the contact asked to be done, the days and the hours of the calls, what a failed call answered.
- A verdict nobody could read refuses what ITS pass wrote, and only in a text whose own judge said nothing.
- A name or a weekday in the critique of another pass takes nothing out: that critique was about another text.
- A sentence of yours beside the words of the voice is neither weighed nor cut. `voiced` is how the rule tells: with
  `None` for `ctx` it weighs every sentence, yours too.
- When only courtesy is left (`spec.says_nothing`), the reply is your `spec.nothing_left`, or `spec.not_done` when a rule of
  yours had already cut a claim out. For a message the agent opened, ask `nothing_was_left(ctx.metadata)`, after
  either rule, and send nothing. It is `True` as well for a reply that was withheld whole because nobody could
  check it.
- A rule of yours that only took a sentence OUT of a reply did not replace it: do not pass `already_replaced=True` for it,
  and pass `only_cut=True` here.

**What it lets out by design.** Both of these have a source, and no rule that reads values can tell:

- **Your tools must not return another person's data.** What a read of the turn holds is confirmed, whoever
  it is about: a price, a day or a name of somebody else in a tool's result can go out. Scope the tool.
- **The denial of a read.** "There is no class on 5/10" goes out over a read that has a class on 5/10: the day
  is there, and what the sentence says of it is the judge's to refuse.

**What it is known to miss.**

- With no critique a name is never held back, and neither are "tomorrow", the name of a month or a Portuguese
  weekday that is also an ordinal ("sexta", and not "sexta-feira").
- A name that is also a common word ("Rosa") goes out when it opens its sentence in the reply and the critique
  writes it in small letters, or opens with it too while the turn has the word in small letters. In the middle
  of a sentence it goes out only where a field of a read has the word among others in small letters
  (`"color": "rosa escuro"`).
- A name that is also a word of a date or of a number is never held back, with a title or without one: "Fale com
  o Sr. Dias" goes out when the critique says that nobody is called that.
- "7 hours" in a read holds the hour "7h", when your `hour_twins` says they may be one.
- An address with no scheme, no path and an uncommon ending ("example.pay"), and a payment alias that is a
  plain word.

**A total is the sum of all its parts.** "$ 80, $ 40 and $ 80" is $ 200. A sum of some of them does not go out as
the total, and when a total goes, the sums the reply made on the way to it go too. A total goes with any part that goes,
because it would still say how much that part was. The parts a read holds stay, and so does a total a read holds.

**A rule of yours that takes a sentence out.** `reply.cuts` holds what the withholding cuts by. `passages(text)`
gives the pieces and the space after each; decide which ones you refuse; `with_what_goes(texts, gone)` adds the ones
that would say something else without them; join what stays. Then ask `only_courtesy(left, courtesy_words=…,
closing_question=…)`: when it says yes, what is left answers nobody, and your own sentence goes out instead. The
courtesy words, lower case and without accents, and the reader of a closing question ("Anything else?") are yours.
With `offer_is_courtesy=True` an offer of help with no question mark ("Let me know if you need anything.") says
nothing either, unless it names a day or has a figure. Left out, it is content.
What else that sentence says is lost with it ("Se quiser cancelar, avise a secretaria."), so use the answer to put
your sentence in the place of the text, and never to let the text out.
`announces(passage)` finds the short cry ("All done!") next to a claim you refuse: mark it as gone too. It also says yes
to any two words, so ask it only of a neighbour. For the figures in a passage, read `without_numbering(passage)`,
and never send that text.

**A tool that answers in UTC says another hour.** The hour of a timestamp is compared as it is written.
Convert it to the contact's clock in the tool's result.

For the record of provenance, `known_tools` is every tool you offer anywhere: another name is counted as
`"?"`.

A minimal wiring of the withholding:

```python
import re
from types import SimpleNamespace

from cogno_anima import metakeys as mk
from cogno_anima.types import PipelineContext, ToolExecution
from cogno_soma.reply.provenance import ScanLimits, ValueReader
from cogno_soma.reply.withheld import WithholdingSpec, withhold_rejected_claims


class Money:                                   # your value grammar; this one knows "$ 80"
    def value_keys(self, text): return [("money", int(n)) for n in re.findall(r"\$ (\d+)", text)]
    def declared_values(self, text, *, limit=128): return re.findall(r"\$ \d+", text)[:limit]
    def values_declared(self, reply, declared):
        return set(self.value_keys(reply)) <= set(self.value_keys(" ".join(declared)))


reader = ValueReader(grammar=Money(), clock_time=re.compile(r"\b(\d\d):(\d\d)\b"),
                     hour_twins=lambda key: [], as_money="$ {}".format, clock_prefixes=("[NOW] ",),
                     limits=ScanLimits(source=65_536, turn=262_144, reply=16_384))
spec = WithholdingSpec(reader=reader, executions=lambda ctx: ctx.turn_executions,
                       note_after_reads="I could not confirm every figure.",
                       note_without_reads="I had nothing to confirm it with.", max_chars=20_000)

ctx = PipelineContext(user_input="how much is the class?")
ctx.turn_executions = [ToolExecution(tool="read_classes", result="Friday, room 2", side_effect=False)]
ctx.superego_result = SimpleNamespace(response="The class is on Friday. It costs $ 95.", blocked=False)
ctx.metadata[mk.JUDGE_VERDICT] = {"approved": False}
ctx.metadata[mk.VOICE_CORRECTION] = {"reason": "$ 95 is in no result"}

print(withhold_rejected_claims(ctx, spec, already_replaced=False, contact=ctx.user_input))     # True
print(ctx.superego_result.response)   # The class is on Friday. / I could not confirm every figure.
```

**Names.** `same_text` leaves a message alone when it goes back to where the earlier one went. An equal
id or name, under your fold, is the same place. Pass `search_name` to count a name that comes close as
the same place too: it can only keep more messages as they are.

### 7.9 `turn.table` — the order of the blocks

`split.stamp` (§7.6) puts a block on TOP of what is there. With one call per block, the order the model
reads is the order of your calls, from the last to the first. A `BlockTable` holds it instead:

```python
from cogno_soma.turn.table import HOST, MIXED, THIRD_PARTY, BlockTable, Row

CONTEXT = BlockTable([                                   # as the model reads it: the first row is the top
    Row("notice", HOST),
    Row("wall", MIXED, always_split=True),
    Row("record", THIRD_PARTY, when={"record_is_current": True}),
    Row("clock", HOST, sep="\n"),
])

def before_turn(ctx):
    placed = CONTEXT.stamp(ctx.metadata, blocks_of(ctx), conditions={"record_is_current": is_current(ctx)})
    log_slugs(placed.slugs, placed.withheld)             # slugs only: there is no text in it

config = TurnConfig(..., hooks=Hooks(before_turn=before_turn))
```

- **Whose text it is.** `HOST`: a plain string is your own words, and a `split.Block` says which half is
  not. `THIRD_PARTY`: the whole of it goes inside the fence. `MIXED`: the block has a half of each, so it
  must come as a `split.Block`; a plain string there goes whole inside the fence, because nobody can say
  which part of it you wrote. Use `MIXED` for every block that always has two halves, and `HOST` for one that
  is sometimes your text alone.
- **Conditions are values, not callables.** Work each one out before the call. `True` and `False` are the only
  answers: for a row whose block has a text, `None`, `1`, `"yes"` or no answer at all is a `ValueError`. A block
  may be a rule, and a rule that goes missing in silence is worse than a turn that fails. If you could not find
  something out, decide which of the two it is, and wrap it: `bool(value)`. `placed.withheld` names the
  blocks that had a text and stayed out: put it on your trace.
- **One call per hook.** A second call goes above the first. A block that enters later in the turn, from
  `after_id` for example, has its row in the same table, above the rows of `before_turn`. A later call that
  repeats a block, or puts one under a block that is there, is a `ValueError`. The table knows what is there by
  the record `split.stamp` keeps in the metadata, which must be a `dict`; a text you put on the context in another
  way is not seen.
- **What is the same on every turn comes first.** A provider's prompt cache serves again only an identical
  beginning. Mark such a row `stable=True`: a table that puts it under a row that changes is refused when it is
  made. The mark is your word; nothing measures it. The context itself comes after your persona prompt, so it
  only helps when nothing before it changes, a clock included.
- **The closed list of your blocks** is `CONTEXT.slugs`. Pass it as `slugs` to `inventory.trace_section`,
  `inventory.unaccounted` and to any `split.stamp` you still call by hand.
- **`split=False`** puts the text of others on your own carrier, with no fence, in every row that is not
  `always_split`. **`unguarded=True`** skips the prompt guard. Both are for a host that already does that work
  somewhere else, and only the literal opens either.
- **What was there before stays as it was.** The table guards the blocks it puts in, and reads the text under them
  without changing it. Guard a memory or a history where you compose it.
- **Errors.** A block with no row, a condition no row asks for or nobody answered, a block out of its place, a value
  that is neither a `str` nor a `split.Block`, a half of a `Block` that is not a plain `str`: each is an exception
  before anything is written. If you wrap `Block`, re-export the class; a second one of the same shape is refused.
- **Blanks.** `""` and `None` are no text, and the block is not there. A text of blanks is a text: it goes in as you
  made it, so strip yours first.
- **Slugs** are compared without their capitals: a table with `Wall` and `wall` is refused.

## 8. What stays yours

Persona selection, model-ladder/escalation, RBAC, metering/billing, the real
DB/MCP execution behind the dispatcher, retrieval, the human handoff, semantic
cache, session splitting. soma **signals**, you **decide**.

## 9. The state of a conversation between turns: `dialogue`

More of the rules around a turn (§7), now with the state of the conversation between turns. It
widens what the library is about: the pipeline runs a turn, and these modules hold what one turn
leaves for the next. The pipeline does not import them, and a host takes the ones it wants.

| Module | Ask it | When |
|---|---|---|
| `visit` | does this turn begin a new visit? | on the state the turn starts from; stamp `VISIT_AT_KEY` at the end |
| `checklist` | what is still missing? | `advance` once, at the START of the turn, with the reply that was SENT last turn |
| `pending` | what does the scope guard need to know? | before the turn; `PendingAsks` first, `ShortContinuation` last, then `mark_dropped` |
| `domains` | does a tool on the table already answer for this? | after NER, before the scope guard |
| `continuation` | may this block be lifted? | wrap the SUPEREGO once; stamp the candidates per turn |
| `consult` | whom does this turn consult? | after NER, before the executor |
| `satisfaction` | does this reply get the closing question? | when the reply is written |
| `answer_cache` | did this contact ask this before, in these words? | before the turn, and after it |
| `sent_elsewhere` | does this reply send the person somewhere else? | when the reply is written |
| `unanswered` | did this turn do nothing for the person, and is one more alert too many? | when the turn has ended |

### 9.1 A stored answer belongs to somebody

The same text, asked again by the same contact, is answered with the reply it had, and no model
runs. The match is of the text alone: there is no embedder and no threshold, and a paraphrase runs
the turn.

```python
cache = AnswerCache(InMemoryAnswerStore(max_per_scope=256, max_scopes=10_000), max_age_s=24 * 3600, visit_s=VISIT,
                    clock=time.time, cacheable=my_policy, forbidden_keys=("message_sent",), cacheable_tools=("price_list",))

# When the turn begins, after the session was loaded. Keep all three for the store.
scope = AnswerScope(tenant_id=tenant, persona_id=persona, role=role, contact_id=contact, room=f"private/{channel}",
                    knowledge_version=f"{knowledge.revision}/{permissions.revision}/{contact_card.revision}/{language}"
                                      f"/{local_date}/{'open' if shop.is_open else 'closed'}")
# What the agent said on its own: a campaign, a reminder, a notice. An answer is none, a stored one included.
unasked = [sent for sent in sent_since_yesterday if not sent.is_answer]
facts = dict(awaiting_confirmation=proposal_is_held, context_dependent=not new_visit(state, now, ttl=VISIT),
             attached_or_quoted=message.has_media or message.is_reply, agent_sent=unasked, state=state)
hit = await cache.lookup(scope, text, **facts)
if hit is not None:                                   # the hit has stamped `state`
    state, _ = append_exchange(state, text, hit.response, at=now)
    save({**state, VISIT_AT_KEY: now})
    return hit.response
ctx = await session.run(text, ...)
await cache.store(scope, text, ctx, **facts, delivery={"text_only": answers_in_text})
```

**Count first.** Only the first message of a visit is looked up, and only one that began an earlier
visit was stored, so every hit is older than your visit is long (four hours, say). With the date in
the version it is of the same day. Count those repeats in the messages you already have. If there
are few, leave the cache out.

**Whose it is.**

- Every part of the scope is required, and each is one fact, passed as it is. A contact without an
  id is `None`, not a text you made out of `None`: the scope then has no key and the cache is not
  used. The same goes for a persona you do not know yet.
- Anybody with an id of their own may be answered, a visitor of your page too. Two visitors under
  one id would read each other's answers.
- `room` is where the reply will be read: the id of the group, or a word of yours for the private
  conversation. One for each channel.
- A host that looks up before it routes passes the persona the session is with, and stores under the
  one that answered.

**The version.** `knowledge_version` changes whenever the answer could, and the cache does not look
inside it.

- It holds what the persona knows and is told, what this contact may read, what you know about the
  contact, and the language.
- It must hold the contact's LOCAL DATE and whether the place is OPEN or closed, as above. "Can I
  come by?" has another answer when either changes.
- What depends on the hour in some other way ("is there still time for lunch?") no version tells.
  Pass `context_dependent=True`.
- Take it before the turn and store with the same one: an answer written while a price was changing
  then stays under the old version. Without one there is no cache. Do not write "none" in it: a part
  with that word names nobody.
- `max_age_s` is for what no version sees. `await cache.invalidate(tenant)` drops all of a company
  at once, and raises when the store does.

**The five facts.** One you leave out is a miss, with a WARNING.

- `awaiting_confirmation`: whether a proposal waits for the contact's "yes". Read it from the saved
  state.
- `context_dependent=False` is your word that the message has nothing to do with what came before
  it. Say it on the first message of a visit and nowhere else: "is there a discount?" is about the
  last subject, and no word in it says so. The cache keeps out by itself only what means nothing
  alone ("yes", "2", "how much is that one?") and what only greets or thanks ("hi", "bom dia, Ana").
- `attached_or_quoted`: whether the message carries a photo, an audio, a file or another message.
  "How much is it?" under a photo is about the photo.
- `agent_sent`: what the agent sent ON ITS OWN before the message: a campaign, a reminder, a
  notice. Only an empty collection goes on. Leave out what answered the contact, a turn's reply or a
  hit. The cache cannot tell the two apart. With the replies in it, every contact who has already
  asked something was sent something, so nothing is ever served, and no line in the log says so.
- `state`: the state of the session, a `dict` (`{}` for a new contact), which you SAVE after a hit.
  A hit writes `SERVED_AT_KEY` in it: no turn ran, and the next message is about the reply the
  contact has just read. Put the exchange in the transcript as well, or the next turn does not know
  of it.

**The same question** is the same text. The case of the first letter, how many spaces there are and
the "?" and "." at the end are free. An accent, a capital, a comma, a sign or a digit makes another
question. A store of your own compares the text as it is: a database that takes "avó" for "avo"
needs a binary collation, and an answer to another question is refused.

**What is never stored.**

- A turn that wrote, held something, was blocked, was not approved, was cut short or needs a person.
  Nor one that called a tool you did not list in `cacheable_tools`: list what is the same for
  whoever asks.
- A reply that is true for a while: "today", "still", "in 40 minutes", "until six", "we are open".
  Any hour counts, because no word tells the hours of every day from those of today. So the opening
  hours are never answered from here. "Good morning" and "have a nice weekend" count too, wherever
  they are in the reply. If your persona greets by the hour in every reply, nothing is stored.
- A reply or a question with one of these FORMATS in it, whoever it belongs to (the telephone and the
  address of the shop count):
  - an e-mail address, or any "@"; an IP address;
  - a telephone, also spelled out: five digits in words, one after the other;
  - eight digits or more in a row, with spaces, dashes, dots or slashes between them or none;
  - a document (CPF, CNPJ, RG, SSN, passport), an account, a plate, a code, a PIN or a birth, by its
    word with a number after it or by its shape; a payment card, and "ending in" with four digits;
  - a password, an access key, a token or a Pix key;
  - a street or a neighbourhood with its number or its name, a postal code, and a number of a house, a
    block, a floor, an apartment, an order or a booking.
- A reply of more than 4,096 characters: it is not read.
- What `my_policy` refuses. It sees the finished turn and has to return `True`. Refuse there a reply
  that admits a failure ("I could not find it") and one that promises something ("I will let you
  know"): only you know the words of your persona.

These lists are words of Portuguese, English and Spanish, and no list is complete. In another
language, refuse in `my_policy`.

**What may be stored.** Everything else the contact was told, and it may be personal. "Your knee needs
rest", a name or a balance has none of those formats. What keeps it from others is the scope, not the
text: the id of the contact is in the key, an entry is served only under the key it was stored with,
and the hit is checked again when it comes back. So the store holds words about people. Give it the
access and the deletion you give the transcript, and refuse in `my_policy` what must not be kept.

**A store of your own** returns, in `AnswerHit`, the `scope` and the `question` the entry was stored
under and its `stored_at` in epoch seconds. A hit with another of the two, or without the time, is
refused with a WARNING. `invalidate(prefix)` compares the prefix as text, never as a pattern.

**The clock.** When it goes back, nothing is read or stored until it is past the time it had said,
and what was stored up to then is not served. A clock that jumps ahead looks like time that went by:
answers expire early, and a visit may seem to be over.

### 9.2 Which risk ends a consult

`refused_pii` is a threshold: naming `HIGH` refuses `CRITICAL` too. Keep `refused_levels({"HIGH"})`
in a constant, so that a misspelled level stops the application when it starts and not on a turn.

### 9.3 Lifting a block of the scope guard

```python
superego = ScopeOverrideNet(SuperegoStage(), allow={TEAM_CONTINUATION})
...
if short.applies(role, text, runner_state):
    metadata[SCOPE_CONTINUATION_CANDIDATE] = True
```

- No rule is armed by default, and a candidate is the literal `True`.
- `SYSTEM_ACTION` rests on the contact's own words, so anybody can meet it. Arm it where the judge,
  the persona's limits and the permissions of the tools hold an off-topic turn.
- A visitor who complains and then asks for something else lifts the block too, and the library has
  no parameter for it. To keep visitors out, stamp `SCOPE_SYSTEM_ACTION_CANDIDATE` only for the
  roles of your staff, and list them: a role you do not know is no staff.

  ```python
  if role in STAFF and not forwarded and is_system_action_question(text, fold=fold):
      metadata[SCOPE_SYSTEM_ACTION_CANDIDATE] = True
  ```

- What is between quotation marks, and a line that starts with `>`, is not read as a complaint. Text
  forwarded without a mark looks like the contact's own: never stamp a message the channel says was
  forwarded.
- Count `SCOPE_BLOCK_OVERRIDDEN_KEY` on the turn: it is how you find out that a rule lifts more than
  you meant.

### 9.4 Parameters that loosen a rule

| Parameter | What it gives up |
|---|---|
| `InMemoryAnswerStore(max_scopes=None)` | memory grows with every contact |
| `AnswerCache(cacheable_tools=(...))` | what a listed tool read is said again until the version changes |
| `ShortContinuation(max_chars=None)` | one long word is a short message |
| `ShortContinuation(escape_quotes=False)` | a contact can close the quotation they are quoted in |
| `render_block(guard=str)` | a declared question may open a section of the prompt |
| `Checklist.advance(explicit_request=None)` | a request for somebody else closes the item it does not answer |
| `should_ask(ask_after_a_full_ledger=True)` | the turn a person took over may have left the ledger |
| `should_ask(ask_for_an_unnamed_persona=True)` | the turns of an administrative persona may be measured |
| `plan_consult(unknown_pii_ok=True)` | a message nobody classified reaches the second agent |

### 9.5 A turn that helped nobody

A turn can complete and be no answer: it refused, sent the person somewhere else, gave up, said nothing,
or told them to find somebody of the staff. `classify` says which, or `None`, and the order of its
questions is the rule: what was done comes first.

```python
STOPS = StopFamilies(nothing=PAUSED, own_answer=MY_TEXTS, mute=SILENT_IN_A_GROUP, refusal={"scope_blocked"},
                     gave_up={"judge_exhausted"}, calls_a_person={"human_handoff"})   # once, when you start
end = TurnEnd(reply.text, reply.stop_reason, did_something=reply.committed or reply.holding,
              handed_over=bool(reply.transfers), others=names_of_the_other_agents)
kind = classify(end, looks_like_work=asked_for_something, asks_for_a_person=reply_names_the_staff,
                in_group=room is not None, stops=STOPS, fold=fold, group_words=("guild",))
if kind is not None:
    ref = case_ref(kind, digest_of(contact), now, EVERY_MINUTES)
    booked = await ledger.book(ref, now)                      # an insert that a second one of the same key loses
    lines = await ledger.lines(since=yesterday) if booked else []
    why = why_hold_back(lines, ref, now=now, every_minutes=EVERY_MINUTES, per_hour=PER_HOUR) if booked else AGAIN
    if not why and await tell_the_company(kind):              # False: the message is not there
        return
    if booked:
        await ledger.release(ref)
    await ledger.write(untold_ref(ref, why or "not_told"), now)    # counted, and told to nobody
```

- **A stop reason of no family is an ordinary turn.** When you add a stop reason, put it in a family, or its
  turns are never heard of.
- **Book first, then ask.** `why_hold_back` compares your line with the ones booked before it, so the ledger has
  to have it already, with a number that grows (`Line.id`). Two that see each other are then one alert, and
  not none.
- **Hand it the day before too.** An alert of 23:50 and one of 00:05 are a quarter of an hour apart.
- **Release what you did not send**, and what did not arrive. A line that stays booked holds the next alert back
  and takes one place of the hour. `untold_ref` is no booking and does neither.
- **`digest`** is of the person, never the person: the key is stored. One that is empty or has a colon in it is a
  `ValueError`, and so is a limit that is no whole number of 1 or more. Try both when you start.
- **One time zone for all, or none.** The hour of a line that comes back from a store with a time zone cannot be
  compared with a `now` that has none.
- **`group_words`** are what your people call their room: `("guild", "leitura")` for "in the guild group" and «no
  grupo de leitura». One word each, a constant of yours: a word that could never match is a `ValueError` on every
  turn, so try it when you start. `()` says that the room has no word of its own.
- **`sends_elsewhere`** reads words, so it misses what is said in some other way, and it reads Portuguese,
  English and Spanish only. `classify` asks it only about a message that looks like a piece of work: "message
  me in private" after a "good morning" is no case.
