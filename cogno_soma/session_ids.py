"""The id of a session is made by the HOST, never chosen by whoever asks.

``SessionRunner`` state is loaded and saved by one key, the session id. Where that key is the only
thing between two tenants, an id taken from a request is the requester choosing whose
conversation the turn reads and writes. :class:`SessionIds` is the one definition of the ids a host
makes and of what an id it did not make is worth.

Three shapes of id, told apart by their segments (``:`` between them):

* ``{namespace}:{tenant}:…`` for the conversations of a surface of the host's own (a support
  panel, a scheduled task, an agent's door). The namespaces are the host's, declared once: the set
  that reads an id is the set that makes it, and a namespace outside it is refused. One missing
  from the reading side would have its ids read as those of a tenant called like the namespace.
* ``{tenant}:…`` for everything else with a colon: the ids a channel makes out of its sender.
* no colon at all: an id that declares no tenant, such as the one :meth:`SessionIds.issue` gives an
  anonymous visitor.

What a request may choose is small. It may name a SUFFIX of its own conversation, or hand back an
id the host gave it. An issued id is only as good as the host's record of it: the shape says that
the host COULD have made it, and only a saved state with this tenant's mark says that it did.

A tenant id is not empty, has no colon and is not the name of a namespace. Under any other, two
conversations share one id: tenant ``a:b`` with actor ``c`` is tenant ``a`` with actor ``b`` and the
suffix ``c``. The methods that make an id refuse such a tenant with a ``ValueError``. For the ids a
channel writes by itself, it is the host's to guarantee where it creates tenants.

Pure, but for :meth:`SessionIds.issue`, which draws from :mod:`secrets`. An id may carry a
contact's address, so a line about a refused one names the reason and never the id.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from typing import Any, Collection, Optional

__all__ = ["REJECT_REASONS", "SUFFIX_RE", "SessionIds"]

#: The suffix a request may choose for a conversation of its own.
SUFFIX_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")

#: Why the value of a request was not used, a closed alphabet:
#:
#: * ``foreign_tenant`` — the id declares ANOTHER tenant;
#: * ``shape`` — it has none of the shapes accepted there;
#: * ``not_issued`` — it has the shape of an issued id, and the host has no record of issuing it.
REJECT_REASONS = ("foreign_tenant", "shape", "not_issued")

_ISSUED_BYTES = 8       # 64 bits, 16 hexadecimal digits


@dataclass(frozen=True)
class SessionIds:
    """The ids of one host.

    ``namespaces`` are the first segments whose SECOND segment is the tenant.
    ``issued_prefix`` opens the ids given to anonymous visitors. ``default_actor`` is the segment of
    an actor with no name.

    A namespace or a prefix that is empty or holds a colon is a ``ValueError``: either one would
    move the segment the tenant is read from."""

    namespaces: Collection[str]
    issued_prefix: str = "visitor-"
    default_actor: str = "admin"

    def __post_init__(self) -> None:
        if isinstance(self.namespaces, str):
            raise ValueError("namespaces: a collection of names, not one name")
        object.__setattr__(self, "namespaces", frozenset(self.namespaces))
        for name in (*self.namespaces, self.issued_prefix):
            if not name or ":" in name:
                raise ValueError(f"{name!r}: a namespace or a prefix is not empty and has no ':'")

    # ── reading ────────────────────────────────────────────────────────────────────────────

    def claimed_tenant(self, session_id: Any) -> Optional[str]:
        """The tenant an id DECLARES, or ``None`` when it declares none (no colon).

        A turn whose id declares a tenant other than the request's must not load the state. A value
        that is no text declares the empty tenant, which is nobody's."""
        if not isinstance(session_id, str):
            return ""
        parts = session_id.split(":")
        if len(parts) < 2:
            return None
        return parts[1] if parts[0] in self.namespaces else parts[0]

    def has_issued_shape(self, value: Any) -> bool:
        """Is this EXACTLY the shape :meth:`issue` makes? Not proof that it made this one."""
        return (isinstance(value, str) and value.startswith(self.issued_prefix)
                and re.fullmatch(rf"[0-9a-f]{{{2 * _ISSUED_BYTES}}}",
                                 value[len(self.issued_prefix):]) is not None)

    def reject_reason(self, client_value: Any, tenant_id: str) -> str:
        """Which of :data:`REJECT_REASONS` it was, for a value the host has already decided not to
        resume as an issued id."""
        return self._reason(client_value, tenant_id, issued=self.has_issued_shape(client_value))

    def _reason(self, client_value: Any, tenant_id: str, *, issued: bool) -> str:
        # Only a TEXT declares a tenant. Any other value is a wrong shape, not somebody's id.
        if isinstance(client_value, str):
            claim = self.claimed_tenant(client_value)
            if claim is not None and claim != tenant_id:
                return "foreign_tenant"
        return "not_issued" if issued else "shape"

    # ── making ─────────────────────────────────────────────────────────────────────────────

    def issue(self) -> str:
        """A new id for an anonymous visitor: the prefix and 64 random bits."""
        return self.issued_prefix + secrets.token_hex(_ISSUED_BYTES)

    def actor_segment(self, actor: Any) -> str:
        """An actor's name as ONE segment: every space and every colon becomes ``_``. With the
        colon left in, the suffix of one actor could be the whole name of another."""
        return re.sub(r"[\s:]", "_", str(actor or "") or self.default_actor)

    def for_actor(self, namespace: str, tenant_id: str, actor: Any,
                  client_value: Any = None) -> "tuple[str, Optional[str]]":
        """``(the id of this actor's conversation, why the request's value was not used)``.

        The base is ``{namespace}:{tenant}:{actor}``. The request may bring nothing; a suffix
        (:data:`SUFFIX_RE`), which gives ``{base}:{suffix}``; or an id the host gave it, the base
        with or without a suffix, which stays as it is. Anything else gives the base and one of
        :data:`REJECT_REASONS`. Another actor's conversation in the same tenant is ``shape``.

        ``ValueError`` for a namespace that was not declared, and for a tenant id that is empty, has
        a colon or is the name of a namespace."""
        base = f"{self._opening(namespace, tenant_id)}:{self.actor_segment(actor)}"
        if client_value is None or client_value == "":
            return base, None
        if isinstance(client_value, str):
            if SUFFIX_RE.fullmatch(client_value):
                return f"{base}:{client_value}", None
            if client_value == base:
                return base, None
            if (client_value.startswith(base + ":")
                    and SUFFIX_RE.fullmatch(client_value[len(base) + 1:])):
                return client_value, None
        return base, self._reason(client_value, tenant_id, issued=False)

    def for_identity(self, namespace: str, tenant_id: str, identity_id: str) -> str:
        """``{namespace}:{tenant}:{identity}``, for a conversation no request names: the host holds
        both ids already. The identity goes in as it is, so do not make ids of :meth:`for_actor`
        under the same namespace. Raises as :meth:`for_actor` does."""
        return f"{self._opening(namespace, tenant_id)}:{identity_id}"

    def _opening(self, namespace: str, tenant_id: str) -> str:
        """``{namespace}:{tenant}``, the two segments :meth:`claimed_tenant` reads back."""
        if namespace not in self.namespaces:
            raise ValueError(f"namespace {namespace!r} is not declared: its ids would be read as "
                             f"those of a tenant with that name")
        if (not isinstance(tenant_id, str) or not tenant_id or ":" in tenant_id
                or tenant_id in self.namespaces):
            # Without the value: what comes here by mistake may be a whole session id.
            raise ValueError("a tenant id is a text that is not empty, has no ':' and is not the "
                             "name of a namespace")
        return f"{namespace}:{tenant_id}"
