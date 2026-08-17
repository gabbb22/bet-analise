# -*- coding: utf-8 -*-
"""
Migracao pontual (15/08/2026): adiciona vencedor_id/perdedor_id aos
mapas.csv ja coletados ANTES da correcao em scraper_esports.py (que agora
grava isso desde o inicio pra coleta nova). Sem isso, mapas.csv antigo so
tem vencedor/perdedor por NOME, que nao bate com o nome de partidas.csv em
43% dos casos (ver aviso em modelo_esports.py) -- inviabiliza qualquer
mercado de nivel de mapa.

Roda 1 vez so, por jogo: le mapas.csv, busca GET /games/{id} pra cada
game_id que ainda nao tem vencedor_id preenchido, e reescreve o arquivo
inteiro (nao e append -- e correcao de linha existente, por isso nao usa
o esquema de gravar() dos coletores). NAO mexe em partidas.csv (que ja
esta correto desde a correcao anterior, ver conversa 15/08/2026).

Idempotente: pula linha que ja tem vencedor_id preenchido, entao rodar de
novo depois de uma interrupcao so retoma de onde parou.

Uso:
    python migrar_mapas_ids.py cs2
    python migrar_mapas_ids.py cs2 lol valorant dota2
"""
import argparse
import csv
import os
import sys

from esports_stats import DISCIPLINAS, _get
from scraper_esports import _pausa


def migrar(jogo):
    caminho = os.path.join("esports", jogo, "data", "mapas.csv")
    if not os.path.exists(caminho):
        print(f"{jogo}: {caminho} nao existe, pulando.")
        return

    with open(caminho, newline="", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
        campos = list(linhas[0].keys()) if linhas else []

    if "vencedor_id" not in campos:
        campos = campos + ["vencedor_id", "perdedor_id"]

    pendentes = [l for l in linhas if not l.get("vencedor_id")]
    print(f"{jogo}: {len(linhas)} mapa(s) no total, {len(pendentes)} sem id ainda.")

    corrigidos = 0
    for linha in pendentes:
        game_id = linha.get("game_id")
        if not game_id:
            continue
        _pausa()
        try:
            gdet = _get(f"/games/{game_id}")
        except Exception as e:
            print(f"  ! falhou game_id {game_id}: {e}", file=sys.stderr)
            continue
        linha["vencedor_id"] = (gdet.get("winner_team_clan") or {}).get("team", {}).get("id", "")
        linha["perdedor_id"] = (gdet.get("loser_team_clan") or {}).get("team", {}).get("id", "")
        corrigidos += 1
        if corrigidos % 50 == 0:
            print(f"  ... {corrigidos}/{len(pendentes)}")
            with open(caminho, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=campos)
                w.writeheader()
                w.writerows(linhas)

    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(linhas)

    print(f"{jogo}: {corrigidos} mapa(s) corrigido(s) agora, gravado em {caminho}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jogos", nargs="+", choices=sorted(DISCIPLINAS))
    args = ap.parse_args()
    for jogo in args.jogos:
        migrar(jogo)


if __name__ == "__main__":
    main()
