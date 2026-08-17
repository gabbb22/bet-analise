# -*- coding: utf-8 -*-
"""
Coleta partidas de esports a partir da API interna do bo3.gg. Ver
esports_stats.py pro cliente da API e o que foi confirmado disponivel/nao
disponivel testando ao vivo em 15/08/2026 -- em especial: essa API NAO
expoe boxscore por jogador dentro de uma partida especifica, so agregado
de carreira (jogador_stats()). Por isso, diferente do scraper.py de
futebol, esse coletor NAO gera um jogador_jogo.csv.

Gera em data_esports/<jogo>/:
  partidas.csv     -> um registro por partida (times, placar, torneio, BO,
                       tier, data) -- funciona pra QUALQUER jogo
  mapas.csv        -> um registro por mapa jogado dentro da partida (nome
                       do mapa, placar, rounds jogados, vencedor) -- vem
                       de graca na mesma chamada de partidas.csv, sem
                       custo extra de API. SO SAI PREENCHIDO PRA CS2 --
                       testado 15/08/2026 e LoL/Dota2/Valorant devolveram
                       vazio mesmo em partida encerrada normal (ver aviso
                       em esports_stats.partida()). Pra outros jogos o
                       arquivo simplesmente nao e criado (gravar() pula
                       lista vazia).
  rounds_time.csv  -> (so com --rounds) um registro por (mapa, round,
                       time) -- kills/mortes/dano/economia/clutches por
                       TIME nesse round especifico. Mais fundo que
                       time_jogo.csv do futebol (que so tem ALL/1ST/2ND;
                       aqui e round a round de verdade, ~60 campos por
                       linha) mas custa 1 chamada de API POR MAPA (nao por
                       partida) -- por isso fica atras de flag em vez de
                       ser coletado por padrao. Mesma limitacao de
                       mapas.csv (so CS2) MAIS uma segunda: nem todo mapa
                       de CS2 tem round-detail pronto -- amostra de 26
                       mapas em 15/08/2026 deu 20/26 (77%) com dado, os
                       6 vazios eram todos de partidas MUITO recentes
                       (parece atraso de processamento do lado do bo3.gg,
                       nao ausencia permanente -- rodar de novo mais tarde
                       tende a preencher). Nao assumir 100% de cobertura;
                       tratar linha ausente em rounds_time.csv como "ainda
                       nao processado", nao como erro.

Coleta incremental: partidas que ja estao em partidas.csv nao sao
rebaixadas. So coleta partidas com status=finished (mapas/rounds so ficam
completos depois que a partida acaba).

A API do bo3.gg nao pede chave e nao documenta limite de requisicao
(diferente da Odds-API, que tem 100/h claro) -- pausa curta entre
chamadas por precaucao, mesmo sem confirmar que e necessario. Pode ser
bloqueada do nada, igual aconteceu com o Sofascore -- se comecar a dar
403/erro em sequencia, parar e nao insistir cego.

Uso:
    python scraper_esports.py --jogo cs2
    python scraper_esports.py --jogo lol --limite 100
    python scraper_esports.py --jogo dota2 --rounds
"""
import argparse
import csv
import os
import random
import sys
import time

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # nome de time de esports usa
    # simbolo fora do cp1252 do console do Windows (ex: "∞") -- sem isso
    # o print quebra com UnicodeEncodeError no meio da coleta (visto ao
    # vivo 15/08/2026, partida 126226)

from esports_stats import DISCIPLINAS, _get, partidas as listar_partidas, partida as detalhe_partida

DIR_DADOS_BASE = "esports"


def _dir_dados(jogo):
    return os.path.join(DIR_DADOS_BASE, jogo, "data")


def ids_ja_coletados(jogo):
    caminho = os.path.join(_dir_dados(jogo), "partidas.csv")
    if not os.path.exists(caminho):
        return set()
    with open(caminho, newline="", encoding="utf-8") as f:
        return {linha["match_id"] for linha in csv.DictReader(f)}


def gravar(jogo, nome, linhas):
    """Append em CSV, criando cabecalho na primeira vez -- mesmo esquema
    do scraper.py de futebol (usa o cabecalho ja existente no arquivo pra
    decidir ordem de coluna, nao a ordem do dict, senao corrompe silenciosamente
    linha antiga se a ordem de campos mudar)."""
    if not linhas:
        return
    dir_dados = _dir_dados(jogo)
    os.makedirs(dir_dados, exist_ok=True)
    caminho = os.path.join(dir_dados, nome)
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


