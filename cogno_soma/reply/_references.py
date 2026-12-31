"""Which sentences NEED another one, for every rule of this package that takes some of them out.

"5/10 is a holiday. We do not open that day." With the first one gone, the second says something else, or
says it of another day. So what goes takes along:

* what LEANS on it: a sentence that starts with a pronoun, a connective or a verb with no subject;
* what REFERS BACK to it, from anywhere in the sentence: "nesse dia", "nela", "lá", "that day", "there",
  "ese día". What it refers to is the last sentence that names a thing of that kind, and not always
  the one right before;
* the answer to a question, and the question of an answer;
* a yes or a no that has nothing else to say ("Sim! Custa R$ 95.", "That is right. It costs R$ 95."), with the
  sentence that said what of;
* a few words that say only that there is a thing, or that there is not ("Temos vagas.", "We have seats."), with
  the sentence after them that says more of the same thing ("São 7 vagas."), and with no other;
* what a no with nothing else to say refused ("Abrimos na sexta. Não! Custa R$ 95."), when the no goes;
* a denial that does not say of when or of what ("Não abrimos.", "There is no class."), with the sentence
  before it, with the last one that names a day, and with the one after it when that names a day. Not one
  that says what was done to something of the reader's ("Seu corte foi cancelado."): that is whole;
* what such a denial, or a limit that is taken back, may have been about, when it goes because of another sentence. "There
  is a class on Friday. We have no seats. The next one is on 5/10." says the opposite with its first sentence alone;
* what a sentence that goes was TAKING BACK. "It opens on Friday. That day there is no class at 14h."
  says less without its second sentence than it did, and may say the opposite. A condition or a debt takes back
  only a PROMISE ("Your place is booked. You still owe $ 95."), and never a sentence with a day, an hour, a number
  or a name of its own. What was DONE ("Your message was sent.") is taken back by a correction, and not by a
  condition nor by a "but";
* the items under a heading that denies them ("Cancelled on 5/10"), and that heading with its items.

One sentence too many costs a sentence. The other mistake turns the reply around.

The words are LANGUAGE data, in Portuguese, English and Spanish, lower case and without accents. In an
expression the accents stay where they tell two words apart ("lá" and "la").
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable, Collection

from cogno_soma.reply._in_digits import day_names, in_digits
from cogno_soma.reply._passages import AFTER_A_STOP, SHORT_ITEM, passages, plain

__all__ = ["announces", "asks", "denies", "leans", "names_a_day", "narrows", "only_courtesy", "refers_back",
           "with_what_goes"]

# The first word of a passage that LEANS on the one before: a connective, a pronoun, or a verb with
# its subject left out. Alone it would say something else, or say it of somebody else.
_LEANS = frozenset(
    "e and y or ou mas but porem however contudo entretanto todavia pero nem nor neither tampoco "
    "tambem also too additionally alem besides entao so therefore portanto assim otherwise senao "
    "it its this that these those they them their he him his she her ele ela eles elas dele dela "
    "deles delas isso isto esse essa esses essas este esta estes estas aquele aquela aqueles aquelas "
    "depois luego despues afterwards aquilo ello ella ellos ellas eso esto ese esos both ambos ambas "
    "sao foi foram sera serao era eram estao estara fica ficam ficou comeca comecam termina terminam "
    "custa custam vai vao tem dura duram acontece acontecem inclui vale es son fue seran cuesta "
    "cuestan empieza empiezan only somente apenas except exceto excepto menos salvo unless".split())
# One of these among the first three words points back at something ("the other one").
_POINTS_BACK = frozenset(
    "other others another outro outra outros outras otro otra otros otras same mesmo mesma mesmos "
    "mesmas mismo misma rest resto demais latter former".split())
# The first word of a passage that takes back or narrows the one BEFORE it, whatever that one says.
_NARROWS = frozenset(
    "mas but porem however contudo entretanto todavia pero only so somente apenas solo solamente except exceto "
    "excepto menos salvo unless actually correcao correction ops oops errata "
    "wait though although embora yet nem nor".split())
_NARROWS_IN_TWO = frozenset({"na verdade", "a menos", "a nao", "ou melhor", "or rather",
                             "en realidad", "a excecao", "com excecao"})
# ... that says what is still to be paid or to happen. Only a promise depends on it.
_ON_A_CONDITION = frozenset(
    "desde contanto provided se if si caso mediante basta falta faltam falten faltando faltaria restam resta queda "
    "quedan conforme sujeito sujeita enquanto apos once until till after pending subject assuming depende dependendo "
    "dependiendo tras".split())
_ON_A_CONDITION_IN_TWO = frozenset({
    "assim que", "logo que", "depois de", "depois do", "depois da", "depois que", "uma vez", "e so", "e falta", "e faltam",
    "ainda falta", "ainda faltam", "e preciso", "e necessario", "voce precisa", "precisa pagar", "quando pagar",
    "quando voce", "para garantir", "para confirmar",
    "as soon", "as long", "all that", "you still", "you only", "you just", "still missing", "when you", "to confirm",
    "to secure",
    "en cuanto", "siempre que", "despues de", "despues del", "despues que", "una vez", "aun falta", "todavia falta",
    "es necesario", "hay que", "cuando pagues", "para garantizar"})
# ... and the same said in the middle: "O pagamento de R$ 95 ainda falta.", "$ 95 are still due."
_STILL_OWED = re.compile(r"\b(?:faltam?|faltando|pendentes?|pendientes?|em aberto|a pagar|por pagar|still (?:due|owed|missing|need|have|owe)|"
                         r"outstanding|unpaid)\b")
# ... and a price that a "but" brings: "Mas custa $ 95." limits nothing of "The course includes clay."
_BUT_A_PRICE = re.compile(r"^\W*(?:mas|porem|but|pero)\W+(?:it\s+|ele\s+|ela\s+)?(?:custa[mn]?|costs?|cuestan?)\b")
# What corrects the one before: that one goes whatever it says.
_CORRECTS = re.compile(r"\W*(?:correcao|correction|ops|oops|errata|actually|wait|na verdade|ou melhor|or rather|en realidad)\b")
# A PROMISE: a place, a booking or an agreement said to be sure. What is still owed takes one back.
_PROMISE = re.compile(
    r"\b(?:garant\w*|guarant\w*|asse?gurad[oa]s?|secured|(?:confirm|reserv|agend|reagend|marc|aprov|combin|acert|inscri|matricul|liber|program)(?:ad|t)[oa]s?|"
    r"confirmed|reserved|(?:re)?booked|(?:re)?scheduled|approved|enrolled|registered|all set|tudo (?:certo|pronto|ok)|todo (?:listo|en orden)|"
    r"esta[on]? (?:pront|list|feit|dentr)[oa]s?|(?:is|are) ready|(?:e|is|es) (?:sua|seu|tua|yours|tuy[oa])|vagas?|cupos?|"
    r"(?:seus?|suas?|teu|tua|tus?|sus?|your) (?:lugar(?:es)?|place|spot|seat|reservas?|booking|matricula|inscricao|inscripcion))\b|"
    r"^\W*(?:reserva feita|fechado|feito|done|hecho)\b")
# Somebody or something called by its name, inside the sentence: "com a Dra. Lia". Not who is spoken to ("..., Bia!").
_A_NAME_INSIDE = re.compile(r"\b[a-zà-ÿ][^\W\d_]*\s[A-ZÀ-Þ][^\W\d_]")
_LEANS_IN_TWO = frozenset({"por isso", "caso contrario", "por eso", "de lo", "por tanto"})
# How an exclamation that says nothing of the subject starts.
_EXCLAIMS = frozenset(
    "ola oi oie opa hello hi hey hola bom boa boas buen bueno buenos buenas good que how what otimo otima legal "
    "maravilha excelente great nice wonderful obrigado obrigada gracias thanks thank welcome bem parabens "
    "congratulations felicidades ate tchau bye".split())
_AN_ANSWER = re.compile(r"^\W*(?:no|nope|yes|n[aã]o|sim|s[ií])\W*(?:[,.!;:]|$)", re.IGNORECASE)

# An offer of more help with no question mark: "Qualquer dúvida, é só chamar.", "Let me know if you need anything
# else.", "Cualquier duda, estamos a tu disposición." Of what the help is about it reads nothing.
_OFFERS_HELP = re.compile(
    r"^\W*(?:(?:se|caso|quando)\s+(?:voce\s+)?(?:precis|quis|quer|tiv|tenh|surg|houv)\w*\b|qualquer\s+(?:coisa|duvida)\b)"
    r".*\b(?:disposicao|(?:por|estou|estamos)\s+aqui|avis[ea]|cham[ae]r?|fal[ae]|dig[ao]|ajudar|ajudo)\b"
    r"|^\W*(?:estou|estamos|fico|ficamos)\b.*\b(?:disposicao|ajudar)\b"
    r"|\b(?:let me know|feel free|(?:here|happy) to help|reach out)\b|\b(?:si necesita\w*|cualquier duda|a (?:tu|su) disposicion)\b")

# What agrees or refuses and says nothing else: a word on its own, or one of these few.
_A_YES_OR_A_NO = re.compile(
    r"^\W*(?:(?:sim|nao|si|no|nope|yes|yeah|yep|yup|claro|sure|corre[ct]*o?|exat[oa]|exatamente|exacto|exactamente|exactly|right|"
    r"absolutely|certainly|definitely|indeed|certo|cierto|certamente|justamente|perfeito|perfecto|perfect|positivo|negativo|aham|uhum|"
    r"efectivamente|confirmado|confirmed|ok|okay|true|isso|eso)\W*(?:[,.!;:]|$)"
    r"|(?:claro que (?:sim|si|nao|no)|com certeza|sem duvida|isso (?:mesmo|ai)|eso mismo|por supuesto|desde luego|of course|"
    r"that\W?s (?:right|correct|true)|e isso|(?:es)?ta certo|de jeito nenhum|de forma alguma|de ninguna manera|not at all|(?:tem|temos|pode|ha|e|da|abre|abrimos) sim)\b)")
# ... and a whole sentence that says only that what was asked is so, or is not: "That is right.", "Confirmo.", "Tiene
# razón.". Alone, it would confirm the value that goes. "Confirmo a sua aula." says what of.
_SO_IT_IS = re.compile(r"^\W*(?:" + "|".join((
    r"(?:(?:isso|tudo|voce)\s+)?(?:nao\s+)?(?:esta|ta|e)\s+(?:(?:cert|corret|errad|confirmad)[oa]|verdade|isso|ess[ea])(?:\s+mesm[oa])?",
    r"(?:isso\s+)?(?:nao\s+)?(?:confirmo|confere|procede|consta|tem|ha|e)(?:\W+sim)?|(?:voce\s+)?(?:nao\s+)?tem\s+(?:toda\s+a?\s*)?razao",
    r"verdade|pois e|exatamente isso|afirmativo|errado|nada disso",
    r"(?:(?:that|it)(?:\W?s|\s+is)|you(?:\W?re|\s+are))\s+(?:not\s+)?(?:(?:absolutely|quite|exactly)\s+)?(?:right|correct|true|wrong|so|it|confirmed|the one)",
    r"(?:that|it)\s+is(?:n\W?t|\s+not)(?:\s+(?:right|correct|true|so|it))?|(?:absolutely|quite|exactly)\s+(?:right|so)|right you are",
    r"(?:sure|indeed|of course)\s+it\s+is|sure thing|precisely|affirmative|agreed|wrong|i\s+(?:can\s+)?confirm(?:\s+(?:that|it))?",
    r"(?:eso\s+)?(?:no\s+)?(?:es|esta)\s+(?:(?:ciert|correct|incorrect|confirmad)[oa]|verdad|asi|eso)|(?:asi|eso|lo)\s+es|no\s+(?:lo\s+)?es",
    r"(?:usted\s+)?(?:no\s+)?(?:tiene|tienes)\s+(?:toda\s+la\s+)?razon|(?:lo\s+)?confirmo|verdad|sin duda|de acuerdo|incorrecto",
)) + r")\W*$")
# ... and a few words that agree only when they are the whole of it: "Combinado!", "Temos.", "It is.". "Temos vaga."
# is a sentence.
_AGREES = frozenset(
    "sim si yes yep yeah no nao isso exato exatamente exacto certo certamente claro correto correcto "
    "positivo negativo confirmado perfeito perfecto combinado sure certainly absolutely definitely right correct "
    "indeed confirmed temos tenemos tem hay ha consta pode podemos puede garantido garantida".split())
_AGREES_IN_TWO = frozenset({"com certeza", "of course", "con certeza", "por supuesto", "de acordo", "esta sim",
                            "ainda temos", "we do", "we have", "you can", "it is", "that is", "that s"})
# Who is spoken to, at the end of it: "Pode, Bia!".
_SPOKEN_TO = re.compile(r",\s*[A-ZÀ-Þ][^\W\d_]*(?=\W*$)")
# The ones that refuse. What they refused is the sentence before them, unless that one only greets.
_A_NO = re.compile(r"^\W*(?:nao|no|nope|negativo|claro que (?:nao|no)|de jeito nenhum|de forma alguma|de ninguna manera|not at all)\b")
_GREETS = re.compile(r"^\W*(?:oi|ola|hello|hi|hey|hola|dear|(?:bom|boa|good|buen[oa]s?)\s+(?:dias?|tardes?|noites?|noches?|morning|afternoon|evening))\b")

# What points back from anywhere in a sentence. The demonstratives of what is near ("this week") point
# at now, and are left out.
_THING_WE_NAMED = (r"(?:day|date|time|hour|slot|class|course|workshop|session|room|place|price|fee|value|amount|link|"
                   r"address|week|weekend|month|morning|afternoon|evening|night|one|event|group|teacher|person|case|period)")
_REFERS = re.compile(
    r"\b(?:[nd]?ess[ea]s?|[nd]?aquel[ea]s?|[nd]?aquilo|[nd]isso|isso|[nd]isto|[nd]el[ea]s?)\b"
    r"|\b(?:es[eao]s?|aquell?[oa]s?|aquel)\b|\b(?:lá|ali|dali|aí|daí|allí|allá|ahí|alli)\b"
    r"|\b(?:para|com|con|por|sem|sin|en|de|a|sobre)\s+(?:el[ea]s?|él|ell[oa]s?)\b"
    r"|\b[nd]?[oa]s?\s+mesm[oa]s?\b|\bthe\s+same\b|\b(?:el|la|los|las|al|del)\s+mism[oa]s?\b"
    r"|\b(?:n?[oa]s?|the|l[oa]s?|el)\s+(?:outr[oa]s?|others?|otr[oa]s?)\b|\b(?:antes|depois|despu[eé]s|before|beforehand|afterwards)(?=\W*$)"
    r"|\b(?:dia|d[ií]a|data|semana|m[eê]s|aula|hora|clase)\s+(?:seguinte|anterior|siguiente|previ[oa])\b|\bvéspera\b"
    r"|\bthe\s+(?:next|following|previous|same)\s+(?:day|week|month|class|one)\b|\bthe\s+day\s+(?:after|before)\b"
    rf"|\bthat\s+(?:same\s+)?{_THING_WE_NAMED}\b|\b(?:those|these)\s+(?:same\s+)?{_THING_WE_NAMED}(?:e?s)\b"
    r"|\b(?:until|till|by|since|before|from)\s+then\b|\bthen\b"
    r"|\bthere(?=\W*$|\s*[.,;!?])"
    r"|(?<!\bis )(?<!\bare )(?<!\bwas )(?<!\bwere )(?<!\bwill )(?<!\bhas )(?<!\bcan )\bthere\b"
    r"(?!['’]|\s+(?:is|are|was|were|will|has|have|had|may|might|can|could|should|would|"
    r"(?:is|are|was|were|wo|has|have|had|ca|could|should|would)n\W?t)\b)", re.IGNORECASE)
# "O valor inclui argila.": the one that was just said, when the sentence says none itself.
_THE_ONE_SAID = re.compile(r"^\W*(?:o|a|os|as|the|el|la|los|las)\s+(?:nov[oa]\s+|new\s+|nuev[oa]\s+)?(?:valor|preco|taxa|price|fee|precio|tarifa|"
                           r"data|date|fecha|horario|hora|time|link|endereco|address|direccion|desconto|discount|descuento)\b")
# "O endereço é Rua das Flores.": the address itself, which has no figure to show for it.
_THE_ADDRESS_ITSELF = re.compile(r"^\W*(?:o|a|the|el|la)\s+(?:nov[oa]\s+|new\s+|nuev[oa]\s+)?(?:link|endereco|address|direccion)\b.*"
                                 r"(?:\b(?:rua|avenida|praca|alameda|travessa|estrada|street|avenue|road|square|calle|plaza)\b|\w\.\w|@)")
# A pronoun that opens a clause near the start: "If it rains", "Quando ela abrir".
_PRONOUNS = frozenset("it its they them he she him her ele ela eles elas ella ellos ellas".split())
_NEAR = 5                      # words

# What kind of thing it refers to, and how a sentence that names one looks. The first is a day, the last a
# place ("lá" keeps its accent).
_KINDS = (
    (re.compile(r"\b(?:dias?|datas?|days?|dates?|fechas?|vespera|weekends?|then|ate la|semanas?|weeks?|months?|mes)\b"),
     re.compile(r"\b\d{1,2}/\d{1,2}\b|\b\d{4}-\d{2}-\d{2}\b|\b(?:dias?|days?)\s+\d|\d(?:st|nd|rd|th)\b")),
    (re.compile(r"\b(?:horarios?|horas?|times?|hours?|slots?)\b"),
     re.compile(r"\d\s?(?::\d|h\b|hs\b|h\d|horas?\b|hours?\b|[ap]\.?m\b)|\bnoon\b|\bmeio[ -]dia\b|\bmediodia\b|\bas\s+\w+\b")),
    (re.compile(r"\b(?:valor(?:es)?|precos?|precios?|prices?|fees?|amounts?|taxas?)\b"),
     re.compile(r"[$€]|\breais\b|\bd[o]lar|\beuros?\b|\bpesos\b|\d")),
    (re.compile(r"\b(?:links?|enderecos?|direccion(?:es)?|address(?:es)?|sites?)\b"), re.compile(r"\w\.\w|@")),
    (re.compile(r"\b(?:lá|ali|there|allí|allá|ahí|local|lugar|place|sala|rooms?|[nd]?(?:ess|aquel)a sala)\b"),
     re.compile(r"\b(?:salas?|rooms?|ruas?|street|avenida|avenue|calle|predio|edificio|building|estudio|studio|atelie|"
                r"local|lugar|place|sede|unidade|andar|piso|floor|oficina|taller|workshop|campus|escola|escuela|school)\b")),
)
_FAR = 12                      # passages: how far back a thing is looked for, and a heading reaches

_DENIES = frozenset(
    "nao nunca jamais nem nenhum nenhuma sem not never nor neither without cannot none nobody nothing nunca "
    "tampoco ni ningun ninguna ninguno nadie nada ninguem sin so somente apenas solo solamente only except exceto "
    "excepto salvo".split())
_NOT_CONTRACTED = re.compile(r"n['’]t\b", re.IGNORECASE)
# "No" is "not" in English and Spanish, and "in the" in Portuguese: these tell which one it is.
_NOT_PORTUGUESE = frozenset(
    "the that there is are was were will we you it on this those they any ese esa eso esos esas aquel el los "
    "las alli ahi alla hay habra es en y ella ellos ellas su sus".split())
_PORTUGUESE = frozenset("nesse nessa nesses nessas nele nela neles nelas esse essa isso dele dela do da dos das em "
                        "um uma ele eles elas voce ao aos os e".split())
_NO = re.compile(r"\bno\b(?!\s+(?:dias?|sabado|domingo|mes|ano|horario|valor|preco|link|site|forno|estudio|atelie|local|total|"
                 r"fim|final|inicio|mesmo|proximo|grupo|whatsapp|e-?mail)\b)")
_CALLED_OFF = re.compile(r"\b(?:cancel|suspen[ds]|adiad|adiou|encerrad|esgotad|lotad|fechad|cerrad|closed|postpon|called off|"
                         r"agotad|anulad|sold out|fully booked)")

# A denial that is about some day: nobody opens or works, there is no class and no room, it is closed or full.
_NOTHING_THERE = (r"(?:ha|havera|houve|tem|temos|tera|teremos|vai|vamos|ter|haver|mais|hay|habra|tenemos|tendremos|va|a|haber|mas|be|an|any|there|"
                  r"is|are|have|more|been|will|nenhuma?|uma?|una?|ninguna?|outra|otra)")
_DOES_NOT_OPEN = re.compile(
    r"\b(?:abr[aeio]\w*|open\w*|atend\w+|atiend\w+|funcion\w+|trabalh\w+|trabaj\w+|work(?:s|ing)?|run(?:s|ning)?|operat\w+|available|disponiv\w+|"
    r"disponib\w+|expediente)\b")
_CLASS = (r"aulas?|class(?:es)?|clases?|turmas?|grupos?|groups?|vagas?|vacanc(?:y|ies)|vacantes?|seats?|spots?|slots?|room|space|cupos?|plazas?|"
          r"lugar(?:es)?|encontros?|encuentros?|sess(?:ao|oes)|sesion(?:es)?|sessions?|cursos?|courses?|oficinas?|taller(?:es)?|workshops?|horarios?|"
          r"atividades?|actividad(?:es)?|activit(?:y|ies)|events?|eventos?")
_A_CLASS = re.compile(rf"\b(?:{_CLASS})\b")
_NO_CLASS = re.compile(
    rf"(?:\b(?:nao|no|sem|sin|not|nenhuma?|ninguna?|nunca|never|without)|n\W?t)\s+(?:{_NOTHING_THERE}\s+){{0,4}}(?:{_CLASS}|nada|nothing)\b|"
    rf"^\W*(?:nao|no)\s+(?:{_NOTHING_THERE}\s*)+\W*$")
_SHUT = re.compile(
    r"\b(?:fecha(?:mos|m|remos|d[oa]s?)?|cerramos|cierra\w*|cerrad[oa]s?|closed|closes|we(?:\s+will)?\s+close|feriado|recesso|folga|holiday|"
    r"cancelad[oa]s?|cancell?ed|suspens[oa]s?|suspendid[oa]s?|suspended|adiad[oa]s?|postponed|called off|lotad[oa]s?|lotou|lotaram|esgotad[oa]s?|"
    r"esgotou|esgotaram|agotad[oa]s?|sold out|booked|(?:esta\w*|is|are|re|turmas?|salas?|aulas?|class(?:es)?)\s+(?:cheias?|cheios?|llen[oa]s?|"
    r"full|complet[oa]s?))\b")
# What was done, and says it whole: "Seu corte foi cancelado", "Your class was booked". Of the reader's own thing
# it is about no other sentence, and of any other ("A aula foi cancelada") it may still be about a day.
_DONE = (r"(?:cancelad|desmarcad|remarcad|reagendad|agendad|marcad|reservad|adiad|suspens|enviad|mandad|registrad|anotad|confirmad|"
         r"suspendid|anulad|aplazad|programad|reprogramad|apuntad)[oa]s?\b|"
         r"(?:cancell?ed|booked|rebooked|postponed|suspended|scheduled|rescheduled|reserved|sent|registered|noted|confirmed)\b")
_WAS = r"(?:foi|foram|fue|fueron|was|were|(?:ha|han|has|have)\s+(?:sido|been))\s+(?:(?:ja|ya|also|already|tambem|tambien)\s+)?"
_AN_ACT_DONE = re.compile(rf"\w\W+{_WAS}(?:{_DONE})")
# What the one who writes did, or did for the reader: "I already booked your class.", "You are booked in." No door is
# closed by it, as in "We are fully booked.".
_AN_ACT_OF_OURS = re.compile(
    r"\b(?:i|we)(?:\W?ve|\s+(?:have|just|already|now|also))*\s+(?:booked|cancell?ed|postponed|suspended)\b|"
    r"\byou(?:\W?re|\s+are)\s+(?:(?:now|already|all)\s+)?booked\b")
# What was done and promises nothing of what comes: a condition after "Sua vaga foi confirmada" takes it back, and one
# after "Seu recado foi enviado" does not.
_OVER_AND_DONE = re.compile(
    rf"\w\W+{_WAS}(?:(?:cancelad|desmarcad|adiad|suspens|enviad|mandad|registrad|anotad|lancad|suspendid|anulad|aplazad)[oa]s?\b|"
    r"(?:cancell?ed|postponed|suspended|sent|registered|recorded|noted)\b)")
_AN_ACT_ON_THEIRS = re.compile(rf"\b(?:seus?|suas?|teus?|tuas?|sus?|tus?|your)\s+(?:\w+\s+){{1,5}}?(?:(?:ja|ya)\s+)?(?:{_WAS}|(?:esta|estao|estan|is|are)\s+)(?:{_DONE})")


def _head(passage: str) -> "list[str]":
    """The first three words. A sentence that starts with a number ("5/10 é feriado") names its subject."""
    words = re.findall(r"[^\W_]+", plain(passage[:200]))
    return [] if words[:1] and words[0][0].isdigit() else [w for w in words if w.isalpha()][:3]


def leans(passage: str) -> bool:
    """Does it need the passage before it to say what it says?"""
    head = _head(passage)
    return bool(head) and (head[0] in _LEANS or " ".join(head[:2]) in _LEANS_IN_TWO
                           or bool(_POINTS_BACK & set(head))
                           or _AN_ANSWER.match(passage) is not None)


def refers_back(passage: str) -> bool:
    """Does it speak of something an earlier passage named?"""
    text = unicodedata.normalize("NFC", passage)
    near = re.findall(r"[^\W\d_]+", plain(text[:200]))[:_NEAR]
    return (_REFERS.search(text) is not None or bool(_PRONOUNS & set(near))
            or _THE_ONE_SAID.match(plain(text)) is not None and not _names_a_value(text, certain=True)
            and _THE_ADDRESS_ITSELF.match(plain(text)) is None)


def denies(passage: str) -> bool:
    """Does it say no, or put a limit on something?"""
    folded = plain(passage)
    words = set(re.findall(r"[^\W\d_]+", folded))
    return (bool(words & _DENIES) or _NOT_CONTRACTED.search(passage) is not None
            or _CALLED_OFF.search(folded) is not None
            or _NO.search(folded) is not None and (bool(words & _NOT_PORTUGUESE) or not words & _PORTUGUESE))


def narrows(passage: str) -> bool:
    """Does it take back, or put a condition on, the passage before it?"""
    head = _head(passage)
    return (bool(head) and (head[0] in _NARROWS or " ".join(head[:2]) in _NARROWS_IN_TWO
                            or _AN_ANSWER.match(passage) is not None)
            or _only_depends(passage))


def _only_depends(passage: str) -> bool:
    """Does it only say what is still to be paid, or to happen: "Falta só pagar R$ 95.", "Once you pay."?"""
    head = _head(passage)
    return not _corrects(passage) and (
        bool(head) and (head[0] in _ON_A_CONDITION or " ".join(head[:2]) in _ON_A_CONDITION_IN_TWO)
        or _STILL_OWED.search(plain(passage)) is not None or _BUT_A_PRICE.match(plain(passage)) is not None)


def _corrects(passage: str) -> bool:
    return _CORRECTS.match(plain(passage)) is not None or _AN_ANSWER.match(passage) is not None


def _promises(passage: str) -> bool:
    """"Your place is booked.": a promise with no day, no hour, no number and no name in it. One that has any of
    these ("Seu horário é sexta, às 14h.") says it whole, whatever is still to be paid."""
    text = unicodedata.normalize("NFC", passage)
    return (_PROMISE.search(plain(text)) is not None and not any(char.isdigit() for char in text)
            and not names_a_day(text) and _A_NAME_INSIDE.search(text) is None)


def asks(passage: str) -> bool:
    """Is it a question?"""
    return passage.rstrip(AFTER_A_STOP).endswith("?")


def _stops(passage: str) -> bool:
    return passage.rstrip(AFTER_A_STOP).endswith((".", "!", "?", "…"))


def _exclaims(passage: str) -> bool:
    """A few words that name nothing: "Hello, Bia!", "How nice!". "Your place is confirmed!" says something."""
    return (passage.rstrip(AFTER_A_STOP).endswith("!") and len(passage.split()) < SHORT_ITEM
            and not any(char.isdigit() for char in passage) and _cheers(passage))


def _cheers(passage: str) -> bool:
    """Does it start as a greeting, thanks or a cheer do?"""
    head = _head(passage)
    return bool(head) and head[0] in _EXCLAIMS


def names_a_day(text: str) -> bool:
    """Does ``text`` name a day with no digits: a weekday, a month, "today"?

    Portuguese, English and Spanish. "5/10" is not one of these: a reader of dates finds it."""
    return bool(day_names(text))


def _names_a_value(passage: str, *, certain: bool = False) -> bool:
    return any(char.isdigit() for char in in_digits(passage)) or bool(day_names(passage, certain=certain))


def _only_answers(passage: str) -> bool:
    """"Sim!", "Of course, Bia.", "That is right.": a yes or a no, and not what of."""
    if _SO_IT_IS.match(plain(_SPOKEN_TO.sub("", passage))):
        return not asks(passage)
    # "Sim, é esse o valor!" says no more than "Sim!".
    few = SHORT_ITEM + 3 if _AN_ANSWER.match(passage) and _REFERS.search(passage) else SHORT_ITEM
    return (len(passage.split()) < few and (_A_YES_OR_A_NO.match(plain(passage)) is not None or _only_agrees(_SPOKEN_TO.sub("", passage)))
            and not asks(passage) and not _names_a_value(passage))


def _only_agrees(passage: str) -> bool:
    """One word that agrees or refuses, or one of these few: "Sim!", "Combinado.", "It is."."""
    words = re.findall(r"[^\W_]+", plain(passage))
    return ((len(words) == 1 and words[0] in _AGREES or " ".join(words) in _AGREES_IN_TWO)
            and not asks(passage) and not names_a_day(passage))


def _says_there_is(passage: str) -> "set[str]":
    """What a few words say only that there is, or that there is not: the "vaga" of "Temos vagas.". Empty for any other sentence."""
    words = re.findall(r"[^\W_]+", plain(passage))
    of = words[2:] if " ".join(words[:2]) in _AGREES_IN_TWO else words[1:] if words[:1] and words[0] in _AGREES else []
    if not of or len(words) >= SHORT_ITEM or asks(passage) or _names_a_value(passage):
        return set()
    return {word.rstrip("s") for word in of if len(word) > 3 and word not in _AGREES}


def announces(passage: str) -> bool:
    """Is ``passage`` only the short cry that goes with news: "Prontinho!", "Tudo certo.", "All done!"?

    Beside a sentence that you take out, it would still say that something was done: take it out too. A
    greeting, a question and anything with a figure or a day in it are not one.

    ``passage`` is one of :func:`passages`. Two words with no "!" count ("Feito, Bia."), so ask only about a passage
    next to one that goes: on its own, "Clay kiln." is a cry as well."""
    words = passage.split()
    return (bool(_head(passage)) and not _cheers(passage) and not asks(passage) and not names_a_day(passage)
            and not any(char.isdigit() for char in passage)
            and (len(words) < 3 or len(words) < SHORT_ITEM and passage.rstrip(AFTER_A_STOP).endswith("!")))


def only_courtesy(text: str, *, courtesy_words: "Collection[str]", closing_question: "Callable[[str], bool]",
                  offer_is_courtesy: bool = False) -> bool:
    """Does ``text`` say nothing of its own: a greeting, thanks, a short "Yes!", "Anything else?"?

    Ask it of what is left of a reply after a cut. When it is only this it answers nobody, and your own
    sentence should go out instead. A figure, a day or any other word is content. An empty text is courtesy.

    ``courtesy_words``: the words that say nothing in your language ("obrigada", "abraco"), lower case and without
    accents. ``closing_question``: is this passage, which is a question, one that only closes the conversation
    ("Anything else?")? It is called for a passage that ends in a question mark and for no other.

    ``offer_is_courtesy=True``: an offer of help with no question mark ("Qualquer dúvida, é só chamar.", "Let me
    know if you need anything.") says nothing either, unless it names a day or has a figure. It is known by how it
    starts or by a few words, and whatever else its passage says counts as courtesy with it: "Feel free to bring a
    friend.", "Se quiser cancelar, avise a secretaria.", "Qualquer dúvida, é só chamar, já avisei a equipe.". So use the
    answer to put your own sentence in the place of ``text``, and never to let ``text`` out. Left out, such a sentence is
    content."""
    for passage, _space in passages(text):
        if any(char.isdigit() for char in passage):
            return False
        if _exclaims(passage) or _only_agrees(passage) or asks(passage) and closing_question(passage):
            continue
        if offer_is_courtesy and _OFFERS_HELP.search(plain(passage)) and not names_a_day(passage):
            continue
        said = [word for word in re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", passage))
                if plain(word) not in courtesy_words]
        if said and not (_cheers(passage) and len(said) == 1 and said[0][:1].isupper()):    # "Good morning, Bia."
            return False
    return True


def _says_closed(passage: str) -> bool:
    """"Não abrimos.", "5/10 é feriado.", "We have no seats on Friday.": closed, full, or nothing on, whatever the day."""
    folded = plain(passage)
    return (_SHUT.search(folded) is not None or _NO_CLASS.search(folded) is not None
            or _DOES_NOT_OPEN.search(folded) is not None and denies(passage))


def _denies_all(passage: str) -> bool:
    """"Não abrimos.", "We are closed.", "Sem vagas.": a denial with no day, no hour and no other value."""
    return (_says_closed(passage) and _AN_ACT_OF_OURS.search(plain(passage)) is None
            and not asks(passage) and not _names_a_value(passage))


def _limits(passage: str) -> bool:
    """"Não é para iniciantes.", "Only for members.": a no, or a limit, with no value of its own."""
    return (denies(passage) and not asks(passage) and not _names_a_value(passage)
            and _AN_ACT_ON_THEIRS.search(plain(passage)) is None)


def _names_a_day_or_a_date(passage: str) -> bool:
    """A day in words, as :func:`names_a_day`, or one in digits: "5/10", "day 5", "the 5th"."""
    return _KINDS[0][1].search(plain(passage)) is not None or bool(day_names(passage))


def _said_before(exclaims: "list[bool]") -> "list[int]":
    """For each passage, the last one before it that is no exclamation of a few words, or the first one."""
    out = [0] * len(exclaims)
    for i in range(1, len(exclaims)):
        out[i] = i - 1 if not exclaims[i - 1] or i == 1 else out[i - 1]
    return out


def _names_when(passage: str) -> bool:
    """A day, however it is written, or an hour."""
    return _names_a_day_or_a_date(passage) or _KINDS[1][1].search(plain(passage)) is not None


def _next_that_says(parts: "list[str]", at: int) -> int:
    """The passage after ``at`` that is no exclamation of a few words, or ``at`` when there is none."""
    after = at + 1
    while after < len(parts) and _exclaims(parts[after]):
        after += 1
    return after if after < len(parts) else at


def _speaks_of(parts: "list[str]", at: int, said_before: int) -> int:
    """The passage that the one at ``at`` needs: the last one before it that names what it refers to,
    and ``said_before`` when none does."""
    text = unicodedata.normalize("NFC", parts[at]).lower() if refers_back(parts[at]) else ""
    for number, (noun, named) in enumerate(_KINDS):
        if noun.search(plain(text)) or noun.search(text):
            for back in range(at - 1, max(-1, at - 1 - _FAR), -1):
                if named.search(plain(parts[back])) or number == 0 and day_names(parts[back]):
                    return back
            break
    return said_before


def _what_was_refused(parts: "list[str]", at: int) -> int:
    """The passage a bare no at ``at`` refuses, or ``at`` when nothing before it says anything."""
    for back in range(at - 1, max(-1, at - 1 - _FAR), -1):
        if _names_a_value(parts[back]) or not _exclaims(parts[back]):
            greets = len(parts[back].split()) < SHORT_ITEM and _GREETS.match(plain(parts[back])) and not _names_a_value(parts[back])
            return at if greets else back
    return at


def _what_was_denied(parts: "list[str]", at: int) -> "set[int]":
    """The passages a denial at ``at`` may be about: the one before it, the last one before it that names
    a day, and the one after it when that names a day ("We are closed. 5/10 is a holiday."). What was done on a day
    explains no closed door ("The class is full. Your visit on 5/10 was booked.")."""
    folded = plain(parts[at])
    if _AN_ACT_ON_THEIRS.search(folded):
        return set()
    before = at - 1
    while before > 0 and _exclaims(parts[before]):
        before -= 1
    if _AN_ACT_DONE.search(folded) and not leans(parts[at]) and before >= 0 and not _names_when(parts[before]):
        before = -1
    day = next((back for back in range(at - 1, max(-1, at - 1 - _FAR), -1) if _names_a_day_or_a_date(parts[back])), before)
    after = _next_that_says(parts, at)
    explains = _names_a_day_or_a_date(parts[after]) and not (
        after != at and (_AN_ACT_DONE.search(plain(parts[after])) or _AN_ACT_OF_OURS.search(plain(parts[after]))))
    return {i for i in (before, day, after if explains else before) if i >= 0}


def _on_offer(passage: str) -> bool:
    """Does it speak of a day, an hour, a class or an opening: "There is a class on Friday.", "Temos turma de cerâmica."?"""
    folded = plain(passage)
    return not _exclaims(passage) and (
        _names_when(passage) or _A_CLASS.search(folded) is not None or _DOES_NOT_OPEN.search(folded) is not None)


def _said_no_to(parts: "list[str]", at: int, gone: "list[bool]") -> "range":
    """The passages before a no at ``at`` that say the opposite without it: the last one that stays and has something on offer, with the
    ones right before that one ("- Dance: 19h", "- Pottery: 20h", "We have no seats."). None past one that says itself that it is
    closed ("5/10 is a holiday."), nor past a refused one that the no leans on ("It is full."): it was about that one."""
    last = at - 1
    while last >= 0 and (gone[last] or not _on_offer(parts[last])):
        if last <= at - _FAR or _says_closed(parts[last]) or _on_offer(parts[last]) and leans(parts[at]):
            return range(0)
        last -= 1
    first = last
    while first >= 0 and _on_offer(parts[first]) and not _says_closed(parts[first]):
        first -= 1
    return range(first + 1, last + 1)


def _under(parts: "list[str]", heading: int) -> "range":
    """The items under a heading that denies them: a line with no full stop, and what follows it for as
    long as it reads as an item."""
    end = heading + 1
    if not _stops(parts[heading]) and denies(parts[heading]):
        while (end < min(len(parts), heading + 1 + _FAR) and not (_exclaims(parts[end]) or asks(parts[end]))
               and (not _stops(parts[end]) or len(parts[end].split()) < SHORT_ITEM)):
            end += 1
    return range(heading + 1, end)


def with_what_goes(parts: "list[str]", gone: "list[bool]") -> "list[bool]":
    """Which passages go when some of them do: ``gone``, and every passage that would say something else
    without the ones that go.

    ``parts`` are the passages of ONE reply, in order (:func:`passages`), and ``gone`` says of each whether you
    take it out. Both have the same length. The answer has it too, and nothing in ``gone`` comes back."""
    out = list(gone)
    exclaims = [_exclaims(part) for part in parts]
    said = _said_before(exclaims)
    promised = [_PROMISE.search(plain(part)) is not None for part in parts]
    needs = {i: _speaks_of(parts, i, said[i]) for i in range(1, len(parts))
             if leans(parts[i]) or refers_back(parts[i]) or promised[said[i]] and narrows(parts[i])}
    closed = [i for i, part in enumerate(parts) if _denies_all(part)]
    denied = {i: _what_was_denied(parts, i) for i in closed if not refers_back(parts[i])}
    under = [(i, items) for i in range(len(parts)) if (items := _under(parts, i))]
    question = [asks(part) for part in parts]
    explained = {i: _next_that_says(parts, i) for i, part in enumerate(parts)
                 if _only_answers(part) and not (i and question[i - 1])}
    refused = {i: _what_was_refused(parts, i) for i in explained if _A_NO.match(plain(parts[i]))}
    opens = {i: after for i, part in enumerate(parts) if i not in explained and (thing := _says_there_is(part))
             and (after := _next_that_says(parts, i)) > i
             and not thing.isdisjoint(word.rstrip("s") for word in re.findall(r"[^\W_]+", plain(parts[after])))}

    def takes_back(i: int) -> bool:
        """Does the passage at ``i`` take back the one said before it?"""
        part, about = parts[i], parts[said[i]]
        if i in explained or exclaims[said[i]] or not narrows(part):
            return False
        return _corrects(part) or _OVER_AND_DONE.search(plain(about)) is None and (
            not _only_depends(part) or _promises(about))

    def undoes(i: int) -> bool:
        """Does it deny something of the passage it needs? "Falta só pagar R$ 95." denies nothing of it."""
        if i not in needs or i in explained or exclaims[needs[i]] or not denies(parts[i]):
            return False
        return _STILL_OWED.search(plain(parts[i])) is None or refers_back(parts[i]) or _promises(parts[needs[i]])

    # What each one takes with it when it goes.
    with_it = {i: [back for back, goes in ((said[i], takes_back(i)), (needs.get(i, 0), undoes(i))) if goes]
               for i in range(1, len(parts))}
    # A denial with no day of its own that is itself refused takes the day right before it. One that goes because of another sentence may be
    # true, and so may any other limit that is taken back: nothing that they may say no to stays without them.
    no_to: "dict[int, Collection[int]]" = {}
    for i in {*closed, *(back for backs in with_it.values() for back in backs if _limits(parts[back]))}:
        about = denied.get(i, set())
        if not gone[i]:
            no_to[i] = {*_said_no_to(parts, i, gone), *(other for other in about if _on_offer(parts[other]) and not _says_closed(parts[other]))}
        elif said[i] in about and not exclaims[said[i]] and _names_when(parts[said[i]]):
            no_to[i] = {said[i]}
    before: "list[bool]" = []
    while before != out:                                            # until nothing else has to go
        before = list(out)
        for i in range(1, len(parts)):
            out[i] = out[i] or i in needs and out[needs[i]] or out[i - 1] and question[i - 1]
        for i, after in reversed([*explained.items(), *opens.items()]):        # from the end: a row of them goes in one pass
            out[i] = out[i] or out[after]
        for i, what in reversed(refused.items()):
            out[what] = out[what] or out[i]
        for i, about in denied.items():
            out[i] = out[i] or any(out[j] for j in about)
        for i, others in no_to.items():
            for other in others:
                out[other] = out[other] or out[i]
        for i in range(len(parts) - 1, 0, -1):
            if out[i]:
                out[i - 1] = out[i - 1] or question[i - 1]
                for back in with_it[i]:
                    out[back] = True
        for i, items in reversed(under):
            out[i] = out[i] or all(out[item] for item in items)
            for item in items:
                out[item] = out[item] or out[i]
    return out
