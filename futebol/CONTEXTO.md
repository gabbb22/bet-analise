# Futebol — contexto e decisões

Documento de continuidade específico de **futebol**. Se você (Claude ou
Gabriel) está abrindo esta pasta sem ter participado das sessões
anteriores, leia isto antes de escrever qualquer código.

Seções genuinamente cross-modalidade (gestão de banca, matemática de
múltiplas, escada de risco, "como usar o Claude Code neste projeto") ficam
no `CONTEXTO.md` da raiz do repo, não aqui. Código compartilhado entre
futebol e esports (`odds_api.py`, `varredura.py`) vive em `_shared/`.

Última atualização: 16/08/2026 (reorganização em pastas por modalidade —
ver `CONTEXTO.md` da raiz).

---

## O que é

Sistema pessoal de análise estatística para apostas esportivas — pilar
futebol. Coleta dados de jogos da API interna do Sofascore, guarda em CSV
versionado no GitHub, e produz probabilidades e odds justas para comparar
com as linhas das casas.

Objetivo declarado do Gabriel: **ser abastecido com todos os dados úteis
para tomar as próprias decisões.** Ele decide as apostas; o sistema mostra
o que os números sustentam — e principalmente onde não sustentam nada.

Repositório: `https://github.com/gabbb22/bet-analise`

---

## Estado atual

**Funcionando:**
- Coleta do Brasileirão Série A, temporadas 2022 a 2026
- 1.725 partidas, 318 mil linhas de dados
- 1 único jogo sem árbitro registrado
- Coleta incremental (só baixa jogo novo), roda via `coletar.bat`
- **`scraper.py` agora coleta múltiplas competições** (31/07/2026). Torneio é
  parametrizado via `--campeonato` (`brasileirao`, `copa-do-brasil`,
  `libertadores`, `sul-americana`, `liga-argentina`, `liga-mx-apertura`,
  `liga-mx-clausura`, `premier-league` — IDs no dict `COMPETICOES` no topo do
  arquivo). Busca de jogos usa paginação (`/events/last/{pagina}`), não mais
  `/events/round/{n}` — esse endpoint devolve 404 em mata-mata mesmo pra
  rodada que existe.
  **Base final (01/08/2026): 4.452 jogos de futebol** — Brasileirão 1.725,
  Liga Profesional Argentina 537, Sul-Americana 284, Libertadores 279, Copa
  do Brasil 248, Liga MX Apertura 700, Liga MX Clausura 679. Validado: zero
  duplicata de jogo_id, zero órfão referencial entre
  partidas/time_jogo/jogador_jogo/eventos.
- **Liga MX vem dividida em dois torneios separados no Sofascore** (Apertura
  id 11621, Clausura id 11620) — não é uma temporada só como as outras ligas.
  Além disso a maioria das temporadas (exceto a mais nova de cada) usa
  formato de ano `"25/26"` em vez de `"2026"` — o mesmo problema já
  registrado pra liga europeia. **Corrigido em 01/08/2026**:
  `temporada_por_ano()` agora casa pelo campo `name` da temporada primeiro
  (ex: `"Liga MX, Apertura 2025"`, que sempre traz o ano cheio), caindo pro
  campo `year` só como fallback. Antes só dava pra coletar a temporada mais
  recente (via `temporada_atual()`, que não depende desse match). Com o fix,
  backfillamos Apertura 2022-2025 e Clausura 2022-2024 (7 temporadas, ~1.193
  jogos novos) — mesma profundidade que o Brasileirão. León mandante saiu de
  n=9 pra **n=73**, Pachuca visitante de n=11 pra **n=80**. Liga MX agora
  passa no critério de amostra mínima (40) igual às outras ligas.
- **Achado: mercado de "Total de Chutes 1º Tempo" do MANDANTE na Liga MX
  parece precificado sistematicamente baixo pela bet365** (testado em
  02/08/2026, 3 jogos com tabela de odds completa — León, Querétaro, Atlas).
  Comparando a média real (do time e da liga) contra a média que a odd
  implica (ponto onde `fair_mais` cruza 50% na escada de linhas):

  | Time (mandante) | Média implícita pela odd | Média real do time | Gap |
  |---|---|---|---|
  | Club León | 5,50 | 7,18 | +1,68 |
  | Querétaro FC | 4,93 | 5,69 | +0,76 |
  | Atlas FC | 5,10 | 6,42 | +1,31 |

  Gap médio +1,25 chute, desvio-padrão entre os 3 apenas 0,46 — direção
  consistente nos três, não é um caso isolado do León. **Testado também pro
  lado visitante (Pachuca, Tigres, Monterrey) e o padrão NÃO se repete**
  (gaps +0,63 / -0,42 / +0,50, sinal misto) — é especificamente a linha do
  mandante que parece mal calibrada, não o mercado inteiro. Hipótese: a
  bet365 usa um modelo mais genérico pra essa liga (menos prioridade que
  Brasileirão) que subestima especificamente o efeito de mando de campo
  nesse mercado. **n=3 jogos ainda é pouco pra tratar como regra fixa** — mas
  é motivo pra sempre checar esse mercado específico (chutes 1T do
  mandante) com prioridade extra em jogo futuro de Liga MX.
- **Altitude — fator de contexto obrigatório pra Liga MX (Gabriel,
  02/08/2026), mecanismo causal conhecido no futebol: visitante não
  aclimatado rende menos, principalmente no 2º tempo.** Altitude aproximada
  das sedes (fonte: conhecimento geral, não verificado por API — conferir se
  for decisivo pro bilhete):

  | Cidade / time mandante | Altitude aprox. |
  |---|---|
  | Toluca (CD Toluca) | ~2.680 m |
  | Cidade do México (América, Cruz Azul, Pumas) | ~2.240 m |
  | Pachuca (CF Pachuca) | ~2.426 m |
  | Puebla (Club Puebla) | ~2.135 m |
  | Querétaro (Querétaro FC) | ~1.820 m |
  | León (Club León) | ~1.815 m |
  | San Luis Potosí (Atlético San Luis) | ~1.860 m |
  | Guadalajara (Atlas, Chivas) | ~1.566 m |
  | Ciudad Juárez (FC Juárez) | ~1.137 m |
  | Monterrey (Monterrey, Tigres) | ~540 m |
  | Mazatlán / Tijuana | próximo do nível do mar |

  Regra prática: se o mandante joga acima de ~1.800m e o visitante vem de
  baixa altitude, considerar isso "motivo nomeável" (critério 5) a favor de
  achados que apontam queda de produção ofensiva do visitante, especialmente
  no 2º tempo. Ainda não testado formalmente contra dado — é heurística
  causal, não achado medido.
- **Peso por temporada em bases que juntam vários anos (Gabriel, 02/08/2026)
  — mesmo esquema já usado pro árbitro.** Quando a amostra de um recorte só
  fecha juntando temporadas diferentes (caso da Liga MX, que precisa somar
  Apertura+Clausura de vários anos pra bater n≥40), ponderar por
  recência em vez de tratar tudo igual: peso 1,0 pra temporada mais recente,
  0,7 / 0,5 / 0,35 / 0,25 pras anteriores (decaindo na ordem, mesma
  progressão do critério de árbitro já documentado acima). Aplicar como
  média ponderada na taxa empírica (`emp`) e no cálculo de erro padrão
  (usar tamanho de amostra efetivo sob os pesos, não a contagem bruta).
  Ainda não implementado nos scripts de varredura — aplicar na próxima
  análise de Liga MX e documentar o resultado aqui.
- **Comando `python analise.py momento "Time"`**: puxa os últimos N jogos
  de um time (qualquer campeonato, qualquer mando) e classifica cada linha
  de escanteio/cartão/falta/chute em 5 níveis por frequência — sinal claro
  (5/5), sinal forte (4/5), alerta (3/5), ruído (2/5), sinal fraco (1/5),
  ver critério completo em "Critérios de recomendação combinados". Frequência
  bruta, nunca passou pelo teste fora da amostra — mas desde 02/08/2026 é
  **sinal primário** do funil de decisão, não mais critério de apoio. Ver
  seção "Momento do time" abaixo.
- **Comando `python analise.py confronto "Time A" "Time B"`** (02/08/2026):
  mesma lógica e mesma classificação de 5 níveis do `momento`, mas nos
  últimos N confrontos diretos entre os dois times específicos (qualquer
  campeonato, independente de mando) em vez do histórico geral de cada
  time. Também sinal primário. Ver "Momento do time" abaixo.
- **Comando `python analise.py saldo`** (02/08/2026, calibração adicionada
  no mesmo dia): lê `data/log_apostas.csv` e mostra taxa de acerto e saldo
  em unidades de stake — geral, por campeonato, por categoria de risco e por
  jogo — mais **calibração** (Brier score e taxa real observada por faixa de
  probabilidade estimada, pra pegar excesso de confiança sistemático) e a
  lista de bilhetes pendentes. Ver "O que falta construir", item 3.

**Arquivos:**

| Arquivo | Um registro por |
|---|---|
| `data/partidas.csv` | jogo — placar, placar 1º tempo, árbitro, estádio, **campeonato** |
| `data/time_jogo.csv` | estatística de time **por período** (`ALL`, `1ST`, `2ND`) |
| `data/jogador_jogo.csv` | jogador em cada jogo — chutes, faltas, desarmes, minutos, rating |
| `data/eventos.csv` | incidente — gol, cartão, substituição, com o minuto |
| `data/log_apostas.csv` | bilhete dado — jogo, mercado, linha, odd, categoria, resultado, retorno (ver "O que falta construir", item 3) |

Coluna `campeonato` em `partidas.csv` foi adicionada em 31/07/2026 (backfill
"Brasileirão" nas 1.725 linhas antigas). Antes disso a base era 100%
Brasileirão e a coluna não existia.

**Não funciona e por quê:**
- GitHub Actions está **desligado de propósito**. O Cloudflare do Sofascore
  bloqueia o IP dos servidores do GitHub (403 nos dois domínios). A coleta roda
  na máquina do Gabriel via `coletar.bat` + Agendador de Tarefas.
- `requests` puro leva 403. **Só funciona com `curl_cffi` + `impersonate="chrome"`**,
  que replica a assinatura TLS do navegador. Não trocar essa dependência.

---

## Parâmetros medidos da liga

Baseline por temporada (média por jogo):

| Ano | Cartões amarelos | Escanteios totais |
|---|---|---|
| 2022 | 4,90 | 11,03 |
| 2023 | 5,29 | 10,57 |
| 2024 | 5,18 | 10,16 |
| 2025 | 4,89 | 9,92 |
| 2026 | 4,62 | 10,03 |

- Vantagem de mando em escanteios: **1,282x** (estável entre anos)
- Fração dos escanteios no 1º tempo: **0,47**
- Jogo entre grandes: 5,30 amarelos · jogo comum: 4,89

**O baseline muda ano a ano.** Nunca comparar média bruta de temporadas
diferentes — sempre indexar contra a média da liga daquele ano.

---

## O que foi testado

Metodologia usada em tudo: treina nas rodadas 1–25, testa nas 13 finais,
compara log-verossimilhança contra um preditor ingênuo. Repetido em 4 temporadas.

### REPROVADO — escanteio total do jogo

| | |
|---|---|
| Persistência entre metades da temporada | +0,41 |
| Razão sinal/ruído | 0,20 |
| Ganho sobre o ingênuo | +0,0028 (só com k garimpado) |
| Temporadas em que ganhou | 3/4 |

O modelo de força ofensiva/defensiva estilo Dixon-Coles **não bate simplesmente
usar a média da liga.** Depois de calibrado, o encolhimento ótimo é k=45 — ou
seja, a previsão vira 79% média da liga. A amplitude de previsão entre o
confronto mais fraco e o mais forte de todo o campeonato é de **1,04 escanteio**.

Não é falha de implementação. É propriedade do escanteio: diferença pequena
entre times, variância enorme por jogo (desvio 3,43 sobre média 10,37, quase
Poisson pura).

**Não refazer isso.** Se for tentar de novo, tentar recortes com melhor razão
sinal/ruído: escanteio de time específico (não o total, onde os efeitos se
cancelam) ou 1º tempo isolado.

### APROVADO — props de jogador

Filtro: só atuações com 60+ minutos. Ingênuo = média da posição.

| Métrica | Ganho | Temporadas | Persistência |
|---|---|---|---|
| `chutes_total` | **+0,061** | 4/4 | +0,87 |
| `desarmes` | **+0,055** | 4/4 | +0,79 |
| `faltas_cometidas` | **+0,041** | 4/4 | +0,77 |
| `chutes_no_gol` | +0,021 | 4/4 | +0,77 |

**Vinte vezes o sinal do escanteio, e estável em toda faixa de k testada (2 a 20)** —
não depende de garimpo de parâmetro. Encolhimento ótimo entre k=5 e k=10.

Persistência sobrevive ao controle por posição: meias mantêm +0,82 em chutes.
Entre atacantes de 2026, razão sinal/ruído de 0,48 — mais que o dobro do escanteio.

**Desarmes é o achado subestimado.** Segundo melhor sinal, e mercado com muito
menos atenção das casas que chutes.

**Ressalva importante:** o "ingênuo" era a média da posição. A casa é bem mais
esperta que isso — ela sabe quem é o jogador. Esses ganhos medem "modelo contra
quem não olha o nome do atleta", não "modelo contra a Bet365". A vantagem real
sobre o mercado só é medível com dados de odds.

### PARCIAL — árbitro e cartões

Primeira análise (média bruta de 4 anos) sugeria abismo de 2,1 cartões entre
extremos. **Estava errada.** Depois de indexar pela média da liga do ano, pesar
temporadas recentes (1,0 / 0,7 / 0,5 / 0,35 / 0,25) e encolher para a média:

- Diferença entre extremos cai para **1,18 cartão**
- As faixas de confiança dos extremos **se tocam** — nenhum par de árbitros é
  claramente distinguível
- Na linha de 4,5 cartões: 57% (mais cartonista) contra 35% (menos)

Dois erros que a média bruta escondia:
- **Bráulio Machado** parecia o mais cartonista, mas apitou 3 jogos em 2025 e
  3 em 2026. O número vinha de 2022–2023. Não usar.
- **Anderson Daronco** parecia o menos cartonista (3,41 em 2022), mas subiu todo
  ano: 3,96 → 4,10 → 4,30 → **4,91 em 2026**, acima da média da liga. O padrão
  deixou de existir.

**Conclusão:** árbitro é ajuste no modelo, não aposta por si só. Quando a
escalação sair, deslocar a previsão e verificar se a casa deslocou também.

O viés de escalação (CBF manda árbitro experiente para jogo grande) existe mas
é pequeno: +0,41 cartão. O efeito individual sobrevive ao controle.

---

## Decisões de método (não reabrir sem motivo)

**Força de time usa só a temporada corrente.** Elenco e técnico mudam demais no
Brasil, e times promovidos não têm histórico de Série A. Isso foi levantado pelo
Gabriel e está correto.

**Árbitro e baseline da liga usam todas as temporadas.** Árbitro não troca de
time; a âncora da liga é propriedade da competição. Mas sempre indexado e com
peso decrescente — árbitro muda de critério e a liga muda em volta dele.

**Cada critério só vale para o mercado onde tem mecanismo causal — não
espalhar por hábito.** Levantado pelo Gabriel ao ver árbitro sendo cogitado
pra escanteio, onde não faz sentido nenhum.

| Mercado | Árbitro importa? | Por quê |
|---|---|---|
| Cartões | **Sim, direto** | Cartão é decisão do árbitro; rigor varia por indivíduo (testado, ver seção acima) |
| Faltas cometidas (prop jogador) | Sim, secundário | O que conta como falta é julgamento do árbitro — árbitro rigoroso infla a contagem de todo mundo |
| Escanteios | **Não** | Evento objetivo do jogo (bola cruza a linha tocada por defensor) — sem decisão arbitral envolvida |
| Chutes total / no gol | Não | Ação ofensiva pura |
| Desarmes | Não | O desarme em si acontece independente do árbitro (falta *no lance* é outro evento) |
| Gols / resultado | Indireto e fraco (pênalti é exceção) | Não testado no projeto ainda |

Pra escanteio, chutes e desarmes, quem importa é mando de campo (1,282x
medido) e dado do time/jogador específico — não árbitro. Regra geral: antes
de aplicar qualquer critério a um mercado novo, perguntar qual é o mecanismo
causal que liga os dois. Se não tem resposta, o critério não entra.

**Toda variável nova passa por teste fora da amostra.** Qualquer variável sempre
melhora o ajuste no passado — isso é matemática, não mérito. Só entra se
melhorar em dado que o modelo não viu.

**Posição na tabela e projeção de campeonato: rejeitadas.** Duplicam o que a
força do time já captura. Exceção legítima: contexto de fim de campeonato
(time rebaixado, já classificado, poupando) nas últimas 5–6 rodadas.

