"""
Coleta dados de jogos do Brasileirao Serie A a partir da API interna do Sofascore.

Gera 4 arquivos CSV em data/:
  partidas.csv     -> um registro por jogo (placar, arbitro, data, mando)
  time_jogo.csv    -> estatisticas de time por jogo E por periodo (ALL / 1ST / 2ND)
  jogador_jogo.csv -> estatisticas de jogador por jogo (chutes, faltas, rating, minutos)
  eventos.csv      -> incidentes (gols, cartoes, substituicoes) com o minuto

Coleta incremental: jogos que ja estao no CSV nao sao baixados de novo.

Uso:
    python scraper.py                # temporada atual, todas as rodadas ja jogadas
    python scraper.py --temporada 2025
    python scraper.py --rodadas 20 21 22
"""

import argparse
import csv
import os
import random
import sys
import time

from curl_cffi import requests as cffi_requests
from curl_cffi import CurlError

TORNEIO_ID = 325  # Brasileirao Serie A no Sofascore
# Dois dominios servem a mesma API. Se um bloquear, o script cai no outro.
BASES = [
    "https://api.sofascore.com/api/v1",
    "https://www.sofascore.com/api/v1",
]
DIR_DADOS = "data"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    "Referer": "https://www.sofascore.com/",
    "Origin": "https://www.sofascore.com",
}

# impersonate="chrome" replica a assinatura TLS do navegador.
# Sem isso o Cloudflare do Sofascore devolve 403 em toda requisicao.
sessao = cffi_requests.Session(impersonate="chrome")
sessao.headers.update(HEADERS)

_base_atual = 0  # indice da BASES em uso


def buscar(caminho, tentativas=3):
    """GET com pausa educada, retry e troca de dominio. None se nao existir."""
    global _base_atual

    for tentativa in range(tentativas):
        base = BASES[_base_atual]
        time.sleep(random.uniform(1.5, 3.0))
        try:
            r = sessao.get(f"{base}{caminho}", timeout=25)
        except (CurlError, OSError) as e:
            print(f"  ! erro de rede em {caminho}: {e}", file=sys.stderr)
            continue

        if r.status_code == 404:
            return None
        if r.status_code == 200:
            try:
                return r.json()
            except (ValueError, UnicodeDecodeError):
                return None

        if r.status_code in (403, 429):
            # tenta o outro dominio antes de simplesmente esperar
            proximo = (_base_atual + 1) % len(BASES)
            if proximo != _base_atual and tentativa == 0:
                _base_atual = proximo
                print(f"  ! {r.status_code}, trocando para {BASES[_base_atual]}",
                      file=sys.stderr)
                continue
            espera = 20 * (tentativa + 1)
            print(f"  ! bloqueio {r.status_code}, esperando {espera}s", file=sys.stderr)
            time.sleep(espera)
            continue

        print(f"  ! status {r.status_code} em {caminho}", file=sys.stderr)

    return None


def temporada_atual():
    dados = buscar(f"/unique-tournament/{TORNEIO_ID}/seasons")
    if not dados or not dados.get("seasons"):
        raise SystemExit("Nao consegui listar as temporadas.")
    s = dados["seasons"][0]
    return s["id"], s["year"]


def temporada_por_ano(ano):
    dados = buscar(f"/unique-tournament/{TORNEIO_ID}/seasons")
    for s in dados.get("seasons", []):
        if str(ano) in str(s.get("year", "")):
            return s["id"], s["year"]
    raise SystemExit(f"Temporada {ano} nao encontrada.")


def ids_ja_coletados():
    caminho = os.path.join(DIR_DADOS, "partidas.csv")
    if not os.path.exists(caminho):
        return set()
    with open(caminho, newline="", encoding="utf-8") as f:
        return {linha["jogo_id"] for linha in csv.DictReader(f)}


