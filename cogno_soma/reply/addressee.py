"""Whom the text of a held message speaks to.

A message was refused because nobody has the name it was for, and the author then said whom it is for
(:mod:`cogno_soma.holds.suggestion`). Its text was written for the FIRST name, and it may say so:
"Valquiria, please send the grades" is no message for Carla, however surely Carla was confirmed.

:func:`addressee` reads one text for one person, and answers one of four:

* :data:`NOBODY`: it names no one, so it speaks to whoever receives it;
* :data:`THE_PERSON`: the only name in it is that person's, or it OPENS by calling them ("Carla, Pedro is
  late"), and whoever else it names is only spoken about;
* :data:`ANOTHER`: it calls somebody else, or has a word of the name that was refused, or one like it;
* :data:`IN_DOUBT`: none of the three could be shown.

The first two are :data:`PROVED`, and only those: a stored text may be shown again as it is. A text that
somebody has just written for that person, from a request that names them, may speak of others too, and
"Pedro is late" is in doubt only because nobody here knows Pedro. That holds while the refused name may be
the person's own, misspelt (:attr:`WhoIsWho.may_be_misspelt`): for anybody else, Pedro may be a nickname of
the first one.

**The proof goes by exclusion.** Every word has to be the person's, or one that calls nobody where it stands.
These are neither, and leave the text without a proof:

* a capital on a word that no list knows: "Marlene", "Lena", and also "Girassol";
* a common word that somebody may be called by ("Marque", "Uma"), when it stands alone between two marks, or
  has a capital that its place does not explain; and any other with a capital, right after a greeting ("Oi
  Friday, ...");
* one or two letters with a capital, where a function word has none ("fale com A. hoje", "as notas da Su"), and two
  that are written as no word is ("Dé", "AL"). In a text all in capitals every word of two letters is one of these:
  in "AVISE A NA" it may be somebody, as in "NA SALA" it is no one;
* a common word that is like the refused first name, where a name would stand: "Oi, Cara!", to a "Clara";
* a word in lower case that is like the person's name, or a piece of it; one that stands where a name does,
  after a title or alone between two marks; and a name of the directory;
* any word that no list knows, where a name may stand in lower case: in a text with a sentence that opens in
  lower case, and in one refused for a role, a place or an initial ("Coordinator", "Room 12", "V. Souza"),
  whose reader is called by a name nobody said;
* a number of the refused name, one that follows a word of the person's ("Room 12", to "Room 27"), and one that
  follows the word it has in a name of the directory: "room 12", when there is a Room 12;
* the person spoken ABOUT ("avise a Carla que..."): it may be written for whoever tells them;
* a refused name that is a relation ("Mãe da Ana"), for somebody who is none: it is about the child, unless
  the text opens by calling the person. And whoever it speaks about, when the person is a relation: "Olá,
  mãe!" calls every mother;
* a letter of another script or one that is a symbol, an "@", a text longer than :data:`MAX_TEXT_CHARS`, and a
  directory nobody could read (``others=None``).

**What it does not see**, and may prove:

* a name nobody here has, in lower case, in a text whose sentences open with a capital, except where it stands
  alone between two marks or right after a greeting or a title ("bom dia amiga joana" too): "avise a joana", "envie
  as notas joana", "por favor joana, ...", "quando puder, joana envie as notas". In such a place, too, the refused
  name misspelt into a common word, or into one that ``alike`` finds far, and a nickname of two letters;
* a name nobody would read as one: with its letters apart ("j o a n a"), with a mark in it, with a digit for a
  letter ("L1n0"), a number ("Oi 7"), or inside a link;
* a name of one letter, after a number or a thing that letters name ("envie as notas J", as in "turmas H, I e J"). And
  one of one letter or two that is a word too: in lower case, beside others in capitals, or with a word right after it
  ("A por favor envie as notas"), and "I" with no dot, inside a sentence. And "envie as notas, né?", to a Né;
* somebody called by a common word, where the word would stand: in lower case with another beside it ("ana e
  marque, ...", "bento marque, ...") or after a mark that announces a thing ("... (lance)", as in "(abril)"), or
  opening a sentence that goes on ("Marque por favor envie as notas"). "Caro," and "Cara," where a sentence opens
  with them. And a word of the lists that is a rare name, after a title or with no greeting right before it: "Friday",
  "Link", "TI", "Professora Sala";
* a title, a role or a place that is not the person's: "Professora, ..." to a man, "Olá, mãe!", "Bloco 3, ...",
  "7º B, ...";
* after a text opened by calling the person, somebody else it calls with a word right after the name, or with one
  right before it that is no greeting nor, before a capital, a set phrase ("Por favor Ana, ..."); after a mark
  that announces a thing; or side by side with one more inside a sentence ("Carla, envie as notas. Bento envie
  também", "Carla, envie as notas. Hoje Bento, envie também", "Carla, envie as notas (Bento, envie também)",
  "Carla, envie as notas hoje, Ana, Bento"): they read as somebody spoken about;
* the person named and not called: "Carla, da secretaria, pediu as notas", and "Obrigado, Carla", which may be
  hers. And whoever signs, called with no mark beside the name, or right before the signature: nobody writes to
  themselves;
* somebody else with a name of the person's, or the first name of a signer: "Rosa, ..." to a Nivaldo Rosa, and "envie
  as notas, Rui" to another Rui than the author;
* whom a text means when it names nobody: that is for the person who confirms it to read.

:mod:`cogno_soma.reply.same_text` asks a smaller question of a text that has an earlier one beside it: does
the difference between the two call somebody? This module has only the names to go by.

Portuguese, with the English and Spanish of the word lists. It reads and decides; it changes nothing.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cached_property
from itertools import takewhile
from typing import Any, Callable, Mapping, NamedTuple, Optional, Sequence

from cogno_soma.holds._reading import has_symbol_letter
from cogno_soma.holds.decision import _SOMEBODYS
from cogno_soma.reply._name_words import TITLES
from cogno_soma.reply._notice_words import (CALLS, GREETS, GREETS_ON, LETTERED, NAMES_TOO, OF_A_SENTENCE,
                                            PARTICLES, ROLES, SURNAMES, is_nobodys)
from cogno_soma.reply._passages import plain
from cogno_soma.reply.same_text import _EVERYBODY

__all__ = ["ANOTHER", "IN_DOUBT", "MAX_TEXT_CHARS", "NOBODY", "PROVED", "THE_PERSON", "WhoIsWho",
           "addressee", "addressee_of"]

NOBODY, THE_PERSON, IN_DOUBT, ANOTHER = "nobody", "the_person", "in_doubt", "another"
_FROM_THE_BEST = (NOBODY, THE_PERSON, IN_DOUBT, ANOTHER)
#: The outcomes that prove a text may be shown as a message to the person.
PROVED = frozenset({NOBODY, THE_PERSON})
#: More text than this is not read to its end, and is in doubt.
MAX_TEXT_CHARS = 4000

#: A word. "Don't" is one, and no "Don".
_WORD_RE = re.compile(r"[^\W_]+(?:'t(?!\w))?")
#: What may stand between two words of one name: a space, quotes, emphasis, or the mark inside "Ana-Lu". No tab.
_TIGHT_RE = re.compile(r"[^\S\n\t]*[\"'«»“”‘`*_~]*[^\S\n\t]*|[-.]")
#: What ends a sentence. Three dots do not: "por favor... faça".
_ENDS_RE = re.compile(r"[!?]|(?<!\.)\.[\"'”»)\]*_~]*\s|\n")
#: What announces a thing and calls nobody: "Local: Ginásio", "(Ginásio)", " - Ginásio".
_ANNOUNCES_RE = re.compile(r"[:;(\[{/=<>|•–—]|\s-\s")
#: What comes after the letter of a list, "turmas A, B e C". In "turma A, D'Ávila", "turma A, E Bento" and "turma A, B e
#: Bento" a name does.
_ONE_MORE_LETTER_RE = re.compile(r"\s*(?:,|(?i:e|ou|y|and|or)(?!\w|\s+[A-ZÀ-ÖØ-Þ]\w))|[.!?]?\s*(?:$|\n)")
#: What is no word: the letters of a sum of money ("R$ 50"), the end of an English short form ("it's", "we'll"), the dot
#: inside a title ("Prof.ª", "Sr.a"), the end of "fim de semana", and what turns a sentence into a question (", tá?").
_NO_WORD_RE = re.compile(r"(?:R|US|U)(?=\$)|(?<=\w)'(?:s|m|d|re|ve|ll)(?!\w)|\.(?=[ªº])|"
                         r"(?i:(?<=prof)|(?<=[sd]r))\.(?=(?i:as?)(?!\w))|(?i: de semana)(?!\w)|"
                         r"(?<=, )(?:t[aá]|n[eé])(?=\?)")
#: A link: only the refused name is looked for in it. The mark it ends with is of the sentence: "…/notas, Bento".
_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s,;()<>\"'“”«»]*(?<![.!?:])", re.I)
#: What a dot with no space after it is inside of, and ends no sentence: "notas.pdf", "escola.edu.br". "Com" is also
#: "with", "avise Ana.com urgência", and Edu is somebody.
_ADDRESS_RE = re.compile(r"(?:[\w-]+\.)*(?:com(?! *\w)|me(?=/)|be(?=/)|net|org|gov|br|ly|gle|"
                         r"pdf|docx?|xlsx?|pptx?|odt|csv|txt|zip|jpe?g|png|html)(?!\w)")
#: The letters of a short form: "10 a.m.", "i.e.", "Lume S.A.".
_SHORT_FORMS = frozenset("am pm ie eg nb ps sa ac dc".split())
#: "Item 3.b". Not "e", which is "and".
_ITEM_RE = re.compile(r"[a-df-h](?![\w'])")
#: What stands before a title or a name in an address: "À professora Ana,", "Para Ana:", "Ô Ana,". "A professora
#: Ana" speaks about her.
_LEADS = frozenset("à às ao aos para pra pro to for ó ô oh ah".split())
#: What a name comes right after, with no comma. "Seu" is not here: it is also "your". After "alunos" comes no name.
_BEFORE_A_NAME = TITLES.union(role for role in ROLES if role[-1] != "s") - {"seu"}
#: What makes a name the one spoken ABOUT: a little word before it, or somebody is asked to tell them.
_ABOUT = frozenset((
    "a o ao da do de com para pra pro pela pelo por sobre e ou que the of with for about and "
    "avise avisa avisar informe informar lembre lembrar chame chamar procure procurar convide convidar ajude "
    "ajudar cobre cobrar substitua substituir notifique notificar ask tell remind call inform notify help "
    "invite contact").split())
#: What a name may come after when a colon follows: "Recado para Ana: ...", "Aviso ao Bento: ...".
_FOR = frozenset("para pra pro ao à to for".split())
_ARTICLES = frozenset("a o as os la el the".split())
#: What joins two people: "Ana e Bento, ..." calls both, and "você e Bento" too.
_JOINS = frozenset("e y and ou or".split())
#: Whose are those who are called beside a name: "Ana e seus filhos".
_WHOSE = frozenset(
    "sua seus suas teu tua teus tuas meu minha meus minhas nosso nossa nossos nossas sus his her your our their "
    "my".split())
_YOU = frozenset("voce vc you tu usted".split())
#: What "dia" and "you" come after, whoever is called so: "buenos días", to a Marlene Dias. "Hola, Dias" is him.
_GOOD = frozenset("bom boa bons boas bem buen buena buenos buenas good thank".split())
#: What a name comes right after too, inside a sentence: "tudo bem Ana?", "e aí Ana".
_HOW_IS_IT = frozenset({("tudo", "bem"), ("tudo", "bom"), ("e", "ai")})
#: The greetings that are no fixed phrase. After another word, or alone, each of them may be a name: "Olá, Cara!",
#: "Caro, ..." to a "Carolina".
_DEAR = frozenset("caro cara caros caras".split())
#: What one says right before a name with no comma, and is no greeting of one word: "Por favor Ana, ...", "E aí Ana,
#: ...", "Feliz natal Ana, ...". The second are the words that lead to one of them, or to a greeting: "com licença Ana",
#: "um abraço Ana". After "boa" it may be any thing: "Boa prova Ana, ...".
_SAID = frozenset((
    "favor gentileza please ai vai licenca logo mais breve amanha atencao urgente ok sim nao certo entao mas but pois "
    "tambem ja agora fim enfim finalmente portanto isso mesmo exato claro ta fechado combinado beleza blz "
    "show legal joia otimo perfeito amigo amiga amigos amigas friend friends companero companera companeros companeras "
    "menino menina rapaz moco moca perdao perdon me disculpe aniversario birthday cumpleanos natal pascoa "
    "ano novo new year night grande forte abracao beijao carinho prazer saudades felicidades congratulations congrats "
    "cheers seja muchas many so much best see luego manana segunda terca quarta quinta sexta sabado domingo brigado "
    "brigada obg vlw bjs abs ps obs").split())
_SAID_WITH = frozenset("por com um uma tudo como ate hasta feliz happy meu minha meus minhas my".split())
#: …and what may come right after a greeting too: "Um abraço forte".
_GREAT = frozenset("forte grande".split())
_MY = frozenset("meu minha meus minhas".split())
#: What anybody is called by after a greeting: "Oi amiga", "Olá pessoal".
_TO_ANYBODY = _EVERYBODY | CALLS
#: What may come after a join and is nobody by name: "Ana e a equipe", "Ana e demais colegas", "Ana e prezado
#: Bento", "Oi Ana e bom dia!".
_AND_ALL = (_TO_ANYBODY | TITLES | ROLES | _ARTICLES | GREETS_ON).union(
    "demais outros outras toda todo others rest of family coordenacao direcao secretaria".split()) - _DEAR
#: The titles that a dot shortens. After "Dona" and "professora" it ends the sentence, and after "Ilma" it may.
_SHORTENED = frozenset(
    "sr sra srs sras srta srtas dr dra drs dras prof profa profs mr mrs ms mx messrs exmo exma".split())
#: The words of two letters that stand alone, or have a capital, and are nobody: "Ok, ...", "Wi-Fi", "e aí".
_SHORT_AND_NOBODY = TITLES | frozenset("ok ps ah ai eh oh ou eu wi fi".split())
#: The words of two letters that are written with an accent. "Dé" and "Ná" are not, and the words are "de", "na".
_ACCENTED = frozenset("às já há só lá dá dê vá és pé sé él tú sí mí".split())
#: The things that two capitals are: "RH", "TV". "AL" and "DÉ" are not.
_INITIALS = frozenset("am br dj hd ia id km kg mg ml nb pc pm qr rg rh rj sc sp ti tv".split())


def _words(text: Any) -> "list[str]":
    return [plain(w) for w in _WORD_RE.findall(unicodedata.normalize("NFC", str(text or "")))]


def _named(*texts: Any) -> "list[str]":
    """The words of a name: no title, no role, no particle."""
    return [w for text in texts for w in _words(text) if w not in TITLES | ROLES | PARTICLES]


def _is_like(word: str, name: str, alike: "Callable[[str, str], bool]") -> bool:
    """May ``word`` say ``name``, both folded: a piece of it ("Val" of "Valquiria", "Nando" of "Fernando"), or one that
    ``alike`` takes for it? A comparison nobody could make says yes."""
    if name.startswith(word) or len(word) > 3 and name.endswith(word):
        return True
    try:
        return bool(alike(word, name) or alike(name, word))
    except Exception:      # noqa: BLE001 — a comparison nobody could make is no proof
        return True


@dataclass(frozen=True)
class WhoIsWho:
    """The names one text is read against.

    ``person`` is the registered name the message is for now. ``refused`` are the forms of the name it was
    refused for: the one the call had and the one the author typed. ``others`` are the names of everybody
    else in the directory, and ``None`` when nobody could read it.

    ``alike(a, b)`` says that two words, folded, may be the same name misspelt; it is asked in both orders.
    The comparison is yours (``cogno_engram.names.token_ratio`` is one), and a generous one: "yes" costs a
    question. One that raises says yes.

    ``signed_by`` are the names of the people who may sign a text, its author's first of all, and ``companies`` those
    of the companies: spoken about, or at the end of the text, they are no reader. A person signs with the first
    word of theirs ("Rui", "Rui Brim"), and a company with the whole of its own: with the "Escola Paulo Lume", and
    with the "Paulo Lume Modas", "Paulo" is somebody."""

    person: str
    refused: "Sequence[str]"
    others: "Optional[Sequence[str]]"
    alike: "Callable[[str, str], bool]"
    signed_by: "Sequence[str]" = ()
    companies: "Sequence[str]" = ()

    @cached_property
    def _is_a_relation(self) -> bool:
        """"Mãe da Ana" answers to "mãe", as every mother does, and Ana is somebody else."""
        return next(iter(_words(self.person)), "") in _SOMEBODYS

    @cached_property
    def _own(self) -> "frozenset[str]":
        """The person's words."""
        words = _named(self.person) or [w for w in _words(self.person) if w not in PARTICLES]
        return frozenset(_words(self.person)[:1] if self._is_a_relation else words)

    @cached_property
    def _called(self) -> str:
        """The first name of a person. A label with a number in it is a place or a group, and has none."""
        words = _named(self.person)
        return "" if not words or any(map(_is_number, words)) else words[0]

    @cached_property
    def _refused(self) -> "frozenset[str]":
        return frozenset(_named(*self.refused)) - self._own

    @cached_property
    def _refused_opens(self) -> "frozenset[str]":
        """The word each refused form begins with. A role ("Professora de Violino"), a label with a number and
        an initial have none, and neither does a piece of another form ("Souza", of "V. Souza")."""
        forms, firsts = [(_words(name), _named(name)) for name in self.refused], set()
        for words, named in forms:
            a_role = len(words) > 1 and words[0] in TITLES | ROLES and words[1] in PARTICLES
            a_piece = any(set(named) < set(other) for _, other in forms)
            if named and not any(map(_is_number, named)) and len(named[0]) > 1 and not (a_role or a_piece):
                firsts.add(named[0])
        return frozenset(firsts)

    @cached_property
    def _refused_first(self) -> "frozenset[str]":
        """What the refused person is called by: "Valquiria". A place and a relation do not say it."""
        return frozenset(word for word in self._refused_opens - _SOMEBODYS if not is_nobodys(word))

    @property
    def may_be_misspelt(self) -> bool:
        """May the refused name be the person's own, misspelt? Then what it opens with is a word of theirs, or
        like one: "Valkiria" and Valquiria, and not "Valquiria Souza" and Carla Souza."""
        return bool(self._refused_first) and all(
            word in self._own or self._near(word, self._own) for word in self._refused_first)

    @property
    def _nameless(self) -> bool:
        """Did nobody say what the refused person is called by? Then the name its text may have is unknown."""
        return not self._refused_first

    @cached_property
    def _was_a_relation(self) -> bool:
        """Was the refused name a relation of somebody, and is the person none? "Seu filho faltou" was
        written for a mother, and it names nobody."""
        return bool(_SOMEBODYS.intersection(w for name in self.refused for w in _words(name))
                    - set(_words(self.person)))

    @cached_property
    def _others(self) -> "frozenset[str]":
        return frozenset(w for w in _named(self.person, *(self.others or ())) if not w.isdigit())

    @cached_property
    def _pairs(self) -> "frozenset[tuple[str, str]]":
        """The words of each name of the directory, two by two: "room 12" is one, and a 12 alone may be a day."""
        return frozenset(pair for words in map(_words, self.others or ()) for pair in zip(words, words[1:]))

    @cached_property
    def _signers(self) -> "frozenset[str]":
        """Not the ones that may be the refused name: "Olá, Ana!", by an Ana to an "Anna" nobody has."""
        words = _named(*self.signed_by, *self.companies)
        return frozenset(word for word in words if not self._near(word, self._refused))

    def _signed_in(self, phrase: "list[_Word]") -> "frozenset[int]":
        """Where ``phrase`` has the name of a signer, as they sign. See ``signed_by``."""
        said = [(n, word.low) for n, word in enumerate(phrase) if word.low not in TITLES | ROLES | PARTICLES]
        names = [(name, False) for name in self.signed_by] + [(name, True) for name in self.companies]
        signed: "set[int]" = set()
        for own, whole in [(_named(name), whole) for name, whole in names]:
            for at, (_, first) in enumerate(said):
                run = list(takewhile(lambda one: one[1] in own, said[at:at + len(own)]))
                if run and first == own[0] and (len(run) == len(own) or not whole):
                    signed.update(n for n, low in run if low in self._signers)
        return frozenset(signed)

    def _near(self, word: str, names: "frozenset[str]") -> bool:
        """Is ``word`` a piece of one of ``names``, or one that ``alike`` takes for it?"""
        return len(word) > 2 and any(_is_like(word, name, self.alike) for name in names)

    def _a_slip(self, word: "_Word") -> bool:
        """May ``word``, common as it is, be the first name of the refused person misspelt? "Oi, Cara!" to a
        "Clara". Ask it only where a name would stand: in a sentence "a aula" is a lesson, and no "Paula"."""
        greets = word.low in (GREETS if word.opens else GREETS_ON - _DEAR)
        return not greets and self._near(word.low, self._refused_first)


