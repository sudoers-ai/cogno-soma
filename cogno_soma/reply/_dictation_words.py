"""The words the dictation rules look for: LANGUAGE data, and nothing else.

Portuguese, because these rules read what an author typed in Portuguese, beside the English a model
wrote it back in. In another language nothing matches and no text is restored. ``dictated`` says
what each one decides.
"""

from __future__ import annotations

import re

# A word, for the word-level comparison: any run that is not space.
WORD = re.compile(r"\S+")
# The nouns a line has to name to hand a text over.
TEXT_NOUN = re.compile(r"\b(texto|mensagem|mensagens|aviso|avisos|recado|recados|comunicado|"
                   r"comunicados|seguinte|abaixo)\b", re.IGNORECASE)
# A verb that asks to change a text. Wide on purpose: undoing an edit the author asked for is
# worse than leaving a drift.
TRANSFORM = re.compile(
    r"\b(resum\w*|melhor\w*|corrig\w*|corrij\w*|revis\w*|reescrev\w*|reformul\w*|traduz\w*|"
    r"tradu[cç]\w*|adapt\w*|ajust\w*|encurt\w*|simplific\w*|formaliz\w*|troc\w*|substitu\w*|"
    r"mud\w*|alter\w*|tir\w*|remov\w*|acrescent\w*|adicion\w*|inclu\w*|coloc\w*|exceto|"
    r"arrum\w*|consert\w*|ajeit\w*|organiz\w*|format[ae]\w*|padroniz\w*|edit\w*|respond\w*)\b",
    re.IGNORECASE)
# A contrast or an exception: an edit too.
CONTRAST = re.compile(
    r"\bmas\b|\bsem\s+[oa]\b|\bdeix[ae]\s+(mais|menos)\b"
    r"|\bs[óo]\s+que\b|\bem\s+vez\s+d[eoa]\b|\bao\s+inv[ée]s\b|\bno\s+lugar\s+d[eoa]\b",
    re.IGNORECASE)
# Indirect speech ("tell them that..."), which changes person and case.
INDIRECT = re.compile(r"\b(avis\w*|diz\w*|dig\w*|fal\w*)\s+que\b", re.IGNORECASE)
# A colon that ends the line, after a LETTER: "10:30" is not one.
COLON_END = re.compile(r"[^\W\d_]\s*:\s*$")
# One run framed in quotes.
QUOTED = re.compile(r"«([^«»]+)»|“([^“”]+)”|\"([^\"]+)\"")
# What a model may put around a dictated text and mean nothing by it, folded: a label, a greeting, a
# courtesy, an article. The list is CLOSED: any other word at an end of the text says something, but for the
# name of whom the message is for (`dictated.restore_in_calls`).
WRAPPER = frozenset(
    "a o as os mensagem aviso recado texto comunicado ola oi bom boa dia tarde noite pessoal turma gente "
    "prezado prezada prezados prezadas querido querida queridos queridas obrigado obrigada abraco abracos "
    "ate la atenciosamente att".split())
# A folded word that says NO, in Portuguese or in the English a model may have left, or that takes the
# rest back.
NEGATION = re.compile(
    r"^(?:nao|nunca|jamais|nem|nenhum\w*|ninguem|nada|sem|tampouco|deixou|no|not|never|none|nobody|nothing|"
    r"without|neither|nor|cannot|\w+n['’]t|(?:cancel|adia[dmr]|suspen|encerr|esgot|desmarc|postpon)\w*)$")
# First and second person, on the author's side of a difference.
AUTHOR_PERSON = re.compile(
    r"\b(eu|me|mim|meu|minha|meus|minhas|n[óo]s|nos|vou|vamos|estou|voc[êe]|vc|te|teu|tua)\b",
    re.IGNORECASE)
# Third person, on the model's side.
MODEL_PERSON = re.compile(r"\b(ele|ela|eles|elas|dele|dela|deles|delas)\b", re.IGNORECASE)
# A place to fill in ("[date]", "{name}"): the model resolved it, and it is not final text.
FILL_MARKER = re.compile(r"[\[\]{}<>]")
# A folded word that is a VALUE and not phrasing: a weekday, a month, a relative day.
VALUE_WORD = re.compile(
    r"^(segunda|terca|quarta|quinta|sexta|sabado|domingo|hoje|amanha|ontem|janeiro|fevereiro|"
    r"marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)$")
# "with this text:", wherever the request puts it.
HANDS_OVER = re.compile(
    r"\bcom\s+(?:est[ea]|ess[ea]|[oa]\s+seguinte|[oa])\s+"
    r"(?:texto|mensagem|aviso|recado|comunicado)(?:\s+abaixo)?\s*:", re.IGNORECASE)
# What stands right before a quoted run that IS the message, and not a title inside one.
LEADS_A_QUOTE = re.compile(
    r"\b(?:texto|mensagem|aviso|recado|comunicado|seguinte|abaixo|dizendo)\s*[:,]?\s*$",
    re.IGNORECASE)
