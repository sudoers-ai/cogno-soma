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
about the subject of the last one. So the caller has to say that a message does not depend on what came
before it, and one it says nothing about is not used. The first message of a visit is the only one it
can be sure of (:mod:`cogno_soma.dialogue.visit`), once the session is loaded. While a proposal waits for
the contact's "yes" the cache is out of the conversation altogether, and a caller that does not say
whether one waits is taken to have one.

**When it is the same question.** When it has the same words in the same order (:func:`same_question`).
Case, accents, spaces and most punctuation say nothing. A number, a name, a "not" or a "before" in the
place of an "after" is another word, and the answer to it is another answer, however close the two
vectors are: the vector can only refuse. So a paraphrase runs the turn.

**What is stored.** Only a turn that did nothing and says nothing of a person. :func:`safe_to_store`
refuses a turn that wrote (on ANY attempt of the correction loop, not only on the one that survived),
that holds something for confirmation, that was blocked, or that carries one of the host's
``forbidden_keys``. It refuses one that called a tool, on any attempt, unless the host lists that tool
in ``cacheable_tools`` and the call worked: what a tool reads is a balance or somebody's appointments
until the host says that it is not. It refuses personal data, in the reply or in the question
(:func:`has_personal_data`), and a reply that says "today" or "now" (:func:`speaks_of_a_moment`),
which is about another day tomorrow; a question that says so is not used either. ``cacheable`` is the
host's own policy, required, and it can only refuse more.

