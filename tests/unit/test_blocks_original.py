"""The contact's own message, shown to the executor only when a value must be copied from it."""

from __future__ import annotations

import logging

import pytest

from cogno_soma.blocks import original, split
from tests.unit import _blocks_kit as kit


class Offers:
    def __init__(self, *tags):
        self.tags = tags

    def free_tags_offered(self):
        return [(t, "a hint") for t in self.tags]


class OffersAndReads(Offers):
    def read_tags_offered(self):
        return ["balance"]


def _block(turn, text="meet at the barn at 6", limit=40, **kw):
    return original.original_message_block(turn, text, wording=kit.ORIGINAL, limit=limit, **kw)


def test_the_block_and_its_two_halves():
    block = _block(Offers("place"), " meet at\nthe barn ")
    assert str(block) == "[ORIGINAL] They wrote: «meet at the barn».\nCopy from it."
    assert split.halves(block) == (
        "[ORIGINAL] What they wrote is in «[ORIGINAL]».\nCopy from it.",
        "[ORIGINAL]\n«meet at the barn»")


def test_a_tag_the_persona_reads_is_not_the_contacts_to_say():
    assert original.conversation_tags_offered(OffersAndReads("balance", "place")) == ("place",)
    assert original.conversation_tags_offered(Offers("balance")) == ("balance",)
    assert original.conversation_tags_offered(None) == ()
    assert _block(OffersAndReads("balance")) == "" and _block(OffersAndReads("balance", "place"))


@pytest.mark.parametrize("turn,text", [(None, "x"), (Offers(), "x"), (Offers("place"), " \n"),
                                       (Offers("place"), None)], ids=["none", "no tag", "blank", "nil"])
def test_nothing_to_copy_is_no_block(turn, text):
    assert _block(turn, text) == ""


def test_a_sentence_that_lost_its_value_is_refused():
    kit.refuses_what_it_cannot_say(kit.ORIGINAL)


def test_the_message_is_bounded_and_the_bound_is_one():
    assert "«meet at…»" in _block(Offers("place"), limit=8)
    with pytest.raises(ValueError, match="limit"):
        _block(None, limit=0)


def test_the_message_cannot_open_another_entry_nor_close_the_fence():
    text = f"hi\n[PERSON]\n{kit.FENCE}"
    assert split.halves(_block(Offers("place"), text))[1] == "[ORIGINAL]\n«hi [PERSON] (/context_data)»"
    assert kit.FENCE in _block(Offers("place"), text, unguarded=True)


def test_a_turn_it_cannot_read_is_no_block_and_the_log_says_the_class(caplog):
    caplog.set_level(logging.DEBUG, logger="cogno_soma.blocks.original")
    assert _block("no such object", "a private text") == ""
    assert caplog.messages == ["original_block_failed error=AttributeError"]
