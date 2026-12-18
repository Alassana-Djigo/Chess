# Auditoria do repositório (Fase 0)

Estado analisado: branch `main`, 9 commits, ~490 linhas de Python em 5 apps Django.
Verificado com o código a correr: o projecto arranca, as migrações estavam em dia com os
models e `manage.py check` não reportava problemas.

## 1. Segurança

| # | Problema | Gravidade | Estado |
| - | -------- | --------- | ------ |
| S1 | Uma palavra-passe real de PostgreSQL foi commitada em `.env.example` (commit `feacd56`) e só substituída no commit `9626ed3`. **Continua visível no histórico do repositório público.** | Alta | Acção do autor: confirmar que essa palavra-passe foi mudada em todos os sítios onde foi usada. Apagar o ficheiro não adianta, porque o histórico é público. |

Reescrever o histórico (`git filter-repo`) é opcional e só esconde o rasto: a palavra-passe
deve ser considerada comprometida de qualquer forma. O `.env` real nunca foi commitado.

## 2. Bugs (corrigidos na Fase 0)

| # | Problema | Correcção |
| - | -------- | --------- |
| B1 | `HistoryRatingAdmin.search_fields = ['player', 'rating']`: pesquisar no admin dava `FieldError` (uma FK não aceita `icontains`). | `['player__name', 'player__id_fide']`. Teste de regressão incluído. |
| B2 | `TournamentAdmin.list_filter = ['name', ...]`: filtrar por nome gera um filtro com um valor por torneio. | `['formate', 'start_date']`. |

## 3. Higiene (corrigida na Fase 0)

| # | Problema | Correcção |
| - | -------- | --------- |
| H1 | Dois ficheiros de dependências: `requeirements.txt` (com gralha, o completo, com `requests`) e `requirements.txt` (incompleto). | Um só `requirements.txt` completo, mais `requirements-dev.txt`. |
| H2 | `.gitignore` com barras invertidas e quase vazio. | Reescrito (Python, Django, segredos, editores, dados locais). |
| H3 | README vazio. | README com arranque, qualidade, roadmap e fontes de dados. |
| H4 | `ALLOWED_HOSTS = []` fixo: impossível fazer deploy sem editar código. | `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS` vêm do ambiente. |
| H5 | `.env.example` com `SECRET_KEY=123` e utilizador de uma máquina pessoal. | Valores de exemplo seguros, alinhados com o `docker-compose.yml`. |
| H6 | Sem testes, sem CI, sem lint, sem ambiente reprodutível. | Testes, ruff, GitHub Actions e `docker-compose.yml`. |

## 4. Desenho dos models (decisões para a Fase 1)

Não alterei estes pontos na Fase 0 de propósito: mudam a estrutura da base de dados e devem
ser decididos em conjunto. Como só existe a migração `0001` por app, **agora é o momento
mais barato para os corrigir**.

| # | Problema | Porque importa | Proposta |
| - | -------- | -------------- | -------- |
| M1 | `Jogador.date_birth` é um `DateField` obrigatório. | A lista da FIDE traz só o ano de nascimento: importar obrigaria a inventar dias e meses. | `birth_year` (inteiro, opcional). |
| M2 | `federation` com 80 caracteres. | A FIDE usa códigos de 3 letras. | Guardar o código; o nome do país vem de uma tabela. |
| M3 | Um só campo `title`. | A FIDE tem título aberto e título feminino separados; um GM pode ser também WGM. | `title` e `women_title`. |
| M4 | Nomes misturados: `Jogador` (PT) com `Match`, `Tournament` (EN); `formate`, `local`, `Rhythm`. | Confunde quem lê e quem escreve a API. | `Player`, `format`, `venue`, `TimeControl`. |
| M5 | Não há onde guardar contas de Lichess ou Chess.com. | É o núcleo do produto: o mesmo jogador tem várias identidades. | Modelo `PlayerAccount(player, plataforma, username, id_externo)`. |
| M6 | `HistoryRating` sem `source` nem restrição de unicidade. | Rating FIDE, Lichess e Chess.com são escalas diferentes: sem `source` um gráfico mistura-as. Sem unicidade, reimportar duplica linhas. | Campo `source` e `unique(player, source, time_control, rating_date)`. |
| M7 | `Match` sem lances (PGN), abertura, ratings no momento da partida, ronda, mesa, estado nem origem. | Sem isto não há estatísticas, tempo real nem forma de evitar duplicados ao importar. | `pgn`, `eco`, `white_elo`, `black_elo`, `round`, `status`, `source` + `external_id` (único). |
| M8 | `outcome` não tem "em curso". | O tempo real precisa de `*`. | Acrescentar `*` ou um campo `status`. |
| M9 | Só 4 ritmos (`B`, `R`, `C`, `BL`), data sem hora. | Um 3+2 e um 5+0 são ambos "blitz", e a ordem das partidas no dia perde-se. | Guardar base e incremento, e data e hora de início. |
| M10 | `Tournament` sem origem, rondas, estado, `end_date` opcional. | Torneios em curso ainda não têm data de fim. | `source`/`external_id`, `status`, `end_date` opcional. |
| M11 | Sem `CheckConstraint` (branco diferente de preto) nem índices. | Dados inválidos entram; consultas por data e jogador ficam lentas. | Constraint e índices em `date`, `tournament`, `player`. |
| M12 | `name` com 50 caracteres. | Curto para nomes completos. | 100 ou mais. |

