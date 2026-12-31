"""The words a short notice is made of, and that call nobody by name. Internal.

"Lembrete", "Reunião", "Entregue", "Pessoal": each may open a message with its capital, and none of them is
what a person is called. :mod:`cogno_soma.reply.addressee` reads a capital on any OTHER word as a name it does
not know. So a word that is missing here costs one question, and a word that somebody is called by would show
a message to the wrong person: "Leia", "Caio" and "Vera" stay out, whatever else they mean. What a word ends with says
nothing: "Conceiição" and "Isavel" are names, and end as "informação" and "nível" do.

Three classes, by how much of a name a word may be:

* :data:`ORDINARY`, and the long adverbs of :func:`is_nobodys`: nobody is called by it, whatever its first letter and
  wherever it stands;
* :data:`OF_A_SENTENCE`: a verb, a little word or a thing that somebody may be called by ("Marque", "Uma",
  "Campos"). It is the word inside a sentence and where one opens and goes on; alone, or with a capital anywhere
  else, it may be a name;
* :data:`NAMES_TOO`: a first name, and with a capital it may be one anywhere.

LANGUAGE data, in Portuguese, English and Spanish, lower case and without accents.
"""

from __future__ import annotations

import re

from cogno_soma.reply._name_words import NOT_A_NAME
from cogno_soma.reply.same_text import _COURTESY, _EVERYBODY

__all__ = ["CALLS", "GREETS", "GREETS_ON", "LETTERED", "NAMES_TOO", "OF_A_SENTENCE", "ORDINARY", "PARTICLES", "ROLES",
           "SURNAMES", "is_nobodys"]

#: What stands inside a name, and is none by itself.
PARTICLES = frozenset("de da do das dos e del di du van von y".split())

#: What opens a greeting, a thank-you or a closing. The name of whom it is for comes right after.
GREETS = frozenset((
    "ola oi opa hola hello hi hey bom boa bons boas buen buena buenos buenas good prezado prezada "
    "prezados prezadas caro cara caros caras querido querida queridos queridas estimado estimada "
    "estimados estimadas dear obrigado obrigada obrigados obrigadas grato grata gratos gracias thanks "
    "thank valeu tchau abraco abracos beijo beijos att atte agradecida alo oie ei atenciosamente "
    "cordialmente saudacoes saludos regards parabens desculpe desculpa sorry welcome bem").split())
#: What goes on with one of those, and opens none: "bom DIA", "thank YOU".
GREETS_ON = GREETS | frozenset(
    "dia dias tarde tardes noite noites noche noches morning afternoon evening you vindo vinda vindos "
    "vindas".split())

#: What a letter comes after, as the name of a thing: "turma B", "sala A".
LETTERED = frozenset((
    "turma turmas sala salas bloco blocos ala alas opcao opcoes letra letras classe classes grupo grupos "
    "modulo nivel plano tipo serie ano parte anexo fase etapa lote quadra setor predio andar unidade "
    "nota notas conceito conceitos questao questoes item itens alternativa alternativas prova provas portao "
    "fila linha rota mesa vaga casa apto ponto vitamina tamanho categoria entrada cadeira assento coluna tabela "
    "class room rooms block group groups section level type part annex question gate table seat aula grado").split())

#: What people are called by their work or their place, with no name in it.
ROLES = frozenset((
    "professores professoras docente docentes discente discentes aluno aluna alunos alunas estudante "
    "estudantes student students teachers alumno alumna alumnos cliente clientes client clients customer "
    "customers paciente pacientes patient patients responsavel responsaveis coordenador coordenadora "
    "coordenadores secretario secretarios diretor diretora diretores gerente gerentes supervisor "
    "supervisora supervisores assistente assistentes atendente atendentes recepcionista recepcionistas "
    "vendedor vendedora vendedores dentista dentistas tecnico tecnica tecnicos instrutor instrutora "
    "instrutores monitor monitora monitores tutor tutora tutores medico medica medicos enfermeiro "
    "enfermeira motorista coordinator director manager managers assistant assistants colega colegas "
    "colleague colleagues usuario usuarios fornecedor fornecedores candidato candidatos convidado convidados "
    "funcionario funcionaria funcionarios funcionarias servidor servidores representante representantes "
    "visitante visitantes voluntario voluntarios participante participantes especialista especialistas "
    "visitor visitors parent parents padres advogado advogada advogados atleta atletas bolsista bolsistas bombeiro "
    "bombeiros chefe chefes coach costureira crianca criancas dependente dependentes doador doadores dono donos "
    "eletricista encanador estudiante estudiantes guarda inquilino inquilinos jogador jogadores leitor leitores lider "
    "lideres madrinha madrinhas maestra maestras maestro maestros mensageiro merendeira merendeiras morador moradores "
    "motoboy motoristas nurse nurses padrinho padrinhos pedreiro pintor player players psicologa psicologo titular "
    "titulares vecino vecinos veterinario vigia vigias vizinho vizinhos volunteer volunteers zelador "
    "zeladores").split())

#: What anybody is called by, and not by their work.
CALLS = frozenset((
    "turmas equipes times grupos amigo amiga pais familias teams staff friend equipo companero companera "
    "companeros companeras moca moco menina menino rapaz povo comunidade escola ambos").split())
_ANNOUNCES = (
    "lembretes lembrando lembramos comunicado comunicados comunicamos comunico informes avisos convite "
    "convites convocacao nota notas obs observacao observacoes ps assunto ref referente reminders notices "
    "urgent recordatorio atencion novidade novidades passando passo solicito solicitamos solicita "
    "solicitar pedimos pedir preciso precisamos precisa precisam gostaria gostariamos poderia poderiam "
    "favor gentileza devido agradeco agradecemos espero esperamos aguardo aguardamos venho vimos falta "
    "faltam faltou teremos houve chegou chegaram mudou mudaram acabou kindly necesito necesitamos "
    "agradezco quisiera podria podrian feliz recesso sucesso otima excelente "
    "tranquilo tranquila congratulations").split()
