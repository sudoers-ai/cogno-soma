"""``cogno_soma.reply.addressee``: a stored text is a person's only when nothing in it speaks to somebody else."""

from __future__ import annotations

from difflib import SequenceMatcher

import pytest

from cogno_soma.reply import _notice_words as words
from cogno_soma.reply import addressee as a

PEOPLE = ["Carla Teske", "Runo Teske", "Marlene Dias", "Bloco Azul 27", "Rosa Lua", "Mãe da Joana Brim"]


def alike(one, other):
    return SequenceMatcher(None, one, other).ratio() >= 0.75


def near_enough(one, other):
    return SequenceMatcher(None, one, other).ratio() >= 0.6


def who(person="Carla Teske", *refused, others=PEOPLE, signed_by=(), companies=(), alike=alike):
    return a.WhoIsWho(person=person, refused=refused or ("Valquiria Teske",), others=others, alike=alike,
                      signed_by=signed_by, companies=companies)


def read(text, *names, about=False, **kw):
    return a.addressee(text, who(*names, **kw), about=about)


# ── what is proved ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "", "👍", "Por favor, faça o lançamento das notas até sexta.", "Lembrete: reunião amanhã às 14h na sala 2.",
    "Bom dia! Tudo bem? A reunião mudou para as 15h.", "Olá! Preciso das notas do segundo bimestre.",
    "Prezada professora, segue o calendário das provas.", "Professora, por favor envie o relatório.",
    "Pessoal, a escola estará fechada na segunda-feira.", "ATENÇÃO: prova dia 12/10, às 9h.",
    "Bom dia, professora! O boleto vence na quinta.", "Faça, por favor, o fechamento das notas.",
    "Nos próximos dias teremos as avaliações.", "Obrigado, aguardo o retorno.", "Entregue até 30/11.",
    "Hello! Please submit the grades by Friday.", "Hola, por favor envíe las notas el viernes.",
    "Olá!\nPor favor... envie as notas.\nObrigada!", "Boa tarde, equipe. O plantão começou.",
    "1) enviar as notas; 2) avisar a turma.", "Lembrete 2: 3 faltas em março/abril.",
    "Seu filho faltou hoje.", "Envie seu relatório em 10 dias.", "Traga seu violino hoje.", "Muito Obrigado!",
    "Lembrete: Marque a reunião.", "Mesa 4: envie as notas.", "O Sr. pode vir amanhã?", ". Envie as notas.",
    "Avise os alunos faltosos hoje.", "14h: Traga as frutas.", "Reunião às 14horas.", ": Envie as notas.",
    "Obrigado. Muito!", "Olá 2B! A prova é amanhã.", "ENVIE AS notas hoje.", "Traga à noite frutas e água.",
    "Traga bem cedo frutas e água.",
    "As notas da turma b. Marque a data.", "Recebi o Documento, obrigado.", "Em 10 dias, envie as notas.",
    "Bom dia, professora! Marque a reunião.", "Obrigado, prof.\nMarque a reunião.", "NÃO SE atrasem.",
    "Traga um bom quitute.",
    "14h reunião com o professor.", "Traga a caneta, o quitute.", "Professores e alunos, a prova é amanhã.",
    "De acordo, obrigado.", ".Envie as notas.", "'Envie as notas.'", "It starts at ten o'clock."])
def test_a_notice_that_names_nobody(text):
    assert read(text) == a.NOBODY


@pytest.mark.parametrize("text", [
    "Carla, por favor lance as notas.".replace("lance", "envie"), "Olá Carla! Tudo bem?", "Olá, Carla Teske!",
    "Prof. Carla, envie as notas.", "Bom dia, professora Carla.", "Por favor, Carla, envie as notas.",
    "Envie as notas, Carla.", "Olá, Teske!", "Para Carla: envie as notas.", "CARLA, envie as notas.",
    "'Carla, envie as notas.'",
    "Olá, carla!", "*Carla*, envie as notas.", "Obrigado, Carla"])
def test_only_the_person_is_named(text):
    assert read(text) == a.THE_PERSON


@pytest.mark.parametrize("text", [
    "Carla, o aluno Pedro faltou.", "Olá, Carla! As notas estão no Girassol.", "carla, o pedro faltou",
    "Bom dia, professora Carla. O Pedro saiu.", "Para Carla: avise a Marlene.", "Carla, infelizmente, o Pedro faltou.",
    "Carla, envie as notas, zelosamente, até sexta.",
    "Carla Teske, o Bloco 30 fechou.", "Olá, professora! Carla, o Pedro faltou.",
    "Carla, a turma da Carla começa às 9h.", "Olá, aluna! Carla, o Pedro faltou.",
    "Carla e a equipe, o Pedro faltou.", "Carla e alunos, o Pedro faltou.", "Oi Carla e todos, o Pedro faltou.",
    "Oi Carla e equipe da tarde, o Pedro faltou.", "Muito bom dia Carla, o Pedro faltou.",
    "Coordenadora Carla, o Pedro faltou.", "Bom dia, Dona Carla, o Pedro faltou.",
    "Oi Carla e bom dia! O Pedro faltou.",
    "Carla, o Pedro faltou. Obrigado, Carla.", "À professora\nCarla Teske, o Pedro faltou.",
    "Oi Carla e se puder envie as notas do Pedro."])
def test_a_text_that_opens_by_calling_the_person_may_speak_of_others(text):
    assert read(text) == a.THE_PERSON


@pytest.mark.parametrize("text, outcome", [
    ("Carla, a Valquiria faltou.", a.ANOTHER), ("Carla, a valkiria faltou.", a.ANOTHER),
    ("Carla, obrigado. Marlene, envie as notas.", a.ANOTHER),
    ("Carla e Pedro, envie as notas.", a.ANOTHER), ("Carla Mendes, o Pedro faltou.", a.IN_DOUBT),
    ("O Pedro faltou, Carla.", a.IN_DOUBT), ("O Pedro faltou. Obrigado, Carla", a.IN_DOUBT),
    ("Carla o Pedro faltou.", a.IN_DOUBT), ("Carla, o Pedro faltou: a@example.com", a.IN_DOUBT),
    ("Carla professora, o Pedro faltou.", a.IN_DOUBT), ("oi carla campos, envie as notas", a.IN_DOUBT),
    ("Carla joana, envie as notas.", a.IN_DOUBT), ("Carla e hoje o Pedro faltou.", a.IN_DOUBT),
    ("Bom trabalho ontem. Carla, o Pedro faltou.", a.IN_DOUBT)])
def test_but_not_when_it_does_not_open_so_or_has_the_first_name(text, outcome):
    assert read(text) == outcome


# ── what is not ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "Valquiria, por favor envie as notas.", "Olá, Valquiria Teske! Envie as notas.", "Oi Val, tudo bem?",
    "Val, envie as notas.", "Por favor, valquiria, envie as notas.", "Envie as notas, Valquiria.",
    "Marlene, envie as notas.", "Dias, envie as notas.", "M. Teske, envie as notas.", "Olá Joana!",
    "Prof. Joana, envie as notas.", "Avise que Valquiria deve enviar as notas.", "Notas da Valquiria.",
    "“Valquiria”, envie as notas.", "Bom dia!\nValquiria: envie as notas.", "Envie as notas.\n\nValquiria",
    "Leia, envie as notas.", "Lance, envie as notas.", "Ana Lu, envie as notas.",
    "Bom dia marlene, envie as notas.", "Professora marlene, envie as notas.",
    "Bom dia leninha tudo bem? Envie as notas.",          # nobody here has it, and it is greeted
    "E Bento, envie as notas.", "Professora e Bento, envie as notas.", "Você e a Joana, envie as notas.", "Oi Don!",
    "Envie as notas da valkiria.", "As notas da Valkiria venceram.", "Envie as notas ao val."])   # like the first
def test_somebody_else_is_called(text):
    assert read(text) == a.ANOTHER


@pytest.mark.parametrize("text", [
    "Avise a Carla que as notas vencem.",                 # the person spoken about
    "O aluno Pedro faltou.", "As notas estão no Girassol.",  # a capital no list knows
    "Envie as notas, marlene.", "Envie as notas, urgentissimo.",       # a name in lower case, or anything
    "As notas da professora leninha vencem hoje.", "Envie as notas da carlinha.",
    "por favor envie as frutas.", "Olá. envie as frutas.",  # its author writes names like that too
    "POR FAVOR, LANCE AS NOTAS.",
    "Envie as notas para marlene.",                       # a name of the directory, in lower case
    "Olá, Carla Mendes!", "Responda @runinho hoje.", "Envie as notas ao Рунo.", "Envie as notas do рунo hoje.",
    "Fale com a prof. Carla hoje.", "As notas do Marl3ne vencem.", "Avise o L1no hoje.", "Muito Girassol na sala.",
    "Bento professor, envie as notas.", "Avise a diretora leninha hoje.", "Envie as notas querida leninha.",
    "Segue o aviso prezada leninha.", "Envie as notas oi leninha.",
    "Envie as notas, teca e a su.", "Envie as notas, teca e a na.", "Fale com A. Marque hoje.",
    "Envie as notas (leninha).", "Nome: leninha", "Envie as notas (Na).", "Para: Na", "Envie as notas (marque).",
    "Professora e bento, envie as notas.",
    # a title that lost its name is one: "Don". And "you and Carla" are two
    "Dona, envie as notas.", "Don, Carla, please send the grades.", "Dona e Carla, envie as notas.", "Bom dia, dona!",
    "Carla, Don e equipe, envie as notas.",
    "Você e Carla, envie as notas.", "Professora e Carla, envie as notas.", "E Carla, o Pedro faltou.",
    "VOCÊ E CARLA DE TESKE, ENVIE AS NOTAS.", "Carla, você e a Carla Brim, envie as notas.",
    "Envie as notas (Caro)."])
def test_what_cannot_be_shown_either_way(text):
    assert read(text) == a.IN_DOUBT


def test_a_word_that_is_also_a_name_is_one_with_its_capital():
    months = dict(others=["Marco Dias", "Júlio Abril"])
    assert read("Envie as notas em 10 dias, até março ou julho.", **months) == a.NOBODY
    assert read("Envie as notas ao Marco.", **months) == a.IN_DOUBT
    assert read("Por favor, marco, envie as notas.", **months) == a.IN_DOUBT
    assert read("Envie as notas em 10 dias.", "Carla Teske", "Marlene Dias") == a.NOBODY
    assert read("Avise que marco faltou.", "Carla Teske", "Marco Dias", others=[]) == a.ANOTHER
    assert read("Envie as notas ao Dias.", "Carla Teske", "Marlene Dias") == a.ANOTHER


def test_where_a_sentence_ends():
    """A title and an initial have a dot, and "turma A." ends one: "avise" opens in lower case, and so may a name."""
    for text in ("As provas são da turma A. avise joana hoje.", "Envie as notas. avise joana hoje."):
        assert read(text, others=["Carla Teske"]) == a.IN_DOUBT, text
    for text in ("Envie as notas... avise joana hoje.", "Fale com o prof. sobre joana hoje."):
        assert read(text, others=["Carla Teske"]) == a.NOBODY, text              # the limit: in lower case, inside


