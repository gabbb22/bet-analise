"""
Coleta dados de jogos de futebol a partir da API interna do Sofascore.

Gera 4 arquivos CSV em data/:
  partidas.csv     -> um registro por jogo (placar, arbitro, data, mando, campeonato)
  time_jogo.csv    -> estatisticas de time por jogo E por periodo (ALL / 1ST / 2ND)
  jogador_jogo.csv -> estatisticas de jogador por jogo (chutes, faltas, rating, minutos)
  eventos.csv      -> incidentes (gols, cartoes, substituicoes) com o minuto

Coleta incremental: jogos que ja estao no CSV nao sao baixados de novo.

Rodadas sao descobertas via /rounds em vez de assumidas 1..38 -- funciona tanto
para liga de pontos corridos quanto para mata-mata (Copa do Brasil pula numeros
de rodada: 1, 2, 3, 5 "Round of 16", 27 "Quarterfinals"...).

Uso:
    python scraper.py                              # Brasileirao, temporada atual
    python scraper.py --temporada 2025
    python scraper.py --rodadas 20 21 22
    python scraper.py --campeonato copa-do-brasil --temporada 2025
"""

import argparse
import csv
import json
import os
import random
import sys
import time

from curl_cffi import requests as cffi_requests
from curl_cffi import CurlError

# torneio_id confirmado direto na API (/unique-tournament/{id}) antes de entrar aqui
COMPETICOES = {
    "brasileirao": (325, "Brasileirão"),
    "copa-do-brasil": (373, "Copa do Brasil"),
    "premier-league": (17, "Premier League"),
    "libertadores": (384, "Libertadores"),
    "sul-americana": (480, "Sul-Americana"),
    "liga-argentina": (155, "Liga Profesional Argentina"),
    "liga-mx-apertura": (11621, "Liga MX Apertura"),
    "liga-mx-clausura": (11620, "Liga MX Clausura"),
    "mls": (242, "MLS"),
    # ligas europeias (12/08/2026, temporada 26/27 comecando em breve) --
    # todas usam formato de temporada dividido "AA/AA", nao ano cheio (ex:
    # --temporada 25 pega a 25/26, nao --temporada 2025) -- ja testado e
    # confirmado que temporada_por_ano() ja lida com isso sem mudanca de
    # codigo, so passar o ano de 2 digitos.
    "champions-league": (7, "UEFA Champions League"),
    "europa-league": (679, "UEFA Europa League"),
    "la-liga": (8, "LaLiga"),
    "serie-a": (23, "Serie A"),
    "bundesliga": (35, "Bundesliga"),
    "ligue-1": (34, "Ligue 1"),
}

# Dois dominios servem a mesma API. Se um bloquear, o script cai no outro.
BASES = [
    "https://api.sofascore.com/api/v1",
    "https://www.sofascore.com/api/v1",
]
DIR_DADOS = "futebol/data"
LOCK_PATH = os.path.join(DIR_DADOS, ".coleta.lock")
STATUS_PATH = os.path.join(DIR_DADOS, ".coleta_status.json")
LOCK_MAX_IDADE_SEGUNDOS = 3 * 3600  # bem acima de qualquer --campeonato/--temporada normal