# What may follow the closing quote on the way out: the hour, the destination, a courtesy.
AFTER_A_QUOTE = re.compile(
    r"^\s*[.,;!]?\s*(?:$|(?:para|pra|pro|ao|aos|[àa]s?|n[oa]s?|em|dia|hoje|amanh[ãa]|segunda|"
    r"ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo|por\s+favor|obrigad[oa]|valeu)\b"
    r"[^\n]{0,80}$)", re.IGNORECASE)
# The verbs that ask for a send, as people type them: "manda", "mande", "mandar".
SEND_VERBS = (r"mand[ae]r?|envi[ae]r?|agend[ae]r?|program[ae]r?|post[ae]r?|publi(?:ca|car|que)|"
              r"avis[ae]r?|notifi(?:ca|car|que)|divulg(?:a|ar|ue)|compartilh[ae]r?|encaminh[ae]r?|"
              r"dispar[ae]r?")
# A verb that may ask for one: "diga", "passe" and "escreva" also ask for something else.
ASKS_TO_SEND = re.compile(rf"\b(?:{SEND_VERBS}|pass[ae]r?|dig[ao]|escrev[ae]r?)\b", re.IGNORECASE)
# "schedule it for Monday", "the week's schedule": an hour or a noun, not a second delivery. With a
# person after it, it is one.
NOT_A_DELIVERY = re.compile(
    r"(?:agend|program)\w*\b(?!\s+(?:pro|ao|para\s+o)\s+(?!dia\b|pr[óo]ximo\b|fim\b|final\b))",
    re.IGNORECASE)
# A text that SOMEBODY ELSE wrote ("I got this message:").
NOT_THE_AUTHORS = re.compile(
    r"\b(?:receb\w+|cheg(?:ou|aram)|mandou|mandaram|enviou|enviaram|escreveu|escreveram|disse|"
    r"disseram|falou|falaram|perguntou|perguntaram|"
    r"sobre\s+(?:o|a|est[ea]|ess[ea])\s+(?:texto|mensagem|recado))\b", re.IGNORECASE)
# A word back asked of the ASSISTANT about the SEND ("tell me when it is sent"). It has to speak of
# the send: "let me know if you are coming" is what one person writes to another, and stays.
REPORT_BACK = (
    r"(?:me\s+avis[ae]\b\W*(?:(?:por\s+favor|aqui|depois|ok|t[áa])\b\W*)?$|"
    r"(?:(?:me|nos)\s+(?:avis[ae]|confirm[ae]|di(?:z|ga)|fal[ae]|cont[ae]|respond[ae]|mostr[ae]|"
    r"inform[ae]|notifi(?:ca|que))|(?:avis[ae]|confirm[ae]|di(?:z|ga))(?:-me|\s+(?:para|pra)\s+mim))\b"
    r"(?!\W+(?:se\s+(?:voc[êe]|n[ãa]o)|quem)\b)"
    r"[^\n.!?]{0,40}\b(?:(?:envi\w*|mand(?:ar|ou|ad[oa]|e|ei)|post(?:ar|ou|ad[oa])|public\w*|agend\w*|"
    r"program(?:ar|ou|ad[oa])|dispar\w*)\b|"
    r"(?:foi|sair|saiu|deu\s+certo|der\s+certo|estiver\s+(?:feito|pronto|no\s+grupo))\W*$))")
REPORTS_BACK = re.compile(r"^\W*(?:(?:e|depois|a[íi]|por\s+favor)\W+)*" + REPORT_BACK, re.IGNORECASE)
# A first or a last line that talks to the ASSISTANT about the text or the send.
EDGE_INSTRUCTION = re.compile(
    r"^\W*(?:(?:e|depois|por\s+favor)\W+)?(?:corrij\w*|corrig\w*|traduz\w*|resum[aei]\w*|"
    r"reescrev\w*|reformul\w*|melhor[ae]r?\b|encurt\w*|formaliz\w*|simplific\w*|arrum[ae]\w*|"
    r"ajeit\w*|sem\s+(?:o\s+)?(?:emojis?|links?)\b|"
    r"(?:mand|envi|agend|program|post|encaminh)[ae]r?\s+(?:tamb[ée]m|iss[oe]|ess[ea]|est[ea]|"
    r"n[oa]s?\s+grupo|(?:para|pra|pro|ao)\s+(?:[oa]\s+)?grupo)\b|" + REPORT_BACK + ")",
    re.IGNORECASE)
RELATIVE_DAY = re.compile(r"\b(?:hoje|amanh[ãa]|ontem)\b", re.IGNORECASE)
RELATIVE_DAY_EN = re.compile(r"\b(?:today|tonight|tomorrow|yesterday)\b", re.IGNORECASE)
OPENS_A_QUOTE = "«“\""
# The request wants a text MADE FROM this one. "from 11 on" is an hour.
RESHAPES = re.compile(
    r"\bcom\s+base\b|\bbasead[oa]\b|\bem\s+t[óo]picos\b|\btom\b|"
    r"\ba\s+partir\s+d(?:est|ess|[oa]\s+(?:texto|mensagem|aviso|recado|comunicado)\b)|"
    r"\bmais\s+(?!tarde\b|cedo\b|uma?\b|r[áa]pido\b|ess[ea]s?\b|est[ea]s?\b)\w+", re.IGNORECASE)