def test_the_dot_of_a_title_and_of_an_initial():
    """"Ilma." shortens a title, and Ilma is somebody. "A." may be the letter of a class or of a name, and it is no
    article: after a text that has called Carla, "a Lima" would only be spoken about."""
    for text in ("Ilma. Sra. Carla, o Pedro faltou.", "Ilma. Diretora Carla, o Pedro faltou.",
                 "Bom dia, professora. Carla, o Pedro faltou.", "1. Carla, envie as notas.",
                 "3. Teske, envie as notas.", "Carla, o aluno A. Lima faltou.", "Carla e turma A. Marque a prova.",
                 "A resposta é a. Carla, envie as outras."):
        assert read(text) == a.THE_PERSON, text
    for text in ("Bom dia, Carla. Bom dia, Dona. Envie as notas.", "Bom dia, Carla. Bom dia, Ilma. Seu filho faltou.",
                 "carla, você e o. teske, envie as notas.", "Carla, faltou o aluno A. bento, envie as notas."):
        assert read(text) == a.IN_DOUBT, text
    for text in ("Carla, A. Lima, envie as notas.", "Carla e O. Teske, envie as notas.",
                 "Carla, traga a vitamina C. Prof. Bento, envie as notas.",
                 "Carla, o livro é da professora. Sra. Bento, envie as notas.",
                 "Carla, a nota do aluno foi b. Bento, envie as notas.",
                 "Carla, faltou o aluno A.\nBento, envie as notas.",
                 # …and nobody knows which dot ends a sentence
                 "Carla, a resposta certa é a B. Bento, envie as notas.", "Carla, a resposta é a C. Dona Runa, ajude.",
                 "Carla, o aluno A. Lima, da turma B, faltou."):
        assert read(text) == a.ANOTHER, text
    assert read("carla, a vaga é do a. carla, envie as notas.") == a.THE_PERSON
    assert read("A resposta é a. Envie as outras.") == a.NOBODY == read("A turma é a A. envie as outras.")


@pytest.mark.parametrize("letter", "AEOYJ")
def test_somebody_called_by_one_letter(letter):
    """"A", "E" and "O" are words too, and "Y" is one in Spanish."""
    for text in ("{}., envie as notas.", "{}. envie as notas.", "{}, envie as notas.", "Oi {}, envie as notas.",
                 "Envie as notas, {}.", "Obrigado, {}", "Professora {}., envie as notas.", "Para {}.: envie as notas.",
                 "Carla, a prova mudou. {}., envie as notas.", "Carla, a prova mudou, {}, envie as notas.",
                 "Carla e {}., enviem as notas.", "Carla e {}, enviem as notas.",
                 "Carla, a prova mudou. Runo {} Lima, envie as notas.", "Carla e Runo {} Lima, enviem as notas."):
        assert read(text.format(letter)) == a.ANOTHER, text
    for text in ("Fale com {}. hoje.", "Fale com {} hoje.", "Envie as notas de {}.", "Para: {}\nEnvie as notas.",
                 "Envie as notas ({}).", "Resposta: {}."):
        assert read(text.format(letter)) == a.IN_DOUBT, text
    # Where everything is in capitals, the dot says it.
    assert read(f"AVISO PARA {letter}.: ENVIE A NOTA.") == a.ANOTHER
    assert read(f"FALE COM {letter}. HOJE.") == a.IN_DOUBT


@pytest.mark.parametrize("letter", "EY")
def test_a_join_with_nothing_after_it_is_somebody(letter):
    assert read(f"AVISO PARA {letter}: ENVIE A NOTA.") == a.ANOTHER == read(f"Hoje {letter}. envie as notas.")


def test_one_letter_that_is_a_word():
    for text in ("Traga o livro, e, se quiser, a caneta.", "Resposta: a.", "Olá, A prova mudou.",
                 "ENVIE A NOTA E O AVISO.", "É A 3ª AULA.", "Envie A NOTA hoje.", "When can I send the grades?",
                 "Turma A, envie as notas.", "Bring the pen; I can.", "Obrigada e, se quiser, envie as notas."):
        assert read(text) == a.NOBODY, text
    for text in ("Carla, veja A TURMA E A NOTA.", "CARLA E A TURMA, ENVIEM AS NOTAS."):
        assert read(text) == a.THE_PERSON, text
    # Where everything is in capitals, "NA" may be "na" and may be somebody, and "A" is a word.
    assert read("AVISE A NA HOJE.") == a.IN_DOUBT == read("NOTAS NA SALA.") and read("ENVIE A NOTA.") == a.NOBODY
    assert read("CARLA E A RUNA, ENVIEM AS NOTAS.") == a.ANOTHER == read("Carla E A Runa, enviem as notas.")
    assert read("Carla E OS LUMES, enviem as notas.") == a.ANOTHER
    for text in ("Carla, a prova mudou. Obrigado a., envie as notas.", "Carla, a prova mudou. Professora o, ajude."):
        assert read(text) == a.ANOTHER, text
    assert read("Fale com I. hoje.") == a.IN_DOUBT == read("Envie as notas por favor I.")


def test_in_lower_case_every_word_has_to_be_a_known_one():
    assert read("por favor envie as notas") == a.NOBODY == read("Olá. envie as notas.")
    assert read("por favor envie as notas em 10 dias") == a.IN_DOUBT        # "dias" is a surname too
    assert read("carla, por favor envie as notas") == a.THE_PERSON
    # …and so it is when nobody said the name the text was written with
    for refused in ("Coordenadora", "Secretaria", "Bloco 12", "V. Teske"):
        assert read("Por favor envie as notas joana", "Carla Teske", refused, others=[]) == a.IN_DOUBT
        assert read("Por favor envie as notas hoje", "Carla Teske", refused, others=[]) == a.NOBODY


@pytest.mark.parametrize("text", [
    "Oi amiga {}, a prova mudou.", "Bom dia meu amigo {}, a prova mudou.", "Olá minha amiga {}!", "Hola amiga {}!",
    "Oi tudo bem amiga {}?", "Hi my friend {}, send the grades.", "A prova mudou. Obrigado meu amigo {}!"])
def test_a_set_phrase_after_a_greeting_calls_in_lower_case_too(text):
    for refused in ("Valquiria Teske", "Coordenadora"):
        assert read(text.format("joaquina"), "Carla Teske", refused) == a.IN_DOUBT
        assert read(text.format("carla"), "Carla Teske", refused) == a.THE_PERSON
        assert read(text.format("joaquina"), "Joaquina Dias", refused, others=["Joaquina Dias"]) == a.THE_PERSON
    for nobody in ("Oi amiga, a prova mudou.", "Bom dia meu amigo, tudo certo?", "Oi tudo certo, a prova mudou.",
                   "Bom dia até mais tarde!", "Obrigado, até amanhã cedo."):
        assert read(nobody) == a.NOBODY == read(nobody, "Carla Teske", "Coordenadora"), nobody


def test_what_one_says_right_before_calling_somebody():
    """After a text that has called Carla, "Bento" alone would only be spoken about."""
    for said in ("Por favor", "Por gentileza", "Please", "E aí", "Tudo bem", "Como vai", "Com licença", "Até logo",
                 "Um abraço", "Feliz aniversário", "Meu caro", "Minha querida", "Meu amigo", "Ok", "Então", "Mas",
                 "Por favor professor", "Oi, por favor", "Boa semana", "Boa prova", "Bom feriado", "Boas férias",
                 "Feliz natal", "Feliz ano novo", "Seja bem-vindo", "Um grande abraço", "Até segunda", "Você também",
                 "Muchas gracias", "Many thanks", "Thank you so much", "Happy birthday", "Hasta mañana",
                 "Bom fim de semana", "Bom início de semana", "Prof.ª", "Sr.ª", "Dr.a", "Prof.a",
                 "Sr.a"):
        assert read(f"Carla, a prova mudou. {said} Bento, envie as notas.") == a.ANOTHER, said
        assert read(f"Carla, a prova mudou. {said} Carla, envie as notas.") == a.THE_PERSON, said
    for text in ("Carla, por favor Bento e Runo, envie as notas.", "Carla, por favor professora joana, envie as notas.",
                 "Carla, a prova mudou. Boa semana E., envie as notas.", "Carla, a prova mudou. Cara E., ajude.",
                 "Carla, a prova mudou. Don E., envie as notas.", "Carla, tudo bem hoje Bento?",
                 "Carla, thank everyone Bento, please.", "Carla, a prova mudou. Boa volta Bento, envie as notas.",
                 "Carla, a prova mudou. Tudo bem Na lima?"):
        assert read(text) == a.ANOTHER, text
    for text in ("Carla, a prova mudou. Um abraço forte.", "Carla, a prova mudou. Um abraço grande.",
                 "Carla, a prova mudou. Um bom domingo!", "Carla, a prova mudou. Tudo bem domingo?"):
        assert read(text) == a.THE_PERSON, text
    for said in ("Um grande abraço já", "Muchas gracias sô", "Um abraço ta", "Um bom dia só"):
        assert read(f"Carla, a prova mudou. {said}, envie as notas.") in (a.IN_DOUBT, a.ANOTHER), said
    assert read("Depois de semanas sem aula, a turma voltou.") == a.NOBODY
    assert read("Carla, por favor Carla e Runo Teske, envie as notas.") == a.ANOTHER
    assert read("E aí Carla, envie as notas.") == a.THE_PERSON
    # In lower case only a greeting tells it from any other word: "não buzine, ...".
    for said in ("E aí", "Tudo bem", "Um abraço", "Meu caro", "Um bom dia", "Muchas gracias"):
        assert read(f"Carla, a prova mudou. {said} bento, envie as notas.") == a.IN_DOUBT, said
        assert read(f"Carla, a prova mudou. {said} marque, envie as notas.") == a.IN_DOUBT, said
        assert read(f"{said} Cara, envie as notas.") == a.IN_DOUBT, said
    for whom in ("seu bento", "professores bento e ana", "o'neil"):
        assert read(f"Carla, a prova mudou. Um abraço {whom}.") == a.IN_DOUBT, whom
        assert read(f"Carla, a prova mudou. Tudo bem {whom}?") == a.IN_DOUBT, whom
    assert read("Não buzine, por favor. Traga a caneta, um bom quitute.") == a.NOBODY
    assert read("Carla, a prova mudou. Boa bento lima, envie as notas.") == a.ANOTHER             # …and no "boa prova"
    # "Caro" is like "Carolina", and after "meu" it is a greeting all the same.
    for dear, refused in (("Meu caro", "Carolina"), ("Minha cara", "Caralina"), ("Meus caros", "Carosina"),
                          ("Minhas caras", "Carasina")):
        assert read(f"Carla, a prova mudou. {dear} Bento e Ana, enviem as notas.", "Carla Teske", refused
                    ) == a.ANOTHER, dear
    assert read("Carla, meu filho Bento, da turma B, faltou.") == a.THE_PERSON
    assert read("Uma e Carla, envie as notas.") == a.ANOTHER                                  # a name, and no "one"
    assert read("Uma Teske, o Pedro faltou.", "Uma Teske") == a.THE_PERSON
    assert read("Carla, a prova mudou. Tudo bem Dias? Envie as notas.") == a.IN_DOUBT
    for text in ("Bem-vinda, Carla! O Pedro faltou.", "Bem-vinda Carla, o Pedro faltou."):
        assert read(text) == a.THE_PERSON, text
    assert read("Por favor você e Carla, envie as notas.") == a.IN_DOUBT
    assert read("Carla, por favor Rosa, envie as notas.") == a.ANOTHER
    assert read("Carla, por favor Nova, envie as notas.") == a.IN_DOUBT                          # it may be a word
    for text in ("Carla, a reunião mudou, com Bento, para sexta.", "Carla, faltaram hoje: por favor Bento, Ana.",
                 "Carla, faltaram hoje, mas Bento, Joana e Caio.", "Carla, por favor bento, envie as notas."):
        assert read(text) == a.THE_PERSON, text
    for text in ("Não marque.", "Sim, senhor.", "Até março, envie as notas.", "Por favor não."):
        assert read(text) == a.NOBODY, text


