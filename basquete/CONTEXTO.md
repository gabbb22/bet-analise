# Basquete — contexto e decisões

Documento de continuidade específico de **basquete**. Se você (Claude ou
Gabriel) está abrindo esta pasta sem ter participado das sessões
anteriores, leia isto antes de escrever qualquer código.

Seções genuinamente cross-modalidade (gestão de banca, matemática de
múltiplas, escada de risco, "como usar o Claude Code neste projeto") ficam
no `CONTEXTO.md` da raiz do repo, não aqui. `devig_2way`/`avaliar_2way`
(reaproveitados aqui) vivem em `_shared/varredura.py`, compartilhados com
futebol. A classificação de "momento" em 5 níveis (`CATEGORIAS_MOMENTO`)
segue o mesmo esquema criado primeiro pro futebol — ver
`futebol/CONTEXTO.md`, "Momento do time" (dentro de "Decisões de método").

Última atualização: 16/08/2026 (reorganização em pastas por modalidade —
ver `CONTEXTO.md` da raiz). Hoje só cobre **WNBA** — `basquete/nba/` está
reservada, sem coleta ainda (ver `basquete/nba/CONTEXTO.md`).

---

## Estado atual

**`scraper_basquete.py` — pipeline separado pra basquete** (01/08/2026).
Schema totalmente diferente do futebol (sem escanteio/cartão/1T-2T) —
arquivos próprios em `wnba/data/`: `partidas_bq.csv` (placar por
quarto), `time_jogo_bq.csv` (arremessos/rebotes/assistências por período
ALL/1Q/2Q/3Q/4Q), `jogador_jogo_bq.csv` (box score completo). Sofascore
**não rastreia árbitro pra basquete** — sem o mercado de cartão/falta
discricionária que justificaria isso no futebol. Coletado: WNBA 2026
completa (id 486), 211 jogos, 15 times, validado sem duplicata/órfão.
Metodologia de análise construída em 02/08/2026 — ver seção "Basquete
(WNBA) — metodologia" abaixo. `python analise_basquete.py`.

---

## Basquete (WNBA) — metodologia

**Criada em 02/08/2026, a pedido do Gabriel, depois de desconfiar de um
handicap. Pipeline totalmente separado do futebol** — `analise_basquete.py`,
em cima de `wnba/data/` (`scraper_basquete.py`, já coletado desde
01/08/2026). **Nunca passou por teste fora da amostra** (o mesmo
treino/teste em rodadas separadas que validou/reprovou os achados de
futebol) — tratar tudo aqui como direcional, não confirmado, até isso ser
feito.

**Por que começou:** analisando bet365 pro jogo Portland Fire x Los Angeles
Sparks, o handicap de mercado dava LA Sparks favorito por **-9,5 pontos**.
Uma conta rápida (média de ataque/defesa dos dois lados) deu margem estimada
de **-1,1** — quase equilibrado. Isso é o mesmo tipo de gap gigante que já
vimos em futebol (tipo o caso do León, ver `futebol/CONTEXTO.md`) — só que
aqui não tínhamos nenhuma metodologia validada pra desconfiar com
propriedade, então em vez de confiar ou descartar no escuro, construímos o
framework primeiro.

**Rating de ataque/defesa (`python analise_basquete.py rating`):** aditivo
simples (tipo SRS, não é Elo nem regressão) — pra cada time, `ataque_casa` =
média de pontos feitos em casa menos a média da liga em mando de casa,
`defesa_casa` = média de pontos sofridos em casa menos a média da liga fora
(defesa fraca = número positivo), e o espelho pra fora. Estimativa de um
jogo específico soma o ataque de um lado com a defesa do lado oposto.
**Validação de sanidade:** o ranking geral do rating bateu bem com a
classificação oficial da WNBA 2026 puxada direto da API (Minnesota Lynx no
topo, Connecticut Sun/Seattle Storm no fundo) — não é prova de que o modelo
prevê bem, mas é sinal de que não está lendo o dado errado.

