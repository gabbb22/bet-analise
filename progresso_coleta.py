# -*- coding: utf-8 -*-
"""
Barra de progresso pro resume da coleta europeia. Atualizado em
16/08/2026 depois que o bloqueio do Sofascore liberou (~50h, ver
CONTEXTO.md): Premier League 24/25 e Champions League 25/26 ja tinham
sido coletadas antes do bloqueio, entao a fila atual e so o que ainda
falta -- Premier League (23-21), Champions League (24-21), Europa
League/LaLiga/Serie A/Bundesliga/Ligue 1 (25-21 cada).

FILA abaixo é a ordem EXATA do loop bash que disparou essa coleta --
se a fila mudar (outro resume, outras ligas/temporadas), atualizar aqui
tambem, senao o indice fica errado.

% por NUMERO DE JOGOS (pedido do Gabriel 14/08/2026), nao por temporada
concluida -- por temporada pulava em degraus grandes (1/34) e ficava em
0% por muito tempo enquanto a temporada mais demorada (ex: Premier
League, 380 jogos) ainda rodava. ESTIMATIVA_JOGOS abaixo é uma
estimativa de tamanho por formato de competicao (times x turno/returno
+ mata-mato aproximado) -- NAO é dado medido, é só pra suavizar a barra
visualmente. Time-count e formato de mata-mato: LaLiga/Serie A/Premier
League sempre 20 times (380 jogos); Bundesliga sempre 18 (306); Ligue 1
tinha 20 times ate 22/23, caiu pra 18 a partir de 23/24 (reforma);
Champions/Europa League mudaram de formato de grupos pra liga suica de
36 times a partir de 24/25 -- temporadas mais antigas (21-23) usam o
formato de grupo antigo, bem menor.

Pra temporada JA concluida (idx antes do atual), nao ha como recuperar
o total real depois que o heartbeat foi sobrescrito pela proxima -- usa
a estimativa tambem, pelo mesmo motivo. Só a temporada ATUAL usa o
numero real (jogos_processados ao vivo).

Le o heartbeat vivo (data/.coleta_status.json, escrito por scraper.py a
cada jogo) e acha a posicao do campeonato/temporada atual dentro da
FILA -- tudo antes dessa posicao ja foi concluido. Nao depende do log
do processo em background, que fica bufferizado e as vezes demora a
aparecer.

Uso:
    python progresso_coleta.py            # imprime uma vez
    python progresso_coleta.py --watch     # atualiza a cada 15s (Ctrl+C pra sair)
"""
import argparse
import json
import os
import time

from scraper import STATUS_PATH

FILA = (
    [("premier-league", t) for t in (23, 22, 21)]
    + [("champions-league", t) for t in (24, 23, 22, 21)]
    + [
        (liga, t)
        for liga in ("europa-league", "la-liga", "serie-a", "bundesliga", "ligue-1")
        for t in (25, 24, 23, 22, 21)
    ]
)

_LIGA_20_TIMES = 380  # turno/returno, 20 times
_LIGA_18_TIMES = 306  # turno/returno, 18 times
_CL_ANTIGO, _CL_NOVO = 125, 189  # grupos (32 times) vs liga suica (36 times, 24/25+)
_EL_ANTIGO, _EL_NOVO = 133, 189

ESTIMATIVA_JOGOS = {}
for _t in (24, 23, 22, 21):
    ESTIMATIVA_JOGOS[("premier-league", _t)] = _LIGA_20_TIMES
for _t in (25, 24, 23, 22, 21):
    ESTIMATIVA_JOGOS[("la-liga", _t)] = _LIGA_20_TIMES
    ESTIMATIVA_JOGOS[("serie-a", _t)] = _LIGA_20_TIMES
    ESTIMATIVA_JOGOS[("bundesliga", _t)] = _LIGA_18_TIMES
    ESTIMATIVA_JOGOS[("ligue-1", _t)] = _LIGA_18_TIMES if _t >= 23 else _LIGA_20_TIMES
    ESTIMATIVA_JOGOS[("champions-league", _t)] = _CL_NOVO if _t >= 24 else _CL_ANTIGO
    ESTIMATIVA_JOGOS[("europa-league", _t)] = _EL_NOVO if _t >= 24 else _EL_ANTIGO

TOTAL_ESTIMADO = sum(ESTIMATIVA_JOGOS[j] for j in FILA)


def _indice_atual(campeonato, temporada_resolvida):
    """FILA guarda o --temporada (ano cheio de 2 digitos, ex: 24) que foi
    PASSADO pro scraper; o heartbeat guarda o 'year' RESOLVIDO pela API
    (ex: '24/25'). Mesmo casamento por substring que temporada_por_ano()
    ja usa."""
    for i, (liga, t) in enumerate(FILA):
        if liga == campeonato and str(t) in str(temporada_resolvida):
            return i
    return None


def _linha_progresso():
    if not os.path.exists(STATUS_PATH):
        return "Sem heartbeat ainda -- coleta pode nao ter comecado (ou ainda na 1a chamada de API)."

    with open(STATUS_PATH, encoding="utf-8") as f:
        s = json.load(f)

    idx = _indice_atual(s["campeonato"], s["temporada"])
    if idx is None:
        return (f"Aviso: heartbeat mostra {s['campeonato']} {s['temporada']}, que nao esta "
                "na FILA conhecida desse resume -- coleta rodando outra coisa, ou FILA "
                "desatualizada (ver docstring).")

    jogos_antes = sum(ESTIMATIVA_JOGOS[j] for j in FILA[:idx])
    jogos_atual = s["jogos_processados"]
    jogos_feitos = min(jogos_antes + jogos_atual, TOTAL_ESTIMADO)
    pct = jogos_feitos / TOTAL_ESTIMADO * 100

    largura = 30
    preenchido = int(largura * jogos_feitos / TOTAL_ESTIMADO)
    barra = "#" * preenchido + "-" * (largura - preenchido)

    temporadas_concluidas = idx + (1 if s["concluido"] else 0)
    situacao = "concluida" if s["concluido"] else "em andamento"
    return (f"[{barra}] {pct:.0f}%  (~{jogos_feitos}/{TOTAL_ESTIMADO} jogos estimados)\n"
            f"Atual: {s['campeonato']} temporada {s['temporada']} -- "
            f"{jogos_atual} jogo(s) coletado(s) nessa rodada ({situacao})\n"
            f"Temporadas: {temporadas_concluidas}/{len(FILA)} concluidas")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true", help="atualiza a cada 15s ate Ctrl+C")
    a = ap.parse_args()

    if not a.watch:
        print(_linha_progresso())
        return

    try:
        while True:
            os.system("cls" if os.name == "nt" else "clear")
            print("=== PROGRESSO DA COLETA (atualiza a cada 15s, Ctrl+C pra sair) ===\n")
            print(_linha_progresso(), flush=True)
            time.sleep(15)
    except KeyboardInterrupt:
        print("\nParado.")


if __name__ == "__main__":
    main()
