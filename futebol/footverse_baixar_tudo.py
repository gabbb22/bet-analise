# -*- coding: utf-8 -*-
"""
Popula data_footverse/ com jogadores() + times() de TODAS as ligas
mapeadas em LIGA_FOOTVERSE -- ate 16/08/2026 so Premier League tinha
sido baixada (footverse.py so busca sob demanda, quando algo pede um
jogador especifico; ninguem tinha pedido das outras 7 ainda). Achado
pelo Gabriel revisando data_footverse/.

Nao toca no Sofascore -- Footverse e uma API de terceiro totalmente
separada (footverse.sahilgdwn.workers.dev), seguro rodar mesmo durante
bloqueio/silencio do Sofascore.

Uso:
    python footverse_baixar_tudo.py
"""
import sys

from footverse import LIGA_FOOTVERSE, jogadores, times

for liga in sorted(LIGA_FOOTVERSE):
    for nome, fn in [("jogadores", jogadores), ("times", times)]:
        try:
            df = fn(liga)
            print(f"  {liga:<18} {nome}: {len(df)} linha(s)")
        except SystemExit as e:
            print(f"  {liga:<18} {nome}: FALHOU -- {e}", file=sys.stderr)
        except Exception as e:
            print(f"  {liga:<18} {nome}: ERRO -- {type(e).__name__}: {e}", file=sys.stderr)

print("\nPronto.")