**"Momento do time" / fase: não implementar por classificação subjetiva.** Alto
risco de rotular olhando o resultado. Se testar, definir mecanicamente (pontos
nos últimos 5 jogos) e submeter ao teste fora da amostra.

Implementado como ferramenta descritiva em 31/07/2026 (`python analise.py
momento "Time"`, ver "Estado atual"): últimos 5 jogos do time, qualquer
campeonato e qualquer mando, mostrando quais linhas de escanteio/cartão/
falta/chute bateram com consistência. Frequência bruta de 5 jogos — **nunca
passou pelo teste fora da amostra formal** (definir "momento" mecanicamente
e comparar contra o ingênuo em dado que o modelo não viu, do jeito que
escanteio e props de jogador foram testados). Isso continua verdade.

**Mudança de prioridade — decisão do Gabriel, 02/08/2026, depois do primeiro
dia de operação real:** `momento()` e o novo `confronto_direto()` (últimos 5
confrontos diretos entre os dois times específicos do jogo, qualquer
campeonato — implementado no mesmo dia, `python analise.py confronto "Time
A" "Time B"`) viraram os **sinais primários** do funil, não mais "critério 4
de apoio". Ponto de partida da análise agora é: os dois times batem a mesma
linha com consistência (4/5 ou 5/5) no momento geral e/ou no confronto
direto especificamente? A base histórica com devig entra depois, pra
confirmar o tamanho da vantagem e fixar odd justa/tier de risco — não é mais
o filtro inicial.

**Isso é uma troca deliberada, não uma correção.** O motivo dado foi: dados
recentes/situacionais importam mais que média histórica ampla, e o confronto
direto pode ter padrão que só existe entre aquela dupla específica (estilos
que se anulam/potencializam). Registrado aqui pra ficar explícito: nenhum
teste fora da amostra validou que 4/5 ou 5/5 em 5 jogos prevê o 6º melhor do
que o ingênuo — a decisão de dar mais peso a isso é julgamento, não medição.
Se o saldo do log de apostas (`python analise.py saldo`) mostrar esse peso
maior piorando o resultado depois de amostra razoável, é sinal pra reabrir
essa conversa.

**Contexto do jogo é obrigatório antes de qualquer análise — regra do
Gabriel, 31/07/2026.** Toda base histórica embute suposições (mando joga em
casa própria, competição é a mesma, não é clássico) que podem não valer pro
jogo específico sendo analisado. Antes de comparar dado contra odd, checar:

- **Estádio real do jogo bate com o estádio predominante da base de mando?**
  Achado real: Vasco manda 90% das vezes em São Januário, mas Vasco x
  Fluminense (Copa do Brasil) foi no Maracanã — que é 95% a casa do
  Fluminense. Usar a base de "Vasco mandante" ali teria sido usar a vantagem
  de mando do adversário. Checar `partidas.csv["estadio"]` sempre.
- **A competição do jogo bate com a competição da base usada?** Base
  Brasileirão aplicada a Copa do Brasil/Libertadores/Sul-Americana é proxy,
  não dado direto — motivação, congestionamento de calendário (rodízio de
  elenco) e intensidade mudam.
- **É clássico/rivalidade?** Empurra intensidade e cartão pra cima de um jeito
  que a base histórica não mede. Registrar como incerteza, não como número.
- **Escalação, desfalques e árbitro confirmados** — sempre buscar antes de
  fechar qualquer bilhete, muda quem entra nas contas de prop de jogador e
  costuma contradizer a expectativa "time base".

**Gap grande demais (4+ desvios-padrão) é bandeira vermelha de comparação
errada, não sinal forte.** Achado real: escanteio do Atlético Mineiro
mandante (base 100% Brasileirão) comparado com a odd de Atlético x Juventude
(Copa do Brasil) deu 4 a 5 desvios em toda linha testada. Nenhum mercado
líquido de escanteio de time grande fica tão mal precificado assim de
verdade — o tamanho do gap é evidência de que as duas pontas comparadas não
são a mesma coisa (base errada), não de que a casa errou o preço. Descartar
o mercado inteiro nesse caso, não só a linha.

**Antes de comparar probabilidade empírica com odd em mercado de 3 vias
(mais/exatamente/menos), tirar a margem da casa primeiro (devig).** Somar as
probabilidades implícitas das três colunas sempre dá mais que 100% (a
margem). Comparar direto contra a implícita crua subestima sistematicamente
o lado "menos de". Normalizar as três pela soma antes de calcular o gap.

**Prop de jogador de lado único (cartão de jogador, chutes de jogador em
formato "X+") não dá pra devigar — não comparar direto contra 1/odd como se
fosse achado de valor.** Diferente do mercado de time (3 vias:
mais/exatamente/menos, dá pra tirar a margem somando as três), esses
mercados só mostram um preço ("vai acontecer"), sem lado oposto pra
normalizar contra. A bet365 infla a margem livremente aqui, e infla MUITO
mais em jogador reserva/pouco usado (proteção contra incerteza de
minutagem) do que em titular garantido — o padrão observado é claro nisso.
Testado em dois jogos reais (Internacional x Corinthians: 37 comparações;
Club León x Pachuca: 24 comparações) — **100% dos casos deram gap negativo**
(taxa real sempre abaixo do implícito bruto), incluindo estrelas titulares
como Rodrigo Garro e Yuri Alberto. Não é falta de sinal em jogador
específico, é o mercado inteiro precificado com margem que não dá pra
remover sem a odd do lado oposto (que a bet365 não mostra). Conclusão
prática: não apostar prop de jogador nesse formato usando esse método de
comparação — o gap negativo aqui não significa "sem valor" no sentido
normal, é a estrutura do mercado, não uma medição de edge.

**Escolha de k é decisão de modelagem, não verdade do dado.** Registrar sempre.
No caso do escanteio, o k foi escolhido testando no mesmo conjunto usado para
avaliar — isso infla o resultado e foi anotado como ressalva.

---

## O que falta construir

Em ordem de prioridade:

1. ~~**Ficha de jogador**~~ — **implementado em 10/08/2026**: `python
   analise.py ficha "Jogador" [--estatistica chutes] [--time "Time"]` —
   escada de probabilidade acumulada, frequência observada E modelo Poisson
   lado a lado, faixa de confiança, odd justa por linha. Ordena por
   vantagem sobre a casa quando há odd de mercado pra comparar (ainda não
   automatizado — ver seção "Ficha de jogador" abaixo), por probabilidade
   observada quando não há. No processo, achado e corrigido um bug real de
   identidade (nomes repetidos misturando jogadores diferentes) — ver a
   mesma seção.

2. **Coleta de odds** — sem isso não existe medição de vantagem real. The Odds
   API (500 créditos/mês grátis, sem cartão; custo = mercados × regiões,
   cobrado 1x por chamada e não por jogo; odds históricas custam 10x mais).
   Testado ao vivo em 31/07/2026 com chave real, custo de 2 créditos:

   | Mercado | Brasileirão |
   |---|---|
   | h2h / resultado | Sim — inclui Pinnacle e Betfair Exchange (região `eu`) |
   | Totais de gol | Sim |
   | Escanteio (qualquer variação) | **Não** — 0 casas no evento testado |
   | Cartões | **Não** — mesmo teste |

   **Copa do Brasil não é sequer listada como esporte na API.** bet365 não
   está disponível pra futebol em nenhum plano (só AFL/rugby australiano, região
   `au`, pago). Conclusão: serve pra testar modelo de **gols/resultado** contra
   Pinnacle (referência melhor que bet365 pra isso). **Não serve** pra
   escanteio/cartão nem pra Copa do Brasil — aí continua sendo print manual do
   Gabriel. Chave fica em `.env` (git-ignorado), nunca commitar.

3. ~~**Log de apostas**~~ — **implementado em 02/08/2026.** `data/log_apostas.csv`
   (um bilhete por linha: jogo, mercado, linha, odd, categoria de risco,
   probabilidade real/justa estimada na hora, desvio, amostra, stake em
   unidades, resultado, retorno). `python analise.py saldo` lê o log e mostra
   taxa de acerto e saldo em unidades — geral, por campeonato, por categoria
   de risco e por jogo. Toda vez que um bilhete for dado, registrar uma linha
   nova (mesmo pendente, com resultado="pendente"); toda vez que um jogo
   terminar, voltar e preencher resultado + retorno_unidades. ~~Ainda falta o
   campo odd de fechamento~~ — **implementado em 10/08/2026** via
   `fechamento.py` + `.github/workflows/fechamento.yml`, ver seção "Captura
   automática da odd de fechamento / CLV" abaixo (só cobre escanteio por
   time nas três ligas da Odds-API por enquanto). **Bater a linha de
   fechamento consistentemente é o sinal mais confiável de que o modelo
   funciona; até lá, o saldo acumulado no log é o substituto**, e só vira
   sinal de verdade depois de dezenas de bilhetes — resultado de poucos
   jogos é ruído, não veredito (ver `CONTEXTO.md` da raiz, "Gestão de banca").

4. **Scanner de bilhetes** — ver critérios abaixo. **Avaliado em
   10/08/2026, não implementado por decisão consciente**: `varredura_auto.py`
   cobre só metade disso (1 jogo por vez, digitado manualmente). **Critério
   1 corrigido em 17/08/2026** — depois do bilhete "Corinthians +4,5
   escanteios" perder sem checar momento (ver "Diagnóstico pós-bilhete"
   abaixo), `varredura_auto.py` agora chama `_linhas_destaque`/
   `_print_destaques`/`_jogos_confronto` de `analise.py` automaticamente:
   imprime momento (últimos 5 jogos) dos dois times e confronto direto logo
   depois dos desfalques, **antes** de qualquer mercado, e anota inline
   embaixo de cada avaliação de "Escanteio por time" quantos dos últimos 5
   jogos bateram a linha exata sendo avaliada, com aviso `ATENCAO` quando
   isso diverge 25pp ou mais do número histórico/shrinkage usado (regra
   dura da seção "Critérios de recomendação combinados"). Continua faltando
   varrer automaticamente TODOS os jogos futuros de uma vez (só cobre 1 jogo
   por chamada, `python varredura_auto.py <liga> "Mandante" "Visitante"`).

   **`varredura_lote.py` continua SEM esse critério, de propósito** — é o
   gerador do paper trading (`tipo=paper`, começou 12/08/2026), desenhado
   como teste A/B consciente do Gabriel pra medir se momento/confronto
   direto realmente adiciona valor, comparando esse lote "só quantitativo"
   contra os bilhetes reais (que já usam os 5 critérios). Confirmado com o
   Gabriel em 17/08/2026 que a regra dura NÃO se aplica ali — encerrar esse
   experimento mais cedo perderia a chance de medir isso isolado. Reabrir
   se/quando o experimento tiver amostra suficiente pra concluir algo.

   Um scanner de verdade
   varreria automaticamente todos os jogos futuros das 3 ligas cobertas
   pela Odds-API e listaria os que passam os critérios objetivos (1-4).
   **Motivo pra não construir isso agora sem o Gabriel**: o critério 5
   (motivo nomeável pra divergência) exige julgamento humano por natureza —
   desfalque, time poupando, notícia do dia — nenhum scanner automatiza
   isso, então o resultado seria sempre uma pré-lista pra revisão, não uma
   recomendação pronta. Isso é razoável, mas as decisões de design (rodar
   com que frequência, cobrir quantos jogos à frente, o que fazer quando um
   candidato aparece — só imprimir ou registrar automaticamente em
   `log_apostas.csv` como pendente) tocam direto a pergunta de "o que vira
   candidato a bilhete real", que é adjacente à decisão de stake real —
   fica de fora do trabalho automático de hoje, mesmo escopo.

---

## Critérios de recomendação combinados

**Atualizado em 02/08/2026** — ordem mudou depois do primeiro dia de operação
real (ver "Momento do time" acima pra contexto completo da troca). Ponto de
partida agora é `momento()` + `confronto_direto()`, não mais a varredura
estatística.

**REGRA DURA, sem exceção (Gabriel, 17/08/2026):** checar `momento()` (e
`confronto_direto()` quando aplicável) **não é opcional pra nenhum bilhete,
de nenhuma origem** — manual, lote automático (`varredura_auto.py`/
`odds_api.py`), paper trading, qualquer mercado (não só escanteio).
Histórico longo/média de temporada **não vale nada se não reflete a fase
atual do time**. Quando o momento dos últimos jogos contradiz a média
histórica ampla usada pelo devig, **o momento atual pesa mais** — o time
pode ter tido uma temporada inteira de muito escanteio e estar, agora, numa
fase de poucos; é essa fase atual que decide o próximo jogo, não a média do
ano. Motivo: caso Corinthians (ver seção "Diagnóstico pós-bilhete" mais
abaixo) — bilhete de escanteio saiu do lote automático sem checar
`momento()`, perdeu, e o dado que teria sinalizado o problema (3,6
escanteios/jogo nos 5 jogos anteriores, bem abaixo da linha apostada) já
existia na base e simplesmente não foi consultado. Isso não pode se repetir.
Qualquer bilhete — meu ou do Gabriel, gerado à mão ou por script — passa
por esse check antes de ser dado como candidato, não depois.

**Extensão da regra (Gabriel, 17/08/2026): quando o momento contradiz o
histórico, o objetivo não é só descartar a linha "mais" — é olhar o valor
da CONTRA-ODD (o lado "menos" da mesma linha).** Time em baixa produção
recente não é só motivo pra desconfiar do "mais", é evidência A FAVOR do
"menos". No caso Corinthians, o processo antigo só teria descartado "+4,5
escanteios"; o correto é já ir olhar a odd de "-4,5 escanteios" sabendo
que o momento aponta nessa direção — pode ser ela a ter valor.
`varredura_auto.py` agora faz isso automaticamente: quando o histórico
favorecia "mais" (`gap_pp>0`) mas o momento dos últimos 5 jogos mostra
2/5 ou menos batendo a linha, imprime `[CONTRA-ODD]` com o valor justo
(devig) e a odd oferecida pro lado "menos", pra decisão manual — não roda
`avaliar_2way` formal em cima disso (amostra de momento é só 5 jogos,
abaixo do mínimo estatístico de qualquer achado do projeto), só expõe o
preço pra conferência.

**Isso não é regra de escanteio, é regra de odd — vale pra qualquer
mercado de time e qualquer time (Gabriel, 17/08/2026).** Escanteio e
Corinthians foram só o exemplo que motivou a regra, não o escopo dela.
Chutes, cartão, falta, impedimento, desarme, passe, tiro de meta — mesmo
princípio: se o momento atual do time (qualquer time) contradiz o "mais"
que o histórico sugere pra aquele mercado, olhar o valor do "menos" antes
de decidir. `MERCADOS_MOMENTO` (`analise.py`) agora cobre 9 mercados de
time: escanteios, cartões, faltas, chutes, chutes no gol, impedimentos,
desarmes, passes, tiros de meta — todos em `time_jogo.csv`, nenhum
depende de julgamento do árbitro além de cartão/falta (ver critério por
mercado na tabela acima). **Faixa de linha testada por `momento()` agora é
por mercado** (`LINHAS_MOMENTO_POR_MERCADO`), não mais uma faixa 0-6 única
pra tudo — passes (centenas por jogo) e desarmes (dezenas) precisam de
escala bem diferente de escanteio/cartão/falta/chute (unidades), senão
"mais de 6" bateria quase sempre e não diferenciaria nada. Faixas
calibradas em 17/08/2026 pelo p25-p75 da população inteira (Tackles
mediana=16, Passes mediana=412, Goal kicks mediana=8) — calibra a escala
certa pra buscar sinal, não afirma qual é a linha certa pra um time
específico. `_print_momento_linha`/`_momento_linha` (`varredura_auto.py`,
o mecanismo de CONTRA-ODD) já eram genéricos por mercado desde que foram
criados — só faltava o `MERCADOS_MOMENTO` cobrir mais mercados pro
`momento()`/`confronto_direto()` gerais mostrarem sinal neles também.
Continua faltando plugar CONTRA-ODD em outros mercados de
`varredura_auto.py` além de escanteio por time (cartão/gols usam modelo
diferente, chutes/desarmes/passes ainda não têm odd automática — Odds-API
não oferece esses mercados, ver "O que falta construir" item 2) — o
mecanismo já está pronto pra isso quando a odd existir.

Um bilhete passa quando **as cinco** acontecem:

