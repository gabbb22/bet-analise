# -*- coding: utf-8 -*-
"""
Captura BRUTA de mercados de handicap (Spread da serie, e os de mapa --
CS2 so: 1st/2nd Map Handicap, 1st/2nd Map Rounds Handicap, Map N - Rounds)
-- SEM tentar avaliar contra o modelo ainda.

Por que bruto: testei a convencao de sinal do campo 'hdp' de duas formas
(correlacao com mandante/visitante, correlacao com favorito no ML) e
NENHUMA bateu de forma consistente (ver conversa 15/08/2026) -- 3 de 10
casos tinham hdp negativo com o time errado favorito em cada teste. Ativar
avaliacao com o sinal errado publicaria numero com cara de valido mas
sistematicamente invertido -- pior que nao ter o mercado.

Em vez de adivinhar, grava a odd tal como veio agora (antes da partida) e
reconciliar_handicaps.py preenche o placar real depois que ela termina --
aí sim da pra decifrar a convencao com CERTEZA (comparando contra o placar
de verdade), nao por correlacao indireta.

Coleta incremental: pula (evento_id, mercado) ja capturado.

Uso:
    python capturar_handicaps.py                  # todos os jogos, janela de 2 dias
    python capturar_handicaps.py --jogos cs2
"""
import argparse
import csv
import os
import sys
from datetime import datetime, timezone

import pandas as pd

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from esports_odds import JOGOS_SUPORTADOS, JOGOS_COM_ODDS, eventos
from _shared.odds_api import odds_evento
from modelo_esports import id_time

CAPTURA_PATH = "esports/handicaps_brutos.csv"

# nomes de mercado com forma {hdp, home, away} -- Spread e serie inteira,
# os "Map N" so existem pra CS2 (ver mapas.csv, unico jogo com dado de
# mapa). "Winning Margin"/"Correct Round Score"/"Lines" ficam de fora --
# sao multi-via ou mistura varios mercados num objeto so, forma diferente
# demais pra capturar com o mesmo esquema.
NOMES_HANDICAP = [
    "Spread",
    "1st Map Handicap", "2nd Map Handicap",
    "1st Map Rounds Handicap", "2nd Map Rounds Handicap",
    "Map 1 - Rounds", "Map 2 - Rounds",
]

JANELA_DIAS_PADRAO = 2
MAX_EVENTOS_PADRAO = 30


def gravar_captura(linha):
    novo = not os.path.exists(CAPTURA_PATH)
    if novo:
        campos = list(linha.keys())
    else:
        with open(CAPTURA_PATH, newline="", encoding="utf-8") as f:
            campos = next(csv.reader(f))
    with open(CAPTURA_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        if novo:
            w.writeheader()
        w.writerow(linha)


def _ja_capturados():
    if not os.path.exists(CAPTURA_PATH):
        return set()
    df = pd.read_csv(CAPTURA_PATH, dtype=str)
    return set((df["evento_id"].astype(str) + "|" + df["mercado"]).unique())


def capturar_evento(jogo, evento, ja_tenho, verboso=True):
    mercados = odds_evento(evento["id"])
    ids = {}
    for lado_nome in (evento["home"], evento["away"]):
        achados = id_time(jogo, lado_nome)
        if len(achados) == 1:
            ids[lado_nome] = achados[0][0]

    gravadas = 0
    for nome_mercado in NOMES_HANDICAP:
        chave = f"{evento['id']}|{nome_mercado}"
        if chave in ja_tenho:
            continue
        linhas_mercado = mercados.get(nome_mercado, {}).get("odds", [])
        for o in linhas_mercado:
            if o.get("hdp") is None or o.get("home") is None or o.get("away") is None:
                continue
            gravar_captura({
                "timestamp_captura": datetime.now(timezone.utc).isoformat(),
                "jogo": jogo,
                "evento_id": evento["id"],
                "liga": evento["league"]["name"],
                "data_partida": evento.get("date", ""),
                "mandante_odds_api": evento["home"],
                "visitante_odds_api": evento["away"],
                "mandante_id_bo3": ids.get(evento["home"], ""),
                "visitante_id_bo3": ids.get(evento["away"], ""),
                "mercado": nome_mercado,
                "hdp": o["hdp"],
                "odd_home": o["home"],
                "odd_away": o["away"],
                "placar_mandante_real": "",
                "placar_visitante_real": "",
                "conferido_em": "",
            })
            gravadas += 1
        if verboso and linhas_mercado:
            print(f"  {nome_mercado}: {len(linhas_mercado)} linha(s) capturada(s)")
        ja_tenho.add(chave)
    return gravadas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jogos", nargs="*", choices=sorted(JOGOS_SUPORTADOS), default=None)
    ap.add_argument("--dias", type=int, default=JANELA_DIAS_PADRAO)
    ap.add_argument("--max-eventos", type=int, default=MAX_EVENTOS_PADRAO)
    args = ap.parse_args()

    jogos_alvo = args.jogos or JOGOS_COM_ODDS
    ja_tenho = _ja_capturados()
    limite = pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=args.dias)

    total_eventos = 0
    total_linhas = 0
    for jogo in jogos_alvo:
        print(f"\n########## {jogo} ##########")
        try:
            eventos_do_jogo = eventos(jogo)
        except Exception as e:
            # mesma cota compartilhada com varredura_lote_esports.py --
            # esgotar no meio derrubava o script inteiro sem isso
            # (confirmado ao vivo, 16/08/2026). Uma vez esgotada, todo
            # jogo restante falharia igual -- para tudo.
            print(f"\n! parando -- {e}", file=sys.stderr)
            break
        for evento in eventos_do_jogo:
            if total_eventos >= args.max_eventos:
                print(f"\n(limite de {args.max_eventos} eventos -- parando)")
                break
            if evento["status"] != "pending":
                continue
            try:
                data_evento = pd.to_datetime(evento["date"], utc=True)
            except (ValueError, TypeError):
                continue
            if data_evento > limite:
                continue
            print(f"\n--- {evento['home']} x {evento['away']} ({evento['league']['name']}) ---")
            total_eventos += 1
            try:
                total_linhas += capturar_evento(jogo, evento, ja_tenho)
            except Exception as e:
                print(f"  ! erro: {e}", file=sys.stderr)
        else:
            continue
        break

    print(f"\n\n=== {total_eventos} evento(s) verificado(s), {total_linhas} linha(s) de handicap capturada(s) em {CAPTURA_PATH} ===")


if __name__ == "__main__":
    main()