def test_a_dot_with_no_space_ends_a_sentence_too():
    for text in ("Carla, segue a nota.Bento, envie as outras.", "Carla, segue a nota. Bento.Envie as outras.",
                 "Carla, faltaram 3.Bento, envie as notas.", "Carla, traga a vitamina C.Bento, envie as notas.",
                 "Carla, segue a nota.e Bento, envie as outras.",
                 "Carla, traga a vitamina C.D'Ávila, envie as notas.",
                 "Carla, a resposta é a B.E Bento, envie as notas.", "Carla, começa às 11h.E Bento, envie as notas.",
                 "Carla, faltaram 3.e Bento, envie as notas.", "Carla, faltaram 3.D'Ávila, envie as notas.",
                 "Carla, preciso falar, Bento.com você, sobre a prova."):
        assert read(text) == a.ANOTHER, text
    for text in ("Envie a nota.bento, avise a turma.", "Carla, faltaram 3.bento, envie as notas.",
                 "Envie a nota.edu. Avise a turma.", "Avise Bento.com urgência.",
                 "Carla, faltaram 3.d'ávila, envie as notas.", "Segue a nota.a prova do girassol mudou."):
        assert read(text) == a.IN_DOUBT, text
    for text in ("Envie a nota.Obrigado.", "Segue a nota.Marque a reunião.", "Às 10 a.m. começa.",
                 "O boleto é de R$ 1.200,00.", "Veja o item 3.b da ficha.", "Acesse escola.edu.br hoje.",
                 "Acesse meet.google.com/abc-def hoje.", "Acesse docs.meu-quitute.com.br hoje.", "Veja o item 3.g.",
                 "O 1.º ano traz um quitute.",
                 "Segue o arquivo notas.pdf da turma.", "Segue a planilha.xlsx da turma."):
        assert read(text) == a.NOBODY, text
    assert read("Prof.Carla, envie as notas.") == a.THE_PERSON
    assert read("Prof.Ana, envie as notas.", "Ana Lume") == a.THE_PERSON                      # no "Prof.a"
    for end in ("com com.br edu.br gov.br net org gov br ly/aviso gle/aviso me/aviso be/aviso pdf doc docx xls xlsx "
                "ppt pptx odt csv txt zip jpg jpeg png mp3 mp4 html").split():
        assert read(f"Veja o quitute.{end}") == a.NOBODY, end                               # "quitute": in no list
    for name in ("neto", "be", "me", "edu"):
        assert read(f"Carla, envie as notas.{name}, ajude.") == a.IN_DOUBT, name


def test_a_mark_around_a_word_and_after_a_link():
    """In "traga *uma* caneta" nobody is called: the marks set no word apart. And a link ends before its mark."""
    for mark in "\"'«»“”‘’`*_~":
        assert read(f"Traga {mark}uma{mark} caneta.") == a.NOBODY, mark
        assert read(f"{mark}Envie as notas hoje{mark}") == a.NOBODY, mark
    for mark in "\"'”’»)]*_~":
        assert read(f"Aviso dado.{mark} Marque a reunião.") == a.NOBODY, mark
    for mark in ("!", "?", "! 😊 ", "!😊 ", "?! "):
        assert read(f"Aviso dado{mark}Marque a reunião.") == a.NOBODY, mark
        assert read(f"Aviso dado{mark}Bento, envie as notas.") == a.ANOTHER, mark
    for mark in ",;()<>\"'“”«» ":
        assert read(f"Veja https://x.test/notas{mark}Bento, envie as notas.") not in a.PROVED, mark
    for mark in ".!?:":
        assert read(f"Veja www.x.test/notas{mark} Marque a reunião.") == a.NOBODY, mark


def test_who_is_called_beside_a_name_and_by_none():
    """ "Pais e Ana", "Ana e filhos": they are nobody, and the name beside them is called."""
    for text in ("Olá Carla, pais e Bento!", "Olá Carla, prezados pais e Bento!", "Olá Carla, senhores pais e Bento!",
                 "Olá Carla, todos os alunos e Bento!", "Olá Carla, os meus alunos e Bento!", "Pais e Bento, enviem.",
                 "Olá Carla, a dona e Bento!", "Olá Carla, turma e professor Bento!", "Olá Carla, caras e Bento!",
                 "Olá Carla, parents and Bento!", "Carla, envie as notas. Moradores e Bento, enviem também.",
                 "Carla, envie as notas. Bento e alunos, enviem também.",
                 "Carla, envie as notas. Bento and son, please.",
                 "Carla, envie as notas. Bento e filhos, enviem também.",
                 "Carla, envie as notas. Bento e otto, enviem também.",
                 "Carla, a prova mudou. Meus caros Bento e Ana, envie as notas.",
                 "Carla, a prova mudou. Minhas amigas Ana e Bia, enviem as notas."):
        assert read(text) == a.ANOTHER, text
    for whose in ("seu seus sua suas teu teus tua tuas meu meus minha minhas nosso nossos nossa nossas sus his her "
                  "your our their my").split():
        assert read(f"Carla, envie as notas. Bento e {whose} alunos, enviem também.") == a.ANOTHER, whose
        assert read(f"Olá Carla, {whose} alunos e Bento!") == a.ANOTHER, whose
    for text in ("Olá Carla, netinhos e Bento!", "Olá, Carla, vizinho Bento!", "Olá, Carla, amigos Bento e Ana!",
                 "Olá, Carla, menina Ana!", "Pais e Carla, enviem as notas.",
                 "Carla e a turma faltaram hoje. Fale com o Pedro."):                         # no call to Carla
        assert read(text) == a.IN_DOUBT, text
    assert read("Carla e segundo, o Pedro faltou.") == a.ANOTHER
    for text in ("Carla e seus alunos, enviem as notas.", "Olá Carla, tudo bem? Leitura e escrita ficam para amanhã.",
                 "Carla e gerência, o Pedro faltou.",
                 "Carla, avise os pais e Bento.", "Amiga Carla, envie as notas."):
        assert read(text) == a.THE_PERSON, text
    for text in ("Senhores pais e responsáveis, enviem as notas.", "Olá, amigos e amigas! Enviem as notas.",
                 "A turma é a B.", "Prezado vizinho, a festa mudou."):
        assert read(text) == a.NOBODY, text


def test_what_turns_a_sentence_into_a_question_calls_nobody():
    for text in ("Envie as notas hoje, tá?", "Envie as notas hoje, ta?", "A prova mudou, né?", "A prova mudou, ne?",
                 "Muito obrigada, viu?", "Não esqueça, hein!", "Não esqueça, hem?", "Envie as notas, tá bom?"):
        assert read(text) == a.NOBODY, text
    for text in ("Envie as notas, Né?", "Né, envie as notas?", "Envie as notas, né.", "Envie as notas, tá, por favor.",
                 "Oi né? Envie as notas."):
        assert read(text) not in a.PROVED, text


def test_a_mark_that_announces_a_thing_explains_its_capital():
    for mark in (":", ";", "(", "[", "{", "/", "=", "<", ">", "|", "•", "–", "—", "-", ".", "!", "?", "\n"):
        assert read(f"Aviso {mark} Marque a reunião.") == a.NOBODY, mark
    for mark in ("", ",", "'", "*", "..."):
        assert read(f"Aviso {mark} Marque a reunião.") == a.IN_DOUBT, mark


def test_whatever_breaks_a_line_ends_a_sentence():
    for mark in ("\r\n", "\x0b", "\x0c", "\x85", "\u2028", "\u2029"):
        assert read(f"Carla, segue a nota{mark}Bento, envie as outras.") == a.ANOTHER, repr(mark)
        assert read(f"Segue a nota{mark}Marque a reunião.") == a.NOBODY, repr(mark)
    assert read("Carla, segue a nota\tBento, envie as outras.") == a.ANOTHER


def test_a_letter_with_an_apostrophe_is_of_a_name():
    for text in ("O'Neil, envie as notas.", "Carla, a prova mudou. O'Neil, envie as notas.",
                 "Carla, a prova mudou. Da'Vonte, envie as notas.",
                 "Carla, a prova mudou. O’Neil, envie as notas.", "D'Ávila, envie as notas."):
        assert read(text) == a.ANOTHER, text
    assert read("The class is at 5 o'clock.") == a.NOBODY == read("Traga um copo d'água.")
    assert read("O'Neil, envie as notas.", "Ina O'Neil") == a.THE_PERSON
    # …and its end is no "'t", "'s" or "'d", which are of a word: "can't", "it's", "I'd".
    for person in ("Carla O'Toole", "Carla O'Sullivan", "Carla O'Dalva"):
        assert read(f"{person.lower()}, envie as notas.", person) == a.THE_PERSON
    for text in ("We can't open the room.", "It's in room 2.", "I'm sure the test is on Monday.", "You're in room 2.",
                 "I'd like the grades today.", "I've read the report.", "We'll open the room.",
                 "Back in the 90's we had two rooms."):
        assert read(text) == a.NOBODY, text
    assert read("'m', envie as notas.") == a.IN_DOUBT


def test_a_letter_after_its_word_is_the_name_of_a_thing():
    for text in ("A prova da turma B é amanhã.", "As turmas A e B têm prova.", "Reunião na sala C ou D.",
                 "Turma B, envie as notas.", "As notas do 7º B vencem hoje.", "A prova do 7 B é amanhã.",
                 "As turmas A, B e C têm prova.", "Recado para a turma A. Marque a prova.", "7º B, envie as notas.",
                 "Marque a prova das turmas A, B, C.", "Marque a prova das turmas A, B\nEnvie as notas.",
                 "Traga a vitamina C amanhã.", "as turmas a, b e c têm prova.", "AS TURMAS A, B E C TÊM PROVA.",
                 "As turmas A, B e as demais têm prova.", "As turmas A, B ou C têm prova.", "Los grupos A, B y C.",
                 "Rooms A, B and C are closed.", "Is it room A, B or C?", "São as turmas A, B?", "Turmas A, B!",
                 "Groups A and B, send the grades."):
        assert read(text) == a.NOBODY, text
    assert read("Veja a turma A, B estude mais.") == a.IN_DOUBT
    for text in ("Veja a turma A, e Bento, envie as notas.", "Veja a turma A, Bento, envie as notas.",
                 "Veja a turma A! B, envie as notas.", "Veja o dia 7, B, envie as notas.",
                 "Carla, veja a turma A, B. Teske, envie as notas.",
                 "Carla, veja a turma A, D'Ávila, e envie as notas.",
                 "Carla, veja a turma A, D Bento, e envie as notas.",
                 "Carla, veja a turma A, e E Bento, envie as notas.",
                 "Carla, veja as turmas A, B e Bento, envie as notas.",
                 "Carla, veja as turmas A, B e Ícaro, envie as notas.",
                 "Carla, veja as turmas A, B e Úrsula, envie as notas.",
                 "CARLA, VEJA A TURMA A, E BENTO, ENVIE AS NOTAS."):
        assert read(text) == a.ANOTHER, text
    assert read(", B e C têm prova.") == a.IN_DOUBT
    assert read("7º C, envie as notas.", "Turma 7 B", "Turma 8 B") == a.IN_DOUBT
    for text in ("A prova da B é amanhã.", "B avisou a turma.", "A prova da turma Su é amanhã."):
        assert read(text) == a.IN_DOUBT, text
    assert read("Bloco D, envie as notas.", "Bloco D", "Bloco C") == a.THE_PERSON
    assert read("Bloco F, envie as notas.", "Bloco D", "Bloco C") == a.IN_DOUBT
    assert read("Bloco C, envie as notas.", "Bloco D", "Bloco C") == a.ANOTHER
    assert read("Avise o Bloco F hoje.", "Bloco D", "Bloco C") == a.IN_DOUBT
    assert read("Reunião no Bloco F hoje.", "Bloco D", "Bloco C") == a.IN_DOUBT


def test_a_label_made_of_ordinary_words():
    labels = dict(others=["Secretaria", "Unidade A", "O grupo da tarde", "As monitoras", "Ala Norte"])
    assert read("Secretaria, envie as notas.", **labels) == a.IN_DOUBT
    assert read("O aviso é da unidade. A prova é amanhã. As notas também.", **labels) == a.NOBODY
    assert read("Reunião na Ala hoje.", **labels) == a.IN_DOUBT