_ASKS = (
    "faca facam entregue entreguem compareca comparecam finalize finalizem conclua concluam encerre "
    "encerrem publique publiquem registre registrem atualize atualizem organize organizem separe separem "
    "prepare preparem providencie providenciem responda respondam retorne retornem ligue liguem "
    "evite evitem assine assinem revise revisem corrija corrijam inclua incluam retire retirem "
    "consulte consultem peca pecam solicite solicitem comunique comuniquem encaminhe encaminhem reenvie "
    "reenviem anote anotem participe participem ajude ajudem mantenha mantenham deixe deixem pegue peguem "
    "coloque coloquem fique fiquem chegue cheguem volte voltem feche fechem abra abram passe passem "
    "lancem fazer lancar enviar entregar confirmar verificar avisar finalizar concluir publicar registrar "
    "atualizar organizar preparar providenciar responder retornar marcar agendar cancelar remarcar "
    "assinar revisar corrigir incluir buscar consultar comunicar informar participar pagar pegar submit "
    "finish complete update review sign return attend join make haga confirmem avisem verifiquem leve "
    "levem cancele preencham acessem clique cliquem baixe baixem imprima imprimam agendem busque busquem "
    "compre aproveite aproveitem retirar esqueca esquecam esquecer lembrar levar trazer mandar ligar "
    "chegar entrar sair voltar vir").split()
_SAYS = (
    "conto contamos lembro reforco reforcamos envio enviamos entregamos recebi recebemos receberam "
    "comecou terminou acaba passou passaram passa serao teve tivemos houveram faz fazem fez fizemos "
    "fiz deixo deixamos marcamos remarcamos cancelamos cancelou agendamos combinamos combinei ficou "
    "ficaram consegue conseguem poderemos queria sabem soube viemos vence vencem venceu comprou compraram "
    "vendeu disse disseram falei falamos conversei conversamos pedi pediram fechamos aproveito sugiro "
    "sugerimos proponho confirmamos respondeu responderam pediu avisou informou").split()


def _with_plurals(words: str) -> "frozenset[str]":
    """The words, and what more than one is called in Portuguese and Spanish: "cartao, cartoes", "setor, setores"."""
    ends = (("ao", "oes"), ("m", "ns"), ("l", "is"), ("r", "res"), ("z", "zes"), ("s", "ses"), ("n", "nes"), ("", "s"))
    return frozenset(words.split()).union(
        next(word[:len(word) - len(one)] + more for one, more in ends if word.endswith(one)) for word in words.split())


def _forms(roots: str, endings: str) -> "frozenset[str]":
    return frozenset(root + ending for root in roots.split() for ending in endings.split())


