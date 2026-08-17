# -*- coding: utf-8 -*-
"""
Cliente pra Odds-API.io (odds automatizadas da bet365), substituindo a
transcricao manual de print de tela pros mercados que a API cobre.

Contexto (06-08/08/2026, ver CONTEXTO.md "Integracao de odds automatizada"):
testado contra jogo real (Gremio x Sao Paulo, Brasileirao) e confirmado:

- Cobre Brasileirao Serie A, Liga Profesional Argentina (Clausura) e Liga MX
  Apertura -- NAO cobre Copa do Brasil masculina (so existe a versao
  feminina na base deles). Copa do Brasil continua 100% manual.
- Escanteio por time (Team Corners Home/Away) e escanteio 1T combinado
  (Corners Totals HT) -- mercado direto, confiavel.
- Cartao: so "Number of Cards In Match" (combinado dos dois times, nao por
  time separado). Pra cartao POR TIME, unica opcao e somar a probabilidade
  implicita de "Player to be Booked" por jogador, cruzando o nome com o
  time via historico em jogador_jogo.csv -- e uma APROXIMACAO (soma de
  probabilidade individual != distribuicao real de cartoes do time, e a
  cobertura de jogador->time fica incompleta quando o jogador nao esta no
  nosso historico ou o nome bate diferente entre as duas fontes). Tratar
  com menos confianca que os mercados diretos -- ver cartoes_time_via_jogadores().
- Chutes: so por jogador (Player Shots) -- NAO existe chutes total por time
  nessa API. Continua precisando de print manual pra esse mercado
  especifico (que por sinal e o mais instavel no backtest -- ver
  CONTEXTO.md "Diagnostico dia 3").
- Defesas de goleiro: mercado direto, com escada completa de linhas
  (0.5, 1.5, 2.5...) por goleiro.
- Formato: cada mercado direto (corners, cartao combinado) tem UMA linha so
  (estilo handicap asiatico, 2 vias -- over/under, sem "exato"), nao a
  escada completa (0,1,2,3...) que a gente sempre viu no site bet365. Isso
  muda o limiar certo pra usar em varredura.py: como nao ha escolha entre
  varias linhas aqui, usar LIMIAR_LINHA_UNICA (1.6), nao LIMIAR_VARREDURA
  (2.0) -- nao existe o problema de multiplas comparacoes numa linha so.

Uso tipico:

    from odds_api import eventos, odds_evento, escanteios_time, cartoes_combinado

    jogos = eventos("brasileirao")
    mercados = odds_evento(jogos[0]["id"])
    print(escanteios_time(mercados))
"""
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

BASE_URL = "https://api.odds-api.io/v3"

LIGAS_SUPORTADAS = {
    "brasileirao": "brazil-brasileiro-serie-a",
    "liga-argentina": "argentina-primera-lpf-clausura",
    "liga-mx-apertura": "mexico-liga-mx-apertura",
    # copa-do-brasil: NAO existe (so a versao feminina) -- nao incluir aqui
    # Libertadores: achado em 11/08/2026 via GET /leagues?sport=football --
    # so cobre a fase eliminatoria (mata-mato), nao a fase de grupos (nao
    # tem entrada separada pra grupos na lista de ligas devolvida pela API,
    # supor que nao esta coberta ate confirmar o contrario mais perto do
    # inicio da proxima fase de grupos). Testado contra os 8 jogos reais do
    # mata-mato de 11-14/08/2026 -- todos batem 1:1 com o que o Sofascore
    # lista como agendado.
    "libertadores": "international-clubs-conmebol-libertadores-knockout-stage",
}

_DIR = os.path.dirname(__file__)
# odds_api.py mora em _shared/ (usado por futebol e esports) -- .env fica na
# raiz do repo e jogador_jogo.csv e dado de futebol, os dois um nivel acima.
_ROOT = os.path.dirname(_DIR)


