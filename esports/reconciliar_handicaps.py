# -*- coding: utf-8 -*-
"""
Fecha o loop de capturar_handicaps.py: le handicaps_brutos.csv, acha o
placar REAL (partidas.csv pra Spread da serie; mapas.csv pra handicap de
mapa especifico, CS2 so) das partidas ja finalizadas, e preenche
placar_mandante_real/placar_visitante_real.

Isso NAO decifra a convencao de sinal sozinho -- so junta odd bruta +
placar real na mesma linha. A decifracao e o passo seguinte, manual:
olhar um punhado de linhas resolvidas e checar se hdp negativo bate com
"mandante precisa vencer por mais que |hdp|" ou o contrario (ou alguma
outra regra). So depois disso vale a pena escrever o codigo de avaliacao
de verdade pra Spread/handicap de mapa.

Uso:
    python reconciliar_handicaps.py
"""
import csv
import os
import sys
from datetime import datetime, timezone

import pandas as pd

JANELA_DIAS = 2


def _partidas(jogo, cache={}):
    if jogo not in cache:
        caminho = os.path.join("esports", jogo, "data", "partidas.csv")
        if not os.path.exists(caminho):
            cache[jogo] = None
        else:
            p = pd.read_csv(caminho)
            p["data_utc_dt"] = pd.to_datetime(p["data_utc"], utc=True, errors="coerce")
            cache[jogo] = p
    return cache[jogo]


def _mapas(jogo, cache={}):
    if jogo not in cache:
        caminho = os.path.join("esports", jogo, "data", "mapas.csv")
        cache[jogo] = pd.read_csv(caminho) if os.path.exists(caminho) else None
    return cache[jogo]


def _achar_partida(jogo, mandante_id, visitante_id, data_str):
    p = _partidas(jogo)
    if p is None or not data_str:
        return None
    try:
        data_prevista = pd.to_datetime(data_str, utc=True)
    except (ValueError, TypeError):
        return None
    entre_os_dois = p[
        ((p["time1_id"] == mandante_id) & (p["time2_id"] == visitante_id))
        | ((p["time1_id"] == visitante_id) & (p["time2_id"] == mandante_id))
    ].copy()
    if entre_os_dois.empty:
        return None
    entre_os_dois["dist_dias"] = (entre_os_dois["data_utc_dt"] - data_prevista).abs().dt.days
    candidatos = entre_os_dois[entre_os_dois["dist_dias"] <= JANELA_DIAS]
    if candidatos.empty:
        return None
    return candidatos.sort_values("dist_dias").iloc[0]


def _placar_real(jogo, mercado, mandante_id, visitante_id, data_str):
    """Retorna (placar_mandante, placar_visitante) na perspectiva do
    MANDANTE (odds-api) -- None se a partida/mapa correspondente ainda
    nao foi encontrado no historico coletado."""
    partida = _achar_partida(jogo, mandante_id, visitante_id, data_str)
    if partida is None:
        return None

    if mercado == "Spread":
        if partida["time1_id"] == mandante_id:
            return partida["placar_time1"], partida["placar_time2"]
        return partida["placar_time2"], partida["placar_time1"]

    # mercados de MAPA (so CS2) -- "1st"/"Map 1" = numero 1, "2nd"/"Map 2" = numero 2
    numero = 1 if ("1st" in mercado or "Map 1" in mercado) else 2
    mapas = _mapas(jogo)
    if mapas is None:
        return None
    linha_mapa = mapas[(mapas["match_id"] == partida["match_id"]) & (mapas["numero"] == numero)]
    if linha_mapa.empty:
        return None
    m = linha_mapa.iloc[0]
    if pd.isna(m.get("vencedor_id")) or m.get("vencedor_id") == "":
        return None
    if m["vencedor_id"] == mandante_id:
        return m["placar_vencedor"], m["placar_perdedor"]
    elif m["perdedor_id"] == mandante_id:
        return m["placar_perdedor"], m["placar_vencedor"]
    return None


def main():
    if not os.path.exists("esports/handicaps_brutos.csv"):
        sys.exit("esports/handicaps_brutos.csv nao existe ainda -- rode capturar_handicaps.py primeiro.")

    with open("esports/handicaps_brutos.csv", newline="", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
        campos = list(linhas[0].keys()) if linhas else []

    n_conferidas = 0
    for linha in linhas:
        if linha["placar_mandante_real"]:
            continue
        mandante_id = linha["mandante_id_bo3"]
        visitante_id = linha["visitante_id_bo3"]
        if not mandante_id or not visitante_id:
            continue
        resultado = _placar_real(
            linha["jogo"], linha["mercado"],
            int(float(mandante_id)), int(float(visitante_id)),
            linha["data_partida"],
        )
        if resultado is not None:
            pm, pv = resultado
            linha["placar_mandante_real"] = pm
            linha["placar_visitante_real"] = pv
            linha["conferido_em"] = datetime.now(timezone.utc).isoformat()
            n_conferidas += 1

    if n_conferidas:
        with open("esports/handicaps_brutos.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos)
            w.writeheader()
            w.writerows(linhas)

    pendentes = sum(1 for l in linhas if not l["placar_mandante_real"])
    print(f"{n_conferidas} linha(s) conferida(s) agora. {pendentes} ainda pendente(s).")


if __name__ == "__main__":
    main()