#: The things a notice is about, and how they are.
_THINGS = _with_plurals(
    "aberto abertura academia acao acerto acervo acesso acordo acucar adesivo administracao adubo advogado "
    "aeroporto agasalho agenda agua ajuda ajuste alarme alerta alimentacao alimento almoco alteracao "
    "alternativa aluguel amarelo ambiente ambulancia amostra analise andaime aniversario antecedencia antena "
    "anterior anual anuncio aparelho api aplicativo apoio apostila app appointment aprendizado apresentacao "
    "aprovacao area argila armario arquivo arroz arte artigo assembleia assento assinatura assistencia "
    "associacao ata atestado atleta atraso atual atualizacao audiencia audio aula ausencia ausente autorizacao "
    "auxilio avaliacao avenida avental aviao backup bagagem bairro baixo balao balcao banco bandeira banheiro "
    "barato barraca barulho base bateria batizado bebedouro bebida beneficio bercario biblioteca bicicleta "
    "bilhete bimestral bimestre biologia biscoito bloqueio blusa boca boletim boleto bolo bolsa bolsista "
    "bombeiro boneca bonito bonus borracha bota botao br braco brigada brinde brinquedo buffet buraco cabelo "
    "cachorro cadastro cadeado cadeira caderneta caderno cafe caixa calca calcada calendario calor cama camada "
    "camarote camera caminhao camisa camiseta campanha campeonato canal caneta cano cantina canto capa "
    "capacete capacitacao capitulo cardapio carga cargo carnaval carne carona carregador carrinho carta cartao "
    "cartaz carteira carteirinha cartolina cartorio casaco casamento catalogo categoria catraca causa cedula "
    "celular cenario centena central centro cep cereal certidao certificado cerveja cesta chamado chao chapeu "
    "chave chaveiro chefe chefia chegada cheio cheque chocolate chuva ciclo cidade cinema cinto cinza cirurgia "
    "classificacao classroom clausula cliente clima clinica cnpj cobertor cobertura cobranca codigo cofre "
    "coisa cola colchao colegio coleira coleta colher coluna combustivel comemoracao comentario comercio "
    "comissao companhia complemento componente composteira compra comprimido compromisso comprovante "
    "computador comum concerto conclusao concurso condicao condominio conexao conferencia confirmacao "
    "confraternizacao congelador congresso conselho consulta consultorio conta contador contato conteudo "
    "contrato contribuicao controle convenio conversa convidado convite coordenacao copia copos coracao cordao "
    "corpo correio correspondencia corrida costureira cotacao cozinha cpf cracha crachas creche credito "
    "crianca cronograma cuidado culto cultura cupom curativo curriculo curto dado danca deadline debate "
    "decisao declaracao defeito degrau deliveries delivery demanda dente dentista dependente deposito desconto "
    "descricao desenho desfile despesa destino devolucao dezena diagnostico dica diferente dificil digital "
    "dinamica dinheiro diploma direcao direito direto diretoria disciplina distribuicao divulgacao dj doacao "
    "doador doce document doenca domicilio dono dose drive duplo duracao duvida edital educacao efeito "
    "eletricista eletronico elevador elogio embarque ementa emergencia emprego empresa emprestimo encanador "
    "encomenda encontro endereco enderecos enem energia engano ensino entorno entrada entrega "
    "entrevista entulho envelope envios epidemia equipe erro escada escala escolar escolas escova escrita "
    "escritorio escuro espaco espanhol especial especifico esporte esquina estacao estadual estagio estante "
    "esteira estilo estojo estoque estreito estrutura estudo etica etiqueta eua evolucao exam exame exams "
    "exato excel excesso excursao exemplo exercicio expediente experiencia explicacao exposicao extintor extra "
    "extrato facebook faceis facil faixa falha faltas fantasia farinha farmacia fato fatura febre fechadura "
    "federal feijao feio feira feriado ferias ferramenta festa fi ficha figurino fila filme filosofia "
    "financeiro fio fiscal fisica fisioterapia fita flauta fogao fogo folder folga folha folheto fone forca "
    "formacao formato formatura formulario forno foto fraco fraldas frango frente frequencia frete frio funcao "
    "fundamental fundo furadeira furto futebol futsal gabarito galpao garantia garcom garrafa gas gasto gato "
    "gaveta geladeira gelado gelo geografia gerador geral gerencia gesso gestao ginasio ginastica gincana "
    "google gorjeta grade grafico gramado gratis grave greve guarda guarita guia habito halter hd hidrante "
    "higiene hino historia historico homework horta hospedagem hospital hotel html ia id idade ideia "
    "identificacao igreja imposto impressao impressora imprevisto incendio indicacao indice individual "
    "infantil ingles ingresso inquilino inspecao inss instagram instalacao instrucao integracao integral "
    "inteira inteiro interesse internacao internet intervalo introducao inventario inverno item jaleco janela "
    "jantar jardim jejum jogador jogo jornal juntas juntos juros justificativa kg km laboratorio lacrado "
    "lado lampada lanche lanterna lapis lapiseira laranja largo lateral laudo lavanderia legenda legume leilao "
    "leitor leitura lembranca lembrancinha lenco lencol lente leve licao licenca licitacao lider ligacao "
    "limite limpeza lingua linha link liquido listas literatura livraria livre livro lixeira lixo localizacao "
    "login logistica loja longo lotacao lousa luva madrinha maior mala mamografia mangueira manha manteiga "
    "manual manutencao mapa maquete maquina maratona marcacao marketing marmita marrom martelo mascara massa "
    "matematica matutino mec mecanico medicacao medida medio meet meeting meia melhor melhoria memoria menor "
    "mensageiro mensal mercadoria merenda merendeira mestrado metade metas mg microfone minimo missa ml mobilia "
    "mochila modelo moeda moletom molhado molho moodle moradia morador motivo moto motoboy motor motorista "
    "mouse movel muda mudanca multa municipal musica nacional natacao necessarias necessarios noiva "
    "noivo nome normal normas nota notebook noticia noturno nucleo numero objetivo objeto obra ocorrencia "
    "oculos oferta oficial oficina oficio oleo olho olimpiada onibus opcional opiniao oracao orcamento ordem "
    "organizacao orgao orientacao origem original orquestra ouvido ouvidoria ovo paciencia pacote padaria "
    "padrao padrinho pagamento pagina painel palavra palco palestra pan pandemia pane panela pano pao papel "
    "parafuso parceria parcial parecer parede parque partes participacao particular passaporte passeata "
    "passeio passo pasta patio pausa pauta pc pdf pe peca pecas pedaco pedagio pedido pedra pedreiro peixe "
    "pendencia pendrive percentual perfil pergunta periodo permissao permitido pertences pesado peso pesquisa "
    "pessoais piano pilha pin pincel pintor pintura piscina piso pista pix pizza placa planilha planos planta "
    "plantao plastico plataforma plazo pneu poda poesia policia pomada ponto pontuacao porcento portal portao "
    "portaria portfolio portugues posicao poste posto pote praca praia prancheta prato prazo predio prefeitura "
    "prejuizo premiacao premio preparacao presenca presente pressa pressao prestacao presunto previsao "
    "primeira primeiro principal privado problema processo procuracao producao professor programa programacao "
    "projeto projetor promocao prontuario proporcao proposta proprio prorrogacao protetor protocolo prova "
    "provador prueba publicacao pulseira qr quadro quarta queda queijo quente questao questionario quimica "
    "quintal quinzenal racao radio raio ralo ramal rampa ranking raro rascunho razao reajuste recados recarga "
    "receita recente recepcao reception recibo reciclagem reclamacao recreio recuperacao recurso redacao rede "
    "reembolso refeicao refeitorio referencia refil reforma refrigerante rega regiao registro regra regua "
    "regular relacao relatorio relogio remarcacao rematricula remedio remessa remetente renda renovacao reparo "
    "repertorio report reposicao request requisito reserva resgate residencia residuo respostas restaurante "
    "resto resumo retomada retorno retrato reuniao reunion revisao revista rg rh risco rj robotica rodada "
    "rodizio rodoviaria rosto rota roteiro rotina roubo roupa roxo rua ruido sabao sabonete saco sacola saida "
    "salao salario saldo salgadinho sanduiche sangue sapato sarau saude sc secao secretaria secretary seguinte "
    "segunda seguranca seguro selecao selo semaforo semanal semente semestral semestre seminario senha sensor "
    "sequencia serie serio servidor sessao setores sexto show sigilo silencio simples simulado sinal sindico "
    "sirene sistema situacao sms sobra sobremesa sociologia sofa software solicitacao solicitud solucao sopa "
    "sorteio sorvete sp submission subsolo substituicao suco sugestao sujeira sujo supermercado supervisao "
    "suporte surto suspensao tabela tablet talao talher tamanho tanque tapete tarea tarefa tarifa task taxi "
    "teatro tecido teclado tecnologia tela telefone telefonema telefones telegram televisao telhado tema "
    "temperatura tempero tempo temporal tenda tenis terapia terceira termo terreno tesoura test testes teto "
    "texto ti tinta titular titulo toalha tomada toner topico torneio torneira torta tosse trabalho traje "
    "trajeto transferencia transporte transtorno travesseiro treino trem trilha trimestral trimestre triplo "
    "troca troco trote tubo turno tutorial tv ultimas ultimos ultrassom uniforme urgencia urgentes url urna "
    "uso usuario uteis utensilio util vacina vaga varanda vaso vazamento veiculo velho venda ventilador vento "
    "verao verba verdura verificacao vermelho versao vespera vespertino vestiario vestibular vestido "
    "veterinario vias viatura video vidro vigia vigilancia vinho virus visita visto vistoria vitamina vitrine "
    "vizinhanca vizinho volume voluntario voo votacao voto voz whatsapp wi wifi word xadrez xarope xerox "
    "youtube zelador zeladoria zoom"
) | _with_plurals(
    "adjunta adjunto almuerzo asiento boleta calificacion cambio ciudad comida computadora cuaderno cuenta "
    "desayuno despacho deuda disculpe disculpen encuentro escuela estudiante evaluacion examen factura feria "
    "firma fotocopiadora funciona gimnasio hemos hoja impresora lapices libro llamada llave llegada lugares "
    "maestra maestro mantenimiento mediodia nuevas nuevos partido pasillo pelicula pendiente permiso persona "
    "plan pregunta proyecto quedan recoja recojan recreo salida salon siguiente taquilla telefono tendremos "
    "tenga tengan tienda trabajo tramite traslado vacaciones vacuna vecino viaje vuelva vuelvan"
) | _forms(
    "adiad administrativ anexad aprovad auditori automatic calcad cancelad chamad coletiv complet concluid "
    "corret definitiv diari enviad errad feit gratuit impress indevid intern liberad limp lotad marcad "
    "obrigatori oitav passad pedagogic pequen perdid proibid psicolog public quebrad rapid recebid remarcad "
    "reservad resolvid setim substitut suspens unic valid vazi", "o a os as")