@pytest.mark.parametrize("text, outcome", [
    ("Por favor avise a joana.", a.NOBODY), ("Envie as notas joana.", a.NOBODY),    # no mark, no title, no greeting
    ("Fale com a su hoje.", a.NOBODY), ("Fale com a jo hoje.", a.NOBODY),
    ("Quando puder, joana envie as notas.", a.NOBODY), ("Envie as notas (lance).", a.NOBODY),
    ("Envie as notas j o a n a.", a.NOBODY), ("Envie as notas da L1n0.", a.NOBODY),
    ("Envie as notas da jo*ana.", a.NOBODY), ("Veja https://x.test/Joana hoje.", a.NOBODY),
    ("Marque por favor envie as notas.", a.NOBODY), ("Caro, envie as notas.", a.NOBODY),
    ("Friday, envie as notas.", a.NOBODY), ("Oi 7, envie as notas.", a.NOBODY),
    ("Professora Sala, envie as notas.", a.NOBODY), ("Olá, professora Sala!", a.NOBODY),
    ("Envie as notas, né?", a.NOBODY),
    ("Fale com a. hoje.", a.NOBODY), ("FALE COM A HOJE.", a.NOBODY), ("A por favor envie as notas.", a.NOBODY),
    ("Fale com I hoje.", a.NOBODY), ("Envie as notas J.", a.NOBODY), ("A prova é dia 12 J.", a.NOBODY),
    ("Professora, envie as notas.", a.NOBODY), ("Bloco 3, envie as notas.", a.NOBODY),
    ("Carla, envie as notas. Bento envie também.", a.THE_PERSON),
    ("Carla, envie as notas. Hoje Bento, envie também.", a.THE_PERSON),
    ("Carla, bento marque, envie as notas.", a.THE_PERSON), ("Oi Carla e marque! Envie as notas.", a.THE_PERSON),
    ("Carla, envie as notas (Bento, envie também).", a.THE_PERSON),
    ("Carla, envie as notas hoje, Ana, Bento.", a.THE_PERSON),
    ("Carla, da secretaria, pediu as notas.", a.THE_PERSON), ("Obrigado, Carla", a.THE_PERSON),
    ("Rui envie as notas.", a.NOBODY), ("Envie as notas, Rui. Obrigado, Rui Brim", a.NOBODY)])
def test_the_limits_it_declares(text, outcome):
    assert read(text, others=["Carla Teske"], signed_by=("Rui Brim",)) == outcome
    assert read("Olá, mãe! Envie as notas.", "Mãe da Joana Brim", "Mãe da Rafaela") == a.THE_PERSON
    assert read("Professora, envie as notas.", "Runo Teske") == a.NOBODY


# ── every name, in every place one may stand ──────────────────────────────────────────────────

PLACES = [
    "{}, por favor envie as notas.", "{}: envie as notas.", "{} envie as notas.", "{}\nEnvie as notas.",
    "Olá {}, envie as notas.", "Olá, {}! Envie as notas.", "Bom dia, prof. {}!", "Prezada {},\n\nSegue o aviso.",
    "Por favor, {}, envie as notas.", "Por favor {}, envie as notas.", "Envie as notas, {}.", "Envie as notas {}",
    "Envie as notas.\n\n{}", "Aviso para {}: envie as notas.", "À professora {}, envie as notas.",
    "As notas de {} estão atrasadas.", "Envie as notas ({}).", "Envie as notas - {}", "*{}*, envie as notas.",
    "“{}”, envie as notas.", "Oi {} 😊 envie as notas.", "Obrigada, {}", "- {}\n- notas", "Reunião com {} às 14h."]


@pytest.mark.parametrize("person", ["Carla Teske", "Bloco Azul 27", "Mãe da Joana Brim"])
@pytest.mark.parametrize("name", [
    "Valquiria", "Valquiria Souza", "VALQUIRIA", "Val", "Vaquiria", "Marlene", "Marlene Dias", "Dias", "Joaquina",
    "Rosa", "Leia", "Vera", "Lance", "Mira", "Júlio", "Domingos", "Abril", "Marco", "Ana-Lu", "D'Ávila", "J. Reis",
    "Bloco 12", "Mãe da Valquiria", "José da Silva", "Zé", "Conceiição", "Isavel", "D'Assumpção"])
def test_no_place_hides_a_name(person, name):
    refused = "Valquiria Souza"
    proved = [place for place in PLACES if a.addressee(
        place.format(name), who(person, refused, "Bloco 12")) in a.PROVED]
    assert not proved


@pytest.mark.parametrize("name", ["valquiria", "marlene", "val", "valkiria", "dias, marlene"])
def test_nor_in_lower_case_when_somebody_here_has_it(name):
    assert not [place for place in PLACES if read(place.format(name)) in a.PROVED]


@pytest.mark.parametrize("text", [
    "{}, envie as notas.", "{} por favor envie as notas.", "Olá, {}! Envie as notas.", "Oi {} envie as notas.",
    "Envie as notas, {}.", "As notas da {} vencem hoje.", "Recado para {}: envie as notas.", "Obrigado, {}"])
def test_what_a_word_ends_with_does_not_make_it_a_thing(text):
    """ "Conceiição" ends as "informação" does, and "Isavel" as "nível"."""
    for name in ("Conceiição Conseição Asunção Assumpção Annunciação Encarnasção Ressurreição Redenção Climente "
                 "Clemmente Valdemente Nasscimento Livrammento Sacramentto Sarmentos Felissidade Natividades Trindades "
                 "Piiedade Izavel Marivel Anavel Clarivel Lourivel Florências Prudências Américas Mônicas Batistas "
                 "Evangelistas").split():
        for refused in ("Valquiria Teske", "Coordenadora"):
            assert read(text.format(name), "Carla Teske", refused) not in a.PROVED, name
    lower = text[:1].lower() + text[1:]
    assert read(lower.format("conceiição"), "Carla Teske") not in a.PROVED


@pytest.mark.parametrize("refused", ["Valquiria Teske", "Coordenadora"])
@pytest.mark.parametrize("name", [
    "Marque", "Trae", "Nesta", "Uma", "Sera", "Dez", "Any", "Well", "Perfecto", "Bienvenido", "Campos", "Segundo",
    "Nova", "Porta", "Cole", "Preta", "Judge", "Lavar", "Conceição", "Clemente", "Nascimento", "Marcão", "Maicos"])
def test_a_common_word_that_somebody_is_called_by_is_a_name_where_one_stands(name, refused):
    calls = ["{}, envie as notas.", "Oi {}, tudo bem?", "Olá, {}! Envie as notas.", "Por favor, {}, envie as notas.",
             "Envie as notas, {}.", "As notas da {} vencem hoje.", "Envie as notas.\n\n{}", "Obrigado, {}.",
             "Professora {}, envie as notas."]
    assert not [text for text in calls if read(text.format(name), "Carla Teske", refused) in a.PROVED]


@pytest.mark.parametrize("text", [
    "Marque a reunião para sexta.", "Uma aula mudou de sala.", "Nesta semana não teremos aula.", "Dez alunos faltaram.",
    "Segundo a secretaria, a aula mudou.", "Envie as notas da nova turma.", "A porta da sala está aberta.",
    "Leva a mesa para a sala 2.", "Será na segunda.", "Lavar as mãos antes da aula.",
    "Informações: envie as notas.", "Contratação hoje.", "Rapidamente, envie as notas.", "Os Eletrônicos chegaram."])
def test_and_the_word_where_a_sentence_has_it(text):
    assert read(text) == a.NOBODY == read(text, "Carla Teske", "Coordenadora")


def test_the_last_word_of_a_name_may_be_a_common_one():
    for text in ("Bento Marque, envie as notas.", "Segundo Souza, envie as notas.", "Marque e Joana, envie as notas.",
                 "Casa da Rosa, envie as notas."):
        assert read(text) == a.ANOTHER, text


def test_a_greeting_and_a_thing_with_a_capital():
    """No list knows every nickname: right after a greeting a thing is one, and what anybody is called by is not."""
    for text in ("Oi, Porta! Envie as notas.", "Oi Porta, envie as notas.", "Oi Reunião, envie as notas.",
                 "Olá Friday! Envie as notas."):
        assert read(text) == a.ANOTHER, text
    for text in ("Boa Prova!", "Olá, Usuário!", "Bom dia, Pessoal!", "Obrigado, Senhora.", "Oi Amiga, envie as notas.",
                 "Oi amiga, envie as notas.", "oi reunião hoje", "Olá Pessoal! Envie as notas.", "Oi Diretora!",
                 "Olá Professora Substituta! Envie as notas."):
        assert read(text) == a.NOBODY, text


def test_a_greeting_inside_a_sentence():
    said = dict(others=["Carla Teske"])
    for text in ("Muito bom dia Bento, envie as notas.", "Muito bom dia joana, envie as notas.",
                 "Envie as notas, muito obrigado joana"):
        assert read(text, **said) == a.ANOTHER, text
    for text in ("Tudo bem joana? Envie as notas.", "Tudo bom joana? Envie as notas.", "E aí joana, envie as notas.",
                 "Envie as notas com um abraço joana.", "Desejo a você um bom dia joana."):
        assert read(text, **said) == a.IN_DOUBT, text
    for text in ("Muito bom dia! Envie as notas.", "Muito bom dia a todos.", "Muito obrigado pela ajuda.", "Tudo bem?",
                 "Muito antes da aula, envie as notas."):
        assert read(text, **said) == a.NOBODY, text


def test_good_day_to_somebody_called_day():
    dias = ("Marlene Dias", "Valquiria Souza")
    for text in ("Buenos días, Bethany.", "Buenos días Bethany, envíe las notas."):
        assert read(text, *dias) == a.ANOTHER, text
    for text in ("Hola Dias!", "hola dias!", "Hola, Dias! Envíe las notas.", "Bom dia, Dias.",
                 "Hola Dias, el alumno Pedro faltó."):
        assert read(text, *dias) == a.THE_PERSON, text


def test_whom_it_is_for_before_a_colon():
    said = dict(others=["Carla Teske"])
    for text in ("Recado para joana: envie as notas.", "Notice for joana: send the grades.",
                 "Recado para dé: envie as notas.", "Recado para a joana: envie as notas.",
                 "Aviso à joana: envie as notas.", "Para o bento, envie as notas.",
                 "Recado para a Carla: envie as notas."):
        assert read(text, **said) == a.IN_DOUBT, text
    for text in ("Recado para Joana: envie as notas.", "For Joana: send the grades.",
                 "Recado para Dé: envie as notas.", "Recado para José da Silva: envie as notas.",
                 "Recado para o Bento: envie as notas.", "Aviso ao professor bento: envie as notas."):
        assert read(text, **said) == a.ANOTHER, text
    for text in ("Só para lembrar: envie as notas.", "Recado para a turma: envie as notas.",
                 "Aviso aos alunos: envie as notas.", "Para a prova, traga a caneta.", "Volto às 14h: envie as notas.",
                 "Lembrete para hoje: envie as notas.", "Envie as notas para joana, por favor."):
        assert read(text, **said) == a.NOBODY, text
    assert read("Recado para Carla: envie as notas.", **said) == a.THE_PERSON
    # Of the same family, and in more than one run.
    for text in ("Carla, a prova mudou. Aviso para J. Teske: envie as notas.",
                 "Carla, a prova mudou. Aviso para J. R. Teske: envie as notas.",
                 "Carla, a prova mudou. Aviso para J.: envie as notas.",
                 "Carla, a resposta é B. Aviso para Bento: envie as notas."):
        assert read(text, **said) == a.ANOTHER, text
    for text in ("Carla, envie as notas para Dé. Lembrete: a prova mudou.", "Aviso para C. Teske: envie as notas.",
                 "Carla, leve a ficha para Joana 7º B. Lembrete: a prova mudou."):
        assert read(text, "C. Teske Carla", **said) == a.THE_PERSON, text
    assert read("Aviso para C. Bento: envie as notas.", "C. Teske Carla", **said) == a.ANOTHER


