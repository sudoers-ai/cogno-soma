"""The eight recorder WARNINGs, pinned: name, level and `key=` fields, each on its own logger.

Six are the fail-soft paths that were never exercised before this file — the three
``*_record_failed`` and the two ``*_carry_failed`` are the swallowed error of the recorder itself,
and a swallowed error that nothing reads is the silence these recorders exist to end. They are
FORCED here, not merely described:

* ``*_record_failed`` — a ``registry`` whose ``__contains__`` raises, so the undeclared-name check
  itself blows up and the recorder has to swallow it;
* ``*_carry_failed`` — a predecessor whose ``.metadata`` access raises, so the fold blows up.

For every event the test pins the NAME (first word of the message), the LEVEL (WARNING) and the
exact ``key=`` fields. The two carry failures carry NO field, byte-identical to the form the host
emitted: a fold has no single name to report. Mutating a ``_failed`` line's level to INFO, or a
``key=`` field's name, turns this file red.
"""

from __future__ import annotations

import logging
import re

import pytest

from cogno_soma.degradations import record_degradation
from cogno_soma.nets import carry_nets, carry_suppressed, record_net, record_suppressed


class FakeCtx:
    def __init__(self):
        self.metadata = {}


class RaisingRegistry:
    """A registry whose membership test blows up — forces the ``*_record_failed`` path."""

    def __contains__(self, item):  # noqa: D401
        raise RuntimeError("registry unavailable")


class RaisingMeta:
    """A turn carrier whose ``.metadata`` access blows up — forces the ``*_carry_failed`` path."""

    @property
    def metadata(self):
        raise RuntimeError("metadata unavailable")


def _fields(message: str) -> "dict[str, str]":
    """The ``key=value`` pairs on a message — the first word (the event) has no ``=`` in it."""
    return {m.group(1): m.group(2) for m in re.finditer(r"(\w+)=(\S+)", message)}


# (event, logger, trigger, expected key=value fields)
CASES = [
    ("net_undeclared", "cogno_soma.nets",
     lambda: record_net(FakeCtx(), "ghost", set()), {"net": "ghost"}),
    ("net_record_failed", "cogno_soma.nets",
     lambda: record_net(FakeCtx(), "ghost", RaisingRegistry()), {"net": "ghost"}),
    ("net_carry_failed", "cogno_soma.nets",
     lambda: carry_nets(RaisingMeta(), FakeCtx()), {}),
    ("suppression_undeclared", "cogno_soma.nets",
     lambda: record_suppressed(FakeCtx(), "ghost", set()), {"suppression": "ghost"}),
    ("suppression_record_failed", "cogno_soma.nets",
     lambda: record_suppressed(FakeCtx(), "ghost", RaisingRegistry()), {"suppression": "ghost"}),
    ("suppression_carry_failed", "cogno_soma.nets",
     lambda: carry_suppressed(RaisingMeta(), FakeCtx()), {}),
    ("degradation_undeclared", "cogno_soma.degradations",
     lambda: record_degradation("ghost:x", set()), {"name": "ghost:x"}),
    ("degradation_record_failed", "cogno_soma.degradations",
     lambda: record_degradation("ghost:x", RaisingRegistry()), {"name": "ghost:x"}),
]


@pytest.mark.parametrize("event,logger_name,trigger,fields", CASES,
                         ids=[c[0] for c in CASES])
def test_the_warning_name_level_and_fields_are_pinned(event, logger_name, trigger, fields, caplog):
    caplog.set_level(logging.DEBUG)            # DEBUG, so a level mutation to INFO is still caught
    caplog.clear()
    trigger()                                  # never raises — the recorders swallow everything
    hits = [r for r in caplog.records if r.getMessage().split()[0] == event]
    assert len(hits) == 1, f"{event}: expected exactly one line, got {[r.getMessage() for r in hits]}"
    rec = hits[0]
    assert rec.name == logger_name, f"{event}: logger {rec.name!r} != {logger_name!r}"
    assert rec.levelname == "WARNING", f"{event}: level {rec.levelname!r} is not WARNING"
    assert _fields(rec.getMessage()) == fields, f"{event}: fields {_fields(rec.getMessage())!r}"


def test_all_eight_recorder_warnings_are_covered():
    """The denominator: a file that asserted nothing about an event would pass by omission."""
    assert {c[0] for c in CASES} == {
        "net_undeclared", "net_record_failed", "net_carry_failed",
        "suppression_undeclared", "suppression_record_failed", "suppression_carry_failed",
        "degradation_undeclared", "degradation_record_failed",
    }
