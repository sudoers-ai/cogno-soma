"""What a turn SHOWS a model: the blocks a host prepends to the context, and the record of them.

Each module is imported by its path, and nothing in the pipeline calls it:

* ``split``: a block that knows which half of it the host wrote, the two carriers, and the one
  door a block goes in by;
* ``inventory``: which blocks a turn's context held, recorded by who built them;
* ``environment``: who, when, with whom and by which channel, the same block for every prompt;
* ``arc``: an order of moves, its checker and its running state;
* ``next_step``: what a specialist's summary offers the persona that receives it;
* ``original``: the contact's own message, for a value that must be copied from it;
* ``did_you_mean`` and ``discipline``: the closed question over a refusal, and over a name a
  listing does not hold;
* ``waived``: a link that was asked for, and the answer that says it is not needed.

What holds for all of them:

* **Every sentence is the host's**, and so are the words of a language. A block takes its text as a
  wording object with no default, refused when it is made if a placeholder is missing, and a
  lexicon is a required argument. What a person wrote is only ever a value.
* **Every block goes through the prompt guard** of ``cogno-anima``, whole, when it is built and
  again at the door, and a value that shares a line with the host's text is closed to one line.
  The guard also reads a text by its look: any line break of Unicode, letters and brackets of
  another script, symbols in a letter's place, characters that show no ink. ``unguarded=True`` is
  the one way around it, and only the literal ``True`` opens it.
* **Nothing here writes a reply.** A question is handed over, and the host writes it.
* **A stored state that cannot be read is an empty one, and says so** in the log, by its class.
* **When two names are the same is the host's rule.** What has to find a name takes
  ``search_name=None``; without one only an exactly equal name counts and nothing is suggested.
* **Third-party text is data.** A builder returns a ``split.Block``, and ``split.stamp`` files its
  halves on the two carriers unless the host says ``split=False``.
* **A ceiling, a limit or a lifetime is a positive number.** Zero, a negative or a missing one is
  an error, never "no limit".
"""