def test_after_a_title_the_last_word_is_a_name():
    for text in ("Fale com a professora nova.", "Fale com o professor lance.", "Fale com a professora leninha hoje."):
        assert read(text) == a.IN_DOUBT, text
    for text in ("Fale com a professora hoje.", "Fale com a professora nova hoje."):
        assert read(text) == a.NOBODY, text


# ── what is no word ───────────────────────────────────────────────────────────────────────────

def test_a_link_a_sum_of_money_and_a_short_form():
    for text in ("O boleto é de R$ 50,00.", "It costs US$ 20.", "Custa U$ 50.", "It's today. We'll send the grades.",
                 "Veja https://x.test/a1/Girassol e envie.", "Acesse www.x.test/A1b2C3 hoje.",
                 "Veja https://x.test/teske hoje."):
        assert read(text) == a.NOBODY == read(text, "Carla Teske", "Coordenadora"), text
    for text in ("Acesse https://x.test/valquiria.", "Veja https://x.test/a. Bento, envie as notas.",
                 "Veja https://x.test/a, Bento.", "(https://x.test/a) Bento, envie as notas.",
                 "D'Ávila, envie as notas.", "Bento.com carinho, envie."):
        assert read(text) == a.ANOTHER, text
    for text in ("Veja https://x.test/a. bento envie as notas.", "https://joana@example.com/a"):
        assert read(text) == a.IN_DOUBT, text


def test_a_letter_that_is_a_symbol():
    for text in ("ᴠᴀʟ envie as notas", "🅑ento, envie as notas.", "Envie as notas 🅑."):
        assert read(text) == a.IN_DOUBT, text
    assert read("Ⓥⓐⓛquiria, envie as notas.") == a.ANOTHER


# ── the lists ─────────────────────────────────────────────────────────────────────────────────

COMMON_NAMES = """
    adriana adriano aline alice amanda amelia ana anderson andre andrea angela antonio arthur augusto barbara
    beatriz benedita benicio bento bernardo bianca breno bruna bruno caio camila carla carlos carolina cecilia
    celia celso cesar clara clarice claudia claudio cristiane cristina daniel daniela danilo david debora denise
    diana diego dora edson eduardo elaine elena eliana elisa eliseu eloisa emanuel erica ester eva evandro fabiana
    fabio fatima felipe fernanda fernando flavia flavio francisca francisco gabriel gabriela geraldo gilberto
    gisele glaucia gloria graca guilherme gustavo heitor helena henrique hugo igor ines iris irene isabel isabela
    isadora ivo jaime janaina jaqueline joana joao joaquim jorge jose josefa julia juliana juliano karina larissa
    laura leandro leia leonardo leticia lia ligia lilian lorena lourdes lucas lucia luciana luis luisa luiza luz
    marcela marcelo marcia marcio marcos margarida maria mariana marina mario marisa marta mateus mauricio miguel
    milena mirela monica murilo nadia natalia nelson neide nilson noemi olga olivia osvaldo otavio paloma patricia
    paula paulo pedro priscila rafael rafaela raimundo raquel regina renata renato ricardo rita roberta roberto
    rodrigo rogerio ronaldo rosa rosana rosangela rubens rute samuel sandra sara sergio silvana silvia simone
    solange sonia suely tais tania tatiana teresa tereza thiago tiago valeria vanessa vera veronica vicente victor
    vitor vitoria viviane wagner wellington wilson yara zelia
    alejandro angel belen carmen concepcion consuelo dolores esperanza guadalupe jesus juan lola luna mercedes
    milagros paz pilar rocio rosario soledad sol yolanda
    amber amy ann art autumn bill bob brooke charity chase claire crystal daisy dawn dean drew earl faith forrest
    frank grace grant heather hope hunter iris ivy jack jade jasmine jean john joy june king lance lily mark mason
    max mercy miles nick olive page paige pearl penny pierce ray reed rich rob robin rose ruby rusty sandy
    sterling summer tim trinity victor violet wade ward warren willow winter wood""".split()


def test_no_word_of_the_list_is_a_common_name():
    assert not [name for name in COMMON_NAMES if words.is_nobodys(name)]
    assert not [name for name in (
        "Alli Américo Anunciação Anunciada Ascensão Assunção Bondade Calista Caridade Clemente Conceição Consolação "
        "Dado Encarnação Esquivel Eurico Evangelista Expectação Felicidade Florência Guia Iluminada Iluminado "
        "Inocência Isavel Liberdade Livramento Lluvia Marcão Marivel Nascimento Natividade Piedade Primitivo "
        "Providência Prudência Purificação Redenção Ressurreição Sacramento Salvação Sarmento Soledade Tonico Trindade "
        "Verônica Visitação Cano Canto Jardim Paes Passos Pedra Peixe Praia Temer Velho").split()
        if words.is_nobodys(a.plain(name))]


def test_the_lists_are_folded_and_apart():
    lists = (words.ORDINARY, words.OF_A_SENTENCE, words.NAMES_TOO, words.SURNAMES)
    assert all(word == a.plain(word) and word.replace("'", "").isalpha() for one in lists for word in one)
    assert not words.ORDINARY & words.OF_A_SENTENCE and not words.NAMES_TOO & (words.ORDINARY | words.OF_A_SENTENCE)
    assert words.SURNAMES <= words.OF_A_SENTENCE and words.GREETS <= words.GREETS_ON
    for one in (words.GREETS_ON, words.ROLES, words.CALLS, words.LETTERED, words.PARTICLES, a.TITLES):
        assert one <= words.ORDINARY | words.OF_A_SENTENCE | words.NAMES_TOO


def test_a_word_of_every_kind():
    """One of each list, and of each way its forms are made."""
    for word in ("cartoes gerais jardins setores avisos administrativa cuentas bathroom floors couldn't abriam "
                 "aprendemos chegando buscavam disse cheers").split():
        assert words.is_nobodys(word), word
    made = ("cancelamento marcacoes confirmavel aplicacao colocamentos indicavel divulgacoes pagamento apagaveis "
            "recebimento vendiveis contribuicao cumprimentos disponivel")
    for word in (made + " reunioes documentos atividade viagens niveis agencia artistas academicas esportivo").split():
        assert words.is_nobodys(word), word
    for word in "novamente lentamente respeitosamente impreterivelmente".split():
        assert words.is_nobodys(word), word
    assert "respeitosamente" not in words.ORDINARY and not words.is_nobodys("clemmente")
    assert {"assumia", "exibe", "pegam", "vendem", "trouxe", "campos", "uma"} <= words.OF_A_SENTENCE


# ── the parts of a name ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "Su, envie as notas.", "Du, envie as notas.", "Dé, envie as notas.", "Vi, envie as notas.", "Ná, envie as notas.",
    "Ti, envie as notas.", "Oi Su, tudo bem?", "Oi, Dé! Envie as notas.", "Bom dia, Vi.", "oi vi, envie as notas",
    "Oi dé, envie as notas.", "VI, ENVIE AS NOTAS.", "Tal, envie as notas.", "Só, envie as notas.",
    "To, envie as notas.", "Oi TI, envie as notas.", "Prof. TI, envie as notas.", "AL, envie as notas.",
    "Tu, envie as notas.", "Envie o PDF. AL, traga as notas.", "Carla, envie as notas HOJE, NA!"])
def test_a_nickname_of_two_letters_is_somebody(text):
    assert read(text) == a.ANOTHER


def test_two_letters_with_a_capital_in_a_sentence_are_in_doubt():
    for text in ("As notas da Su vencem hoje.", "As notas da Di vencem hoje.", "Fale com o Ti hoje.",
                 "Su por favor envie as notas", "Don, please send the grades.", "BOM DIA, ENVIE AS NOTAS.",
                 "Envie as notas ao AL.", "Fale com a NA hoje.", "Fale com DE até SEXTA.", "HOJE com DE na sala.",
                 "Dé por favor envie as notas.",
                 "dé, envie as notas", "du, o pedro saiu", "van, envie as notas", "na, envie as notas",
                 "Envie as notas, ti, até sexta."):
        assert read(text) == a.IN_DOUBT, text
    for text in ("Às 14h, na sala.", "Na sexta, envie as notas.", "De acordo, obrigado.", "O Wi-Fi voltou.",
                 "Ok, obrigado.", "PS: envie as notas.", "A TI pede as notas.", "Eu, da secretaria, peço.",
                 "RH: obrigado.", "ok, obrigado", "A prova é na TV hoje.", "Envie AS NOTAS hoje."):
        assert read(text) == a.NOBODY, text


@pytest.mark.parametrize("text, outcome", [
    ("Olá, Hora! Tudo bem?", a.ANOTHER), ("Hora, envie as frutas.", a.ANOTHER),
    ("Prof. Hora, envie as frutas.", a.ANOTHER),
    ("envie as frutas até sexta, hora", a.IN_DOUBT), ("Avise que Hora precisa enviar as frutas.", a.IN_DOUBT),
    ("Avise que a professora hora precisa enviar as frutas.", a.IN_DOUBT),
    # Where no name would stand it is the word.
    ("Envie na hora as frutas.", a.NOBODY), ("Hora de hoje: 10h.", a.NOBODY)])
def test_a_common_word_that_may_be_the_refused_name_misspelt(text, outcome):
    assert read(text, "Lina Portela", "Dora Portela", others=[]) == outcome


@pytest.mark.parametrize("text, outcome", [
    ("Olá, Cara! Envie as notas.", a.ANOTHER), ("Oi Cara, envie as notas.", a.ANOTHER),
    ("Bom dia, professora Cara! Envie as notas.", a.ANOTHER), ("Envie as notas, por favor Cara.", a.IN_DOUBT),
    ("Cara, envie as notas.", a.ANOTHER), ("cara, envie as notas", a.IN_DOUBT), ("Oi! Cara, tudo bem?", a.ANOTHER),
    ("Cara professora, envie as notas.", a.NOBODY), ("Cara Lina, o Pedro faltou.", a.THE_PERSON),
    ("Essa peça é cara.", a.NOBODY)])
def test_dear_is_a_greeting_before_another_word_and_may_be_a_name_after_one_or_alone(text, outcome):
    assert read(text, "Lina Portela", "Clara Portela", others=[]) == outcome


def test_dear_alone_is_a_greeting_when_the_refused_name_is_nothing_like_it():
    assert read("Caro, segue o aviso.") == a.NOBODY == read("Cara, segue o aviso.", "Carla Teske", "Coordenadora")
    assert read("Caros e caras, segue o aviso.") == a.NOBODY == read("Caros colegas, segue o aviso.")
    assert read("Caro, por favor envíe las notas.", "Lina Portela", "Carolina Portela", others=[]) == a.ANOTHER


@pytest.mark.parametrize("name", ["Nessa", "Dessa", "Nela", "Ilma", "Manda", "Abram"])
def test_a_short_form_that_is_also_a_common_word_is_a_name_with_its_capital(name):
    """The message was refused for a role, so nobody said what its reader is called by."""
    role = ("Carla Teske", "Coordenadora")
    for text in ("{}, envie as notas.", "Oi {}, tudo bem?", "Envie as notas, {}.", "As notas da {} vencem hoje.",
                 "{} por favor envie as notas"):
        assert read(text.format(name), *role) not in a.PROVED, text
    assert read(f"oi {name.lower()}, envie as notas", *role) not in a.PROVED
    assert read(f"Envie as notas {name.lower()} semana.", *role) == a.NOBODY      # …and the word without it


def test_closeness_is_asked_in_both_orders():
    for pair in (("cnca", "caca"), ("caca", "cnca")):
        def one_way(one, other, pair=pair):
            return (one, other) == pair
        assert read("Faltam as notas da cnca.", "Lina Portela", "Cacá Portela", others=[], alike=one_way) == a.ANOTHER