#: How a word of one or two letters is written: as a word is, as one that opens a sentence or a name ("As", "Su"), and
#: as no word is ("Dé", "AL").
_AS_A_WORD, _WITH_A_CAPITAL, _AS_NO_WORD = range(3)


class _Word(NamedTuple):
    low: str              # folded
    typed: str            # in lower case, with its accents
    capital: bool
    gap: str              # what stands before it
    opens: bool           # is it the first word of a sentence?
    placed: bool          # …or of what a mark announces? Its place explains a capital
    two: int              # of one or two letters, how they are written


def _is_number(word: str) -> bool:
    """"12", "14h", "2ª", "B2". A word somebody wrote with a digit in it ("Valqu1ria") is a word."""
    return any(ch.isdigit() for ch in word) and (word[0].isdigit() or sum(map(str.isalpha, word)) < 3)


def _is_nobodys(word: "_Word") -> bool:
    return is_nobodys(word.low)


def _is_a_word(low: str) -> bool:
    """Is it one of the words that somebody may be called by, and that is a word in lower case?"""
    return low in OF_A_SENTENCE or low in NAMES_TOO


def _two_letters(raw: str, shouts: bool, emphatic: bool, initial: bool) -> int:
    """``shouts``: the whole text is in capitals. ``emphatic``: a longer word beside this one is. ``initial``: a letter
    alone stands where its capital makes it one."""
    low = plain(raw)
    if len(raw) == 1:
        return _WITH_A_CAPITAL if initial and raw.isupper() and not (shouts or emphatic) else _AS_A_WORD
    if len(raw) != 2 or not raw.isalpha() or low in _SHORT_AND_NOBODY:
        return _AS_A_WORD
    if raw.lower() != low and raw.lower() not in _ACCENTED:
        return _AS_NO_WORD
    if raw.istitle() or shouts:
        return _WITH_A_CAPITAL
    return _AS_NO_WORD if raw.isupper() and not emphatic and low not in _INITIALS else _AS_A_WORD


