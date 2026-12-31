"""The state of a conversation, and what a turn may conclude from it.

Rules a host asks around a turn, each one a module imported by its path. Nothing in the pipeline
calls them, and what belongs to the application (a number, a sentence, a role, a tool name) comes in
as a parameter:

* ``checklist`` — what the agent still has to find out from a contact, one item at a time.
* ``visit`` — whether a turn begins a new visit.
* ``satisfaction`` — when to ask "did this help?", and how to read the answer.
* ``answer_cache`` — a repeated question answered from a stored reply.
* ``consult`` — whether this turn asks a second agent before it answers.
* ``pending`` — what the scope guard is told about the previous turn.
* ``continuation`` — which blocks of the scope guard may be lifted, and the record of each.
* ``domains`` — whether a tool on the table already answers for the domain of a request.
* ``sent_elsewhere`` — whether a reply sends the person to another place or to another agent.
* ``unanswered`` — how a turn ended when it did nothing for the person, and when one more alert
  about it is too many.

None of them reads the environment, a clock or a store, except ``answer_cache`` through the store and
the clock it is handed.
"""
