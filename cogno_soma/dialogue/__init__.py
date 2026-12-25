"""The state of a conversation, and what a turn may conclude from it.

Rules a host asks around a turn, each one a module imported by its path. Nothing in the pipeline
calls them, and what belongs to the application (a number, a sentence, a role, a tool name) comes in
as a parameter:

* ``checklist`` — what the agent still has to find out from a contact, one item at a time.
* ``visit`` — whether a turn begins a new visit.
* ``satisfaction`` — when to ask "did this help?", and how to read the answer.

None of them reads the environment, a clock or a store.
"""
