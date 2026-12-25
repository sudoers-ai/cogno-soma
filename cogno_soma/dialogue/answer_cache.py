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
stored, and an answer that does not say when that was has expired. So has one from the future, and so
has every one stored before a clock was seen to go back: by how much it was wrong, and since when,
nobody knows. :meth:`AnswerCache.invalidate` drops everything of one company.

**Which messages it is for.** Only one that means the same in any conversation. "Yes", "the second
one" and "how much is that?" are answers to, or questions about, what came just before, and the reply
to one of them is no reply to the next (:func:`depends_on_the_conversation`). They are never stored
and never answered from here, and neither is a message that only greets: "hi" in the evening would
get the "good morning" of the morning. Words do not tell the rest: "is there a discount?" is a whole question
about the subject of the last one, or about the offer the agent sent in the morning, or about the photo
it is written under. So the caller has to say five things about a message, and one it says nothing about
is not used (:class:`AnswerCache`). The first message of a visit is the only one it can be sure of
(:mod:`cogno_soma.dialogue.visit`), once the session is loaded.

**What a hit leaves behind.** A stamp in the session's state, :data:`SERVED_AT_KEY`, because no turn ran
and nothing else would say that the agent has just spoken. While the visit lasts, the message after it is
a message about that reply, and is not answered from here.

**What it is worth.** The first message of a visit repeats one that began an earlier visit, on the same day
(:class:`AnswerScope`). So every hit is older than a visit is long, and most conversations have none. Count
those repeats in the messages a deployment already has before the cache is turned on.

**When it is the same question.** When it is the same text (:func:`question_key`). The case of the first
letter, how much space there is between two words and the "?" and "." at the end say nothing, and those
are the only freedoms. An accent, a capital inside, a comma, a sign or a digit is another question, and
the answer to it may be another answer. So a paraphrase runs the turn. No model is asked how close two
questions are: "room for 2 students" is as close as it gets to "room for 3 students".

**What is stored.** Only a turn that did nothing. :func:`safe_to_store` refuses a turn that wrote (on ANY
attempt of the correction loop, not only on the one that survived), that holds something for
confirmation, that was blocked, not approved, cut short or handed to a person, or that carries one of the
host's ``forbidden_keys``. It refuses one that called a tool, on any attempt, unless the host lists that
tool in ``cacheable_tools`` and the call worked: what a tool reads is a balance or somebody's
appointments until the host says that it is not. It refuses the FORMATS of personal data that
:func:`has_personal_data` lists, in the reply or in the question, and a reply that says "today", "in 40
minutes" or "until six" (:func:`speaks_of_a_moment`), which is about another moment when it is said again;
a question that says so is not used either. ``cacheable`` is the host's own policy, required, and it can
only refuse more.

A stored reply may still say something personal in words of no such format: a name, an illness, a
balance. It is only ever served to the person who asked, by the scope. Whoever can read the store reads it.

**What a failure costs.** The store being down is a miss, or an answer not stored, never the contact's
turn. A line names the step and the class of the exception, never the question, the scope or what the
exception said.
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
_LONGEST_REPLY = 4096        # characters: what a chat sends in one message


#: What the absence of an id looks like once somebody has written it into a text.
_NOBODY = frozenset({"none", "null", "undefined"})
_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True, kw_only=True)
class AnswerScope:
    """Whose stored answers a turn may read. See the module. Every part is required, by name.

    ``persona_id`` is the persona whose words the reply is. Before the turn, that is the one the
    session is with. ``room`` is where the reply will be read: the id of the group, or a word of the
    host's for the private conversation, with the channel in it, because a reply written for a chat is
    none for a telephone call. A part nobody knows is left empty, never guessed: the cache is then not
    used. Whoever has an id of their own may be answered from here, a visitor of the page included.

    ``knowledge_version`` is a text of the host's that changes whenever the answer could: with the
    knowledge the persona reads, its instructions, what this contact may read of them, what the host
    knows about the contact, the language it answers in.

    It MUST hold the contact's local date and whether the place is open or closed, for example
    ``"kb7/perm3/ana2/pt/2030-03-17/open"``. "Can I come by?" has one answer in the morning and another
    in the evening, and neither says so. What depends on the time of the day in some other way ("is there
    still time for lunch?") no version tells: the caller marks it ``context_dependent``.

    It is taken when the turn BEGINS, for the lookup and for the store: an answer written while the
    knowledge was changing then stays under the old version, where nobody looks. A host that has no such
    text has no cache."""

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
        """Record an answer. The same question is refreshed in place, ``stored_at`` included. The keys of
        ``delivery`` are fields of :class:`AnswerHit`: ``voice_gender``, ``text_only``, ``language``."""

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
            said = replace(said, **delivery)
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
# The words of a message that only greets, thanks or takes its leave, and those that go with them.
_GREETS = """
    oi oie oiee oizinho ola opa eai iae alo salve saudacoes tchau chau xau adeus bdia bd bt bn boas valeu vlw
    grato grata obrigado obrigada obrigadinho brigado brigada
    hi hello hey hiya howdy greetings morning mornin afternoon evening goodnight gm gn sup wassup whatsup bye
    goodbye cheers thanks thank thx ty
    hola holi holis buenas buenos buen adios chao gracias saludos"""
