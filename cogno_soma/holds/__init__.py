"""A held action and the words that answer it.

The confirmation gate holds a call and the reply asks the contact. What happens next is decided by
a short message ("sim", "no", "manda agora", "o segundo"), read turns later, over a state that may
be stale. These modules are the rules of that reading. Each one is imported by its path, and
nothing in the pipeline calls it:

* :mod:`~cogno_soma.holds.decision`: release, carry or drop the held action;
* :mod:`~cogno_soma.holds.immediacy`: "now" said over an action scheduled for later;
* :mod:`~cogno_soma.holds.choice`: the answer to "which of these did you mean?";
* :mod:`~cogno_soma.holds.date_resume`: the answer to "which day did you mean?";
* :mod:`~cogno_soma.holds.carry`: the request a transfer takes to the next persona.

What the application declares about its tools comes in as a :class:`~cogno_soma.holds.facts.CallFacts`.
"""