1. **Momento geral e/ou confronto direto mostram padrão** classificado em
   `python analise.py momento` / `confronto` — sinal primário, ponto de
   partida da análise, **checagem obrigatória, não um reforço opcional**
   (ver regra dura acima). Classificação de 5 níveis por frequência (regra
   do Gabriel, 02/08/2026, ver `CATEGORIAS_MOMENTO` em `analise.py`):

   | Frequência (janela de 5) | Categoria |
   |---|---|
   | 5/5 (100%) | sinal claro |
   | 4/5 (80%) | sinal forte |
   | 3/5 (60%) | alerta |
   | 2/5 (40%) | ruído |
   | 1/5 (20%) | sinal fraco |

   Sem padrão em "alerta" ou acima, ainda dá pra achar bilhete pela
   varredura estatística — **mas só depois de ter checado e registrado o
   que o momento mostrou**, mesmo quando o resultado é "sem padrão". O
   ponto não é exigir sinal forte de momento pra todo bilhete, é nunca
   pular a checagem em si.
   **Piso de amostra pra classificar (corrigido 02/08/2026):** com menos de
   3 jogos/confrontos, "1/1" viraria "sinal claro" (100%) por conta da
   fórmula percentual, mas é coincidência, não sinal — `momento()` e
   `confronto_direto()` agora recusam classificar abaixo de
   `MIN_JOGOS_CLASSIFICACAO=3` e avisam "amostra insuficiente" em vez de
   mostrar uma categoria enganosa. Achado real: Aldosivi x Gimnasia y
   Esgrima só tinham 1 confronto direto na base.
