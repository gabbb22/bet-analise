# -*- coding: utf-8 -*-
"""
Prototipo de exploracao: a Odds-API.io (mesma que ja usamos pro futebol em
odds_api.py) cobre esports? Ver CONTEXTO.md / conversa de 15/08/2026.

Reaproveita _get() de odds_api.py (auth + retry ja prontos) so pra sondar,
NA ORDEM, os 3 endpoints que ja usamos pra futebol, agora com sport=esports:

  1. /leagues?sport=esports   -> quais ligas/jogos existem
  2. /events?sport=esports&league=<uma liga>  -> jogos futuros, formato
  3. /odds?eventId=<um jogo>  -> quais mercados tem (map handicap, total
     de mapas, etc) e se a Bet365 posta odd pra eles

Deliberadamente poucas chamadas (plano free = 100/h, compartilhado com as
coletas de futebol) -- e so pra confirmar cobertura antes de decidir se vale
construir um cliente de esports de verdade em cima disso.

Uso:
    python prototipo_esports_odds.py
"""
import json
import os
import sys

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # nomes de time (LoL/Mobile Legends
    # usam simbolos fora do cp1252 do console do Windows, ex: "∞") -- sem isso
    # o script quebra com UnicodeEncodeError no meio da coleta (visto em teste
    # real 15/08/2026)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _shared.odds_api import _get

SEPARADOR = "=" * 70


def main():
    print(SEPARADOR)
    print("1) GET /leagues?sport=esports")
    print(SEPARADOR)
    try:
        ligas = _get("/leagues", sport="esports")
    except Exception as e:
        print(f"ERRO: {e}")
        return
    print(f"Total de ligas retornadas: {len(ligas)}\n")
    for liga in ligas:
        print(f"  - {liga}")

    if not ligas:
        print("\nNenhuma liga de esports retornada -- parar aqui.")
        return

    # Ordena por eventsCount desc -- liga com mais eventos tem mais chance
    # de ter jogo AINDA NAO REALIZADO (varias ligas do /leagues sao quase
    # todas 'settled', como visto no teste real: a 1a liga retornada so
    # tinha jogos ja encerrados e 0 mercado na Bet365).
    ligas_ordenadas = sorted(ligas, key=lambda l: l.get("eventsCount", 0), reverse=True)

    print("\n" + SEPARADOR)
    print("2) GET /events?sport=esports&league=<liga> -- top 6 ligas por eventsCount")
    print(SEPARADOR)
    ligas_com_jogo = []
    for liga in ligas_ordenadas[:6]:
        slug = liga["slug"]
        jogos = _get("/events", sport="esports", league=slug)
        nao_settled = [j for j in jogos if j.get("status") != "settled"]
        print(f"  {liga['name']} ({slug}): {len(jogos)} jogos, {len(nao_settled)} nao-settled")
        if nao_settled:
            ligas_com_jogo.append((liga, nao_settled))

    if not ligas_com_jogo:
        print("\nNenhuma das ligas testadas tem jogo nao-settled agora -- parar aqui.")
        return

    # Checa odds em CADA liga (nao so a primeira) -- teste real mostrou que
    # cobertura de odds varia MUITO por jogo/liga (Mobile Legends com 138
    # jogos pendentes e 0 mercado postado, enquanto LoL LCS teve 19
    # mercados no 1o jogo testado). Uma unica liga nao representa o todo.
    print("\n" + SEPARADOR)
    print("3) GET /odds?eventId=<jogo>&bookmakers=Bet365 -- 2 jogos por liga")
    print(SEPARADOR)
    primeiro_com_mercado = None
    for liga, candidatos in ligas_com_jogo:
        print(f"\n  {liga['name']}:")
        for jogo in candidatos[:2]:
            event_id = jogo["id"]
            odds = _get("/odds", eventId=event_id, bookmakers="Bet365")
            mercados = odds.get("bookmakers", {}).get("Bet365", [])
            print(f"    {jogo.get('home')} x {jogo.get('away')} (status={jogo.get('status')}): {len(mercados)} mercados")
            if mercados and primeiro_com_mercado is None:
                primeiro_com_mercado = (liga, jogo, mercados)

    if primeiro_com_mercado is None:
        print("\nNenhum dos jogos testados (em nenhuma liga) tinha odd postada na Bet365 ainda -- "
              "rode de novo mais perto do horario dos jogos listados acima.")
        return

    liga, jogo, mercados = primeiro_com_mercado
    print("\n" + SEPARADOR)
    print(f"Detalhe: {jogo.get('home')} x {jogo.get('away')} ({liga['name']})")
    print(SEPARADOR)
    print(f"Mercados disponiveis ({len(mercados)}):")
    for m in mercados:
        print(f"  - {m.get('name')}")
    print("\nFormato bruto (1o mercado):")
    print(json.dumps(mercados[0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