def _phrases(text: str, who: WhoIsWho) -> "list[list[_Word]]":
    """The words of ``text``, in the runs its punctuation makes. The dot of a title is none, "Prof. Ana", and no
    comma cuts a list of letters: "turmas A, B e C". The dot of an initial may be the end of a sentence: "a resposta é
    a B. Bento, ..."."""
    phrases: "list[list[_Word]]" = []
    found, end, shouts = list(_WORD_RE.finditer(text)), 0, text == text.upper()
    loud = [len(m.group()) > 2 and m.group().isupper() for m in found]
    for i, m in enumerate(found):
        raw, gap = m.group(), text[end:m.start()]
        low, capital, before = plain(raw), raw != raw.lower(), phrases[-1][-1] if phrases else None
        if before and gap == "." and not (_ADDRESS_RE.match(text, m.start()) or before.low + low in _SHORT_FORMS
                                          or before.low[-1].isdigit() and _ITEM_RE.match(text, m.start())):
            gap = ". "                                                            # "segue a nota.Bento, envie"
        if before and gap == "'" and not is_nobodys(low):                         # "O'Neil", and no "copo d'água"
            phrases[-1][-1] = before._replace(two=_AS_NO_WORD)
        elif before and gap[:1] == ".":
            if before.low in _SHORTENED or before.low in ("ilmo", "ilma") and low in _BEFORE_A_NAME:  # "Ilma. Sra. Ana"
                gap = gap[1:]
            elif len(before.low) == 1 and before.low.isalpha() and (before.capital or (
                    low in who._own and low != who._called)) and not _ends_with_a_letter(phrases[-1], who):
                phrases[-1][-1] = before._replace(two=_AS_NO_WORD)                # "A. Lima", and no "turma A. Marque"
        elif before and len(raw) == 1 and gap.strip() == "," and (
                _ONE_MORE_LETTER_RE.match(text, m.end()) and _ends_with_a_letter(phrases[-1], who)):
            gap = " "
        opens = before is None or bool(_ENDS_RE.search(gap))
        inside = before is not None and bool(_TIGHT_RE.fullmatch(gap))
        initial = inside and (raw != "I" or text.startswith(".", m.end()))       # "Fale com A hoje", no "Oi, A prova"
        word = _Word(low, raw.lower(), capital, gap, opens, opens or bool(_ANNOUNCES_RE.search(gap)),
                     _two_letters(raw, shouts, any(loud[max(i - 1, 0):i + 2]), initial))
        if inside:
            phrases[-1].append(word)
        else:
            if gap.lstrip("\"'”»*_~.")[:1] == ":":
                _set_apart_whom_it_is_for(phrases)
            phrases.append([word])
        end = m.end()
    return phrases