_WITH_A_GREETING = """
    bons beleza gente pessoal amigo amiga joia muito muita prazer
    everyone everybody folks team friend going doing up again lot so very dear sir madam nice meet
    bom muchas muchos mil tal va andas encantado encantada"""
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
    *BARE_ACKS, *_YES_AND_NO.split(), *_POINTERS.split(), *_GLUE.split(), *_NUMBERS.split(),
    *_GREETS.split(), *_WITH_A_GREETING.split()))
_BARE_GREETS = frozenset(_bare(word) for word in _GREETS.split())


def depends_on_the_conversation(message: Any) -> bool:
    """Does this message mean something only after the one before it (pt, en, es)?

    ``True`` for one with no word in it (a mark, an emoji), for one made of nothing but yes and no,
    pronouns, numbers, days and the words that join them, for one that begins by going on ("and on
    Saturday?"), and for one that points back at something ("how much is that one?").

    And for one that only greets, thanks or takes its leave, with one more word at most, which is a name
    ("hi", "bom dia, Ana"). What answers it is the greeting of that hour, and at another it is wrong.

    It reads words and not the conversation. A name, or "blue", sent in answer to a question is one it
    does not know, and so is a "yes" in another language: whoever knows that a question was open says
    ``context_dependent=True``."""
    words = _WORD.findall(unicodedata.normalize("NFC", _text(message)).lower())
    more = [word for word in words if not _says_nothing(word)]
    return (not more or (len(more) == 1 and not _BARE_GREETS.isdisjoint(map(_bare, words)))
            or words[0] in _GOES_ON or not _POINTS_BACK.isdisjoint(words))


def _says_nothing(word: str) -> bool:
    bare = _bare(word)
    return len(bare) < 2 or bare in _BARE or any(char.isnumeric() for char in word)


# What is true now and may not be in an hour, or tomorrow (pt, en, es, without accents). A word too many
# costs a turn. A word too few says "we open in 40 minutes" to somebody who asks at night.
_MOMENTS = frozenset(_bare(word) for word in """
    hoje hj amanha amn amnh ontem anteontem agora agr agorinha ja jaja ainda logo breve brevemente instante
    instantes instantinho momento momentos momentinho atual atuais atualmente recem recentemente atras daqui
    proximo proxima proximos proximas ultimo ultima ultimos ultimas minuto minutos minutinho minutinhos hora
    horas horinha segundos quase almoco falta faltam resta restam sobrou sobram esgotou esgotado esgotada
    esgotados esgotadas estoque disponivel disponiveis termina terminam terminou acaba acabam acabou acabaram
    acabamos encerra encerram encerrou vence vencem valido valida voltamos retornamos reabre reabrem reabrimos
    ferias
    today tonight tomorrow yesterday now nowadays next shortly current currently still already yet later
    earlier late ago moment moments momentarily presently recently lately anymore minute minutes min mins hour
    hours hr hrs hs secs seconds remaining oclock clock midday midnight almost stock booked available ends
    ended expires valid lunch reopen reopens
    hoy manana ayer anteayer anoche ahora ahorita ya todavia aun pronto enseguida luego rato ratito actual
    actuales actualmente recien proximamente minutito minutitos horita momentito casi almuerzo faltan queda
    quedan restan agotado agotada agotados agotadas disponible disponibles acaban acabaron vencen volvemos
    mediodia medianoche vacaciones""".split())
# In Portuguese and in Spanish "estar" is the verb of what does not last. With its accent: "esta" is "this".
_FOR_NOW = frozenset("""está estás estão estou estamos estava estavam esteve tá están estoy estaba
    estaban estuvo""".split())