_IN_ENGLISH = frozenset(word + end for end in ("", "s") for word in (
    "account alarm allergy announcement answer attached attendance award badge bag band bathroom battery board "
    "book box break broken budget building bus cable cafeteria cake calendar canceled cancelled card chair "
    "change charger clinic closure coach computer concert contract copies copy cover delay desk discount "
    "donation door drill drink elevator entrance essay exit families family file fire floor food form forms "
    "front fund game garage gate gym hallway health help history holiday home interview invoice issue jacket "
    "kitchen lab laptop lecture lesson library light lock lot lunch mandatory match medicine minute moved "
    "music needs news noon number nurse offer office package paper parking party passport password pencil "
    "photo picture player police practice printer prize problem project projector question quiz reading ready "
    "receipt rehearsal required rest restroom result resume ride safety salary sale school schools science score "
    "screen sent shift shot signature signed snack solution stairs start store supplies table talk ticket tour "
    "tournament training trip update updated vacation vaccine volunteer water weather website weekend weekly "
    "window winner writing").split()) | frozenset((
    "aren't can't couldn't didn't doesn't don't hasn't haven't isn't shouldn't wasn't weren't won't wouldn't").split())
_HOW = (
    "abaixo aberta abertas abertos able acceso acima acta adiante adjunto afinal again ago agradecemos ah ahead "
    "ai alias almost already also amassada amassado ambos anteontem apesar apetite ar around arrived ascensor "
    "asistir atenta atento atentos atras atrasada atrasado atrasar atraves aun autobus away ayuda back "
    "bastante best better bien big birthday bought breakfast bring brought buy cambiar came cancelo car carne "
    "cerrada cerrado cerramos certinha certinho cheguei child children cidadaos cierran cima cita citas clean "
    "cleaned clock closed coberta coberto cobrir cold comigo comoda comodo compreensao contigo continuacao "
    "contract copia coube cubra cumpleanos daqui dejar dejo delayed delivered demais descanso desde dijeron "
    "dijo dinner direitinho disculpa disponiveis disponivel doente doentes dog drive drove dry earlier eat eh "
    "electrician eletronica embaixo empty en enfim enough ensayo entregues enviamos enviare enviaremos "
    "enviarme envie envio esgotado esgotados esperamos estara estaran estare estarei estaremos estuve estuvo "
    "exceto facultativo faltan fechada fechado felt fim final firmado fix fixed flight forget found full "
    "funciona garden gave good got haga happy hara hare haremos hasta havendo heating hecho hein hem hice "
    "hicieron hizo home hot house houve idem incendio inicio inscripcion inscripciones intentar iras ire iremos "
    "its ja jejuar junina junino kept keys kids kind kitchen late later leak leave left lista livre llamar "
    "llega llegamos llegan llegare llegaron llego llegue lluvia lost made madrugada main manana maos "
    "matriculas maybe "
    "mediante meio melhoras met minima minuto minutos molhada move mucha muchas muchos muita muitas muitos nb "
    "necesita necesitan necessaria necessario new oh okay old olvide olvides online ontem open opened orgaos out "
    "paes paid parado pasar pase pay pedido pendente pendentes people perante perdemos perdon perdone pessoas "
    "pickup pide piden piso plane plumber pm poderei podra podran podras podre podremos possivel pouca poucas "
    "pouco poucos precisarei preparado presencial pretas pretos produtiva produtivo pronta prontos proveito "
    "provisoria provisorio proximas proximos pudieron pudo pueda puedan punto puse puso quarto quedamos quedo "
    "quick quiso ran rapido recordamos recuerdo remoto repair repaired residencial resolvimos returned ropa "
    "rota roto run running sat seat seats seja sejam sell senao sendo sequer seran seras sere seremos serve "
    "served sharp simulacro since sincerely sleep small socorros sold soon sorry sorte sozinha sozinho starts "
    "stay stayed stood supe supo sure tantas tanto tantos tao tarjeta tarjetas temprano tendra tendre terao "
    "terceira terminan thing things thought tienes told took trago train trajo trazer trouxemos truck tuvieron "
    "tuvimos tuvo understood vacunas valer vem vendra vendre ventas vinieron vino visando wait waiting wake "
    "viu walk way wear went wet working worst yet").split()