def _set_apart_whom_it_is_for(phrases: "list[list[_Word]]") -> None:
    """Cuts what stands before a colon in two: "Recado | para Ana". An initial is in the run before: "para J. Reis"."""
    for n in reversed(range(len(phrases))):
        for at in range(len(phrases[n]) - 2, 0, -1):
            if phrases[n][at].typed in _FOR and any(                                        # "Só para lembrar: ..."
                    word.two != _AS_A_WORD or not _is_nobodys(word) for word in phrases[n][at + 1:]):
                phrases[n:n + 1] = [phrases[n][:at], phrases[n][at:]]
                return
        if len(phrases[n - 1][-1].low) > 1 or phrases[n - 1][-1].two != _AS_NO_WORD:
            return


def _follows(phrase: "list[_Word]", at: int, words: "frozenset[str]") -> bool:
    """Is the word right before ``phrase[at]`` one of ``words``?"""
    return at > 0 and phrase[at - 1].low in words


def _after(phrase: "list[_Word]", at: int) -> str:
    """The word right after ``phrase[at]``, or ``""``."""
    return phrase[at + 1].low if at + 1 < len(phrase) else ""


def _has_next(phrase: "list[_Word]", at: int) -> bool:
    """Is there a word after ``phrase[at]`` that is no join? "Cara e Ana" are two, and in "Cara E., ..." E is called."""
    return at + 1 < len(phrase) and (phrase[at + 1].low not in _JOINS or at + 2 == len(phrase))


