"""A repeated question answered from a stored reply, without running the pipeline.

The cheapest turn is the one you do not run. When a contact asks again what was already answered, the
stored reply goes out. A wrong stored reply is worse than a missing one, so every doubt here is a
MISS, and the turn runs.

**Whose answer it is.** :class:`AnswerScope` has five parts, all required: the tenant, the persona
that answers, the role the contact has, the contact, and the room the reply goes to. A reply given to
an administrator is no answer for the guest that the same person is tomorrow, and one given in private
is no answer for a group. A scope with a part missing has no key: nothing is looked up under it and
nothing is stored. A hit is checked again when it comes back: it has to carry the key that was asked
for.

**What is stored.** Only a turn that did nothing. :func:`safe_to_store` refuses a turn that wrote
(on ANY attempt of the correction loop, not only on the one that survived), that holds something for
confirmation, that was blocked, or that carries one of the host's ``forbidden_keys``. ``cacheable``
is the host's own policy, required, and it can only refuse more. An answer that was true for a moment
(a balance, today's appointments) is the policy's to refuse: nothing here expires.

**What a failure costs.** The embedder or the store being down is a miss, or an answer not stored,
never the contact's turn. A line names the step and the class of the exception, never the question,
the scope or what the exception said.
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, fields
from typing import (Any, Awaitable, Callable, Collection, Mapping, Optional, Protocol, Sequence,
                    runtime_checkable)

from cogno_anima.types import PipelineContext, committed_this_turn

from cogno_soma.dialogue._reading import positive_int, required_names, text as _text

__all__ = ["FAILURE_STEPS", "AnswerCache", "AnswerHit", "AnswerScope", "AnswerStore",
           "InMemoryAnswerStore", "safe_to_store"]

logger = logging.getLogger(__name__)

#: The steps an ``on_failure`` hook is told about, a closed alphabet.
FAILURE_STEPS: "tuple[str, ...]" = ("lookup_embed", "lookup_store", "store_embed", "store_store",
                                    "policy")

_ROUNDING = 1e-6      # how far above 1 the arithmetic takes the cosine of two equal vectors


#: What the absence of an id looks like once somebody has written it into a text.
_NOBODY = frozenset({"none", "null", "undefined"})
_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True, kw_only=True)
class AnswerScope:
    """Whose stored answers a turn may read. See the module. Every part is required, by name.

    ``persona_id`` is the persona whose words the reply is. Before the turn, that is the one the
    session is with. ``room`` is where the reply will be read: the id of the group, or a word of the
    host's for the private conversation. A part nobody knows is left empty, never guessed: the cache
    is then not used."""

    tenant_id: str
    persona_id: str
    role: str
    contact_id: str
    room: str

    @property
    def missing(self) -> str:
        """The first part that names nobody, or ``""``: what is no text, a text without a letter or a
        digit, and one with the word ``None``, ``null`` or ``undefined`` in it, which is how an id that
        was not there comes out of a format string. Two contacts without an id are not one contact."""
        return next((part.name for part in fields(self)
                     if not _names_somebody(getattr(self, part.name))), "")

    @property
    def key(self) -> Optional[str]:
        """The key of this scope in a store, or ``None`` when a part of it is :attr:`missing`.

        The parts are compared as they are, case and spaces included, and written so that no two
        scopes share a key, whatever is inside them: with a separator, tenant ``a:b`` and persona
        ``c`` would be tenant ``a`` and persona ``b:c``."""
        if self.missing:
            return None
        return json.dumps([getattr(self, part.name) for part in fields(self)], ensure_ascii=False)


def _names_somebody(part: Any) -> bool:
    words = _WORD.findall(part.lower()) if isinstance(part, str) else []
    return bool(words) and _NOBODY.isdisjoint(words)


@dataclass(frozen=True)
class AnswerHit:
    """A stored answer, how close its question is, and how it is to be delivered.

    ``scope`` is the key it was stored under. ``voice_gender``, ``text_only`` and ``language`` are
    how the persona that wrote it delivers a reply: a hit replays that persona's words, and another
    voice, or a voice where the tenant asked for text, would change who is speaking."""

    response: str
    similarity: float
    question: str
    scope: str
    voice_gender: str = ""
    text_only: bool = False
    language: str = ""


@runtime_checkable
class AnswerStore(Protocol):
    """Where the answers are. ``scope`` is an :attr:`AnswerScope.key`; an entry stored under one is
    never returned for another, and the hit says which one it came from."""

    async def lookup(self, scope: str, embedding: "Sequence[float]", *, text: str,
                     threshold: float) -> Optional[AnswerHit]:
        """The best match at ``threshold`` or above, or ``None``."""

    async def put(self, scope: str, embedding: "Sequence[float]", *, text: str, response: str,
                  delivery: "Optional[Mapping[str, Any]]" = None) -> None:
        """Record an answer. An identical question is refreshed in place."""


def _cosine(a: "Sequence[float]", b: "Sequence[float]") -> float:
    if len(a) != len(b):
        return 0.0
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


@dataclass
class _Entry:
    text: str
    embedding: "list[float]"
    response: str
    voice_gender: str = ""
    text_only: bool = False
    language: str = ""

    def deliver_as(self, delivery: "Mapping[str, Any]") -> None:
        self.voice_gender = _text(delivery.get("voice_gender"))
        self.text_only = bool(delivery.get("text_only"))
        self.language = _text(delivery.get("language"))


class InMemoryAnswerStore:
    """Brute-force cosine inside a scope, in this process. For development, tests and one worker.

    ``max_per_scope`` answers per scope, the oldest out first. ``max_scopes`` scopes, the one written
    longest ago out first; ``None`` is no limit, and the memory then grows with every contact that
    ever asked something. ``ValueError`` for a limit that is not an ``int`` of 1 or more."""

    def __init__(self, *, max_per_scope: int, max_scopes: Optional[int]) -> None:
        self._max = positive_int(max_per_scope, "max_per_scope")
        self._max_scopes = None if max_scopes is None else positive_int(max_scopes, "max_scopes")
        self._by_scope: "dict[str, list[_Entry]]" = {}

    async def lookup(self, scope: str, embedding: "Sequence[float]", *, text: str,
                     threshold: float) -> Optional[AnswerHit]:
        needle = text.strip().lower()
        best: "Optional[AnswerHit]" = None
        for entry in self._by_scope.get(scope, ()):
            same = entry.text.strip().lower() == needle       # the same text is a certain match
            similarity = 1.0 if same else _cosine(embedding, entry.embedding)
            if similarity >= threshold and (best is None or similarity > best.similarity):
                best = AnswerHit(response=entry.response, similarity=similarity,
                                 question=entry.text, scope=scope,
                                 voice_gender=entry.voice_gender, text_only=entry.text_only,
                                 language=entry.language)
        return best

    async def put(self, scope: str, embedding: "Sequence[float]", *, text: str, response: str,
                  delivery: "Optional[Mapping[str, Any]]" = None) -> None:
        bucket = self._by_scope.pop(scope, [])
        self._by_scope[scope] = bucket
        needle = text.strip().lower()
        entry = next((e for e in bucket if e.text.strip().lower() == needle), None)
        if entry is None:
            entry = _Entry(text=text, embedding=[], response="")
            bucket.append(entry)
        entry.embedding, entry.response = list(embedding), response
        if delivery:          # a refresh that brings none keeps the delivery already there
            entry.deliver_as(delivery)
        if len(bucket) > self._max:
            del bucket[0]
        if self._max_scopes is not None and len(self._by_scope) > self._max_scopes:
            del self._by_scope[next(iter(self._by_scope))]


def safe_to_store(ctx: PipelineContext, *, forbidden_keys: "Collection[str]") -> bool:
    """May the reply of this finished turn be said again without running it? What every host needs;
    its own policy comes on top.

    ``forbidden_keys`` are the metadata keys with which the host marks a turn whose reply is true
    only once: a message it says it sent, a promise, a question the next turn has to answer. Any of
    them present and truthy refuses the turn, and so does a context whose metadata is no mapping."""
    result = ctx.superego_result
    if result is None or not _text(result.response).strip() or result.blocked is not False:
        return False
    if ctx.stop_reason not in (None, "", "completed") or committed_this_turn(ctx):
        return False
    # The proposal lives in the state this turn writes. Said again by a turn that writes none, it
    # asks for a "yes" that releases nothing.
    if ctx.ego_result is not None and ctx.ego_result.pending_confirmation:
        return False
    return isinstance(ctx.metadata, Mapping) and not any(
        ctx.metadata.get(key) for key in required_names(forbidden_keys, "forbidden_keys"))


class AnswerCache:
    """The cache a host asks before a turn (:meth:`lookup`) and after it (:meth:`store`).

    ``embed`` turns a question into a vector. ``None`` from it means "not available", which is a
    miss that somebody else has already reported.

    ``threshold`` is the cosine a stored question needs to be the same question: above 0 and up to 1,
    or ``ValueError``. High: at 0.8 two questions about the same subject are one.

    ``cacheable`` is the host's policy over the finished turn, on top of :func:`safe_to_store`. Only
    the literal ``True`` stores.

    ``on_failure(step, exception)`` takes over the record of a failure, with a step of
    :data:`FAILURE_STEPS`. Without it, a WARNING says the step and the class of the exception."""

    def __init__(self, store: AnswerStore, *,
                 embed: "Callable[[str], Awaitable[Optional[Sequence[float]]]]", threshold: float,
                 cacheable: "Callable[[PipelineContext], bool]", forbidden_keys: "Collection[str]",
                 on_failure: "Optional[Callable[[str, Exception], None]]" = None) -> None:
        if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not 0 < threshold <= 1):
            raise ValueError("threshold: a cosine above 0 and up to 1")
        self._store, self._embed, self._threshold = store, embed, float(threshold)
        self._cacheable = cacheable
        self._forbidden = required_names(forbidden_keys, "forbidden_keys")
        self._on_failure = on_failure

    async def lookup(self, scope: AnswerScope, text: str) -> Optional[AnswerHit]:
        """The stored answer to this question for this scope, or ``None``. Never raises because the
        embedder or the store did."""
        key = self._key_of(scope)
        if key is None or not _text(text).strip():
            return None
        embedding = await self._vector(text, "lookup_embed")
        if embedding is None:
            return None
        try:
            hit = await self._store.lookup(key, embedding, text=text, threshold=self._threshold)
            return hit if hit is None or self._is_ours(hit, key) else None
        except Exception as exc:      # noqa: BLE001 - a cache may always answer "I do not have it"
            self._failed("lookup_store", exc)
            return None

    async def store(self, scope: AnswerScope, text: str, ctx: PipelineContext, *,
                    delivery: "Optional[Mapping[str, Any]]" = None) -> bool:
        """Record the reply of a finished turn, if it may be said again. Says whether it did.

        ``delivery`` is how the persona delivers it: ``voice_gender``, ``text_only``,
        ``language``."""
        key = self._key_of(scope)
        if key is None or not _text(text).strip():
            return False
        reply = self._storable_reply(ctx)
        embedding = await self._vector(text, "store_embed") if reply else None
        if embedding is None:
            return False
        try:
            await self._store.put(key, embedding, text=text, response=reply, delivery=delivery)
        except Exception as exc:      # noqa: BLE001 - the reply is written and paid for
            self._failed("store_store", exc)
            return False
        return True

    def _storable_reply(self, ctx: PipelineContext) -> str:
        """The reply of this turn, if it may be said again, else ``""``. Read here, with the turn
        that was allowed, and not after the embedder: what changes meanwhile was not looked at."""
        try:
            result = ctx.superego_result
            if (result is not None and safe_to_store(ctx, forbidden_keys=self._forbidden)
                    and self._cacheable(ctx) is True):
                return result.response
        except Exception as exc:      # noqa: BLE001 - a policy that failed did not allow anything
            self._failed("policy", exc)
        return ""

    @staticmethod
    def _key_of(scope: AnswerScope) -> Optional[str]:
        if not isinstance(scope, AnswerScope):
            logger.warning("answer_cache_scope_refused part=%s", "scope")
            return None
        if scope.missing:
            logger.warning("answer_cache_scope_refused part=%s", scope.missing)
        return scope.key

    def _is_ours(self, hit: AnswerHit, key: str) -> bool:
        """The store is somebody else's code. What it returns has to be an answer, stored under this
        very scope, and as close as was asked. Above 1 it is no cosine: a distance, or a
        percentage."""
        if getattr(hit, "scope", None) != key:
            reason = "scope"
        elif not self._threshold <= hit.similarity <= 1 + _ROUNDING:     # NaN is neither
            reason = "similarity"
        elif not isinstance(hit.response, str) or not hit.response.strip():
            reason = "empty"
        else:
            return True
        logger.warning("answer_cache_hit_refused reason=%s", reason)
        return False

    async def _vector(self, text: str, step: str) -> "Optional[list[float]]":
        try:
            raw = await self._embed(text)
            return None if raw is None else [float(x) for x in raw]
        except Exception as exc:      # noqa: BLE001 - see `lookup`
            self._failed(step, exc)
            return None

    def _failed(self, step: str, exc: Exception) -> None:
        if self._on_failure is None:
            logger.warning("answer_cache_failed step=%s error=%s", step, type(exc).__name__)
            return
        try:
            self._on_failure(step, exc)
        except Exception as again:      # noqa: BLE001 - a recorder never costs a turn
            logger.warning("answer_cache_failed step=%s error=%s", step, type(again).__name__)
