"""
Coleta dados de jogos de basquete a partir da API interna do Sofascore.

Schema proprio, separado do futebol (scraper.py) -- basquete nao tem escanteio,
cartao ou tempo/1T-2T, e sim quarto (1Q-4Q), pontos, rebotes, arremessos.
Arbitro nao e rastreado pelo Sofascore pra basquete (sem cartao/falta
discricionaria como no futebol, entao nao ha esse mercado).

Gera 3 arquivos CSV em data_basquete/:
  partidas_bq.csv     -> um registro por jogo (placar total e por quarto)
  time_jogo_bq.csv    -> estatisticas de time por jogo E por periodo (ALL/1Q/2Q/3Q/4Q/OT)
  jogador_jogo_bq.csv -> estatisticas de jogador por jogo (pontos, rebotes, arremessos...)

Coleta incremental: jogos que ja estao no CSV nao sao baixados de novo.

Uso:
    python scraper_basquete.py                    # WNBA, temporada atual
    python scraper_basquete.py --temporada 2026
"""

import argparse
import csv
import os
import random
import sys
import time

from curl_cffi import requests as cffi_requests
from curl_cffi import CurlError

# torneio_id confirmado direto na API (/unique-tournament/{id}) antes de entrar aqui
COMPETICOES = {
    "wnba": (486, "WNBA"),
}

BASES = [
    "https://api.sofascore.com/api/v1",
    "https://www.sofascore.com/api/v1",
]
DIR_DADOS = "basquete/wnba/data"  # so WNBA por enquanto -- quando NBA entrar, isso precisa virar parametro
LOCK_PATH = os.path.join(DIR_DADOS, ".coleta.lock")


def adquirir_lock(timeout=600):
    """Mesma protecao contra escrita concorrente do scraper.py -- ver
    CONTEXTO.md, corrupcao de partidas.csv em 03/08/2026."""
    os.makedirs(DIR_DADOS, exist_ok=True)
    inicio = time.time()
    while True:
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return
        except FileExistsError:
            if time.time() - inicio > timeout:
                sys.exit(f"Nao consegui pegar o lock de coleta em {timeout}s -- outra coleta "
                          f"parece estar rodando ({LOCK_PATH}).")
            print("  ! outra coleta em andamento, esperando o lock liberar...", file=sys.stderr)
            time.sleep(5)


def liberar_lock():
    try:
        os.remove(LOCK_PATH)
    except FileNotFoundError:
        pass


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

sessao = cffi_requests.Session(impersonate="chrome")
sessao.headers.update(HEADERS)

_base_atual = 0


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


def temporada_atual(torneio_id):
    dados = buscar(f"/unique-tournament/{torneio_id}/seasons")
    if not dados or not dados.get("seasons"):
        raise SystemExit("Nao consegui listar as temporadas.")
    s = dados["seasons"][0]
    return s["id"], s["year"]


def temporada_por_ano(torneio_id, ano):
    dados = buscar(f"/unique-tournament/{torneio_id}/seasons")
    for s in dados.get("seasons", []):
        if str(ano) in str(s.get("year", "")):
            return s["id"], s["year"]
    raise SystemExit(f"Temporada {ano} nao encontrada.")


def eventos_temporada(torneio_id, temporada_id):
    """Itera os eventos de uma temporada via paginacao."""
    pagina = 0
    while True:
        dados = buscar(f"/unique-tournament/{torneio_id}/season/{temporada_id}/events/last/{pagina}")
        if not dados or not dados.get("events"):
            return
        yield from dados["events"]
        if not dados.get("hasNextPage"):
            return
        pagina += 1


def ids_ja_coletados():
    caminho = os.path.join(DIR_DADOS, "partidas_bq.csv")
    if not os.path.exists(caminho):
        return set()
    with open(caminho, newline="", encoding="utf-8") as f:
        return {linha["jogo_id"] for linha in csv.DictReader(f)}