def _greets(phrase: "list[_Word]", at: int, who: WhoIsWho) -> bool:
    """Does ``phrase[at]`` greet, after the words before it? "Oi" is somebody too, when the person is called so.
    "Cara" greets with a word after it, but in "Ana, Cara e colegas", and alone where a sentence opens and the refused
    name is not like it."""
    word = phrase[at]
    if word.low in GREETS_ON - GREETS:                                                 # "Bem-vinda", "tudo bem Dias?"
        return _follows(phrase, at, _GOOD) and (phrase[at - 1].low != "bem" or word.low[:4] == "vind")
    if word.low == "muito":
        return _after(phrase, at) in GREETS
    if word.low in who._own or word.low not in GREETS or who._a_slip(word):
        return False
    return (word.low not in _DEAR or _has_next(phrase, at)
            or word.opens and not who._near(word.low, who._refused_first))


def _of_a_name(words: "list[_Word]", i: int, who: WhoIsWho) -> bool:
    """May ``words[i]`` be of a name, where the words stand as one does? A word of a sentence may when it is alone
    ("Marque, ..."), and with a capital, but where a number comes after: "Mesa 4"."""
    word = words[i]
    if word.low in who._own:
        return True
    if word.two == _AS_NO_WORD:
        return True
    if word.two == _WITH_A_CAPITAL and not word.placed and (
            len(word.low) == 2 or not _is_a_letter(words, i, who) and (              # "José A" and "José A Lima", ...
                i + 1 == len(words) or _of_a_name(words, i + 1, who))):              # ...and no "ANA E BIA", "turma A"
        return True
    if _is_number(word.low) or _is_nobodys(word):
        return word.capital and word.low in who._refused
    if word.low not in OF_A_SENTENCE or len(words) == 1:
        return True
    return word.capital and not _is_number(_after(words, i))


