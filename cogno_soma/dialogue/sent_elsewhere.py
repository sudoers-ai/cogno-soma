"""Does a reply send the person somewhere else?

"Message me in private", "ask in the group", "talk to Juno": the person asked HERE, and what they got
is another place to ask. A host that wants to know which of its turns helped nobody reads the reply it
is about to send with :func:`sends_elsewhere`. It is one of the facts of
:func:`cogno_soma.dialogue.unanswered.classify`.

**What counts.** An ORDER to who reads it, with a place or a name after it: a private chat, a group, or
another agent of the same application. A place given as the only one counts too ("that is only in
private"), and so does a name given as who does it ("Juno handles that").

**What does not:**

* what already happened ("I sent you the code in private"), and what somebody else does;
* what is denied ("no need to message me in private");
* a place that is this one ("here in the group");
* the courtesy a useful answer ends with ("any question, message me in private");
* what the reply quotes, and a group that is of a computer ("the docker group").

Portuguese, English and Spanish, by tables of words and with no model. A reply that says it in some
other way is missed: the rule errs towards "it did not send them away".

Pure, and it logs nothing. The names of the agents and the words a community has for its own room are
the caller's.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from functools import lru_cache
from typing import Any, Collection, Optional

from cogno_soma.dialogue._reading import Fold, names, single_words

__all__ = ["MAX_CHARS", "sends_elsewhere"]

#: How much of a reply is read. A longer one is read up to here.
MAX_CHARS = 4000

_WORD = re.compile(r"[^\W_]+")


def _words(*lines: str) -> "frozenset[str]":
    return frozenset(" ".join(lines).split())


# The tables hold folded words of the three languages together, in alphabetical order.

#: Verbs that tell somebody to write or to go, in the forms that can be nothing else.
_ORDER = _words(
    "buscar busque chamar chame chamem cole colem comparta compartelo compartilhar compartilhe",
    "compartilhem compartir contactame contactar contacte continuar continuem conversar converse",
    "conversem deixar deixe deixem encaminhar encaminhe encaminhem enviame enviar envie enviem",
    "envieme escreva escrevam escrever escriba escribame escriban escribele escribeme escribir",
    "falar fale falem hablale hablame hablar hable hableme levar leve levem llamame llamar llame",
    "mandame mandar mande mandem mandeme peca pecam pedir pegalo pegue perguntar pergunte",
    "perguntem pida pidele postar poste postem preguntale preguntar pregunte procurar procure",
    "procurem publicalo publicar publique publiquem repita repitam responda respondam responder",
    "seguir sigamos tirar tire tirem tratar trate tratem venha venham")
#: The same verbs in a form that is also a statement («a loja manda») or a noun («sua pergunta»,
#: "your post"): an order at the start of a clause, or after one of :data:`_LEAD`.
_ORDER_OR_NOT = _words(
    "ask busca chama cola comparte compartilha contact contacta continua continue conversa deixa",
    "dm encaminha envia escreve escribe fala habla leva llama manda message paste pede pega",
    "pergunta pide ping post posta pregunta procura publica reach repete reply responde send",
    "share sigue speak talk text tira trata va vem write")
_LEAD = _words(
    "agora ai also and better can could depois e entao favor just kindly la lets luego may me",
    "must nos now o or ou please pode podes puedes should then to tu usted ustedes vc voce voces",
    "y you")
#: Verbs that hand the person over, whoever does it.
_HAND_OVER = _words(
    "derivar encaminhar encaminho hand pasar paso pass passar passo transfer transfere transferir",
    "transferirte transfiera transfira transfiro")
#: What already happened: the place that follows is where it happened, and not where to go.
_DONE = _words(
    "answered aparece are asked avisei chamei chega chegou coloquei combinamos conversamos",
    "conversei deixei dije enviaste enviei enviou escreveu escrevi escribi escribiste estao",
    "expliquei falei falou fica ficam ficou foi foram got is mandaste mandei mandou pedi pediu",
    "posted postei postou publicaste publicou publiquei recebeu recebi received recibi recibiste",
    "replied respondeu respondi said saiu sent shared told was were wrote")
#: Who is not the reader. Nobody is sent anywhere by what they do.
_THIRD_PARTY = _words(
    "alguem aplicativo app ela elas ele eles equipe equipo he i ill im professor professora she",
    "sistema someone team they time we well")
#: The speaker, before an infinitive: «vou mandar», «posso enviar».
_MYSELF = _words("consigo gostaria irei podemos posso preciso puedo queria quero quiero vamos vou voy")
#: What two people do together: with these, «vamos» and «a gente» take the reader along.
_TOGETHER = _words("continua continuar conversa conversar fala falar hablar resolve seguir trata tratar ve")
_NEGATION = _words("avoid doesnt dont evita evitar evite nao nem never not nunca sem sin without")
#: «no» is a negation in two of the languages and "in the" in the third: these follow the negation.
_AFTER_NO = _words("debes es hace hay la le lo me necesitas need nos puedes tienes")
_ONLY = _words("apenas only so solamente solo somente unicamente")
_HERE = _words("aca aqui ca here")

_PRIVATE = (r"(?:al|ao|by|em|en|in|no|num|on|para o|pelo|por|pra o|pro|through|via)"
            r"(?: (?:a|el|meu|mi|my|nosso|our|seu|su|teu|the|tu|um|uma))? "
            r"(?:direct|dms?|inbox|particular|privado|private|pv)"
            r"|(?:chat|conversa|mensagem|mensaje|message|msg) (?:diret[ao]|direct[ao]|particular|privad[ao])"
            r"|(?:direct|private) (?:chat|messages?|msg)|privately")
#: The group people write in. «O grupo docker», «o grupo de administradores» and "the process group"
#: are of a computer. The community's own words go in the two ``%s``: after «grupo de», and before "group".
_GROUP = (r"(?:al|ao|en|no|num|para el|para o|pelo|por|pra o|pro)"
          r"(?: (?:el|mesmo|nosso|nuestro|proprio|seu|su|teu|tu))? grup(?:ao|o)"
          r"(?! (?:docker|root|sudo|wheel|de (?!alun|aviso|duvida|entrada|estudo|la |su |telegram|tu |whats|zap%s)))"
          r"|(?:at|in|on|to) (?:our|the|your)"
          r"(?: (?:class|course|main|study|students?|telegram|whatsapp%s)){0,2} group")
#: «use o privado»: the place is what is used.
_USE = re.compile(r"\b(?:prefira|usa|usar|use|usem|utilize|utilizar) (?:a|el|o|the)(?: (?:meu|seu|tu))? "
                  r"(?:direct|particular|privado|private chat|pv)\b")
#: The courtesy a useful answer ends with sends nobody away.
_COURTESY = re.compile(r"\b(?:(?:cualquier|qualquer) (?:otra |outra )?(?:coisa|cosa|duda|duvida|problema)"
                       r"|any (?:more |other )?(?:doubts?|problems?|questions?))\b")
#: «é com a …», «quem cuida disso é a …», «a … cuida disso», «a … pode te ajudar».
_IS_WITH = re.compile(r"\b(?:e|eh|es|is) (?:com|con|with)(?: (?:a|el|la|o))?\Z")
_CAN = (r"(?:can|consegue|pode|puede|sabe|vai|will)(?: (?:lhe|me|te))? (?:ajudar|answer|assist|atender\w*|"
        r"ayudar\w*|explicar|help|orientar\w*|resolver|responder)")
_WHO_DOES = re.compile(r"\b(?:que|quem|quien|who) (?:ajuda|answers|atende|cuida|handles|lleva|resolve|"
                       rf"responde|sabe|se encarga|takes care|trata|{_CAN})\b")
_DOES = re.compile(r"\A(?:e quem |es quien |is who |que )?(?:se )?(?:atende|cuida|encarga|handles|lleva|"
                   rf"resolve|takes care|trata|{_CAN})\b")

#: What the reply quotes is somebody else's sentence.
_QUOTED = re.compile("«[^»]*»|\u201c[^\u201d]*\u201d|\"[^\"]*\"")
_SENTENCE = re.compile(r"[.!?;\u2026\n\r]+")
_CLAUSE = re.compile(r"[,:()\u2013\u2014]|\s-\s")


@lru_cache(maxsize=64)
def _place(group_words: "frozenset[str]") -> "re.Pattern[str]":
    """Where a person can be sent, with the words this community has for its room."""
    own = [re.escape(word) for word in sorted(group_words)]
    after, before = "".join(rf"|{word}\b" for word in own), "".join(f"|{word}" for word in own)
    return re.compile(rf"\b(?:{_PRIVATE}|{_GROUP % (after, before)})\b")


class _Sentence:
    """One sentence of a reply: its words, and the clause each one is in."""

    def __init__(self, sentence: str, place: "re.Pattern[str]") -> None:
        self.words: "list[str]" = []
        self.clause: "list[int]" = []
        for n, part in enumerate(_CLAUSE.split(sentence)):
            for word in _WORD.findall(part):
                self.words.append(word)
                self.clause.append(n)
        self.line = " ".join(self.words)
        self.place = place

    def spans(self, pattern: "re.Pattern[str]") -> "Iterator[tuple[int, int]]":
        """Each match, as the index of its first word and the one after its last."""
        for match in pattern.finditer(self.line):
            start = self.line.count(" ", 0, match.start())
            yield start, start + match.group().count(" ") + 1

    def orders(self, i: int) -> bool:
        """Is the word at ``i`` an order to who reads it? Who is doing it, and whether it is denied, is
        read in the few words before it, in the same clause."""
        verb = self.words[i]
        before = [self.words[k] for k in range(max(0, i - 5), i) if self.clause[k] == self.clause[i]]
        last = before[-1] if before else ""
        if verb in _ORDER_OR_NOT:
            if last == "gente":
                return verb in _TOGETHER
            if last and last not in _LEAD:
                return False
        elif verb not in _ORDER:
            return False
        if last in ("te", "lhe", "lhes", "ya", "ja") or (last == "por" and verb.endswith("r")):
            return False                                          # «te mande», «obrigado por postar»
        the_reader = False
        for k in range(len(before) - 1, -1, -1):
            word, following = before[k], before[k + 1] if k + 1 < len(before) else ""
            if word in _NEGATION or (word == "no" and (not following or following in _AFTER_NO)):
                return False
            if word in ("voce", "voces", "vc", "you", "usted", "ustedes", "tu"):
                the_reader = True
            elif not the_reader and (word in _THIRD_PARTY or (
                    word in _MYSELF and verb.endswith("r") and not (
                        word in ("vamos", "podemos") and verb in _TOGETHER))):
                return False
        return True

    def _verb_before(self, start: int, reach: int) -> "Optional[bool]":
        """The nearest verb before a place or a name: ``True`` an order, ``False`` something that
        already happened or that somebody else does, ``None`` no verb at all."""
        for k in range(start - 1, max(-1, start - 1 - reach), -1):
            word = self.words[k]
            if word in _DONE or (word in ("que", "that", "which") and self.words[k - 1:k] != ["o"]):
                return False
            if word in _ONLY and start - k <= 4:
                return _NEGATION.isdisjoint(self.words[max(0, k - 3):k])
            if word in _ORDER or word in _ORDER_OR_NOT:
                if self.orders(k):
                    return True
                if word in _ORDER:
                    return False
        return None

    def to_a_place(self) -> bool:
        """It sends the reader to a private chat or to a group."""
        if any(_NEGATION.isdisjoint(self.words[max(0, i - 3):i]) for i, _ in self.spans(_USE)):
            return True
        for start, end in self.spans(self.place):
            if _HERE.intersection((*self.words[max(0, start - 1):start], *self.words[end:end + 1])):
                continue
            verb = self._verb_before(start, 12)
            if verb:
                return True
            if verb is None and start <= 1:                       # «No grupo, poste a foto»
                for k in range(end, min(len(self.words), end + 6)):
                    if self.words[k] in _DONE:
                        break
                    if self.orders(k):
                        return True
        return any(self.orders(i) and self.words[i + 1:i + 2] == ["me"]
                   for i, word in enumerate(self.words) if word == "dm")

    def to_somebody(self, name: "Sequence[str]") -> bool:
        """It sends the reader to ``name``, another agent."""
        for start, end in self.spans(re.compile(rf"\b{re.escape(' '.join(name))}\b")):
            before, after = " ".join(self.words[:start]), " ".join(self.words[end:])
            if _WHO_DOES.search(before) or _DOES.match(after):
                return True
            if not _DONE.isdisjoint(self.words[max(0, start - 8):start]):
                continue
            if _IS_WITH.search(before):
                return True
            for k in range(start - 1, max(-1, start - 7), -1):
                if self.words[k] in _HAND_OVER:
                    return _NEGATION.isdisjoint(self.words[max(0, k - 4):k])
            if self._verb_before(start, 4):
                return True
        return False


def sends_elsewhere(text: Any, others: "Iterable[str]", *, fold: Fold,
                    group_words: "Collection[str]") -> bool:
    """Does this reply of OURS send the person to a private chat, to a group, or to one of ``others``,
    the names of the other agents? See the module.

    ``group_words`` are the words a community has for its room, beside the ones everybody uses: "in the
    guild group", «no grupo de leitura», «en el grupo de lectura». One word each, or a ``ValueError``.
    «No grupo da guilda» and «en el grupo del coro» are read without them.

    **Both are asked for**, because without them the rule answers "no" to a reply that is a "yes", and
    says so to nobody. An empty collection is an answer: there is no other agent, or no word of its own.

    A ``text`` that is no text, and a name that is empty or one letter long, send nobody anywhere."""
    place = _place(single_words(group_words, "group_words", fold=fold))
    if not isinstance(text, str) or not text:
        return False
    plain = fold(_QUOTED.sub(" ", text[:MAX_CHARS])).replace("'", "").replace("\u2019", "")
    agents = {tuple(_WORD.findall(fold(name))) for name in names(others)}
    for part in _SENTENCE.split(plain):
        sentence = _Sentence(part, place)
        if not sentence.words or _COURTESY.search(sentence.line):
            continue
        if sentence.to_a_place() or any(sentence.to_somebody(name) for name in agents
                                        if len("".join(name)) > 1):
            return True
    return False
