"""The degradations recording machinery: the declaration shape, the per-turn sink (one
contextvar, bound and reset), the counted record, and the field redaction — exercised with a
NEUTRAL synthetic catalog.

Two things are pinned beyond the counting. The sink is ONE contextvar living in this library, so
``turn_degradations`` binds it for a turn and resets it on exit; nothing leaks into the next turn.
And every ``key=value`` field on the log line is put through a closed alphabet, so a sentence, a
DSN with a password, or a very long string never reaches the log — proven adversarially here.
"""

from __future__ import annotations

import logging

import pytest

from cogno_soma.degradations import (DEGRADED_KEY, Degradation, current_sink,
                                      degradations_recorded, new_sink, record_degradation,
                                      turn_degradations)


class FakeCtx:
    def __init__(self, metadata=None):
        self.metadata = {} if metadata is None else metadata


DEGRADATIONS = {
    "cache_store:unavailable": Degradation(
        name="cache_store:unavailable", lost="the cache read", instead="a cache MISS",
        records_at=("cache:lookup", "cache:store")),
    "meter:unavailable": Degradation(
        name="meter:unavailable", lost="the ledger write", instead="an UNMETERED turn",
        records_at=("service:_turn",)),
}


# ── the declaration shape ────────────────────────────────────────────────────────────────────

def test_a_declaration_needs_a_token_name_a_fallback_and_a_site():
    with pytest.raises(ValueError):
        Degradation(name="noколон", lost="l", instead="i", records_at=("m:f",))
    with pytest.raises(ValueError):
        Degradation(name="x:y", lost="l", instead="", records_at=("m:f",))   # no fallback VALUE
    with pytest.raises(ValueError):
        Degradation(name="x:y", lost="l", instead="i", records_at=("no_colon",))


# ── the per-turn sink ───────────────────────────────────────────────────────────────────────

def test_the_sink_binds_for_the_turn_and_resets_on_exit():
    assert current_sink() is None                      # nobody watching
    sink = new_sink()
    with turn_degradations(sink) as bound:
        assert bound is sink
        assert current_sink() is sink
        record_degradation("cache_store:unavailable", DEGRADATIONS)
        assert sink == ["cache_store:unavailable"]
    assert current_sink() is None                      # reset, always


def test_none_and_empty_are_different_answers():
    assert current_sink() is None                      # nothing was watching
    with turn_degradations(new_sink()):
        assert current_sink() == []                    # this turn degraded nothing


def test_with_no_sink_bound_nothing_is_stored_but_the_recorder_does_not_raise():
    record_degradation("cache_store:unavailable", DEGRADATIONS)   # no sink — no error
    assert current_sink() is None


def test_the_pre_placed_sink_is_the_object_on_ctx_metadata():
    """The sink the caller pre-places IS the list on the turn's metadata, so every append lands
    there for free — the reader reads it off the context."""
    ctx = FakeCtx()
    sink = new_sink()
    ctx.metadata[DEGRADED_KEY] = sink
    with turn_degradations(sink):
        record_degradation("meter:unavailable", DEGRADATIONS)
        record_degradation("cache_store:unavailable", DEGRADATIONS)
    assert degradations_recorded(ctx) == {"meter:unavailable": 1, "cache_store:unavailable": 1}


def test_an_undeclared_name_is_recorded_anyway_and_warned(caplog):
    sink = new_sink()
    with turn_degradations(sink), caplog.at_level(logging.WARNING,
                                                  logger="cogno_soma.degradations"):
        record_degradation("ghost:unavailable", DEGRADATIONS)
    assert sink == ["ghost:unavailable"]
    assert any(r.getMessage().startswith("degradation_undeclared name=ghost:unavailable")
               for r in caplog.records)


def test_degradations_recorded_never_raises_and_tells_an_old_row_apart():
    assert degradations_recorded(FakeCtx()) == {}
    assert degradations_recorded(object()) == {}


# ── the log line and the redaction ───────────────────────────────────────────────────────────

def test_a_clean_field_is_emitted_verbatim_the_golden_line(caplog):
    """The real callers pass a class name, a closed token and an id; the line reads exactly as it
    did before this machinery moved."""
    with caplog.at_level(logging.WARNING, logger="cogno_soma.degradations"):
        record_degradation("meter:unavailable", DEGRADATIONS, event="meter_record_failed",
                           tenant="acme", error="ValueError")
    msg = caplog.records[-1].getMessage()
    assert msg == "event=meter_record_failed degraded=meter:unavailable tenant=acme error=ValueError"


def test_numbers_and_booleans_pass_through(caplog):
    with caplog.at_level(logging.WARNING, logger="cogno_soma.degradations"):
        record_degradation("meter:unavailable", DEGRADATIONS, event="e",
                           count=5, ratio=1.5, ok=True)
    assert caplog.records[-1].getMessage() == "event=e degraded=meter:unavailable count=5 ratio=1.5 ok=True"


def test_no_sentence_dsn_or_giant_string_ever_reaches_the_log(caplog):
    """The adversarial bar: a value that is not of the closed alphabet is replaced by
    ``<redacted:TYPE>`` and none of its bytes appears on the line."""
    # A dotless host on purpose: the repo's email sweep (test_no_live_personal_data) would read a
    # dotted host sitting after the credential separator as a mail domain, and this fixture is a
    # secret to redact, not a real address.
    secret = "postgres://user:sup3r-secret-p@ss@localhost:5432/prod"
    sentence = "the contact asked why the appointment moved to friday"
    giant = "A" * 10_000
    with caplog.at_level(logging.WARNING, logger="cogno_soma.degradations"):
        record_degradation("cache_store:unavailable", DEGRADATIONS, event="cache_failed",
                           dsn=secret, note=sentence, blob=giant, kind=["not", "a", "str"])
    msg = caplog.records[-1].getMessage()
    assert "sup3r-secret-p@ss" not in msg
    assert "the contact asked" not in msg
    assert "AAAA" not in msg
    assert "dsn=<redacted:str>" in msg
    assert "note=<redacted:str>" in msg
    assert "blob=<redacted:str>" in msg
    assert "kind=<redacted:list>" in msg                 # a non-string, non-number type


def test_the_registry_is_required_with_no_default():
    with pytest.raises(TypeError):
        record_degradation("cache_store:unavailable")        # type: ignore[call-arg]
