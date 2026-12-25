"""What a turn SHOWS a model: the blocks a host prepends to the context, and the record of them.

Each module is imported by its path, and nothing in the pipeline calls it:

* ``split``: a block that knows which half of it the host wrote, the two carriers, and the one
  door a block goes in by;
* ``inventory``: which blocks a turn's context held, recorded by who built them;
* ``environment``: who, when, with whom and by which channel, the same block for every prompt;
* ``arc``: an order of moves, its checker and its running state.

What holds for all of them:

* **Every sentence is the host's.** A block takes its text as a wording object with no default,
  refused when it is made if a placeholder is missing. What a person wrote is only ever a value.
* **Every block goes through the prompt guard** of ``cogno-anima``, whole, when it is built, and a
  value that shares a line with the host's text is closed to one line. ``unguarded=True`` is the
  one way around it, and only the literal ``True`` opens it.
* **Third-party text is data.** A builder returns a ``split.Block``, and ``split.stamp`` files its
  halves on the two carriers unless the host says ``split=False``.
* **A ceiling, a limit or a lifetime is a positive number.** Zero, a negative or a missing one is
  an error, never "no limit".
"""
