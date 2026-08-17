# Esports — contexto e decisões

Documento de continuidade específico de **esports**. Se você (Claude ou
Gabriel) está abrindo esta pasta sem ter participado das sessões
anteriores, leia isto antes de escrever qualquer código.

Seções genuinamente cross-modalidade (gestão de banca, matemática de
múltiplas, escada de risco, "como usar o Claude Code neste projeto") ficam
no `CONTEXTO.md` da raiz do repo, não aqui. `avaliar_2way`/`M_SHRINKAGE`
(reaproveitados aqui, ver `varredura_esports.py`) vivem em
`_shared/varredura.py`, compartilhados com futebol — os valores de
`M_SHRINKAGE` foram calibrados só com dado de futebol (ver
`futebol/CONTEXTO.md`, "Shrinkage implementado"); esports roda com
shrinkage desligado por enquanto (ver "Backtest prospectivo" abaixo).

Subpastas por jogo: `cs2/data/`, `dota2/data/`, `lol/data/`,
`valorant/data/`. Os scripts (`scraper_esports.py`, `modelo_esports.py`,
etc.) ficam direto aqui em `esports/` porque já são genéricos — um único
pipeline cobre os 4 jogos via parâmetro `--jogo`/`jogo`, não precisa
duplicar código por jogo.

Última atualização: 16/08/2026 (reorganização em pastas por modalidade —
ver `CONTEXTO.md` da raiz).

---

## Esports -- estrutura completa: odds + histórico + backtest prospectivo (15-16/08/2026)