def _any(words: str) -> str:
    """One of these words, for a verbose pattern."""
    return "(?:" + "|".join(words.split()) + ")"


_COUNT = _any(r"""\d+ uma? uns umas dois duas tres quatro cinco seis sete oito nove dez onze doze poucos poucas
    alguns algumas varios varias an? one two three four five six seven eight nine ten eleven twelve few couple
    several una? unos unas dos cuatro siete ocho nueve diez once pocos pocas algunos algunas quinze vinte trinta
    quarenta cinquenta sessenta noventa fifteen twenty thirty forty fifty sixty ninety quince veinte treinta
    cuarenta cincuenta sesenta""")
# A number up to 24 where an hour would be. "1.500", "10/12" and "150" are none.
_HOUR = _any(r"""[01]?\d 2[0-4] uma duas tres quatro cinco seis sete oito nove dez onze doze treze catorze
    quatorze quinze dezesseis dezessete dezoito dezenove vinte one two three four five six seven eight nine ten
    eleven twelve una dos cuatro siete ocho nueve diez once doce trece quince dieciseis diecisiete dieciocho
    diecinueve veinte veinti\w+""") + r"\b(?!\d|[,/]\d|\.\d{3})"
_WEEKDAY = _any("""segunda terca quarta quinta sexta sabado domingo lunes martes miercoles jueves viernes
    monday tuesday wednesday thursday friday saturday sunday""")
_PERIOD = _any(rf"""{_WEEKDAY} semanas? mes meses ano manha tarde noite noche madrugada dias? fim fin feriado
    weeks? months? year morning afternoon evening night weekend days? time point""")
_BEFORE_AN_HOUR = _any(r"""as das pelas umas ate las unas a\s+la hasta desde apos entre partir\s+das?
    (?:antes|depois|despues)\s+d\w+ at until till? by from after before past around since between it['\u2019]?s""")
_WITHIN = _any(r"em en in within dentro\s+de ha faz fazem hace tras mais another")
_SPAN = _any("dias? semanas? mes meses anos? days? weeks? months? years?")
_THIS = _any(r"[nd]?est[aeo]s? [nd]?ess[aeo]s? this these last the\s+other the\s+coming")
_UP_TO = _any(r"ate hasta partir\s+de desde until till? by before starting since from back")
_IS = _any(r"est\w+ t[ao]o? tamos? is are am was were im segue\w* sigue\w* continua\w*")
_OPEN = _any("aberto aberta abertos abertas fechado fechada fechados fechadas fechou abriu abierto abierta "
             "abiertos abiertas cerrado cerrada cerrados cerradas open closed")
_AS_IT_IS = _any(r"""encerrad\w+ lotad\w+ llen[ao]s? fechando abrindo encerrando cerrando abriendo full away out
    off busy gone over ready (?!parking|training|building)\w{2,}ing""")
# "Bom dia", "good evening", "tenha uma ótima semana", "feliz ano novo".
_GREETING_OF_THE_DAY = (
    _any(r"""bo+[mn]s? bo+a+s? bue+n[ao]?s? otim[ao]s? excelente lind[ao] go+d nice great lovely wonderful
    happy merry feli[zc]\w*""")
    + r"\W{0,9}(?:new\W{1,9})?"
    + _any(rf"""di+a+s? ta+rde+s? tardinha noi+te+s? noitinha noche+s? madrugada manha semana fi[mn] final ano
    feriado natal navidad pascoa pascua morni+n\w* afterno+n evening night day week weekend year christmas
    easter holidays? birthday aniversario cumple\w* {_WEEKDAY}"""))
_SHORT_WAY = _any(rf"""{_GREETING_OF_THE_DAY}
    por\s+(?:ora|enquanto|ahora) en\s+seguida al\s+tiro a\s+la\s+brevedad de\s+aqui\s+a
    mai?s\s+(?:tarde|cedo|temprano) que\s+(?:vem|viene|entra) meio\W+dia meia\W+noite noo+n soo+n
    quarter\s+(?:to|past) in\s+a\s+(?:while|bit|sec|second|jiffy) in\s+no\s+time right\s+(?:away|back)
    back\s+(?:in|at|on|by) be\s+back hold\s+on as\s+we\s+speak for\s+the\s+time\s+being at\s+present
    so\s+far as\s+of no\s+longer any\s+(?:time|day|second|more) about\s+to out\s+of\s+stock sold\s+out
    on\s+(?:vacation|holiday|leave) \d+\s+(?:\w+\s+)?left (?:have|has|had|we|they|i|it|he|she)\s+just
    just\s+(?:a|\w+ed|left|gone|sold|about)""")
