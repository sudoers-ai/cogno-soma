"""A bare yes or no said together with the agent's own mention is a bare yes or no.

In a group the answer comes with a mention ("@bento sim"). Every handle and number here is invented.
"""

from __future__ import annotations

import pytest

from cogno_soma.holds import decision as d
from tests.unit._holds_kit import POST, RULES, state

ID = "1111" "22222" "33333"
ELSE = "4444" "55555" "66666"
NAMES = ("bento", ID, f"{ID}@lid")
LIVE = dict(fresh=True, proactive=False, asks_persona=False, other_target=False, reproposed=True, unread=False)

BARE = {"pt": ["{} sim", "sim {}", "{} confirmar", "{} ok", "{}\nsim", "{}, sim, por favor", "ok, {}!", "{} pode mandar",
               "👍 {}", "{} não", "{} cancela", "não {}"],
        "en": ["{} yes", "{} yes, go ahead", "{} no", "{} no, thanks"],
        "es": ["{} sí", "Sí, adelante {}", "{} no, gracias"]}
NOT_BARE = {"pt": ["{} sim, e marca às 11h", "{} não, marca às 11h", "não, o {} é que faz", "{} sim?", "{} 90%", "{} ok 5",
                   "{} qual é o preço", "{} obrigada 🙏", "{}"],
            "en": ["{} yes, but tomorrow", "{} no, don't send it", "is it {}?"], "es": ["{} sí, mañana", "¿{} sí?"]}


def cells(table):
    return [pytest.param(text, id=f"{lang}-{i}") for lang, texts in table.items() for i, text in enumerate(texts)]


@pytest.mark.parametrize("own", ["@bento", "@Bento", f"@{ID}", f"@{ID}@lid", f"@+{ID}"],
                         ids=["handle", "capital", "number", "whole-id", "plus"])
@pytest.mark.parametrize("text", cells(BARE))
def test_a_bare_answer_with_the_own_mention_is_bare(text, own):
    said = text.format(own)
    assert d.is_bare_answer(said, names=NAMES) and not d.is_bare_answer(said)
    alone = d.without_own_mention(said, names=NAMES)
    assert "@" not in alone and alone == alone.strip() and d.is_bare_answer(alone)
    # What the mention keeps from releasing, the text without it releases, or refuses.
    verdict = d.decide_hold(state(POST), alone, rules=RULES, **LIVE)
    assert verdict == (d.HOLD_DROP if d.is_negative(alone) else d.HOLD_RELEASE)


@pytest.mark.parametrize("text", cells(NOT_BARE))
def test_a_request_with_the_own_mention_is_no_bare_answer(text):
    assert not d.is_bare_answer(text.format("@bento"), names=NAMES)
    assert not d.is_bare_answer(text.format("").strip(), names=NAMES)


@pytest.mark.parametrize("said", [
    f"@{ELSE} sim", "@bentos sim", "@o.bento sim", "x@bento sim", "@@bento sim", "bento sim", f"{ID} sim", f"@{ID}4 sim",
    f"@4{ID} sim", f"@{ID[:-1]} sim", "https://example.test/@bento sim", "@bento@example.com sim", "@bento_a sim"],
    ids=["somebody-else", "longer", "ends-with-it", "address", "two-marks", "no-mark", "the-digits-alone",
         "longer-number", "ends-with-the-number", "shorter-number", "link", "mailbox", "underscore"])
def test_what_is_not_the_own_mention_stays(said):
    assert d.without_own_mention(said, names=NAMES) == said and not d.is_bare_answer(said, names=NAMES)


@pytest.mark.parametrize("said, left", [
    ("coloca o @bento para trabalhar", "coloca o para trabalhar"), ("@bento está aí?", "está aí?"),
    ("fala com o @bento", "fala com o"), ("oi @bento, tudo bem?", "oi, tudo bem?"), ("@bento @bento oi", "oi"),
    ("@bento", "@bento"), (" @bento ", " @bento "), ("bom dia  a todos ", "bom dia  a todos "), ("", "")], ids=repr)
def test_the_mention_leaves_no_hole_and_never_an_empty_text(said, left):
    assert d.without_own_mention(said, names=NAMES) == left


@pytest.mark.parametrize("names", [(), ("",), ("", "  ", "@", None)], ids=repr)
def test_with_no_name_nothing_is_guessed(names):
    assert d.without_own_mention("@bento sim", names=names) == "@bento sim"
    assert not d.is_bare_answer("@bento sim", names=names) and d.is_bare_answer("sim", names=names)


def test_a_name_may_come_with_its_mark_or_alone():
    for names in (["@bento"], "bento", {" bento "}, ("Bento Vaz", "bento")):
        assert d.is_bare_answer("@bento sim", names=names)
    assert d.is_bare_answer("@Bento Vaz sim", names=("bento", "Bento Vaz"))      # the longest is read first


@pytest.mark.parametrize("text", [None, 5, "", "👎", "%", "ok %"], ids=repr)
def test_what_is_no_word_of_an_answer_is_none(text):
    assert not d.is_bare_answer(text, names=NAMES)