def _pausa():
    time.sleep(random.uniform(0.5, 1.5))


def partidas_finalizadas(jogo, tier_max=None, tamanho_pagina=50):
    """Itera partidas finalizadas de um jogo, mais recentes primeiro
    (mesma ordenacao padrao de esports_stats.partidas(), sort=-start_date).

    tier_max filtra tournament.tier_rank <= tier_max -- SEM isso, a
    imensa maioria do volume e qualifier/amador sem relevancia nenhuma
    pra aposta (achado 15/08/2026, amostra real de CS2 finalizado:
    tier_rank 1=3.791 jogos, 2=2.790, 3=18.000, 4=33.056, 5=15.500 --
    so ~9% do total e tier 1-2). O filtro e feito NO SERVIDOR via
    filter[matches.tier_rank][in] (confirmado funcionando, testado com
    1 valor -- aqui manda lista 'tier_max,tier_max-1,...,1' porque o
    filtro e 'in', nao '<=')."""
    offset = 0
    filtros = {}
    if tier_max is not None:
        filtros["tier_rank"] = ",".join(str(t) for t in range(1, tier_max + 1))
    while True:
        pagina = listar_partidas(jogo, status="finished", offset=offset, limit=tamanho_pagina, **filtros)
        resultados = pagina.get("results", [])
        if not resultados:
            return
        yield from resultados
        offset += tamanho_pagina
        _pausa()