_FOR_A_WHILE = re.compile(rf"""
      \b \d+ \s? (?: hs? | hrs? | min\w* | segs? | secs? | ish ) \b            # 9h, 40 min
    | \b \d{{1,2}} (?: [:h] \d\d | (?: [:.] \d\d )? \s? [ap] \.? \s? m ) \b     # 10:30, 9 a.m.
    # At, until or from an hour, from one hour to another, an hour of the morning.
    | \b {_BEFORE_AN_HOUR} \s+ (?: (?: as | a | las? | about | around | cerca\s+das ) \s+ )? {_HOUR}
    | \b {_HOUR} \s* (?: a | as | ate | hasta | to | till? | until | [-\u2013\u2014] ) \s*
      (?: (?: as | las? ) \s+ )? {_HOUR}
    | \b {_HOUR} \s+ (?: (?: da | de\s+la | in\s+the | at ) \s+ {_PERIOD} | [ey] \s+ (?: meia | media | cuarto ) )
    # In three days, two weeks ago, in ten, a little while ago.
    | \b {_WITHIN} \s+ (?: (?: {_COUNT} | of | de | os | the | coming | half | me[id]i?[ao] | e | y | and ) \s+ ){{1,4}}
      {_SPAN} \b
    | \b (?: em | en | in ) \s+ {_COUNT} \s* (?: [.,;:!?'\u2032"] | $ )
    | \b {_WITHIN} \s+ (?: muito \s+ | muy \s+ )? pou?co \b
    # This week, the last two, the Saturday that passed, until Monday.
    | \b (?: {_THIS} \s+ {_PERIOD} | last \s+ {_COUNT} ) \b
    | \b {_PERIOD} \s+ (?: passad | pasad | seguinte | siguiente )
    | \b {_UP_TO} \s+ (?: (?: o | a | el | la ) \s+ )? {_WEEKDAY} \b
    | \b {_SHORT_WAY} \b
    # "Morning, Ana!", "Hi, evening!", with nothing before it but another greeting.
    | ^ \W{{0,9}} (?: \w+ \W{{1,9}} )? (?: morning | mornin | afternoon | evening | bdia ) \s* (?: [^\w\s] | $ )
    | ['\u2019] (?: ve | re | s | d | m ) \s+ just \b
    # "The shop is open" and "it is raining" are about now, whatever the clock says. So is "Closed."
    | (?: \b {_IS} | ['\u2019] (?: s | re | m ) ) \s+ (?: \w+ \s+ ){{0,2}} (?: {_OPEN} | {_AS_IT_IS} ) \b
    | (?: ^ | [.!?\n] ) [^\w.!?\n]* (?: \w+ [^\w.!?\n]+ ){{0,2}} {_OPEN} [^\w.!?\n]* (?: $ | [.!?\n] )
    """, re.VERBOSE)


def speaks_of_a_moment(message: Any) -> bool:
    """Does the text say something that is true for a while (pt, en, es)? "Today", "still", "in 40
    minutes", "until six", "next week", "we are open", "it is sold out": the same words are about another
    moment when they are said again, however young the answer is.

    "Good morning" and "have a nice weekend" are two of them, wherever they stand in the text. An hour is one of them, because no word tells the hours of every day from those of today, and so is a
    number up to 24 after "at" or "until". A reply that says when the shop opens is never stored.

    A text of more than 4,096 characters is not read, and counts as one that does."""
    written = _text(message)
    if len(written) > _LONGEST_REPLY:
        return True
    written = unicodedata.normalize("NFC", written).lower()
    words = _WORD.findall(written)
    if not _FOR_NOW.isdisjoint(words) or not _MOMENTS.isdisjoint(map(_bare, words)):
        return True
    # "à uma" is at one and "a uma" is "to a": without the accent they would be the same.
    return _FOR_A_WHILE.search(_plain(written.replace("à ", "as "))) is not None


def _plain(text: str) -> str:
    """The text without its accents, and with nothing else changed."""
    return "".join(char for char in unicodedata.normalize("NFD", text) if not unicodedata.combining(char))