**What a failure costs.** The embedder or the store being down is a miss, or an answer not stored,
never the contact's turn. A line names the step and the class of the exception, never the question,
the scope or what the exception said.
"""

from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from dataclasses import dataclass, fields
from typing import (Any, Awaitable, Callable, Collection, Mapping, Optional, Protocol, Sequence,
                    runtime_checkable)

from cogno_anima.security.detector import US_PATTERNS, default_detector
from cogno_anima.types import PipelineContext, committed_this_turn

from cogno_soma.dialogue._reading import (positive_int, positive_seconds, required_names, seconds,
                                          text as _text)
from cogno_soma.dialogue.checklist import BARE_ACKS

__all__ = ["FAILURE_STEPS", "AnswerCache", "AnswerHit", "AnswerScope", "AnswerStore",
           "InMemoryAnswerStore", "depends_on_the_conversation", "has_personal_data", "safe_to_store",
           "same_question", "speaks_of_a_moment"]

logger = logging.getLogger(__name__)

#: The steps an ``on_failure`` hook is told about, a closed alphabet.
FAILURE_STEPS: "tuple[str, ...]" = ("lookup_embed", "lookup_store", "store_embed", "store_store",
                                    "policy", "clock")

_ROUNDING = 1e-6      # how far above 1 the arithmetic takes the cosine of two equal vectors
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
    """A stored answer, how close its question is, and how it is to be delivered.

    ``scope`` is the key it was stored under. ``stored_at`` is when, in epoch seconds, and an answer
    that does not say (``0.0``) has expired. ``voice_gender``, ``text_only`` and ``language`` are
    how the persona that wrote it delivers a reply: a hit replays that persona's words, and another
    voice, or a voice where the tenant asked for text, would change who is speaking."""

    response: str
    similarity: float
    question: str
    scope: str
    voice_gender: str = ""
    text_only: bool = False
    language: str = ""
    stored_at: float = 0.0


# The marks a chat leaves out and types twice. Any other character that is no letter, digit or space
# counts as a word: "%", "$", "+", "/", "(", an emoji.
_QUIET = r"""[.,;:!?¿¡…"'“”„‘’‚«»‹›*_~`´–—-]"""
_ASKED = re.compile(rf"\d+|[^\W\d_]+|{_QUIET}+(?:\s+{_QUIET}+)*|\S")
_NEGATIONS = frozenset("nao nunca jamais nem sem no not never without sin".split())


def same_question(one: Any, other: Any) -> bool:
    """Have the two the same words, in the same order?

    Case, spaces and punctuation are not compared, and a word typed without its accents is the word
    with them. "avó" and "avô", with an accent each, are two words. Punctuation counts where it
    changes what is asked: between two numbers ("5-6", "1.500"), in front of one ("-5"), a quotation
    mark after one (5' and 5"), and after a negation ("no, open it" is not "no open it").

    A text with no word in it is no question, and is the same as none."""
    return _same_words(_asked(one), _asked(other))


def _asked(question: Any) -> "list[str]":
    """The words of a question, in lower case, and the punctuation that counts."""
    found = list(_ASKED.finditer(unicodedata.normalize("NFC", _text(question)).lower()))
    return ["".join(token[0].split()) for at, token in enumerate(found)
            if not re.match(_QUIET, token[0])
            or _counts(token, found[at - 1] if at else None, found[at + 1] if at + 1 < len(found) else None)]


def _counts(mark: "re.Match[str]", before: "Optional[re.Match[str]]",
            after: "Optional[re.Match[str]]") -> bool:
    follows_a_number = before is not None and before[0].isdecimal()
    if after is not None and after[0].isdecimal() and (follows_a_number or mark.end() == after.start()):
        return True
    if follows_a_number and mark[0][0] in "'\"":
        return True
    return before is not None and after is not None and _unaccented(before[0]) in _NEGATIONS


def _same_words(mine: "Sequence[str]", theirs: "Sequence[str]") -> bool:
    return bool(mine) and len(mine) == len(theirs) and all(map(_same_word, mine, theirs))


def _same_word(one: str, other: str) -> bool:
    return one == other or _unaccented(one) == other or one == _unaccented(other)


def _unaccented(word: str) -> str:
    """A word of the Latin alphabet without its accents. In another alphabet the same marks make
    another letter, and the word stays as it is."""
    plain = "".join(char for char in unicodedata.normalize("NFD", word) if not unicodedata.combining(char))
    return plain if plain.isascii() else word


@runtime_checkable
class AnswerStore(Protocol):
    """Where the answers are. ``scope`` is an :attr:`AnswerScope.key`; an entry stored under one is
    never returned for another, and the hit says which one it came from."""

    async def lookup(self, scope: str, embedding: "Sequence[float]", *, text: str,
                     threshold: float) -> Optional[AnswerHit]:
        """The best match at ``threshold`` or above, or ``None``. ``text`` is there to look only among
        the entries that ask the :func:`same_question`: a hit that does not is no hit."""

    async def put(self, scope: str, embedding: "Sequence[float]", *, text: str, response: str,
                  stored_at: float, delivery: "Optional[Mapping[str, Any]]" = None) -> None:
        """Record an answer. The same question is refreshed in place, ``stored_at`` included."""

    async def invalidate(self, prefix: str) -> None:
        """Forget every entry whose scope starts with ``prefix``, which is compared as it is: no
        character of it is a pattern."""


def _cosine(a: "Sequence[float]", b: "Sequence[float]") -> float:
    if len(a) != len(b):
        return 0.0
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


@dataclass
class _Entry:
    text: str
    words: "list[str]"
    embedding: "list[float]"
    response: str
    stored_at: float = 0.0
    voice_gender: str = ""
    text_only: bool = False
    language: str = ""

    def deliver_as(self, delivery: "Mapping[str, Any]") -> None:
        self.voice_gender = _text(delivery.get("voice_gender"))
        self.text_only = bool(delivery.get("text_only"))
        self.language = _text(delivery.get("language"))


class InMemoryAnswerStore:
    """Brute-force cosine inside a scope, in this process. For development, tests and one worker.

    An answer that has expired is never served, and stays until it is asked again, pushed out or
    invalidated. ``max_per_scope`` answers per scope, the oldest out first. ``max_scopes`` scopes, the
    one written longest ago out first; ``None`` is no limit, and the memory then grows with every contact that
    ever asked something. ``ValueError`` for a limit that is not an ``int`` of 1 or more."""

    def __init__(self, *, max_per_scope: int, max_scopes: Optional[int]) -> None:
        self._max = positive_int(max_per_scope, "max_per_scope")
        self._max_scopes = None if max_scopes is None else positive_int(max_scopes, "max_scopes")
        self._by_scope: "dict[str, list[_Entry]]" = {}

    async def lookup(self, scope: str, embedding: "Sequence[float]", *, text: str,
                     threshold: float) -> Optional[AnswerHit]:
        needle, words = text.strip().lower(), _asked(text)
        best: "Optional[AnswerHit]" = None
        for entry in self._by_scope.get(scope, ()):
            if not _same_words(entry.words, words):
                continue
            same = entry.text.strip().lower() == needle       # the same text is a certain match
            similarity = 1.0 if same else _cosine(embedding, entry.embedding)
            if similarity >= threshold and (
                    best is None or (similarity, entry.stored_at) > (best.similarity, best.stored_at)):
                best = AnswerHit(response=entry.response, similarity=similarity,
                                 question=entry.text, scope=scope, stored_at=entry.stored_at,
                                 voice_gender=entry.voice_gender, text_only=entry.text_only,
                                 language=entry.language)
        return best

    async def put(self, scope: str, embedding: "Sequence[float]", *, text: str, response: str,
                  stored_at: float, delivery: "Optional[Mapping[str, Any]]" = None) -> None:
        bucket = self._by_scope.pop(scope, [])
        self._by_scope[scope] = bucket
        words = _asked(text)
        entry = next((e for e in bucket if _same_words(e.words, words)), None)
        if entry is None:
            entry = _Entry(text=text, words=words, embedding=[], response="")
            bucket.append(entry)
        entry.text, entry.words, entry.embedding, entry.response = text, words, list(embedding), response
        entry.stored_at = stored_at
        if delivery:          # a refresh that brings none keeps the delivery already there
            entry.deliver_as(delivery)
        if len(bucket) > self._max:
            del bucket[0]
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

    Both take two facts about the conversation, and both have to be the literal ``False`` for the cache
    to be used at all. One that is no boolean, or was left out, is reported by a WARNING.
    ``awaiting_confirmation`` is whether a proposal waits for the contact's "yes", when the message came
    in or now. ``context_dependent`` is whether this message is an answer to, or about, what came before
    it. :func:`depends_on_the_conversation` keeps a message out whatever the caller says, and so do
    :func:`speaks_of_a_moment`, :func:`has_personal_data` and a length of more than 500 characters.

    ``embed`` turns a question into a vector. ``None`` from it means "not available", which is a
    miss that somebody else has already reported.

    ``threshold`` is the cosine a stored question needs on top of the :func:`same_question`: above 0
    and up to 1, or ``ValueError``.

    ``max_age_s`` is how many seconds an answer lives, by ``clock``, which gives the time in epoch
    seconds (``time.time``). An answer that comes from later than now has no age and is not served.
    ``ValueError`` for an age that is no finite number above zero.

    ``cacheable`` is the host's policy over the finished turn, on top of :func:`safe_to_store`, which
    gets ``forbidden_keys`` and ``cacheable_tools``. Only the literal ``True`` stores.

    ``on_failure(step, exception)`` takes over the record of a failure, with a step of
    :data:`FAILURE_STEPS`. Without it, a WARNING says the step and the class of the exception."""

    def __init__(self, store: AnswerStore, *,
                 embed: "Callable[[str], Awaitable[Optional[Sequence[float]]]]", threshold: float,
                 max_age_s: float, clock: "Callable[[], float]",
                 cacheable: "Callable[[PipelineContext], bool]", forbidden_keys: "Collection[str]",
                 cacheable_tools: "Collection[str]" = (),
                 on_failure: "Optional[Callable[[str, Exception], None]]" = None) -> None:
        if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not 0 < threshold <= 1):
            raise ValueError("threshold: a cosine above 0 and up to 1")
        self._store, self._embed, self._threshold = store, embed, float(threshold)
        self._max_age, self._clock = positive_seconds(max_age_s, "max_age_s"), clock
        self._cacheable = cacheable
        self._forbidden = required_names(forbidden_keys, "forbidden_keys")
        self._tools = required_names(cacheable_tools, "cacheable_tools")
        self._on_failure = on_failure

    async def lookup(self, scope: AnswerScope, text: str, *, awaiting_confirmation: Any = None,
                     context_dependent: Any = None) -> Optional[AnswerHit]:
        """The stored answer to this question for this scope, or ``None``. Never raises because the
        embedder or the store did."""
        key = self._key_of(scope)
        if key is None or not self._stands_alone(text, awaiting_confirmation, context_dependent):
            return None
        embedding = await self._vector(text, "lookup_embed")
        if embedding is None:
            return None
        try:
            hit = await self._store.lookup(key, embedding, text=text, threshold=self._threshold)
            return hit if hit is None or self._is_ours(hit, key, text) else None
        except Exception as exc:      # noqa: BLE001 - a cache may always answer "I do not have it"
            self._failed("lookup_store", exc)
            return None

    async def store(self, scope: AnswerScope, text: str, ctx: PipelineContext, *,
                    awaiting_confirmation: Any = None, context_dependent: Any = None,
                    delivery: "Optional[Mapping[str, Any]]" = None) -> bool:
        """Record the reply of a finished turn, if it may be said again. Says whether it did.

        ``delivery`` is how the persona delivers it: ``voice_gender``, ``text_only``,
        ``language``."""
        key = self._key_of(scope)
        if key is None or not self._stands_alone(text, awaiting_confirmation, context_dependent):
            return False
        now = self._now()
        reply = self._storable_reply(ctx) if now else ""
        embedding = await self._vector(text, "store_embed") if reply else None
        if embedding is None:
            return False
        try:
            await self._store.put(key, embedding, text=text, response=reply, stored_at=now,
                                  delivery=delivery)
        except Exception as exc:      # noqa: BLE001 - the reply is written and paid for
            self._failed("store_store", exc)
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
        """The reply of this turn, if it may be said again, else ``""``. Read here, with the turn
        that was allowed, and not after the embedder: what changes meanwhile was not looked at."""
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

    @staticmethod
    def _stands_alone(text: Any, awaiting_confirmation: Any, context_dependent: Any) -> bool:
        """Is this a message on its own, about nobody, where nothing waits for a "yes"?"""
        if not isinstance(awaiting_confirmation, bool):
            logger.warning("answer_cache_hold_unknown")
        if not isinstance(context_dependent, bool):
            logger.warning("answer_cache_context_unknown")
        return (awaiting_confirmation is False and context_dependent is False
                and len(_text(text)) <= _LONGEST_QUESTION and not speaks_of_a_moment(text)
                and not depends_on_the_conversation(text) and not has_personal_data(text))

    def _is_ours(self, hit: AnswerHit, key: str, text: str) -> bool:
        """The store is somebody else's code. What it returns has to be an answer, stored under this
        very scope, and as close as was asked. Above 1 it is no cosine: a distance, or a
        percentage. An answer that has expired, and the answer to another question, which is
        what a store that only compares vectors returns, are misses and no fault of anybody's."""
        if getattr(hit, "scope", None) != key:
            reason = "scope"
        elif not self._threshold <= hit.similarity <= 1 + _ROUNDING:     # NaN is neither
            reason = "similarity"
        elif not isinstance(hit.response, str) or not hit.response.strip():
            reason = "empty"
        elif not seconds(hit.stored_at):
            reason = "stored_at"
        else:
            return (0 <= self._now() - hit.stored_at < self._max_age
                    and same_question(hit.question, text))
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