def _carregar_key():
    """Le ODDS_API_KEY do ambiente primeiro (GitHub Actions injeta via
    secret), cai pro .env local se nao achar (uso manual/local)."""
    if os.environ.get("ODDS_API_KEY"):
        return os.environ["ODDS_API_KEY"]
    with open(os.path.join(_ROOT, ".env")) as f:
        m = re.search(r"ODDS_API_KEY=(\S+)", f.read())
    if not m:
        raise RuntimeError("ODDS_API_KEY nao encontrada no ambiente nem em .env")
    return m.group(1)


_API_KEY = None


def _get(path, **params):
    global _API_KEY
    if _API_KEY is None:
        _API_KEY = _carregar_key()
    params["apiKey"] = _API_KEY
    # urlencode (nao join manual) -- slug de liga de esports pode ter
    # caractere especial (ex: "counter-strike-challengers-#2"), e "#" sem
    # escapar corta a URL ali mesmo, derrubando apiKey (que vem depois no
    # dict) -- causava 401 "invalid apiKey" enganoso (achado 15/08/2026
    # testando esports_odds.py). Futebol nunca bateu nisso pq slug de liga
    # de futebol nao tem caractere especial, mas o bug sempre existiu aqui.
    qs = urllib.parse.urlencode(params)
    url = f"{BASE_URL}{path}?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            corpo = e.read().decode()
            if e.code == 429 and tentativa < 2:
                time.sleep(5)
                continue
            raise RuntimeError(f"Odds-API erro {e.code}: {corpo}") from e


_CACHE_EVENTOS = {}


def eventos(liga, bookmaker="Bet365", forcar=False):
    """Lista jogos futuros de uma liga (chave curta de LIGAS_SUPORTADAS)
    que tem odds na bet365. Cacheado em memoria por (liga, bookmaker) --
    cada requisicao conta pro limite de 100/hora do plano gratis, e um lote
    de N jogos da MESMA liga so precisa buscar essa lista uma vez, nao N
    vezes (bug real que estourou o rate limit no primeiro lote de 06/08).
    Passe forcar=True se quiser ignorar o cache (ex: jogo novo apareceu)."""
    chave = (liga, bookmaker)
    if forcar or chave not in _CACHE_EVENTOS:
        slug = LIGAS_SUPORTADAS.get(liga, liga)
        _CACHE_EVENTOS[chave] = _get("/events", sport="football", league=slug, bookmaker=bookmaker)
    return _CACHE_EVENTOS[chave]


# Palavras genericas de nome de clube que nao distinguem time nenhum --
# sem filtrar isso, o fallback por token de _bate() casava times errados
# que so compartilhavam uma dessas palavras (achado real em 10/08/2026:
# "Club Atletico Union de Santa Fe" batia com "CA Talleres de Cordoba" so
# por causa do "de", e "Club Atletico Platense" batia com "Racing Club
# Avellaneda" so por causa do "club" -- ambos geravam 2 candidatos e
# buscar_evento desistia por ambiguidade mesmo com o time certo na lista).
_STOPWORDS_CLUBE = {
    "ca", "cr", "cf", "ec", "sc", "fc", "ac", "afc", "se", "afbc",
    "club", "clube", "atletico", "deportivo", "real", "de", "da", "do", "del",
}

# Nomes que a gente usa e nao tem nenhuma palavra em comum com o nome que a
# Odds-API usa pro mesmo time -- token/substring nao resolve, precisa de
# apelido manual. Adicionar aqui conforme for aparecendo (ver aviso de
# "nao encontrado" no fechamento.py).
NOME_ALIAS = {
    "Athletico": "Paranaense",  # Athletico-PR -- API usa "CA Paranaense PR"
}


