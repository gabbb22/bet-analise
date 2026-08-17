# -*- coding: utf-8 -*-
"""
Cliente pra Odds-API.io (mesma API do odds_api.py, agora sport=esports) --
ver CONTEXTO.md / conversa de 15/08/2026 sobre cobertura de esports.

Reaproveita auth/retry de odds_api._get() (mesma API key, mesmo limite de
100 req/h -- os dois modulos DIVIDEM a cota, nao sao limites separados).

Diferenca de design em relacao a odds_api.py (importante, nao e so
"copiar e trocar sport="):

- Ligas de futebol tem slug estavel (ex: "champions-league" nao muda de
  temporada pra temporada). Ligas de esports NAO -- o nome vem "<Jogo> -
  <Fase>" (ex: "League of Legends - LEC Summer", "League of Legends -
  Split 3") e a fase troca a cada poucos meses (Summer vira o proximo
  split, Split 3 vira Split 1 do ano seguinte...). Hardcodar slug aqui
  quebraria sozinho em ~1 temporada. Por isso eventos()/ligas() filtram
  por PREFIXO do nome do jogo (ex: "League of Legends"), em vez de um
  dict fixo tipo LIGAS_SUPORTADAS do futebol.

- /events?sport=esports SEM league= traz TODOS os jogos de esports numa
  chamada so (confirmado 15/08/2026: 405 jogos, todos os 8 jogos
  cobertos). Muito mais barato que 1 chamada por liga (chegava a 22 so
  pro LoL) -- e mais completo tambem: /leagues devolveu so 50 ligas e
  ficou faltando Dota 2 inteiro, enquanto /events sem filtro trouxe os 15
  jogos de Dota 2 normalmente. Por isso esse modulo NAO usa /leagues --
  eventos() e ligas() vem os dois do mesmo cache de /events.

- Cobertura de mercado na Bet365 e MUITO desigual por liga (testado
  15/08/2026): ligas de elite (LoL LEC/LCS/LPL, Valorant Pacific/Americas,
  CS2 Esports World Cup) tem 19-38 mercados por jogo; ligas amadoras/
  regionais menores (CS2 "Advanced Europe", LoL "Hitpoint Masters") e
  jogos de nicho (Mobile Legends, King of Glory) tiveram 0 mercado em
  TODOS os jogos testados. Mesmo padrao que Copa do Brasil no futebol --
  nao assumir que uma liga tem odd so porque ela aparece em /leagues.

- Nomenclatura de mercado NAO e uniforme entre jogos (diferente de
  futebol, onde os nomes de mercado sao os mesmos em qualquer liga): LoL
  usa "Map 1 - Winner" / "1st Map Moneyline"; Valorant nao tem esses,
  usa "1st Map Rounds Handicap" / "Race to Rounds" / "Correct Round
  Score" em vez disso -- so "ML", "Spread" e "Totals" (nivel de partida,
  nao de mapa) apareceram identicos nos 3 jogos testados (CS2/LoL/
  Valorant). Por isso so ml() foi escrito como helper especifico; o resto
  fica generico via mercado() ate ficar claro quais mercados por mapa
  a analise vai realmente usar (senao vira 15-30 funcoes quase-duplicadas
  adivinhando necessidade, uma por jogo).

Uso tipico:

    from esports_odds import ligas, eventos, ml
    from odds_api import odds_evento  # reaproveita direto, e generico

    lol_ligas = ligas("lol")
    jogos = eventos("lol")
    mercados = odds_evento(jogos[0]["id"])
    print(ml(mercados))
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _shared.odds_api import _get

# Prefixo do nome como a Odds-API devolve em /leagues (campo "name"),
# formato "<prefixo> - <fase>". Confirmado contra os dados reais de
# 15/08/2026 -- ajustar se a API mudar a nomenclatura.
JOGOS_SUPORTADOS = {
    "cs2": "Counter-Strike",
    "lol": "League of Legends",
    "valorant": "Valorant",
    "dota2": "Dota 2",
    # Cobertura de odds nula em todos os jogos testados 15/08/2026 --
    # incluidos pra permitir listar/inspecionar, mas nao esperar mercado:
    "mobile-legends": "Mobile Legends",
    "king-of-glory": "King of Glory",
    "rainbow-six": "Rainbow Six",
    "rocket-league": "Rocket League",
    "starcraft-2": "StarCraft 2",
}

# Subconjunto com cobertura de odds real confirmada (15-16/08/2026,
# testado ao vivo contra jogo pendente de cada um) -- usar isso, nao
# JOGOS_SUPORTADOS inteiro, como default em varredura em lote/captura de
# handicap. Sem esse filtro, o lote desperdica chamada de API nos 5 jogos
# de cobertura nula (achado rodando o dry-run de coletar_diario.ps1 via
# PowerShell: king-of-glory/mobile-legends/rainbow-six/rocket-league/
# starcraft-2 todos vieram "sem odd" ou sem data_esports/ coletado).
JOGOS_COM_ODDS = ["cs2", "lol", "valorant", "dota2"]

_CACHE_EVENTOS_TODOS = None


def eventos(jogo=None, apenas_pendentes=True, forcar=False):
    """Lista jogos de esports. Sem jogo, devolve TODOS (qualquer titulo);
    com jogo (chave de JOGOS_SUPORTADOS), filtra pelo prefixo do nome da
    liga. apenas_pendentes=True (padrao) descarta jogos 'settled' (ja
    encerrados, sem mercado). Uma chamada /events?sport=esports so, sem
    league=, cacheada em memoria pra QUALQUER jogo -- forcar=True rebusca."""
    global _CACHE_EVENTOS_TODOS
    if forcar or _CACHE_EVENTOS_TODOS is None:
        _CACHE_EVENTOS_TODOS = _get("/events", sport="esports")
    jogos = _CACHE_EVENTOS_TODOS
    if jogo is not None:
        prefixo = JOGOS_SUPORTADOS[jogo]
        jogos = [e for e in jogos if e["league"]["name"].startswith(prefixo)]
    if apenas_pendentes:
        jogos = [j for j in jogos if j.get("status") != "settled"]
    return jogos


def ligas(jogo=None, forcar=False):
    """Ligas ativas agora (dicts com name/eventsCount), derivadas de
    eventos() em vez de bater em /leagues -- ver aviso no topo do arquivo
    sobre /leagues ter ficado incompleto (faltou Dota 2 inteiro) e custar
    mais chamadas. Conta TODOS os jogos (inclusive settled), pra dar
    visao completa do tamanho da liga."""
    contagem = {}
    for e in eventos(jogo, apenas_pendentes=False, forcar=forcar):
        nome = e["league"]["name"]
        contagem[nome] = contagem.get(nome, 0) + 1
    return sorted(
        ({"name": nome, "eventsCount": n} for nome, n in contagem.items()),
        key=lambda l: -l["eventsCount"],
    )


def _primeira_linha(mercados, nome_mercado):
    linhas = mercados.get(nome_mercado, {}).get("odds", [])
    return linhas[0] if linhas else None


def mercado(mercados, nome):
    """Acesso generico a um mercado pelo nome exato (ex: 'Map 1 - Winner',
    '1st Map Rounds Handicap') -- ver aviso no topo sobre nomenclatura nao
    ser uniforme entre jogos. Retorna a lista de linhas ('odds') do
    mercado, ou [] se nao existir/nao tiver odd postada ainda. Use pra
    explorar; promova pra helper especifico (feito nem ml()) quando um
    mercado especifico virar parte fixa da analise."""
    return mercados.get(nome, {}).get("odds", [])


def ml(mercados):
    """(odd_mandante, odd_visitante) -- mercado 'ML' (moneyline, vencedor
    da partida), unico mercado confirmado com nome IDENTICO em CS2, LoL e
    Valorant (15/08/2026). Retorna None se ainda nao postado.

    float() explicito -- o JSON devolve odd como STRING (ex: "10.00"),
    achado 15/08/2026 montando varredura_esports.py: devig_2way() tentou
    dividir 1/"10.00" e quebrou com TypeError. Futebol nunca bateu nisso
    porque odds_api.py nao usa esse formato de mercado."""
    o = _primeira_linha(mercados, "ML")
    return (float(o["home"]), float(o["away"])) if o else None


def spread(mercados):
    """(linha, odd_mandante, odd_visitante) -- mercado 'Spread' (handicap
    de MAPA da serie, ex: linha -1.5 = mandante precisa vencer por 2+
    mapas). Confirmado com forma consistente (1 linha so, home/away) em
    CS2/LoL/Valorant (15/08/2026). Retorna None se nao postado."""
    o = _primeira_linha(mercados, "Spread")
    return (float(o["hdp"]), float(o["home"]), float(o["away"])) if o and o.get("hdp") is not None else None


def totais_mapas(mercados, teto=4.5):
    """(linha, odd_over, odd_under) -- mercado 'Totals', linha de TOTAL DE
    MAPAS jogados na serie (ex: mais/menos de 2.5 numa Bo3).

    CUIDADO: 'Totals' as vezes vem com MAIS DE UMA linha sob o mesmo nome
    -- achado 15/08/2026 num jogo real de LoL, uma tinha hdp=2.5 (bate com
    total de mapa de Bo3) e outra hdp=68.5 (claramente OUTRA coisa,
    provavel total de kills ou duracao usando o mesmo nome de mercado).
    So aceita a 1a linha com hdp <= teto (padrao 4.5, cobre Bo3 e Bo5;
    ajustar se algum torneio usar Bo7). Se nenhuma linha bater nesse teto,
    retorna None em vez de arriscar pegar a linha errada."""
    linhas = mercados.get("Totals", {}).get("odds", [])
    candidatas = [o for o in linhas if o.get("hdp") is not None and o["hdp"] <= teto]
    if not candidatas:
        return None
    o = candidatas[0]
    return (float(o["hdp"]), float(o["over"]), float(o["under"]))