def adquirir_lock(timeout=600):
    """Impede duas execucoes do scraper (ex: coleta manual + coletar.bat via
    Agendador de Tarefas) escreverem em data/ ao mesmo tempo -- escrita
    concorrente sem lock corrompeu partidas.csv em 03/08/2026 (uma linha de
    um jogo ficou intercalada no meio da escrita de outro). gravar() nao
    reabre o arquivo inteiro, entao duas escritas simultaneas podem
    entrelacar bytes de chamadas write() diferentes.

    Trava orfa se autoexpira (13-14/08/2026, ver CONTEXTO.md "Esquema de
    seguranca"): antes, um processo que morria sem liberar o lock exigia
    apagar o arquivo na mao -- foi o que aconteceu na coleta das ligas
    europeias (~3h parada, so descoberta porque o Gabriel perguntou o
    status). Agora, se o lock existente tem mais de
    LOCK_MAX_IDADE_SEGUNDOS, trata como orfao (processo morto), remove
    sozinho e segue -- nenhum --campeonato/--temporada individual deveria
    legitimamente levar mais que isso. Pior caso do auto-clear: preemptar
    um run genuinamente (e anormalmente) lento, mas o design incremental
    do scraper nao perde dado nisso, so refaz trabalho.
    """
    os.makedirs(DIR_DADOS, exist_ok=True)
    inicio = time.time()
    while True:
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return
        except FileExistsError:
            try:
                idade = time.time() - os.path.getmtime(LOCK_PATH)
            except FileNotFoundError:
                continue  # liberou entre o EEXIST e agora -- tenta de novo
            if idade > LOCK_MAX_IDADE_SEGUNDOS:
                print(f"  ! lock com {idade / 3600:.1f}h (acima do limite de "
                      f"{LOCK_MAX_IDADE_SEGUNDOS / 3600:.0f}h) -- tratando como orfao "
                      "(processo morreu sem liberar), removendo e seguindo", file=sys.stderr)
                try:
                    os.remove(LOCK_PATH)
                except FileNotFoundError:
                    pass
                continue
            if time.time() - inicio > timeout:
                sys.exit(f"Nao consegui pegar o lock de coleta em {timeout}s -- outra coleta "
                          f"parece estar rodando ({LOCK_PATH}, {idade / 60:.0f}min de idade). "
                          "Espere terminar, ou rode 'python status.py' pra checar se travou.")
            print("  ! outra coleta em andamento, esperando o lock liberar...", file=sys.stderr)
            time.sleep(5)


def liberar_lock():
    try:
        os.remove(LOCK_PATH)
    except FileNotFoundError:
        pass


def avisar_disputa_sofascore():
    """Avisa (nao bloqueia) se uma coleta grande esta rodando agora --
    ver CONTEXTO.md 'Esquema de seguranca' (13-14/08/2026): rodar
    varredura_auto.py/varredura_lote.py em paralelo com uma coleta grande
    ja piorou bloqueio 403 nos dois de uma vez. So avisa; a decisao de
    prosseguir continua do Gabriel."""
    if not os.path.exists(LOCK_PATH):
        return
    idade = time.time() - os.path.getmtime(LOCK_PATH)
    if idade <= LOCK_MAX_IDADE_SEGUNDOS:
        print(f"  ! aviso: coleta grande rodando ha {idade / 60:.0f}min (data/.coleta.lock) -- "
              "isso pode competir pelo mesmo servidor do Sofascore e piorar bloqueio 403/429 "
              "nos dois. Nao bloqueia, so avisa.", file=sys.stderr)


def _escrever_status(campeonato, temporada, jogos_processados, concluido=False):
    """Heartbeat de progresso (13-14/08/2026, ver CONTEXTO.md "Esquema de
    seguranca") -- antes, saber se uma coleta longa estava travada ou so
    lenta exigia cruzar mtime de CSV com lista de processo do SO na mao.
    status.py le esse arquivo pra responder isso na hora."""
    status = {
        "campeonato": campeonato, "temporada": temporada, "jogos_processados": jogos_processados,
        "concluido": concluido, "atualizado_em": time.time(), "pid": os.getpid(),
    }
    tmp = STATUS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(status, f)
    os.replace(tmp, STATUS_PATH)  # atomico -- nunca deixa status.py ler arquivo pela metade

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
    """GET com pausa educada, retry e troca de dominio. None se nao existir.

    Pausa subida de 1,5-3,0s pra 3,5-6,5s em 16/08/2026: o bloqueio de
    ~50h (403 "challenge", ver CONTEXTO.md) liberou e voltou horas
    depois, batido de novo so com o volume normal de UMA temporada
    grande (Premier League 23/24, ~380 jogos = varias centenas de
    chamadas em sequencia). Pausa maior nao garante nao travar de novo
    (mecanismo exato do "challenge" nao e conhecido), mas reduz o
    volume de requisicao por minuto, que e a unica alavanca que temos."""
    global _base_atual

    for tentativa in range(tentativas):
        base = BASES[_base_atual]
        time.sleep(random.uniform(3.5, 6.5))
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


