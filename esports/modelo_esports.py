# -*- coding: utf-8 -*-
"""
Modelo de vitoria pra esports -- equivalente inicial ao modelo_gols.py do
futebol, mas bem mais simples: so taxa de vitoria historica, SEM
shrinkage/calibracao ainda. Ver conversa de 15/08/2026 ("aprofundar
historico primeiro" antes de montar bilhete de verdade).

Por que sem shrinkage: o shrinkage do futebol (M_SHRINKAGE em varredura.py)
foi calibrado via backtest.py contra 13.497 combinacoes time x mercado x
linha. O historico de esports comecou a ser coletado HOJE (15/08/2026) --
calibrar shrinkage contra umas centenas de jogos seria ajustar ruido, nao
sinal. Ficar sem shrinkage (m=0) e o mesmo comportamento "antes de
06/08/2026" que varredura.py ja documenta como fallback seguro -- nao e
gambiarra, e o estado honesto até ter dado suficiente pra calibrar de
verdade.

Mercados modelados (15/08/2026, ver conversa "vamos trabalhar todas as
linhas e mercados"):
- ML (vencedor da partida) -- serie_vitoria()
- Spread (handicap de mapa da SERIE, ex: -1.5 mapas) -- serie_handicap_mapas()
- Totals (total de mapas jogados na serie, ex: mais/menos de 2.5) --
  serie_total_mapas()

Os 3 usam so partidas.csv (nenhuma coleta nova precisou ser feita pra
essa camada -- placar_time1/placar_time2 ja vinha coletado). Vencedor de
MAPA especifico, handicap de round por mapa e total de kills ficam pra
uma proxima camada -- essa exige corrigir mapas.csv (vencedor/perdedor
la esta gravado por NOME, e 43% das linhas nao batem nem com o nome do
mesmo confronto em partidas.csv: "paiN Gaming" vs "paiN", "MIBR!LOS" vs
"MIBR" -- achado testando essa expansao) e recoletar com o id de verdade,
que so vem via GET /games/{id} (1 chamada extra por MAPA).

Reaproveita devig_2way/avaliar_2way de varredura.py DIRETO -- sao
genericos (so esperam uma serie com coluna 'valor' e uma "linha"), nao
especificos de estatistica de futebol. Vitoria vira mercado 2 vias com
linha=0.5: valor=1 (venceu) fica acima da linha, valor=0 (perdeu) fica
abaixo -- reusa o framework de devig/desvio-padrao/limiar/aviso-de-exato
inteiro sem reescrever nada disso.

Uso tipico:

    from modelo_esports import serie_vitoria
    from varredura import avaliar_2way

    s = serie_vitoria("cs2", "Team Spirit", torneio="The International 2026")
    avaliar_2way("Team Spirit ML", s, 0.5, odd_vitoria, odd_derrota, n_linhas_escada=1, n_minimo=10)

Dois filtros adicionais (15/08/2026, ver conversa sobre criterio de
acertividade) alem de torneio -- os dois existem por causa do problema
que mais preocupa em esports e nao tem equivalente forte em futebol:
TIME NAO E UMA ENTIDADE ESTAVEL. Roster troca de forma abrupta (2 de 5
titulares podem mudar entre um torneio e outro) e o time_id continua o
mesmo -- "n=20 jogos" pode estar misturando 3 formacoes diferentes do
"mesmo" time. Como a fonte (bo3.gg) nao expoe lineup por partida, nao da
pra filtrar por roster diretamente -- os dois filtros abaixo sao proxies
pra limitar o estrago:

- dias_max: janela de recencia (dias desde hoje) -- limita quanto o
  historico pode remontar no tempo, reduzindo a chance de atravessar uma
  troca de roster. Prefira isso a um n_minimo vitalicio.
- bo_type: separa por formato (Bo1 tem variancia de mapa unico, bem mais
  ruidoso que Bo3/Bo5) -- mesma logica de "nao misturar campeonato" do
  futebol, dimensao diferente.
"""
import os
from datetime import datetime, timedelta, timezone

import pandas as pd

DIR_DADOS_BASE = "esports"


def _carregar_partidas(jogo):
    caminho = os.path.join(DIR_DADOS_BASE, jogo, "data", "partidas.csv")
    if not os.path.exists(caminho):
        raise FileNotFoundError(f"{caminho} nao existe -- rode scraper_esports.py --jogo {jogo} primeiro.")
    return pd.read_csv(caminho)