def _is_called_alone(word: _Word, greeted: bool, titled: bool) -> bool:
    """Is a word that names nobody somebody all the same, when no other is beside it? After a greeting, a thing
    with a capital is: "Oi, Porta!". So are two letters, that no function word is alone: "Na, ...", and no "RH, ...";
    and one, with a capital: "A., ...", or where a name comes, but for "Obrigada e, se puder, ...". ``titled``: a title
    is before it."""
    if len(word.low) == 1 and word.low.isalpha():
        return word.capital or (greeted or titled) and word.low not in _JOINS
    if len(word.low) == 2 and word.low.isalpha() and word.low not in _SHORT_AND_NOBODY:
        return greeted or titled or word.two != _AS_A_WORD or not word.capital or word.low not in _INITIALS
    return greeted and not titled and word.capital and word.low not in _TO_ANYBODY and _is_nobodys(word)


class _Call(NamedTuple):
    at: int                 # where in the phrase the name begins
    name: "list[_Word]"
    greeted: bool           # is a greeting before it?
    titled: bool            # …or a title, right before it?
    beside: bool            # …or what speaks about whoever comes next: "você e Ana", "para a Ana"?
    said: bool              # …or what one says before a name: "por favor Ana"?
    alone: bool             # is nothing else in the phrase?


def _leads(word: _Word) -> bool:
    """What goes before a name in an address: a title, and "para"."""
    return word.low in TITLES | ROLES or word.typed in _LEADS


def _in_a_group(phrase: "list[_Word]", at: int, who: WhoIsWho) -> bool:
    """Is ``phrase[at]`` of those who are called beside a name and by none: "pais e Ana", "todos os alunos e Ana"?"""
    for n in range(at, len(phrase) - 1):
        if phrase[n + 1].typed in _JOINS:                                                     # not "a turma é a B"
            return not _of_a_name(phrase, n, who)
        if phrase[n].low not in _AND_ALL | _WHOSE:
            break
    return False


def _goes_before(phrase: "list[_Word]", at: int, who: WhoIsWho) -> bool:
    """Does ``phrase[at]`` stand before a name, and is none? "Para o", "você e", "equipe e", and a title: "Don Bento",
    but "Don e Ana" are two."""
    word, after = phrase[at], _after(phrase, at)
    if word.low in who._own:
        return False
    if word.low in TITLES | ROLES:
        return not _is_a_word(word.low) or _has_next(phrase, at) or _in_a_group(phrase, at, who)
    return after != "" and (_leads(word) or word.low in _YOU | _JOINS or _in_a_group(phrase, at, who)
                            or word.low in _ARTICLES and _follows(phrase, at, _FOR | _JOINS))


def _the_name(words: "list[_Word]", who: WhoIsWho) -> "tuple[list[_Word], list[_Word]]":
    """The name that ``words`` begin with, with every other that is joined to it ("Ana e o professor Bento"), and the
    words that are left."""
    name: "list[_Word]" = []
    joined = 0                                             # how many of its last words are a join, and what it joins
    for i, word in enumerate(words):
        last = i + 1 == len(words)
        nobody = word.low in _AND_ALL or word.low in _DEAR and not last                       # "Oi Ana e oi Cara"
        the = joined and (word.low == "of" or word.typed in _ARTICLES                         # "ANA E OS DEMAIS"
                          and _after(words, i) in _AND_ALL - _ARTICLES)
        if not the and _of_a_name(words, i, who) or joined and (
                not nobody and (_follows(words, i, TITLES)                                    # "Ana e dona Coisa"
                                or last and _follows(words, i, GREETS_ON - _GOOD))            # "Ana e prezada Coisa"
                or last and not _is_a_letter(words, i, who) and _is_called_alone(word, False, True)):
            joined = 0
        elif word.low in _JOINS or joined and (
                nobody or word.low in PARTICLES | _WHOSE
                or last and (name[0].low not in who._own or _is_nobodys(word))):               # "Ana e filhos"
            joined += 1
        elif name and (word.low in PARTICLES | SURNAMES or _is_number(word.low)):
            joined = 0
        else:
            break
        name.append(word)
    return name[:len(name) - joined], words[len(name):]                                          # "Ana | e a equipe"


def _called_in(phrase: "list[_Word]", who: WhoIsWho) -> _Call:
    """The name a phrase begins with, after what greets, what goes before a name and what one says before it."""
    at, greeted, titled, beside, said = 0, False, False, False, False
    while at < len(phrase):
        if _greets(phrase, at, who):
            greeted = True
        elif _goes_before(phrase, at, who):
            titled, beside = phrase[at].low in _BEFORE_A_NAME, beside or not _leads(phrase[at])
        elif _has_next(phrase, at) and (
                phrase[at].low in (_SAID | _SAID_WITH) - who._own                              # "E aí Ana, ..."
                or phrase[at].low in _DEAR and _follows(phrase, at, _MY)                       # "Meu caro Bento, ..."
                or _follows(phrase, at, _GOOD) and not _of_a_name(phrase, at, who)):           # "Boa prova Ana, ..."
            said, beside = True, False
        else:
            break
        at += 1
    rest = [] if _follows(phrase, at, _SAID_WITH) else phrase[at:]                             # "com Ana" calls none
    name, left = _the_name(rest, who)
    by_name = greeted and not _follows(phrase, at, _GOOD)                                      # "Boa Prova!" calls none
    if len(rest) == 1 and (who._a_slip(rest[0]) or _is_called_alone(rest[0], by_name, titled)):
        name, left = rest, []
    return _Call(at, name, greeted, titled, beside, said, bool(name) and not left)