def gravar(nome, linhas):
    """Append em CSV, criando cabecalho na primeira vez.

    Usa o cabecalho ja existente no arquivo (nao a ordem de chaves do dict)
    pra decidir a ordem das colunas -- csv.DictReader mapeia por posicao.
    """
    if not linhas:
        return
    caminho = os.path.join(DIR_DADOS, nome)
    novo = not os.path.exists(caminho)
    if novo:
        campos = list(linhas[0].keys())
    else:
        with open(caminho, newline="", encoding="utf-8") as f:
            campos = next(csv.reader(f))
    with open(caminho, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        if novo:
            w.writeheader()
        for linha in linhas:
            w.writerow(linha)


def coletar_jogo(evento, rodada, campeonato):
    """Baixa os 3 blocos de um jogo de basquete e devolve as linhas de cada tabela."""
    jogo_id = evento["id"]
    mandante = evento["homeTeam"]["name"]
    visitante = evento["awayTeam"]["name"]
    print(f"  {mandante} x {visitante} (id {jogo_id})")

    detalhe = buscar(f"/event/{jogo_id}") or {}
    ev = detalhe.get("event", evento)

    hs = ev.get("homeScore", {})
    aws = ev.get("awayScore", {})

    partida = {
        "jogo_id": jogo_id,
        "campeonato": campeonato,
        "rodada": rodada,
        "data_utc": ev.get("startTimestamp", ""),
        "mandante": mandante,
        "visitante": visitante,
        "pontos_mandante": hs.get("current", ""),
        "pontos_visitante": aws.get("current", ""),
        "pontos_mandante_q1": hs.get("period1", ""),
        "pontos_mandante_q2": hs.get("period2", ""),
        "pontos_mandante_q3": hs.get("period3", ""),
        "pontos_mandante_q4": hs.get("period4", ""),
        "pontos_visitante_q1": aws.get("period1", ""),
        "pontos_visitante_q2": aws.get("period2", ""),
        "pontos_visitante_q3": aws.get("period3", ""),
        "pontos_visitante_q4": aws.get("period4", ""),
        "estadio": (ev.get("venue") or {}).get("stadium", {}).get("name", ""),
    }

    # --- estatisticas de time, por periodo (ALL, 1Q, 2Q, 3Q, 4Q, OT...) ---
    linhas_time = []
    vistos = set()
    stats = buscar(f"/event/{jogo_id}/statistics")
    if stats:
        for bloco in stats.get("statistics", []):
            periodo = bloco.get("period", "ALL")
            for grupo in bloco.get("groups", []):
                for item in grupo.get("statisticsItems", []):
                    nome = item.get("name", "")
                    chave = (periodo, nome)
                    if chave in vistos:
                        continue
                    vistos.add(chave)
                    linhas_time.append({
                        "jogo_id": jogo_id,
                        "periodo": periodo,
                        "grupo": grupo.get("groupName", ""),
                        "estatistica": nome,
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
                linhas_jog.append({
                    "jogo_id": jogo_id,
                    "lado": lado,
                    "time": mandante if lado == "mandante" else visitante,
                    "jogador": p.get("player", {}).get("name", ""),
                    "jogador_id": p.get("player", {}).get("id", ""),
                    "posicao": p.get("position", ""),
                    "titular": not p.get("substitute", False),
                    "segundos_jogados": st.get("secondsPlayed", 0),
                    "pontos": st.get("points", 0),
                    "arremessos_2_certos": st.get("twoPointsMade", 0),
                    "arremessos_2_tentados": st.get("twoPointAttempts", 0),
                    "arremessos_3_certos": st.get("threePointsMade", 0),
                    "arremessos_3_tentados": st.get("threePointAttempts", 0),
                    "lances_livres_certos": st.get("freeThrowsMade", 0),
                    "lances_livres_tentados": st.get("freeThrowAttempts", 0),
                    "arremessos_totais_certos": st.get("fieldGoalsMade", 0),
                    "arremessos_totais_tentados": st.get("fieldGoalAttempts", 0),
                    "rebotes": st.get("rebounds", 0),
                    "rebotes_defensivos": st.get("defensiveRebounds", 0),
                    "rebotes_ofensivos": st.get("offensiveRebounds", 0),
                    "erros": st.get("turnovers", 0),
                    "tocos": st.get("blocks", 0),
                    "faltas": st.get("personalFouls", 0),
                    "assistencias": st.get("assists", 0),
                    "roubos": st.get("steals", 0),
                    "plus_minus": st.get("plusMinus", 0),
                    "rating": st.get("rating", ""),
                })

    return partida, linhas_time, linhas_jog


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--campeonato", default="wnba", choices=sorted(COMPETICOES),
        help="qual competicao coletar (padrao: wnba)",
    )
    ap.add_argument("--temporada", type=int, help="ano, ex: 2026. padrao: temporada atual")
    ap.add_argument("--rodadas", type=int, nargs="*", help="filtra so estas rodadas")
    args = ap.parse_args()

    os.makedirs(DIR_DADOS, exist_ok=True)
    adquirir_lock()
    try:
        torneio_id, nome_campeonato = COMPETICOES[args.campeonato]

        if args.temporada:
            temporada_id, ano = temporada_por_ano(torneio_id, args.temporada)
        else:
            temporada_id, ano = temporada_atual(torneio_id)
        print(f"{nome_campeonato} {ano} (torneio {torneio_id}, temporada {temporada_id})")

        ja_tenho = ids_ja_coletados()
        print(f"{len(ja_tenho)} jogos ja coletados, pulando esses.")

        filtro_rodadas = set(args.rodadas) if args.rodadas else None
        novos = 0

        for evento in eventos_temporada(torneio_id, temporada_id):
            if str(evento["id"]) in ja_tenho:
                continue
            if evento.get("status", {}).get("type") != "finished":
                continue
            rodada = (evento.get("roundInfo") or {}).get("round", "")
            if filtro_rodadas is not None and rodada not in filtro_rodadas:
                continue

            try:
                partida, lt, lj = coletar_jogo(evento, rodada, nome_campeonato)
            except Exception as e:
                print(f"  ! falhou no jogo {evento['id']}: {e}", file=sys.stderr)
                continue
            gravar("partidas_bq.csv", [partida])
            gravar("time_jogo_bq.csv", lt)
            gravar("jogador_jogo_bq.csv", lj)
            ja_tenho.add(str(partida["jogo_id"]))
            novos += 1

        print(f"\nPronto. {novos} jogo(s) novo(s) gravado(s) em {DIR_DADOS}/")
    finally:
        liberar_lock()


if __name__ == "__main__":
    main()
