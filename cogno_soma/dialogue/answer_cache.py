"""A repeated question answered from a stored reply, without running the pipeline.

The cheapest turn is the one you do not run. When a contact asks again what was already answered, the
stored reply goes out. A wrong stored reply is worse than a missing one, so every doubt here is a
MISS, and the turn runs.

**Whose answer it is.** :class:`AnswerScope` has six parts, all required: the tenant, the persona
that answers, the role the contact has, the contact, the room the reply goes to, and the version of
the knowledge the reply is made from. A reply given to an administrator is no answer for the guest
that the same person is tomorrow, and one given in private is no answer for a group. A scope with a
part missing has no key: nothing is looked up under it and nothing is stored. A hit is checked again
when it comes back: it has to carry the key that was asked for.

**For how long.** Until the knowledge changes, because the version is part of the key, and never
longer than ``max_age_s``. The age is counted by the caller's clock from the moment the answer was
stored, and an answer that does not say when that was has expired. :meth:`AnswerCache.invalidate`
drops everything of one company.

**Which messages it is for.** Only one that means the same in any conversation. "Yes", "the second
one" and "how much is that?" are answers to, or questions about, what came just before, and the reply
to one of them is no reply to the next (:func:`depends_on_the_conversation`). They are never stored
and never answered from here. Words do not tell the rest: "is there a discount?" is a whole question
about the subject of the last one, or about the offer the agent sent in the morning, or about the photo
it is written under. So the caller has to say five things about a message, and one it says nothing about
is not used (:class:`AnswerCache`). The first message of a visit is the only one it can be sure of
(:mod:`cogno_soma.dialogue.visit`), once the session is loaded.

**What a hit leaves behind.** A stamp in the session's state, :data:`SERVED_AT_KEY`, because no turn ran
and nothing else would say that the agent has just spoken. While the visit lasts, the message after it is
a message about that reply, and is not answered from here.

**When it is the same question.** When it is the same text (:func:`question_key`). The case of the first
letter, how much space there is between two words and the "?" and "." at the end say nothing, and those
are the only freedoms. An accent, a capital inside, a comma, a sign or a digit is another question, and
the answer to it may be another answer. So a paraphrase runs the turn. No model is asked how close two
questions are: "room for 2 students" is as close as it gets to "room for 3 students".

**What is stored.** Only a turn that did nothing and says nothing of a person. :func:`safe_to_store`
refuses a turn that wrote (on ANY attempt of the correction loop, not only on the one that survived),
that holds something for confirmation, that was blocked, or that carries one of the host's
``forbidden_keys``. It refuses one that called a tool, on any attempt, unless the host lists that tool
in ``cacheable_tools`` and the call worked: what a tool reads is a balance or somebody's appointments
until the host says that it is not. It refuses personal data, in the reply or in the question
(:func:`has_personal_data`), and a reply that says "today" or "now" (:func:`speaks_of_a_moment`),
which is about another day tomorrow; a question that says so is not used either. ``cacheable`` is the
host's own policy, required, and it can only refuse more.

**What a failure costs.** The store being down is a miss, or an answer not stored,
never the contact's turn. A line names the step and the class of the exception, never the question,
the scope or what the exception said.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, fields, replace
from typing import (Any, Callable, Collection, Mapping, MutableMapping, Optional, Protocol,
                    runtime_checkable)

from cogno_anima.security.detector import US_PATTERNS, default_detector
from cogno_anima.types import PipelineContext, committed_this_turn

from cogno_soma.dialogue._reading import (positive_int, positive_seconds, required_names, seconds,
                                          text as _text)
from cogno_soma.dialogue.checklist import BARE_ACKS

__all__ = ["FAILURE_STEPS", "SERVED_AT_KEY", "AnswerCache", "AnswerHit", "AnswerScope", "AnswerStore",
           "InMemoryAnswerStore", "depends_on_the_conversation", "has_personal_data", "question_key",
           "safe_to_store", "speaks_of_a_moment"]

logger = logging.getLogger(__name__)

#: The steps an ``on_failure`` hook is told about, a closed alphabet.
FAILURE_STEPS: "tuple[str, ...]" = ("lookup", "store", "policy", "clock", "stamp")

#: The key of the session's state under which a hit leaves the time (epoch seconds) it was served.
SERVED_AT_KEY = "answer_cache_served_at"

_LONGEST_QUESTION = 500      # characters: nobody types more than that twice, and every rule here reads it


#: What the absence of an id looks like once somebody has written it into a text.
_NOBODY = frozenset({"none", "null", "undefined"})
_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True, kw_only=True)
class AnswerScope:
    """Whose stored answers a turn may read. See the module. Every part is required, by name.

    ``persona_id`` is the persona whose words the reply is. Before the turn, that is the one the
    session is with. ``room`` is where the reply will be read: the id of the group, or a word of the
    host's for the private conversation. A part nobody knows is left empty, never guessed: the cache
    is then not used.

    ``knowledge_version`` is a text of the host's that changes whenever the answer could: with the
    knowledge the persona reads, its instructions, what this contact may read of them, the language
    it answers in. It is taken when the turn BEGINS, for the lookup and for the store: an answer
    written while the knowledge was changing then stays under the old version, where nobody looks.
    A host that has no such text has no cache."""

    tenant_id: str
    persona_id: str
    role: str
    contact_id: str
    room: str
    knowledge_version: str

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

    @staticmethod
    def _keys_of(tenant_id: str) -> str:
        """The text that every :attr:`key` of this tenant starts with, and no key of another."""
        return json.dumps([tenant_id], ensure_ascii=False)[:-1] + ", "


def _names_somebody(part: Any) -> bool:
    words = _WORD.findall(part.lower()) if isinstance(part, str) else []
    return bool(words) and _NOBODY.isdisjoint(words)


@dataclass(frozen=True)
class AnswerHit:
    """A stored answer, what it was stored under, and how it is to be delivered.

    ``question`` and ``scope`` are the two keys it was stored under, a :func:`question_key` and an
    :attr:`AnswerScope.key`. ``stored_at`` is when, in epoch seconds, and an answer that does not say
    (``0.0``) has expired. ``voice_gender``, ``text_only`` and ``language`` are
    how the persona that wrote it delivers a reply: a hit replays that persona's words, and another
    voice, or a voice where the tenant asked for text, would change who is speaking."""

    response: str
    question: str
    scope: str
    voice_gender: str = ""
    text_only: bool = False
    language: str = ""
    stored_at: float = 0.0


def question_key(question: Any) -> str:
    """The text of a question as it is compared, or ``""`` for one that asks nothing.

    It is the text itself. The case of the first letter, how much white space there is between two words
    or at the edges, and the "?" and "." at the end are the same whichever way they are typed, and
    nothing else is: "x*y" is not "x-y", "1.5" is not "15", and "avó" is neither "avo" nor "avô".

    The first letter is the first character, or the one after an opening "¿"."""
    words = " ".join(_text(question).split()).rstrip("?. ")
    at = 1 if words.startswith("¿") else 0
    first = words[at:at + 1]
    small = first.lower()
    # Two characters may have one lower case, "K" and the sign of the kelvin: only a pair is a pair.
    return words[:at] + (small if small.upper() == first else first) + words[at + 1:]


@runtime_checkable
class AnswerStore(Protocol):
    """Where the answers are, each one under two texts: ``scope``, an :attr:`AnswerScope.key`, and
    ``question``, a :func:`question_key`.

    Both are compared as they are, character by character. A database that takes "avó" for "avo", or "TI"
    for "Ti", needs a binary collation on the two columns: a hit has to carry the two keys that were
    asked for, and any other is refused."""

    async def lookup(self, scope: str, question: str) -> Optional[AnswerHit]:
        """The answer stored under the two, or ``None``."""

    async def put(self, scope: str, question: str, *, response: str, stored_at: float,
                  delivery: "Optional[Mapping[str, Any]]" = None) -> None:
        """Record an answer. The same question is refreshed in place, ``stored_at`` included."""

    async def invalidate(self, prefix: str) -> None:
        """Forget every entry whose scope starts with ``prefix``, which is compared as it is: no
        character of it is a pattern."""


class InMemoryAnswerStore:
    """The answers in this process. For development, tests and one worker.

    An answer that has expired is never served, and stays until it is asked again, pushed out or
    invalidated. ``max_per_scope`` answers per scope and ``max_scopes`` scopes, the one written longest
    ago out first; ``max_scopes=None`` is no limit, and the memory then grows with every contact that
    ever asked something. ``ValueError`` for a limit that is not an ``int`` of 1 or more."""

    def __init__(self, *, max_per_scope: int, max_scopes: Optional[int]) -> None:
        self._max = positive_int(max_per_scope, "max_per_scope")
        self._max_scopes = None if max_scopes is None else positive_int(max_scopes, "max_scopes")
        self._by_scope: "dict[str, dict[str, AnswerHit]]" = {}

    async def lookup(self, scope: str, question: str) -> Optional[AnswerHit]:
        return self._by_scope.get(scope, {}).get(question)

    async def put(self, scope: str, question: str, *, response: str, stored_at: float,
                  delivery: "Optional[Mapping[str, Any]]" = None) -> None:
        answers = self._by_scope.pop(scope, {})      # what is written goes to the end, and stays longest
        self._by_scope[scope] = answers
        said = answers.pop(question, None) or AnswerHit(response=response, question=question, scope=scope)
        if delivery:          # a refresh that brings none keeps the delivery already there
            said = replace(said, voice_gender=_text(delivery.get("voice_gender")),
                           text_only=bool(delivery.get("text_only")), language=_text(delivery.get("language")))
        answers[question] = replace(said, response=response, stored_at=stored_at)
        if len(answers) > self._max:
            del answers[next(iter(answers))]
        if self._max_scopes is not None and len(self._by_scope) > self._max_scopes:
            del self._by_scope[next(iter(self._by_scope))]

    async def invalidate(self, prefix: str) -> None:
        for scope in [scope for scope in self._by_scope if scope.startswith(prefix)]:
            del self._by_scope[scope]


# The words a message can be made of and still say nothing on its own (pt, en, es, without accents).
# Every word of one letter is one of them. A word too many here costs one turn that could have been
# spared.
_YES_AND_NO = """
    aceito agora ahora ah aqui cancela cancelar certa claro combinado concordo confirma
    confirmado confirmada confirmar confirmo continua continuar correta correto deixa depois entao
    envia enviar errada errado exatamente exato favor faz fazer fechado feito ja jamais joia legal
    manda mandar marca marcar nada nenhum nenhuma negativo nunca obg otimo pare pf pfv pode positivo
    prosseguir quero segue seguir ser show sera talvez tambem tudo vai vamos bem ne hum
    agree agreed ahead all cancel confirm confirmed continue cool correct course do done fine go good
    got great later maybe never no none nope not nothing now please proceed right send stop sure thank
    thanks thx wrong yeah yep yes yup
    acuerdo adelante bien bueno confirmada correcto dale gracias hazlo listo luego ninguna ninguno
    perfecto quiero quiza si supuesto vale"""
_POINTERS = """
    eu tu voce voces vc vcs ele ela eles elas nos me te lhe mim ti comigo contigo meu minha meus minhas
    seu sua seus suas nosso nossa dele dela deles delas esse essa esses essas este esta estes estas isso
    isto aquele aquela aqueles aquelas aquilo desse dessa deste desta disso nesse nessa neste nesta
    nisso daquele daquela mesmo mesma mesmos mesmas outro outra outros outras ambos ambas ai ali la qual
    quais quem que quando onde como quanto quanta quantos quantas porque pq
    i you he she it we they him her us them my mine your yours his hers our ours their theirs this that
    these those who whom whose which what when where why how much many both either neither same other
    others another there here
    yo usted ustedes el ella ellos ellas mi mio mia suyo suya ese esa eso esos esas esto estos aquel
    aquella mismo misma otro otra otros otras cual cuales quien cuando donde cuanto cuanta cuantos"""
_GLUE = """
    as os um uma uns umas de do da dos das em no na nas ao aos com sem para pra pro por pelo pela ou
    mas sao foi era
    the an of to in on at for with by and or but is are was be am pm
    los las un una unos unas del al en con sin pero es son"""
_NUMBERS = """
    zero dois duas tres quatro cinco seis sete oito nove dez onze doze treze quatorze catorze quinze
    dezesseis dezessete dezoito dezenove vinte trinta quarenta cinquenta sessenta setenta oitenta noventa
    cem cento mil meio meia primeiro primeira segundo segunda terceiro terceira quarto quarta quinto
    quinta sexto sexta ultimo ultima proximo proxima numero opcao item hora horas minutos min dia dias
    mes reais real feira sabado domingo hoje amanha ontem manha tarde noite janeiro fevereiro marco
    abril maio junho julho agosto setembro outubro novembro dezembro
    one ones two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
    seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand
    half first second third fourth fifth sixth last next number option hours minutes day days month
    dollars monday tuesday wednesday thursday friday saturday sunday today tomorrow yesterday morning
    afternoon night january february march april may june july august september october november december
    uno dos cuatro siete ocho nueve diez veinte cien primero tercero ultima numero opcion lunes martes
    miercoles jueves viernes hoy manana ayer enero febrero marzo mayo junio julio septiembre octubre
    noviembre diciembre"""
# Words that point at what was said before, as they are typed: "está" is the verb, "esta" may not be.
_POINTS_BACK = frozenset("""
    isso isto aquilo esse essa esses essas este esta estes estas aquele aquela aqueles aquelas
    desse dessa desses dessas deste desta destes destas disso disto daquele daquela daquilo
    nesse nessa nesses nessas neste nesta nestes nestas nisso nisto naquele naquela naquilo
    ele ela eles elas dele dela deles delas nele nela neles nelas
    mesmo mesma mesmos mesmas outro outra outros outras aí lá
    this that these those it its he him his she her hers they them their theirs same other another
    ese esa eso esos esas esto estos aquel aquella aquello aquellos aquellas
    él ella ellos ellas mismo misma mismos mismas otro otra otros otras allí ahí""".split())
_GOES_ON = frozenset("e ou mas então entao and or but so then y pero entonces".split())
_REPEATED = re.compile(r"(.)\1+")


def _bare(word: str) -> str:
    """Without accents, and with no letter twice in a row: a chat writes "siiim" and "okkk"."""
    plain = "".join(char for char in unicodedata.normalize("NFKD", word)
                    if not unicodedata.combining(char))
    return _REPEATED.sub(r"\1", plain)


_BARE = frozenset(_bare(word) for word in (
    *BARE_ACKS, *_YES_AND_NO.split(), *_POINTERS.split(), *_GLUE.split(), *_NUMBERS.split()))


def depends_on_the_conversation(message: Any) -> bool:
    """Does this message mean something only after the one before it (pt, en, es)?

    ``True`` for one with no word in it (a mark, an emoji), for one made of nothing but yes and no,
    pronouns, numbers, days and the words that join them, for one that begins by going on ("and on
    Saturday?"), and for one that points back at something ("how much is that one?").

    It reads words and not the conversation. A name, or "blue", sent in answer to a question is one it
    does not know, and so is a "yes" in another language: whoever knows that a question was open says
    ``context_dependent=True``."""
    words = _WORD.findall(unicodedata.normalize("NFC", _text(message)).lower())
    return (all(_says_nothing(word) for word in words)
            or words[0] in _GOES_ON or not _POINTS_BACK.isdisjoint(words))


def _says_nothing(word: str) -> bool:
    bare = _bare(word)
    return len(bare) < 2 or bare in _BARE or any(char.isnumeric() for char in word)


# "Today" and its like (pt, en, es, without accents).
_MOMENTS = frozenset(_bare(word) for word in """
    hoje amanha ontem anteontem agora proximo proxima proximos proximas
    today tonight tomorrow yesterday now next
    hoy manana ayer anoche ahora""".split())


def speaks_of_a_moment(message: Any) -> bool:
    """Does the text say "today", "tomorrow", "now", "next" or the like (pt, en, es)? The same words
    are about another day when the day is another, however young the answer is."""
    words = _WORD.findall(unicodedata.normalize("NFC", _text(message)).lower())
    return not _MOMENTS.isdisjoint(map(_bare, words))


_DETECTOR = default_detector(extra=US_PATTERNS)
_GROUPS_OF_DIGITS = re.compile(r"\d+(?:[\s./-]+\d+)+")


def has_personal_data(message: Any) -> bool:
    """Does ``cogno_anima``'s own detector find anything in this text, whatever its risk? A document,
    a card, a phone, an e-mail, a postal code, a password.

    A number with the shape of a document counts when its check digit is wrong, because one digit
    typed wrong does not make it nobody's, and so does a document whose digits are grouped in some
    other way ("529 982 247 25"), if the check digit is right. The phone of the shop is a phone. A name is not looked for, and neither is
    the document of a country the detector does not know: that is the host's policy to refuse."""
    written = _text(message)
    return bool(_DETECTOR.detect(written) or _DETECTOR.checksum_rejected(written)
                or any(map(_hides_a_document, _GROUPS_OF_DIGITS.findall(written))))


def _hides_a_document(run: str) -> bool:
    """Is there a document of 11 or 14 digits in this run of numbers, with others beside it or not?"""
    groups = re.findall(r"\d+", run)
    for first in range(len(groups)):
        digits = ""
        for group in groups[first:]:
            digits += group
            if len(digits) in (11, 14) and _DETECTOR.detect(digits):
                return True
            if len(digits) >= 14:
                break
    return False


def safe_to_store(ctx: PipelineContext, *, forbidden_keys: "Collection[str]",
                  cacheable_tools: "Collection[str]" = ()) -> bool:
    """May the reply of this finished turn be said again without running it? What every host needs;
    its own policy comes on top.

    ``forbidden_keys`` are the metadata keys with which the host marks a turn whose reply is true
    only once: a message it says it sent, a promise, a question the next turn has to answer. Any of
    them present and truthy refuses the turn, and so does a context whose metadata is no mapping.

    ``cacheable_tools`` are the tools whose result is the same for whoever asks and until the
    knowledge changes: a price list, the opening hours. A turn that called any other one is refused,
    and so is one in which a listed one failed. By default none is listed.

    The question is read in ``ctx.user_input``, and its risk in ``ctx.intent`` when the NER ran: any
    risk above ``NONE`` refuses."""
    result = ctx.superego_result
    if result is None or not _text(result.response).strip() or result.blocked is not False:
        return False
    if ctx.stop_reason not in (None, "", "completed") or committed_this_turn(ctx):
        return False
    # The proposal lives in the state this turn writes. Said again by a turn that writes none, it
    # asks for a "yes" that releases nothing.
    if ctx.ego_result is not None and ctx.ego_result.pending_confirmation:
        return False
    if not _called_only(ctx, required_names(cacheable_tools, "cacheable_tools")):
        return False
    if (speaks_of_a_moment(result.response) or has_personal_data(result.response)
            or has_personal_data(ctx.user_input)
            or (ctx.intent is not None and ctx.intent.pii_risk != "NONE")):
        return False
    return isinstance(ctx.metadata, Mapping) and not any(
        ctx.metadata.get(key) for key in required_names(forbidden_keys, "forbidden_keys"))


def _called_only(ctx: PipelineContext, listed: "frozenset[str]") -> bool:
    """Was every call of this turn, on any attempt and by a second agent too, to a listed tool, and
    did it work? Calls that cannot be read were to some other."""
    try:
        calls = list(ctx.turn_executions)
        for result in (ctx.ego_result, ctx.consult_result):
            calls += result.tools_executed if result is not None else []
        return all(call.tool in listed and call.ok is True for call in calls)
    except Exception:      # noqa: BLE001 - a record that cannot be read allows nothing
        return False


class AnswerCache:
    """The cache a host asks before a turn (:meth:`lookup`) and after it (:meth:`store`).

    Both take five facts about the message, as they were when it came in. One that was left out, or is of
    another type, is reported by a WARNING, and the cache is not used:

    * ``awaiting_confirmation``: does a proposal wait for the contact's "yes", then or now? Only the
      literal ``False`` goes on.
    * ``context_dependent``: is the message an answer to, or about, what came before it? The same.
    * ``attached_or_quoted``: does it carry more than its text: a photo, an audio, a file, the message it
      replies to or forwards? The same.
    * ``agent_sent``: what the agent sent in this conversation before the message, as a collection: a
      reply, a campaign, a reminder, whoever wrote it. How far back is the caller's to decide. Only an
      empty one goes on.
    * ``state``: the session's state, a mapping the host SAVES after a hit as it does after a turn. A hit
      writes :data:`SERVED_AT_KEY` in it, and one that carries the stamp of less than ``visit_s`` seconds
      ago is of a conversation this cache has spoken in.

    :func:`depends_on_the_conversation` keeps a message out whatever the caller says, and so do
    :func:`speaks_of_a_moment`, :func:`has_personal_data` and a length of more than 500 characters.

    ``visit_s`` is how long a visit lasts, the ``ttl`` of :func:`cogno_soma.dialogue.visit.new_visit`.

    ``max_age_s`` is how many seconds an answer lives, by ``clock``, which gives the time in epoch
    seconds (``time.time``). An answer that comes from later than now has no age and is not served.
    ``ValueError`` for an age or a visit that is no finite number above zero.

    ``cacheable`` is the host's policy over the finished turn, on top of :func:`safe_to_store`, which
    gets ``forbidden_keys`` and ``cacheable_tools``. Only the literal ``True`` stores.

    ``on_failure(step, exception)`` takes over the record of a failure, with a step of
    :data:`FAILURE_STEPS`. Without it, a WARNING says the step and the class of the exception."""

    def __init__(self, store: AnswerStore, *, max_age_s: float, visit_s: float, clock: "Callable[[], float]",
                 cacheable: "Callable[[PipelineContext], bool]", forbidden_keys: "Collection[str]",
                 cacheable_tools: "Collection[str]" = (),
                 on_failure: "Optional[Callable[[str, Exception], None]]" = None) -> None:
        self._store = store
        self._max_age, self._clock = positive_seconds(max_age_s, "max_age_s"), clock
        self._visit = positive_seconds(visit_s, "visit_s")
        self._cacheable = cacheable
        self._forbidden = required_names(forbidden_keys, "forbidden_keys")
        self._tools = required_names(cacheable_tools, "cacheable_tools")
        self._on_failure = on_failure

    async def lookup(self, scope: AnswerScope, text: str, *, awaiting_confirmation: Any = None,
                     context_dependent: Any = None, attached_or_quoted: Any = None, agent_sent: Any = None,
                     state: "Optional[MutableMapping[str, Any]]" = None) -> Optional[AnswerHit]:
        """The stored answer to this question for this scope, or ``None``. Never raises because the
        store did. A hit is stamped in ``state``, and one that cannot be is no hit."""
        key = self._key_of(scope)
        if key is None or not self._stands_alone(text, state, agent_sent, {
                "awaiting_confirmation": awaiting_confirmation, "context_dependent": context_dependent,
                "attached_or_quoted": attached_or_quoted}) or state is None:
            return None
        question, step = question_key(text), "lookup"
        try:
            hit = await self._store.lookup(key, question)
            now = self._now() if hit is not None else 0.0
            if hit is None or not self._is_ours(hit, key, question, now):
                return None
            step = "stamp"
            state[SERVED_AT_KEY] = now
            return hit
        except Exception as exc:      # noqa: BLE001 - a cache may always answer "I do not have it"
            self._failed(step, exc)
            return None

    async def store(self, scope: AnswerScope, text: str, ctx: PipelineContext, *,
                    awaiting_confirmation: Any = None, context_dependent: Any = None,
                    attached_or_quoted: Any = None, agent_sent: Any = None,
                    state: "Optional[MutableMapping[str, Any]]" = None,
                    delivery: "Optional[Mapping[str, Any]]" = None) -> bool:
        """Record the reply of a finished turn, if it may be said again. Says whether it did.

        The facts are those of the message the turn answered: the reply itself is not in ``agent_sent``,
        and ``state`` is the one the turn began with.

        ``delivery`` is how the persona delivers it: ``voice_gender``, ``text_only``,
        ``language``."""
        key = self._key_of(scope)
        if key is None or not self._stands_alone(text, state, agent_sent, {
                "awaiting_confirmation": awaiting_confirmation, "context_dependent": context_dependent,
                "attached_or_quoted": attached_or_quoted}):
            return False
        now = self._now()
        reply = self._storable_reply(ctx) if now else ""
        if not reply:
            return False
        try:
            await self._store.put(key, question_key(text), response=reply, stored_at=now, delivery=delivery)
        except Exception as exc:      # noqa: BLE001 - the reply is written and paid for
            self._failed("store", exc)
            return False
        return True

    async def invalidate(self, tenant_id: str) -> None:
        """Forget every stored answer of a company, whoever asked and whatever the version.

        For what has to be gone now. It does not take the place of the version: a turn that is
        running stores its answer after this returns. What the store raises goes through, because an
        answer that could not be dropped is still there. ``ValueError`` for a tenant that names
        nobody."""
        if not _names_somebody(tenant_id):
            raise ValueError("tenant_id: the id of a company")
        await self._store.invalidate(AnswerScope._keys_of(tenant_id))

    def _storable_reply(self, ctx: PipelineContext) -> str:
        """The reply of this turn, if it may be said again, else ``""``."""
        try:
            result = ctx.superego_result
            if (result is not None
                    and safe_to_store(ctx, forbidden_keys=self._forbidden, cacheable_tools=self._tools)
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

    def _stands_alone(self, text: Any, state: Any, agent_sent: Any, claims: "Mapping[str, Any]") -> bool:
        """Is this a message on its own, about nobody, and the first word in its conversation? What the
        caller left out is said once, whatever else keeps the message out."""
        kept = isinstance(state, MutableMapping)
        stamped = kept and SERVED_AT_KEY in state
        served = seconds(state[SERVED_AT_KEY]) if stamped else 0.0
        unknown = [claim for claim, value in claims.items() if not isinstance(value, bool)]
        if isinstance(agent_sent, (str, bytes)) or not isinstance(agent_sent, Collection):
            unknown.append("agent_sent")
        if not kept or (stamped and not served):
            unknown.append("state")
        for fact in unknown:
            logger.warning("answer_cache_fact_unknown fact=%s", fact)
        return (not unknown and not any(claims.values()) and len(agent_sent) == 0
                and (not stamped or self._now() - served >= self._visit)
                and len(_text(text)) <= _LONGEST_QUESTION and not speaks_of_a_moment(text)
                and not depends_on_the_conversation(text) and not has_personal_data(text))

    def _is_ours(self, hit: AnswerHit, key: str, question: str, now: float) -> bool:
        """The store is somebody else's code. What it returns has to be an answer, stored under this
        very scope and this very question. An answer that has expired is a miss and no fault of
        anybody's."""
        if getattr(hit, "scope", None) != key:
            reason = "scope"
        elif hit.question != question:
            reason = "question"
        elif not isinstance(hit.response, str) or not hit.response.strip():
            reason = "empty"
        elif not seconds(hit.stored_at):
            reason = "stored_at"
        else:
            return 0 <= now - hit.stored_at < self._max_age
        logger.warning("answer_cache_hit_refused reason=%s", reason)
        return False

    def _now(self) -> float:
        """The time by the caller's clock, or ``0.0`` when it does not say: nothing is stored then,
        and no answer is young enough."""
        try:
            return seconds(self._clock())
        except Exception as exc:      # noqa: BLE001 - see `lookup`
            self._failed("clock", exc)
            return 0.0

    def _failed(self, step: str, exc: Exception) -> None:
        if self._on_failure is None:
            logger.warning("answer_cache_failed step=%s error=%s", step, type(exc).__name__)
            return
        try:
            self._on_failure(step, exc)
        except Exception as again:      # noqa: BLE001 - a recorder never costs a turn
            logger.warning("answer_cache_failed step=%s error=%s", step, type(again).__name__)