def _signature(phrases: "list[list[_Word]]", who: WhoIsWho) -> int:
    """The first of the phrases the text is signed with: the last ones, with a signer's name and no other
    word but what goes with one ("Obrigado, Rui Brim", "Rui Brim, coordenador"). "Olá, Rui" is no message."""
    around = PARTICLES | TITLES | ROLES | GREETS_ON
    at = len(phrases)
    while at:
        signed = who._signed_in(phrases[at - 1])
        if not all(n in signed or w.low in around or _is_number(w.low) for n, w in enumerate(phrases[at - 1])):
            break
        at -= 1
    return at or len(phrases)


def _in_a_list(phrases: "list[list[_Word]]", read: "list[_Call]", i: int) -> bool:
    """Is the name of the phrase ``i`` side by side with another one of its sentence: "faltaram Ana, Bia e Caio"? That
    one has a capital and a word no list knows. "O erro era, Ana, individual", "é a, Ana, B" and "NÃO ESQUEÇA, ANA, DE
    SAIR" are no lists. Do not ask it of a text all in capitals: there any word would be one more."""
    return any(read[n].alone and read[n].name[0].capital and any(
        len(word.low) > 1 and not (_is_number(word.low) or _is_nobodys(word) or _is_a_word(word.low))
        for word in read[n].name) for n in (i - 1, i + 1) if 0 <= n < len(read) and not phrases[max(n, i)][0].opens)


def _whom_it_calls(phrases: "list[list[_Word]]", who: WhoIsWho) -> "tuple[str, set[int], bool]":
    """``(the outcome of the names the text calls, the places in the text of those words, does it open with a
    call?)``.

    A name is called after a greeting, where a sentence opens, between commas, and right after another that is
    ("Ana, Bia, ..."). Two of them side by side inside a sentence are a list ("faltaram Ana, Bia e Caio"), and
    call nobody. In lower case it is one for sure only after a greeting or a title, and in doubt wherever it
    stands alone: "envie as notas, joana"."""
    called: "set[int]" = set()
    worst, start, signed = NOBODY, 0, _signature(phrases, who)
    opens, only_greets, after_one = False, True, False
    read = [_called_in(phrase, who) for phrase in phrases]
    a_capital_tells = any(not (word.capital or _is_number(word.low)) for phrase in phrases for word in phrase)
    for i, (phrase, (at, name, greeted, titled, beside, said, alone)) in enumerate(zip(phrases, read)):
        first, start = start + at, start + len(phrase)
        in_place = phrase[0].opens or after_one or not (
            a_capital_tells and _in_a_list(phrases, read, i) or _ANNOUNCES_RE.search(phrase[0].gap))
        called_here = bool(name) and not said and (greeted or alone and in_place)
        after_one = called_here
        if called_here:
            called.update(range(first, first + len(name)))
            opens = opens or only_greets
        if called_here or alone and (in_place if name[0].capital else not _is_a_word(name[0].low) if not said else
                                     titled or greeted and not (                        # "Oi amiga joana, ..."
                                         name[0].capital or _is_a_word(name[0].low) or _follows(phrase, at, _GOOD))
                                     or _is_greeted(phrase, at) and name[0].low not in (
                                         _SAID if _follows(phrase, at, _GOOD) else _GREAT)):
            theirs = who._own | (who._signers if i >= signed else frozenset())
            join = next((n for n, word in enumerate(name) if word.low in _JOINS), len(name))
            one_more = any(word.low not in theirs and (                    # "Di" is somebody, and so is "Ana e di"
                word.low not in PARTICLES or word.capital or word.two == _AS_NO_WORD or word is name[-1])
                           for word in name[join + 1:])
            if one_more or name[0].low not in theirs:
                for_sure = titled or greeted and not said or name[0].capital and (
                    name[0].low not in TITLES and not (said and _is_a_word(name[0].low)))    # "Don, ...", "Ok Cara"
                worst = max(worst, ANOTHER if for_sure else IN_DOUBT, key=_FROM_THE_BEST.index)
            elif beside or any(word.low not in theirs | PARTICLES for word in name):              # "oi carla mendes"
                worst = max(worst, IN_DOUBT, key=_FROM_THE_BEST.index)
        only_greets = only_greets and all(word.low in GREETS_ON or _leads(word) for word in phrase)
    return worst, called, opens


def _is_a_letter(phrase: "list[_Word]", at: int, who: WhoIsWho) -> bool:
    """Is ``phrase[at]`` a letter that names a thing? "turma B", "7º B", "turmas A e B". Not "Bloco B", for a
    "Bloco A"."""
    if len(phrase[at].low) != 1 or phrase[at].low.isdigit():
        return False
    while at > 0 and (phrase[at].low in _JOINS or len(phrase[at].low) == 1 and not phrase[at].low.isdigit()):
        at -= 1
    thing = phrase[at].low
    return thing in LETTERED - who._own or _is_number(thing) and bool(who._called)


def _ends_with_a_letter(phrase: "list[_Word]", who: WhoIsWho) -> bool:
    return _is_a_letter(phrase, len(phrase) - 1, who)


def _is_greeted(phrase: "list[_Word]", at: int) -> bool:
    """Is ``phrase[at]`` where a greeting inside a sentence has its name? "Um abraço Ana", "um bom dia, dona Ana"."""
    while _follows(phrase, at, TITLES | ROLES):
        at -= 1
    two = tuple(word.low for word in phrase[max(at - 2, 0):at])
    return bool(two) and (two[-1] in GREETS - _GOOD or two in _HOW_IS_IT
                          or two[0] in _GOOD and two[-1] in GREETS_ON)