2. Odd da casa maior que a odd justa (devig)
3. **A vantagem é maior que a margem de erro** — se o "valor" está dentro da
   própria incerteza do modelo, não é oportunidade, é falta de dado.
   **Limiar de desvio-padrão atualizado em 03/08/2026** (ver "Diagnóstico
   pós dia 1-2" abaixo): 2,0 quando a linha foi escolhida como "melhor"
   dentro de uma escada testada (o caso normal — `LIMIAR_VARREDURA` em
   `varredura.py`), 1,6 só se for uma hipótese única testada uma vez só
   (raro na prática). Usar sempre `varredura.py` (`avaliar_3way`/
   `avaliar_2way`), nunca colar a lógica de novo num script descartável.
4. **Amostra mínima — diferenciada por tipo (Gabriel, 02/08/2026):**
   - **Clubes: 20 jogos** naquele recorte específico (baixado de 40 —
     decisão consciente, reduz a confiança de cada achado individual,
     compensado por dar mais peso ao momento/confronto direto)
   - **Árbitro: continua 40** — amostra por árbitro já é naturalmente menor
     (poucos jogos/temporada), baixar ainda mais deixaria a média instável
   - **Liga MX: continua 40**, mesmo pra clube — a base ali é formada
     juntando Apertura+Clausura de anos diferentes (ver peso por temporada
     abaixo), então já tem mais ruído estrutural que o Brasileirão; manter a
     barra mais alta compensa isso
5. **Existe motivo nomeável para a divergência** — desfalque, time poupando,
   chuva, árbitro, altitude (ver Liga MX abaixo), ou o próprio padrão de
   momento/confronto direto. Divergência sem motivo nomeável é ruído; a
   explicação mais provável é que a casa está certa

**Desempate entre mercados correlacionados do mesmo jogo (Gabriel,
02/08/2026):** quando dois ou mais candidatos a bilhete vêm do mesmo time no
mesmo jogo e compartilham mecanismo causal — ex: escanteio e chutes do
mesmo time, ou o mesmo time em períodos diferentes (1T e jogo todo) — **fica
só o de maior probabilidade real estimada**, os outros são descartados como
redundantes, não contados como bilhetes separados. Cartão do mesmo time é
tratado como grupo à parte (mecanismo causal diferente — arbitragem/
disciplina, não geração de jogo ofensivo). Motivo: o dia 1 de operação deu 4
bilhetes perdidos em cima do mesmo jogo (León x Pachuca) que na prática eram
1 evento só (time jogou retraído, derrubando escanteio e chute junto) — isso
infla a contagem de "testes independentes" sem adicionar informação nova.

Saída sempre com: probabilidade, faixa de incerteza, odd justa, odd da casa,
vantagem em pontos percentuais, tamanho da amostra, farol verde/amarelo/vermelho.

**Nunca rotular nada como "seguro".** Mostrar a probabilidade e o intervalo;
a leitura é do Gabriel.

---

## Diagnóstico pós dia 1-2 de operação (03/08/2026)

**Números:** 23 bilhetes resolvidos (01-02/08), 8 ganhos (34,8%), saldo
-7,42u sobre 18,80u apostados (-39,5%). Calibração ruim: na faixa onde o
sistema estimou 70-80% de chance real, só 16,7% bateu; Brier score 0,316,
**pior que chutar 50% pra tudo (0,25)**. Amostra pequena demais pra provar
nada sozinha, mas grande o suficiente pra investigar a fundo em vez de só
esperar mais dado — reli os 23 bilhetes um por um procurando padrão.

**Achado 1 — múltiplas comparações sem correção (o mais importante).** Toda
varredura testava 6-8 linhas por mercado (escanteio 0-6, cartão 0-6, chutes
várias) e só reportava a de maior desvio. Isso é estatisticamente igual a
testar várias hipóteses e destacar só a que "deu certo" — mesmo sem edge
real, a chance de pelo menos uma entre 7 linhas cruzar 1,6 desvio por puro
acaso é bem maior que os ~11% de uma linha só. Explica a calibração ruim:
o limiar de 1,6 era baixo demais especificamente para achados escolhidos
por varredura. **Corrigido**: `varredura.py`, `LIMIAR_VARREDURA=2,0`
(vs `LIMIAR_LINHA_UNICA=1,6` pra hipótese testada uma vez só, caso raro).

**Achado 2 — linha na moda da distribuição, empate na fronteira.** 3 dos 15
bilhetes simples perderam com o valor real **exatamente igual** à linha
(León cartão real=4 numa linha "menos de 4"; Mirassol escanteio 1T e Grêmio
cartão real=1 numa linha "mais de 1"). Isso acontece quando a linha
escolhida cai perto da moda da distribuição do time — nesse caso o "exato"
do devig 3-vias tem probabilidade alta, sinal de risco que não estava sendo
checado. **Corrigido**: `varredura.py` avisa "[EXATO ALTO]" quando
`fair_exato > 0,20`.

**Validação retroativa das duas correções**: rodando `varredura.py` contra
os dados que já tínhamos, "Grêmio mais de 1 cartão" (que perdeu) cai pra
desv+1,67 — abaixo do novo limiar de 2,0, não teria sido validado. "Mirassol
mais de 1 escanteio 1T" (que também perdeu, empatando em 1) aparece marcado
"[EXATO ALTO 21%]". As duas correções pegam exatamente os dois erros reais
que já aconteceram — não é prova de que o método está consertado (n
pequeno, mesma ressalva de sempre), mas é sinal de que o raciocínio é
coerente com o que já observamos.

**Achado 3 — desvio extremo pode ser variância subestimada, não mais
confiança.** Os dois maiores desvios já calculados na sessão (León chutes
1T +4,00, Boca chutes 1T +3,10 invertido) foram os que mais erraram, e
por margem grande, não por pouco. Contraintuitivo (desvio maior deveria
ser mais confiança), mas faz sentido se jogos não forem eventos
verdadeiramente i.i.d. — há correlação serial (fase do time, contexto
específico) que a fórmula `se=sqrt(p*(1-p)/n)` não captura, então a
variância real pode ser maior do que o modelo binomial simples assume.
**Não corrigido ainda** (precisaria de um modelo de variância mais
sofisticado) — por enquanto, tratar desvio muito extremo (>3,5) com mais
ceticismo na leitura manual, não menos, mesmo depois de descartar erro de
referência (ver o caso do León, que passou em todas as checagens e mesmo
assim perdeu feio).

**Achado 4 — cartão parece ter cauda mais gorda que escanteio/chutes.**
4 dos 9 bilhetes de cartão perderam, 2 por estouro grande (Pachuca 7 contra
linha de 4, Corinthians 6 contra linha de 4) — não foi "quase", foi bem
acima. Escanteio e chutes, quando erraram, erraram por margem mais estreita.
Hipótese não testada: jogos "explodem" em cartão por um lance pontual
(expulsão, discussão, pênalti polêmico) de um jeito que escanteio/chute não
têm equivalente — merece investigação própria antes de confiar tanto em
mercado de cartão quanto nos outros.

**O que isso NÃO significa**: não é motivo pra reescrever tudo baseado em
23 bilhetes — isso seria a mesma armadilha de garimpo do achado 1, aplicada
à própria correção. As mudanças acima são as que têm justificativa
estatística independente do resultado (multiple comparisons e efeito de
moda são problemas conhecidos, não coisas que "descobrimos" só porque
perdemos dinheiro) — não são ajustes cosméticos pra fazer o saldo parecer
melhor.

---

## Diagnóstico dia 3 (03/08/2026) — os fixes não bastaram sozinhos

**Números:** 38 bilhetes resolvidos no total, 12 ganhos (31,6%), saldo
-14,34u sobre 28,20u apostados (-50,9%). Brier score 0,325 — **piorou**
frente ao 0,316 de ontem, apesar dos dois fixes do diagnóstico anterior.
Os 11 bilhetes de hoje (Athletico x Vitória, Platense x Talleres, Vélez x
Independiente) foram os primeiros apostados já com `LIMIAR_VARREDURA=2,0`
e o aviso de `EXATO_ALTO` ativos — ou seja, é o primeiro teste real fora
da amostra dos dois fixes, e o resultado piorou, não melhorou (2/11 hoje,
18,2%).

Isso não invalida os fixes — eles resolviam problemas estatísticos
específicos e identificáveis (múltiplas comparações, risco de fronteira),
não prometiam consertar tudo. Mas mostra que a maior parte do prejuízo vem
de outro lugar.

**Achado 5 — calibração piorou de forma uniforme, não só numa faixa.** Com
38 bilhetes (amostra maior que os 23 de ontem), a taxa real ficou abaixo da
estimada em **todas** as faixas de probabilidade: 70-80% estimado bateu só
28,6%; 80-90% estimado bateu só 42,9%. Não é mais "uma faixa ruim" — é um
padrão consistente ao longo de toda a escala. Isso é o tipo de assinatura
que aparece quando a estimativa de probabilidade em si (frequência histórica
bruta do time) está sistematicamente desalinhada com o que realmente
acontece, independente de qual linha específica foi escolhida.

**Achado 6 — "mais de X chutes 1T" do visitante falhou 3 de 3 hoje.** Vitória,
Talleres e Independiente jogando fora de casa — os três tinham "mais de
chutes 1T" com prob. real estimada entre 66% e 92%, e os três terminaram
com contagem de chutes 1T bem abaixo até da linha "justa" do mercado (1, 3
e 3 chutes, respectivamente). Esse padrão foi sinalizado *antes* dos jogos
acontecerem (ver observação na varredura de Vélez x Independiente) e se
confirmou nos três — mas **n=3, uma tarde só**, não é prova de nada
sozinho. Categoria a observar nos próximos jogos antes de tratar como regra.

**Achado 7 — estouro de linha em chutes de mandante, não fronteira.**
Athletico (12 chutes 1T) e Platense (11 chutes 1T) passaram longe até da
linha mais alta e "segura" das respectivas escadas (10,5 e 7,5). Não é o
caso de empate na fronteira do Achado 2 — é a cauda direita da distribuição
sendo maior do que `se=sqrt(p*(1-p)/n)` (binomial simples) captura, reforço
do mesmo ponto do Achado 3 (variância real pode ser maior que a assumida),
agora em chutes e não só em desvio extremo.

**Leitura honesta:** os achados 1 e 2 continuam corretos, mas não bastam.
O padrão que sobra — calibração ruim em toda a escala, com mais dado, não
menos — é mais consistente com um problema estrutural: comparar a
frequência histórica bruta do time contra a odd justa do mercado assume que
essa média é um bom estimador da probabilidade real *desse* jogo
específico, mas ignora tudo que o mercado já precifica e a média bruta não
capta (forma recente além da média da temporada, ajuste específico de
confronto, contexto tático). Pra mercados de chute/escanteio/cartão de
ligas médias como Argentina/Brasil, é possível que a odd da casa já seja
afiada o suficiente que o método atual, nesse formato, está principalmente
adicionando ruído em torno do número certo — não encontrando edge real.

**Isso NÃO foi decidido unilateralmente** — antes de qualquer mudança de
banca ou pausa, essa leitura foi levada pro Gabriel decidir o próximo passo
(reduzir stake drasticamente, pausar apostas reais até um backtest histórico
de verdade, ou continuar coletando amostra).

**Decisão (Gabriel, 03/08/2026): pausar apostas reais.** Nenhum bilhete novo
deve sair com `stake_unidades > 0` até termos um backtest histórico de
verdade — rodar o método (devig + limiar) contra uma amostra grande de jogos
já resolvidos na base (não só ao vivo, dia a dia) pra ver se a calibração
ruim se confirma fora dessa janela de 3 dias, antes de arriscar banca de
novo. Análise de jogo, varredura e registro no log continuam normalmente —
só o stake real que para.

**Pedido do Gabriel (03/08/2026): explorar mais mercados.** Só testávamos
escanteio/cartão/chutes 1T — a base tem dado pra ~50 estatísticas
diferentes (`time_jogo.csv`), a bet365 oferece 300+ linhas por jogo. Decidiu
fazer isso junto com o backtest (não expandir mercado ao vivo sem correção
de múltiplas comparações — testar 300+ hipóteses por jogo com o mesmo
limiar de 2 desvios geraria muito mais falso positivo, não menos).

### Backtest de calibração (`backtest.py`, criado 03/08/2026)

Como não temos odds históricas arquivadas (só capturamos odds do dia via
print de tela, nunca guardamos odds de jogos passados), o backtest não pode
recriar apostas antigas com odd real. Em vez disso, testa a pergunta mais
fundamental: **a frequência histórica bruta do time (o `p_hat` que alimenta
toda varredura) é um estimador estável fora da amostra?** Método: divide o
histórico de cada time em duas metades cronológicas (treino/teste), compara
`p_hat` (taxa na 1ª metade) com `p_real` (taxa na 2ª metade) pra várias
linhas e mercados, com z-score corrigido pelo erro binomial esperado das
duas metades. Cobre os mercados que o Gabriel pediu pra explorar: escanteio
e cartão em 1T/2T/ALL, chutes e chutes ao gol (shots on target) em 1T/ALL,
faltas e impedimentos em ALL. **Ainda faltam**: defesas de goleiro (é prop
de goleiro específico, não time — mesma cautela dos props de jogador) e
gols (total/handicap/ambos marcam — precisaria de um modelo tipo o rating
do basquete, não existe pro futebol ainda).

**Resultado (13.497 combinações time×mercado×linha testadas):**

Desvio-padrão do z-score agregado = 1,155 (o esperado sob a hipótese nula de
"só ruído binomial" é 1,0) — instabilidade real além do ruído de amostra,
mas **moderada, não catastrófica**. `|z|>=2,0` aconteceu em 8,4% dos casos
(esperado ~4,5%), ou seja, quase 2x mais que o normal, mas longe do
descontrole total.

**Isso varia MUITO por mercado** — a informação mais acionável do backtest:

| Mercado | z_std | % \|z\|≥2 | Leitura |
|---|---|---|---|
| Escanteio 1T | 1,01 | 5,8% | quase ideal — o mais estável de todos |
| Cartão 2T | 1,05 | 6,2% | muito estável |
| Escanteio 2T | 1,06 | 6,5% | muito estável |
| Escanteio ALL | 1,07 | 5,3% | muito estável |
| Cartão 1T | 1,07 | 6,9% | estável |
| Chutes ao gol 1T | 1,08 | 5,7% | estável |
| Impedimentos ALL | 1,10 | 7,4% | ok |
| Chutes ao gol ALL | 1,13 | 6,7% | ok |
| Cartão ALL | 1,13 | 8,9% | ok |
| **Chutes (total) 1T** | **1,20** | **10,3%** | **instável** |
| **Chutes (total) ALL** | **1,23** | **9,6%** | **instável** |
| **Faltas ALL** | **1,30** | **13,1%** | **o mais instável de todos** |

Isso bate com o que vimos ao vivo no dia 3: chutes 1T foi exatamente o
mercado que mais explodiu (Athletico 12 chutes 1T contra linha de 10,5;
Platense 11 contra linha de 7,5; três visitantes muito abaixo da linha).
O backtest agora mostra que isso não foi azar isolado — chutes (total,
diferente de chutes ao gol) é estruturalmente o mercado mais instável entre
os testados. **Escanteio e cartão, os dois mercados que mais usamos até
aqui, são exatamente os mais estáveis** — o que sugere que o problema nunca
foi a escolha desses dois mercados, e sim outra coisa.

**Essa outra coisa: regressão à média.** Tabela p_hat médio × p_real médio
por faixa:

| faixa de p_hat | p_hat médio | p_real médio |
|---|---|---|
| 0,0–0,2 | 0,118 | 0,148 |
| 0,4–0,5 | 0,454 | 0,441 |
| 0,6–0,8 | 0,707 | 0,678 |
| 0,8–1,0 | 0,889 | 0,843 |

Nas faixas extremas (muito baixo ou muito alto), `p_real` puxa pra perto da
média da população — clássica regressão à média. E é exatamente esse tipo
de valor extremo que a varredura escolhe de propósito (a linha com maior
desvio da escada). Isso é o Achado 1 (múltiplas comparações) revisitado sob
outro ângulo, mas mais fundamental: mesmo fora do contexto de "escolher a
melhor linha de uma escada", qualquer `p_hat` extremo tende a regredir na
prática — então comparar esse `p_hat` bruto direto contra a odd justa do
mercado, sem nenhum encolhimento (shrinkage) na direção da média, superestima
sistematicamente a confiança nos casos mais extremos — exatamente os casos
que a varredura prioriza.

**Próximos passos (não implementados ainda, aguardando prioridade):**
1. Priorizar escanteio e cartão sobre chutes/faltas nas próximas rodadas de
   aposta real, dado que são estruturalmente mais estáveis.
2. ~~Aplicar shrinkage no `p_hat`~~ — **implementado em 06/08/2026**, ver abaixo.
3. ~~Cobrir gols e defesas de goleiro no backtest~~ — **defesas de goleiro
   implementado em 10/08/2026** (m=35, 11,3% de redução de MSE no fold3),
   ver seção "Defesas de goleiro no backtest + varredura_auto" abaixo.
   **Gols implementado em 11-12/08/2026** — modelo Poisson de ataque/
   defesa por MLE (`modelo_gols.py`), validado só pra gols POR TIME (não
   o total combinado do jogo, que nunca bateu a baseline), ver seção
   "Modelo de gols" abaixo.
4. Só reativar `stake_unidades > 0` depois de validar o shrinkage com uma
   nova rodada de backtest.

Dados brutos salvos em `data/backtest_calibracao.csv` (13.541 linhas) pra
reanálise futura sem precisar rodar `backtest.py` de novo.

### Shrinkage implementado (06/08/2026)

`backtest.py` foi estendido pra ajustar, por mercado, o `m` (peso em
jogos-equivalentes) que minimiza erro quadrático médio de `p_hat` contra
`p_real` fora da amostra: `p_ajustado = (k + p0*m) / (n + m)`, onde `p0` é a
taxa média da população (todos os times) pra aquele mercado+linha. Ajustado
em dois splits independentes — cronológico (1ª metade → 2ª metade) e
intercalado (jogos pares → ímpares) — pra confirmar que o `m` não é artefato
de uma divisão específica. Os dois splits deram valores parecidos:

| Mercado | m (cronológico) | m (intercalado) | m usado | Redução de MSE |
|---|---|---|---|---|
| Cartão 2T | 150 | 100 | 125 | ~40% |
| Impedimento | 150 | 100 | 125 | ~40% |
| Cartão ALL | 75 | 50 | 60 | ~30% |
| Cartão 1T | 75 | 75 | 75 | ~31% |
| Faltas | 75 | 35 | 55 | ~29% |
| Escanteio 2T | 50 | 50 | 50 | ~26% |
| Escanteio 1T | 35 | 35 | 35 | ~26% |
| Chutes ao gol 1T | 35 | 25 | 30 | ~21% |
| Escanteio ALL | 25 | 25 | 25 | ~20% |
| Chutes ao gol ALL | 18 | 18 | 18 | ~18% |
| Chutes (total) 1T | 25 | 12 | 19 | ~15% |
| Chutes (total) ALL | 18 | 12 | 15 | ~15% |

**Achado extra, não esperado de início:** o split intercalado (par/ímpar)
sozinho já tem z_std=1,014 — quase perfeito — bem melhor que o cronológico
(1,155). Isso sugere que boa parte da "instabilidade" do backtest
cronológico é deriva temporal real (elenco muda, técnico muda, temporada
muda) e não só regressão à média estatística pura. E explica por que
chutes/faltas se beneficiam menos do shrinkage: há diferença real e
persistente entre times nesses mercados (alguns times realmente chutam
mais), então puxar demais pra média da população atrapalha mais do que
ajuda — o oposto de cartão/impedimento, onde os times se parecem mais entre
si e a média populacional é um guia melhor que o histórico individual
ruidoso.

**Implementado em `varredura.py`** (agora `_shared/varredura.py`):
`M_SHRINKAGE` (dict mercado→m), `shrink(k, n, p0, m)`,
`p0_populacao(tj, p, estatistica, periodo, linha)`. `avaliar_3way`/
`avaliar_2way` ganharam parâmetros opcionais (`estatistica`, `periodo`,
`p0_mais`, `p0_menos`) — se passados, o `emp` usado no gap/desv/marca é o
encolhido, com aviso `[shrink m=X: bruto=Y%]` mostrando o valor bruto ao
lado. Sem esses parâmetros, comportamento idêntico a antes (scripts antigos
não quebram).

**Teste retroativo (dois casos, para calibrar expectativa):**
- Vélez escanteio 1T "mais de 2" (real=2, empatou na linha): desv caiu de
  +2,44 pra +1,79 com shrinkage — não teria mais cruzado o limiar de 2,0.
  Exatamente o efeito pretendido nesse caso.
- Athletico chutes 1T "menos de 10,5" (real=12, perdeu feio): shrinkage
  **não** mudou a conclusão — chutes é o mercado com menor benefício de
  shrinkage (~15%, times realmente diferem entre si aqui), então esse caso
  específico não seria corrigido por essa técnica. Shrinkage melhora a
  calibração em média, não corrige todo caso individual — isso é esperado,
  não é uma falha da implementação.

### Validação final: m fixo contra split nunca visto (06/08/2026)

Todo o ajuste acima (cronológico e intercalado) foi usado pra ESCOLHER o
`m` — então testar contra esses mesmos dois splits não é validação limpa.
Pra fechar o ciclo, `backtest.py` roda um terceiro split, **fold3**
(`índice % 3 == 2` vira teste, resto vira treino — partição numa fase
diferente das outras duas, nunca usada pra decidir nada), aplica o `m` já
fixado em `M_SHRINKAGE` (sem reajustar) e mede se generaliza.

**Resultado: generaliza, com redução mais modesta que nos splits de ajuste
(esperado, esse é o número honesto).**

- MSE geral bruto → shrunk: **-8,5%** (bem menor que os 15-40% vistos nos
  splits usados pra ajustar `m` — normal, aqueles eram parcialmente
  "dentro da amostra" da escolha do `m`; esse número é o real).
- Por mercado, ranking consistente com antes: Impedimento (-21,8%), Cartão
  2T (-20,0%), Cartão 1T (-17,6%), Cartão ALL (-12,8%), Escanteio 1T
  (-11,1%), Faltas (-11,1%), Escanteio 2T (-9,9%) — todos com melhora real.
  Chutes total (1T -1,7%, ALL -0,3%) — quase não melhora, confirma de novo
  que esse mercado tem sinal real entre times, shrinkage não ajuda muito
  aqui.
- Calibração na faixa mais extrema (0,8-1,0), o núcleo do problema
  original: bruto tinha gap de -0,023 (p_hat 0,884 vs p_real 0,861);
  shrunk fechou pra -0,004 (p_shrunk 0,869 vs p_real 0,865). Faixas do meio
  (0,4-0,8), que já estavam bem calibradas, continuam bem calibradas com
  shrinkage — não piorou onde não precisava.

**Leitura honesta:** o shrinkage funciona e generaliza, mas é uma melhora
real e modesta (~8,5% de redução de erro fora da amostra), não uma solução
completa. Ainda não é evidência suficiente pra reativar `stake_unidades > 0`
sozinho — é uma correção sólida a mais, na mesma linha dos achados 1 e 2
(limiar e linha-na-moda): cada uma ataca uma fatia real do problema, nenhuma
sozinha resolve tudo. Decisão de voltar a apostar real continua em aberto
com o Gabriel.

---

## Integração de odds automatizada (06-08/08/2026)

Gabriel pediu um jeito de puxar odds automaticamente em vez de print de
tela manual. **Descartamos scraping da conta bet365 logada** — isso viola
os termos de uso da bet365 (proíbem extração automatizada/bots) e arrisca
a conta e o saldo, risco real que não vale o benefício. Caminho escolhido:
API paga de terceiro (Odds-API.io) que já coleta odds da bet365 por conta
própria, sem tocar na conta do Gabriel.

**Testado contra jogo real (Grêmio x São Paulo, Brasileirão, 07/08/2026)
antes de confiar em qualquer coisa:**

- **Ligas cobertas**: Brasileirão Série A ✓, Liga Profesional Argentina
  (Clausura) ✓, Liga MX Apertura ✓. **Copa do Brasil masculina NÃO existe**
  na base deles (só a versão feminina) — continua 100% manual.
- **Escanteio**: mercado direto e confiável — `Team Corners Home`/`Team
  Corners Away` (por time, jogo inteiro) e `Corners Totals HT` (1T, só
  combinado dos dois times, não separado).
- **Cartão**: só `Number of Cards In Match` (combinado) como mercado
  direto — não existe cartão separado por time na API.
- **Chutes**: só por jogador (`Player Shots`) — **não existe chutes total
  por time** nessa API. Continua precisando de print manual pra esse
  mercado específico — que por sinal é o mais instável no backtest (ver
  "Diagnóstico dia 3"), então a lacuna dói menos do que doeria se fosse
  escanteio ou cartão.
- **Defesas de goleiro**: mercado direto, escada completa de linhas por
  goleiro.
- **Formato**: cada mercado direto tem **uma linha só** (estilo handicap
  asiático, 2 vias, sem "exato") — diferente da escada completa (0 a 8)
  que sempre vimos no site. Isso muda qual limiar usar em `varredura.py`:
  como não há escolha entre várias linhas aqui, o certo é
  `LIMIAR_LINHA_UNICA` (1,6), não `LIMIAR_VARREDURA` (2,0) — não existe o
  problema de múltiplas comparações numa linha só.
- **Plano**: bet365 já está disponível no **plano grátis** (100
  requisições/hora) — não precisou pagar nada pra validar isso.

**Cartão por time — aproximação, não mercado direto (achado importante).**
Gabriel pediu pra automatizar tudo que desse, mesmo parcial. Tentativa:
somar a probabilidade implícita de `Player to be Booked` (prop individual
por jogador) por time, cruzando o nome do jogador com o time via histórico
em `jogador_jogo.csv`. **Testado e a soma bruta deu 9,88 cartões esperados
combinados, quase o DOBRO do que o mercado direto `Number of Cards In
Match` mostrava (5,5)** — soma de prop individual não respeita o total
real da partida, tem viés sistemático forte. Correção aplicada em
`cartoes_time_estimado()`: usa o mercado direto combinado pro **nível**
total (confiável) e a soma dos jogadores só pra calcular a **proporção**
entre os dois times (menos vulnerável ao viés de nível, já que ele deve
afetar os dois times de forma parecida) — dá números plausíveis (2,71 /
2,79 no teste, contra o bruto de 4,87 / 5,00 sem correção). Ainda assim é
uma estimativa de segunda mão — tratar com menos confiança que os mercados
diretos (escanteio, cartão combinado, defesa de goleiro).

**Arquivo criado: `odds_api.py`** (hoje em `_shared/`, ver `CONTEXTO.md` da
raiz) — cliente da API com `eventos()`, `odds_evento()`, `escanteios_time()`,
`escanteios_1t_combinado()`, `cartoes_combinado()`, `defesas_goleiro()`,
`cartoes_time_via_jogadores()` (soma bruta, não usar direto) e
`cartoes_time_estimado()` (com a correção de proporção, usar essa). Chave em
`.env` (`ODDS_API_KEY`, já no `.gitignore`).

**Plugado em `varredura_auto.py` (08/08/2026)**: script que junta
`odds_api.py` + histórico local + `varredura.py` numa tacada só — dado liga
e os dois times, acha o jogo, puxa odds reais, roda a varredura pros
mercados cobertos (escanteio por time, escanteio 1T combinado, cartão
combinado, cartão por time estimado, defesas de goleiro) e avisa que chutes
continua manual. Uso: `python varredura_auto.py brasileirao "Time A" "Time B"`.

**Bug pego no teste antes de virar recomendação real**: a primeira versão
de `serie_combinada()` (série pro escanteio 1T combinado) misturava linhas
de período `1ST` e `ALL` na mesma consulta sem separar — cada jogo entrava
duas vezes, uma com o total de 1T e outra com o total da partida inteira
(bem maior), inflando artificialmente a taxa de "mais de X" pra quase 75%.
Resultado: desvios de **+8,77 e +8,07 desvios-padrão** — números
impossíveis de acontecer por acaso, e que deveriam soar alarme na hora
(bem acima até dos +3,7/+3,9 que já tínhamos tratado como suspeitos no dia
3). Filtrado corretamente por período único, os desvios caíram pra
+1,38/+0,25 — plausíveis. Fica de lição prática do próprio Achado 3: um
desvio absurdamente alto é sinal de bug/erro de dado antes de ser sinal de
oportunidade.

Testado contra jogo real (Grêmio x São Paulo, 08/08/2026) de ponta a ponta,
saída limpa nos 5 mercados cobertos.

---

## Balanço do fim de semana 08-09/08/2026 — primeira rodada pós-shrinkage

Primeiro lote de resultados reais desde o shrinkage (06/08) e o backtest de
validação. 14 bilhetes novos resolvidos (Brasileirão + Liga Argentina, só
escanteio — mercado priorizado pelo backtest por ser o mais estável):

- **Brasileirão: 4 bilhetes, 4 ganhos (100%)**, saldo +1,00u.
- **Liga Argentina (só jogos desse fim de semana): 10 bilhetes, 7 ganhos
  (70%)**.
- **Combinado: 11 de 14 (78,6%)** — nítida melhora frente aos ~32-35% dos
  dias 1-3.

Saldo geral do projeto continua negativo (-13,34u, -45,7%) porque ainda
carrega o prejuízo dos dias 1-3 (Copa do Brasil -6,43u, Liga MX -3,99u) —
mas o lote novo, especificamente, teve desempenho muito melhor.

**Leitura honesta, mesma disciplina de sempre**: 14 bilhetes é pouco pra
provar que o shrinkage + priorização de escanteio "consertou" o método —
é só a primeira confirmação de que não piorou, e foi na direção certa. Só
escanteio (por time e combinado) foi testado nesse lote — nenhum mercado
de cartão por time nem chutes (não automatizados ainda). Não dá pra
separar quanto do resultado veio do shrinkage, quanto veio de escanteio
ser estruturalmente mais estável (achado do backtest), e quanto foi sorte
de amostra pequena. Precisa de mais rodadas antes de tratar como
validado.

**Padrão de fronteira reapareceu**: 2 dos 3 losses do lote (Independiente
x Platense, Independiente Rivadavia x Estudiantes Río Cuarto) foram
**empate exato na linha** (real=4 contra linha "menos de 4") — os dois no
mercado "escanteio 1T combinado". Esse mercado 2-vias (Asian handicap) não
tem o aviso `[EXATO ALTO]` do devig 3-vias porque não existe bucket
"exato" explícito nele — mas na prática o risco de empate na fronteira
existe do mesmo jeito quando a linha cai perto da moda da distribuição.

**Corrigido em 10/08/2026** em `avaliar_2way()` (`varredura.py`): como não
há preço de mercado pra "exato" nesse formato, o aviso agora usa a
frequência **empírica** de `v==linha` na própria série histórica, com o
mesmo `LIMIAR_EXATO_ALTO` (20%) já validado no mercado 3-vias. Testado
contra os dois casos reais que motivaram a correção: Independiente
Rivadavia (mandante) tinha 27,8% de frequência em v==4 — dispararia o
aviso; Platense (visitante) tinha 18,0% — fica abaixo do limiar. **Leitura
honesta**: a correção pega um dos dois casos conhecidos, não os dois —
optamos por manter o limiar já validado em vez de recalibrar em cima de 2
pontos de dado (isso seria overfitting no mesmo erro que o projeto evita
em outros achados). Fica como um primeiro filtro, não uma solução
completa.

---

## Armadilhas técnicas conhecidas

- **Escrita concorrente corrompeu `partidas.csv` em 03/08/2026.** Duas
  execuções do scraper rodando ao mesmo tempo (provavelmente a coleta manual
  desta sessão + o `coletar.bat` do Agendador de Tarefas do Gabriel) fizeram
  `gravar()` entrelaçar bytes de dois jogos diferentes na mesma linha —
  2 linhas corrompidas em ~7.950 (achado via checagem de órfão, jogo_id virou
  string não-numérica). Não é bug do módulo `csv` (ele escapa vírgula
  certinho) — é falta de lock entre processos. **Corrigido**: `scraper.py` e
  `scraper_basquete.py` agora pegam um lock de arquivo (`data/.coleta.lock` /
  `data_basquete/.coleta.lock`, criação exclusiva `O_EXCL`) no início do
  `main()` e liberam no fim — uma segunda execução espera em vez de escrever
  junto. Se um `.coleta.lock` ficar travado depois de um crash, apagar manual.
  As 2 linhas corrompidas foram removidas de `partidas.csv`; os jogos que
  elas deveriam representar não foram identificados e não foram recoletados
  (perda aceita, é uma fração ínfima da base).
- **Sempre `curl_cffi`, nunca `requests`** — 403 imediato
- Pausa de 1,5 a 3s entre requisições. Não diminuir
- IDs de torneio confirmados direto na API (`/unique-tournament/{id}`):
  Brasileirão **325**, Premier League **17**, Copa do Brasil **373**,
  Libertadores **384**, Sul-Americana **480**, La Liga **8**, Liga
  Profesional Argentina **155**, Liga MX Apertura **11621**, Liga MX
  Clausura **11620**, WNBA **486** (basquete, torneio_id 18949 aparece na
  busca como "WNBA Commissioner's Cup" — **não confundir**, é outra
  competição). Outros IDs que aparecerem nos scrapers além desses **não
  foram verificados** — conferir antes de coletar campeonato inteiro.
- **`/unique-tournament/{id}/season/{s}/events/round/{n}` não funciona em
  mata-mato.** Devolve 404 mesmo pra rodada que o endpoint `/rounds` lista
  como válida (visto na Copa do Brasil — provavelmente jogo remarcado quebra
  a suposição de 1 rodada = 1 leva de jogos). Usar paginação
  (`/events/last/{pagina}`, olhar `hasNextPage`) em vez de iterar rodada —
  funciona pros dois formatos e é o que o `scraper.py` faz agora.
- Liga europeia usa formato de temporada `25/26`, não `2026`. O matcher aceita
  os dois, mas a temporada "atual" retornada pela API pode ser a que ainda não
  começou — pedir a anterior explicitamente
- Campeonatos diferentes **não podem ser misturados numa média só** (árbitro de
  CONMEBOL é outro pool, ritmo diferente). Coletar junto, analisar separado pela
  coluna `campeonato`
- Cartão de comissão técnica vem com estrutura diferente no `incidents` — está
  sendo excluído via coluna `de_banco`. Manter consistente
- A pasta `.git` é oculta no Windows. Nunca copiar pasta de projeto Git sem ela
  (causou repositório corrompido nesta sessão)

---

## Captura automática da odd de fechamento / CLV (10/08/2026)

Fechava a lacuna do item 3 de "O que falta construir": faltava o campo odd
de fechamento, citado ali como "o sinal mais confiável de que o modelo
funciona" — mais confiável que o saldo bruto acumulado, que só vira sinal
de verdade depois de dezenas de bilhetes. Até aqui `odd` só guardava o
preço no momento em que o bilhete foi dado; não existia nada pra medir CLV
(closing line value), o padrão-ouro em apostas esportivas pra saber se um
modelo bate o mercado, independente do resultado de cada jogo isolado.

**O que foi implementado:**

- `data/log_apostas.csv` ganhou a coluna `odd_fechamento` (logo depois de
  `odd`), vazia até ser capturada.
- `fechamento.py` (novo): varre bilhetes pendentes reais (`categoria !=
  "cancelado"`, ou seja, exclui as "observação não apostada" de mercado 1T
  combinado), acha o jogo via `odds_api.buscar_evento()`, e se o apito
  estiver a até `JANELA_HORAS=2` horas de distância, captura o preço atual
  via `escanteios_time()` e grava em `odd_fechamento`. Sobrescreve a cada
  rodada — a última captura antes do jogo sair da lista de eventos futuros
  da API é o fechamento de fato. **Só cobre o mercado "Escanteio" por time**
  (único em uso real no log hoje) nas três ligas que a Odds-API cobre
  (Brasileirão, Liga Profesional Argentina, Liga MX Apertura) — outro
  mercado ou liga é pulado com aviso, não quebra o script.
- `python analise.py saldo` ganhou a seção "CLV (odd vs. fechamento)":
  `clv_pct = (odd/odd_fechamento - 1) * 100` por bilhete, média geral, % que
  bateu o fechamento — conta tanto bilhetes já resolvidos quanto pendentes
  que já têm fechamento capturado (o CLV existe antes mesmo do jogo acabar).
- `odds_api._carregar_key()` agora lê `ODDS_API_KEY` do ambiente antes de
  cair pro `.env` local, pra funcionar tanto local quanto via secret do
  GitHub Actions.
- `.github/workflows/fechamento.yml` (novo): roda `fechamento.py` a cada 30
  minutos (`workflow_dispatch` também disponível pra rodar manual), commita
  `data/log_apostas.csv` se algo mudou — mesmo padrão do `coleta.yml`
  diário já existente.

**Achado no meio da implementação, que mudou o plano:** o repositório
`gabbb22/bet-analise` estava **público** no GitHub, e a maior parte do
projeto (este arquivo, `odds_api.py`, `varredura.py`, `backtest.py`,
`data/log_apostas.csv` — histórico real de apostas) nunca tinha sido
commitada, só existia local. Automatizar via Actions exige publicar pelo
menos o necessário pra essa feature (`odds_api.py`, `fechamento.py`,
`analise.py`, `data/log_apostas.csv`, o novo workflow, este arquivo).
Decisão do Gabriel (10/08/2026): **tornar o repo privado antes de
publicar**. Repo privado consome as 2.000min/mês grátis do Actions (repo
público é ilimitado) — por isso o cron ficou em 30min, não 15, pra deixar
folga pro `coleta.yml` diário (~1.440min/mês estimado pro fechamento).

**Limitação conhecida, não é bug:** se a linha da API mudar entre o momento
do bilhete e a captura de fechamento, `fechamento.py` ainda captura o preço
mas avisa no console — CLV nesse caso vira aproximado (compara preços de
linhas ligeiramente diferentes), não uma comparação perfeita da mesma
seleção exata. Mercados fora do escanteio por time (cartão, chutes, 1T
combinado) e Copa do Brasil continuam sem captura automática de fechamento
— mesma lacuna que já existia pra odds ao vivo (ver seção acima).

## Defesas de goleiro no backtest + varredura_auto (10/08/2026)

Item 3 de "O que falta construir" ("cobrir gols e defesas de goleiro no
backtest quando houver modelo pra eles") estava marcado como bloqueado.
Investigando pra decidir o próximo passo, achamos que **o dado já existe**:
`time_jogo.csv` tem "Goalkeeper saves" (23.541 linhas, período ALL) desde
sempre, só nunca tinha entrado em `backtest.py`/`M_SHRINKAGE`. Gols não têm
o mesmo caminho fácil — só existem como placar em `partidas.csv`
(`gols_mandante`/`gols_visitante`), não como série de time_jogo.csv, e
modelar isso direito pede uma abordagem diferente (tipo Poisson de
ataque/defesa) da que o resto do projeto usa — **deixado de fora por ora**,
é decisão de modelagem grande demais pra tomar sem o Gabriel.

**Defesas de goleiro, o que foi feito:**

- Adicionado `("Goalkeeper saves", "ALL")` a `MERCADOS` em `backtest.py`.
  Resultado: m=35 estável nos dois splits de ajuste (20,8% cronológico,
  26,1% intercalado — mesma faixa de "Corner kicks ALL"). Validado contra
  o split fold3 (nunca usado pra ajustar m): **11,3% de redução de MSE**,
  no meio da faixa dos outros mercados já validados (5,9%–21,6%). Entrada
  `("Goalkeeper saves", "ALL"): 35` adicionada a `M_SHRINKAGE` em
  `varredura.py`.
- `odds_api.defesas_goleiro()` só capturava o preço "mais" (`over`) —
  sem o "menos" não dava pra devigar. Estendido pra capturar os dois
  lados, formato `(linha, odd_mais, odd_menos)`.
- `varredura_auto.py`: a seção de goleiro só imprimia a escada de linhas
  sem avaliar contra nada. Agora mapeia o nome do goleiro (vindo da
  Odds-API) pro time via `odds_api._jogador_time_lookup()` (mesmo
  mecanismo já usado pra cartão por time), decide o lado (mandante/
  visitante) comparando com os times do jogo, e roda `avaliar_2way()`
  contra a série histórica de "Goalkeeper saves" **do time** (com
  shrinkage m=35).
- **Limitação sendo assumida conscientemente**: a série histórica é por
  TIME, não por goleiro específico — `time_jogo.csv` não separa qual
  goleiro jogou cada partida. A aproximação assume que o goleiro titular
  atual concentra a maior parte dos jogos históricos do time (razoável pra
  goleiros fixos como Fábio no Fluminense ou Weverton no Palmeiras — 148-197
  jogos no posto — mas quebra se o time trocou de titular recentemente).
  Aviso impresso toda vez que a seção roda, mesmo espírito do aviso já
  existente em `cartoes_time_estimado()`.
- **Testado**: backtest com números reais acima; a avaliação em
  `varredura_auto.py` foi testada com histórico real (Fábio/Fluminense,
  Weverton/Palmeiras) e odds sintéticas, pipeline completo sem erro. Não
  foi possível testar com odds AO VIVO ainda -- o mercado "Goalkeeper
  Saves" não estava disponível pra nenhum jogo checado (Fluminense x
  Palmeiras a 5 dias do apito, Talleres x Lanús a 1 dia) -- parece que a
  bet365 só posta esse prop bem perto do apito. Validar contra jogo real
  na próxima vez que `varredura_auto.py` rodar perto o suficiente de um
  jogo que tenha esse mercado.

## Ficha de jogador + bug real de identidade corrigido (10/08/2026)

Item 1 de "O que falta construir" ("escada de probabilidade acumulada,
frequência observada E modelo Poisson lado a lado, faixa de confiança,
odd justa por linha, ordenar por vantagem sobre a casa") implementado em
`analise.py`: `python analise.py ficha "Jogador" [--estatistica chutes]
[--time "Time"]`. Generalizado pra qualquer estatística contável de
`jogador_jogo.csv` (`chutes`, `chutes_no_gol`, `faltas`, `desarmes`,
`impedimentos`, `gols`, `assistencias` — ver `ESTATISTICAS_JOGADOR`), não
só chutes. Usa histórico completo do jogador (diferente do `chutes()` já
existente, que só olha os últimos N jogos — mantidos os dois, propósitos
diferentes: forma recente vs. baseline completo). Se receber
`odds_mercado` (dict linha→odd), calcula vantagem sobre a casa e ordena
por ela; sem isso (uso local, sem odd ao vivo), ordena por probabilidade
observada e deixa isso explícito.

**Não implementado**: cruzar automaticamente com odd ao vivo de prop de
jogador. A Odds-API tem o mercado "Player Shots" (citado no header de
`odds_api.py` desde 08/08, nunca virou função) mas não testamos contra
payload real ainda — implementar isso sem ver a resposta de verdade da
API arrisca parsing errado e silencioso, o mesmo erro que o projeto já
evitou em outros lugares (ver bug do escanteio 1T combinado misturando
períodos, 08/08). Fica como próximo passo natural quando alguém puder
testar contra um jogo perto do apito.

**Bug real achado testando (não anedota, achado de verdade)**: nomes/
apelidos comuns no futebol brasileiro (ex: "Vitinho", "Pedro Henrique")
batem com **vários jogadores DIFERENTES** — pessoas diferentes, times
diferentes, `jogador_id` diferente, mesmo string em `jogador`.
`chutes()` (já existente antes de hoje) e a primeira versão de
`ficha_jogador()` agrupavam só pela string `jogador`, o que **misturava
estatística de pessoas diferentes numa única série** — testado com
"Vitinho": 11 jogadores distintos (982405 Internacional, 1066721
Fortaleza/Tijuana/San Luis, 914477 Botafogo, 242054 Corinthians/
Flamengo, entre outros) todos contados juntos. Isso invalidava qualquer
probabilidade calculada em cima — não é um problema teórico, é um bug que
teria dado número errado pra decisão real.

**Corrigido**: `_resolver_jogador()` (novo, usado por `chutes()` e
`ficha_jogador()`) agora resolve por `jogador_id` único, não só pela
string do nome. Nome ambíguo (mais de um `jogador_id` batendo) sai com a
lista de candidatos (time mais recente + contagem de jogos) em vez de
escolher silenciosamente ou misturar — mesma filosofia de "nunca
esconder incerteza" do resto do projeto. Adicionado `--time` em `chutes`/
`ficha` pra desambiguar (ex: `--time "Internacional"`). Testado contra os
dois casos reais (Vitinho, Pedro Henrique) — lista corretamente os
candidatos e resolve certo com `--time`.

## Desfalques/ausências automáticos em varredura_auto.py (10/08/2026)

Pesquisando fonte de dado pra automatizar o critério 5 (motivo nomeável
pra divergência — desfalque, suspensão, etc.), achado: o endpoint que **já
usamos** (`api.sofascore.com/event/{id}/lineups`, mesmo que gera
`jogador_jogo.csv`) devolve um campo `missingPlayers` por time, com nome,
posição e motivo em texto (`"Cruciate Ligament Injury"`, `"Appendicitis"`,
etc.) — e devolve isso mesmo pra jogos **dias antes do apito**, não só
depois. Testado ao vivo antes de implementar: Fluminense x Palmeiras (5
dias no futuro) já listava 3 desfalques do Fluminense e 4 do Palmeiras,
com motivo estruturado. **Zero custo, zero integração nova** — é o mesmo
provedor, mesmo `jogador_id` já usado em `jogador_jogo.csv`, só nunca
tínhamos lido esse campo específico.

**Implementado:**

- `scraper.py`: `eventos_futuros()` (espelha `eventos_temporada()`, mas
  via `/events/next/{pagina}` — jogos agendados, não resultados),
  `buscar_evento_futuro()` (acha o jogo por nome de time — match exato,
  não precisa de fuzzy como `odds_api.buscar_evento()`, porque aqui o
  nome já vem no mesmo formato que `partidas.csv` usa, mesma fonte),
  `desfalques()` (extrai `missingPlayers` de `/lineups`, dos dois lados).
- `varredura_auto.py`: nova seção "DESFALQUES / AUSÊNCIAS" impressa antes
  dos mercados de odds, pros dois times do jogo. Mostra se a escalação já
  está **confirmada** (Sofascore geralmente fecha ~1h antes do apito) ou
  ainda é **projeção** baseada em lesão/suspensão conhecida (pode mudar
  até lá) — usar com essa ressalva, não como verdade final enquanto não
  confirmada.
- **Testado contra 2 jogos reais** (Fluminense x Palmeiras — com
  desfalques; River Plate x Argentinos Juniors — sem nenhum, caso limpo
  também testado) — funciona nas duas ligas, formato de saída claro nos
  dois casos.

**Não fechado ainda**: essa informação aparece só como leitura pro
Gabriel, não entra em nenhum cálculo de probabilidade automaticamente —
continua sendo o critério 5 do checklist, julgamento humano, só que agora
com o dado na tela em vez de precisar procurar notícia manualmente.

**Achado colateral publicando `scraper.py` (nunca tinha sido commitado):
a coleta diária automática (`coleta.yml`) só cobria Brasileirão.**
`python scraper.py` sem `--campeonato` cai no default (`brasileirao`), e o
workflow nunca passava esse argumento — nenhuma outra liga era coberta
pela coleta automática, só por rodada manual local. **Primeira correção
(errada pela metade)**: limitei o loop às 3 ligas com odds automatizadas
(brasileirao, liga-argentina, liga-mx-apertura) — confundindo "tem odds
automatizada" com "é liga que a gente opera", contradizendo o próprio
precedente de Copa do Brasil (sem odds automatizada, mas ainda coletada e
apostada com print manual). Gabriel notou jogos de Libertadores do dia
ficando de fora. **Corrigido de novo**: `coleta.yml` roda todas as 8
competições de `COMPETICOES` em `scraper.py` (brasileirao, copa-do-brasil,
libertadores, sul-americana, liga-argentina, liga-mx-apertura,
liga-mx-clausura, mls) — todas já tinham centenas de jogos coletados
manualmente antes, exceto `premier-league` (0 jogos até agora, só
referência de teste de modelo nunca efetivamente usada, ver "O que falta
construir" item 2 — deixada de fora). `timeout-minutes` subiu de 50 pra 90
pra dar folga com mais competições no loop.

## Bug de mistura de campeonato em varredura_auto.py (11/08/2026)

**Achado pelo Gabriel avaliando Fluminense x Independiente Rivadavia
(Libertadores, mata-mato)**: o número de amostra mostrado (n=34 pro
Independiente Rivadavia) não batia com a realidade — o time só tem 6
jogos de Libertadores no total. Investigando: `serie()`/`serie_combinada()`
em `varredura_auto.py` (existiam desde 08/08/2026, nunca tinham filtro de
campeonato) juntavam **todos os campeonatos do time numa série só** — o
n=34 era na prática 64 jogos de Liga Profesional Argentina + 6 de
Libertadores, dominado pelo campeonato errado pro jogo em questão. Isso
viola a regra já documentada em "Armadilhas técnicas conhecidas"
("campeonatos diferentes não podem ser misturados numa média só — árbitro
de CONMEBOL é outro pool, ritmo diferente").

**Alcance do bug**: não era só Libertadores — qualquer time que joga mais
de uma competição rastreada ao mesmo tempo (comum: time grande joga liga
doméstica + copa continental na mesma janela) tinha a série contaminada
desde que `varredura_auto.py` existe. Ficou mais visível agora porque a
coleta multi-liga (10-11/08) trouxe muito mais jogo de Libertadores/Copa
do Brasil/Sul-Americana pro histórico local.

**Corrigido**: `serie()` e `serie_combinada()` agora exigem `campeonato`
como parâmetro obrigatório e filtram por ele antes de calcular a série.
`main()` resolve o nome do campeonato via `COMPETICOES[args.liga][1]`
(mesmo dict de `scraper.py`) e passa pra todo lugar que usa essas duas
funções. O relatório agora imprime explicitamente qual campeonato está
filtrando, pra nunca mais ficar implícito.

**Testado contra o próprio caso que motivou a correção** (Fluminense x
Independiente Rivadavia, Libertadores): depois do fix, escanteio por time
e defesas de goleiro não mostram nada pros dois times — amostra
específica de Libertadores insuficiente pros dois (Fluminense com
histórico maior mas ainda abaixo do piso quando separado por lado
mandante/visitante, Independiente Rivadavia com n=6 total). Isso confirma
que o "sinal" mostrado antes do fix (desvio +3.37 no Independiente
Rivadavia) era artefato da mistura de campeonato, não vantagem real —
**nenhum bilhete foi dado nesse jogo**, decisão correta na prática mesmo
antes do fix estar pronto (cautela documentada na conversa, não só código).

`p0_populacao()` (usado pro shrinkage) continua sem filtro de campeonato,
de propósito — isso não mudou. `backtest.py` (que calibrou os valores de
`M_SHRINKAGE`) também nunca filtrou por campeonato, então o "m" não muda;
só a série bruta do time (k, n) que entra no shrink() ficou mais precisa.
Se algum dia isso virar problema (population mix também precisar ser
por-campeonato), é uma decisão separada, maior, não incluída aqui.

## Modelo de gols (11-12/08/2026)

Item 3 do roadmap ficou bloqueado desde o início: gols não tem série
pronta em `time_jogo.csv` como escanteio/cartão/chutes, só o placar em
`partidas.csv`. É um problema estruturalmente diferente do resto do
projeto — o gol esperado de um jogo depende do ataque de UM time E da
defesa do OUTRO ao mesmo tempo, então os times precisam ser ajustados em
conjunto (por máxima verossimilhança), não isoladamente por frequência
histórica.

**Escolha do Gabriel**: modelo Poisson de ataque/defesa ajustado por MLE
(mesmo paradigma do Dixon-Coles), em vez de uma versão simplificada por
razão de médias — mais rigoroso, custou uma dependência nova (`scipy`).

**Modelo** (`modelo_gols.py`), por competição, nunca misturando (mesma
disciplina do fix de mistura de campeonato):
`λ_mandante = exp(ataque[mandante] + defesa[visitante] + home)`,
`λ_visitante = exp(ataque[visitante] + defesa[mandante])`. Ponderado por
decaimento exponencial no tempo (jogo recente pesa mais, parte do método
Dixon-Coles original). **Não implementado**: a correção de correlação em
placares baixos (o "ρ" que dá nome ao Dixon-Coles completo) — só entra se
o backtest mostrar viés específico em 0x0/1x0/0x1/1x1.

**Checagem de sanidade** (Brasileirão): Flamengo/Palmeiras/Botafogo no
topo do ataque com defesa forte (negativa), Sport/Chapecoense/América-MG
no fundo da defesa — bate exatamente com a realidade do futebol
brasileiro, sem ajuste manual nenhum. Vantagem de mando +0,32 em log
(≈38% mais gols em casa), dentro da faixa esperada pela literatura.

**Validação — resultado real, não escondido**: a primeira versão (sem
shrinkage nos parâmetros) **não bateu a baseline ingênua** (média da liga
sem ajuste por time) em nenhum teste — MSE piorou entre -1% e -5%.
Diagnóstico: 60 parâmetros ajustados em 1.301 jogos de treino, mesmo
problema de regressão à média que já apareceu em todo canto do projeto
(shrinkage de escanteio/cartão/goleiro), só que aqui dentro de um MLE em
vez de uma razão k/n direta. **Corrigido com penalidade L2** (`lambda_reg`,
encolhe ataque/defesa em direção a 0) — mas mesmo com a grade de 0 a 300
testada, o **total combinado do jogo nunca superou a baseline** (melhor
caso: empate, ~0,0%). Trocando a métrica pra **gols por time** (mandante
e visitante avaliados separados, não a soma): aí sim bateu, de forma
consistente — **+2,6% de redução de MSE no Brasileirão** (`lambda_reg≈10`)
e **+0,4% na Liga Argentina** (`lambda_reg≈20-40`), positivo em toda a
grade testada nas duas ligas. `LAMBDA_REG_PADRAO=20` fixado como
meio-termo entre as duas — não calibrado por competição individualmente
ainda (mesma simplificação inicial que `M_SHRINKAGE` teve antes de virar
tabela por mercado).

**Leitura honesta**: ganho real mas modesto, mesmo padrão do shrinkage
geral (8,5%) — não é solução completa, é uma correção real numa fatia do
problema. E só vale pra gols **por time**; o total combinado do jogo
continua sem edge demonstrado, não usar pra decidir bilhete.

**Integração**:
- `odds_api.py`: `gols_totais()` (mercado "Totals", total do jogo — escada
  completa, não confundir com por-time, **bug real cometido e corrigido
  na hora**: a primeira versão de `varredura_auto.py` comparou a previsão
  de UM time contra a odd do TOTAL combinado, gerando gaps absurdos de até
  -50pp — pego no próprio teste antes de documentar, nunca chegou a ser
  commitado assim) e `gols_time()` (mercados "Team Total Goals Home/Away",
  por time — nem sempre disponível, testado e confirmado ausente em pelo
  menos 1 jogo real, tratado como opcional, não erro), `ambos_marcam()`
  ("Both Teams To Score").
- `varredura_auto.py`: nova seção "GOLS", com aviso explícito de que a
  probabilidade vem de modelo (sem erro padrão formal calculado ainda,
  diferente de todo outro mercado do relatório) e cita os números reais do
  backtest. Testado contra 2 jogos reais (Fluminense x Palmeiras — mercado
  por time indisponível, tratado sem quebrar; River Plate x Argentinos
  Juniors — mercado disponível, gaps pequenos e plausíveis, +8,0pp no
  máximo).

## Varredura de bugs (12/08/2026)

Gabriel pediu uma varredura geral pra achar bugs e deixar o fluxo mais
limpo, com o objetivo de melhorar a taxa de acerto (12/19 = 63,2% depois
do shrinkage, meta qualitativa de 75%). **Registro importante feito na
hora**: limpar bug deixa o sistema correto, não necessariamente mais
certeiro — os bugs achados aqui faziam o sistema mostrar um número errado
com confiança, o que é diferente de aumentar a vantagem real sobre a casa.
O que historicamente moveu taxa de acerto neste projeto foi calibração
estatística (shrinkage, limiar de múltiplas comparações), não limpeza de
código isolada. E 12/19 continua pequeno demais pra virar meta técnica —
tratado como norte qualitativo, não número a perseguir.

Achados 3 bugs reais, todos recorrência de um problema já corrigido em
OUTRO lugar do código — a correção nunca foi replicada pra todo canto que
tinha o mesmo padrão:

1. **`analise.py::escanteios()`** misturava todos os campeonatos numa
   média só — mesmo bug de `serie()`/`serie_combinada()` (corrigido em
   `varredura_auto.py`, 11/08/2026), nunca propagado pra cá. Testado:
   Palmeiras mostrava 3,07 escanteios 1T misturado, contra 3,16
   (Brasileirão, n=174) / 2,46 (Libertadores, n=39) / 4,43 (Copa do
   Brasil, n=7) separados — até 22% de diferença. **Corrigido**:
   `--campeonato` agora obrigatório.
2. **`analise.py::arbitros()`/`cartoes_arbitro()`** tinham o mesmo
   problema — 103 dos 283 árbitros da base (36%) apitam mais de uma
   competição rastreada, misturando ritmo de disciplina doméstico com
   continental (CONMEBOL), a mesma regra que o próprio `CONTEXTO.md` já
   documentava ("Armadilhas técnicas conhecidas") mas não estava aplicada
   aqui. **Corrigido**: `--campeonato` agora obrigatório nos dois.
3. **`odds_api.py::_jogador_time_lookup()`** tinha o mesmo defeito do "bug
   do Vitinho" (achado e corrigido em `analise.py::_resolver_jogador()`,
   10/08/2026) — mapeava nome de jogador pro time mais frequente no
   histórico, não por `jogador_id`. Usado por `cartoes_time_via_jogadores()`
   e pela seção de goleiro de `varredura_auto.py`. 602 nomes normalizados
   (5,3% da base) correspondem a mais de uma pessoa real ("Vitinho" bate em
   17 jogadores diferentes). **Corrigido com abordagem diferente da de
   `analise.py`** (lá o usuário digita o nome e pode ser questionado com
   `--time`; aqui o nome vem pronto do texto da odd ao vivo, sem chance de
   perguntar) — `_time_do_jogador(nome, [mandante, visitante])` restringe
   a busca aos dois times do jogo sendo avaliado: resolve se só um dos
   dois bate no histórico daquele nome, retorna `None` (não adivinha) se
   nenhum bate ou se os dois batem (dois jogadores reais com o mesmo
   apelido, um em cada time do próprio jogo). Testado: nome ambíguo com
   candidato nos dois times → `None` corretamente; nome ambíguo mas só um
   time candidato tem histórico → resolve certo; caso normal (Fábio/
   Fluminense) → sem regressão.

**Não incluído nessa rodada** (fora de escopo, documentado em vez de
ignorado silenciosamente): `p0_populacao()`/`backtest.py` continuam sem
filtro de campeonato no cálculo da população de shrinkage — decisão já
registrada como separada em 11/08/2026, não é bug novo.

## Ligas europeias adicionadas (12/08/2026)

Temporada 26/27 das principais ligas europeias começando em breve — Gabriel
pediu pra puxar histórico antes do início, mesmo tratamento que Brasileirão/
Libertadores já têm. Adicionadas 7 competições a `COMPETICOES`
(`scraper.py`), IDs confirmados via busca direta no Sofascore
(`/search/all`) e checados contra `/unique-tournament/{id}` (nome + país)
antes de entrar — mesma disciplina já documentada:

| Liga | id | País |
|---|---|---|
| Premier League | 17 | England (já existia em `COMPETICOES`, mas nunca tinha sido coletada) |
| UEFA Champions League | 7 | Europe |
| UEFA Europa League | 679 | Europe |
| LaLiga | 8 | Spain |
| Serie A | 23 | Italy |
| Bundesliga | 35 | Germany |
| Ligue 1 | 34 | France |

**Achado antes de coletar**: essas 7 ligas usam formato de temporada
dividido "AA/AA" (ex: "Bundesliga 25/26"), diferente do ano cheio que
Brasileirão/Copa do Brasil usam. `temporada_por_ano()` já lida com isso
sem mudança de código — testado e confirmado que passar o ano com 2
dígitos (`--temporada 25`) resolve pra "25/26" corretamente, porque o
matcher já compara substring contra `name` e `year` (mesmo mecanismo
documentado em "Armadilhas técnicas conhecidas" pra Liga MX/Premier
League). **Cuidado pra quem for coletar manualmente**: `--temporada 2025`
(ano cheio) NÃO bate com nada nessas ligas — precisa ser `--temporada 25`.

**Bundesliga tinha 2 IDs candidatos** (35 e 149), os dois retornando
"Bundesliga"/Germany — desambiguado por profundidade de histórico (id=35
com 57 temporadas bate com a Bundesliga real, fundada em 1963; id=149 só
tinha 19, claramente outra coisa/duplicata). Ligue 1 teve candidato falso
óbvio (id=18477 = Ligue 1 da Guiné, não da França).

**Coleta**: 5 temporadas por liga (26/27 atual + 4 passadas, 25/26 a
21/22) rodando em background — volume grande (ligas de 18-20 times, muito
maior que Brasileirão) esperado levar bem mais que as coletas anteriores
(Libertadores, 3 temporadas, ~30min). `coleta.yml` atualizado pra incluir
as 7 no loop diário daqui pra frente, `timeout-minutes` subiu de 90 pra
120.

## Footverse -- dado avançado de jogador (12/08/2026)

Gabriel achou um projeto indie (`footverse.sahilgdwn.workers.dev`, autor
Sahil Gidwani) com dado de jogador/time muito mais rico do que o Sofascore
dá pra jogador: **136 colunas por jogador** — xG, xA, carries progressivos,
ações defensivas classificadas (proativa/reativa), e o que mais faltava no
projeto até agora: **estatística de goleiro POR GOLEIRO** (defesas feitas,
% de defesa, gols evitados vs. xG enfrentado, xGOT sofrido) — até aqui só
tínhamos estatística de TIME pra isso (`time_jogo.csv`), aproximação
documentada como limitação conhecida na feature de goleiro (10/08/2026).

**Fonte não-oficial, sem contrato**: projeto pessoal, sem chave de API,
sem termo de uso visível, sem SLA — Gabriel autorizou integrar mesmo
assim, ciente de que pode sumir ou mudar de formato sem aviso (diferente
de Sofascore/Odds-API, que já são dependências mais estabelecidas do
projeto).

**Cobertura**: só as ligas europeias + MLS (Bundesliga, Championship,
LaLiga, League One/Two, Ligue 1, MLS, Premier League, Saudi Pro League,
Serie A, Champions League, Conference League, Europa League, Women's
Super League) — **não cobre Brasileirão/Liga Argentina/Liga MX/
Libertadores**, que continuam só com o que o Sofascore dá. Dado é
**agregado por temporada** (snapshot diário), não série jogo-a-jogo como
todo o resto do projeto usa.

**`footverse.py`** (novo): `manifest()` resolve a cadeia `latest.json` →
`manifest.json` (ponteiro pro snapshot mais atual), `jogadores(liga)`/
`times(liga)` carregam o shard da liga como DataFrame (formato de origem
é colunar, não por linha), `jogador(nome, liga, time=None)` resolve nome
pra uma linha só — mesma disciplina de segurança já usada no projeto pra
nome ambíguo (retorna `None` e lista os candidatos em vez de adivinhar se
mais de um bate, mesmo raciocínio do fix do "Vitinho"/`_time_do_jogador`).
Cache local em `data_footverse/` (12h de TTL, fora do git) — fonte indie
sem SLA não deveria ser martelada a cada consulta, e dá resiliência se o
site cair (usa cache velho em vez de quebrar).

**Testado contra dado real**: Haaland (Man City, 27 gols, xG 25.39, 2958
min) e Salah (Liverpool, 7 gols, xG 8.16) batem com a temporada 2025-26
real. Alisson (goleiro, Liverpool): 57 defesas, 64,77% de aproveitamento,
-3,31 gols evitados vs. esperado — primeiro dado de goleiro individual
real que o projeto tem.

**Não implementado ainda**: nenhuma dessas 7 ligas europeias tem odds ao
vivo integradas (`LIGAS_SUPORTADAS` em `odds_api.py` só cobre Brasileirão/
Liga Argentina/Liga MX Apertura/Libertadores) — então não há ainda onde
plugar esse dado numa avaliação de bilhete real via `varredura_auto.py`.
Por ora serve como ferramenta de consulta/scouting (`python footverse.py
jogador "Nome" --liga premier-league`) até essas ligas terem odds
automatizadas ou alguém decidir apostar nelas com print manual.

## Bilhete paper trading (13/08/2026)

Gabriel pediu bilhete extra em jogos que ele NÃO vai apostar de verdade —
só pra acumular amostra mais rápido e medir acertividade/pontos de
melhoria. Isso muda o log de apostas de "só o que é real" pra "real +
acompanhamento", então precisava separar isso estruturalmente antes de
gerar qualquer bilhete novo — misturar os dois no saldo geral seria
exatamente o tipo de contaminação de dado que a varredura de bugs desta
semana existiu pra evitar.

**`log_apostas.csv` ganhou a coluna `tipo`** (`real` | `paper`), backfill
automático pras 86 linhas existentes como `real`. `analise.py::saldo()`
agora filtra por `tipo=='real'` em TODAS as contas principais (saldo
geral, por campeonato, por categoria, pendentes) e tem uma seção
**separada e claramente rotulada** pra paper (`_saldo_paper()`) no fim do
relatório — nunca aparecem misturados.

**`varredura_lote.py`** (novo): varre todos os jogos futuros das 4 ligas
com odds ao vivo (Brasileirão, Liga Argentina, Liga MX Apertura,
Libertadores), pula confronto que já está no log, aplica só os
**critérios quantitativos** (2: odd > justa; 3: desvio ≥ limiar; 4:
amostra mínima, já embutido em `avaliar_2way`) nos mercados de escanteio
por time, escanteio 1T combinado e gols por time — **sem** critério 1
(momento/confronto direto) nem critério 5 (motivo nomeável), que exigem
julgamento humano e não escalam pra lote grande. Decisão consciente, não
descuido: registrado assim de propósito pra dar pra comparar depois se o
lote "só quantitativo" (paper) performa diferente do lote "5 critérios
completos" (real) — isso testa, com dado de verdade, se momento/motivo
nomeável realmente adicionam alguma coisa.

**`avaliar_2way()` (`varredura.py`) ganhou retorno estruturado** (antes só
imprimia) — mudança aditiva, não quebra nenhum uso existente, necessária
pra `varredura_lote.py` decidir programaticamente o que registrar sem
duplicar a lógica de cálculo (regra já estabelecida no projeto: "usar
sempre varredura.py, nunca colar a lógica de novo").

**Dois bugs reais pegos no próprio dry-run, antes de registrar qualquer
coisa** (por isso sempre rodar sem `--registrar` primeiro):
1. `avaliar_2way()` sempre calcula o gap em cima do lado "mais" — gap
   negativo significa que o valor de verdade está no "menos" (que
   acontece mais do que o justo sugere), não que "mais" é ruim. A
   primeira versão do script registrava sempre "mais" com `o_mais`,
   mesmo quando o desvio era negativo — 5 dos 10 candidatos do primeiro
   lote saíram com lado/odd errados. Corrigido com `_lado_e_odd()`.
2. Dois candidatos do mesmo jogo/mercado/time/lado (Pachuca gols menos
   1.5 e menos 2.5) são a mesma escada, mesma regra de correlação já
   estabelecida no projeto — corrigido com `_remover_redundantes()`,
   agora automático.

**Lote de 13/08/2026**: 9 bilhetes paper registrados (Liga Argentina e
Liga MX Apertura — Brasileirão e Libertadores não tiveram candidato
dentro da janela de 7 dias). Janela de 7 dias existe pra não estourar o
limite de 100 req/hora da Odds-API (free tier, compartilhado com
`fechamento.yml` — bateu o limite na primeira tentativa do lote
completo sem janela).

**Cadência decidida pelo Gabriel (13/08/2026): no máximo 1x por dia,
idealmente mais perto de 1x por semana.** Motivo: `varredura_lote.py`
compete pela mesma cota de 100 req/hora da Odds-API que `fechamento.yml`
usa pra capturar odd de fechamento (CLV) — que é o dado mais importante
do sistema hoje. Rodar o lote toda hora/dia sem necessidade arrisca
sufocar a captura automática de CLV. Testado na prática: rodar de novo
~30min depois da primeira vez já estourou o limite. **Sempre rodar sem
`--registrar` primeiro, revisar os candidatos, só então registrar** —
os 2 bugs reais do lote de 13/08 (lado invertido, escada redundante) só
foram pegos porque o dry-run foi revisado antes de escrever no log.

## Esquema de segurança -- locks travados, corrupção de dado, visibilidade (13-14/08/2026)

**O incidente que motivou isso**: uma coleta de background (ligas
europeias, ver seção acima) ficou ~3h parecendo "travada" -- na real
viva mas lenta, presa em bloqueio 403 repetido do Sofascore, agravado
por um script concorrente (checagem de desfalques do critério 5) batendo
no mesmo servidor ao mesmo tempo. Não havia como saber isso sem cruzar
manualmente mtime de CSV com lista de processo do SO -- e no meio disso
o Claude errou o diagnóstico e matou 2 processos que eram passos
legítimos do loop (o loop sobreviveu porque cada `--campeonato` é uma
chamada independente sem `set -e`; nenhum dado foi perdido só porque o
design incremental já protegia contra isso, mas foi minuto perdido à
toa). Já existia também UM incidente real de corrupção (03/08: escrita
concorrente sem lock intercalou bytes de dois jogos numa linha só,
corrigido manualmente removendo as 2 linhas).

**Decisão do Gabriel**: pra corrupção de dado que bate um padrão já
conhecido/visto antes, o sistema tenta reparar sozinho -- não só travar e
avisar. Corrupção nunca vista antes trava e avisa, nunca tenta adivinhar
reparo.

**1. Trava órfã se autoexpira** (`scraper.py::adquirir_lock()`). Se
`data/.coleta.lock` já existe e tem mtime com mais de
`LOCK_MAX_IDADE_SEGUNDOS` (3h -- bem acima de qualquer
`--campeonato/--temporada` normal), é tratado como órfão (processo
morreu sem liberar), removido, e a coleta segue. Corrige direto a causa
raiz de precisar apagar o lock na mão.

**2. Heartbeat de progresso** (`scraper.py` escreve
`data/.coleta_status.json` -- liga, temporada, jogos processados nessa
rodada, timestamp, pid -- a cada jogo gravado; novo `status.py` lê os
dois arquivos e responde na hora "rodando/parado/trava órfã" numa tela
só). Substitui a investigação manual cruzando mtime de CSV com processo
do SO que levou ~15min no incidente.

**3. `verificar_integridade.py`** (novo) roda depois do scraper, antes
de qualquer commit. Lê `partidas.csv`, `time_jogo.csv`,
`jogador_jogo.csv`, `eventos.csv` linha a linha (via `csv.reader` puro,
não pandas -- pandas pode mascarar linha malformada em vez de sinalizar
com erro). Checa: contagem de campo bate com o cabeçalho, `jogo_id`
(quando a coluna existe) parseia como inteiro, sem `jogo_id` duplicado
em `partidas.csv` (chave única lá; nos outros 3 arquivos várias linhas
por jogo é normal), e a contagem de linha nunca diminui vs. a última
coleta boa conhecida (baseline em `data/.integridade_baseline.json`,
committado junto com os dados pra persistir entre execuções do
workflow). **Padrão conhecido** (linha com contagem de campo errada ou
`jogo_id` não-numérico -- exatamente a assinatura do incidente de
03/08, bytes de dois jogos intercalados por escrita concorrente) remove
só a(s) linha(s) afetada(s), loga o que foi removido e por quê, e
CONTINUA sem travar. **Qualquer outro problema** (`jogo_id` duplicado,
contagem de linha caindo, arquivo que não abre) não tenta reparo --
sai com erro e trava a etapa.

Rodado com `--strict` (dry-run) contra os dados reais no dia da
implementação: achou e confirmou reais (não falso-positivo) 2 linhas
corrompidas pré-existentes nunca antes detectadas -- 1 em
`jogador_jogo.csv` (contagem de campo 8 em vez de 22) e 1 em
`eventos.csv` (`jogo_id` vazio), ambas mesma assinatura do incidente de
03/08. Reparadas na primeira execução real (não-strict), que também
criou o baseline inicial. Testado com 5 cenários sintéticos isolados
(não tocam no `data/` real nem no lock real de uma coleta ao vivo):
padrão conhecido repara e retorna sucesso; padrão desconhecido
(duplicado) trava sem mexer no arquivo nem salvar baseline; contagem de
linha caindo trava; lock fresco não é removido (só espera e desiste no
timeout); lock com mtime antigo é tratado como órfão e removido. Todos
passaram.

**4. Ligado no `coleta.yml`**: novo step "Verificar integridade dos
dados" entre o scraper e o commit. Corrupção conhecida reparada entra
no commit normal. Problema desconhecido falha o step -- o job para ali,
nada é commitado (GitHub já avisa por e-mail/UI em run que falha, não
precisou construir alerta novo).

**5. Aviso de disputa pelo Sofascore** (`scraper.py::avisar_disputa_sofascore()`,
chamado no início de `buscar_evento_futuro()` e `desfalques()` -- as
duas funções usadas por `varredura_auto.py`/`varredura_lote.py` pro
critério 5/desfalques). Se `data/.coleta.lock` existe e está fresco
(coleta grande rodando), imprime aviso claro antes de prosseguir. Não
bloqueia -- só avisa, pra não repetir a auto-sabotagem do incidente sem
tirar a opção do Gabriel de rodar mesmo assim.

**O que ainda não é automático**: 403/429 do Sofascore em si (rate
limit deles, não nosso) ainda causa lentidão real, só que agora é
visível e diferenciável de trava de verdade. Erro de lógica/cálculo
(diferente de corrupção de arquivo) não é coberto por esse esquema --
continua dependendo de varredura de bugs manual/assistida (ver seção
"Varredura de bugs" acima).

## Bloqueio do Sofascore + bug do coleta.yml + plano B local (15/08/2026)

Depois do resume da coleta europeia (seção acima), o Sofascore começou a
devolver 403 `{"reason": "challenge"}` em toda chamada, dos dois domínios
(`api.sofascore.com` e `www.sofascore.com/api/v1`), a partir de
~22:34 de 13/08 -- durou mais de 40h seguidas até a escrita disto,
sobrevivendo a probes isolados de hora em hora (parou de insistir depois
que ficou claro que provar de hora em hora podia estar *reiniciando* uma
janela de reputação deslizante em vez de deixar decair -- decisão do
Gabriel, ver conversa: ficar 12h em silêncio total antes do próximo
teste).

**Descoberto no meio disso, bug sério e antigo**: revisando os logs do
GitHub Actions com o Gabriel, achamos que `coleta.yml` **nunca tinha
commitado nada sozinho** -- 6+ execuções diárias seguidas (10-15/08)
falhavam todas em ~2min idênticos. Causa: passos `run:` do GitHub Actions
rodam com `bash -e` por padrão (diferente de terminal comum) -- um 403
numa liga só (a primeira da lista, brasileirão) abortava o step inteiro
sem tentar as outras 14 e sem nunca chegar no commit. Corrigido com
`|| echo` depois de cada chamada do scraper (commit `09d9f4b`) -- rodando
de novo, o step "Rodar scraper" passou a tentar as 15 (confirmado, 26min
de duração batendo com 15 ciclos de retry), só que **todas as 15
bateram o mesmo 403 "challenge"** -- o bloqueio também vale pro IP do
GitHub Actions (datacenter Azure), não só o residencial.

**Também achado no meio disso**: dados de Premier League (25/26 + 24/25,
598 jogos) coletados localmente ao longo da sessão nunca tinham sido
commitados (só código/config) -- isso deixou o `data/.integridade_baseline.json`
descompassado do que estava de fato no repo, e `verificar_integridade.py`
travou certo (funcionando como desenhado) achando que a contagem de
linha tinha "caído". Corrigido sincronizando os dados locais pro repo
(commit `8684a11`).

**Teste de fingerprint** (Gabriel pediu pra investigar antes de assumir
bloqueio de IP): 4 perfis de impersonation do `curl_cffi` bem diferentes
entre si (chrome99, edge101, firefox147, safari184) contra o mesmo
endpoint -- todos deram o **mesmo** 403 "challenge". Descarta fingerprint
como causa (se fosse assinatura de cliente, pelo menos algum perfil
deveria passar). Aponta de volta pra bloqueio de IP/rede -- possivelmente
**estrutural pra faixas de datacenter** (Azure/AWS/GCP costumam ser
banidas por padrão por sistemas antibot, independente de comportamento),
o que significa que `coleta.yml` rodando no GitHub Actions pode nunca
funcionar pro Sofascore, mesmo com o bloqueio do IP residencial resolvido.

**Plano B**: `coletar_diario.ps1` (novo, commit `648e03e`, hoje na raiz do
repo) replica a mesma lógica do `coleta.yml` (scraper por liga +
`verificar_integridade.py` + commit) mas rodando do IP residencial via
Agendador de Tarefas do Windows, não do runner do Actions. Instruções de
configuração no topo do próprio script. Ainda não confirmado se funciona
(o IP residencial também está bloqueado no momento desta escrita) -- só
confirma quando o bloqueio local liberar e um teste real rodar sem 403.

**O bloqueio liberou e voltou horas depois (16/08/2026)** -- confirmado
por volta de 00:15 UTC (teste isolado de 1 temporada passou, Champions
League 25/26 coletada com sucesso, 251 jogos). Relançada a fila
completa das 32 temporadas faltantes de uma vez -- Premier League
23/24 coletou 188 jogos e então **travou nervosamente igual**, 403
"challenge" de novo, confirmado com teste isolado horas depois ainda
bloqueado. Ou seja: o bloqueio de ~50h não foi um evento único que
"passou" -- é um **gatilho por volume de requisição**, e o volume
normal de UMA temporada grande (~380 jogos, centenas de chamadas
seguidas) já é suficiente pra acionar de novo.

**Mudança de estratégia**: bater muitas temporadas seguidas de uma vez
é a causa provável, não a solução. Duas correções (commit `492a17f`):
pausa educada em `scraper.py::buscar()` subiu de 1,5-3,0s pra 3,5-6,5s
entre toda chamada; novo `coletar_pausado.py` processa só 2 temporadas
por execução (configurável via `--lote`), com pausa de 30min entre elas
dentro da mesma execução, e para -- precisa rodar de novo periodicamente
pra completar o backfill aos poucos, em vez de tentar tudo de uma vez.
Mesmo espírito já estabelecido pro `varredura_lote.py` (cadência de no
máximo 1x/dia). Ainda não confirmado se essa pausa maior é suficiente
pra evitar o gatilho -- só o próximo teste real dirá.

---

## Diagnóstico pós-bilhete: situacional vs padrão de time (Gabriel, 17/08/2026)

**Prática adotada:** todo bilhete que perde (real ou paper) deve ser
investigado antes de virar só mais uma linha no saldo -- não basta contar
taxa de acerto, o objetivo é aprender com cada erro individual pra não
repetir. Passos:

1. Olhar as estatísticas do próprio jogo (`time_jogo.csv`/`eventos.csv`) --
   o que mecanicamente aconteceu (placar, gols, cartão, contexto tático)?
2. Rodar `python analise.py momento "Time"` (ou olhar o histórico recente
   direto), **excluindo o próprio jogo**, pra ver se já havia sinal prévio
   que o modelo não capturou.
3. Classificar: **situacional** (contexto específico daquele jogo, não é
   esperado se repetir) vs **padrão de time** (visível nos dados de ANTES
   do jogo, deveria ter sido pego).
4. Se for padrão de time, registrar na lista de observação abaixo com o
   que conferir da próxima vez.

### Caso-piloto: Corinthians x Cruzeiro, escanteio Corinthians +4,5 (perdeu, real=3)

Dados do próprio jogo: Corinthians dominou material ofensivo (20 chutes
contra 15, 59% dos duelos, mais cruzamentos e com mais precisão -- 9/24
contra 3/15) mas fez só 3 escanteios contra 8 do Cruzeiro. O Cruzeiro
ficou na frente do placar boa parte do jogo (1-0 no intervalo, voltou à
frente aos 82') -- "time protegendo vantagem afasta o perigo por completo
em vez de dar escanteio barato" é a explicação situacional mais plausível
pro jogo específico (hipótese, não testada formalmente).

**Mas** rodando `momento("Corinthians")` contra os 5 jogos ANTERIORES a
esse (excluindo o próprio), a média de escanteio do Corinthians já vinha
em 3,6/jogo (2, 5, 6, 2, 3) -- só 2 de 5 acima da própria linha apostada
(4,5). Esse dado já existia na base antes do bilhete ser feito e não foi
consultado: o bilhete saiu do lote automático (`varredura_auto.py`/
`odds_api.py`, categoria "mercado direto, shrinkage aplicado"), que **não
chama `momento()`/`confronto_direto()`** -- gap já registrado em "O que
falta construir", item 4 ("Scanner de bilhetes"), agora com um caso
concreto de custo real associado.

**Conclusão: mais padrão-de-time-que-devia-ter-sido-pego do que
situacional puro.** Corinthians estava numa fase de baixa produção de
escanteio que o processo atual de geração de bilhete não olha antes de
apostar. Nenhuma mudança de código feita ainda (não pedida) -- só
registrado como primeiro caso do hábito acima.

### Lista de observação por time

- **Corinthians -- escanteio em baixa (17/08/2026):** média dos 5 jogos
  antes de 16/08 = 3,6 escanteios/jogo (2, 5, 6, 2, 3), abaixo do que o
  modelo de shrinkage estimava pro jogo contra o Cruzeiro (63% de chance
  de mais de 4,5). Conferir de novo depois de mais 3-4 jogos: se a fase
  de baixa produção persistir, considerar se é mudança estrutural
  (técnico/sistema) ou só variância de curto prazo antes de tratar como
  regra.

---

## Bug real: varredura em lote não achava NENHUM candidato de Brasileirão (Gabriel, 17/08/2026)

**O que aconteceu:** pedido "bilhetes até 23/08" pra Brasileirão, Copa do
Brasil, Libertadores, Sul-Americana, Liga Argentina, MLS. Copa do
Brasil/Sul-Americana/MLS ficaram de fora por decisão do Gabriel (sem odd
automática). Brasileirão e Liga Argentina/Libertadores rodaram — só que o
Brasileirão devolveu **zero candidatos em 10 jogos**. O Gabriel questionou
isso ("é impossível você não dar bilhete pra nenhum jogo do Brasileirão")
e estava certo em desconfiar: era bug, não ausência de valor real.

**Causa raiz:** `_avaliar_jogo()` (`varredura_lote.py`, chamada tanto pelo
lote de paper trading quanto por qualquer varredura em lote) usava
`evento["home"]`/`evento["away"]` — o nome **exatamente como a Odds-API
devolve** (ex: `"SC Internacional RS"`, `"Fluminense FC RJ"`, `"EC Vitoria
BA"`) — direto nas chamadas de `serie()`/`serie_combinada()`, que fazem
comparação **exata** de string contra `partidas.csv` (nomenclatura do
Sofascore, ex: `"Internacional"`, `"Fluminense"`, `"Vitória"`). Time
brasileiro na Odds-API quase sempre vem com sigla de clube (SC/EC/CR/FC)
e sigla de estado (RS/RJ/MG/BA...) que o Sofascore não usa — **a série
histórica dava sempre n=0**, e `avaliar_2way` pula o print silenciosamente
quando `n < n_minimo` (15) — **sem nenhum aviso de que o problema era só
o nome, não falta de sinal.** `varredura_auto.py` (jogo a jogo) não tem
esse bug porque usa o nome digitado na CLI (que a pessoa já digita no
padrão Sofascore) pro histórico, só usa o nome da Odds-API pra achar o
evento (`buscar_evento`, que já era fuzzy) — o bug era específico do
caminho em lote.

**Correção** (`varredura_auto.py`): nova função
`resolver_nome_historico(nome_api)`, que reaproveita o mesmo matcher
fuzzy já usado em `buscar_evento` (`_bate`, por token/substring,
`_shared/odds_api.py`) pra achar o nome equivalente em `partidas.csv`.
Só resolve quando há exatamente 1 match único — time genuinamente
ambíguo (ver abaixo) fica sem resolver, mesmo comportamento de antes,
nunca escolhe errado silenciosamente. `_avaliar_jogo()` e o
`_ja_registrados()`/loop principal de `varredura_lote.py` agora resolvem
o nome antes de usar (histórico E dedup contra o log — o dedup também
estava quebrado pelo mesmo motivo, por isso "Internacional x Remo",
já registrado como `id 75`, foi reavaliado de novo em vez de pulado).

**Ambiguidade real, não só nome diferente:** `_bate()` sozinho não resolve
tudo — a base histórica cobre várias competições/países, e nomes curtos
colidem de verdade: `"Internacional"` bate em `"Nacional"` E `"Inter"`
(substring), `"Vasco da Gama"` bate no `"Gama"` (clube do DF, time
diferente), `"Grêmio"` (nome oficial longo, `"Gremio FB Porto Alegrense
RS"`) colide com `"Grêmio Novorizontino"` (outro clube). Pra esses,
match automático seria arriscado — criado `ALIAS_HISTORICO` (mesmo
espírito do `NOME_ALIAS` já existente em `odds_api.py`, mas na direção
oposta: nome da Odds-API → nome do Sofascore) com os casos verificados à
mão: Internacional, Vasco da Gama, Grêmio, Athletico-PR (esse último não
tem nenhuma palavra em comum com `"CA Paranaense PR"`, nem `_bate`
resolveria).

**Efeito real, medido antes/depois do fix:** Brasileirão foi de **0 pra
pelo menos 11 candidatos de escanteio** cruzando o limiar em 10 jogos
(sem contar gols, que usa outro caminho de código). Isso não significa
que os 11 são todos bilhetes de verdade — ainda faltam critério 1
(momento/confronto direto, obrigatório) e 5 (motivo nomeável) antes de
qualquer um virar bilhete real.

**Lição:** ausência total de sinal num recorte inteiro (uma liga inteira,
zero candidatos) é ela mesma um sinal de alerta — não "não há valor
aqui agora", primeiro perguntar "o pipeline rodou de verdade?". O
Gabriel pegou isso só de desconfiômetro, sem ver o código — vale manter
esse ceticismo por padrão daqui pra frente quando um recorte inteiro
vier zerado.

---

## Escanteio performa pior que gols/cartão -- achado e correção (24/08/2026)

**Contexto:** depois de resolver os 28 bilhetes reais + 3 paper pendentes
até 23/08 (saldo real -14,34u desde a pausa de 03/08, sem mudança porque
tudo tem stake=0), o Gabriel perguntou se dava pra melhorar o sistema
com base no que já temos. Em vez de resposta genérica, puxamos o
histórico completo (112 bilhetes resolvidos) por mercado:

| Mercado | Bilhetes | Taxa de acerto |
|---|---|---|
| Escanteio | 37 | 43,2% |
| Escanteio 1T combinado | 24 | 45,8% |
| Chutes 1T | 12 | 16,7% |
| Gols | 13 | 61,5% |
| Cartão | 10 | 60,0% |

**Escanteio é o mercado mais usado (69 dos 112 bilhetes) e tem a pior
taxa entre os que têm amostra razoável.** Isso não contradiz o achado
antigo do backtest ("escanteio é o mercado mais estável" -- ver
"Diagnóstico dia 3" acima) -- são perguntas diferentes: estabilidade mede
se a frequência histórica prevê bem a frequência futura (propriedade do
dado), não se a casa erra o preço nesse mercado especificamente
(propriedade do mercado). É bem possível que escanteio seja precificado
de forma mais eficiente pela bet365 (mercado mais estudado, mais gente
aposta nele) do que gols/cartão -- ambos com amostra ainda pequena (13 e
10, abaixo do piso de 20 do projeto), então isso é "observar", não uma
regra fechada ainda.

**Segundo achado, mais fraco:** dentro de escanteio, "mais" acerta 48,1%
(n=27) contra 41,2% (n=34) do "menos" -- bate com o padrão notado na
rodada de 22-23/08 (Fluminense 11 vs linha 6,5, Corinthians 14 vs 4,5,
Santos 10 vs 6,5, todos "menos" estourando longe, não por pouco). Também
registrado como observação, não como regra -- não criamos limiar novo
nem penalizamos "menos" no código, só documentamos pra acompanhar.

### Bug real achado no processo: cartão combinado nunca era avaliado

Ao tentar "dar mais peso a cartão" no código, achamos que **`varredura_auto.py`
buscava a odd do mercado "Cartão combinado" (Number of Cards In Match) mas
nunca comparava contra o histórico** -- só imprimia a linha e a odd com o
comentário "não há série combinada de cartão pra comparar ainda". Ou seja:
cartão tinha **cobertura zero no pipeline automático** (nem `varredura_auto.py`
nem `varredura_lote.py`) apesar de ter a 2ª melhor taxa de acerto histórica
-- os 10 bilhetes de cartão no log são todos de método manual dos primeiros
dias do projeto, antes da automação via Odds-API.

**Corrigido nos dois scripts**, mesmo padrão já usado pro escanteio 1T
combinado (série por perspectiva de cada time via `serie_combinada`, sem
shrinkage -- não validado pra série combinada, mesma cautela já aplicada
lá): `varredura_auto.py` agora avalia e imprime `[BRUTO]` + momento +
contra-odd pro cartão combinado igual já fazia pra escanteio 1T;
`varredura_lote.py` (`_avaliar_jogo`) ganhou o mesmo mercado na lista de
candidatos possíveis do lote.

Testado com dado simulado (linha 4,5, odds 1,85/1,95) contra Botafogo e
Athletico -- achou série histórica real (n=85 e n=68), avaliou
corretamente (Botafogo: gap+21,6pp, desv+4,49, marcou candidato; e o
mecanismo de momento/contra-odd já criado em 17/08 disparou sozinho por
cima disso, sem precisar de mudança adicional).

### Bloqueio novo achado no teste: Odds-API não libera mais Bet365

Tentando um teste ao vivo completo (não só simulado), `odds_evento()`
retornou **403 "Access denied. You're allowed max 2 bookmakers. Allowed:
Betano, KTO"** -- a conta não tem mais acesso ao Bet365, que é o
bookmaker padrão (`bookmaker="Bet365"`) usado em toda a base de código
(`eventos()`, `buscar_evento()`, `odds_evento()`). Testado com
`bookmaker="Betano"` -- funciona, mas devolve só 2 mercados pro mesmo
jogo (contra ~100 do Bet365), não cobre escanteio/cartão/gols por time
que o projeto inteiro depende. **Isso bloqueia a coleta de odds ao vivo
inteira** (não só cartão) -- `fechamento.yml` também usa o bookmaker
default e provavelmente está batendo nisso desde que a mudança aconteceu
do lado da Odds-API. **Ação pendente do Gabriel**: checar a conta em
odds-api.io -- selecionar Bet365 de volta (se o plano permitir) ou usar
`PUT /bookmakers/selected/clear` (mencionado no próprio erro) pra resetar
a seleção. Não investigado mais a fundo aqui porque é ação de conta, não
de código.

---

## Melhoria de calibração -- 3 mudanças aplicadas (Gabriel, 24/08/2026)

Depois do achado de escanteio-pior-que-gols-cartão (seção acima), o
Gabriel perguntou diretamente "o que temos que fazer" pra melhorar
calibração com saldo ainda negativo. Puxamos os números e aplicamos três
mudanças concretas, nessa ordem.

### 1. Teto no desvio-padrão extremo (`LIMIAR_DESVIO_TETO = 3.5`)

Achado 3 (03/08/2026, só 2 casos conhecidos — León, Boca) confirmado com
n=112: faixa de desvio ≥3,5 tem **28,6% de acerto (n=7)**, pior que
1,6-2,0 (50,0%, n=30) e muito pior que 3,0-3,5 (62,5%, n=8). Não é
monotônico — jogos não são i.i.d., `se=sqrt(p*(1-p)/n)` subestima a
variância real nos extremos.

**Implementado em `_shared/varredura.py`**: `_aplicar_teto_desvio(desv)`
capa o desvio em ±3,5 pra fins de decisão (`marcou`) e exibição, mas
mostra o valor bruto junto com aviso `[DESVIO EXTREMO]` quando isso
acontece. Não inventamos uma fórmula nova de inflação de variância a
partir dessa amostra ainda pequena por faixa (seria garimpo) — só
impede que um desvio de 4,95 pareça mais confiável que um de 3,5, que os
dados mostram que não é. `avaliar_2way()` agora devolve `desv` (capado),
`desv_bruto` e `desv_capado` no dict de resultado.

Testado com o caso real que motivou o achado original (River Plate mais
4,5 escanteios, id 83): bruto +4,10, capado pra +3,50, aviso disparado
corretamente, `marcou` continua `True` (3,50 ainda cruza qualquer limiar
em uso — o teto muda a leitura de confiança, não o critério de
qualificação como candidato).

### 2. `backtest.py` valida contra bilhetes REAIS, não só split sintético

Pedido específico do Gabriel: até aqui `backtest.py` só validava
shrinkage contra splits de `partidas.csv` (cronológico/intercalado/fold3)
— nunca contra os bilhetes de verdade apostados. Nova função
`validar_contra_bilhetes_reais()`: pra cada bilhete real de escanteio
(ALL ou 1T, os únicos mercados onde shrinkage roda ao vivo hoje —
escanteio 1T combinado usa `serie_combinada()`, que nunca recebe
shrinkage no código ao vivo, então ficou de fora por não testar uma
coisa que o sistema realmente faz), recalcula BRUTO e SHRUNK com a base
histórica de hoje e compara Brier contra o resultado real. Mando
(mandante/visitante) é derivado da ordem em `confronto` ("Mandante x
Visitante", convenção já usada em todo o projeto), sem consulta nova.

**Dois bugs reais achados e corrigidos no processo** (nenhum dos dois
introduzido agora — já existiam):
- `backtest.py` ainda importava `from varredura import M_SHRINKAGE`
  (caminho de antes da reorganização de pastas de 17/08/2026) —
  quebrava com `ModuleNotFoundError` assim que rodado. `backtest.py`
  não tinha sido executado desde a reorganização até agora. Corrigido
  pra `from _shared.varredura import ...` nos dois lugares.
- Bug de merge na função nova: `d.merge(p[...], on="jogo_id",
  suffixes=("", "_time"))` deixa a coluna `mandante` (valor numérico de
  escanteio, vindo de `time_jogo.csv`) sem sufixo e manda o nome do time
  pra `mandante_time` — o código original referenciava `mandante`
  esperando o NOME do time, e comparava contra `time_alvo` (string tipo
  "Palmeiras") contra valores tipo `"1"`, `"5"` — nunca batia, 0
  resultados sempre. Corrigido pra usar `mandante_time`/`visitante_time`.

**Resultado (41 bilhetes reais elegíveis)**:

| | Brier |
|---|---|
| BRUTO (sem encolher, recalculado hoje) | 0,2560 |
| SHRUNK recalculado hoje (mesmo m, base atual) | 0,2555 |
| **REGISTRADO** (o que foi usado na hora do bilhete) | **0,2754** |

Achado honesto, não o que se esperava: **BRUTO e SHRUNK recalculados
hoje ficam quase idênticos** (0,2560 vs 0,2555) — nessa amostra
específica de 41 bilhetes reais, o shrinkage não está fazendo diferença
mensurável. Isso NÃO contradiz a validação fold3 (que reduziu MSE
17-44% por mercado, ver "Diagnóstico dia 3") — aquela rodou contra
milhares de combinações time×mercado×linha com split formal
treino/teste, poder estatístico muito maior que 41 bilhetes reais. O que
esse resultado sugere é mais sutil: os bilhetes REAIS tendem a vir de
casos já extremos (é o que a varredura seleciona, por desenho), exatamente
onde o Achado 3 acima diz que a incerteza é subestimada por outro motivo
que não regressão à média pura — os dois problemas convivem na mesma
amostra e um pode estar mascarando o outro. **Também acharam**: BRUTO e
SHRUNK recalculados hoje (ambos ~0,256) batem bem melhor que o
REGISTRADO na hora (0,2754) — sinal de que a base histórica MAIOR de
hoje sozinha já ajuda, independente de shrinkage (mais jogo, estimativa
menos ruidosa). Gera `data/backtest_validacao_bilhetes_reais.csv` pra
reanálise.

**Ressalva do próprio aviso no código**: BRUTO/SHRUNK aqui usam a base
histórica de HOJE (maior que a que existia no momento de cada bilhete)
— pequeno lookahead, não é backtest formal fora da amostra como as
seções cronológico/intercalado/fold3 acima. Serve pra responder "o
shrinkage ajuda nos bilhetes reais", não pra recalibrar `m` com precisão.

### 3. `LIMIAR_VARREDURA` subido de 2,0 pra 2,5

Investigando os bilhetes que só passaram raspando o limiar (pedido
específico do Gabriel), separamos por origem — via `LIMIAR_LINHA_UNICA`
(mercado direto de linha única da Odds-API, identificável pela
observação) vs o resto (escada de várias linhas testadas, análise manual
tipo Copa do Brasil, `LIMIAR_VARREDURA`):

| Via | n | Taxa de acerto |
|---|---|---|
| Linha única (limiar 1,6) | 27 | 55,6% |
| Escada (limiar 2,0, agora 2,5) | 64 | 37,5% |

**A via de escada performa muito pior mesmo com limiar nominal mais
alto.** Pior ainda, a faixa logo acima do próprio limiar de 2,0 (2,0-2,5)
foi a PIOR de todas nessa via — 27,3% (n=22, amostra decente, acima do
piso de 20 do projeto) — sinal de que 2,0 não estava corrigindo o
problema de múltiplas comparações (Achado 1, 03/08/2026) o suficiente
pra esse caminho especificamente. A via de linha única não mostrou o
mesmo padrão perto do próprio limiar (1,6-1,8: 50%, 1,8-2,0: 66,7%,
amostra pequena mas sem sinal de problema) — `LIMIAR_LINHA_UNICA` ficou
como estava, 1,6.

**`LIMIAR_VARREDURA` subido pra 2,5 em `_shared/varredura.py`.** Isso
afeta principalmente análise manual futura (Copa do Brasil, que
continua nesse caminho) e o `varredura.py` antigo — a maior parte do
volume atual já roda pela via de linha única, que não mudou.

### Resumo -- nenhuma mudança aqui é definitiva

Todas as três mudanças partem de amostra real mas ainda modesta (n=7 a
n=64 por corte). Seguindo o próprio critério do projeto (piso de 20 pra
qualquer achado), a mais sólida é a #3 (n=22 no corte crítico); a #1 tem
menos amostra (n=7-8 nos extremos) mas reforça um achado já visto antes
com dado diferente; a #2 é honesta sobre não ter mudado nada na prática
ainda. Acompanhar as próximas rodadas de bilhete pra confirmar se essas
mudanças de fato melhoram o Brier score daqui pra frente.
