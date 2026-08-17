# -*- coding: utf-8 -*-
"""
Cliente pra API interna do bo3.gg -- o equivalente esports da API interna
do Sofascore que scraper.py usa pro futebol. Ver CONTEXTO.md / conversa de
15/08/2026 sobre a busca por fonte de stats de esports.

Achado testando o wrapper nao-oficial CS2API (github.com/tommhe14/CS2API,
que documenta os endpoints reais): api.bo3.gg/api/v1 e uma API JSON REST
SEM autenticacao (so exige headers de navegador -- User-Agent, Origin,
Referer -- pra nao ser barrada, igual sofascore). Confirmado ao vivo em
15/08/2026:

- Cobre 7 jogos numa API SO (ver DISCIPLINAS abaixo) -- diferente da
  Odds-API (que so da odd) e do PandaScore (pago pra stats de verdade),
  isso e stats de partida/jogador GRATIS pro mesmo conjunto de jogos.
- So CS2 tem 73.150 partidas no historico (campo total.count de
  /matches?filter[matches.discipline_id][eq]=1&filter[matches.status][in]=finished).
- Detalhe de partida por SLUG (nao precisa saber o id numerico) devolve
  time, rank, pais, torneio, placar por mapa, ate estado ao vivo
  round-a-round (lado CT/T, economia, placar) quando a partida ta rolando.
- Stats de JOGADOR por slug (ex: "s1mple") devolve agregado de carreira:
  kills/deaths/assists, dano, rounds jogados/vencidos, partidas/mapas/
  eventos jogados-vencidos. Nao testado ainda: stats POR PARTIDA
  (equivalente a jogador_jogo.csv do futebol, granularidade fina) --
  time_stats()/jogador_stats() aqui so tem o agregado geral por enquanto,
  ver endpoint_stats_por_partida() se existir (nao confirmado).

Sem chave de API, sem cadastro, sem cota conhecida (diferente da
Odds-API, que tem limite de 100/h claro) -- USAR COM CAUTELA, sem
paralelismo agressivo nem loop apertado (mesma logica de bom-comportamento
que o scraper.py ja usa pro sofascore: headers de navegador, pausas entre
chamadas). Pode ser bloqueado a qualquer momento como aconteceu com o
Sofascore -- nao assumir que vai durar pra sempre.

Uso tipico:

    from esports_stats import partidas, partida, jogador_stats, time_stats

    jogos = partidas("cs2", status="finished")
    detalhe = partida(jogos["results"][0]["slug"])
    stats = jogador_stats("s1mple")
"""
import time
import urllib.error
import urllib.parse
import urllib.request
import json

BASE_URL = "https://api.bo3.gg/api/v1"

# id numerico de cada jogo na API (campo "id" de /disciplines, confirmado
# 15/08/2026 -- reconferir se algum jogo novo for adicionado la).
DISCIPLINAS = {
    "cs2": 1,
    "valorant": 2,
    "lol": 3,
    "dota2": 4,
    "deadlock": 5,
    "r6siege": 7,
    "mlbb": 8,
}

_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"),
    "Origin": "https://bo3.gg",
    "Referer": "https://bo3.gg/",
    "Accept": "application/json",
}


def _get(path, **params):
    """GET generico -- sem retry automatico de rate-limit (diferente do
    _get de odds_api.py) porque essa API nao documenta limite nenhum;
    um 429 aqui provavelmente merece parar e olhar, nao tentar de novo
    cego. Repassa 3x so em erro de rede transitorio."""
    qs = urllib.parse.urlencode(params, doseq=True)
    url = f"{BASE_URL}{path}"
    if qs:
        url += f"?{qs}"
    req = urllib.request.Request(url, headers=_HEADERS)
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            corpo = e.read().decode()
            raise RuntimeError(f"bo3.gg erro {e.code}: {corpo}") from e
        except urllib.error.URLError:
            if tentativa < 2:
                time.sleep(3)
                continue
            raise