def _bate(nome_aprox, nome_api):
    a, b = _normalizar(nome_aprox), _normalizar(nome_api)
    if a in b or b in a:
        return True
    tokens_a = set(a.split()) - _STOPWORDS_CLUBE
    tokens_b = set(b.split()) - _STOPWORDS_CLUBE
    if not tokens_a or not tokens_b:
        return False
    # exige que TODAS as palavras distintivas do lado mais curto apareçam
    # no outro lado, nao so uma -- uma palavra sozinha (ex: "central") pode
    # ser comum a varios clubes diferentes (Central Cordoba, Rosario
    # Central, Barracas Central sao 3 times distintos)
    menor, maior = sorted([tokens_a, tokens_b], key=len)
    return menor.issubset(maior)


def buscar_evento(liga, mandante_aprox, visitante_aprox, bookmaker="Bet365"):
    """Acha o jogo cujo mandante/visitante batem (por substring/token, ja
    que o nome da Odds-API vem estilo 'Gremio FB Porto Alegrense RS' e o
    nosso banco usa 'Gremio') com os nomes aproximados passados. Retorna o
    dict do evento ou None se nao achar (ou achar mais de um -- ambiguo).
    Usa a lista de eventos() cacheada -- nao gasta requisicao nova por jogo
    dentro do mesmo lote/liga."""
    jogos = eventos(liga, bookmaker=bookmaker)
    mandante_aprox = NOME_ALIAS.get(mandante_aprox, mandante_aprox)
    visitante_aprox = NOME_ALIAS.get(visitante_aprox, visitante_aprox)
    candidatos = [j for j in jogos if _bate(mandante_aprox, j["home"]) and _bate(visitante_aprox, j["away"])]
    if len(candidatos) == 1:
        return candidatos[0]
    return None


def odds_evento(event_id, bookmaker="Bet365"):
    """Odds cruas de um evento -- dict {nome_mercado: {...}}."""
    data = _get("/odds", eventId=event_id, bookmakers=bookmaker)
    return {m["name"]: m for m in data.get("bookmakers", {}).get(bookmaker, [])}


def _primeira_linha(mercados, nome_mercado):
    linhas = mercados.get(nome_mercado, {}).get("odds", [])
    return linhas[0] if linhas else None


def gols_totais(mercados):
    """[(linha, odd_mais, odd_menos), ...] -- escada COMPLETA de linhas do
    mercado direto 'Totals' (gols totais do JOGO INTEIRO, os dois times
    somados). Diferente de escanteio/cartao/goleiro (que so tem 1 linha
    por jogo nessa API), gols vem com escada real (0.5, 1.5, 2.5... e ate
    linhas fracionadas tipo 1.25, 1.75) -- por isso retorna a lista
    inteira, nao so a primeira via _primeira_linha(). CUIDADO: isso e o
    total dos DOIS times -- nunca comparar contra a previsao de UM time
    so (bug real cometido e corrigido em 11/08/2026, ver gols_time())."""
    linhas = mercados.get("Totals", {}).get("odds", [])
    return [(o.get("hdp"), o.get("over"), o.get("under")) for o in linhas]


def gols_time(mercados):
    """{'mandante': [(linha, odd_mais, odd_menos), ...], 'visitante': [...]} --
    escada de gols POR TIME (mercados 'Team Total Goals Home'/'Away'),
    pra comparar contra previsao de um time so -- diferente de
    gols_totais() (jogo inteiro, os dois times). Nem sempre disponivel
    (retornou vazio em pelo menos 1 jogo real testado -- parece nao ser
    postado tao cedo quanto o 'Totals' combinado)."""
    r = {}
    home = mercados.get("Team Total Goals Home", {}).get("odds", [])
    away = mercados.get("Team Total Goals Away", {}).get("odds", [])
    if home:
        r["mandante"] = [(o.get("hdp"), o.get("over"), o.get("under")) for o in home]
    if away:
        r["visitante"] = [(o.get("hdp"), o.get("over"), o.get("under")) for o in away]
    return r


def ambos_marcam(mercados):
    """(odd_sim, odd_nao) -- mercado direto 'Both Teams To Score'."""
    o = _primeira_linha(mercados, "Both Teams To Score")
    return (o.get("yes"), o.get("no")) if o else None


