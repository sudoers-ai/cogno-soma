"""The state of a conversation, and what a turn may conclude from it.

Rules a host asks around a turn, each one a module imported by its path. Nothing in the pipeline
calls them, and what belongs to the application (a number, a sentence, a role, a tool name) comes in
as a parameter:

* ``visit`` — whether a turn begins a new visit.

None of them reads the environment, a clock or a store.
"""