## 5. O que fica para depois

- Comando `import_fide_players`: hoje é um esqueleto que só escreve uma mensagem. Implementa-se
  na Fase 1, depois de fechar M1 a M3.
- Django REST Framework, Celery, Redis, Channels e o front-end: Fases 1 a 3.

## 6. Resolução (Fase 1, passo 1)

| # | Estado | O que foi feito |
| - | ------ | --------------- |
| M1 | Feito | `birth_year` opcional, validado entre 1900 e 2100. |
| M2 | Parcial | `federation` guarda o código de 3 letras, validado. A tabela com os nomes dos países fica para mais tarde. |
| M3 | Feito | `title` e `women_title`; vazio significa sem título. |
| M4 | Feito | `Player`, `fide_id`, `format`, `venue`, `TimeCategory`. |
| M5 | Feito | `PlayerAccount` (plataforma + username, único sem distinguir maiúsculas de minúsculas). |
| M6 | Feito | `HistoryRating.source` e unicidade por (jogador, origem, categoria, data). |
| M7 | Feito | `pgn`, `eco`, `opening`, `white_elo`, `black_elo`, `round`, `board`, `source` e `external_id` (único por origem). |
| M8 | Feito | `outcome` aceita `*` (em curso), que passa a ser o valor por defeito. |
| M9 | Feito | `time_base` e `time_increment` (segundos) mais `time_category`; `date` e `started_at`. |
| M10 | Feito | `Tournament` com `source`, `external_id`, `status`, `rounds` e `end_date` opcional. |
| M11 | Feito | Constraints (jogadores diferentes, fim não anterior ao início) e índices por data e jogador. |
| M12 | Feito | `name` com 150 caracteres. |

Notas:

- `Tournament.prize` passou a ser opcional (desconhecido é diferente de zero) e não regista a moeda.
- `Match.location` passou a `Match.venue` e já não aceita NULL.
- `core.timecontrol.categorize_time_control` classifica um relógio pela convenção da Lichess
  (duração estimada = base + 40 x incremento; limites de 180, 480 e 1500 segundos). A Chess.com e a
  FIDE traçam as fronteiras de forma diferente, por isso os importadores devem preferir a
  categoria que a própria fonte indica.
- Corrigido o plural no admin ("Matchs" passa a "Matches").

## 7. Resolução (Fase 1, passo 2)

O comando `import_fide_players` deixou de ser um esqueleto. Lê a lista mensal da FIDE (ZIP ou XML,
descarregada ou local) e grava os jogadores (`fide_id`, nome, federação, ano de nascimento e
títulos) e os ratings clássico, rápido e blitz em `HistoryRating`, com origem `fide`.

- Leitura em fluxo: a memória não cresce com o tamanho do ficheiro (cerca de 70 MB num teste
  sintético com 300 000 jogadores).