def escanteios_time(mercados):
    """{'mandante': (linha, odd_mais, odd_menos), 'visitante': (...)} --
    mercado direto Team Corners Home/Away, so existe pro jogo inteiro
    (nao tem separado por 1T)."""
    r = {}
    home = _primeira_linha(mercados, "Team Corners Home")
    away = _primeira_linha(mercados, "Team Corners Away")
    if home:
        r["mandante"] = (home.get("hdp"), home.get("over"), home.get("under"))
    if away:
        r["visitante"] = (away.get("hdp"), away.get("over"), away.get("under"))
    return r


def escanteios_1t_combinado(mercados):
    """(linha, odd_mais, odd_menos) -- escanteios 1T dos dois times
    somados, mercado direto Corners Totals HT. Nao separa por time."""
    o = _primeira_linha(mercados, "Corners Totals HT")
    return (o.get("hdp"), o.get("over"), o.get("under")) if o else None


def cartoes_combinado(mercados):
    """(linha, odd_mais, odd_menos) -- cartoes dos dois times somados,
    mercado direto Number of Cards In Match. Nao separa por time."""
    o = _primeira_linha(mercados, "Number of Cards In Match")
    return (o.get("hdp"), o.get("over"), o.get("under")) if o else None


def defesas_goleiro(mercados):
    """{'nome_goleiro': [(linha, odd_mais, odd_menos), ...]} -- escada
    completa por goleiro, mercado direto Goalkeeper Saves. Captura os dois
    lados (antes so pegava 'mais') pra dar pra devigar -- ver
    varredura_auto.py, secao de defesas de goleiro (10/08/2026)."""
    r = {}
    for o in mercados.get("Goalkeeper Saves", {}).get("odds", []):
        nome = o.get("label")
        r.setdefault(nome, []).append((o.get("hdp"), o.get("over"), o.get("under")))
    return r


_CACHE_JOGADOR_TIME = None


def _normalizar(txt):
    if not txt:
        return ""
    sem_acento = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]", "", sem_acento.lower()).strip()


def _jogador_time_lookup():
    """nome_jogador_normalizado -> {time: jogos} -- TODOS os times onde
    esse nome apareceu no historico, nao so o mais frequente.

    Corrigido em 12/08/2026 (varredura de bugs): a versao anterior
    escolhia sempre o time com mais jogos pra aquele nome, o mesmo bug de
    identidade ja achado e corrigido em analise.py ("bug do Vitinho",
    10/08/2026) -- 602 nomes normalizados (5,3% da base) correspondem a
    mais de um jogador_id distinto ("Vitinho" bate em 17 pessoas
    diferentes, "Juninho" em 13, "Pedro Henrique" em 12). Sem o
    jogador_id da Odds-API pra desambiguar direto (o mercado so devolve o
    nome em texto), a escolha por "time mais frequente" arriscava atribuir
    silenciosamente o jogador errado sempre que o time errado coincidisse
    com um dos dois times do jogo sendo avaliado. Uso correto agora e via
    _time_do_jogador(), que restringe aos dois times do jogo em questao em
    vez de adivinhar globalmente."""
    global _CACHE_JOGADOR_TIME
    if _CACHE_JOGADOR_TIME is not None:
        return _CACHE_JOGADOR_TIME
    jj = pd.read_csv(os.path.join(_ROOT, "futebol", "data", "jogador_jogo.csv"), low_memory=False)
    jj["jogador_norm"] = jj["jogador"].map(_normalizar)
    contagem = jj.groupby(["jogador_norm", "time"]).size().reset_index(name="n")
    _CACHE_JOGADOR_TIME = {
        nome: dict(zip(grupo["time"], grupo["n"]))
        for nome, grupo in contagem.groupby("jogador_norm")
    }
    return _CACHE_JOGADOR_TIME