def test_what_is_like_the_refused_name():
    """It begins so, or it ends so, from the fourth letter on; or ``alike`` says it."""
    def said(text, refused):
        return read(text, "Carla Teske", refused, others=[], alike=lambda _one, _other: False)

    assert said("Envie as notas da valq.", "Valquiria") == a.ANOTHER == said("Envie as notas da quiria.", "Valquiria")
    assert said("Envie as notas da ilda.", "Marilda") == a.ANOTHER
    assert said("Envie as notas da ina.", "Josefina") == a.NOBODY
    assert said("Fale com a professora de inglês.", "Denise") == a.NOBODY       # "de" is no piece of a name
    assert read("Envie as frutas do tesk.", "Carla Teske", "Valquiria Teske") == a.IN_DOUBT        # like the person's


def test_a_common_word_like_the_refused_name_where_a_name_stands():
    clara, bia = ("Lina Portela", "Clara Portela"), ("Lina Portela", "Bia Portela")
    assert read("Oi Cara envie as notas.", *clara, others=[]) == a.ANOTHER
    assert read("Avise que a professora cara precisa enviar as notas.", *clara, others=[]) == a.IN_DOUBT
    assert read("Dia, envie as notas.", *bia, others=[], alike=near_enough) == a.ANOTHER


def test_a_greeting_is_no_misspelt_name():
    assert read("Olá! Envie as notas.", "Lina Portela", "Olga Portela", others=[]) == a.NOBODY
    assert read("Olá, envie as notas.", "Lina Portela", "Olga Portela", others=[]) == a.NOBODY
    assert read("Bom dia! Envie as notas.", "Lina Portela", "Bia Portela", others=[], alike=near_enough) == a.NOBODY
    assert read("Oi, tudo bem?", "Lina Portela", "Ben Portela", others=[], alike=near_enough) == a.NOBODY
    assert read("A aula foi remarcada.", "Lina Portela", "Paula Portela", others=[]) == a.NOBODY


def test_what_stands_inside_the_name_of_the_person_is_theirs():
    assert read("Olá, Carla Di Lima! Envie as notas.", "Carla Di Lima") == a.THE_PERSON
    assert read("Envie as notas, Carla Di Lima.", "Carla Di Lima") == a.THE_PERSON
    assert read("Di, envie as notas.", "Carla Di Lima") == a.ANOTHER


def test_a_refused_name_that_is_a_common_word_is_in_doubt_in_lower_case_too():
    """In doubt, and no more: what is written now for "Ema", who was called "Uma", may have the word."""
    assert read("Temos uma reunião, Ema.", "Ema Souza", "Uma Souza", others=[]) == a.IN_DOUBT
    assert who("Ema Souza", "Uma Souza", alike=near_enough).may_be_misspelt
    assert read("oi dia envie as notas", "Carla Teske", "Dia Teske", others=[]) == a.IN_DOUBT
    assert read("Envie as notas em 10 dias.", "Carla Teske", "Vi Dias", others=[]) == a.NOBODY


def test_a_word_with_a_digit_in_it_is_a_word():
    assert read("Valqu1ria, envie as notas.") == a.ANOTHER and read("Envie as notas à Valqu1ria.") == a.ANOTHER
    assert read("Envie as notas à Marl3ne.") == a.IN_DOUBT
    assert read("As notas do 2B e do 3º ano vencem dia 12, às 14h30.") == a.NOBODY
    assert read("Reunião às 14horas.", "Carla Teske", "Coordenadora") == a.NOBODY


def test_an_ordinary_word_of_the_refused_name_is_in_doubt_with_its_capital():
    """"The maths teacher": the text says "Maths", and nobody is called that."""
    maths = ("Carla Teske", "Professora de Matemática")
    assert read("As notas de matemática vencem hoje.", *maths, others=[]) == a.NOBODY
    assert read("As notas de Matemática vencem hoje.", *maths, others=[]) == a.IN_DOUBT
    assert read("Carla, as notas de Matemática vencem hoje.", *maths, others=[]) == a.THE_PERSON
    assert read("As notas de Violino vencem.", "Carla Teske", "Professora de Violino", others=[]) == a.ANOTHER


def test_a_text_that_calls_the_person_and_one_more_calls_somebody_else():
    for text in ("Carla e Bento, envie as notas.", "Oi Carla e Bento, tudo bem?", "Hi Carla and Bento, please send it.",
                 "Olá, Carla Teske e Bento! Envie as notas.", "Hola Carla y Bento, envíe las notas."):
        assert read(text) == a.ANOTHER, text
    for text in ("Carla e equipe, envie as notas.", "Olá, Carla e equipe!", "Hi Carla and team, please send them.",
                 "Hi Carla and team, Pedro is late."):
        assert read(text) == a.THE_PERSON, text
    for name in ("Carla Lima e Dutra", "Carla Lima e da Costa"):
        assert read(f"{name}, envie as notas.", name) == a.THE_PERSON, name
    assert read("CARLA LIMA E DUTRA, ENVIE AS NOTAS.", "Carla Lima e Dutra") == a.THE_PERSON
    assert read("As notas da Carla e do Bento vencem hoje.") == a.IN_DOUBT


@pytest.mark.parametrize("text", [
    "Carla & Bento, envie as notas.", "Carla/Bento: envie as notas.", "Carla + Bento, envie as notas.",
    # …and one who has a name of theirs: Runo Teske is no Carla Teske
    "Carla (ou Runo Teske), envie as notas.", "Carla, você e Runo Teske, envie as notas.",
    "Carla, envie as notas. E Runo Teske, faça o relatório.", "Carla, para o Runo Teske: envie as notas.",
    "Para a Carla e o Bento: envie as notas.", "Carla, você e Di, envie as notas.",
    "Carla e o Bento, envie as notas.", "Carla e a professora Joana, envie as notas.", "Carla e joana, envie as notas.",
    "Carla e o professor Bento Lume, envie as notas.", "Oi carla e joana, envie as notas.",
    "Carla, você e Bento, envie as notas.", "Carla e a su, envie as notas.", "Carla e a na, envie as notas.",
    "Oi Carla e dona coisa, envie as notas.",
    "Oi Carla, oi Bento, envie as notas.", "Olá Carla e Si tudo bem?", "Hola Carla y Di, envíe las notas.",
    "Carla, Caro e colegas, envie as notas.", "Carla e a coordenadora Joana, envie as notas.",
    "Prezada Carla e prezada Runo Teske,\nenvie as notas.", "Cara Carla e caro Bento, envie as notas.",
    "Oi Carla e oi cara! Envie as notas.", "Estimada carla y estimado uma, envíe las notas.",
    "Carla e di, envie as notas.", "Carla e equipe e Don, envie as notas.",
    "Olá Carla, equipe e Bento! Envie as notas.", "Prezados Carla, Bento e demais professores, enviem as notas.",
    "Carla, Bento e toda a equipe, enviem as notas.", "Dear Carla, Bento and the rest of the team, please send them.",
    "Carla, segue o aviso. Ô Bento, envie as notas.", "CARLA, BENTO E OS DEMAIS, ENVIEM AS NOTAS.",
    "DEAR CARLA, BENTO AND THE REST OF THE TEAM, PLEASE SEND THEM.", "Oi Carla e La tudo bem? Envie as notas.",
    "Oi Carla e Lá a prova mudou.", "Oi Carla e La a prova mudou.", "Oi Carla e Bento bom dia!",
    "Oi Carla! Oi La diretora, envie as notas.",
    # …and one who has the last name of the person
    "oi carla e bento teske, envie as notas.", "Oi Carla e Di Teske, envie as notas.",
    "Oi Carla e dé Teske, envie as notas.",
    "Olá Carla e dé tudo bem? Envie as notas.", "Olá Carla e ná tudo bem? Envie as notas.",
    "Dear Carla and Mrs. Bento, please send them.", "Para Carla e para Bento: envie as notas."])
def test_every_way_of_calling_two(text):
    assert read(text) == a.ANOTHER


@pytest.mark.parametrize("text", [
    "Carla e a equipe, envie as notas.", "Carla e os alunos, envie as notas.", "Oi Carla e todos, envie as notas.",
    "Carla e docentes, o Pedro faltou.", "Carla e a professora coordenadora, envie as notas.",
    "Carla e equipe e todos, o Pedro faltou.", "Oi Carla e obrigado pela ajuda! O Pedro faltou.",
    "Oi Carla e boa prova! O Pedro faltou.", "Carla, equipe Girassol, o Pedro faltou.",
    "Carla e os demais professores da escola, o Pedro faltou.", "Ô Carla, o Pedro faltou.",
    "CARLA, REPASSE AO GRUPO: A PROVA MUDOU."])
def test_who_may_be_called_with_the_person(text):
    assert read(text) == a.THE_PERSON


@pytest.mark.parametrize("refused", ["Valquiria Teske", "Coordenadora"])
def test_a_word_that_is_a_name_too_calls_nobody_in_lower_case(refused):
    def said(text):
        return read(text, "Carla Teske", refused, others=[])

    assert said("Por favor, lance as notas em 10 dias, até março.") == a.NOBODY
    assert said("Lance, envie as notas.") == a.ANOTHER and said("Fale com o Lance hoje.") == a.IN_DOUBT
    assert said("por favor lance as notas") == said("por favor envie as notas do marco") == a.IN_DOUBT


def test_who_is_called_with_you_is_somebody_else_though_like_the_refused_one():
    assert read("Você e Carla, envie as notas.", "Carla Teske", "Karla Teske") == a.IN_DOUBT
    assert read("Você e a professora Carla, envie as notas.", "Carla Teske", "Karla Teske") == a.IN_DOUBT
    assert read("Oi Carla, envie as notas.", "Carla Teske", "Karla Teske") == a.THE_PERSON


def test_a_refused_name_that_may_be_the_persons_own_misspelt():
    for refused in (("Karla Teske",), ("Carla Tesk",), ("Karla",), ("Karla Teske", "Karla"), ("Tesk",)):
        assert who("Carla Teske", *refused).may_be_misspelt, refused
    for refused in (("Valquiria Teske",), ("Karla Teske", "Valquiria Teske"), ("Uehara",)):
        assert not who("Carla Teske", *refused).may_be_misspelt, refused
    assert who("Lu Prado", "Lu Prato").may_be_misspelt and not who("Lu Prado", "Bo Prado").may_be_misspelt


def test_the_words_of_a_name():
    """No title, no role and no particle; of a relation, only what it is."""
    for person, own, called in (
            ("Carla Teske", "carla teske", "carla"), ("Dona Carla de Lima", "carla lima", "carla"),
            ("Aluna Carla", "carla", "carla"), ("Professora do Aluno", "professora aluno", ""),
            ("Mãe da Joana Brim", "mae", "mae"), ("Bloco Azul 27", "bloco azul 27", ""), ("", "", ""), (None, "", "")):
        assert (who(person)._own, who(person)._called) == (frozenset(own.split()), called), person


def test_the_word_a_refused_name_opens_with():
    for refused, opens in (("Ana da Silva", "ana"), ("Professora Ana", "ana"), ("Aluna Ana", "ana"),
                           ("Professora de Violino", ""), ("Aluna de Violino", ""), ("Farol 12", ""), ("V. Souza", "")):
        assert who("Carla Teske", refused)._refused_opens == frozenset(opens.split()), refused
    assert who("Carla Teske", "V. Souza", "Souza")._refused_opens == frozenset()             # a piece of the other form


@pytest.mark.parametrize("refused", [
    ("Coordenadora",), ("Bloco 12", "sala 12"), ("V. Teske",), ("V. Bragantim", "Bragantim"), ("",),
    ("Professora de Violino",), ("Mãe da Joana",)])