def gravar(nome, linhas):
    """Append em CSV, criando cabecalho na primeira vez."""
    if not linhas:
        return
    caminho = os.path.join(DIR_DADOS, nome)
    novo = not os.path.exists(caminho)
    campos = list(linhas[0].keys())
    with open(caminho, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        if novo:
            w.writeheader()
        for linha in linhas:
            w.writerow(linha)


def coletar_jogo(evento, rodada):
    """Baixa os 4 blocos de um jogo e devolve as linhas de cada tabela."""
    jogo_id = evento["id"]
    mandante = evento["homeTeam"]["name"]
    visitante = evento["awayTeam"]["name"]
    print(f"  {mandante} x {visitante} (id {jogo_id})")

    detalhe = buscar(f"/event/{jogo_id}") or {}
    ev = detalhe.get("event", evento)

    arbitro = ev.get("referee", {}).get("name", "")
    if not arbitro:
        print("    ! arbitro ausente neste jogo", file=sys.stderr)

    partida = {
        "jogo_id": jogo_id,
        "rodada": rodada,
        "data_utc": ev.get("startTimestamp", ""),
        "mandante": mandante,
        "visitante": visitante,
        "gols_mandante": ev.get("homeScore", {}).get("current", ""),
        "gols_visitante": ev.get("awayScore", {}).get("current", ""),
        "gols_mandante_1t": ev.get("homeScore", {}).get("period1", ""),
        "gols_visitante_1t": ev.get("awayScore", {}).get("period1", ""),
        "arbitro": arbitro,
        "estadio": (ev.get("venue") or {}).get("stadium", {}).get("name", ""),
    }

    # --- estatisticas de time, por periodo ---
    linhas_time = []
    stats = buscar(f"/event/{jogo_id}/statistics")
    if stats:
        for bloco in stats.get("statistics", []):
            periodo = bloco.get("period", "ALL")  # ALL, 1ST, 2ND
            for grupo in bloco.get("groups", []):
                for item in grupo.get("statisticsItems", []):
                    linhas_time.append({
                        "jogo_id": jogo_id,
                        "periodo": periodo,
                        "grupo": grupo.get("groupName", ""),
                        "estatistica": item.get("name", ""),
                        "mandante": item.get("home", ""),
                        "visitante": item.get("away", ""),
                    })

    # --- estatisticas de jogador ---
    linhas_jog = []
    lineups = buscar(f"/event/{jogo_id}/lineups")
    if lineups:
        for lado, chave in (("mandante", "home"), ("visitante", "away")):
            for p in (lineups.get(chave) or {}).get("players", []):
                st = p.get("statistics") or {}
                if not st:
                    continue
                minutos = st.get("minutesPlayed", 0)
                linhas_jog.append({
                    "jogo_id": jogo_id,
                    "lado": lado,
                    "time": mandante if lado == "mandante" else visitante,
                    "jogador": p.get("player", {}).get("name", ""),
                    "jogador_id": p.get("player", {}).get("id", ""),
                    "posicao": p.get("position", ""),
                    "titular": not p.get("substitute", False),
                    "minutos": minutos,
                    "rating": st.get("rating", ""),
                    "chutes_total": st.get("totalShots", 0),
                    "chutes_no_gol": st.get("onTargetScoringAttempt", 0),
                    "chutes_fora": st.get("shotOffTarget", 0),
                    "chutes_bloqueados": st.get("blockedScoringAttempt", 0),
                    "gols": st.get("goals", 0),
                    "assistencias": st.get("goalAssist", 0),
                    "faltas_cometidas": st.get("fouls", 0),
                    "faltas_sofridas": st.get("wasFouled", 0),
                    "desarmes": st.get("totalTackle", 0),
                    "passes_certos": st.get("accuratePass", 0),
                    "passes_total": st.get("totalPass", 0),
                    "toques": st.get("touches", 0),
                    "impedimentos": st.get("totalOffside", 0),
                })

    # --- incidentes: gols, cartoes, substituicoes ---
    linhas_ev = []
    inc = buscar(f"/event/{jogo_id}/incidents")
    if inc:
        for i in inc.get("incidents", []):
            tipo = i.get("incidentType", "")
            if tipo not in ("goal", "card", "substitution", "penaltyShootout"):
                continue
            jogador = (i.get("player") or {}).get("name", "")
            # cartao de banco vem em playerName sem objeto player
            if not jogador:
                jogador = i.get("playerName", "")
            linhas_ev.append({
                "jogo_id": jogo_id,
                "tipo": tipo,
                "detalhe": i.get("incidentClass", ""),  # yellow, red, yellowRed, regular...
                "minuto": i.get("time", ""),
                "acrescimo": i.get("addedTime", ""),
                "lado": "mandante" if i.get("isHome") else "visitante",
                "jogador": jogador,
                "de_banco": bool(i.get("playerName") and not i.get("player")),
                "motivo": i.get("reason", ""),
            })

    return partida, linhas_time, linhas_jog, linhas_ev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--temporada", type=int, help="ano, ex: 2025. padrao: temporada atual")
    ap.add_argument("--rodadas", type=int, nargs="*", help="rodadas especificas")
    ap.add_argument("--max-rodadas", type=int, default=38)
    args = ap.parse_args()

    os.makedirs(DIR_DADOS, exist_ok=True)

    if args.temporada:
        temporada_id, ano = temporada_por_ano(args.temporada)
    else:
        temporada_id, ano = temporada_atual()
    print(f"Temporada {ano} (id {temporada_id})")

    ja_tenho = ids_ja_coletados()
    print(f"{len(ja_tenho)} jogos ja coletados, pulando esses.")

    rodadas = args.rodadas or range(1, args.max_rodadas + 1)
    novos = 0

    for rodada in rodadas:
        dados = buscar(
            f"/unique-tournament/{TORNEIO_ID}/season/{temporada_id}/events/round/{rodada}"
        )
        if not dados:
            continue
        eventos = dados.get("events", [])
        pendentes = [
            e for e in eventos
            if str(e["id"]) not in ja_tenho
            and e.get("status", {}).get("type") == "finished"
        ]
        if not pendentes:
            continue

        print(f"\nRodada {rodada}: {len(pendentes)} jogo(s) novo(s)")
        for evento in pendentes:
            try:
                partida, lt, lj, le = coletar_jogo(evento, rodada)
            except Exception as e:
                print(f"  ! falhou no jogo {evento['id']}: {e}", file=sys.stderr)
                continue
            gravar("partidas.csv", [partida])
            gravar("time_jogo.csv", lt)
            gravar("jogador_jogo.csv", lj)
            gravar("eventos.csv", le)
            ja_tenho.add(str(partida["jogo_id"]))
            novos += 1

    print(f"\nPronto. {novos} jogo(s) novo(s) gravado(s) em {DIR_DADOS}/")


if __name__ == "__main__":
    main()