#: The little words that somebody may be called by, or that are only a name's in another language.
_LITTLE = (
    "al an cara caro cierra con cor dada dar dez dona ela era essa esta estes lavar le les less lo meta mi "
    "nada naquela nele nem nessas nesse nesses nesta neste per pero saida sair sao sem sera sin son ter tera "
    "till uma un una uno us").split()
#: The things that are a surname, or a first name now and then: "Marlene Dias".
SURNAMES = frozenset((
    "alto azul bala best bola cabo cafe campo campos cano canto carro casa casado casas chaves claro corredor "
    "cortina criado cuesta day dever early estrada festa fonte forte gates grande grandes graves guardado guia "
    "hall jardim key lata lavada leite levar mao media mercado mesa mesas metro muro natal nona nono nova novas "
    "novo novos paes parada paredes partida pascoa paso passos pedra peixe pele pessoa pia ponte pontes porta "
    "portas praia preta preto price puerta quadros quintas roda salas sales salgado seco segundo segura sharp "
    "small snow som temer terceiro tirado transito vale velho vento verde vir waters zona").split())

#: The verbs of a notice, by their roots: "aplic" and "aplique", "carreg" and "carregue" are one.
_AR = (
    "abaix abandon acab acalm aceit acert acess ach acion acompanh acord acostum acrescent acumul adapt adi "
    "adiant adicion administr ador adot afast agend agrav aguard ajeit ajud ajust alag aliment aline almoc "
    "alter ameac ampli analis anex anim anot antecip anunci apag apert aplaud apont apost apreci apresent "
    "aprov aproveit aproxim apur armazen arquiv arranj arrast arrecad arrum assegur assin associ assust atest "
    "atir ativ atrapalh atras atualiz aument ausent autoriz avali avanc avis avist baix balanc bast bloque "
    "brilh cadastr calc calcul calibr caminh cancel cans carimb cas caus celebr cham cheir chor circul cit "
    "cobr col colabor combin comec comemor coment compar compartilh compens complement complet complic comport "
    "compr comprov concentr concili concord condicion conect confi confirm congel consert conserv consider "
    "consolid const consult cont contat continu contorn contrat control convers convid coorden copi cort "
    "costur credit cri cuid cultiv custe dat declar decor deix deleg demonstr demor denunci depend deposit "
    "desanim desapont desativ desbloque descans descart desconect desconfi descongel descont desculp desej "
    "desembrulh desenh desmont desocup despej despert destin destrav desvi detalh detect determin dificult "
    "digit digitaliz direcion dispens disponibiliz doa dobr document dur duvid economiz edit efetu elabor "
    "elimin embal embrulh empacot emprest empurr encaix encaminh encant encerr encomend encontr encost encurt "
    "enfeit enfrent engan enquadr enrol ensai ensin entr entreg envi equip err escal escane escap escut esfri "
    "esgot espalh esper esquematiz esquent estacion estimul estipul estour estrag estranh estrei estrutur "
    "estud esvazi exager examin execut expir explor export express extravi facilit fal falt fatur favorec fech "
    "finaliz financi fiscaliz fix forc form formul fotograf frequent fum funcion fund fur ganh gast gerenci "
    "gir gost grampe grav grit guard habilit hidrat higieniz honr hosped ignor ilumin imagin imit impact "
    "implant import impression improvis inaugur incentiv incomod influenci inform inici inov inspir instal "
    "institu integr intercal interdit interess interpret invent isol jant junt lacr lament lanc lanch lav "
    "lembr lev levant liber licenci limit limp list localiz lot lut mand manej manifest mapear matricul melhor "
    "memoriz mencion ministr mistur moderniz molh monitor mont mostr motiv mud mult necessit negoci nome not "
    "numer obedec observ ocult ocup ofert olh oper opin opt orden organiz orient otimiz ous padroniz palestr "
    "parabeniz paralis parcel particip pass passe penaliz pendur pens perdo pergunt pes pesque pesquis ping "
    "planej plant policia pontu post poup precis premi preocup prepar presenci preserv pression prest presum "
    "prioriz priv procede process procur program projet protest protocol providenci pul pulveriz pux quebr "
    "queim question rastre reagend realinh realiz reaproveit reativ rebaix recepcion recicl reclam recomend "
    "recompens reconfirm reconsider record recort recrut recuper recus redirecion reedit reembols reenvi refin "
    "refor reforc reform registr regress regulariz reinici reinstal rejeit rejunt relacion relat relax relembr "
    "remanej remont remuner renome renov reorganiz repar repass repint repost repous represent reprogram "
    "reprov requent requisit reserv resfri resgat respeit ressalt restaur result retard retir retom retorn "
    "reutiliz revel revez revis roub salient segur selecion sent separ silenci simul sinaliz situ sobr solicit "
    "solt solucion som sonh soprar sorte sublinh suj supervision suport suspeit sustent tabel tard telefon "
    "tent termin test tir toler tom torn tost totaliz trabalh tranquiliz transbord transform transit transport "
    "trat trav trein trinc ultrapass us utiliz vacin valid valoriz vari vaz viabiliz viaj vigi vincul visit "
    "vistori visualiz volt vot zer")
_CAR = (
    "apli ata brin bus certifi classifi colo comple comuni criti dedi desembar deslo desmar desta embar "
    "especifi esto exempli expli fabri fi fo identifi indi justifi machu mar masti modifi notifi ofus pes "
    "prati prejudi provo publi qualifi realo recolo refres relo remar repli retifi reto se simplifi sufo to "
    "tran tro unifi verifi")
_GAR = (
    "ale apa carre che desa descarre desli divul empre encarre entre enxer escorre esfre esma interro investi "
    "jo jul la li nave ne obri pa pe pre prolon prorro ras rasgue recarre repa sobrecarre sosse")