_DETECTOR = default_detector(extra=US_PATTERNS)
_DATE = re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])/(?:20)?\d\d\b")
# Eight digits with nothing between them but spaces, dashes, dots, brackets, slashes: a comma, a colon or
# the sign of a currency makes them several numbers. And the seven of a telephone without its area.
_LONG_NUMBER = re.compile(r"\d(?:(?:[^\w,;:$€£%]|_)*\d){7}|\b(?:\d{3}[-\s]?\d{4}|\d{4}[-\s]\d{3})\b")
_STREET = _any(r"""rua avenida av(?:da?)? alameda travessa rodovia estr(?:ada)? viela beco praca calle cll
    carrera cra plaza paseo camino carretera callejon street avenue ave road lane boulevard blvd endereco
    address direccion domicilio""")
_PLACE = _any("""r vila jardim sitio chacara fazenda largo bairro barrio colonia edificio ed condominio cond
    urb""")
_NUMBERED = _any("""quadra bloco bloque block apartamento apartment apto?s? depto casa house flat suite unit floor
    piso km box postal matricula protocolo pedido order ticket reserva booking ramal ext extension""")
_WHOSE = _any(r"""cpf rg cnpj cnh passaporte pasaporte passport dni nie nif ssn conta cuenta agencia account placa
    plate codigo code pin tel telefone telefono fone phone celular cel movil whats\w* zap nasc\w* nacid\w*
    nacimiento born birth\w* aniversario cumple\w*""")
_DIGIT = _any("""zero cero um dois tres quatro cinco seis meia sete oito nove one two three four five six seven
    eight nine uno dos cuatro siete ocho nueve""")
_WHERE_OR_WHO = re.compile(rf"""
    # Rua das Flores, 120. Rua do Sol. R Azul 12. Vila Nova. 12 Garden Street.
      \b (?: {_STREET} \b | (?: r | al | tv | rod ) \. | c/ ) [^\n]{{0,60}}? \d
    | \b (?: {_STREET} | {_PLACE} ) \b \.? \s+ (?: (?: d[aeo]s? | del | de\s+l[ao]s? ) \s+ )? (?-i: [A-Z] )
    | \d [\w-]* \s+ (?: [\w.'-]+ \s+ ){{0,3}} (?: street | st | avenue | ave | road | rd | lane | ln | boulevard
        | blvd | drive | court | way | place | terrace | close | sq | square (?! \s+ [mfcik] ) ) \b
    # Casa 12, order no. 4432, nº 120, 3º andar.
    | \b {_NUMBERED} \b \.? \s* (?: n[\w.º°]{{0,6}} \s* )? \d
    | \b (?: n | num | numero ) \s? [º°.]? \s* \d
    | \b \d+ \s? [ºª°a-z]{{0,2}} \s+ (?: andar | floor | piso ) \b
    # A document, an account, a telephone or a birth, with a number after it. A password, whatever follows.
    | \b {_WHOSE} \b \W* (?: [^\W\d]+ \W+ ){{0,3}} [\w-]* \d
    | \b (?: senha | password | pwd | contrasena | chave\s+pix | arroba | (?: ponto | punto | dot ) \s+ com ) \b
    | \b (?: final | ending | terminad\w+ ) \s+ (?: (?: em | en | in ) \s+ )? \d{{4}} \b
    | (?: \b {_DIGIT} \b \W* ){{5}}                                         # a telephone, spelled out
    | \b [a-z]{{3}} -? \d [a-z\d] \d\d \b                                    # a plate
    | \b \d{{1,2}} / \d{{1,2}} / 19 \d\d \b                                  # a birthday
    """, re.VERBOSE | re.IGNORECASE)


def has_personal_data(message: Any) -> bool:
    """Is there something in this text that may be somebody's? What ``cogno_anima``'s own detector finds,
    whatever its risk (a document, a card, a phone, an e-mail, a postal code, a password, an access key, a
    Pix key, an IP address), and the shapes
    it does not know: eight digits or more with spaces, dashes or the like between them, a street or a
    house with its number or its name, a document, an account, a telephone or a birth with a number after
    it, and an "@".

    It would rather refuse: a number with the shape of a document counts when its check digit is wrong, and
    the phone and the address of the shop are a phone and an address. The name of a person is not looked
    for: that is the host's policy to refuse. A text of more than 4,096 characters is not read, and counts
    as one that holds something."""
    written = _text(message)
    return bool(len(written) > _LONGEST_REPLY or "@" in written or _DETECTOR.detect(written) or _DETECTOR.checksum_rejected(written)
                or _LONG_NUMBER.search(_DATE.sub("|:|", written)) or _WHERE_OR_WHO.search(_plain(written)))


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
    if result.approved is not True or ctx.needs_handoff is not False:
        return False
    if any(ran is not None and getattr(ran, "interrupted", None) is not False
           for ran in (ctx.ego_result, ctx.consult_result)):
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