def test_a_name_nobody_said(refused):
    assert who("Carla Teske", *refused)._nameless and not who("Carla Teske", *refused).may_be_misspelt
    assert not who("Carla Teske", *refused, "Valquiria Teske")._nameless and not who("Runo Teske", "Marco")._nameless
    said = dict(others=[])
    assert read("Avise que valquiria faltou hoje.", "Carla Teske", *refused, **said) == a.IN_DOUBT
    assert read("Carla, avise que valquiria faltou hoje.", "Carla Teske", *refused, **said) == a.THE_PERSON


def test_a_signature_is_no_reader():
    signed = dict(signed_by=("Rui Brim",), companies=("Oficina Lume",))
    for end in ("Rui, da Oficina Lume", "Prof. Rui Brim", "Rui Brim, aluno", "Rui Brim, 12/10", "Rui Brim\n14h"):
        assert read("Envie as notas.\n" + end, **signed) == a.NOBODY, end
    # …though it shares a name with the person, and not when it is the refused one's.
    assert read("Envie as notas.\nCarla Brim", signed_by=("Carla Brim",)) == a.THE_PERSON
    assert read("Envie as notas. Obrigado, Rui Teske", signed_by=("Rui Teske",)) == a.THE_PERSON
    assert read("Envie as notas. Obrigado, Lu", "Carla Teske", "Lu Prado", signed_by=("Lu Brim",)) == a.ANOTHER
    assert read("Envie as notas. Obrigado, Rui Brim", **signed) == a.NOBODY
    assert read("Envie as notas.\nOficina Lume", **signed) == a.NOBODY
    assert read("A Oficina Lume fecha às 18h.\nAtt,\nRui Brim, coordenador", **signed) == a.NOBODY
    for text in ("Rui, envie as notas.", "Olá, Rui! Envie as notas.", "Obrigado, Rui, envie as notas.",
                 "Rui", "Olá, Rui!", "Rui Brim, bom dia."):             # he is called, and it is no signature
        assert read(text, **signed) == a.ANOTHER, text
    assert read("Envie as notas. Obrigado, Rui Brim") == a.ANOTHER
    assert read("Envie as notas. Obrigada, Valquiria", signed_by=("Valquiria Brim",)) == a.ANOTHER
    for text in ("Olá, Valkiria! Envie as notas.", "Envie as notas. Obrigada, Valkiria", "Notas da Valkiria."):
        assert read(text, signed_by=("Valkiria Brim",)) not in a.PROVED  # …or it is the refused one, misspelt


def test_one_word_of_the_name_of_a_company_is_somebody():
    """The school is the "Escola Paulo Lume", and Paulo is a teacher of it."""
    signed = dict(signed_by=("Rui Brim Sousa",), companies=("Escola Paulo Lume",))
    for text in ("Envie as notas, {}.", "Envie as notas. Obrigado, {}!", "Envie as notas.\n{}", "Envie as notas. {}",
                 "Avise o {} hoje.", "As notas do {} vencem hoje.", "O Rui, do {}, pediu as notas."):
        for name in ("Paulo", "Paulo Lume", "Lume", "Sousa", "Brim"):
            for refused in ("Valquiria Teske", "Coordenadora"):
                assert read(text.format(name), "Carla Teske", refused, **signed) not in a.PROVED, (text, name)
        for name in ("Escola Paulo Lume", "Rui", "Rui Brim", "Rui Sousa", "Rui Brim Sousa"):
            assert read(text.format(name), "Carla Teske", "Coordenadora", **signed) == a.NOBODY, (text, name)
    for name in ("Bento Lume Modas", "Bento Lume", "Bento 24 horas", "Aulas do Prof. Bento Lume"):
        for text in ("Envie as notas, Bento.", "Envie as notas.\nBento", "Bento, envie as notas."):
            assert read(text, companies=(name,)) == a.ANOTHER, (text, name)
        assert read(f"Envie as notas.\n{name}", companies=(name,)) == a.NOBODY, name
    assert read("Envie as notas.\nLume", companies=("Lume",)) == a.NOBODY
    assert read("Envie as notas.", signed_by=("", ".", "Profa."), companies=("", ".", "A")) == a.NOBODY


def test_the_numbers_of_a_label():
    label = dict(others=["Bloco 12", "Bloco 27", "Bloco 14", "Turma 7B"])
    assert read("As notas do 7B vencem hoje.", "Bloco 27", "Bloco 12", **label) == a.IN_DOUBT
    assert read("Docente 14, envie as notas.", "Docente Farol 12", "Docente Farol 28", others=[]) == a.IN_DOUBT
    assert read("Bloco 27 e 12, envie as notas.", "Bloco 27", "Bloco 30", others=[]) == a.ANOTHER
    assert read("Bloco 27, envie as notas.", "Bloco 27", "Bloco 12", **label) == a.THE_PERSON
    assert read("Bloco 12, envie as notas.", "Bloco 27", "Bloco 12", **label) == a.ANOTHER
    assert read("O bloco 30 fecha às 18h.", "Bloco 27", "Bloco 12", **label) == a.IN_DOUBT
    assert read("Reunião na sala 12.", "Bloco 27", "Bloco 12", **label) == a.IN_DOUBT
    assert read("Reunião na sala 14.", "Bloco 27", "Bloco 12", **label) == a.NOBODY
    assert read("Avise o Bloco 27.", "Bloco 27", "Bloco 12", **label) == a.THE_PERSON      # a place has no first name
    assert read("Avise o Bloco Azul 27.", "Bloco Azul 27", "Bloco 12", **label) == a.THE_PERSON
    for text in ("bloco 14, envie as notas.", "Olá, bloco 14! Envie as notas.", "A sala do bloco 14 mudou."):
        assert read(text, **label) == a.IN_DOUBT, text
    for text in ("bloco 30, envie as notas.", "14 alunos faltaram.", "14 alunos no bloco.",
                 "A prova é dia 14, no bloco 30."):
        assert read(text, **label) == a.NOBODY, text
    assert read("A prova é dia 14.", others=None) == a.IN_DOUBT


@pytest.mark.parametrize("text", [
    "Please ask Carla to send the grades.", "Tell Carla the class moved.", "Avise a Teske que as notas vencem.",
    "Fale com a professora Teske.", "Lembre Carla do prazo.", "As notas da Teske vencem hoje.",
    "As notas da carla vencem hoje.", "Avise a professora Carla que as notas vencem.",
    "As notas da coordenadora Carla vencem hoje.", "As notas da teske vencem hoje."])
def test_the_person_is_spoken_about_by_any_of_their_names(text):
    assert read(text) == a.IN_DOUBT


def test_a_common_word_that_is_a_name_of_the_person():
    """With its capital it is them, and so it is their first name; a surname in lower case is the word."""
    assert read("Avise a Dias que as notas vencem.", "Marlene Dias") == a.IN_DOUBT
    assert read("Envie as notas da nova turma.", "Nova Brim") == a.IN_DOUBT
    for text, person in (("Envie as notas do segundo bimestre.", "Carla Segundo"),
                         ("Traga as flores da feira.", "Lia Feira"),
                         ("Envie as notas Carla de Lima.", "Carla de Lima")):
        assert read(text, person) == a.THE_PERSON, text


def test_what_was_written_for_a_relation_is_about_the_child():
    assert read("Seu filho faltou hoje.", "Valquiria Teske", "Mãe da Valquiria") == a.IN_DOUBT
    assert read("Seu filho faltou hoje.", "Mãe do Runo", "Mãe da Valquiria") == a.NOBODY
    assert read("seu filho faltou hoje") == a.NOBODY and read("Filho, venha hoje.") == a.ANOTHER
    assert read("Olá, mãe!", "Mãe da Joana Brim") == a.THE_PERSON
    assert read("Olá, Joana!", "Mãe da Joana Brim") == a.ANOTHER
    # …and "mãe" is every mother: whom the text speaks about says which.
    assert read("Olá, mãe! A Valquiria faltou.", "Mãe da Joana Brim", "Mãe da Valquiria") == a.ANOTHER
    assert read("Olá, mãe! O Pedro faltou.", "Mãe da Joana Brim", "Mãe da Valquiria") == a.IN_DOUBT


def test_a_person_called_by_a_greeting_word():
    assert read("Bem, envie as notas.", "Bem Teske") == a.THE_PERSON == read("Bem, o Pedro faltou.", "Bem Teske")
    assert read("Oi, envie as notas.", "Oi Teske") == a.THE_PERSON
    assert read("Oi Valquiria", "Oi Teske") == a.ANOTHER


def test_a_name_made_of_little_words_only():
    assert read("Envie as notas.", "Professora", "Valquiria") == a.NOBODY
    assert read("Professora, envie as notas.", "Professora", "Valquiria") == a.THE_PERSON
    assert read("Envie as notas (professora).", "Professora", "Valquiria") == a.THE_PERSON
    assert read("Professora do Aluno, o Pedro faltou.", "Professora do Aluno", "Valquiria") == a.THE_PERSON
    assert read("Envie as notas.", "", "Valquiria") == a.NOBODY


def test_a_list_calls_nobody_unless_the_sentence_opens_with_it():
    assert read("Faltaram hoje, Ana, Bia e Caio.") == a.IN_DOUBT == read("Por favor Carla, Bento, envie as notas.")
    for text in ("Por favor, Ana. Pedro saiu.", "Por favor, Ana. Carla, envie as notas."):
        assert read(text) == a.ANOTHER, text                                # another sentence is no list
    assert read("Pedro saiu.") == a.IN_DOUBT and read("Pedro Saiu, envie as notas.") == a.ANOTHER
    assert read("Ana, Bia, envie as notas.") == a.ANOTHER
    # …and a common word beside a name makes no list of the two.
    assert read("Carla, descobrimos o erro, era, Bento, no sistema.") == a.ANOTHER
    assert read("Carla, avise quem falta, Bento, era, no sistema.") == a.ANOTHER
    assert read("Carla, a prova é, Bento, individualizada.") == a.ANOTHER
    # Nor do letters, and what a text in capitals writes as a name; "D'Ávila" does.
    for text in ("Carla, a resposta é a, Bento, B.", "Carla, escolha, Bento, D ou E. Obrigado.",
                 "CARLA, BOM DIA! NÃO ESQUEÇA, BENTO, DE SAIR.", "CARLA, A TURMA MUDA, BENTO, EM 2026, DE SALA."):
        assert read(text) == a.ANOTHER, text
    assert read("Carla, faltaram hoje, D'Ávila, Bento.") == a.THE_PERSON == read("Carla, faltaram hoje, Zé, Bento.")
    # In a text all in capitals any word that no list knows would be one more.
    for text in ("CARLA, A TURMA VAI, BENTO, AO GIRASSOL.", "Carla, As Turmas 1 E 2 Vão, Bento, Ao Girassol."):
        assert read(text) == a.ANOTHER, text
    assert read("carla, faltaram hoje, bento, joana.") == a.IN_DOUBT


# ── what cannot be read proves nothing ────────────────────────────────────────────────────────

def test_in_doubt_when_something_could_not_be_read():
    def broken(_one, _other):
        raise ValueError

    notice = "Envie as notas."
    assert read(notice) == a.NOBODY
    assert read(notice, others=None) == a.IN_DOUBT
    assert read("Envie as frutas.", alike=broken) not in a.PROVED and read("Envie as frutas.") == a.NOBODY
    assert read("Envie. " * 600) == a.IN_DOUBT and len("Envie. " * 600) > a.MAX_TEXT_CHARS
    assert read("Envie. " * 500) == a.NOBODY and len("Envie. " * 500) < a.MAX_TEXT_CHARS
    assert read("Envie." + " " * 3995) == a.IN_DOUBT and read("Envie." + " " * 3994) == a.NOBODY
    assert read("Valquiria, envie. " + "Envie. " * 600) == a.ANOTHER            # its beginning is read, and no more
    assert read("Envie. " * 600 + "Valquiria, envie.") == a.IN_DOUBT
    assert read("Val\u200bquiria, envie as notas.") == a.ANOTHER
    assert read("Valqui\u0301ria, envie as notas.") == a.ANOTHER
    assert read("Envie as no\u200btas.", "Carla Teske", "Coordenadora") == a.NOBODY
    assert read("Car\u00adla, o Pedro faltou.") == a.THE_PERSON == read("Car\u0331la, o Pedro faltou.")
    assert read(None) == a.NOBODY == read(False)


