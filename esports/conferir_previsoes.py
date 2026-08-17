# -*- coding: utf-8 -*-
"""
Fecha o loop do backtest prospectivo (ver varredura_esports.py e conversa
de 15/08/2026 sobre criterio de acertividade): le previsoes_esports.csv,
acha as partidas com resultado='pendente' que ja tem resultado real no
historico coletado (data_esports/<jogo>/partidas.csv, atualizado pela
coleta diaria em coletar_diario.ps1), e preenche 'venceu'/'perdeu'.

Casa por (time_id_bo3, oponente_id_bo3) dentro de uma janela de +/- 2 dias
da data_partida prevista -- nao so pelo dia exato, porque partida de
esports remarca com frequencia (mesma logica de "nao confiar em horario
exato" que ja apareceu no projeto). Se achar mais de uma partida na
janela entre os mesmos 2 times (raro, mas pode acontecer em torneio Bo
longo com fase de grupos), pega a mais proxima da data prevista.

Uso:
    python conferir_previsoes.py
"""
import csv
import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

PREVISOES_PATH = "esports/previsoes_esports.csv"
JANELA_DIAS = 2


def _partidas_jogo(jogo, cache={}):
    if jogo not in cache:
        caminho = os.path.join("esports", jogo, "data", "partidas.csv")
        if not os.path.exists(caminho):
            cache[jogo] = None
        else:
            p = pd.read_csv(caminho)
            p["data_utc_dt"] = pd.to_datetime(p["data_utc"], utc=True, errors="coerce")
            cache[jogo] = p
    return cache[jogo]


def achar_resultado(jogo, mercado, linha_mercado, time_id, oponente_id, data_prevista_str):
    """'venceu'/'perdeu' -- MAS o que significa isso depende do mercado
    (bug real achado 15-16/08/2026: a 1a versao sempre comparava vencedor
    da PARTIDA, mesmo pra linha de mercado Totals -- resolveu "Team Liquid
    Totals >2,5" como 'venceu' so porque o Team Liquid ganhou a partida,
    quando na verdade a serie teve 2 mapas no total, ABAIXO da linha
    2,5 -- resultado certo seria 'perdeu'. ML usa vencedor da partida;
    Totals usa total de mapas vs a linha, mesma convencao de avaliar_2way
    ('venceu' == valor > linha, o lado 'mais' que o modelo mede)."""
    p = _partidas_jogo(jogo)
    if p is None or not data_prevista_str:
        return None
    try:
        data_prevista = pd.to_datetime(data_prevista_str, utc=True)
    except (ValueError, TypeError):
        return None

    entre_os_dois = p[
        ((p["time1_id"] == time_id) & (p["time2_id"] == oponente_id))
        | ((p["time1_id"] == oponente_id) & (p["time2_id"] == time_id))
    ].copy()
    if entre_os_dois.empty:
        return None

    entre_os_dois["dist_dias"] = (entre_os_dois["data_utc_dt"] - data_prevista).abs().dt.days
    candidatos = entre_os_dois[entre_os_dois["dist_dias"] <= JANELA_DIAS]
    if candidatos.empty:
        return None
    linha = candidatos.sort_values("dist_dias").iloc[0]

    if mercado == "ML":
        return "venceu" if linha["vencedor_id"] == time_id else "perdeu"
    if mercado == "Totals":
        total_mapas = linha["placar_time1"] + linha["placar_time2"]
        return "venceu" if total_mapas > float(linha_mercado) else "perdeu"
    return None  # Spread e handicap de mapa: sinal ainda nao decifrado, nao resolve aqui


def main():
    if not os.path.exists(PREVISOES_PATH):
        sys.exit(f"{PREVISOES_PATH} nao existe ainda -- rode varredura_esports.py primeiro.")

    with open(PREVISOES_PATH, newline="", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
        campos = linhas[0].keys() if linhas else []

    n_conferidas = 0
    for linha in linhas:
        if linha["resultado"] != "pendente":
            continue
        resultado = achar_resultado(
            linha["jogo"],
            linha["mercado"],
            linha["linha"],
            int(float(linha["time_id_bo3"])),
            int(float(linha["oponente_id_bo3"])) if linha["oponente_id_bo3"] else None,
            linha["data_partida"],
        )
        if resultado is not None:
            linha["resultado"] = resultado
            linha["conferido_em"] = datetime.now(timezone.utc).isoformat()
            n_conferidas += 1

    if n_conferidas:
        with open(PREVISOES_PATH, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos)
            w.writeheader()
            w.writerows(linhas)

    pendentes = sum(1 for linha in linhas if linha["resultado"] == "pendente")
    print(f"{n_conferidas} previsao(oes) conferida(s) agora. {pendentes} ainda pendente(s) "
          f"(partida nao terminou ou ainda nao foi recoletada -- rode a coleta diaria antes).")


if __name__ == "__main__":
    main()