Motivação: com o Sofascore bloqueado (ver `futebol/CONTEXTO.md`, "Bloqueio
do Sofascore"), Gabriel pediu pra abrir uma frente nova em paralelo --
esports, mesma base de raciocínio do futebol (achar API estilo Sofascore +
odds automatizada), pra não ficar 100% dependente de uma fonte só.
**Pesquisa inicial** avaliou os sites que Gabriel sugeriu (strafe.com,
radargg.com, esportsresults.com, frag.se) -- nenhum tem API pública nem
histórico de engenharia reversa pela comunidade (diferente do Sofascore).
Achado o par de fontes reais:

- **Odds: a própria Odds-API.io já cobre esports** (`sport=esports`),
  mesma conta/chave do futebol -- CS2/LoL/Valorant/Dota2 com Bet365,
  mercados ricos (até 38 por jogo em Valorant: ML, Spread, Totals,
  handicap/kills/rounds por mapa). Zero fornecedor novo.
- **Histórico: `api.bo3.gg/api/v1`**, achada investigando o wrapper
  não-oficial `CS2API` no GitHub -- API JSON interna sem autenticação
  (só header de navegador), equivalente exato ao que o Sofascore é pro
  futebol. Cobre 7 jogos numa API só, 73 mil partidas de CS2 sozinho.

### O que foi construído

`esports_odds.py` (cliente Odds-API pra esports) + `esports_stats.py`
(cliente bo3.gg) + `scraper_esports.py` (coletor incremental, CSV em
`<jogo>/data/`) + `modelo_esports.py` (séries históricas por
time) + `varredura_esports.py`/`varredura_lote_esports.py` (avalia
ML/Totals contra o histórico, grava previsão) + `capturar_handicaps.py`/
`reconciliar_handicaps.py` (par novo, ver abaixo) + `conferir_previsoes.py`
(fecha o loop do backtest). `cs2/data/`, `dota2/data/`, `lol/data/`,
`valorant/data/`, `previsoes_esports.csv` e `handicaps_brutos.csv` ficam no
`.gitignore` -- mesmo tratamento que `data_footverse/` (futebol) recebeu
quando era experimental, sem commit automático até a fonte provar
estabilidade.

### Achados que mudaram o desenho

- **Time não é entidade estável em esports** (diferente de clube de
  futebol) -- roster troca abrupto entre torneios, mesmo `time_id`. Sem
  lineup por partida na API pra filtrar direto, `serie_vitoria()` ganhou
  `dias_max` (janela de recência) e `bo_type` (separa Bo1/Bo3/Bo5) como
  proxy, no lugar de confiar só em `n_minimo` alto.
- **Vencedor/perdedor de MAPA em `mapas.csv` vinha por NOME, não ID** --
  43% das linhas não batiam nem com o nome do mesmo confronto em
  `partidas.csv` ("paiN Gaming" vs "paiN", "MIBR!LOS" vs "MIBR"). Exigiu
  recoletar com `GET /games/{id}` (extrai `winner_team_clan.team.id`) --
  migração pontual rodada uma vez (`migrar_mapas_ids.py`) pros 600 jogos
  de CS2 já coletados, 1.353/1.353 corrigidos.
- **CS2 não tem mercado de "vencedor de mapa" simples** -- só handicap/
  total baseado em rounds (`1st/2nd Map Handicap`, `Map N - Rounds`).
  Camada de "vencedor de mapa" planejada nunca virou código por causa
  disso; ficou só ML+Totals de série (nível de partida).
- **Sinal do campo `hdp` (Spread/handicap) não decifrado** -- testei
  duas vezes (correlação com mandante/visitante, correlação com
  favorito no ML) em ~10 confrontos cada, nenhuma bateu de forma
  consistente. Em vez de adivinhar (arriscava publicar sinal invertido
  com cara de válido), esses mercados ficam **capturados brutos, sem
  avaliar** (`capturar_handicaps.py`) até acumular confronto **disputado**
  o bastante pra decifrar comparando com placar real
  (`reconciliar_handicaps.py`) -- só 2 confrontos independentes
  resolvidos até 16/08, ambos lopsided demais pra discriminar.
- **Só CS2 tem `mapas.csv`** -- LoL/Valorant/Dota2 nunca devolveram
  `games` preenchido no `/matches`, mesmo em torneio de elite (LPL,
  LCK, TI). Nenhum jogo tem boxscore de JOGADOR por partida (só
  agregado de carreira via `/players/{slug}/general_stats`) -- testado
  todas as combinações plausíveis de `with=`, nenhuma existe.
- **Odds-API.io tem limite DIÁRIO de 500, não só 100/hora** -- descoberto
  batendo nele ao vivo (16/08), mais restritivo do que o free tier do
  futebol já deixava claro. `varredura_lote_esports.py`/
  `capturar_handicaps.py` guardam `MAX_EVENTOS`/janela curta por padrão
  por causa disso, mesmo espírito do `varredura_lote.py` de futebol.

### Backtest prospectivo -- por que "bruto", e o que já mostrou

Sem volume nem perto do futebol (13.497 combinações calibraram o
shrinkage de lá, ver `futebol/CONTEXTO.md`) pra calibrar nada agora --
`modelo_esports.py` roda com shrinkage desligado (m=0) de propósito, mesmo
fallback "antes de 06/08" que `_shared/varredura.py` já documentava.
`varredura_lote_esports.py` grava **toda** avaliação com amostra
suficiente, não só quem cruza o limiar (diferente do lote de futebol) --
precisa do grupo "não cruzou" como controle pra saber depois se `desv`
prevê acerto de verdade.

**Bug real corrigido em `conferir_previsoes.py`**: resolvia toda
previsão como vencedor/perdedor da partida, mesmo linha de mercado
`Totals` -- errado (Team Liquid x Disguised terminou 0-2, só 2 mapas,
"Totals >2,5" devia ter perdido mas o log marcou "venceu" só porque o
Team Liquid ganhou a partida). Corrigido pra ser ciente do mercado.

**18 de 46 previsões resolvidas até 16/08/2026**: dos 5 casos que
cruzaram o limiar (1,6, emprestado do futebol, não calibrado pra
esports), **1 acertou**. Amostra pequena demais pra significar
qualquer coisa (tanto "funciona" quanto "não funciona") -- é exatamente
o tipo de dado que esse mecanismo existe pra acumular antes de confiar
em qualquer bilhete de esports de verdade.

### Bugs achados testando `coletar_diario.ps1` de ponta a ponta

Rodar via PowerShell (o jeito real que o Agendador de Tarefas vai
chamar amanhã), não `python` direto via bash, achou 3 problemas que o
teste peça-por-peça não pegava: (1) `varredura_lote_esports.py`/
`capturar_handicaps.py` sem `--jogos` escaneavam os 8 jogos do catálogo
em vez dos 4 com odd real -- corrigido com constante `JOGOS_COM_ODDS`
em `esports_odds.py`; (2) `modelo_esports.id_time()` quebrava com
`nothing to repeat at position 0` em nome de time com caractere de
regex especial (ex: `???`, nome de adversário desconhecido na própria
Odds-API) -- `.str.contains()` sem `regex=False` trata a busca como
regex; (3) esgotar a cota **entre** eventos (não durante um específico)
derrubava o script inteiro com traceback cru -- a chamada que lista
eventos não tinha o mesmo try/except que já protegia a avaliação
individual, corrigido nos dois scripts pra parar graciosamente.

### O que falta (não é código, é tempo de calendário)

Deixar a coleta diária rodar sozinha por dias/semanas -- previsões de
ML/Totals resolvendo, handicap acumulando confronto disputado o
suficiente pra decifrar o sinal. Só depois disso faz sentido pensar em
shrinkage calibrado pra esports, ou em camada 3 (kills/rounds, precisa
`--rounds`, mais caro ainda). `cs2/data/`, `dota2/data/`, `lol/data/`,
`valorant/data/` e `previsoes_esports.csv` continuam fora do git até a
fonte provar estabilidade.