_ER = (
    "acolh acontec agradec amanhec anoitec aparec aprend atend bat beb caib ced chov com comet comparec "
    "compreend conced concorr conhec convenc convert corr desc descrev desenvolv dev devolv entend esclarec "
    "escolh escond escrev escurec esquec estabelec estend exced ferv fornec fortalec inscrev met mex morr "
    "obedec ocorr oferec padec parec perceb perd permanec pertenc preench prend pretend proced promet promov "
    "proteg reabastec receb reced recolh reconhec recorr remet remov rend resolv respond romp sofr submet "
    "suced surpreend suspend tem torc varr venc vend")
_IR = (
    "abr admit adquir assist assum ating atribu coincid compart conclu confer confund consegu consist constru "
    "contribu corrig cumpr decid defin demit descobr desist despedi destru diminu dirig discut distribu divid "
    "dorm emit evolu exclu exib exig fing fug garant imprim inclu influ insist instru interfer invest med "
    "obstru omit part ped permit polu possu prefer preven produz proib prossegu reabr reagi reduz refer reflet "
    "repet resid result reun segu serv sorr sub substitu subtra sug suger traduz transfer transmit un vest")
#: What is made with them: "cancelamento", "confirmação", "disponível".
_MADE = (
    _forms(_AR, "acao acoes amento amentos avel aveis") | _forms(_CAR, "cacao cacoes camento camentos cavel caveis")
    | _forms(_GAR, "gacao gacoes gamento gamentos gavel gaveis") | _forms(_ER, "imento imentos ivel iveis")
    | _forms(_IR, "icao icoes imento imentos ivel iveis"))
#: With the endings that no name has…
_VERBS = (
    _forms(_AR, "amos ando ar ou aram ara arao aria ava avam emos ado ada ados adas")
    | _forms(_CAR, "camos cando car cou caram cara carao caria cava cavam quemos cado cada cados cadas")
    | _forms(_GAR, "gamos gando gar gou garam gara garao garia gava gavam guemos gado gada gados gadas")
    | _forms(_ER, "emos endo er eu eram era erao eria iam ido ida idos idas")
    | _forms(_IR, "imos indo ir iu iram ira irao iria iam ido ida idos idas"))
#: …and with the ones of "Marque" and "Leva".
_VERBS_TOO = (
    _forms(_AR, "a am o e em ei") | _forms(_CAR, "ca cam co que quem quei") | _forms(_GAR, "ga gam go gue guem guei")
    | _forms(_ER + " " + _IR, "a am o e em i ia"))
_IRREGULAR = (
    "cai caia caiam caiba caibo cair cairam caiu cobre cobrem confira confiram confiro consiga consigam "
    "consigo coube creio cubro damos dao deem dei demos deram descobre descubra descubro deu devemos devendo "
    "deverao deveria deveriam diga digam direi dissemos disser disseram dissermos diz dizem dizendo dizer "
    "dizia dorme dormem dou durma durmo estando estarao estaremos estaria estavam esteja estejam estejamos "
    "estive estivemos estiver estiverem estivesse estivessem facamos faco farao farei faremos fariam fazendo "
    "fazia faziam feito fiquei fizer fizeram fizerem fizermos fizesse fizeste foge fomos foram fosse fossem "
    "fossemos haja hajam houver iam ido indo ira irao irei iremos iriam leio lemos lendo ler leram lido lidos "
    "meco ouca ouvi ouvir ouviu peco pede pedem perca percam perde perdeu perdi podendo podera poderao poe "
    "poem ponha ponham ponho por possa possam preferimos prefira prefiro pude puder puderem pus queira queiram "
    "querem querendo quis quiser quiseram quiserem quisermos quiseste repita repito sabendo saber saberia "
    "sabia sai saia saiam saiba saibam saindo sairam saiu segue seguindo seguir seguiu sejamos sente sentem "
    "sentiu sera seria seriam serve servem sigam sigo sinta sintam sinto sirva sirvo sobe sobem some somem "
    "soubemos souber soubessem sugira tenha tenham tenhamos teria teriam tiver tiveram tiverem tragamos "
    "transfira transfiro traz trazem trazendo trazia trouxe trouxer trouxeram trouxermos valha valho veio "
    "vejamos vejo vemos vendo venha venham venho ver vier vieram vindo vindos vinha vinham viram virao virem "
    "visto").split()