def temporada_atual(torneio_id):
    dados = buscar(f"/unique-tournament/{torneio_id}/seasons")
    if not dados or not dados.get("seasons"):
        raise SystemExit("Nao consegui listar as temporadas.")
    s = dados["seasons"][0]
    return s["id"], s["year"]


def temporada_por_ano(torneio_id, ano):
    """Casa pelo campo 'name' primeiro (ex: "Liga MX, Apertura 2025"), que traz
    o ano cheio mesmo quando 'year' vem em formato dividido ("25/26") -- esse
    formato faz `str(ano) in str(year)` falhar silenciosamente (nem 2025 nem
    2026 sao substring de "25/26"). Cai pra 'year' como fallback pras ligas
    que ja usam ano cheio ali (Brasileirao, Copa do Brasil).
    """
    dados = buscar(f"/unique-tournament/{torneio_id}/seasons")
    if not dados:
        raise SystemExit("Nao consegui listar as temporadas.")
    for s in dados.get("seasons", []):
        if str(ano) in str(s.get("name", "")) or str(ano) in str(s.get("year", "")):
            return s["id"], s["year"]
    raise SystemExit(f"Temporada {ano} nao encontrada.")


def eventos_temporada(torneio_id, temporada_id):
    """Itera os eventos de uma temporada via paginacao.

    /events/round/{n} so funciona pra liga de pontos corridos -- em mata-mato
    (Copa do Brasil) devolve 404 mesmo pra rodadas que existem, porque jogos
    remarcados quebram a suposicao de que 1 rodada = 1 leva de jogos na mesma
    semana. Paginacao (/events/last/{pagina}) cobre os dois formatos.
    """
    pagina = 0
    while True:
        dados = buscar(f"/unique-tournament/{torneio_id}/season/{temporada_id}/events/last/{pagina}")
        if not dados or not dados.get("events"):
            return
        yield from dados["events"]
        if not dados.get("hasNextPage"):
            return
        pagina += 1


def eventos_futuros(torneio_id, temporada_id, n_paginas=2):
    """Itera eventos AGENDADOS (ainda nao jogados) de uma temporada, via
    /events/next/{pagina} -- espelha eventos_temporada() (que so pega
    passados, /events/last). Usado pra achar desfalques antes do apito,
    nao pra coleta historica (ver desfalques() e buscar_evento_futuro()
    abaixo, 10/08/2026)."""
    for pagina in range(n_paginas):
        dados = buscar(f"/unique-tournament/{torneio_id}/season/{temporada_id}/events/next/{pagina}")
        if not dados or not dados.get("events"):
            return
        yield from dados["events"]
        if not dados.get("hasNextPage"):
            return


def buscar_evento_futuro(campeonato, mandante, visitante):
    """Acha o jogo AGENDADO cujo mandante/visitante batem com os nomes
    passados. Diferente do matching em odds_api.py (que precisa de fuzzy
    porque a Odds-API usa nome tipo 'Gremio FB Porto Alegrense RS'), aqui
    o nome ja vem no MESMO formato que partidas.csv usa (mesma fonte,
    Sofascore) -- match exato (case-insensitive) basta.
    Retorna o dict do evento ou None se nao achar."""
    avisar_disputa_sofascore()
    torneio_id, _ = COMPETICOES[campeonato]
    temporada_id, _ = temporada_atual(torneio_id)
    m, v = mandante.lower(), visitante.lower()
    for e in eventos_futuros(torneio_id, temporada_id):
        if e["homeTeam"]["name"].lower() == m and e["awayTeam"]["name"].lower() == v:
            return e
    return None