def _filtrar(jogo, torneio=None, bo_type=None, dias_max=None):
    """Base compartilhada dos 3 filtros (torneio/bo_type/dias_max) --
    extraido em 15/08/2026 quando serie_handicap_mapas()/serie_total_mapas()
    precisaram dos MESMOS 3 filtros que serie_vitoria() ja tinha, pra nao
    colar a mesma logica 3 vezes.

    torneio filtra pelo nome exato do campo 'torneio' -- MESMA licao que o
    futebol aprendeu em 11/08/2026 (misturar campeonato/torneio de nivel
    ou formato diferente numa serie so infla a amostra com dado nao
    comparavel; ver varredura_auto.serie()).

    bo_type filtra pelo formato exato (3=Bo3, 5=Bo5, 1=Bo1) -- int ou
    lista/set de ints.

    dias_max filtra pra so incluir partida com data_utc dentro dos ultimos
    N dias -- proxy pra reduzir chance de atravessar troca de roster (ver
    aviso no topo do arquivo)."""
    p = _carregar_partidas(jogo)
    if torneio:
        p = p[p["torneio"] == torneio]
    if bo_type is not None:
        valores = {bo_type} if isinstance(bo_type, int) else set(bo_type)
        p = p[p["bo_type"].isin(valores)]
    if dias_max is not None:
        corte = datetime.now(timezone.utc) - timedelta(days=dias_max)
        data = pd.to_datetime(p["data_utc"], utc=True, errors="coerce")
        p = p[data >= corte]
    return p


def serie_vitoria(jogo, time, torneio=None, bo_type=None, dias_max=None):
    """DataFrame de 1 coluna 'valor' (1=vitoria, 0=derrota) pras partidas
    historicas ja FINALIZADAS desse time nesse jogo (scraper_esports.py so
    coleta status=finished, entao qualquer linha aqui ja tem vencedor_id
    preenchido). Ver _filtrar() pros parametros de filtro.

    Casa pelo id do time (time1_id/time2_id), NAO pelo nome -- a API do
    bo3.gg as vezes devolve o MESMO time com capitalizacao diferente entre
    endpoints (achado 15/08/2026: "Faze UP" em /games vs "FaZe Up Next" em
    /matches), entao time precisa ser o ID numerico, nao a string."""
    p = _filtrar(jogo, torneio, bo_type, dias_max)
    jogou = p[(p["time1_id"] == time) | (p["time2_id"] == time)].copy()
    jogou["valor"] = (jogou["vencedor_id"] == time).astype(int)
    return jogou[["valor"]]


def serie_handicap_mapas(jogo, time, torneio=None, bo_type=None, dias_max=None):
    """DataFrame de 1 coluna 'valor' (diferenca de mapas: mapas vencidos -
    mapas perdidos pelo time NESSA partida) -- pro mercado 'Spread' (handicap
    de mapa da serie, ex: linha -1.5 = time precisa vencer por 2+ mapas).

    Diferente de serie_vitoria() (que usa 0,5 como truque pra representar
    binario), aqui 'valor' e a diferenca de placar DE VERDADE -- a linha
    passada em avaliar_2way() deve ser o hdp real da odd (ex: -1.5), nao
    0,5. Ver esports_odds.spread()."""
    p = _filtrar(jogo, torneio, bo_type, dias_max)
    jogou = p[(p["time1_id"] == time) | (p["time2_id"] == time)].copy()
    eh_time1 = jogou["time1_id"] == time
    proprio = jogou["placar_time1"].where(eh_time1, jogou["placar_time2"])
    oponente = jogou["placar_time2"].where(eh_time1, jogou["placar_time1"])
    jogou["valor"] = proprio - oponente
    return jogou[["valor"]]


def serie_total_mapas(jogo, time, torneio=None, bo_type=None, dias_max=None):
    """DataFrame de 1 coluna 'valor' (total de mapas jogados na serie:
    placar_time1 + placar_time2) -- pro mercado 'Totals' (total de mapas,
    ex: mais/menos de 2.5 numa serie Bo3).

    Simetrico (mesmo numero pra qualquer lado), mas ainda filtra pelas
    partidas EM QUE o time jogou -- da o "quanto os jogos DESSE time
    costumam ir pra decisao", um proxy indireto (nao controla pelo
    adversario especifico do proximo jogo)."""
    p = _filtrar(jogo, torneio, bo_type, dias_max)
    jogou = p[(p["time1_id"] == time) | (p["time2_id"] == time)].copy()
    jogou["valor"] = jogou["placar_time1"] + jogou["placar_time2"]
    return jogou[["valor"]]


def id_time(jogo, nome_aprox):
    """Acha o(s) id(s) de time cujo nome (time1/time2) bate com nome_aprox
    (substring, case-insensitive) no historico ja coletado -- atalho pra
    achar o id certo antes de chamar serie_vitoria(), sem precisar bater
    na API de novo. Retorna lista de (id, nome_como_apareceu) -- pode ter
    mais de um resultado se o nome for ambiguo ou aparecer grafado
    diferente em partidas diferentes (ver aviso em serie_vitoria())."""
    p = _carregar_partidas(jogo)
    alvo = nome_aprox.lower()
    achados = {}
    for col_id, col_nome in [("time1_id", "time1"), ("time2_id", "time2")]:
        # regex=False -- sem isso, nome de time com caractere especial
        # (achado 16/08/2026 rodando via PowerShell: "???" como time
        # desconhecido no proprio odds-api, tambem times com parenteses/
        # sinal de mais em outras ligas) quebra com "nothing to repeat at
        # position 0" -- .str.contains() trata alvo como REGEX por
        # padrao, mas a intencao sempre foi substring literal.
        sub = p[p[col_nome].str.lower().str.contains(alvo, na=False, regex=False)]
        for tid, nome in zip(sub[col_id], sub[col_nome]):
            achados[tid] = nome
    return sorted(achados.items())