- Repetível: correr duas vezes com os mesmos dados não cria nada de novo.
- Os campos `sex` e `flag` (inactivo) da FIDE não são guardados, porque o modelo ainda não tem
  onde os pôr.
- O mês da lista não vem dentro do ficheiro: usa-se `--period` ou o mês actual.

## 8. Resolução (Fase 1, passo 3)

O comando `sync_lichess` liga uma conta da Lichess a um jogador (por FIDE ID, por id da base de
dados, pelo FIDE ID que o utilizador publicou na Lichess, ou criando o jogador) e importa os
ratings e as partidas recentes.

- Os adversários que ainda não existem na base ficam como jogadores mínimos (nome igual ao
  utilizador da Lichess) com a respectiva conta, para se poderem juntar a uma pessoa real mais tarde.
- Só entram partidas classificadas de xadrez standard em bullet, blitz, rapid e clássico. Ficam de
  fora as partidas contra o computador ou anónimos, as variantes, o ultra-bullet e o jogo por
  correspondência.
- Sem token, a Lichess devolve o histórico de ratings em cache ou vazio. O rating actual de cada
  categoria é sempre gravado com a data de hoje.
- Para a fase do tempo real: os endpoints de Broadcasts (torneios presenciais) exigem um token com
  a permissão `study:read`.

## 9. Resolução (Fase 1, passo 4)

A ficha do jogador (`/players/<id>/`), a pesquisa e a página inicial são as primeiras páginas do
site. A lógica de consulta (`web/services.py`) está separada das vistas e do gráfico
(`web/charts.py`), e tem testes próprios.

- O número de consultas à base de dados da ficha não cresce com o número de partidas (há um teste
  que o garante).
- Os adversários criados pela importação da Lichess aparecem como jogadores com o nome de
  utilizador, até serem ligados a uma pessoa real.
- `Player.display_name` mostra «Magnus Carlsen» para o nome «Carlsen, Magnus» da FIDE; o nome
  guardado não muda.

## 10. Resolução (Fase 2, confronto)

O ecrã de confronto (`/confronto/<a>/<b>/`) usa o visual aprovado na maquete: ecrã dividido, nomes
grandes, ratings lado a lado com barras e três números-chave. A lógica está em `web/versus.py` e
tem testes próprios.

- Presencial mostra os três ratings da FIDE. Online mostra só rápido e blitz (Chess.com e Lichess):
  o clássico não se joga online e o bullet fica de fora.
- Quem lidera cada linha fica marcado a dourado. Os valores que faltam aparecem como «–», sem
  inventar nada.
- As páginas antigas e esta usam folhas de estilo diferentes. Passar o resto do site para este
  visual é trabalho por fazer.
- O disco «VS» é estático de propósito: uma animação nele ficava mal pintada no browser de teste.

## 11. Resolução (Fase 2, Chess.com)

O comando `sync_chesscom` liga uma conta da Chess.com a um jogador e importa o perfil, a
fotografia, os ratings (rápido, blitz e bullet) e as partidas dos últimos meses.

- A ligação nunca é adivinhada: a Chess.com publica o rating FIDE do perfil, não o número FIDE.
- As partidas vêm dos arquivos mensais, lidos um a um (a API bloqueia pedidos em paralelo). O
  histórico de rating constrói-se a partir delas.
- Partidas do Titled Tuesday ficam ligadas a um torneio (`Tournament`, formato suíço) quando o
  campo de torneio da partida contém `titled-tuesday`. **Por confirmar na primeira chamada real**:
  o comando escreve quantas encontrou.
- `PlayerAccount.avatar_url` guarda a fotografia de perfil, que o confronto já mostra.

## 12. Correcções após o primeiro uso real

- **Barras do confronto desalinhadas.** A classe `lead` das barras de quem lidera colidia com o estilo
  `.lead` do parágrafo de introdução do formulário (margem de 2,5 rem, largura máxima e
  transparência). As barras passaram a usar `leader`. Medido no browser: o desvio entre a barra e
  os dígitos caiu de 19,5 px para 1 px ou menos.
