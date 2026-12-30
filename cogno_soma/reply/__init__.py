"""The reply against the facts of its turn.

A turn ends with two texts that a person may read: the reply, and the message a held call will send
to somebody else. The rules here compare them with what the turn actually did, and act on a
difference: they record it, cut a sentence, add a line, or put the author's own words back.

Each rule is a module, imported by its path. Nothing in the pipeline calls one. Words, tool names
and ceilings belong to the application and come in as parameters; ``protocols`` says what shape
they have.

=====================  ===========================================================================
module                 the rule
=====================  ===========================================================================
``provenance``         where each value of the reply came from. It records, and changes nothing
``withheld``           a value the judge contested, in any pass of the turn, and nothing confirms
                       leaves the reply
``cuts``               where a reply may be cut, and what goes with a sentence that you take out
``superseded``         a miss that a later call of the same tool resolved is not voiced
``source_line``        a reply that read ONE document says which
``read_failure``       "I could not read it" over reads that all came back leaves the reply
``pii_send``           a request to send that was stopped for its personal data is recognised
``dictated``           a held message goes out in the words its author dictated
``same_text``          a held message that repeats an earlier one goes out in the earlier words
``addressee``          whom the text of a held message speaks to
``entity_focus``       which record of the application the conversation is about
=====================  ===========================================================================
"""