# The full stop of an ABBREVIATION closes no sentence. An hour and "etc." do close one before a
# capital, a day or a month apart. A title never does.
HOUR_DOT = re.compile(
    r"(?:\b(?i:[ap])\.\s?(?i:m)|(?<=\d)\s?(?i:[ap]m)|\b(?i:etc))\.(?=[ \t]+(?:[^\W_A-ZÀ-Þ]|[^\w\s]|"
    r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|January|February|March|April|May|June|July|August|"
    r"September|October|November|December|Bras[íi]lia))")
TITLE_DOT = re.compile(
    r"\b(?:(?i:dra?s?|sra?s?|srtas?|sta|sto|mrs?|mx|messrs|prof|profas?|profs|enga?|adv|exm[oa]|ilm[oa]|av)\.(?=[ \t])"
    r"|(?i:jan|feb|fev|mar|apr|abr|jun|jul|aug|ago|sep|sept|set|oct|out|nov|dec|dez)\.(?=[ \t]+\d)"
    r"|(?:Ms|St|No|vs)\.(?=[ \t]+[A-ZÀ-Þ0-9])|(?i:e\.g|i\.e|p\.\s?ex)\.(?=[ \t]))")

# -- a text handed over whole, and the sentence that orders it sent ------------------------------

# A colon that may hand a text over: after a letter, so never the one of an hour, and before a blank, so
# never the one of a link.
A_COLON = re.compile(r"[^\W\d_]\s*:(?!\S)")
# An ORDER to send: the verb opens the sentence, or follows a pause or a word of asking ("pode", "preciso que
# você"). "me diga", "antes de mandar", "se eu mandar", "vou avisar" and the noun of "agenda da semana" order none. "me
# agenda" and "agende pra mim" are the favour, and not who will read the text.
ORDERS_A_SEND = re.compile(
    r"(?:^\W*|[,;]\s*|\b(?:favor|pode|poderia|consegue|(?:quero|queria|preciso)(?:\s+que\s+(?:voc[êe]|vc))?)\s+)"
    r"(?!(?:agenda|programa)(?:\s+d[aeo]s?\b|\W*$))"
    rf"(?:(?:me\s+)?agend(?:ar|[ae])\b(?:\s+(?:pra|para)\s+mim\b)?|(?:{SEND_VERBS})\b)", re.IGNORECASE)
# The words that POINT at a text handed over ("este", "o seguinte", "a seguir"). "um aviso para segunda:" points at
# none, and quotes do it by themselves.
POINTS_AT_IT = re.compile(
    r"\b(?:est[ea]s?|ess[ea]s?|isto|isso|seguintes?|abaixo|a\s+seguir|com\s+[oa]\s+(?:texto|mensagem|recado))\b",
    re.IGNORECASE)
# After the verb: the text is for the AUTHOR ("me", "mim"), an answer is what goes, or the order depends on something.
NOT_FOR_ANOTHER = re.compile(r"\b(?:me|mim|respostas?|se|quando|caso)\b", re.IGNORECASE)
# "com exatamente este texto": the order ENDS handing the text over, whatever the group named before it is called.
ENDS_ON_THE_TEXT = re.compile(
    r"\bcom\s+(?:\w+\s+)?(?:est[ea]|ess[ea]|[oa](?:\s+seguinte)?)\s+(?:texto|mensagem|aviso|recado|comunicado)"
    r"(?:\s+abaixo|\s+a\s+seguir)?$", re.IGNORECASE)
# What may go on the SAME order after a comma or an "e": to whom, when, the text, one more send.
_SAME_ORDER = (
    r"(?:(?-i:[A-ZÀ-Þ0-9])|[oa]s?\s+(?:(?-i:[A-ZÀ-Þ])|(?:grupo|texto|mensagem|aviso|recado|comunicado|seguinte)\b)|"
    r"(?:com|para|pra|pro|ao|aos|às?|as|n[oa]s?|em|hoje|amanh[ãa]|dia|segunda|ter[çc]a|quarta|quinta|sexta|"
    rf"s[áa]bado|domingo|por\s+favor|est[ea]s?|ess[ea]s?|isto|isso|{SEND_VERBS})\b)")
# Anything else there is ANOTHER thing asked, and the text after it is its own: "manda este aviso no grupo e veja:".
ANOTHER_THING = re.compile(rf"[,;](?!\s*(?:e\b|{_SAME_ORDER}))|\se(?!\s+{_SAME_ORDER})\s", re.IGNORECASE)
# Right before a quote, the quote is the SUBJECT of the message and not the message: "avisa a turma sobre «...»".
ABOUT_IT = re.compile(r"\bsobre\s*$", re.IGNORECASE)
