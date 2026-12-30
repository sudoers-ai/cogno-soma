"""Words that a capital does not make a NAME of: "Sua turma", "Your class", "Infelizmente".

A sentence opens with a capital, and so does a title. A word of these lists is never read as the name of
somebody or of something, whatever its first letter. A person may still be called by one of them
("Rosa", "Max"): only words that no name uses are here.

LANGUAGE data, in Portuguese, English and Spanish, lower case and without accents.
"""

from __future__ import annotations

from cogno_soma.reply._in_digits import WORDS_OF_VALUES

__all__ = ["NOT_A_NAME", "TITLES"]

#: What goes before a name. With no dot after it ("Sr Lima") it is no part of the name either.
TITLES = frozenset(
    "sr sra srs sras srta srtas dr dra drs dras prof profa profs mr mrs ms mx messrs dona seu don dona sir madam "
    "madame senhor senhora senor senora senorita professor professora teacher profesor profesora doutor doutora "
    "doctor doctora exmo exma ilmo ilma".split())

_ARTICLES_AND_PREPOSITIONS = (
    "a an the o os as um uma uns umas el la los las un una unos unas lo of de do da dos das del al ao aos to in on at by "
    "em no na nos nas num numa por para pra pro pelo pela pelos pelas com con sem sin without with for from sob sobre "
    "entre ate hasta after before apos antes depois despues desde since until till during durante contra against "
    "conforme segundo segun according per via tras bajo hacia about above below between among into onto over under "
    "within beyond near perto longe junto dentro fora fuera cerca lejos").split()
_CONJUNCTIONS_AND_ADVERBS = (
    "and or but nor so yet if when while because although though unless whether as than then e ou mas porem contudo "
    "entretanto todavia portanto logo pois porque se quando enquanto embora caso y pero sino aunque porque cuando "
    "mientras pues entonces entao assim asi also too tambem tampouco tampoco still again ainda ja ya todavia aun just "
    "tambien only so somente apenas solo solamente even mesmo inclusive incluso not nao yes sim never nunca always sempre "
    "siempre often sometimes maybe perhaps talvez quiza quizas tal however therefore otherwise besides moreover "
    "meanwhile instead unfortunately fortunately actually currently please finally infelizmente felizmente atualmente "
    "normalmente geralmente finalmente realmente certamente lamentablemente desafortunadamente actualmente "
    "generalmente alem ademas agora now ahora aqui here la ali there aca alli ahi alla cedo tarde temprano early late "
    "soon breve logo bem bien well muito mucho very mais mas more menos less quase casi almost cerca once").split()
_PRONOUNS_AND_DETERMINERS = (
    "i you he she it we they me him her us them my your his its our their mine yours hers ours theirs this that these "
    "those there who whom whose what which where why how someone anyone everyone nobody nothing something anything "
    "everything eu tu ele ela nos vos eles elas voce voces lhe lhes mim comigo conosco consigo meu minha meus minhas teu "
    "tua teus tuas sua suas seu seus nosso nossa nossos nossas vosso vossa dele dela deles delas isso isto aquilo esse essa "
    "esses essas este esta estes estas aquele aquela aqueles aquelas nesse nessa neste nesta naquele naquela nele nela "
    "desse dessa deste desta disso disto nisso nisto quem que qual quais quanto quanta quantos quantas onde como alguem "
    "ninguem algo nada tudo cada outro outra outros outras algum alguma alguns algumas nenhum nenhuma todo toda todos "
    "todas ambos ambas varios varias mesma mesmos mesmas yo usted ustedes nosotros nosotras ellos ellas ello mi mis tus su "
    "sus nuestro nuestra nuestros nuestras suyo suya eso esto ese esa esos esas estos estas aquel aquella quien quienes cual cuales "
    "cuanto cuanta cuantos cuantas donde adonde alguien nadie otro otra otros otras algun alguna algunos algunas ningun "
    "ninguna cualquier qualquer quaisquer another other others each every some any all none both either neither few "
    "many much several such same own").split()