- **403 da Chess.com num mês.** Um 403 pontual (a Chess.com protege a API com um filtro que bloqueia
  pedidos de forma intermitente) deitava abaixo a importação inteira. Agora o cliente repete após 5
  segundos, há uma pausa de 1 segundo entre meses, e um mês que continue a falhar é saltado com um
  aviso, mantendo os outros. Só se todos os meses falharem, ou se a Chess.com limitar os pedidos
  (429), é que o comando pára.
- `sync_chesscom` diz agora se o perfil tem fotografia (`Photo: saved.` ou `Photo: none ...`).

## 13. Conta que não publica dados (o caso do Magnus na Chess.com)

Para a conta `MagnusCarlsen`, a Chess.com responde 200 ao perfil mas 404 às estatísticas e aos
arquivos de partidas (confirmado com `curl`; o Hikaru responde 200 a tudo). Não se sabe a razão.

- O `sync_chesscom` guarda a ligação e a fotografia, avisa que não há arquivo e continua.
- O confronto passou a mostrar, na secção online, as contas ligadas a cada jogador, e explica
  quando uma linha tem só um lado (conta não ligada nessa plataforma ou dados não publicados).
- Para comparar online com a mesma fonte, o caminho é ligar ao Hikaru uma conta da Lichess.

## 14. Protecção contra ligações trocadas

Ao ligar uma conta com `--fide-id` ou `--player-id`, o programa compara o nome do perfil (o `name`
da Chess.com, o `realName` da Lichess) com o do jogador escolhido e recusa se não partilharem
nenhuma palavra. A opção `--force` ignora a verificação. Perfis sem nome não são verificados.

Motivo: um número de exemplo (`123`) foi usado por engano e ligou a conta do Hikaru a outro
jogador, com 1442 partidas e 69 ratings atribuídos à pessoa errada.

## 15. Classificações do Titled Tuesday

A Chess.com identifica o Titled Tuesday pelo nome: o campo `tournament` das partidas traz um nome
com `titled-tuesday` (confirmado em uso real: 108 partidas em 10 edições, em três meses de
partidas do Hikaru). O endereço de cada torneio tem 11 rondas e a última traz a **classificação
final de todos os jogadores**, com pontos. Ao contrário dos arquivos de partidas, não depende de o
jogador os publicar (o Magnus não publica).

- `TournamentResult` guarda os pontos e a posição (só por pontos, empates partilham a posição).
- `sync_titled_tuesday` lê 3 pedidos por edição, em série e com pausa.
- A lista `players` do endereço principal do torneio traz só 25 nomes e sem pontos: não serve.
- Os nomes de utilizador resolvem-se pelas contas ligadas; os restantes ficam como jogadores
  mínimos. Ligá-los a jogadores da FIDE (por nome e título) é trabalho por fazer.
- O confronto mostra, em `Titled Tuesday`, os pontos e a posição nas últimas cinco edições.

## 16. Partida animada

`/partidas/<id>/` toca os lances de uma partida num tabuleiro SVG animado. O servidor lê o PGN com
`python-chess` (`web/replay.py`) e entrega, para cada lance, o que se moveu e para onde, o que foi
capturado (a casa conta para o *en passant*), a torre de um roque, a promoção e o relógio. O
tabuleiro (`web/static/web/replay.js`) é JavaScript puro, sem bibliotecas.

- **Peças:** escolhi o conjunto Chessnut (Apache 2.0) em vez do clássico `cburnett`, que o ficheiro
  `COPYING.md` do Lichess lista como GPLv2+, uma licença mais difícil de cumprir num produto que
  pode vir a ser comercial. A atribuição está em `web/static/web/pieces-NOTICE.txt`.
- **python-chess é GPL-3.0+.** Servir páginas não é distribuir, mas convém lembrar isto se o
  programa algum dia for distribuído.
- **Verificado num browser a sério:** 18 avanços e 18 recuos comparados com as posições calculadas
  pelo servidor (incluindo *en passant*, promoção com captura e os dois roques), saltos pela
  lista, virar o tabuleiro, teclado, reprodução automática, relógios e páginas de erro.
- **Não verificado:** o movimento das peças a olho (as capturas de ecrã foram tiradas com as
  transições desligadas, por causa do que se descobriu no ponto 10), o Firefox e o Safari, e
  partidas reais com PGN invulgares.
- Só os primeiros 600 lances de uma partida são mostrados.