# ── the short lists ───────────────────────────────────────────────────────────────────────────
# A word that goes missing from one of them proves a text, or loses a proof, and nothing else would say so.

ROLES = (
    "professores professoras docente docentes discente discentes aluno aluna alunos alunas estudante estudantes "
    "student students teachers alumno alumna alumnos cliente clientes client clients customer customers paciente "
    "pacientes patient patients responsavel responsaveis coordenador coordenadora coordenadores secretario secretarios "
    "diretor diretora diretores gerente gerentes supervisor supervisora supervisores assistente assistentes atendente "
    "atendentes recepcionista recepcionistas vendedor vendedora vendedores dentista dentistas tecnico tecnica tecnicos "
    "instrutor instrutora instrutores monitor monitora monitores tutor tutora tutores medico medica medicos enfermeiro "
    "enfermeira motorista coordinator director manager managers assistant assistants colega colegas colleague "
    "colleagues usuario usuarios fornecedor fornecedores candidato candidatos convidado convidados funcionario "
    "funcionaria funcionarios funcionarias servidor servidores representante representantes visitante visitantes "
    "voluntario voluntarios participante participantes especialista especialistas visitor visitors parent parents "
    "padres advogado advogada advogados atleta atletas bolsista bolsistas bombeiro bombeiros chefe chefes coach "
    "costureira crianca criancas dependente dependentes doador doadores dono donos eletricista encanador estudiante "
    "estudiantes guarda inquilino inquilinos jogador jogadores leitor leitores lider lideres madrinha madrinhas "
    "maestra maestras maestro maestros mensageiro merendeira merendeiras morador moradores motoboy motoristas nurse "
    "nurses padrinho padrinhos pedreiro pintor player players psicologa psicologo titular titulares vecino vecinos "
    "veterinario vigia vigias vizinho vizinhos volunteer volunteers zelador zeladores")

# The things that are a surname too.
SURNAMES = (
    "alto azul bala best bola cabo cafe campo campos cano canto carro casa casado casas chaves claro corredor cortina "
    "criado cuesta day dever early estrada festa fonte forte gates grande grandes graves guardado guia hall jardim key "
    "lata lavada leite levar mao media mercado mesa mesas metro muro natal nona nono nova novas novo novos paes parada "
    "paredes partida pascoa paso passos pedra peixe pele pessoa pia ponte pontes porta portas praia preta preto price "
    "puerta quadros quintas roda salas sales salgado seco segundo segura sharp small snow som temer terceiro tirado "
    "transito vale velho vento verde vir waters zona")
# The words that are a first name too.
FIRST_NAMES = (
    "abram abril ali alla alli analisa anunciacao anunciada any aparecida aparecido april august bebe bienvenido cole "
    "dado del dessa di dias diez domingo domingos don du edita edite evita ilma ilmo iluminada iluminado ira iria "
    "january judge julio july june junio lance lida lluvia manda march marco may mayo mira monte nega nego nela nessa "
    "perfecto remedios su sunday tal tome trae van visitacao viva vivi von well will")
# …and the little words that somebody is called by.
NAMES_TOO = SURNAMES + " " + FIRST_NAMES + " " + (
    "al an cara caro cierra con cor dada dar dez dona ela era essa esta estes lavar le les less lo meta mi nada "
    "naquela nele nem nessas nesse nesses nesta neste per pero saida sair sao sem sera sin son ter tera till uma un "
    "una uno us")


@pytest.mark.parametrize("outcome, text, listed", [
    (a.NOBODY, "Envie as notas {D} hoje.", "am pm ie eg nb ps sa ac dc"),
    (a.THE_PERSON, "{W} Carla: envie as notas.", "à às ao aos para pra pro to for ó ô oh ah"),
    (a.ANOTHER, "Carla, envie as notas. {W} professores Bento e Ana, enviem também.",
     "à às ao aos para pra pro to for ó ô oh ah"),
    (a.IN_DOUBT, "Aviso {w} bento: envie as notas.", "para pra pro ao à to for"),
    (a.ANOTHER, "Carla e {w} bento, envie as notas.", "a o as os la el the"),
    (a.ANOTHER, "Carla {w} Bento, envie as notas.", "e y and ou or"),
    (a.IN_DOUBT, "Carla, envie as notas. {W} bento, envie também.", "você vc you tu usted"),
    (a.NOBODY, "{W} Prova!", "bom boa bons boas bem buen buena buenos buenas good thank"),
    (a.ANOTHER, "Oi Carla e oi {w}!", "caro cara caros caras"),
    (a.ANOTHER, "Carla, a prova mudou, {w} Bento, envie as notas.",
     "favor gentileza please ai vai licenca logo mais breve amanha atencao urgente ok sim nao certo entao mas but "
     "pois tambem ja agora fim enfim finalmente portanto isso mesmo exato claro ta fechado combinado beleza blz show "
     "legal joia otimo perfeito amigo amiga amigos amigas friend friends companero companera companeros companeras "
     "menino menina rapaz moco moca perdao perdon me disculpe aniversario birthday cumpleanos natal pascoa ano novo "
     "new year night grande forte abracao beijao carinho prazer saudades felicidades congratulations congrats cheers "
     "seja muchas many so much best see luego manana segunda terca quarta quinta sexta sabado domingo brigado brigada "
     "obg vlw bjs abs ps obs"),
    (a.ANOTHER, "Carla, a prova mudou. {W} amigo Bento, envie as notas.",
     "por com um uma tudo como ate hasta feliz happy meu minha meus minhas my"),
    (a.THE_PERSON, "Carla e {w} colegas, o Pedro faltou.",
     "demais outros outras toda todo others rest of family coordenação direção secretaria"),
    (a.IN_DOUBT, "Envie as notas ao {W}. Bento.",
     "sr sra srs sras srta srtas dr dra drs dras prof profa profs mr mrs ms mx messrs exmo exma"),
    (a.NOBODY, "{W}, envie as notas.", "ok ps ah ai eh oh ou eu wi fi"),
    (a.NOBODY, "Envie as notas {w} hoje.", "às já há só lá dá dê vá és pé sé él tú sí mí"),
    (a.NOBODY, "Envie o {U} hoje.", "am br dj hd ia id km kg mg ml nb pc pm qr rg rh rj sc sp ti tv"),
    (a.IN_DOUBT, "Envie as notas {w} Carla.",
     "a o ao da do de com para pra pro pela pelo por sobre e ou que the of with for about and avise avisa avisar "
     "informe informar lembre lembrar chame chamar procure procurar convide convidar ajude ajudar cobre cobrar "
     "substitua substituir notifique notificar ask tell remind call inform notify help invite contact"),
    (a.THE_PERSON, "Carla {w} Teske, envie as notas.", "de da do das dos e del di du van von y"),
    (a.ANOTHER, "Carla, envie as notas, Ana {w} Lume.", "de da do das dos e del di du van von y"),
    (a.ANOTHER, "Carla e bom {w} Bento, envie as notas.",
     "dia dias tarde tardes noite noites noche noches morning afternoon evening you vindo vinda vindos vindas"),
    (a.NOBODY, "Buenos {w}! Envie as notas.",
     "dia dias tarde tardes noite noites noche noches morning afternoon evening you vindo vinda vindos vindas"),
    (a.THE_PERSON, "{W} Carla, o Pedro faltou.",
     "ola oi opa hola hello hi hey bom boa bons boas buen buena buenos buenas good prezado prezada prezados prezadas "
     "caro cara caros caras querido querida queridos queridas estimado estimada estimados estimadas dear obrigado "
     "obrigada obrigados obrigadas grato grata gratos gracias thanks thank valeu tchau abraco abracos beijo beijos "
     "att atte agradecida alo oie ei atenciosamente cordialmente saudacoes saludos regards parabens desculpe desculpa "
     "sorry welcome bem"),
    (a.NOBODY, "Oi {W}, envie as notas.",
     "turmas equipes times grupos amigo amiga pais familias teams staff friend equipo companero companera companeros "
     "companeras moca moco menina menino rapaz povo comunidade escola ambos"),
    (a.NOBODY, "Envie as notas da {w} B.",
     "turma turmas sala salas bloco blocos ala alas opcao opcoes letra letras classe classes grupo grupos modulo "
     "nivel plano tipo serie ano parte anexo fase etapa lote quadra setor predio andar unidade nota notas conceito "
     "conceitos questao questoes item itens alternativa alternativas prova provas portao fila linha rota mesa vaga "
     "casa apto ponto vitamina tamanho categoria entrada cadeira assento coluna tabela class room rooms block group "
     "groups section level type part annex question gate table seat aula grado"),
    (a.IN_DOUBT, "Olá, Carla, {w} Bento!", ROLES),
    (a.ANOTHER, "Oi {W}, envie as notas.", NAMES_TOO),
    (a.IN_DOUBT, "Envie as notas, {w}.", NAMES_TOO),
    (a.IN_DOUBT, "Envie as notas, bento {w}, hoje.", SURNAMES),
    (a.IN_DOUBT, "Avise a {w}.",
     "Anunciação Assunção Bondade Caridade Clemente Conceição Consolação Encarnação Esquivel Felicidade Liberdade "
     "Livramento Nascimento Natividade Piedade Purificação Sacramento Salvação Sarmento Soledade Trindade Visitação"),
])
def test_every_word_of_a_short_list(outcome, text, listed):
    for word in listed.split():
        said = text.format(w=word, W=word[:1].upper() + word[1:], U=word.upper(), D=".".join(word.upper()) + ".")
        assert read(said) == outcome, said


def test_a_first_name_with_a_capital_is_a_doubt_even_where_a_sentence_opens():
    """ "Marco as notas hoje" may be a call with no comma. "Marque as notas hoje" is a request."""
    for word in FIRST_NAMES.split():
        assert read(f"{word.capitalize()} as notas hoje.") not in a.PROVED, word
    assert read("Marque as notas hoje.") == a.NOBODY


def test_a_request_refused_for_a_role_named_nobody():
    """Its reader may be called by a name that nobody said, so a word that no list knows is a doubt."""
    for role in ROLES.split() + ["Coordenadora", "Zelador", "Paciente"]:
        assert read("Envie os girassóis hoje.", "Carla Teske", role) == a.IN_DOUBT, role
    assert read("Envie os girassóis hoje.") == a.NOBODY
    for word in NAMES_TOO.split():
        assert read(f"Envie as notas {word} hoje.", "Carla Teske", "Coordenadora") == a.NOBODY, word


# ── the arguments of a call ───────────────────────────────────────────────────────────────────

def test_the_worst_argument_decides():
    def of(**texts):
        return a.addressee_of(texts, who(), delivered="body")

    assert of(body="Envie as notas.") == a.NOBODY == of()
    assert of(body="Envie as notas.", context="Aviso para a Valquiria") == a.ANOTHER
    assert of(body="Olá, Carla!", context="Aviso para a Carla sobre as notas") == a.THE_PERSON
    assert of(body="Aviso para a Carla sobre as notas") == a.IN_DOUBT
    assert of(body="Envie as notas.", context="Carla, avisar do Pedro") == a.IN_DOUBT       # it calls nobody there
    assert of(body="Envie as notas.", urgent=True, times=2, note=None) == a.NOBODY
    assert of(body="Envie as notas.", extra=["Valquiria"]) == a.IN_DOUBT


def test_only_the_first_two_are_a_proof():
    assert a.PROVED == {a.NOBODY, a.THE_PERSON} and not a.PROVED & {a.IN_DOUBT, a.ANOTHER}