_VERBS = (
    "is are was were be been being am do does did done have has had having can could would shall should may might "
    "must let need get got give given see seen know want bring ask call send pay come take make check choose remember "
    "note use visit write read open closed ser sido sendo e es son somos sou soy sao era eram eran foi foram fue fueron "
    "fui estar estou estoy esta estan estao estamos estava estaba ter tem tenho temos tinha tener tiene tienen tengo tenemos haver ha "
    "hay havia haver havera habra pode podem posso podemos poder puede pueden puedo podemos deve devem debe deben quer quero "
    "queremos quiere quiero vai vao vou vamos ir va van voy sei sabe sabemos sigue segue seguem fica ficam custa custam "
    "cuesta cuestan inclui incluem incluye incluyen comeca comecam empieza empiezan termina abre abrem abrimos abren traga "
    "tragam trae traiga traigan lembre lembrem recuerda recuerde recuerden fale falem habla hable envie enviem manda mande mandem "
    "envia veja vejam vea vean mira confira confirme confirmo confirma confirmado confirmada confirmed confirmados reserve "
    "reserva reservas agende agendado agendada pague paguem paga acesse acesen entre entra venha venham ven venga preencha escolha escolher "
    "encontrei encontramos encontre consegui conseguimos verifiquei verifique consultei busquei procurei found checked aguarde "
    "espere wait avise aviso avisamos informe informo informamos lamento lamentamos peco pido desculpe desculpa perdon perdao "
    "sorry caso claro certo ok okay perfeito perfecto perfect otimo great legal pronto listo listo").split()
_COURTESIES = (
    "hi hello hey oi ola opa hola bom boa bons boas buen buena buenos buenas good dia dias tarde tardes noite noites noche "
    "noches morning afternoon evening night obrigado obrigada obrigados gracias thanks thank welcome bem vindo bienvenido "
    "abraco abracos saludos regards att").split()
_WHAT_A_BUSINESS_NAMES = (
    "valor valores value values preco precos precio precios price prices taxa taxas fee fees total totais custo cost costs "
    "aula aulas class classes clase clases turma turmas grupo grupos group groups curso cursos course courses oficina oficinas "
    "taller talleres workshop workshops horario horarios schedule hora horas hour hours time times data datas date dates fecha fechas "
    "sala salas room rooms local lugar place address endereco direccion link links site aluno alunos aluna alunas "
    "alumno alumnos student students cliente clientes client customer customers matricula inscricao inscripcion enrollment "
    "pagamento pagamentos pago pagos payment payments mensalidade parcela parcelas vaga vagas cupo cupos seat seats spot spots "
    "evento eventos event events servico servicos servicio servicios service services produto produtos producto productos product "
    "products pedido pedidos order orders semana semanas week weeks mes meses month months ano anos year years telefone phone "
    "email mail mensagem mensaje message lista list opcao opcoes opcion opciones option options informacao informacoes "
    "informacion information detalhe detalhes detalles details material materiais materiales materials "
    "reply response resposta respuesta judge result results resultado resultados tool tools ferramenta herramienta frase sentence claim "
    "primeira primeiro primera primer first segunda second ultima ultimo last proxima proximo next nova novo new nueva nuevo").split()

# What an answer of a business often opens with, and a critique that quotes the answer too.
_OPENS_AN_ANSWER = (
    "resta restam falta faltam sobra sobram restante vence vencem venceu acaba acabam chega chegam sai saem cabe cabem existe existem acontece "
    "acontecem dura duram valem atende atendemos funciona funcionamos trabalhamos aceitamos parcelamos cobramos oferecemos recebemos precisamos "
    "preciso confirmamos marcamos recebi enviei mandei marquei agendei reservei registrei anotei cancelei alterei mudei criei fiz achei confirmei "
    "entendi entendido combinado marcado marcada reservado cancelado cancelada alterado enviado enviada recebido aberto aberta fechado "
    "disponivel disponiveis esgotado esgotada chegue ligue responda escreva clique digite correto exato prazo vencimento desconto cupom boleto "
    "cartao pix whatsapp saldo reuniao reunioes compromisso compromissos lembrete tarefa tarefas quantidade "
    "queda quedan faltan sobran vencen funcionan aceptamos trabajamos ofrecemos existen duran caben necesito necesitamos anote "
    "cancele disponible disponibles agotado llame escriba correcto exacto plazo descuento cupon recordatorio tarea tareas cita "
    "citas reunion reuniones cantidad recibido "
    "remaining remain remains starts ends runs lasts closes includes added booked scheduled reserved created updated cancelled canceled sent noted "
    "available deadline discount coupon due reminder reminders appointment appointments meeting meetings task tasks understood correct "
    "exactly certainly definitely absolutely minimum maximum").split()

#: The words a capital makes no name of.
NOT_A_NAME = (WORDS_OF_VALUES | TITLES).union(
    _ARTICLES_AND_PREPOSITIONS, _CONJUNCTIONS_AND_ADVERBS, _PRONOUNS_AND_DETERMINERS, _VERBS, _COURTESIES,
    _WHAT_A_BUSINESS_NAMES, _OPENS_AN_ANSWER)