_DELIVERY: "dict[str, type]" = {"voice_gender": str, "text_only": bool, "language": str}


def _can_be_delivered(delivery: Any) -> bool:
    return isinstance(delivery, Mapping) and all(
        isinstance(value, _DELIVERY.get(part, ())) for part, value in delivery.items())


class AnswerCache:
    """The cache a host asks before a turn (:meth:`lookup`) and after it (:meth:`store`).

    Both take five facts about the message, as they were when it came in. One that was left out, or is of
    another type, is reported by a WARNING, and the cache is not used:

    * ``awaiting_confirmation``: does a proposal wait for the contact's "yes", then or now? Only the
      literal ``False`` goes on.
    * ``context_dependent``: is the message an answer to, or about, what came before it? The same.
    * ``attached_or_quoted``: does it carry more than its text: a photo, an audio, a file, the message it
      replies to or forwards? The same.
    * ``agent_sent``: what the agent sent on its own in this conversation before the message, as a
      collection: a campaign, a reminder, a notice, whoever wrote it. How far back is the caller's to
      decide. Only an empty one goes on. What answered the contact is not in it, neither the reply of a
      turn nor a hit: with them in it nothing is ever served. The visit already keeps the cache away
      from the message after a reply.
    * ``state``: the session's state, a mapping the host SAVES after a hit as it does after a turn. A hit
      writes :data:`SERVED_AT_KEY` in it, and one that carries the stamp of less than ``visit_s`` seconds
      ago is of a conversation this cache has spoken in.

    :func:`depends_on_the_conversation` keeps a message out whatever the caller says, and so do
    :func:`speaks_of_a_moment`, :func:`has_personal_data` and a length of more than 500 characters.

    ``visit_s`` is how long a visit lasts, the ``ttl`` of :func:`cogno_soma.dialogue.visit.new_visit`.

    ``max_age_s`` is how many seconds an answer lives, by ``clock``, which gives the time in epoch
    seconds (``time.time``). An answer that comes from later than now has no age and is not served. When
    the clock says less than it has already said, a WARNING tells it, nothing is read or stored until it
    is past that time again, and what was stored up to then is never served by this cache.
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
        self._latest = self._doubted = 0.0      # the latest time it said, and the one it went back from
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

        The facts are those of the message the turn answered: what was sent while it ran is not in
        ``agent_sent``, and ``state`` is the one the turn began with.

        ``delivery`` is how the persona delivers it: ``voice_gender`` and ``language``, texts, and
        ``text_only``, a bool. A part nobody knows is left out. Anything else in it, and nothing is stored:
        the reply would come back in another voice, or aloud where the tenant asked for text."""
        key = self._key_of(scope)
        if key is None or not self._stands_alone(text, state, agent_sent, {
                "awaiting_confirmation": awaiting_confirmation, "context_dependent": context_dependent,
                "attached_or_quoted": attached_or_quoted}):
            return False
        if delivery is not None and not _can_be_delivered(delivery):
            logger.warning("answer_cache_delivery_refused")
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
            return self._doubted < hit.stored_at <= now and now - hit.stored_at < self._max_age
        logger.warning("answer_cache_hit_refused reason=%s", reason)
        return False

    def _now(self) -> float:
        """The time by the caller's clock, or ``0.0`` when it does not say, or says less than before:
        nothing is stored then, and no answer is young enough."""
        try:
            now = seconds(self._clock())
        except Exception as exc:      # noqa: BLE001 - see `lookup`
            self._failed("clock", exc)
            return 0.0
        if now >= self._latest:
            self._latest = now
            return now
        if now and self._doubted < self._latest:      # said once for each time it goes back
            logger.warning("answer_cache_clock_went_back")
            self._doubted = self._latest
        return 0.0

    def _failed(self, step: str, exc: Exception) -> None:
        if self._on_failure is None:
            logger.warning("answer_cache_failed step=%s error=%s", step, type(exc).__name__)
            return
        try:
            self._on_failure(step, exc)
        except Exception as again:      # noqa: BLE001 - a recorder never costs a turn
            logger.warning("answer_cache_failed step=%s error=%s", step, type(again).__name__)
