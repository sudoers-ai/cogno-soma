"""The values a text writes in WORDS, written in digits, so that one grammar reads both.

"ninety-five dollars" is "95 dollars", "duas e meia da tarde" is "14:30", "the fifth of October" is "5/10"
and "2,5 mil" is "2500". A critique says "95" and the reply says "noventa e cinco": without this the
second one is no value at all to a grammar that reads digits.

:func:`in_digits` rewrites a text to COMPARE it, and never one that a person will read.
:func:`without_other_kinds` takes out the numbers that are no amount: the 5 and the 10 of "5/10" support no
price of $ 10.
:func:`day_names` gives what has no digits to be written in: the weekdays, the months on their own
and the relative days.

LANGUAGE data, in Portuguese, English and Spanish, lower case and without accents. It is not
complete. A word that is also something else in one of the three ("once", "dos", "doce") is a number only
where its neighbours say so ("once horas", "a las dos", "treinta y dos"). Fractions other than a half and
a quarter of an hour are left out, and so are Roman numerals.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Callable, Iterable, Optional

from cogno_soma.reply._passages import plain

__all__ = ["WORDS_OF_VALUES", "announced_prices", "day_names", "days_of", "hours_meant", "in_digits",
           "visible", "what_it_counts", "without_other_kinds"]


def _table(**rows: str) -> "dict[str, int]":
    return {word: int(key[1:]) for key, row in rows.items() for word in row.split()}


_UNITS = _table(
    n0="zero cero", n1="um uma un una uno one", n2="dois duas two", n3="tres three",
    n4="quatro cuatro four", n5="cinco five", n6="seis six", n7="sete siete seven",
    n8="oito ocho eight", n9="nove nueve nine", n10="dez diez ten", n11="onze eleven",
    n12="twelve doze", n13="treze trece thirteen", n14="catorze quatorze catorce fourteen",
    n15="quinze quince fifteen", n16="dezesseis dezasseis dieciseis sixteen",
    n17="dezessete dezassete diecisiete seventeen", n18="dezoito dieciocho eighteen",
    n19="dezenove dezanove diecinueve nineteen", n21="veintiuno veintiun veintiuna",
    n22="veintidos", n23="veintitres", n24="veinticuatro", n25="veinticinco", n26="veintiseis",
    n27="veintisiete", n28="veintiocho", n29="veintinueve")
_TENS = _table(
    n20="vinte veinte twenty", n30="trinta treinta thirty", n40="quarenta cuarenta forty",
    n50="cinquenta cincoenta cincuenta fifty", n60="sessenta sesenta sixty",
    n70="setenta seventy", n80="oitenta ochenta eighty", n90="noventa ninety")
_HUNDREDS = _table(
    n100="cem cento cien ciento", n200="duzentos duzentas doscientos doscientas",
    n300="trezentos trezentas trescientos trescientas",
    n400="quatrocentos quatrocentas cuatrocientos cuatrocientas",
    n500="quinhentos quinhentas quinientos quinientas",
    n600="seiscentos seiscentas seiscientos seiscientas",
    n700="setecentos setecentas setecientos setecientas",
    n800="oitocentos oitocentas ochocientos ochocientas",
    n900="novecentos novecentas novecientos novecientas")
_SCALES = _table(n1000="mil thousand", n1000000="milhao milhoes million millions millon millones")
_BELOW_A_THOUSAND = {**_UNITS, **_TENS, **_HUNDREDS}
_AND = frozenset(("e", "and", "y"))
_NUMBER_WORDS = frozenset({*_BELOW_A_THOUSAND, *_SCALES, "hundred", "hundreds"})

_MONTHS = _table(
    n1="janeiro january enero", n2="fevereiro february febrero", n3="marco march marzo",
    n4="abril april", n5="maio mayo may", n6="junho june junio", n7="julho july julio",
    n8="agosto august", n9="setembro september septiembre setiembre", n10="outubro october octubre",
    n11="novembro november noviembre", n12="dezembro december diciembre")
_WEEKDAYS = _table(
    n0="segunda segundas monday mondays lunes", n1="terca tercas tuesday tuesdays martes",
    n2="quarta quartas wednesday wednesdays miercoles", n3="quinta quintas thursday thursdays jueves",
    n4="sexta sextas friday fridays viernes", n5="sabado sabados saturday saturdays",
    n6="domingo domingos sunday sundays")
#: Weekday words that also count or order things ("a segunda turma").
_ORDER_TOO = frozenset({"segunda", "segundas", "quarta", "quartas", "quinta", "quintas", "terca",
                        "tercas", "sexta", "sextas"})
_RELATIVE = _table(n0="hoje today hoy tonight", n1="amanha tomorrow")
_YESTERDAY = frozenset({"ontem", "yesterday", "ayer"})

_ORDINALS = _table(
    n4="fourth", n5="fifth", n6="sixth", n7="seventh", n8="eighth", n9="ninth", n10="tenth",
    n11="eleventh", n12="twelfth", n13="thirteenth", n14="fourteenth", n15="fifteenth",
    n16="sixteenth", n17="seventeenth", n18="eighteenth", n19="nineteenth", n20="twentieth",
    n30="thirtieth")
_FIRST = _table(n1="primeiro primero first", n2="second", n3="third")

# After a lone "one"/"um", what makes it a number and not an article.
_COUNTED = (r"reais|real|centavos?|cents?|dollars?|d[oó]lar(?:es)?|euros?|pesos?|horas?|hours?|"
            r"minutos?|minutes?|dias?|d[ií]as?|days?|semanas?|weeks?|m[eê]s(?:es)?|months?|anos?|"
            r"años?|years?|mil|thousand|h\b|%|por\s+cento|percent|por\s+ciento")
_WORD = re.compile(r"[^\W\d_]+|\d[\d.,]*(?<![.,])")
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_MONTH = "|".join(sorted((*_MONTHS, "março"), key=len, reverse=True))
_ONE_COUNTS = re.compile(
    rf"[\s-]*(?:{_COUNTED})|\s*(?:o'?clock|[ap]\.\s?m\b|[ap]m)\b|\s+(?:de|of)\s+(?:{_MONTH})\b"
    r"|\s+(?:(?:e|y)\s+\w+\s+)?(?:da|de\s+la)\s+(?:tarde|manh[aã]|madrugada|ma[nñ]ana)\b"
    r"|\s+in\s+the\s+(?:afternoon|morning)\b", re.IGNORECASE)
_AN_HOUR_NEXT = re.compile(r"\b(?:às|as|at|a\s+las?)\s+$", re.IGNORECASE)
_YEAR = r"(?:,?\s+(?:de\s+|del\s+|of\s+)?(\d{4})(?!\d))?"
_DAY_MONTH = re.compile(
    rf"(?<![\d.,/:])(\d{{1,2}})\s?(?:º|°|ª|st|nd|rd|th)?\s+(?:de\s+|of\s+)?({_MONTH})\b{_YEAR}",
    re.IGNORECASE)
_MONTH_DAY = re.compile(
    rf"\b({_MONTH})\s+(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?(?![\d:/%h]|[.,]\d){_YEAR}", re.IGNORECASE)
_DOTTED_DATE = re.compile(r"(?<![\d./-])(\d{1,2})([.-])(\d{1,2})\2(\d{4})(?![\d/-]|\.\d)")
# "2031-10-05T14:30:00.000-03:00": what a machine writes. The seconds and the zone are no hour.
_STAMP = re.compile(
    r"(?<![\d.])(?<!\d-)(\d{4})([-/])(\d{2})\2(\d{2})(?:(T|\s)(\d{2}:\d{2})(?!\d)(?::\d{2}(?:[.,]\d{1,9})?"
    r"(?:\s?Z\b|\s?[+-]\d{2}:?\d{2}(?!\d))?|(?<=T\d\d:\d\d)(?:Z\b|[+-]\d{2}:?\d{2}(?!\d)))?|(?!\d|[/-]\d{1,2}(?!\d)))",
    re.IGNORECASE)
_SHORT_STAMP = re.compile(r"(?<![\w.,-])(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(?:\d{2})?(?:Z|[+-]\d{4})?(?!\w)", re.IGNORECASE)
# "14:30h", "14:30:00", "14h30min", "14 h 30 min" and "14.30h" are 14:30, and "14hs" is 14h.
_CLOCK_AND_UNIT = re.compile(
    r"(?<![\d.,:$€])(?<![$€]\s)([01]?\d|2[0-4])(?:"
    r":([0-5]\d)(?!\d)(?::[0-5]\d(?!\d)(?:[.,]\d+)?)?(?:\s?(?:hs|hrs?|horas?|hours?|h)\b)?"
    r"|h([0-5]\d)(?!\d)(?:\s?m(?:in(?:uto|ute)?s?)?\b)?|\s?h\s?([0-5]\d)\s?m(?:in(?:uto|ute)?s?)?\b"
    r"|\.([0-5]\d)\s?(?:hs|hrs?|horas|h)\b)", re.IGNORECASE)
_HOURS = re.compile(r"(?<![\d.,:])(\d{1,2})\s?hs\b", re.IGNORECASE)
_CENTS = re.compile(
    r"(?<!\d)(\d+)\s+(reais|real|d[oó]lares|d[oó]lar|dollars?|euros?)\s+(?:e|and|y|con)\s+(\d{1,2})\s+"
    r"(?:centavos?|cents?|c[eé]ntimos?)\b", re.IGNORECASE)
_SCALED = re.compile(r"(?<![\d.,])(\d{1,3})(?:[.,](\d{1,2}))?\s*(mil|thousand|k|milh(?:[aã]o|[oõ]es)|"
                     r"millions?|mill[oó]n(?:es)?)\b", re.IGNORECASE)
_PERCENT = re.compile(r"(\d|\b[^\W\d_]+)\s+(?:por\s+ci?ento|per\s?cent)\b(?:(\s+(?:e|y|and)\s+)([^\W\d_]+))?",
                      re.IGNORECASE)
_PERIOD = (r"(?:(?P<pm>p\.\s?m\b\.?|pm\b|(?:da|de|à|pela|(?:de|por|a)\s+la)\s+(?:tarde|noite|noche)\b|"
           r"in\s+the\s+(?:afternoon|evening)\b|at\s+night\b)"
           r"|(?P<am>a\.\s?m\b\.?|am\b|(?:da|de|pela)\s+(?:manh[aã]|madrugada)\b|"
           r"(?:de|por)\s+la\s+(?:ma[nñ]ana|madrugada)\b|in\s+the\s+morning\b))")
_HOUR_OF_THE_DAY = re.compile(
    r"(?<![\d.,:/])(?P<h>\d{1,2})"
    r"(?:\s?[:h]\s?(?P<m>[0-5]\d)|(?:\s*h(?:oras?)?)?\s+(?:e|y)\s+(?P<past>[1-5][05])(?!\d|\s*h))?"
    rf"(?:\s?h(?:oras?|ours?|rs?)?\b)?(?:\s+em\s+ponto|\s+o'?clock)?\s*{_PERIOD}", re.IGNORECASE)
_AT_AN_HOUR = re.compile(
    r"\b(às|à|at|a\s+las|until)\s+(\d{1,2})(?:\s*h(?:oras?|ours?|rs?)?\b)?(?:\s+(?:e|y)\s+(\d{1,2}))?(?:\s+o'?clock)?"
    r"(?=,\s|[.,;!?)]?(?:\s*$|\s*\n|\s+(?:(?:da|de|do|e|em|na|no|com|para|pra|on|in|for|and|with|hoje|"
    r"amanh[aã]|today|tomorrow)\b|(?-i:[A-ZÀ-Þ]))))", re.IGNORECASE)
_NOON = re.compile(r"\b(?:meio[\s-]dia|noon|midday|mediod[ií]a)\b(?P<half>\s+e\s+(?:meia?|30)\b)?",
                   re.IGNORECASE)
_MIDNIGHT = re.compile(r"\b(?:meia[\s-]noite|midnight|medianoche)\b", re.IGNORECASE)
_AND_A_HALF = re.compile(r"\b(\d{1,2})(?:\s*h(?:oras?)?)?\s+(?:e\s+meia|y\s+media)\b", re.IGNORECASE)
_HALF_PAST = re.compile(r"\bhalf\s+past\s+(\d{1,2})\b", re.IGNORECASE)
_QUARTER_PAST = re.compile(r"\b(?:quarter\s+past\s+(\d{1,2})|(\d{1,2})\s+y\s+cuarto)\b", re.IGNORECASE)
_MINUTES_TO = re.compile(
    r"\b(?:(?:um|a|un)\s+)?(?:(?P<quarter>quarter|quarto)|(?<!\bde )(?<!\bdas )(?P<m>5|10|15|20|25)(?:\s+min(?:uto|ute)?s?)?)\s+(?:para\s+(?:as?|[àa]s)|to)\s+"
    r"(?P<h>\d{1,2})(?!\s?[%/\d]|\s+(?:reais|d[oó]l|euros?|pesos?))\b|\blas\s+(?P<las>\d{1,2})\s+menos\s+(?:(?P<cuarto>cuarto)|(?P<less>5|10|20|25))\b",
    re.IGNORECASE)
_TEN = re.compile(r"\b(?:(?:uma|una)\s+)?(?P<ten>dezena|decena|centena)\b", re.IGNORECASE)
_HALF_HOUR = re.compile(r"\b(?:meia\s+hora|half\s+an\s+hour|media\s+hora)\b", re.IGNORECASE)
_DOZEN = re.compile(r"\b(?:(?P<half>meia|half\s+a|media)\s+|(?:uma|a|una)\s+)?(?:d[uú]zia|dozen|docena)\b",
                    re.IGNORECASE)


# The Spanish 2, 11 and 12, which are other words in Portuguese and English, and what tells them apart.
_OTHERWISE_A_WORD = {"dos": "two", "once": "eleven", "doce": "twelve"}
_SPANISH_NEXT = re.compile(
    r"\s+(?:horas|semanas|d[ií]as|a[nñ]os|veces|mil\b|millones|cientos|d[oó]lares|pesos|euros|reales|c[eé]ntimos|"
    r"y\s+(?:media|cuarto)\b)", re.IGNORECASE)
_PORTUGUESE_NEXT = re.compile(r"dos\s+dias\b", re.IGNORECASE)                                # "of the days"
_SPANISH_BEFORE = re.compile(
    r"\b(?:las|(?:treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)\s+y|ciento|\w{3,7}cient[oa]s|quinient[oa]s)\s+$",
    re.IGNORECASE)


def _is_spanish(text: str, begin: int, end: int) -> bool:
    return (_SPANISH_NEXT.match(text, end) is not None and _PORTUGUESE_NEXT.match(text, begin) is None
            or _SPANISH_BEFORE.search(text[max(0, begin - 16):begin]) is not None)


class _Number:
    """One number being read, word by word."""

    def __init__(self) -> None:
        self.total, self.group = 0, 0
        self.scale = 10 ** 9        # the next scale has to be smaller
        self.room = 1000            # and so does the next word of this group

    def take(self, word: str) -> bool:
        """Read ``word`` into the number, or say that it does not continue it."""
        value = _BELOW_A_THOUSAND.get(word)
        if value is not None and value < self.room:
            self.group += value
            self.room = 100 if value >= 100 else 10 if word in _TENS else 0
        elif word in ("hundred", "hundreds") and (self.room == 1000 or 0 < self.group < 20):
            self.group, self.room = (self.group or 1) * 100, 100
        elif word in _SCALES and _SCALES[word] < self.scale:
            self.scale = _SCALES[word]
            self.total += (self.group or 1) * self.scale
            self.group, self.room = 0, 1000
        else:
            return False
        return True

    @property
    def value(self) -> int:
        return self.total + self.group


# What a number counts: the "encontros" of "três encontros", the "peças" of "uma dúzia de peças".
_COUNTED_THING = re.compile(r"[\s-]*(?:(?:de|of)\s+)?(%|[^\W\d_]+)", re.IGNORECASE)


def what_it_counts(text: str, end: int) -> str:
    """The word after the number that ends at ``end`` of ``text``, lower case and with no accents, or ``""``."""
    thing = _COUNTED_THING.match(text, end)
    return plain(thing[1]) if thing else ""


def _numbers(text: str, counted: "Optional[set[tuple[int, str]]]") -> str:
    words = [(m.start(), m.end(), plain(m.group(0))) for m in _WORD.finditer(text)]
    words = [(a, b, _OTHERWISE_A_WORD[w]) if w in _OTHERWISE_A_WORD and _is_spanish(text, a, b) else (a, b, w)
             for a, b, w in words]
    out: "list[str]" = []
    done = i = 0
    while i < len(words):
        if words[i][2] not in _NUMBER_WORDS:
            i += 1
            continue
        number, start, last = _Number(), i, i
        while i < len(words):
            word = words[i][2]
            between = text[words[i - 1][1]:words[i][0]] if i > start else ""
            if between.strip(" \t\n-") or between.count("\n") > 1:
                break
            if word in _AND and i + 1 < len(words) and words[i + 1][2] in _NUMBER_WORDS:
                i += 1
                continue
            if not number.take(word):
                break
            last, i = i, i + 1
        i = max(i, last + 1)
        begin, end = words[start][0], words[last][1]
        if (last == start and _UNITS.get(words[start][2]) == 1 and not _ONE_COUNTS.match(text, end)
                and not (words[start][2] in ("uma", "una") and _AN_HOUR_NEXT.search(text[max(0, begin - 8):begin]))):
            continue                                                    # an article
        if counted is not None and (thing := what_it_counts(text, end)):
            counted.add((number.value, thing))
            continue
        out += [text[done:begin], str(number.value)]
        done = end
    return "".join(out) + text[done:]


def _ordinal(word: "re.Match[str]") -> str:
    tens = plain(word["tens"] or "")
    key = plain(word["ordinal"])
    value = _ORDINALS.get(key) or _FIRST.get(key)
    if value is None or (key in _FIRST and not tens and not word["of"]):
        return word.group(0)
    return f"{_TENS.get(tens, 0) + value}{word['of'] or ''}"


_ORDINAL = re.compile(
    rf"\b(?:(?P<tens>twenty|thirty)[\s-]+)?(?P<ordinal>{'|'.join([*_ORDINALS, *_FIRST])})\b"
    rf"(?P<of>\s+(?:de\s+|of\s+)?(?:{_MONTH})\b)?", re.IGNORECASE)
_MONTH_ORDINAL = re.compile(rf"\b({_MONTH})\s+(?:the\s+)?(first|second|third)\b", re.IGNORECASE)


def _date(day: str, month: str, year: Optional[str]) -> str:
    return f"{int(day)}/{_MONTHS[plain(month)]}" + (f"/{year}" if year else "")


def _day_month(m: "re.Match[str]") -> str:
    return _date(m[1], m[2], m[3]) if 1 <= int(m[1]) <= 31 else m.group(0)


def _month_day(m: "re.Match[str]") -> str:
    return _date(m[2], m[1], m[3]) if 1 <= int(m[2]) <= 31 else m.group(0)


def _clock(m: "re.Match[str]") -> str:
    hour, minute = int(m["h"]), m["m"] or m["past"] or "00"
    if hour > 23 or (m["past"] and (hour > 12 or minute == "10")):          # "from 9 to 10 at night"
        return m.group(0)
    if m["pm"]:
        hour += 12 if hour < 12 else 0
    elif hour == 12:
        hour = 0
    return f"{hour}:{minute} {m['am'] or ''}"                      # "9:00 da manhã" is never 21:00


def _minutes_to(m: "re.Match[str]") -> str:
    """"Quinze para as duas", "a quarter to two" and "las dos menos cuarto" are 1:45."""
    hour = int(m["h"] or m["las"])
    minutes = 15 if m["quarter"] or m["cuarto"] else int(m["m"] or m["less"])
    english = not m["quarter"] and " to " in m.group(0)                                 # "from 5 to 10"
    if english or not 1 <= hour <= 24:
        return m.group(0)
    return f"{'las ' if m['las'] else ''}{hour - 1}:{60 - minutes}"


def _at_an_hour(m: "re.Match[str]") -> str:
    hour, minute = int(m[2]), int(m[3] or 0)
    return m.group(0) if hour > 24 or minute > 59 else f"{m[1]} {hour}:{minute:02d}"


def _stamp(m: "re.Match[str]") -> str:
    return f"{int(m[4])}/{int(m[3])}/{m[1]}" + (f" {m[6]}" if m[6] else "")


def _percent(m: "re.Match[str]") -> str:
    """"twelve percent", and not "it goes for (por) a hundred and twenty (cento e vinte)"."""
    if not (m[1].isdigit() or plain(m[1]) in _NUMBER_WORDS) or (m[3] and plain(m[3]) in _NUMBER_WORDS):
        return m.group(0)
    return f"{m[1]}%{m[2] or ''}{m[3] or ''}"


def _scaled(m: "re.Match[str]") -> str:
    times = 1000 if m[3].lower() in ("mil", "thousand", "k") else 1_000_000
    decimals = m[2] or ""
    return str(int(m[1] + decimals) * times // 10 ** len(decimals))


def visible(text: str) -> str:
    """``text`` with each letter written one way, and without the characters nobody sees."""
    return _INVISIBLE.sub("", unicodedata.normalize("NFC", text))


def in_digits(text: str, counted: "Optional[set[tuple[int, str]]]" = None) -> str:
    """``text`` with its numbers, dates and hours in digits: ``95``, ``5/10/2031``, ``14:30``.

    With ``counted``, a number in words that says what it counts stays in words, and the set takes both: ``(3, "encontros")``."""
    def in_words(value: "Callable[[re.Match[str]], int]") -> "Callable[[re.Match[str]], str]":
        def number(m: "re.Match[str]") -> str:
            thing = "" if counted is None else what_it_counts(m.string, m.end())
            if counted is None or not thing:
                return str(value(m))
            counted.add((value(m), thing))
            return m[0]
        return number

    text = _STAMP.sub(_stamp, visible(text))
    text = _SHORT_STAMP.sub(lambda m: f"{int(m[3])}/{int(m[2])}/{m[1]} {m[4]}:{m[5]}", text)
    text = _HOURS.sub(r"\1h", _CLOCK_AND_UNIT.sub(lambda m: f"{m[1]}:{m[2] or m[3] or m[4] or m[5]}", text))
    text = _SCALED.sub(_scaled, _PERCENT.sub(_percent, text))
    text = _DOZEN.sub(in_words(lambda m: 6 if m["half"] else 12), text)
    text = _TEN.sub(in_words(lambda m: 100 if m["ten"].lower() == "centena" else 10), text)
    if counted is None:
        text = _HALF_HOUR.sub("30 min", text)
    text = _NOON.sub(lambda m: "12:30" if m["half"] else "12:00", text)
    text = _MIDNIGHT.sub("0:00", text)
    text = _MONTH_ORDINAL.sub(lambda m: f"{m[1]} {_FIRST[m[2].lower()]}", _ORDINAL.sub(
        lambda m: _ordinal(m) if counted is None or m["of"] else m[0], text))
    text = _numbers(text, counted)
    text = _CENTS.sub(lambda m: f"{m[1]}.{int(m[3]):02d} {m[2]}", text)
    text = _DOTTED_DATE.sub(lambda m: f"{m[1]}/{m[3]}/{m[4]}", text)
    text = _MONTH_DAY.sub(_month_day, _DAY_MONTH.sub(_day_month, text))
    text = _AND_A_HALF.sub(lambda m: f"{m[1]}:30", text)
    text = _HALF_PAST.sub(lambda m: f"{m[1]}:30", text)
    text = _MINUTES_TO.sub(_minutes_to, _QUARTER_PAST.sub(lambda m: f"{m[1] or m[2]}:15", text))
    return _AT_AN_HOUR.sub(_at_an_hour, _HOUR_OF_THE_DAY.sub(_clock, text))


# The part of the day a text names away from its hour ("de manhã, às 9"). "Mañana" on its own is tomorrow,
# "mais tarde" is later, and "boa noite" is a greeting.
_A_MORNING = (r"(?:a\.\s?m\b\.?|(?<!good )mornings?\b|manh[aã]s?\b|(?:logo|bem)\s+cedo\b|madrugadas?\b|matutin[oa]s?\b|dawn\b|"
              r"(?:de|por|en|a|cada)\s+la\s+ma[nñ]ana\b|(?:esta|cada)\s+ma[nñ]ana\b)")
_A_LATER_PART = (r"(?:p\.\s?m\b\.?|pm\b|(?<!good )(?:afternoon|evening|night)s?\b|tonight\b|vespertin[oa]s?\b|"
                 r"no[ct]*turn[oa]s?\b|(?<!boa )(?<!meia[ -])(?<!buena )(?<!media )no(?:ite|che)\b|"
                 r"(?:à|a|da|de|pela|na|toda|cada|essa|esta|nesta|la)\s+tarde\b)")
_MORNING = re.compile(rf"\b{_A_MORNING}", re.IGNORECASE)
_LATER_PART = re.compile(rf"(?<!\w){_A_LATER_PART}", re.IGNORECASE)
_HOUR_OF_A_MORNING = re.compile(
    rf"(?<![\d:])(\d{{1,2}}):[0-5]\d\s+(?:am\b|(?:da\s+|de\s+|pela\s+|in\s+the\s+)?{_A_MORNING})", re.IGNORECASE)
_WRITTEN_CLOCK = re.compile(
    r"(?<![\d:.,])(\d{1,2})(?:\s?(?::|h)\s?[0-5]\d(?!\d)|\s?hs?\b)", re.IGNORECASE)
_AN_HOUR = re.compile(r"(?<![\d:.,/])(1[2-9]|2[0-3])(?=:[0-5]\d(?!\d)|\s?h(?:oras?|ours?)?\b)", re.IGNORECASE)


def hours_meant(text: str) -> "Callable[[int], tuple[int, ...]]":
    """Which hours of the day an hour ``text`` writes may be. "At 2" may be 14:00. The 2 of "2:00" or
    "2h" is not, and neither is the one of "2 in the morning", while the 9 of "at night, at 9:00" is 21 and no other.
    Midnight is never noon."""
    written = in_digits(text)
    in_the_morning = {int(hour) for hour in _HOUR_OF_A_MORNING.findall(written)}
    rest = _HOUR_OF_A_MORNING.sub(" ", written)
    morning = _MORNING.search(rest) is not None
    later = _LATER_PART.search(rest) is not None and _AN_HOUR.search(rest) is None       # "to 20h, at night"
    on_the_clock = {int(hour) for hour in _WRITTEN_CLOCK.findall(text)}

    def meant(hour: int) -> "tuple[int, ...]":
        if not 0 < hour < 12 or hour in in_the_morning or morning and not later:
            return (hour,)
        if later and not morning:
            return (hour + 12,)
        return (hour,) if hour in on_the_clock else (hour, hour + 12)

    return meant


# A number that says what kind of thing it counts, and it is not money. An alternative each.
_GAP = r"[^\S\n]"
_NUMBER = r"\d(?:[\d.,]*\d)?"
# The same before its unit. It is looked for from every digit of a run, so the run is read only where 64 characters or
# fewer are left of it: no amount is as long, and the time grows with the text and not with its square.
_BEFORE_ITS_UNIT = rf"\b(?![\d.,]{{65}}){_NUMBER}"
_TIME_UNIT = (r"(?:h|hs|hrs?|horas?|hours?|min|mins|minutos?|minutes?|segundos?|seconds?|dias?|d[ií]as?|days?|"
              r"semanas?|weeks?|m[eê]s(?:es)?|months?|anos?|a[nñ]os?|years?)\b")
_THING = (r"(?:salas?|rooms?|quartos?|habitaci[oó]n|classrooms?|andar|piso|floor|mesas?|tables?|assentos?|asientos?|"
          r"seats?|ids?|c[oó]digo|code|n[uú]mero|number|p[aá]ginas?|pages?|lote|turmas?|groups?|grupos?|vagas?|"
          r"spots?|cupos?|lugares|alunos?|alumnos?|students?|pessoas?|personas?|people|item|itens|notas?|idades?|age|edad|"
          r"n[ií]vel|level|km|kg|cm|ml|litros?|liters?|metros?|meters?|x|vezes|veces|times)")
_A_DAY = r"(?:0?[1-9]|[12]\d|3[01])(?!\d)"
# A key whose name ends in what it counts ("window_days", "roomId"), and one that is a part of a date
# or an hour on its own. "price_per_hour" is neither. A date is taken whole: the 10 of "6/10/2031" is no amount.
_COUNTS = (r"(?:(?<![^\W_])|(?-i:(?<=[a-z])(?=[A-Z])))(?:days|dias|d[ií]as|hours|horas|min(?:ute|uto)?s|weeks|"
           rf"semanas|months|meses|years|anos|a[nñ]os|{_THING})")
_SAYS = r"[\"']?\s*[:=]\s*[\"']?"
_PART = (rf"\b(?:(?:dia|d[ií]a|day|data|date|fecha){_SAYS}(?:0?[1-9]|[12]\d|3[01])|(?:m[eê]s|month){_SAYS}(?:0?[1-9]|1[0-2])"
         rf"|(?:hora|hour){_SAYS}(?:[01]?\d|2[0-4])|(?:minuto|minute){_SAYS}[0-5]?\d"
         rf"|(?:ano|a[nñ]o|year){_SAYS}\d{{4}})(?:[/-]\d{{1,4}}){{0,6}}(?![\d%]|[.,/-]\d)")
_A_RATE = r"(?<!por )(?<!per )(?<!cada )(?<!each )(?<!/)"
#: A field that is a part of a date or of an hour on its own: ``"hour": 8``, ``"day": 20``, ``month=10``.
A_TIME_FIELD = re.compile(_A_RATE + _PART, re.IGNORECASE)
# "10/mai", "10 a 12 de maio", "10-12/5", "May 9, 10 and 11", "sexta, 10", "el 10", "10-5", "10/2031", "2031-10".
_SHORT_MONTH = (rf"(?:{_MONTH}|(?:jan|fev|feb|mar|abr|apr|mai|jun|jul|ago|aug|set|sept?|out|oct|nov|dez|dec|ene|dic)\b\.?)")
_MORE_DAYS = rf"(?:\s*(?:,|[-–]|\b(?:e|y|and|ao?|al|to|at[eé])\b)\s*{_A_DAY}(?![%:h]|[.,]\d))"
_A_WEEKDAY = (r"(?:segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo|lunes|martes|mi[eé]rcoles|jueves|viernes|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
              r"seg|qua|qui|sex|s[aá]b|dom|mon|tue|wed|thu|fri|sat|sun)(?:-feira)?\b\.?")
_DAYS = (rf"(?<![\d.,/$€]){_A_DAY}{_MORE_DAYS}{{1,12}}\s*(?:/\s?\d{{1,2}}(?!\d)|(?:de\s+|of\s+)?{_SHORT_MONTH})",
         rf"(?<![\d.,/$€]){_A_DAY}{_GAP}?[/.-]?{_GAP}?(?:de\s+)?{_SHORT_MONTH}(?!\w)",
         rf"\b{_SHORT_MONTH}\s?[:/-]?{_GAP}*{_A_DAY}(?![%:h/]|[.,]\d){_MORE_DAYS}{{0,12}}(?!/)",
         rf"\b{_A_WEEKDAY},?{_GAP}+{_A_DAY}(?![%:h/]|[.,]\d)", rf"\bel{_GAP}+{_A_DAY}(?![%:h/]|[.,]\d)",
         rf"(?<![\w.,/$€-])(?<![$€]\s){_A_DAY}-(?:0?[1-9]|1[0-2])(?![\w/-]|[.,]\d)", r"(?<![\d.,/$€])(?:0?[1-9]|1[0-2])/\d{4}(?![\d/])",
         r"(?<![\w.,/$€-])(?<![$€]\s)(?:19|20)\d\d[/-](?:0[1-9]|1[0-2])(?![\w/-]|[.,]\d)")
_OTHER_KIND = re.compile("|".join((
    r"https?://\S+", *_DAYS, r"#\s?\d{1,6}(?![\d%]|[.,]\d)",
    r"\+\d[\d\s-]{7,}\d|\(\d{2,3}\)\s?\d{3,5}[\s-]?\d{4}|(?<!\d)\d{5}-\d{4}(?!\d)",      # a telephone
    r"(?<![\d./-])\d{1,2}/\d{1,2}/\d{4}(?:/\d{1,2}/\d{1,2}/\d{4})+(?!\d)",                       # from a day to another
    r"(?<![\d./-])\d{1,4}([/.-])\d{1,2}\1\d{1,4}(?![\d/-]|\.\d)", r"(?<![\d./-])\d{1,2}/\d{1,2}(?![\d/])",
    r"(?<![\d.,:])\d{1,2}(?::|h)\d{2}(?::\d{2})?(?!\d)",
    r"(?<![\d.,])(?:[01]?\d|2[0-4])\s*(?:[-–]|\b(?:a|às|as|to|e|and|y|at[eé])\b)\s*(?=\d{1,2}(?:\s?h\b|:\d\d|\s?horas?\b))",
    rf"{_BEFORE_ITS_UNIT}{_GAP}?(?:%|por\s+ci?ento\b|per\s?cent\b)",
    rf"{_BEFORE_ITS_UNIT}(?:{_GAP}|-)?{_TIME_UNIT}", rf"{_BEFORE_ITS_UNIT}{_GAP}?(?:st|nd|rd|th|[ºª°])(?!\w)",
    rf"\b{_A_DAY}{_GAP}+(?:de\s+|of\s+)?(?:{_MONTH})\b(?:,?\s+(?:de\s+|del\s+|of\s+)?\d{{4}}(?!\d))?",
    rf"\b(?:{_MONTH}){_GAP}+(?:the\s+)?{_A_DAY}(?:,?\s+\d{{4}}\b)?(?!%|[.,]\d)",
    rf"{_A_RATE}\b(?:dias?|d[ií]as?|days?){_GAP}+{_A_DAY}(?!%|[.,]\d)(?:\s*(?:,|/|-|\b(?:e|y|and|ao?|to)\b)\s*"
    rf"{_A_DAY}(?!%|[.,]\d))*(?:[/-](?:\d{{4}}|\d\d)(?!\d))?",                       # "dia 20/4/2036": its year goes with it
    rf"{_COUNTS}{_SAYS}{_NUMBER}(?![\d%/:]|[.,]\d|h\d)", _A_RATE + _PART,
    rf"\b{_THING}{_GAP}*(?:#|n[.ºo°]+{_GAP}*)?\d{{1,6}}(?![\d%/:]|[.,]\d|h\d)", rf"\b\d{{1,6}}{_GAP}+{_THING}\b",
)), re.IGNORECASE)


def without_other_kinds(text: str) -> str:
    """``text`` without the numbers that say they are no amount of money: the parts of a date and of
    an hour, a duration, a percentage, an ordinal, a telephone, the number of a room or of seats. A
    number that says nothing of itself stays."""
    return _OTHER_KIND.sub("; ", _AT_AN_HOUR.sub("; ", text))


# What announces a price, up to the number. Portuguese, English and Spanish.
_ANNOUNCED = re.compile(
    r"\b(?:cust\w+|sa(?:i|em|iu|e)\s+(?:por|a)|fic(?:a|am|ou)\s+(?:por|em)|pre[cç]os?|valor(?:es)?|cobr\w+|pag(?:a|am|o|ue|uei|ou|ar|as)|"
    r"tarifas?|taxas?|mensalidades?|cost\w*|pric\w+|fees?|charg\w+|pa(?:y|ys|id)|cuestan?|costar\w*|precios?|"
    rf"valen?|sale\s+(?:por|a))\b[^\d\n.!?;]{{0,40}}(?<![$€])({_NUMBER})", re.IGNORECASE)


def announced_prices(text: str) -> "set[str]":
    """The numbers of ``text`` with no unit that the words before them call a price: "costs 95"."""
    return {found[1] for found in _ANNOUNCED.finditer(without_other_kinds(text))}


_MAY_ASKS = re.compile(r"May\s+(?:I|we|you)\b")             # "May I call you?" names no month


def day_names(text: str, *, certain: bool = False) -> "set[tuple[str, int]]":
    """The days ``text`` names with no digits: ``("weekday", 0 for Monday)``, ``("month", 10)`` and
    ``("relative", 1)``. ``certain`` leaves out the months, the relative days and the Portuguese
    weekdays that are also ordinals, unless they are written with "-feira"."""
    out: "set[tuple[str, int]]" = set()
    for found in re.finditer(r"[^\W\d_]+(?:-feiras?)?", text):
        word, _, feira = plain(found.group(0)).partition("-")
        if word in _WEEKDAYS and (feira or not certain or word not in _ORDER_TOO):
            out.add(("weekday", _WEEKDAYS[word]))
        elif not certain and word in _MONTHS and found.group(0) != "may" and not _MAY_ASKS.match(text, found.start()):
            out.add(("month", _MONTHS[word]))
        elif not certain and (word in _RELATIVE or word in _YESTERDAY):
            out.add(("relative", _RELATIVE.get(word, -1)))
    return out


def days_of(keys: "Iterable[tuple[object, ...]]") -> "set[tuple[str, int]]":
    """The days the full dates among these keys fall on, and the months of all of them."""
    out: "set[tuple[str, int]]" = set()
    for key in keys:
        if key[0] != "date":
            continue
        day, month, year = (int(str(part)) if part is not None else 0 for part in key[1:4])
        out.add(("month", month))
        try:
            out.add(("weekday", date(year, month, day).weekday()))
        except ValueError:                       # no year, or no such day
            pass
    return out


#: Every word this module reads as a value. A capital does not make a name of one.
WORDS_OF_VALUES = frozenset({*_NUMBER_WORDS, *_MONTHS, *_WEEKDAYS, *_RELATIVE, *_YESTERDAY,
                             *_ORDINALS, "feira"})
