# Projeto bet-analise — contexto e decisões (índice geral)

Documento de continuidade. Se você (Claude ou Gabriel) está abrindo este
projeto sem ter participado das sessões anteriores, leia isto antes de
escrever qualquer código.

Última atualização: 16/08/2026 — reorganização em pastas por modalidade.

---

## O que é

Sistema pessoal de análise estatística para apostas esportivas. Coleta
dados de jogos, guarda em CSV versionado no GitHub, e produz probabilidades
e odds justas para comparar com as linhas das casas. Cobre três pilares:
**Futebol**, **Basquete** e **Esports**.

Objetivo declarado do Gabriel: **ser abastecido com todos os dados úteis
para tomar as próprias decisões.** Ele decide as apostas; o sistema mostra
o que os números sustentam — e principalmente onde não sustentam nada.

Repositório: `https://github.com/gabbb22/bet-analise`

---

## Estrutura de pastas

Reorganizado em 16/08/2026 (antes tudo vivia solto na raiz). Cada
modalidade é autocontida — dados, scripts e `CONTEXTO.md` próprios:

```
bet-analise/
  CONTEXTO.md          <- este arquivo (índice + cross-modalidade)
  _shared/              <- código genuinamente usado por mais de uma modalidade
    odds_api.py          (cliente Odds-API.io, futebol + esports)
    varredura.py          (devig/avaliar_2way/avaliar_3way, futebol + basquete + esports)
  futebol/
    CONTEXTO.md           <- histórico e decisões específicas de futebol
    scraper.py, analise.py, varredura_auto.py, ... , data/
  basquete/
    CONTEXTO.md           <- histórico e decisões específicas de basquete
    scraper_basquete.py, analise_basquete.py
    wnba/data/             (única liga coletada até agora)
    nba/                    (reservada, sem coleta ainda)
  esports/
    CONTEXTO.md           <- histórico e decisões específicas de esports
    scraper_esports.py, modelo_esports.py, varredura_esports.py, ...
    cs2/data/  dota2/data/  lol/data/  valorant/data/
  coletar_diario.ps1     <- orquestrador cross-modalidade (Agendador de Tarefas)
  .github/workflows/      <- coleta.yml (futebol, diário) + fechamento.yml (futebol, 30/30min)
```

**Convenção importante**: todo script é sempre invocado a partir da raiz do
repo (ex: `python futebol/scraper.py`, `python esports/scraper_esports.py
--jogo lol`), nunca com `cd` pra dentro da pasta da modalidade primeiro —
os caminhos internos (`futebol/data/...`, `esports/<jogo>/data/...`) são
relativos à raiz, não à pasta do script. `coletar_diario.ps1` e os
workflows do GitHub Actions já seguem essa convenção.

**Antes de mexer em qualquer modalidade, leia o `CONTEXTO.md` daquela
pasta primeiro** — cada um tem o histórico de bugs, achados e decisões de
método específicos daquele esporte. Este arquivo aqui só tem o que vale
pras três.

---

## Escada de risco por probabilidade (Gabriel, 02/08/2026)

**Gargalo identificado no dia 1-2 de operação de futebol: bilhetes ficavam
concentrados em odd baixa (1.15-1.40) porque só se apresentava a linha mais
segura de cada mercado.** Decisão do Gabriel, válida pra qualquer
modalidade: sempre escanear a escada inteira de linhas já calculada (BRUTO
+ ajustada) e entregar pontos de referência em **~60%, ~50% e ~40%** de
chance real, não só o mais conservador. Gabriel assume o risco dessas
faixas mais baixas conscientemente — a função disto é dar mais opção de
decisão, não substituir o julgamento dele.

**Regras de como montar a escada:**

- Cada nível ainda precisa ter **vantagem real positiva** (chance real > chance
  justa da odd) — nunca preencher um nível só pra ter número ali. A barra de
  desvio-padrão relaxa conforme desce (não precisa dos 1,6 exigidos pro
  critério 3 normal), mas gap zero ou negativo não vira bilhete em nenhum nível.
- **Níveis vizinhos que vêm da mesma escada de linha (ex: "mais de 4,5" e
  "mais de 5,5" do mesmo mercado) são a mesma aposta em dois pontos —
  escolher um, nunca apostar nos dois ao mesmo tempo** (mesma lógica do
  desempate por correlação já documentado nos `CONTEXTO.md` de cada
  modalidade).
- Sempre nomear explicitamente com o nível (~60%/~50%/~40%), nunca deixar
  implícito — different de "conservador/mediano/arriscado", que descreve a
  odd; isso aqui descreve a chance real.
- **Nível ~40-50% precisa de aviso explícito, sempre**: nessa faixa o
  Gabriel erra mais da metade das vezes mesmo se o modelo estiver certo.
  Vantagem positiva não é o mesmo que "provável" — mostrar os dois números
  sempre juntos.

## Fézinha em dois níveis (Gabriel, 02/08/2026)

- **Fézinha Disciplinada** (regra original, mantida): pernas com chance real
  ≥65%, stake pequeno (~0,2u).
- **Fézinha Agressiva** (nova): pernas na faixa ~40-55% de chance real
  (mesmos níveis da escada acima), todas ainda com vantagem real comprovada
  — nunca perna sem edge só pra aumentar a odd. Odd combinada bem mais alta,
  chance real conjunta correspondentemente baixa (multiplica pra baixo mais
  rápido que a Disciplinada). **Stake ainda menor que a Disciplinada
  (~0,1u)** — quanto mais especulativa a combinação, menor a fatia da banca.
  Sempre mostrar a chance real conjunta estimada, nunca só a odd — é
  literalmente bilhete de loteria com edge, tratar como tal na comunicação.

---

## Matemática de múltiplas (já discutida, não repetir do zero)

- Duas seleções de 80% dão 64%, não 80%. Três dão 51%.
- **O erro do modelo multiplica junto.** Se cada perna de 80% for na verdade 72%,
  a tripla vai de 51,2% estimado para 37,3% real — retorno de −37%.
- Margem da casa compõe: ~5% por perna vira ~14% em três.
- Seleções do mesmo jogo são **correlacionadas** — multiplicar probabilidades
  assume independência e superestima. Marcar quando acontecer.
- Única exploração legítima de múltipla: quando a casa precifica pernas
  correlacionadas como se fossem independentes. Exige medir a correlação.

**Odd baixa esconde erro de modelo.** Em odd 1.30 o equilíbrio é 76,9%. Se a
probabilidade real for 75% em vez de 80%, há prejuízo a cada aposta enquanto o
placar de curto prazo mostra vitórias. Uma derrota em 1.30 precisa de 3,3
vitórias para ser reposta.

---

## Gestão de banca

- Stake fixo de 1 a 2% da banca, **sem progressão**, por 100 apostas registradas
- Só considerar escalar depois de bater a linha de fechamento nesse período
- Retorno esperado positivo não diz nada sobre uma aposta individual — só sobre
  o agregado de centenas
- Perder três seguidas é rotina, não sinal de que o modelo quebrou

---

## Como usar o Claude Code neste projeto

Comece qualquer sessão pedindo que ele leia este arquivo **e o
`CONTEXTO.md` da modalidade específica que for mexer** (`futebol/`,
`basquete/` ou `esports/`). Eles contêm as decisões que já foram tomadas e
testadas — refazer análise reprovada é desperdício de tempo.

Quando propuser variável ou modelo novo, exigir teste fora da amostra antes de
incorporar. O padrão do projeto é: **medir, não supor.**