def _of_a_word(phrase: "list[_Word]", at: int, who: WhoIsWho, small: bool, signs: bool) -> str:
    """What one word that is not the person's says, wherever it stands. ``small``: a sentence of the text
    opens in lower case, so its names may be in lower case too. ``signs``: it is of a signer's name."""
    word = phrase[at]
    listed = small or who._nameless                                        # only a listed word calls nobody
    after_a_role = _follows(phrase, at, _BEFORE_A_NAME)
    if _is_number(word.low):
        if after_a_role or _follows(phrase, at, who._own):
            return ANOTHER if word.low in who._refused else IN_DOUBT         # "Bloco 12", to "Bloco 27"
        of_a_label = at > 0 and (phrase[at - 1].low, word.low) in who._pairs
        return IN_DOUBT if of_a_label or word.low in who._refused | who._others else NOBODY
    alone = len(phrase) == 1 and not word.opens                 # where a sentence opens, one alone is called, or greets
    common = _is_nobodys(word) or word.low in OF_A_SENTENCE or not word.capital and (
        word.low in _SOMEBODYS or word.low in NAMES_TOO and not small)
    explained = word.placed and not alone                                                # …the capital it may have
    ordinary = common and word.two != _AS_NO_WORD and (explained or word.two == _AS_A_WORD) and not (
        (alone or word.capital and not explained) and not _is_nobodys(word) and word.low in OF_A_SENTENCE) and not (
        alone and word.capital and len(word.low) == 1)                                              # "Para: A"
    if word.low in who._refused:
        if not ordinary or word.low in NAMES_TOO & who._refused_first:         # "marco" may be "Marco Reis"
            return ANOTHER
        return IN_DOUBT if word.capital or word.low in who._refused_opens else NOBODY       # "10 dias" is not
    if _is_a_letter(phrase, at, who):
        return NOBODY
    if common:                                  # …unless a label is made of it: "Reception". "The" is in many
        a_label = word.capital and len(word.low) > 2 and word.low in who._others
        a_name = after_a_role or word.capital and not word.opens
        a_surname = after_a_role and at + 1 == len(phrase) and _is_a_word(word.low)      # "a professora nova."
        return NOBODY if ordinary and not (a_label or a_surname or a_name and who._a_slip(word)) else IN_DOUBT
    if signs:
        return NOBODY
    if who._near(word.low, who._refused):
        return ANOTHER
    return IN_DOUBT if (listed or word.capital or not word.low.isascii() or after_a_role or _is_greeted(phrase, at)
                        or word.low in who._others or who._near(word.low, who._own)) else NOBODY


def _spoken_about(phrase: "list[_Word]", at: int, who: WhoIsWho) -> bool:
    """Is the person's word ``phrase[at]`` in a place where one speaks about them ("avise a Carla", "a professora
    Teske saiu")? A place has no first name, and nobody tells it anything."""
    word = phrase[at]
    while _follows(phrase, at, TITLES | ROLES):
        at -= 1
    inside = _follows(phrase, at - 1, who._own)                                                     # "Carla de Lima"
    a_word = not word.capital and (_is_nobodys(word) or _is_a_word(word.low))                        # "10 dias"
    return _follows(phrase, at, _ABOUT) and not inside and bool(who._called) and (
        word.low == who._called or not a_word)


def addressee(text: Any, who: WhoIsWho, *, about: bool = False) -> str:
    """Whom ``text`` speaks to, read for ``who.person``. See the module docstring.

    ``about`` says that the text describes a message and is not the one a person receives: there the person
    is always spoken about."""
    lines = "\n".join(str(text or "").replace("’", "'").splitlines())
    typed = "".join(ch for ch in unicodedata.normalize("NFC", lines) if unicodedata.category(ch) not in ("Cf", "Mn"))
    raw = _NO_WORD_RE.sub("", _LINK_RE.sub("", typed))
    too_long = len(raw) > MAX_TEXT_CHARS
    phrases = _phrases(raw[:MAX_TEXT_CHARS].rpartition(" ")[0] if too_long else raw, who)
    outcome, called, opens = _whom_it_calls(phrases, who)
    opens = opens and not about
    found = {outcome}
    if (too_long or who.others is None or "@" in typed or has_symbol_letter(raw)
            or who._was_a_relation and not opens):
        found.add(IN_DOUBT)
    if who._refused.intersection(word for link in _LINK_RE.findall(typed) for word in _words(link)):
        found.add(ANOTHER)
    small = any(word.opens and not word.capital and not _is_number(word.low)
                for phrase in phrases for word in phrase)
    at = -1
    for phrase in phrases:
        signed = who._signed_in(phrase)
        for i, word in enumerate(phrase):
            at += 1
            if word.low in PARTICLES and _follows(phrase, i, who._own):
                continue                                                       # "Carla Di Lima"
            if word.low not in who._own:
                said = _of_a_word(phrase, i, who, small, i in signed)
                found.add(said if said == ANOTHER or not opens or who._is_a_relation else NOBODY)
                continue
            found.add(THE_PERSON)
            if not (about or opens or at in called) and _spoken_about(phrase, i, who):
                found.add(IN_DOUBT)
    return max(found, key=_FROM_THE_BEST.index)


def addressee_of(texts: "Mapping[str, Any]", who: WhoIsWho, *, delivered: str) -> str:
    """The worst :func:`addressee` of the arguments of one call. ``delivered`` is the one a person receives,
    and every other text is about it. A number and a flag name nobody; anything else that is no text is in
    doubt."""
    def one(name: str, value: Any) -> str:
        if isinstance(value, str):
            return addressee(value, who, about=name != delivered)
        return NOBODY if value is None or isinstance(value, (bool, int, float)) else IN_DOUBT

    return max((one(name, value) for name, value in texts.items()), key=_FROM_THE_BEST.index, default=NOBODY)
