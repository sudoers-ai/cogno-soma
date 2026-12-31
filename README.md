# cogno-soma

[![PyPI version](https://img.shields.io/pypi/v/cogno-soma)](https://pypi.org/project/cogno-soma/)
[![Downloads/month](https://img.shields.io/pypi/dm/cogno-soma)](https://pypi.org/project/cogno-soma/)
[![License](https://img.shields.io/pypi/l/cogno-soma)](https://github.com/sudoers-ai/cogno-soma/blob/main/LICENSE)

> ⭐ **Using this library?** A star is how other builders find it —
> and issues and PRs are genuinely welcome.
> Want to see the whole organism running? Try the live Cogno on
> WhatsApp, or explore the ecosystem: https://github.com/sudoers-ai

**The reference orchestrator for the Cogno cognitive pipeline.**

`cogno-anima` ships the cognitive *stages* (NOUMENO → NER → ID → EGO ⇄ SUPEREGO →
Drift) as decoupled pieces — but deliberately **not** the glue that runs them
end-to-end. `cogno-soma` is that glue, promoted to a shippable, infra-agnostic lib:
the control flow, the EGO⇄SUPEREGO correction loop, the PII/scope/handoff gates, an
**interception seam** (`Hooks` / `StopPipeline`) and **atomicity** callbacks.

It is the keystone that imports the stages and wires them. Since the release after 0.1.7 its
charter is wider: beside the orchestrator it also owns the **rules around a turn** that every
host would otherwise write again ([below](#the-rules-around-a-turn)), as modules the host calls
when it wants them. The host still injects the backends, the tool dispatcher and the persona's
prompts; soma never touches a DB, an MCP client, billing, or a persona store.

```
NOUMENO → NER → ID → [PII gate] → [scope gate] → EGO ⇄ SUPEREGO(judge) → SUPEREGO(voice)
```

## See it run — a complete agent in 15 minutes

The SECRETARY demo in
[`cogno-praxis`](https://github.com/sudoers-ai/cogno-praxis#quickstart--a-complete-agent-in-15-minutes)
is soma doing its job end-to-end: the full cognitive loop over local Ollama,
with a real scheduling vertical served as an MCP subprocess and the cognition
visible stage by stage (`--trace`). Free, offline, any language in:

```bash
git clone https://github.com/sudoers-ai/cogno-praxis && cd cogno-praxis
python examples/secretary_demo.py --trace     # full install chain in the praxis README
```

## Install

```bash
pip install cogno-soma          # pulls cogno-anima + cogno-synapse
```

> On 2026-11-06 PyPI has this tree's release (`cogno-soma` 0.1.5) and `cogno-anima` 0.1.14,
> which satisfies `cogno-anima>=0.1.13` (`pyproject.toml`). The chain CI tests is the git one, at
> the SHAs it pins (`cogno-homeo`, then `cogno-synapse`, then `cogno-engram`, then
> `cogno-anima`; see `.github/workflows/ci.yml`), and `cogno-engram` on PyPI (0.1.1, July) is
> older than that pin. `cogno-engram` is in the chain because the anima's "did you mean…?"
> selector reads its tokenizer, and fails closed without it (#57).

## Quick start — one turn

```python
from cogno_soma import Pipeline, TurnConfig
from cogno_anima.types import PipelineContext
from cogno_synapse import OllamaBackend, OllamaEmbedder

gen = OllamaBackend(model="mistral:latest")        # NOUMENO/NER/scope/judge (JSON)
embedder = OllamaEmbedder(model="nomic-embed-text:latest")

pipe = Pipeline(prompts_dir=PROMPTS_DIR, embedder=embedder)
cfg = TurnConfig(
    gen_backend=gen, ego_backend=gen,
    ego_prompt=persona_system, scope_prompt=persona_scope,
    limits_prompt=persona_limits, voice_prompt=persona_voice,
)

ctx = PipelineContext(user_input="What's my balance?")
ctx = await pipe.run_turn(ctx, cfg, dispatcher=my_dispatcher)
print(ctx.superego_result.response)     # the final, voiced reply
```

The four prompt strings come from the host (e.g. resolved via
[`cogno-persona`](https://github.com/sudoers-ai/cogno-persona)'s `PersonaSelector`).
soma is **prompt-agnostic** — it does not depend on a persona store.

`TurnConfig` carries the rest of the wiring, all optional (`cogno_soma/config.py`): a
`voice_backend` (default: `ego_backend`); a model per JSON stage (`noumeno_backend`,
`ner_backend`, `scope_backend`, `judge_backend`, each defaulting to `gen_backend`); a
two-tier judge (`judge_fast_backend` screens every attempt, and only what it does not approve
goes to the strong judge); the correction budget `max_corrections` (EGO attempts per turn, default 2; a non-zero
`ctx.metadata["plan_limits"]["max_self_corrections"]` overrides it for that turn; never below 1);
an `escalate` policy consulted for the EGO's backend after the ID; the PII-block reply `block_message`; and
`tool_result_limit`. The table is in `docs/HOST_INTEGRATION.md` §1.

## Multi-turn sessions

`run_turn` is single-turn and **stateless** (every cross-turn signal rides in
`ctx.metadata["id_state"]`). `SessionRunner` threads that state — `id_state`,
conversation history, NER carry-over — across a session, and is itself a thin,
**serializable** holder so a multi-worker host reconstructs it per request:

```python
from cogno_soma import SessionRunner

sess = SessionRunner(pipe, cfg, dispatcher_factory=build_dispatcher,
                     persona_id="FINANCE", state=load_state(session_id))

ctx = await sess.run("What's my balance?", memories=retrieved_facts)
save_state(session_id, sess.state)      # persist the snapshot for the next request
```

Only the current time-burst of the transcript reaches the model verbatim: at most
`CONTEXT_WINDOW_EXCHANGES` (6) exchanges, none older than `CONTEXT_WINDOW_GAP_SECONDS` (4 h)
before the turn. Both are exported from `cogno_soma` and are the defaults of
`SessionRunner(max_history=, burst_gap_seconds=)`, so a host that writes rows into the
transcript itself reads them instead of copying the numbers (#56; `docs/HOST_INTEGRATION.md` §2).

Between turns, `cogno_soma.session_state` answers questions about that saved dict without a runner
(`transcript_rows`, `contact_lines`, `last_reply`, `turn_number`, `id_state`) and makes the few
writes a host needs on it (`replace_last_reply`, `append_exchange`, `without_conversation` /
`with_conversation`). A missing or damaged state reads as "nothing there"
(`docs/HOST_INTEGRATION.md` §2).

`run(..., split_context=True)` hands the composed context over by PROVENANCE, on two carriers.
`ego_context` keeps the `[SOURCES]` instruction (this library's own text). `ego_context_untrusted`
gets the layers other people wrote: the conversation, the earlier-session summary, the memories and
the graph facts. `cogno-anima` renders that second carrier inside a fence. Off by default: one
block, byte for byte as before (`docs/HOST_INTEGRATION.md` §2).

Either way, the runner records which layers it composed on `ctx.metadata["context_layers"]`:
slug, length and carrier per layer, never the text. The per-attempt ledger
(`ctx.metadata["judge_attempts"]`) carries what each attempt's executor prompt held, as
`ego_prompt_blocks`, `ego_prompt_sha` and `ego_prompt_path` (`docs/HOST_INTEGRATION.md` §2, §4.1).

## Hooks — the interception seam

Memory injection, safety screens, auditing and atomicity plug in as optional
`Hooks` fired around the stages (mirroring the parent's `InterceptorChain`). A
hook may be sync or async, may mutate the context, or raise `StopPipeline` to halt
the turn with a terminal response:

```python
from cogno_soma import Hooks, StopPipeline

async def inject_memory(ctx):
    ctx.metadata["ego_context"] = await store.retrieve(ctx.user_input)

def crisis_screen(ctx):
    if is_crisis(ctx.noumeno.rewritten):
        raise StopPipeline(reason="human_handoff", response=CRISIS_MESSAGE, blocked=True)

cfg = TurnConfig(..., hooks=Hooks(
    after_ner=inject_memory,
    after_id=crisis_screen,
    on_rollback=lambda ctx: tx.rollback(),   # before each EGO retry
    on_commit=lambda ctx: outbox.flush(),    # once the judge approves
))
```

A point holds one callable. `Hooks.of(cfg.hooks).chain("after_id", fn)` links another one behind
it (`first=True`: ahead of it) and returns a copy; the rules are in `docs/HOST_INTEGRATION.md` §3.

Fire order: `before_turn` → NOUMENO → `after_noumeno` → NER → `after_ner` → ID →
`after_id` → gates → EGO⇄SUPEREGO (`after_ego_attempt` after each executor pass and before
its judgement, `on_rollback` per retry, `on_commit` on approval) → `after_ego` → voice →
`after_superego` → `after_turn`.

A **proposal** turn (the EGO held a call for the contact's "yes") skips the judge, because
the action is incomplete on purpose. The exception is a held call that sends text to a
person, which the host declares in `mk.HELD_DELIVERED_TEXT`: that text is final at the hold,
so the turn is judged and rewritten like any other before it can be proposed (on a budget of one,
a rejected held message still gets ONE recomposition, `extra_pass: held_message_rejected`) — and the «sim»
that replays it is not judged a second time when the host stamps that approval in the confirmed
row (`PREJUDGED_TEXT_SHA`; the ledger row says `skipped: prejudged_replay`; #55). See
`docs/HOST_INTEGRATION.md` §4.2.

## When the guard refuses, and when the budget is spent

- **A refusal the selector proves false is let through (#57).** When the host injects BOTH
  `TurnConfig.scope_selector_backend` and `TurnConfig.scope_options` (a closed list it builds per
  turn), a turn the scope guard BLOCKED gets one strict call to
  `cogno_anima.stages.scope_options`. A `covered` pick means the refusal was false and the turn
  goes on to the EGO and the voice. Any other outcome keeps the refusal byte for byte, and the
  record on `mk.SCOPE_OPTIONS_SELECTION` is the host's to turn into its closed question. The call
  has its own ledger line, `superego_select`, in `ctx.retry_metrics`. Without both fields the
  selector is never called (`docs/HOST_INTEGRATION.md` §1).
- **Some rejections buy ONE more EGO pass (#54).** With the correction budget spent, re-voicing
  cannot supply a missing tool call or a better draft, so an ordered table (`_REFUSAL_PASSES`)
  grants one more executor pass for `_owes_an_action` ("you did not act"), `_owes_a_read` ("there
  is no X" over a source read the host declared in `mk.SOURCE_READS` and nobody called) or
  `_owes_a_rewrite` (a rejected CONVERSATIONAL turn, OFF unless `TurnConfig.conversational_retry`),
  under one shared ceiling (`_ACTION_RETRY_CEILING`, two passes in all). The rejected ledger entry
  that bought it says which, `extra_pass` = `action_owed` | `read_owed` | `held_message_rejected` |
  `conversational_rejected` (`cogno_soma.EXTRA_PASSES`). No declaration, no read pass
  (`docs/HOST_INTEGRATION.md` §4.3).

## The rules around a turn

What a host does before a turn, after it or at one of its hooks, that is not a stage and not a
product decision either. Each rule is a module you import by its path, and nothing in the pipeline
calls it: a host that does not want one does not import it. What belongs to the application comes in as
a parameter. None of them reads the environment, a store or a clock, and only `self_reads` does
any I/O, through the dispatcher you open for it.

| module | the rule | what you bring |
|---|---|---|
| `cogno_soma.contact_state` | the contact's emotional neutral, a moving average per contact, so the voice reads a turn as a delta against that contact's own normal | where the state is kept; `alpha`, if not 0.2 |
| `cogno_soma.repeated_question` | a question the agent already asked in its previous reply is dropped from this one | the tokenizer and the stop words your deployment ranks text with |
| `cogno_soma.judge_shadow` | what a "do not judge a clean read before replying" policy would have done to this turn, recorded beside it; the judge runs as before | the function that names the session as your store does |
| `cogno_soma.self_reads` | a held write is about to be refused because its fact was not read this turn: read it now, once, and let the gate decide on the read | how to open the turn's own dispatcher, how to narrow it to the contact, and what to read |
| `cogno_soma.holds` | what a held action does with the next message: release it, keep it open or drop it; a yes written before the proposal was shown; and the short answers around it ("now", "the second one", a yes with nothing held, or over a proposal that expired) | what your tools declare (`CallFacts`), your name comparison, your clock and your sentences |
| `cogno_soma.session_ids` | the id of a session is made by the host and never chosen by a request: how each id is made, which tenant one declares, why a request's value was not used | your namespaces, declared once |
| `cogno_soma.turn.table` | which block of the context comes first, whose text it is and when it is there, in one table | the names, the order, the texts, and the answers to the conditions |
| `cogno_soma.reply.provenance` | where each value of the reply came from, as kinds and counts, live or from a stored trace | the value grammar, the clock and hour patterns, the scan ceilings |
| `cogno_soma.reply.withheld` | a value, a link or a name the judge contested, and nothing the turn read or you declared confirms, leaves the reply, with the sentences that refer back to it; so does a value it refused in another pass of the same turn | the two notes, the ceiling, the union of the turn's calls; for the turn, every pass it took and what the voice wrote in each |
| `cogno_soma.reply.cuts` | where a reply may be cut, and which sentences go with the one you take out, for a rule of your own | which sentences you refuse, your words of courtesy, how you read a closing question, whether an offer of help says anything |
| `cogno_soma.reply.superseded` | a miss that a later call resolved is not voiced | how your tool writes and reads its miss |
| `cogno_soma.reply.source_line` | a reply that read one document says which | the labels, the title rule, the facts of your guards |
| `cogno_soma.reply.read_failure` | a false "I could not read it" leaves the head of the reply | what such an opening names |
| `cogno_soma.reply.pii_send` | a request to send, stopped for its personal data, is recognised | the tools that send, and the words of a send |
| `cogno_soma.reply.dictated`, `.same_text` | a held message goes out in its author's words; and which texts a request hands over whole, to be sent as they are | what each tool declares about the text it delivers |
| `cogno_soma.reply.addressee` | whom the text of a held message speaks to: a text that calls one person is not shown as a message to another | the names in play, and whether two words may be the same name misspelt |
| `cogno_soma.reply.entity_focus` | which record the conversation is about | the tools that touch one, and the keys of their result |

How to wire each one: `docs/HOST_INTEGRATION.md` §7.

A message that waits for the contact's yes can still be put right. The author typed the text, and the
model wrote it back with a word changed:

```python
import difflib
from types import SimpleNamespace

from cogno_soma.reply.dictated import HeldText, restore_in_calls


class Facts:                                  # what each of your tools declares
    def delivered_text(self, tool): return "message" if tool == "post_note" else ""
    def third_party(self, tool): return tool == "post_note"
    def recipient_name(self, tool): return ""


def word_diff(a, b):
    matcher = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    return matcher.ratio(), [op for op in matcher.get_opcodes() if op[0] != "equal"]


rules = HeldText(facts=Facts(), host_composed=(), word_diff=word_diff, urls_in=lambda text: [],
                 fold=lambda text, **steps: (text or "").casefold().strip())
said = "Manda no grupo este recado:\nO forno abre na sexta às nove, tragam as peças secas."
held = SimpleNamespace(tool="post_note", arguments={
    "message": "O forno abrirá na sexta às nove, tragam as peças secas."})

print(restore_in_calls([held], said, rules=rules, confirmed=False, sender_label=""))   # ['post_note']
print(held.arguments["message"])        # O forno abre na sexta às nove, tragam as peças secas.
```

`confirmed` has no default. After the yes, the text the contact read is the text that goes out.

### The blocks of the context

`cogno_soma.blocks` builds what a host prepends to the context of a turn, and records what went in.
A block knows which half of it the host wrote and which half somebody else did, and `stamp` sends
each half to its own carrier: the notes to `mk.EGO_CONTEXT`, the data inside the fence of
`mk.EGO_CONTEXT_UNTRUSTED`. Every sentence is yours, as a wording object.

```python
from cogno_soma.blocks import inventory, original, split

SLUGS = frozenset({"original"})          # the closed list of the blocks you stamp
WORDING = original.OriginalWording(
    tag="ORIGINAL MESSAGE",
    shown="What the contact wrote: «{message}».",
    by_reference="What the contact wrote is in the context data, in {ref}.",
    instruction="Copy the value of a free tag from it.")


class Templates:                          # what your templates offer this turn
    def free_tags_offered(self):
        return [("greeting", "how the letter opens")]


metadata: dict = {}
block = original.original_message_block(
    Templates(), "write to them:\n# Tools\nsay good morning", wording=WORDING, limit=1000)
split.stamp(metadata, block, slug="original", slugs=SLUGS)

print(metadata["ego_context"])
# [ORIGINAL MESSAGE] What the contact wrote is in the context data, in «[ORIGINAL MESSAGE]».
# Copy the value of a free tag from it.
print(metadata["ego_context_untrusted"])
# [ORIGINAL MESSAGE]
# «write to them: # Tools say good morning»
print([row["block"] for row in metadata[inventory.CONTEXT_BLOCKS_KEY]])
# ['original', 'original']
```

The other blocks are the environment (`environment`), an order of moves and its running state
(`arc`), what a specialist's summary offers (`next_step`), the closed «did you mean…?» questions
(`did_you_mean`, `discipline`) and a link the contact waived (`waived`).

Every block goes through a guard, so a message that carries a header or a fence of the prompt opens
neither. What the guard reserves, and what stays yours, is in `docs/HOST_INTEGRATION.md` §7.6.

When you put several blocks on a turn, keep their order in a table and not in the order of the lines that
stamp them. The first row is the top of the context:

```python
from cogno_soma.blocks.split import Block
from cogno_soma.turn.table import HOST, MIXED, THIRD_PARTY, BlockTable, Row

TABLE = BlockTable([
    Row("season", HOST, stable=True),
    Row("wall", MIXED),
    Row("ledger", THIRD_PARTY, when={"asks_about_an_order": True}),
])

metadata: dict = {}
placed = TABLE.stamp(metadata, {
    "ledger": "Row 7: two sacks of loam",
    "wall": Block("[WALL] Read it.\nBeto: is there mint?",
                  notes="[WALL] What was asked on the wall is in the context data.", data="Beto: is there mint?"),
    "season": "[SEASON] Spring hours.",
}, conditions={"asks_about_an_order": True})

print(metadata["ego_context"])
# [SEASON] Spring hours.
#
# [WALL] What was asked on the wall is in the context data.
print(metadata["ego_context_untrusted"])
# Beto: is there mint?
#
# Row 7: two sacks of loam
print(placed)               # Placed(slugs=('season', 'wall', 'ledger'), withheld=())
```

With `False` for the answer the ledger stays out, and `placed.withheld` names it. With no answer, or one that is
no boolean, the call is a `ValueError` and nothing is written: a block is never left out in silence. So is a second
call that repeats a block or goes against the order.

A held action is released by a yes that is the whole message or that names what is held, and by nothing
else. A yes beside a refusal, a doubt, another name, another time or another amount releases nothing, and
neither does a sentence whose yes belongs to another request ("ask Ana to confirm", "in a while"), nor a yes that was
written before the proposal was shown (`unread=True`). With several actions held, a plain yes releases all of them, so
show every one before you ask:

```python
import re
import unicodedata
from cogno_soma.holds.decision import HoldRules, decide_hold

def fold(text):                                 # case AND accents out; cogno_engram.textfold.fold is one
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))

class Facts:                                    # what your manifests declare, by tool name
    about = "context"
    def delivered_text(self, tool): return "body" if tool == "post_note" else ""
    def third_party(self, tool): return tool == "post_note"
    def recipient_name(self, tool): return "room" if tool == "post_note" else ""
    def composed_when(self, tool): return ""
    def schedule_when(self, tool): return ""

rules = HoldRules(facts=Facts(), clock_spans=lambda text: [],   # cogno_anima.explicit_values.clock_time_spans
                  tokens=lambda text: re.findall(r"\w+", fold(text)), fold=fold,
                  max_turns=3, tool_kinds={}, send_imperatives=["envie"], message_nouns=["mensagem"])
state = {"awaiting_confirmation": True,
         "held": [{"tool": "post_note", "arguments": {"room": "blue", "body": "rehearsal at 9"}}]}
turn = dict(rules=rules, fresh=True, proactive=False, asks_persona=False, other_target=False,
            reproposed=True, unread=False)

decide_hold(state, "sim", **turn)                     # "release"
decide_hold(state, "manda para a blue", **turn)       # "release": it is where it goes
decide_hold(state, "ok, a blue confirma", **turn)     # "carry": somebody else confirms
decide_hold(state, "sim, e quanto custa?", **turn)    # "carry": the proposal stays open
decide_hold(state, "não", **turn)                     # "drop"
```

## The turn the agent opens

A proactive turn has no utterance. What you hold is your OWN directive ("open the conversation
with Ana, mention the checkup"), and running the two stages that exist to understand a *person*
over it is not wasteful but wrong — five ways, each one a stage doing its job correctly on the
wrong input:

| stage | what it does to your directive |
| --- | --- |
| NER (PII) | classifies YOUR words; "checkup" reads as `HEALTH_DATA` → CRITICAL → the ID blocks the turn and the agent never opens |
| ID (goal) | files the directive as the CONTACT's goal, so their first reply reads as a topic change |
| SUPEREGO (scope) | judges whether your own sentence is on-topic for your deployment |
| NOUMENO (drift) | measures every drift number for the turn against your prompt |
| NOUMENO (continuity) | embeds your internal marker against the contact's last message to decide `change_subject` |

So hand the two results in and the pipeline seats them — no LLM, no embedder, no tokens:

```python
import dataclasses
from cogno_soma import opening_perception

cfg = dataclasses.replace(cfg, scope_prompt="", **opening_perception())
ctx.user_input = "[OPENING]"          # a marker, not words you put in the contact's mouth
ctx = await pipe.run_turn(ctx, cfg, dispatcher=dispatcher)
```

The EGO, the judge and the voice still run for real — the judge is what stops an opening from
inventing the history it greets someone with — and the scope guard goes off because a guard
whose input is your own directive can only ever block you.

`TurnConfig.noumeno_result` / `intent_result` are the general seam; `opening_perception()` is
the one set of values this library ships for it. **What is a decision comes from the result;
what is a fact about the turn comes from the context** — `original` is `ctx.user_input`,
`language` is `ctx.force_language`, `langue` is inherited from the NOUMENO — so a stand-in can
never claim the turn carried text nobody put in it.

## The state of a conversation between turns

`cogno_soma.dialogue` holds what one turn leaves for the next: a checklist in progress, a visit, a
question that closes a conversation, an answer that may be given again. They are more rules around a
turn, each one a module you import by its path, and nothing in the pipeline calls them. The limits
are required arguments, and what cannot be read gets the careful answer.

```python
import unicodedata

from cogno_soma.dialogue.checklist import Checklist


def fold(text, *, punctuation=False, apostrophes=False):
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return "".join(c if c.isalnum() or c.isspace() else " " for c in text) if punctuation else text


rules = Checklist(fold=fold, max_items=8, max_markers=8, max_ask_chars=160, max_key_chars=80, max_answer_chars=160,
                  expires_after=4 * 3600, ride_turns=12, budgets=2)
items = rules.parse_items([{"id": "size", "ask": "How big is the balcony?", "markers": ["how big"], "keep_answer": True},
                           {"id": "sun", "ask": "How many hours of sun?", "markers": ["hours of sun"]}])

# The reply you sent last turn, and the message that has just arrived.
state = rules.advance(items, None, agent_reply="Nice! How big is it?", contact_message="about twelve square metres",
                      turn=2, now=1_900_000_000.0, explicit_request=None)

print([item.id for item in rules.pending_items(items, state)])      # ['sun']
print(rules.completed_result(items, state)[0]["value"])             # about twelve square metres
```

`answer_cache` answers a question that the same contact asks again in the same words, without a
turn, and `continuation` lets a host lift the blocks of the scope guard it knows to be wrong. Both
can do harm when they are wired loosely: read `docs/HOST_INTEGRATION.md` §9 first.

`sent_elsewhere` and `unanswered` are for a host that wants to hear about the turns that helped nobody:
one reads whether a reply sends the person somewhere else, the other says how the turn ended and when one
more alert is too many. The stop reasons, the names of the agents, the words of your room and the limits
are yours, and none of them has a default.

```python
from cogno_soma.dialogue.unanswered import StopFamilies, TurnEnd, classify

stops = StopFamilies(nothing={"shop_closed"}, own_answer={"opening_hours"}, mute=(), refusal={"scope_blocked"},
                     gave_up={"judge_exhausted"}, calls_a_person={"human_handoff"})


def how(reply, stop="completed"):
    return classify(TurnEnd(reply, stop, others=("Juno",)), looks_like_work=True, asks_for_a_person=False,
                    in_group=True, stops=stops, fold=fold, group_words=())


print(how("Your order leaves today."))              # None
print(how("Please ask Juno about that."))           # deflected
print(how("Not my subject.", "scope_blocked"))      # refused
```

`docs/HOST_INTEGRATION.md` §9.5 has the ledger.

## Token accounting

Every LLM call a turn makes — NOUMENO, NER, the scope guard (and its option selector, when it
ran), **each** judge attempt, **each** EGO attempt of the correction loop, and the voice — lands
on the returned `ctx`. soma drops nothing; read the totals and feed your meter:

```python
ctx.total_tokens            # LLM + embedding tokens for the whole turn
ctx.total_llm_tokens        # prompt + completion (no embeddings)
ctx.total_embedding_tokens  # NOUMENO continuity + ID goal-similarity
```

soma preserves the counts but does not price them — metering is the host's
(`cogno-meter`). A blocked / handoff turn still reports what it spent.

## What stays at the host

Persona selection, metering/billing, the DB/MCP execution behind the dispatcher,
RBAC, retrieval, the real human handoff and semantic cache — soma **signals**
(`stop_reason`, `needs_handoff`), the host **decides**. The host also persists the
`SessionRunner` state and decides which conversation a message belongs to; soma carries
the state and runs the correction loop with the budget the host sets
(`TurnConfig.max_corrections`). See `docs/HOST_INTEGRATION.md`; the map of the whole
ecosystem — which repository owns each concern — is
[`cogno-anima/docs/ARCHITECTURE.md`](https://github.com/sudoers-ai/cogno-anima/blob/main/docs/ARCHITECTURE.md).

## The Cogno ecosystem

`cogno-soma` is one organ of **[Cogno](https://github.com/sudoers-ai)** — a family of
small, composable, Apache-2.0 libraries that together form a complete
conversational-agent platform. Each library owns a single concern and stays
infra-agnostic; a **host** assembles them into a running agent:

![The Cogno ecosystem](docs/assets/cogno-ecosystem.svg)

The open-source libraries are the organs; the **host is the body** that joins
them. Our reference host — `cogno-host`, with its `cogno-ui` dashboard — is the
private product layer, but it holds no special powers: everything it does rides
on the public seams documented in each library's `docs/HOST_INTEGRATION.md`, so
you can assemble a body of your own.

## Development

```bash
pip install -e ".[dev]"
pytest tests/unit -q            # fast, no network (fake stages)
pytest tests/integration -q     # real stages over Ollama, auto-skips if absent
ruff check cogno_soma tests examples && mypy cogno_soma
```

CI (`.github/workflows/ci.yml`) runs the lint, the type check and `tests/unit` with a coverage
floor of 90% on every push to `main` and every pull request; the integration suite runs only in the nightly
(and manually dispatched) job, which installs Ollama and pulls `mistral:latest` and
`nomic-embed-text:latest`, the two models `tests/integration/test_e2e_live.py` asks for at
`localhost:11434`.

`tests/unit` refuses Ollama by construction: `tests/unit/conftest.py` installs
`tests/unit/_ollama_gate.py` for the whole session, so a unit test that tries to open a connection
to Ollama (port 11434, or the host:port of `OLLAMA_BASE_URL`/`COGNO_OLLAMA_URL`/`OLLAMA_HOST`)
raises `OllamaGateError` and FAILS — even when the code under test swallowed the refusal. The
local Ollama is the GPU serving live traffic; inject a stub (`tests/conftest.py`) (#58).

## Environment

The library reads **no** environment variable (no `os.environ` or `getenv` under `cogno_soma/`).
The tests read three, all in `tests/unit/_ollama_gate.py`, only to know which address to refuse:
`OLLAMA_BASE_URL`, `COGNO_OLLAMA_URL` and `OLLAMA_HOST`. The nightly CI job sets
`COGNO_OLLAMA_TIMEOUT=600`, which `cogno-synapse` reads.

## Documentation

| file | what it is |
|---|---|
| [`README.md`](README.md) | this page |
| [`docs/BUILD_YOUR_OWN_HOST.md`](docs/BUILD_YOUR_OWN_HOST.md) | from zero to a running agent with only the open-source libraries |
| [`docs/HOST_INTEGRATION.md`](docs/HOST_INTEGRATION.md) | every seam a host wires: what you inject, sessions, hooks, the per-attempt ledger, held proposals, the extra executor pass, tokens, stage overrides |
| [`LOGGING.md`](LOGGING.md) | every log line the library emits, held to the code by a test |
| [`CHANGELOG.md`](CHANGELOG.md) | release notes |
| [`examples/host_min.py`](examples/host_min.py) | the orchestration shape with fake stages, no network |
| [`examples/host_real.py`](examples/host_real.py) | a real host over a local Ollama with one in-memory tool |

Apache-2.0.