#: The abstract words of a notice that no verb of the lists makes, and the short adverbs.
_ABSTRACT = _with_plurals(
    "adequacao adesao admissao afirmacao aglomeracao agressao alfabetizacao amamentacao ambientacao anulacao apreensao "
    "articulacao aspiracao atracao atuacao audicao autenticacao automacao averiguacao bonificacao cancao captacao "
    "cessao climatizacao colecao colisao comercializacao competicao composicao compreensao concessao conducao "
    "confeccao configuracao confissao confusao conscientizacao constatacao constituicao construcao contaminacao "
    "contencao contestacao contracao contradicao convencao conversao conviccao convocacao cooperacao corporacao "
    "correcao corrupcao declamacao dedetizacao deducao degustacao deliberacao delimitacao demissao demolicao "
    "denominacao depressao desclassificacao desinfeccao designacao desobstrucao detencao dimensao discriminacao "
    "discussao disposicao dissertacao distincao distracao diversao divisao edicao edificacao efetivacao eleicao "
    "elevacao emissao emocao encenacao equacao erosao erupcao especializacao evacuacao evasao excecao execucao "
    "expansao expedicao experimentacao explosao expressao extensao extincao extracao falsificacao federacao ficcao "
    "filiacao formalizacao formatacao fracao frustracao fundamentacao fusao geracao gestacao graduacao gratificacao "
    "habitacao homologacao hospitalizacao ilusao ilustracao imersao imigracao implementacao imunizacao inclinacao "
    "inclusao incorporacao indenizacao indisposicao infeccao infiltracao inflacao inflamacao infracao injecao "
    "inscricao insercao instituicao intencao interacao interdicao interrupcao intervencao intoxicacao intuicao invasao "
    "irrigacao irritacao isencao legislacao lesao liquidacao locacao locomocao locucao mansao mediacao meditacao "
    "mencao migracao missao mobilizacao moderacao movimentacao multiplicacao musculacao narracao nocao normalizacao "
    "nutricao obstrucao obtencao ocasiao omissao oposicao ornamentacao paginacao pavimentacao pensao perfuracao "
    "perseguicao personalizacao populacao porcao precaucao precipitacao precisao prescricao prevencao privatizacao "
    "procissao profissao progressao projecao propagacao proposicao protecao provisao punicao quitacao reabilitacao "
    "reacao readaptacao readequacao reavaliacao recessao recomposicao reconciliacao reconstrucao recreacao "
    "redistribuicao reducao reeleicao reflexao refrigeracao regulacao regulamentacao reintegracao reivindicacao "
    "rejeicao remissao remocao renegociacao reparticao repreensao reproducao reputacao requisicao rescisao resolucao "
    "respiracao restituicao restricao retencao reversao revolucao rotacao sancao satisfacao saudacao sensacao "
    "sensibilizacao significacao subdivisao submissao subtracao sucessao superacao superlotacao suposicao supressao "
    "tensao terceirizacao titulacao tradicao traducao transacao transcricao transfusao transicao transmissao "
    "tributacao tripulacao uniao urbanizacao vazao vedacao vegetacao ventilacao visao vocacao abastecimento "
    "acampamento aditamento agrupamento alinhamento alojamento alongamento andamento apartamento aperfeicoamento "
    "aquecimento argumento arredondamento aumento bombeamento cabeamento cimento comprometimento comprimento "
    "consentimento credenciamento crescimento cruzamento departamento depoimento descumprimento desdobramento "
    "desligamento deslizamento desmembramento documento elemento emagrecimento empreendimento engajamento "
    "entretenimento entupimento envelhecimento envolvimento escoamento experimento ferimento fomento fracionamento "
    "fragmento impedimento incremento instrumento internamento juramento loteamento mantimento mapeamento medicamento "
    "merecimento momento monumento movimento nivelamento parlamento pavimento policiamento posicionamento "
    "pronunciamento provimento reflorestamento regimento regulamento requerimento ressarcimento restabelecimento "
    "revestimento saneamento segmento sentimento suplemento suprimento surgimento tombamento tormento zoneamento "
    "adversidade afinidade agilidade amabilidade amizade ansiedade antiguidade assiduidade atividade atualidade "
    "autenticidade autoridade brevidade calamidade capacidade casualidade celebridade coletividade comodidade "
    "complexidade comunidade conectividade conformidade contabilidade continuidade cordialidade criatividade "
    "curiosidade densidade desigualdade dificuldade dignidade disponibilidade diversidade durabilidade efetividade "
    "eletricidade elegibilidade enfermidade entidade equidade especialidade espontaneidade estabilidade eternidade "
    "eventualidade exclusividade extremidade facilidade faculdade familiaridade fatalidade fertilidade festividade "
    "fidelidade finalidade flexibilidade formalidade fraternidade funcionalidade generosidade gravidade habilidade "
    "honestidade hospitalidade hostilidade humanidade humildade identidade igualdade imunidade impossibilidade "
    "incapacidade individualidade inferioridade infinidade ingenuidade instabilidade integridade intensidade "
    "intimidade irmandade irregularidade lealdade legalidade legitimidade localidade longevidade luminosidade "
    "maioridade maldade maternidade maturidade mensalidade mobilidade modalidade modernidade moralidade mortalidade "
    "mocidade municipalidade nacionalidade naturalidade necessidade normalidade obesidade objetividade obrigatoriedade "
    "oportunidade originalidade paternidade particularidade penalidade periodicidade personalidade pontualidade "
    "popularidade possibilidade potencialidade praticidade privacidade prioridade probabilidade produtividade "
    "profundidade propriedade prosperidade proximidade publicidade qualidade quantidade raridade realidade "
    "reciprocidade regularidade rentabilidade responsabilidade rivalidade seguridade sensibilidade serenidade "
    "seriedade severidade simplicidade sinceridade singularidade sociedade solidariedade superioridade "
    "sustentabilidade tempestade titularidade totalidade tranquilidade umidade unanimidade unidade uniformidade "
    "universidade utilidade validade vaidade variedade velocidade verdade versatilidade viabilidade visibilidade "
    "vitalidade vontade vulnerabilidade abordagem aparelhagem aprendizagem arbitragem armazenagem barragem blindagem "
    "bobagem calibragem carruagem colagem contagem coragem cronometragem decolagem desvantagem dosagem drenagem "
    "dublagem embalagem embreagem enfermagem engrenagem estiagem ferragem filmagem folhagem garagem homenagem imagem "
    "jardinagem lavagem linguagem listagem maquiagem marcenagem massagem mensagem metragem modelagem montagem paisagem "
    "passagem pastagem percentagem personagem pesagem porcentagem postagem quilometragem raspagem regulagem reportagem "
    "sabotagem secagem soldagem sondagem tatuagem tiragem triagem usinagem vantagem viagem voltagem acessivel "
    "agradavel automovel compativel compreensivel confortavel contabeis contabil desagradavel desconfortavel elegivel "
    "flexivel horrivel ilegivel imovel impossivel imprescindivel imperdivel impecavel improvavel inadiavel inaceitavel "
    "inacreditavel incansavel incompativel incrivel indispensavel indisponivel inesquecivel inevitavel inflamavel "
    "inflexivel insuportavel insubstituivel intransferivel invisivel irresponsavel legivel memoravel nivel perecivel "
    "possivel potavel previsivel provavel razoavel reajustavel reversivel saudavel sensivel suscetivel terrivel viavel "
    "visivel vulneravel abundancia adolescencia advertencia agencia aparencia carencia ciencia circunstancia coerencia "
    "coincidencia competencia concorrencia concordancia consciencia consequencia consistencia convivencia decorrencia "
    "deficiencia dependencia desistencia diferenca diligencia discordancia distancia divergencia docencia eficiencia "
    "elegancia equivalencia essencia estancia evidencia excelencia exigencia existencia falencia importancia "
    "incidencia independencia infancia instancia insistencia insuficiencia inteligencia interferencia intolerancia "
    "jurisprudencia negligencia obediencia permanencia persistencia potencia preferencia presidencia procedencia "
    "regencia relevancia resistencia substancia tendencia tolerancia transparencia turbulencia vigencia violencia "
    "abismo alcoolismo analfabetismo ativismo atletismo automobilismo batismo catolicismo ciclismo empreendedorismo "
    "escotismo jornalismo mecanismo metabolismo organismo otimismo pessimismo racismo sismo tabagismo traumatismo "
    "turismo urbanismo vandalismo analista artista ativista atacadista balconista baterista cambista capista ciclista "
    "cientista colunista contista cronista desenhista diarista economista esportista esteticista estilista florista "
    "frentista futebolista guitarrista humorista jornalista jurista lojista manobrista maquinista massagista "
    "motociclista nutricionista organista palestrista paisagista pianista plantonista projetista protagonista "
    "radialista roteirista skatista socorrista taxista telefonista tenista turista velocista violinista violonista "
    "vista provincia"
) | _forms(
    "academic acustic aerobic alergic alfabetic analitic aromatic artistic atletic autentic basic biologic burocratic "
    "cardiac catolic ceramic cientific cirurgic civic classic climatic clinic comic cosmetic cronic critic cronologic "
    "democratic demografic diabetic diagnostic didatic dietetic domestic dramatic drastic ecologic economic elastic "
    "eletric eletronic energetic epidemic especific esporadic estatic estatistic estetic estrategic etic etnic exotic "
    "farmaceutic fisic fotografic genetic generic geografic geometric gramatic grafic hidraulic historic holistic "
    "identic informatic ironic juridic linguistic logic logistic ludic magic magnetic mecanic medic metalic metodic "
    "metodologic metric mitic nautic neurologic numeric odontologic oftalmologic olimpic optic organic ortografic "
    "ortopedic otic panic panoramic patriotic pediatric periodic periferic plastic poetic polemic politic pratic "
    "problematic psicologic psiquiatric quimic robotic romantic rustic simbolic simpatic sintetic sistematic tatic "
    "tecnic tecnologic telefonic tematic teoric terapeutic termic tipic topic toxic trafic tragic turistic urologic "
    "afetiv afirmativ alternativ aperitiv aplicativ associativ ativ atrativ avaliativ comemorativ comparativ "
    "competitiv conclusiv consecutiv construtiv consultiv cooperativ corretiv corrosiv criativ cultiv cumulativ "
    "curativ decisiv decorativ deliberativ demonstrativ descritiv digestiv dispositiv distintiv educativ efetiv eletiv "
    "esportiv estimativ evasiv excessiv exclusiv executiv expansiv expectativ explicativ explosiv expressiv extensiv "
    "festiv figurativ formativ imperativ impulsiv inativ incentiv inclusiv indicativ informativ iniciativ inofensiv "
    "instrutiv intensiv interativ investigativ judicativ justificativ legislativ lucrativ motiv narrativ nativ negativ "
    "nociv normativ nutritiv objetiv ofensiv operativ ostensiv paliativ participativ passiv perspectiv positiv "
    "preparativ prerrogativ preventiv produtiv progressiv proibitiv qualitativ quantitativ reativ recreativ reflexiv "
    "relativ remissiv repetitiv representativ respectiv restritiv retroativ rotativ seletiv significativ subjetiv "
    "sucessiv sugestiv suspensiv tentativ", "o a os as") | frozenset((
    "altamente anualmente bravamente brevemente calmamente cegamente claramente docemente duramente exatamente "
    "facilmente fatalmente fielmente firmemente fortemente friamente gravemente igualmente juntamente justamente "
    "lealmente legalmente lentamente levemente livremente localmente meramente moralmente mutuamente novamente "
    "plenamente puramente raramente seriamente suavemente totalmente unicamente usualmente vagamente vitalmente "
    "vocalmente").split())

