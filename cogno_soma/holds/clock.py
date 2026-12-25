"""How long a stored question may still be answered.

:mod:`~cogno_soma.holds.choice` and :mod:`~cogno_soma.holds.nothing_held` read their records inside it.
A held action, a request a transfer took and a date that was asked for have no clock of their own
(:mod:`~cogno_soma.holds.decision`, :mod:`~cogno_soma.holds.carry`,
:mod:`~cogno_soma.holds.date_resume`): ask :func:`inside` with the time you saved the session at."""

from __future__ import annotations

from typing import Any, Union

from cogno_soma.holds._reading import instant

__all__ = ["NO_CLOCK", "NoClock", "inside"]


class NoClock:
    """The type of :data:`NO_CLOCK`."""

    def __repr__(self) -> str:
        return "NO_CLOCK"


#: Pass it as ``ttl_s`` to read a record of any age. Unsafe, and that is why it has a name: a "yes"
#: said days later is then read as the answer to a question the contact no longer has on screen.
NO_CLOCK = NoClock()


def inside(at: Any, *, now: Any, ttl_s: "Union[float, NoClock]") -> bool:
    """Is the instant ``at`` inside the last ``ttl_s`` seconds before ``now``?

    A bound that is zero, negative, infinite or not a number is no bound, and nothing is inside it.
    A record from the future is not either. Only :data:`NO_CLOCK` turns the clock off."""
    start = instant(at)
    if start is None:
        return False
    if isinstance(ttl_s, NoClock):
        return True
    end, ttl = instant(now), instant(ttl_s)
    return end is not None and ttl is not None and ttl > 0 and 0 <= end - start <= ttl
