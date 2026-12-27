"""Take a sentence out of a reply without changing what the rest of it says.

"5/10 is a holiday. We do not open." says something else once its first sentence is gone. This is the
public door of the two rules the package uses for its own cuts: where a reply may be cut, and which
sentences go with the one that goes.

=====================  ==========================================================================
name                   what it answers
=====================  ==========================================================================
``passages``           the pieces a reply may be cut into, and the white space after each
``without_numbering``  a text without the numbers of its list items, which are no values
``with_what_goes``     which passages go along when some of them do
``names_a_day``        does a text name a day with no digits?
``announces``          is a passage only the short cry that goes with news ("All done!")?
``only_courtesy``      does what is left say nothing of its own?
=====================  ==========================================================================

A rule of yours that removes a claim::

    pieces = passages(reply)
    texts = [text for text, _space in pieces]
    gone = with_what_goes(texts, [is_refused(text) for text in texts])
    left = "".join(text + space for (text, space), out in zip(pieces, gone) if not out).strip()
    if only_courtesy(left, courtesy_words=MY_WORDS, closing_question=my_reader):
        left = MY_OWN_SENTENCE

Nothing here calls a model, logs or keeps anything. The words are those of Portuguese, English and Spanish:
in another language a reply is still cut where a sentence ends, and little goes along.
"""

from __future__ import annotations

from cogno_soma.reply._passages import passages, without_numbering
from cogno_soma.reply._references import announces, names_a_day, only_courtesy, with_what_goes

__all__ = ["announces", "names_a_day", "only_courtesy", "passages", "with_what_goes", "without_numbering"]