#: Words that are a first name too: "em março" is a month, and "Marco" somebody; "nessa semana" is this week,
#: and "Nessa" is Vanessa. In lower case each may be one too, where the text writes with no capitals.
NAMES_TOO = frozenset((
    "abram abril ali alla alli analisa anunciacao anunciada any aparecida aparecido april august bebe bienvenido "
    "cole dado del dessa di dias diez domingo domingos don du edita edite evita ilma ilmo iluminada iluminado "
    "ira iria january judge julio july june junio lance lida lluvia manda march marco may mayo mira monte nega "
    "nego nela nessa perfecto remedios su sunday tal tome trae van visitacao viva vivi von well will").split())

#: The words nobody is called by, whatever their first letter. The titles and the particles are in NOT_A_NAME.
ORDINARY = (NOT_A_NAME | GREETS_ON | ROLES | _EVERYBODY | _COURTESY).union(
    CALLS, LETTERED, _ANNOUNCES, _ASKS, _SAYS, _VERBS, _MADE, _ABSTRACT, _THINGS, _HOW,
    _IN_ENGLISH) - NAMES_TOO.union(_LITTLE, SURNAMES)

#: The words of a sentence. Of a verb nobody reads every form, and "Marque" is somebody too: so none of them is
#: read as the word where a name would stand.
OF_A_SENTENCE = _VERBS_TOO.union(_LITTLE, SURNAMES, _IRREGULAR) - NAMES_TOO - ORDINARY

#: The adverbs are too many to list, and no name ends so after six letters. The short ones are listed: "Clemente" is
#: somebody, and so may be who writes it wrong.
_ADVERB_RE = re.compile(r"\w{6,}mente")


def is_nobodys(low: str) -> bool:
    """Is the word nobody's name, wherever it stands? ``low`` is folded."""
    return low in ORDINARY or _ADVERB_RE.fullmatch(low) is not None
