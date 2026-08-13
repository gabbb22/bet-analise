# -*- coding: utf-8 -*-
"""
Cliente pra Footverse (footverse.sahilgdwn.workers.dev), fonte de dado
avancado de jogador/time pras ligas europeias -- xG, xA, carries
progressivos, acoes defensivas classificadas, e o que mais falta no
projeto ate agora: estatistica de GOLEIRO POR GOLEIRO (defesas, %defesa,
gols evitados vs xG enfrentado) -- ver CONTEXTO.md, secao "Footverse"
(12/08/2026).

Achado pelo Gabriel (projeto indie de terceiro, sem chave de API, sem
termo de uso visivel -- ele autorizou integrar mesmo assim). Cobre 14
competicoes, so as europeias + MLS (NAO cobre Brasileirao/Liga Argentina/
Liga MX/Libertadores -- essas continuam so com o que o Sofascore da).
Dado e agregado por TEMPORADA (snapshot diario), nao serie jogo-a-jogo --
diferente de tudo que o projeto usa ate aqui, que e sempre serie por jogo.

Formato: cada arquivo de jogadores/times de uma liga vem em COLUNAS (dict
de {coluna: [valores]}, todas do mesmo tamanho, alinhadas por indice), nao
em linhas -- por isso jogadores()/times() convertem pra DataFrame explicitamente
(pd.DataFrame aceita esse formato direto).

Uso tipico:
    from footverse import jogadores, jogador, times

    df = jogadores("premier-league")
    row = jogador("Haaland", "premier-league")  # dict ou None se ambiguo/nao achado

    python footverse.py jogador "Haaland" --liga premier-league
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

import pandas as pd

BASE_URL = "https://footverse.sahilgdwn.workers.dev"
_DIR = os.path.dirname(__file__)
_CACHE_DIR = os.path.join(_DIR, "data_footverse")

# nosso nome de liga -> slug do Footverse. So as ligas que existem nos
# dois sistemas -- Footverse nao cobre Brasileirao/Liga Argentina/Liga
# MX/Libertadores (so europeias + MLS).
LIGA_FOOTVERSE = {
    "premier-league": "premier-league",
    "champions-league": "uefa-champions-league",
    "europa-league": "uefa-europa-league",
    "la-liga": "la-liga",
    "serie-a": "serie-a",
    "bundesliga": "bundesliga",
    "ligue-1": "ligue-1",
    "mls": "major-league-soccer",
}

_CACHE_TTL_SEGUNDOS = 12 * 3600  # snapshot e diario -- 12h de cache e de sobra


def _get(path):
    url = f"{BASE_URL}/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and tentativa < 2:
                time.sleep(5)
                continue
            raise RuntimeError(f"Footverse erro {e.code} em {path}") from e
        except urllib.error.URLError as e:
            if tentativa < 2:
                time.sleep(3)
                continue
            raise RuntimeError(f"Footverse inacessivel: {e}") from e


def _cache_path(nome_arquivo):
    os.makedirs(_CACHE_DIR, exist_ok=True)
    return os.path.join(_CACHE_DIR, nome_arquivo)


def _get_cacheado(path, nome_cache):
    """Cache local simples por TTL -- fonte e indie/sem SLA, nao faz
    sentido bater nela toda hora pra um snapshot que so atualiza 1x por
    dia, e da resiliencia se o site cair temporariamente (usa o cache
    velho em vez de quebrar)."""
    cp = _cache_path(nome_cache)
    if os.path.exists(cp) and (time.time() - os.path.getmtime(cp)) < _CACHE_TTL_SEGUNDOS:
        with open(cp, encoding="utf-8") as f:
            return json.load(f)
    try:
        dados = _get(path)
    except RuntimeError:
        if os.path.exists(cp):
            print(f"AVISO: Footverse inacessivel, usando cache velho de {nome_cache}", file=sys.stderr)
            with open(cp, encoding="utf-8") as f:
                return json.load(f)
        raise
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(dados, f)
    return dados


def manifest():
    """Resolve a cadeia latest.json -> manifest.json (snapshot mais
    recente). Cacheado."""
    ponteiro = _get_cacheado("data/v1/latest.json", "latest.json")
    caminho_manifest = f"data/{ponteiro['manifest_path']}"
    chave_cache = hashlib.sha1(caminho_manifest.encode()).hexdigest()[:12] + "_manifest.json"
    return _get_cacheado(caminho_manifest, chave_cache), ponteiro


def _liga_slug(liga):
    slug = LIGA_FOOTVERSE.get(liga, liga)
    return slug


def _shard(entidade, liga):
    """entidade: 'players' ou 'teams'. Retorna o DataFrame (colunas ->
    linhas) da liga, cacheado."""
    slug = _liga_slug(liga)
    m, ponteiro = manifest()
    shards = m.get("shards", {}).get(entidade, {})
    info = shards.get(slug)
    if info is None:
        disponiveis = sorted(shards)
        sys.exit(f"Footverse nao tem '{slug}' em '{entidade}' -- disponiveis: {disponiveis}")
    caminho = f"data/v1/snapshots/{m['season']}/{ponteiro['snapshot']}/{info['path']}"
    nome_cache = f"{entidade}_{slug}_{ponteiro['snapshot']}.json"
    dados = _get_cacheado(caminho, nome_cache)
    return pd.DataFrame(dados["columns"])


def jogadores(liga):
    """DataFrame de todos os jogadores da liga na temporada atual (dado
    agregado por temporada, nao serie por jogo -- ver docstring do
    modulo). liga: nossa chave (ex: 'premier-league') ou slug direto do
    Footverse."""
    return _shard("players", liga)


def times(liga):
    """DataFrame de todos os times da liga na temporada atual."""
    return _shard("teams", liga)


def jogador(nome, liga, time=None):
    """Resolve nome (substring, sem diferenciar maiusculas) pra UMA linha
    de jogador() -- retorna dict ou None se nao achou ou se ficou
    ambiguo (mais de um jogador bate, mesmo criterio de seguranca ja
    usado pro resto do projeto: nunca adivinhar entre pessoas
    diferentes). Passe `time` pra desambiguar quando precisar."""
    df = jogadores(liga)
    cand = df[df["name"].str.contains(nome, case=False, na=False)]
    if time:
        cand = cand[cand["team_name"].str.contains(time, case=False, na=False)]
    if cand.empty:
        return None
    if len(cand) > 1:
        print(f"Varios jogadores batem com '{nome}' em '{liga}': "
              f"{list(zip(cand['name'], cand['team_name']))} -- passe time= pra desambiguar.",
              file=sys.stderr)
        return None
    return cand.iloc[0].to_dict()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="comando", required=True)

    p_jog = sub.add_parser("jogador")
    p_jog.add_argument("nome")
    p_jog.add_argument("--liga", required=True, choices=sorted(LIGA_FOOTVERSE))
    p_jog.add_argument("--time", default=None)

    p_ligas = sub.add_parser("ligas")

    a = ap.parse_args()

    if a.comando == "ligas":
        m, _ = manifest()
        for l in m["leagues"]:
            print(f"  {l['slug']:<24} {l['name']} (forca={l['strength']}, rank={l['strength_rank']})")
    elif a.comando == "jogador":
        r = jogador(a.nome, a.liga, a.time)
        if r is None:
            sys.exit(f"Nao achei (ou ficou ambiguo) '{a.nome}' em {a.liga}.")
        for k, v in r.items():
            print(f"  {k}: {v}")
