"""The nets recording machinery: the declaration shape, the counted record, the carry, and the
rule dispatch — exercised with a NEUTRAL synthetic catalog, because the catalog is the
application's and this package ships none.

The seam that matters is pinned here: every function that needs the catalog takes it as a
required argument. There is no library-side default, so a caller that forgets the registry gets a
``TypeError`` rather than a silent wrong answer — and the two WARNINGs that depend on the registry
(an undeclared net, an undeclared exemption) cannot be switched off by omission.
"""

from __future__ import annotations

import logging

import pytest

from cogno_soma.nets import (ACTIONS, NETS_FIRED, NETS_SUPPRESSED, READS, Net, carry_nets,
                             carry_suppressed, net_for_rule, nets_fired, nets_suppressed,
                             record_net, record_suppressed)


class FakeCtx:
    """A turn carrier: all the machinery reads is a ``.metadata`` dict."""

    def __init__(self, metadata=None):
        self.metadata = {} if metadata is None else metadata


# A neutral synthetic catalog. The names say nothing about any application.
VERTICAL = "vertical_backstop"
NETS = {
    "alpha": Net(name="alpha", predicate="p", reads=("reply",), action="revoice",
                 acts_at=("mod:fn",), records_at="mod:fn"),
    "beta": Net(name="beta", predicate="p", reads=("reply", "trace"), action="restep",
                acts_at=("mod:gn",), records_at="mod:gn"),
    VERTICAL: Net(name=VERTICAL, predicate="a foreign rule contradicted the reply",
                  reads=("reply", "trace"), action="revoice", acts_at=("mod:hn",),
                  records_at="mod:hn"),
}
SUPPRESSIONS = frozenset({"exempt_one", "exempt_two"})


# ── the declaration shape ────────────────────────────────────────────────────────────────────

def test_the_closed_vocabularies_are_the_whole_alphabet():
    assert READS == ("reply", "trace", "session", "request", "config")
    assert ACTIONS == ("revoice", "restep", "handoff")


def test_a_declaration_is_validated_against_the_vocabularies():
    with pytest.raises(ValueError):
        Net(name="x", predicate="p", reads=("reply",), action="teleport", acts_at=("m:f",))
    with pytest.raises(ValueError):
        Net(name="x", predicate="p", reads=("mind",), action="revoice", acts_at=("m:f",))
    with pytest.raises(ValueError):
        Net(name="x", predicate="p", reads=(), action="revoice", acts_at=("m:f",))
    with pytest.raises(ValueError):
        Net(name="x", predicate="p", reads=("reply",), action="revoice", acts_at=())


# ── the counted record ─────────────────────────────────────────────────────────────────────

def test_firings_are_counted_and_order_is_kept():
    ctx = FakeCtx()
    record_net(ctx, "alpha", NETS)
    record_net(ctx, "beta", NETS)
    record_net(ctx, "alpha", NETS)
    assert ctx.metadata[NETS_FIRED] == ["alpha", "beta", "alpha"]      # order is information
    assert nets_fired(ctx) == {"alpha": 2, "beta": 1}


def test_a_healthy_turn_counts_nothing_and_an_old_row_is_told_apart():
    assert nets_fired(FakeCtx()) == {}                 # nothing fired
    assert nets_fired(FakeCtx(metadata={})) == {}      # no key at all — a pre-record row


def test_an_undeclared_name_is_recorded_anyway_and_warned(caplog):
    ctx = FakeCtx()
    with caplog.at_level(logging.WARNING, logger="cogno_soma.nets"):
        record_net(ctx, "ghost", NETS)
    assert ctx.metadata[NETS_FIRED] == ["ghost"]       # the signal is kept
    assert any(r.getMessage().startswith("net_undeclared net=ghost") for r in caplog.records)


def test_the_recorder_never_raises_on_a_malformed_ctx():
    record_net(FakeCtx(metadata=None), "alpha", NETS)          # metadata is not a dict
    record_net(object(), "alpha", NETS)                        # no metadata at all
    assert nets_fired(object()) == {}


# ── the carry ─────────────────────────────────────────────────────────────────────────────

def test_a_predecessor_turns_firings_are_folded_forward():
    prev = FakeCtx()
    record_net(prev, "alpha", NETS)
    nxt = FakeCtx()
    record_net(nxt, "beta", NETS)
    carry_nets(prev, nxt)
    assert nxt.metadata[NETS_FIRED] == ["alpha", "beta"]        # predecessor first
    assert nets_fired(nxt) == {"alpha": 1, "beta": 1}


def test_carry_does_nothing_when_the_predecessor_recorded_nothing():
    nxt = FakeCtx()
    record_net(nxt, "beta", NETS)
    carry_nets(FakeCtx(), nxt)
    assert nxt.metadata[NETS_FIRED] == ["beta"]
    carry_nets(object(), nxt)                                  # malformed predecessor
    assert nxt.metadata[NETS_FIRED] == ["beta"]


# ── the exemptions ──────────────────────────────────────────────────────────────────────────

def test_exemptions_are_counted_under_their_own_key_and_carried():
    ctx = FakeCtx()
    record_suppressed(ctx, "exempt_one", SUPPRESSIONS)
    record_suppressed(ctx, "exempt_one", SUPPRESSIONS)
    assert ctx.metadata[NETS_SUPPRESSED] == ["exempt_one", "exempt_one"]
    assert nets_suppressed(ctx) == {"exempt_one": 2}
    assert NETS_FIRED not in ctx.metadata                      # kept apart from firings
    nxt = FakeCtx()
    carry_suppressed(ctx, nxt)
    assert nets_suppressed(nxt) == {"exempt_one": 2}


def test_an_undeclared_exemption_is_recorded_anyway_and_warned(caplog):
    ctx = FakeCtx()
    with caplog.at_level(logging.WARNING, logger="cogno_soma.nets"):
        record_suppressed(ctx, "mystery", SUPPRESSIONS)
    assert ctx.metadata[NETS_SUPPRESSED] == ["mystery"]
    assert any(r.getMessage().startswith("suppression_undeclared suppression=mystery")
               for r in caplog.records)


# ── the rule dispatch ───────────────────────────────────────────────────────────────────────

def test_net_for_rule_is_itself_when_declared_and_the_backstop_otherwise():
    assert net_for_rule("alpha", NETS, VERTICAL) == "alpha"
    assert net_for_rule(VERTICAL, NETS, VERTICAL) == VERTICAL
    # anything the registry does not declare dispatches to the one bridged net
    assert net_for_rule("fabricated_booking", NETS, VERTICAL) == VERTICAL
    # adversarial inputs still resolve to the backstop, never raise
    assert net_for_rule("", NETS, VERTICAL) == VERTICAL
    assert net_for_rule("ALPHA", NETS, VERTICAL) == VERTICAL   # case matters
    assert net_for_rule("unknown", NETS, VERTICAL) == VERTICAL


def test_the_registry_is_required_with_no_default():
    """The seam: the catalog is never a library-side default. Forgetting it is a TypeError,
    not a silent wrong assignment to the backstop."""
    with pytest.raises(TypeError):
        net_for_rule("alpha")                                  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        record_net(FakeCtx(), "alpha")                         # type: ignore[call-arg]
    with pytest.raises(TypeError):
        record_suppressed(FakeCtx(), "exempt_one")             # type: ignore[call-arg]