**Resultado do caso que motivou isso:** com o modelo mais formal, a margem
estimada ficou em **+0,4** (Portland levíssimo favorito, praticamente
equilibrado) contra os -9,5 do mercado — divergência ainda maior que a conta
rápida inicial. Reforçado por dado real, não só o modelo: **classificação
oficial da liga tinha os dois times com desempenho quase idêntico** (LA
Sparks 10-17, Portland Fire 11-18) e LA Sparks **perdeu os últimos 5 jogos
seguidos**. Hipótese (não testada): viés de marca — LA Sparks é nome mais
tradicional que Portland Fire (time de expansão 2026), o que pode inflar o
favoritismo na precificação sem base no desempenho real da temporada. Total
de pontos, em contraste, bateu certinho (estimado 182,2 vs linha de mercado
181,5) — o mercado parece calibrado nesse mercado especificamente, só o
handicap que destoou.

**`python analise_basquete.py momento "Time"`:** mesma lógica e mesma
classificação de 5 níveis do futebol (`CATEGORIAS_MOMENTO`, ver
`futebol/CONTEXTO.md`), aplicada a pontos/rebotes/assistências/roubos/tocos
do time (soma titulares+banco) nos últimos N jogos.

**Amostra mínima ainda é um placeholder (`AMOSTRA_MINIMA_BQ = 15`), não
calibrada.** Temporada de WNBA inteira é só ~40-44 jogos por time — o
critério de 40 do futebol é praticamente inatingível aqui. Vai precisar de
decisão própria (provavelmente mais baixa, tipo o que foi feito pra clube
de futebol baixando de 40 pra 20) depois de acumular mais temporadas.

**Mercados de basquete são todos 2 vias** (mais de/menos de, sem "exato"
no meio) — devig é mais simples que o 3-vias do futebol
(`devig_2way` = `avaliar_2way` do futebol, mesma fórmula, hoje em
`_shared/varredura.py`).

**Prop de jogador (pontos/assistências/rebotes) — testado em 02/08/2026,
15 comparações reais (LA Sparks x Portland Fire), resultado: 100% do lado
"menos" (real sempre abaixo do justo comparando contra média de temporada
inteira).** Investiguei achando que fosse bug (mesmo tipo do caso do
Mirassol/cartão combinado, ver `futebol/CONTEXTO.md`) — não era. Média e
mediana batiam certinho com o dado bruto. Explicação mais provável: a odd
embute forma recente (Ogwumike temporada 17,4 pontos, últimos 5 jogos 18,4 —
quase a linha de 18,5) e provavelmente força do adversário (Portland tem
defesa ruim no nosso próprio rating, o que deveria elevar a expectativa de
todo jogador do LA Sparks, coisa que a média "contra qualquer adversário"
não ajusta). Não bate pra todo mundo igual (Cameron Brink não mostrou esse
padrão), então não é regra limpa — mas o resultado prático é: **não tratar
gap sistemático aqui como edge antes de ajustar por recência e adversário**,
mesmo raciocínio do "prop de jogador de lado único" do futebol, causa
diferente (lá era estrutura de vig, aqui é a odd provavelmente mais
informada que a média crua). Diferente do futebol, os props de basquete
são de verdade 2 vias (mais de/menos de com odd nos dois lados) — dá pra
devigar direito, só falta o ajuste de contexto antes de comparar.

**Falta construir:** ajuste por forma recente (tipo média ponderada por
recência, mesmo esquema já usado pro árbitro no futebol) e por força de
adversário (equivalente ao grande/fraco do futebol — aqui dá pra usar o
próprio rating de ataque/defesa em vez de uma lista fixa, já que
classificação muda rápido e times de expansão como Golden State Valkyries
desmentem a suposição "time novo = fraco" — Golden State está em 3º lugar
geral), e teste fora da amostra propriamente dito (handicap/total já tem
devig formal desde hoje, ver acima — prop de jogador ainda não).
