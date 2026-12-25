"""Whether a tool on this turn's table already answers for the DOMAIN of the request.

The scope guard is a classifier, and the same sentence can be allowed one day and refused the next. A
request about a domain that a tool of this very turn speaks for does not need that opinion, so a host
may skip the guard for it. That is all this rule can do: it takes a question away from the guard and
never gives a refusal of its own.

**It opens only when all of this holds** (:func:`opens_by_domain`):

* the turn is a request, by the host's own set of ``intents``;
* it names at least one domain besides ``FALLBACK_DOMAIN``, which is the absence of one;
* EVERY domain it names is declared by a tool this turn OFFERS. A table nobody looked at authorises
  nothing.

**Who declares.** A row of the host's table (:class:`DomainRow`) says which of its tools speak for
its domains. A row with no such tool is CLOSED: its domain covers more than its tools answer, and no
one opens it. A tool with no domain of its own, one that reads the tenant's documents, is named in
``reach_speakers``: it speaks for the open domains of the modules this turn can reach.

**What it leaves open.** The domains are what a model named. One it names wrongly opens the turn it
is on, wherever a tool declares that domain, and so does a request of that domain the persona would
rather not take. The judge, the persona's limits and the permissions of the tools are untouched.

Pure. Every argument is required, and each one missing or unreadable means that the guard runs.
"""

from __future__ import annotations

from typing import Any, Collection, Iterable, Mapping, Optional, Protocol, Sequence

from cogno_anima.vocab import FALLBACK_DOMAIN

from cogno_soma.dialogue._reading import names

__all__ = ["DomainRow", "declared_domains", "openable_domains", "opens_by_domain"]


class DomainRow(Protocol):
    """One module of the application: its name, the domains it is about, and which of its tools
    speak for them."""

    @property
    def name(self) -> str: ...

    @property
    def domains(self) -> "Collection[str]": ...

    @property
    def domain_tools(self) -> "Collection[str]": ...


def openable_domains(modules: "Iterable[str]", *, table: "Sequence[DomainRow]"
                     ) -> "frozenset[str]":
    """The domains of these ``modules`` that some tool is allowed to speak for."""
    wanted = names(modules)
    return frozenset(domain for row in table if row.name in wanted and names(row.domain_tools)
                     for domain in names(row.domains))


def declared_domains(offered_tools: "Iterable[str]", *, reach_modules: "Iterable[str]",
                     reach_speakers: "Collection[str]", table: "Sequence[DomainRow]"
                     ) -> "Mapping[str, frozenset[str]]":
    """Offered tool to the domains it speaks for. Only the tools that speak for one."""
    offered = names(offered_tools)
    out: "dict[str, frozenset[str]]" = {}
    for row in table:
        for tool in offered & names(row.domain_tools):
            out[tool] = out.get(tool, frozenset()) | names(row.domains)
    reach = openable_domains(reach_modules, table=table)
    for tool in offered & names(reach_speakers):
        out[tool] = out.get(tool, frozenset()) | reach
    return {tool: domains for tool, domains in out.items() if domains}


def opens_by_domain(domains: "Optional[Iterable[Any]]", *, intent_class: Any,
                    intents: "Collection[str]", offered_tools: "Optional[Iterable[str]]",
                    reach_modules: "Iterable[str]", reach_speakers: "Collection[str]",
                    table: "Sequence[DomainRow]") -> "tuple[str, ...]":
    """The domains this turn names, in their order, when the table declares ALL of them, and the
    guard may be skipped. ``()`` for every condition that fails, and the guard runs.

    ``offered_tools`` is the table as it was looked at, after the permissions; ``None`` is a table
    nobody looked at. A domain that is blank, or no text, is one that nobody can declare."""
    if not isinstance(intent_class, str) or intent_class.upper() not in names(intents):
        return ()
    if isinstance(domains, str):
        return ()
    said = [domain.strip().upper() if isinstance(domain, str) else ""
            for domain in domains or ()]
    named = tuple(dict.fromkeys(domain for domain in said if domain != FALLBACK_DOMAIN))
    declared = frozenset().union(*declared_domains(
        offered_tools or (), reach_modules=reach_modules, reach_speakers=reach_speakers,
        table=table).values())
    return named if "" not in named and declared.issuperset(named) else ()