def _time_do_jogador(nome_norm, times_candidatos):
    """Resolve nome_norm (ja normalizado) pro time, restrito aos times
    candidatos do jogo sendo avaliado -- evita adivinhar entre jogadores
    diferentes que compartilham nome/apelido (ver _jogador_time_lookup()).
    Retorna o time se exatamente UM dos candidatos aparece no historico
    desse nome; None se nenhum aparece ou se mais de um aparece (ambiguo
    mesmo restrito aos dois times do jogo -- ex: dois jogadores diferentes
    chamados 'Vitinho', um em cada um dos dois times)."""
    hist = set(_jogador_time_lookup().get(nome_norm, {}))
    bateram = [t for t in times_candidatos if t in hist]
    return bateram[0] if len(bateram) == 1 else None


def cartoes_time_via_jogadores(mercados, time_mandante, time_visitante):
    """APROXIMACAO, nao mercado direto -- ver aviso no topo do arquivo.
    Soma a probabilidade implicita de 'Player to be Booked' (odd 'over'
    unica, linha 0.5) por jogador, cruzando o nome com o time via
    jogador_jogo.csv. Retorna dict:
      {'mandante': (soma_prob, n_jogadores_mapeados),
       'visitante': (soma_prob, n_jogadores_mapeados)}
    soma_prob e o numero esperado de cartoes do time (aproximado, assume
    eventos independentes) -- NAO e uma probabilidade "mais de X" pronta,
    precisa converter (ex: via Poisson) pra comparar com uma linha.
    n baixo (poucos jogadores mapeados) = pouca confianca no numero.
    """
    linhas = mercados.get("Player to be Booked", {}).get("odds", [])
    soma = {"mandante": 0.0, "visitante": 0.0}
    n = {"mandante": 0, "visitante": 0}
    for o in linhas:
        nome = _normalizar((o.get("label") or "").replace("(Booked)", ""))
        time_jog = _time_do_jogador(nome, [time_mandante, time_visitante])
        if time_jog is None:
            continue
        lado = "mandante" if time_jog == time_mandante else "visitante"
        try:
            p = 1 / float(o["over"])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
        soma[lado] += p
        n[lado] += 1
    return {"mandante": (soma["mandante"], n["mandante"]), "visitante": (soma["visitante"], n["visitante"])}


def cartoes_time_estimado(mercados, time_mandante, time_visitante):
    """Estimativa de cartoes por time, corrigida -- ver por que abaixo.

    Testado contra jogo real (Gremio x Sao Paulo, 07/08/2026): a soma bruta
    de cartoes_time_via_jogadores() deu 9,88 cartoes esperados combinados,
    contra 5,5 do mercado direto "Number of Cards In Match" -- quase o
    DOBRO. A soma de probabilidade individual de cada jogador nao respeita
    o total real da partida (o mercado combinado direto e mais confiavel
    pra NIVEL, o mercado direto so nao separa por time). Correcao: usa o
    mercado combinado direto pro nivel total, e a PROPORCAO entre as somas
    dos dois times (que deve ter menos vies que o nivel absoluto, ja que o
    erro sistematico tende a afetar os dois times de forma parecida) pra
    dividir esse total entre mandante e visitante.

    Retorna (linha_estimada_mandante, linha_estimada_visitante,
    n_jogadores_mapeados_mandante, n_jogadores_mapeados_visitante) ou None
    se faltar mercado direto ou nenhum jogador mapeado.
    """
    direto = cartoes_combinado(mercados)
    if direto is None:
        return None
    linha_combinada = direto[0]
    props = cartoes_time_via_jogadores(mercados, time_mandante, time_visitante)
    (soma_m, n_m), (soma_v, n_v) = props["mandante"], props["visitante"]
    if soma_m + soma_v == 0:
        return None
    share_m = soma_m / (soma_m + soma_v)
    return (round(linha_combinada * share_m, 2), round(linha_combinada * (1 - share_m), 2), n_m, n_v)
