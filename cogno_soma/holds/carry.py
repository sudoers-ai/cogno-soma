"""The request a transfer takes with it, and the bare yes that runs it.

One persona transfers the conversation to another and says so. The contact answers "sim". The new
persona has nothing held, its executor does not run over a bare yes, and the request is one turn
behind: it was about to ask for what the contact had already said.

* The turn that TRANSFERS leaves the request in the session, beside the persona it went to
  (:func:`carried_record`). It is what the contact WROTE, never a rewrite.
* The next turn runs it in the place of the message (:func:`carried_request`) when that persona is the
  one answering, no hold is live, the contact opened the turn, and the message is a closed yes. A
  "sim, e me diz o saldo" is a request of its own, and wins.

The record lives one turn, because a session state is written anew by each of them. It has NO clock:
it keeps no time, and :func:`carried_request` runs it however long ago that turn was. If a session of
yours can be answered days later, leave the state out when it is older than your bound
(:func:`cogno_soma.holds.clock.inside`).
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional

from cogno_soma.holds._reading import one_line

__all__ = ["MAX_CARRIED_REQUEST_CHARS", "TRANSFER_CARRIED_STATE_KEY", "TRANSFER_CARRIED_TRACE_KEY",
           "carried_record", "carried_request", "carried_trace_section", "hold_is_live"]

#: Session state: ``{"persona": id, "request": text}``.
TRANSFER_CARRIED_STATE_KEY = "_transfer_carried"
#: ``ctx.metadata``: ``{"persona": id, "represented": True}`` on the turn that ran the request.
TRANSFER_CARRIED_TRACE_KEY = "_transfer_carried_trace"
#: How much of a request the state keeps.
MAX_CARRIED_REQUEST_CHARS = 500


def _persona(value: Any) -> str:
    return str(value or "").strip().upper()


def carried_record(persona_id: "Optional[str]", request: "Optional[str]") -> "dict[str, str]":
    """What the turn that transfers leaves in the state, or ``{}`` when there is nothing to take."""
    persona, text = _persona(persona_id), one_line(str(request or ""))[:MAX_CARRIED_REQUEST_CHARS]
    return {"persona": persona, "request": text} if persona and text else {}


def hold_is_live(state: "Optional[Mapping[str, Any]]") -> bool:
    """Is there a proposal in the state that a yes could be the answer to? Read wide, because here a
    hold is a reason to do nothing: anything in both fields counts. What releases a hold is
    :func:`cogno_soma.holds.decision.decide_hold`, and it reads the same fields strictly."""
    st = state if isinstance(state, Mapping) else {}
    return bool(st.get("awaiting_confirmation") and st.get("held"))


def carried_request(state: "Optional[Mapping[str, Any]]", text: str, *, persona_id: str,
                    proactive: bool, accepts: "Callable[[str, str], bool]") -> str:
    """The request THIS turn runs in the place of ``text``, or ``""``.

    ``accepts(text, persona_id)`` is your reader of the answer to an offer to transfer: ``True`` for a
    closed yes that names nobody else. Only ``True`` accepts, and one that raises accepts nothing. Only
    ``proactive=False`` reads the record."""
    raw = state.get(TRANSFER_CARRIED_STATE_KEY) if isinstance(state, Mapping) else None
    if proactive is not False or not isinstance(raw, Mapping) or hold_is_live(state):
        return ""
    record = carried_record(raw.get("persona"), raw.get("request"))
    if not record or record["persona"] != _persona(persona_id):
        return ""
    try:
        accepted = accepts(str(text or ""), record["persona"]) is True
    except Exception:      # noqa: BLE001 — see the docstring
        accepted = False
    return record["request"] if accepted else ""


def carried_trace_section(raw: Any) -> "dict[str, Any]":
    """The trace block of :data:`TRANSFER_CARRIED_TRACE_KEY`: a persona id and ``represented``. Any
    text in it is left out."""
    if not isinstance(raw, Mapping) or raw.get("represented") is not True:
        return {}
    persona = raw.get("persona")
    if not (isinstance(persona, str) and persona.replace("_", "").isalnum() and persona.isupper()):
        return {}
    return {"persona": persona, "represented": True}
