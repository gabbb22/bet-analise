# -*- coding: utf-8 -*-
"""
Captura a odd de fechamento (closing line) dos bilhetes pendentes em
data/log_apostas.csv, perto do apito inicial de cada jogo.

Contexto (ver CONTEXTO.md, "O que falta construir" item 3 e a secao de CLV
de 10/08/2026): bater a linha de fechamento consistentemente e o sinal mais
confiavel de que o modelo funciona, mais confiavel que o saldo bruto
acumulado (que so vira sinal de verdade depois de dezenas de bilhetes). Ate
agora so registravamos a odd no momento em que o bilhete foi dado -- essa
captura fecha a lacuna.

So cobre o que odds_api.py cobre hoje (Brasileirao, Liga Profesional
Argentina, Liga MX Apertura) e so o mercado de escanteio por time (Team
Corners), que e o unico mercado em uso real no log hoje -- ver
CAMPEONATO_TO_LIGA e o filtro por `mercado` abaixo. Outros mercados/ligas
sao pulados com aviso, nao dao erro.

Idempotente: roda quantas vezes quiser antes do apito, sempre sobrescreve
`odd_fechamento` com o preco mais recente -- a ultima captura antes do jogo
sair da lista de eventos futuros da API e o fechamento de fato. Pensado pra
rodar via `.github/workflows/fechamento.yml` a cada 30min, mas funciona
igual rodado a mao.

Uso:
    python fechamento.py
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _shared.odds_api import buscar_evento, odds_evento, escanteios_time

CAMPEONATO_TO_LIGA = {
    "Brasileirão": "brasileirao",
    "Liga Profesional Argentina": "liga-argentina",
    "Liga MX Apertura": "liga-mx-apertura",
    "Libertadores": "libertadores",  # so fase eliminatoria, ver LIGAS_SUPORTADAS em odds_api.py
}

JANELA_HORAS = 2  # so tenta captura pra jogos com apito em ate N horas

_DIR = os.path.dirname(__file__)
_LOG = os.path.join(_DIR, "data", "log_apostas.csv")


def _carregar_log():
    df = pd.read_csv(_LOG, encoding="utf-8", dtype={"odd_fechamento": object})
    if "odd_fechamento" not in df.columns:
        idx = df.columns.get_loc("odd") + 1
        df.insert(idx, "odd_fechamento", "")
    return df


def _candidatos(df):
    """Linhas que ainda podem receber captura: bilhete real (nao
    'observacao nao apostada'), pendente, sem fechamento ja capturado, e no
    mercado que sabemos buscar automaticamente."""
    vazio = df["odd_fechamento"].isna() | (df["odd_fechamento"].astype(str).str.strip() == "")
    return df[
        (df["resultado"] == "pendente")
        & (df["categoria"] != "cancelado")
        & vazio
        & (df["mercado"] == "Escanteio")
    ]


def _preco_para_linha(row, agora):
    """Retorna (preco, aviso_ou_None) ou (None, motivo_do_skip)."""
    liga = CAMPEONATO_TO_LIGA.get(row["campeonato"])
    if liga is None:
        return None, f"campeonato '{row['campeonato']}' sem cobertura na API"

    try:
        mandante, visitante = [t.strip() for t in row["confronto"].split(" x ", 1)]
    except ValueError:
        return None, f"confronto '{row['confronto']}' nao separou em 'A x B'"

    evento = buscar_evento(liga, mandante, visitante)
    if evento is None:
        return None, "jogo nao encontrado na API (ainda longe, ja comecou, ou nome ambiguo)"

    apito = pd.to_datetime(evento.get("date"), utc=True, errors="coerce")
    if pd.isna(apito):
        return None, f"nao consegui interpretar a data do evento ({evento.get('date')!r})"

    horas_ate_apito = (apito - agora).total_seconds() / 3600
    if horas_ate_apito > JANELA_HORAS:
        return None, f"fora da janela ainda (apito em {horas_ate_apito:.1f}h, janela={JANELA_HORAS}h)"
    if horas_ate_apito < 0:
        return None, "apito ja passou e ainda apareceu na lista de eventos -- pulando por seguranca"

    mercados = odds_evento(evento["id"])
    esc = escanteios_time(mercados)

    if row["time_alvo"] == mandante:
        lado_evento = "mandante"
    elif row["time_alvo"] == visitante:
        lado_evento = "visitante"
    else:
        return None, f"time_alvo '{row['time_alvo']}' nao bateu com mandante/visitante do evento"

    if lado_evento not in esc:
        return None, "mercado 'Team Corners' nao disponivel pra esse time nessa consulta"

    linha_api, odd_mais, odd_menos = esc[lado_evento]
    preco = odd_mais if row["lado"] == "mais" else odd_menos
    if preco is None:
        return None, f"lado '{row['lado']}' sem preco no mercado da API"

    aviso = None
    try:
        if linha_api is not None and float(linha_api) != float(row["linha"]):
            aviso = f"linha mudou de {row['linha']} (bilhete) para {linha_api} (API) -- CLV aproximado"
    except (TypeError, ValueError):
        pass

    return float(preco), aviso


def main():
    df = _carregar_log()
    candidatos = _candidatos(df)

    if candidatos.empty:
        print("Nenhum bilhete pendente elegivel pra captura agora (ou todos ja tem fechamento).")
        return

    agora = pd.Timestamp.now(tz="UTC")
    mudou = False

    for idx, row in candidatos.iterrows():
        preco, extra = _preco_para_linha(row, agora)
        rotulo = f"#{row['id']} {row['confronto']} -- {row['time_alvo']} {row['lado']} {row['linha']}"
        if preco is None:
            print(f"[pulado] {rotulo}: {extra}")
            continue
        df.loc[idx, "odd_fechamento"] = preco
        mudou = True
        aviso = f" (AVISO: {extra})" if extra else ""
        print(f"[capturado] {rotulo}: odd_fechamento={preco}{aviso}")

    if mudou:
        df.to_csv(_LOG, index=False, encoding="utf-8")
        print("\nlog_apostas.csv atualizado.")
    else:
        print("\nNenhuma captura nova nessa rodada.")


if __name__ == "__main__":
    sys.exit(main())