def partidas(jogo, status=None, offset=0, limit=20, **filtros):
    """Lista partidas de um jogo (chave de DISCIPLINAS). status: 'finished',
    'current' (ao vivo), 'upcoming', ou None (todos). Devolve o dict cru
    da API ({'total': {...}, 'results': [...]}) -- pagina com offset/limit
    (max confirmado nao testado, comecar conservador). filtros extras (ex:
    team_ids=[...], player_ids=[...]) sao passados direto como
    filter[matches.<chave>][in]."""
    params = {
        "scope": "widget-matches",
        "page[offset]": offset,
        "page[limit]": limit,
        "sort": "-start_date",
        "filter[matches.discipline_id][eq]": DISCIPLINAS[jogo],
        "with": "teams,tournament",
    }
    if status:
        params["filter[matches.status][in]"] = status
    for chave, valor in filtros.items():
        params[f"filter[matches.{chave}][in]"] = valor
    return _get("/matches", **params)


def partida(slug):
    """Detalhe de uma partida por slug (ex: 'privateer-gaming-vs-phantom-
    academy-15-08-2026') -- times, placar por mapa (campo 'games', so
    aparece com with=games -- sem isso a resposta nao traz mapa nenhum,
    achado 15/08/2026), torneio, round do mata-mato/fase.

    NOTA sobre profundidade dos dados (15/08/2026, testado ao vivo):
    'games' aqui e so o RESUMO de cada mapa (nome, placar, rounds_count).
    O detalhe round-a-round por TIME (kills/dano/economia/clutches por
    round) mora em outro endpoint, GET /games/{id} (nao neste), custa 1
    chamada por MAPA -- ver scraper_esports.py --rounds. NENHUM dos dois
    endpoints devolve boxscore por JOGADOR dentro de uma partida
    especifica (so agregado de carreira via jogador_stats()) -- a API
    simplesmente nao expoe isso publicamente, confirmado testando /matches,
    /games e variacoes de with= (lineups/players/rosters/participants
    todos devolvem 422, parametro invalido).

    IMPORTANTE -- 'games' na pratica so vem preenchido pra CS2 (testado
    15/08/2026: LoL top-tier como LPL/LCK, Dota2 com jogo do TI2026, e
    Valorant todos devolveram games=[] vazio, mesmo em partida ja
    finalizada com placar normal em team1_score/team2_score). O resto do
    payload (times, placar geral, torneio, data) funciona igual pra
    qualquer jogo -- so o detalhe por mapa/round e forte especificamente
    pra CS2 nessa API (faz sentido, bo3.gg nasceu CS-focused). Nao
    assumir profundidade de mapa pra outro jogo sem checar de novo."""
    return _get(f"/matches/{slug}", **{
        "scope": "show-match",
        "with": "games,streams,teams,tournament_deep,stage,ai_predictions",
    })


def jogador_stats(slug):
    """Agregado de carreira de um jogador por slug (ex: 's1mple') --
    kills/deaths/assists, dano, rounds e partidas/mapas/eventos jogados
    e vencidos. NAO e por partida (ver aviso no topo do arquivo)."""
    return _get(f"/players/{slug}/general_stats")


def time_stats(slug):
    """Agregado geral de um time por slug."""
    return _get(f"/teams/{slug}/general_stats")


def buscar_time(nome, jogo="cs2", limit=10):
    """Busca time por nome aproximado (jogo obrigatorio -- o mesmo nome de
    time pode existir em disciplinas diferentes). Devolve lista de
    candidatos com id/slug/nome pra desambiguar antes de chamar
    time_stats(). Parametro real da API e 'search_text', nao 'filter[name]'
    (achado 15/08/2026 direto no source do wrapper CS2API -- a 1a tentativa
    com filter[name] nao dava erro, so ignorava o filtro silenciosamente e
    devolvia qualquer time top-rank, o que quase passou como 'funcionando'
    sem funcionar de verdade). NOTA: o campo total.count da resposta desse
    endpoint especifico vem sempre 0 mesmo quando results[] tem match de
    verdade (achado 15/08/2026, buscando "Liquid") -- usar len(results),
    nao total.count, pra saber se achou algo."""
    return _get("/filters/teams", **{
        "page[offset]": 0,
        "page[limit]": limit,
        "filter[teams.discipline_id][eq]": DISCIPLINAS[jogo],
        "search_text": nome,
    })


def buscar_jogador(nome, jogo="cs2", limit=10):
    """Busca jogador por nickname aproximado (jogo obrigatorio, mesmo
    motivo de buscar_time()). Devolve lista de candidatos com id/slug/
    nickname pra desambiguar antes de chamar jogador_stats()."""
    return _get("/filters/players", **{
        "page[offset]": 0,
        "page[limit]": limit,
        "filter[discipline_id][eq]": DISCIPLINAS[jogo],
        "with": "country",
        "search_text": nome,
    })