def desfalques(jogo_id):
    """{'confirmado': bool, 'mandante': [...], 'visitante': [...]} --
    jogadores ausentes (lesao, suspensao, etc) pro proximo jogo, via
    'missingPlayers' do endpoint /lineups -- mesmo endpoint que ja usamos
    pra coleta pos-jogo, mas esse campo nunca tinha sido lido antes de
    10/08/2026. Testado ao vivo contra jogo real 5 dias no futuro
    (Fluminense x Palmeiras): retornou jogador ausente com motivo
    estruturado ("Cruciate Ligament Injury") mesmo tao longe do apito.
    'confirmado' = True quando a escalacao ja fechou (Sofascore geralmente
    confirma ~1h antes do apito); False = ainda projecao baseada em
    lesao/suspensao conhecida, pode mudar ate la. jogador_id aqui e o
    MESMO usado em jogador_jogo.csv -- sem necessidade de match de nome."""
    avisar_disputa_sofascore()
    lineups = buscar(f"/event/{jogo_id}/lineups")
    if not lineups:
        return None
    r = {"confirmado": bool(lineups.get("confirmed")), "mandante": [], "visitante": []}
    for lado, chave in (("mandante", "home"), ("visitante", "away")):
        for m in (lineups.get(chave) or {}).get("missingPlayers", []):
            jog = m.get("player", {})
            r[lado].append({
                "jogador": jog.get("name", ""),
                "jogador_id": jog.get("id", ""),
                "posicao": jog.get("position", ""),
                "motivo": m.get("description", ""),
            })
    return r


def ids_ja_coletados():
    caminho = os.path.join(DIR_DADOS, "partidas.csv")
    if not os.path.exists(caminho):
        return set()
    with open(caminho, newline="", encoding="utf-8") as f:
        return {linha["jogo_id"] for linha in csv.DictReader(f)}


def gravar(nome, linhas):
    """Append em CSV, criando cabecalho na primeira vez.

    Usa o cabecalho ja existente no arquivo (nao a ordem de chaves do dict)
    para decidir a ordem das colunas -- csv.DictReader mapeia por posicao,
    entao ordem trocada corrompe silenciosamente as linhas antigas.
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
        "campeonato": campeonato,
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
    # Sofascore repete algumas estatisticas (ex: "Total shots") em mais de um
    # grupo com o mesmo valor -- so mantem a primeira ocorrencia por (periodo,
    # estatistica), senao duplica linha e infla a amostra em analises depois.
    linhas_time = []
    vistos = set()
    stats = buscar(f"/event/{jogo_id}/statistics")
    if stats:
        for bloco in stats.get("statistics", []):
            periodo = bloco.get("period", "ALL")  # ALL, 1ST, 2ND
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
    ap.add_argument(
        "--campeonato", default="brasileirao", choices=sorted(COMPETICOES),
        help="qual competicao coletar (padrao: brasileirao)",
    )
    ap.add_argument("--temporada", type=int, help="ano, ex: 2025. padrao: temporada atual")
    ap.add_argument("--rodadas", type=int, nargs="*", help="filtra so estas rodadas (numero cru da API)")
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
        _escrever_status(args.campeonato, ano, 0)

        for evento in eventos_temporada(torneio_id, temporada_id):
            if str(evento["id"]) in ja_tenho:
                continue
            if evento.get("status", {}).get("type") != "finished":
                continue
            rodada = (evento.get("roundInfo") or {}).get("round", "")
            if filtro_rodadas is not None and rodada not in filtro_rodadas:
                continue

            try:
                partida, lt, lj, le = coletar_jogo(evento, rodada, nome_campeonato)
            except Exception as e:
                print(f"  ! falhou no jogo {evento['id']}: {e}", file=sys.stderr)
                continue
            gravar("partidas.csv", [partida])
            gravar("time_jogo.csv", lt)
            gravar("jogador_jogo.csv", lj)
            gravar("eventos.csv", le)
            ja_tenho.add(str(partida["jogo_id"]))
            novos += 1
            _escrever_status(args.campeonato, ano, novos)

        print(f"\nPronto. {novos} jogo(s) novo(s) gravado(s) em {DIR_DADOS}/")
        _escrever_status(args.campeonato, ano, novos, concluido=True)
    finally:
        liberar_lock()


if __name__ == "__main__":
    main()