def coletar_partida(resumo, incluir_rounds):
    match_id = resumo["id"]
    slug = resumo["slug"]
    print(f"  {resumo['team1']['name']} x {resumo['team2']['name']} (id {match_id})")

    _pausa()
    det = detalhe_partida(slug)

    linha_partida = {
        "match_id": match_id,
        "slug": slug,
        "torneio": (det.get("tournament") or {}).get("name", ""),
        "tier_rank": (det.get("tournament") or {}).get("tier_rank", ""),
        "data_utc": det.get("start_date", ""),
        "time1": det.get("team1", {}).get("name", ""),
        "time1_id": det.get("team1", {}).get("id", ""),
        "time2": det.get("team2", {}).get("name", ""),
        "time2_id": det.get("team2", {}).get("id", ""),
        "placar_time1": det.get("team1_score", ""),
        "placar_time2": det.get("team2_score", ""),
        # vencedor_id sozinho nao dava pra saber se foi time1 ou time2 sem
        # os *_id acima (achado 15/08/2026 tentando montar modelo_esports.py
        # -- sem o id do time, so o nome, nao da pra resolver vencedor de
        # forma confiavel: a API as vezes devolve o MESMO time com
        # capitalizacao diferente em endpoints diferentes, ex "Faze UP" em
        # /games vs "FaZe Up Next" em /matches).
        "vencedor_id": det.get("winner_team_id", ""),
        "bo_type": det.get("bo_type", ""),
        "tier": det.get("tier", ""),
    }

    linhas_mapas = []
    linhas_rounds = []
    jogos = det.get("games") or []
    for g in jogos:
        game_id = g.get("id")
        # vencedor/perdedor de MAPA por NOME nao e confiavel -- 43% das
        # linhas nao batiam nem com o nome do mesmo confronto em
        # partidas.csv (ex: "paiN Gaming" vs "paiN", "MIBR!LOS" vs "MIBR",
        # achado 15/08/2026 tentando montar mercado de vencedor de mapa).
        # O id de verdade so vem de GET /games/{id} -- por isso essa
        # chamada agora e SEMPRE feita (nao so com --rounds), custa 1
        # requisicao extra POR MAPA independente de incluir_rounds.
        vencedor_id = perdedor_id = ""
        gdet = None
        if game_id:
            _pausa()
            try:
                gdet = _get(f"/games/{game_id}")
            except Exception as e:
                print(f"    ! falhou detalhe do mapa {g.get('map_name')}: {e}", file=sys.stderr)
        if gdet:
            vencedor_id = (gdet.get("winner_team_clan") or {}).get("team", {}).get("id", "")
            perdedor_id = (gdet.get("loser_team_clan") or {}).get("team", {}).get("id", "")

        linhas_mapas.append({
            "match_id": match_id,
            "game_id": game_id,
            "numero": g.get("number", ""),
            "mapa": g.get("map_name", ""),
            "rounds_count": g.get("rounds_count", ""),
            "placar_vencedor": g.get("winner_clan_score", ""),
            "placar_perdedor": g.get("loser_clan_score", ""),
            "vencedor": g.get("winner_clan_name", ""),
            "vencedor_id": vencedor_id,
            "perdedor": g.get("loser_clan_name", ""),
            "perdedor_id": perdedor_id,
        })

        if incluir_rounds and gdet:
            for rd in gdet.get("game_rounds", []):
                numero_round = rd.get("round_number", "")
                for tc in rd.get("game_round_team_clans", []):
                    linha = {
                        "match_id": match_id,
                        "game_id": game_id,
                        "mapa": g.get("map_name", ""),
                        "round_number": numero_round,
                        "end_reason": rd.get("end_reason", ""),
                    }
                    # captura TODOS os campos do time no round (~60 --
                    # mesma filosofia do time_jogo.csv de futebol, que
                    # guarda qualquer estatistica que a fonte reportar em
                    # vez de recortar um subconjunto fixo na mao)
                    linha.update(tc)
                    linhas_rounds.append(linha)

    return linha_partida, linhas_mapas, linhas_rounds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jogo", required=True, choices=sorted(DISCIPLINAS), help="qual jogo coletar")
    ap.add_argument("--limite", type=int, help="para depois de N partidas novas (padrao: todas)")
    ap.add_argument("--rounds", action="store_true",
                     help="tambem coleta rounds_time.csv (1 chamada de API extra POR MAPA -- bem mais lento)")
    ap.add_argument("--sem-parada-antecipada", action="store_true",
                     help="nao para ao reencontrar partida ja coletada -- percorre tudo ate o fim "
                          "(lento, so faz sentido pra auditoria/backfill puxando do zero)")
    ap.add_argument("--tier-max", type=int, default=2,
                     help="so coleta torneio com tier_rank <= este valor (1=so elite, 5=inclui "
                          "amador). Padrao 2 -- tier 3-5 e majoritariamente qualifier/amador sem "
                          "odd de casa de aposta (ver aviso em partidas_finalizadas()). "
                          "--tier-max 5 pra desligar o filtro e pegar tudo.")
    args = ap.parse_args()

    ja_tenho = ids_ja_coletados(args.jogo)
    print(f"{args.jogo}: {len(ja_tenho)} partida(s) ja coletada(s), pulando essas "
          f"(filtro: tier_rank <= {args.tier_max}).")

    # /matches vem ordenado por -start_date (mais recente primeiro) -- numa
    # coleta diaria incremental, as partidas novas de hoje aparecem logo no
    # comeco da paginacao, e tudo depois disso ja foi coletado ontem. Sem
    # essa parada, uma coleta diaria de CS2 teria que passar pelas 73 mil
    # partidas do historico (achado 15/08/2026) so pra confirmar que nao
    # tem nada novo -- ~1.460 paginas por dia, todo dia. Para depois de
    # LIMITE_CONSECUTIVOS reencontros seguidos (nao no primeiro -- alguma
    # partida pode ter sido postada fora de ordem estrita de data).
    LIMITE_CONSECUTIVOS = 30
    consecutivos_vistos = 0

    novos = 0
    for resumo in partidas_finalizadas(args.jogo, tier_max=args.tier_max):
        if args.limite and novos >= args.limite:
            break
        if str(resumo["id"]) in ja_tenho:
            consecutivos_vistos += 1
            if not args.sem_parada_antecipada and consecutivos_vistos >= LIMITE_CONSECUTIVOS:
                print(f"  ({LIMITE_CONSECUTIVOS} partidas ja conhecidas seguidas -- assumindo que alcancei "
                      "a coleta anterior, parando por aqui)")
                break
            continue
        consecutivos_vistos = 0

        try:
            partida, mapas, rounds = coletar_partida(resumo, args.rounds)
        except Exception as e:
            print(f"  ! falhou na partida {resumo['id']}: {e}", file=sys.stderr)
            continue

        gravar(args.jogo, "partidas.csv", [partida])
        gravar(args.jogo, "mapas.csv", mapas)
        if args.rounds:
            gravar(args.jogo, "rounds_time.csv", rounds)
        ja_tenho.add(str(partida["match_id"]))
        novos += 1

    print(f"\nPronto. {novos} partida(s) nova(s) gravada(s) em {_dir_dados(args.jogo)}/")


if __name__ == "__main__":
    main()