## 17. A ligação à partida escondida na ficha do jogador

Na ficha do Hikaru o botão «Ver» não aparecia: a tabela das partidas recentes não parte linhas e
os nomes de aberturas da Chess.com são compridos (`Reti Opening Nimzowitsch Larsen Attack...4.g3
e6`), por isso a tabela ficava mais larga do que a caixa (1010 px em 918 px) e a última coluna ia
parar fora da vista. Medido num browser. Só tinha testado com nomes curtos.

- A data de cada partida passou a ser a ligação (primeira coluna, nunca escondida).
- A abertura pode partir linha (`white-space: normal`): no computador a tabela passa a caber.
- No telemóvel a tabela ainda desliza na horizontal, mas a ligação está à vista.
- A coluna da direita fica só com a ligação ao site de origem (Lichess).

## 18. Recordes

`/recordes/` mostra quatro listas sobre as partidas importadas, com filtros de ritmo e de modo.

- Cada partida guarda `plies` (meios-lances) e `checkmate`, contados do PGN ao gravar
  (`matches/pgn.py`). Um PGN que não se lê por inteiro não é contado: aparecer nos recordes com um
  comprimento errado seria pior do que não aparecer.
- Um lance, como o xadrez conta, são dois meios-lances: `(plies + 1) // 2`.
- O xeque-mate vem da posição final da linha principal (`is_checkmate`). Desistências e abandonos
  não contam como mate; por isso «mais rápidos» só considera mates: as partidas curtíssimas por
  abandono seriam só ruído.
- Surpresas: só vitórias, com os dois ratings conhecidos, pela diferença para o adversário na
  altura. Empates não contam.
- `update_or_create` (a importação) só grava os campos que lhe dizem, por isso as partidas que já
  existiam antes desta mudança não são contadas sozinhas: `fill_match_stats` conta-as.
- A página diz em quantas partidas se baseia e avisa se há partidas por contar.
- Verificado: 31 testes novos e a página num browser (computador e telemóvel), com partidas reais
  curtas e longas. Os valores foram conferidos à mão (por exemplo, o mate do louco são 4
  meios-lances, ou seja, 2 lances).

## 19. Partidas presenciais (transmissões da Lichess)

`sync_broadcast` importa partidas de torneios jogados sobre o tabuleiro e retransmitidos pela
Lichess. Foi construído a partir da especificação oficial da API, **sem nunca ter corrido contra a
Lichess**: o meu ambiente não a alcança.

- O PGN traz `WhiteFideId` e `BlackFideId` (confirmado na especificação). A ligação ao jogador faz-se
  por esse número, nunca por nome. Sem número, só se reutiliza um jogador que também não tenha
  número FIDE e tenha exactamente o mesmo nome.
- O `study:read` é opcional na especificação: as transmissões públicas não precisam de token.
- **Licença:** a ajuda da Lichess diz que as partidas das transmissões oficiais são descarregáveis
  publicamente e que a base de dados aberta é CC0. Não encontrei uma frase que defina a licença dos
  PGN das transmissões. Confirmar antes de qualquer uso comercial.
- **Por confirmar em uso real:** os cabeçalhos `WhiteElo`, `BlackElo`, `TimeControl`, `Round` e
  `WhiteTitle`, que o exemplo da especificação não mostra. O comando diz quantas partidas trazem
  ratings; sem `TimeControl`, o nome da transmissão decide o ritmo e o resto conta como clássico.
- O formato do torneio é uma suposição pela forma do evento (2 jogadores: encontro; rondas pelo
  menos iguais aos jogadores menos 1: todos contra todos; o resto: suíço). Só se decide quando o
  torneio é criado.
- Uma partida em curso fica como «em curso» e é actualizada quando se importa de novo, incluindo o
  número de lances (que só se calcula uma vez ao gravar, por isso a importação passa-o sempre).
- As ligações para a Lichess só se criam para partidas online: as das transmissões têm outro tipo
  de identificador e a ligação estaria errada.
- Os identificadores de partida das transmissões e das partidas online têm o mesmo formato (8
  caracteres) e partilham o par (fonte, identificador). Uma colisão é improvável mas possível.
