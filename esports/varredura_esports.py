# -*- coding: utf-8 -*-
"""
Varredura automatizada pra esports -- junta odds da Bet365 (esports_odds.py,
via Odds-API.io) com o historico local (data_esports/<jogo>/partidas.csv,
via modelo_esports.py) e roda avaliar_2way() de varredura.py pra 3
mercados de SERIE (nao de mapa especifico ainda -- ver aviso em
modelo_esports.py sobre a camada 2, que precisa recoletar mapas.csv com
id de verdade primeiro):

  - ML: vencedor da partida -- linha fixa 0,5 (truque, nao handicap real)
  - Spread: handicap de mapa da serie -- linha e o hdp de verdade da odd
  - Totals: total de mapas jogados na serie -- linha e o hdp de verdade

Os 3 usam o MESMO framework de devig/desvio/limiar (varredura.avaliar_2way),
so trocando qual serie historica (modelo_esports.py) e qual parser de odd
(esports_odds.py) entram.

SEM CALIBRACAO ainda -- roda com shrinkage desligado (m=0), porque o
historico de esports comecou a ser coletado em 15/08/2026 e calibrar
shrinkage contra amostra desse tamanho seria ajustar ruido (ver aviso
completo em modelo_esports.py). Isso aqui produz um NUMERO pra vocês
avaliarem, nao um bilhete pronto pra apostar -- ate ter historico fundo o
suficiente pra backtest de verdade (mesmo processo que o futebol passou:
varredura.py so ganhou shrinkage depois de acumular 13.497 combinacoes).

Duas fontes de dado INDEPENDENTES, dois espacos de nome de time
diferentes (Odds-API.io de um lado, bo3.gg do outro -- nenhum e "o
nosso", diferente do futebol onde scraper.py e odds_api.py apontam pro
mesmo Sofascore/nomenclatura aproximada). Por isso o script casa nome
duas vezes, separadamente: uma vez pra achar o evento na Odds-API, outra
pra achar o id do time no historico do bo3.gg -- pode falhar em pontos
diferentes, os avisos dizem qual.

Como nao da pra calibrar contra historico retrospectivo (nao existe
volume pra isso ainda), toda avaliacao roteirizada aqui GRAVA a previsao
em previsoes_esports.csv por padrao (--sem-log desliga) -- e assim que
vira possivel calibrar de verdade: acumulando previsao x resultado real
pra frente, nao pra tras. Ver conferir_previsoes.py pra fechar o loop
(preenche o resultado real quando a partida terminar).

Uso:
    python varredura_esports.py lol "T1" "Gen.G"
    python varredura_esports.py cs2 "Vitality" "Spirit" --torneio "Esports World Cup 2026"
    python varredura_esports.py cs2 "Vitality" "Spirit" --dias-max 90 --bo-type 3 5
"""
import argparse
import csv
import os
import sys
from datetime import datetime, timezone

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # nome de time de esports usa
    # simbolo fora do cp1252 do console do Windows -- mesmo fix de
    # scraper_esports.py, faltou aplicar aqui tambem (achado 15/08/2026
    # rodando varredura_lote_esports.py: "QUINTESS�NCIA", "Honv�d")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from esports_odds import JOGOS_SUPORTADOS, eventos, ml, totais_mapas
from _shared.odds_api import odds_evento
from modelo_esports import id_time, serie_vitoria, serie_total_mapas
from _shared.varredura import avaliar_2way

PREVISOES_PATH = "esports/previsoes_esports.csv"


def _bate(nome_aprox, nome_api):
    return nome_aprox.lower() in nome_api.lower() or nome_api.lower() in nome_aprox.lower()


def buscar_evento_esports(jogo, nome1_aprox, nome2_aprox):
    """Acha o evento na Odds-API cujos home/away batem com os 2 nomes
    passados (em qualquer ordem). Retorna o dict do evento ou None se nao
    achar exatamente 1 (mesma logica de ambiguidade de buscar_evento() do
    futebol -- 0 ou 2+ candidatos, desiste em vez de adivinhar)."""
    jogos = eventos(jogo)
    candidatos = [
        e for e in jogos
        if (_bate(nome1_aprox, e["home"]) and _bate(nome2_aprox, e["away"]))
        or (_bate(nome1_aprox, e["away"]) and _bate(nome2_aprox, e["home"]))
    ]
    if len(candidatos) == 1:
        return candidatos[0]
    return None


def gravar_previsao(linha):
    """Append em previsoes_esports.csv, cabecalho na primeira vez -- mesmo
    esquema de gravar() dos coletores (usa o cabecalho ja existente pra
    decidir ordem de coluna, nao a ordem do dict)."""
    novo = not os.path.exists(PREVISOES_PATH)
    if novo:
        campos = list(linha.keys())
    else:
        with open(PREVISOES_PATH, newline="", encoding="utf-8") as f:
            campos = next(csv.reader(f))
    with open(PREVISOES_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        if novo:
            w.writeheader()
        w.writerow(linha)


def _linha_log(jogo, evento, mercado_nome, linha_mercado, lado_nome, time_id, oponente_nome,
                oponente_id, torneio, bo_type, dias_max, resultado, odd_proprio):
    return {
        "timestamp_previsao": datetime.now(timezone.utc).isoformat(),
        "jogo": jogo,
        "evento_id": evento["id"],
        "liga": evento["league"]["name"],
        "data_partida": evento.get("date", ""),
        "time_nome": lado_nome,
        "time_id_bo3": time_id,
        "oponente_nome": oponente_nome,
        "oponente_id_bo3": oponente_id,
        "torneio_filtro": torneio or "",
        "bo_type_filtro": ",".join(map(str, bo_type)) if bo_type else "",
        "dias_max_filtro": dias_max or "",
        "mercado": mercado_nome,
        "linha": linha_mercado,
        "n": resultado["n"],
        "emp": resultado["emp"],
        "fair": resultado["fair"],
        "gap_pp": resultado["gap_pp"],
        "desv": resultado["desv"],
        "limiar": resultado["limiar"],
        "marcou": resultado["marcou"],
        "odd": odd_proprio,
        "resultado": "pendente",
        "conferido_em": "",
    }


def avaliar_evento(jogo, evento, torneio=None, bo_type=None, dias_max=None, n_minimo=10,
                    logar=True, verboso=True):
    """Avalia ML + Spread + Totals (os 3 mercados de SERIE modelados ate
    agora, ver topo do arquivo) pros 2 lados de um evento (dict ja
    resolvido via eventos()/buscar_evento_esports()). Retorna lista de
    dicts, um por (lado, mercado) que teve amostra suficiente pra avaliar
    (mesmo formato gravado em previsoes_esports.csv) -- LISTA PODE VIR
    VAZIA (nenhum dos 2 times identificado no historico, ou nenhum
    mercado com odd postada e amostra >= n_minimo).

    Extraido do main() original (15/08/2026) pra ser reaproveitado por
    varredura_lote_esports.py (varredura em lote) sem duplicar a logica
    de casar time/devigar/logar -- mesmo motivo que varredura.py existe:
    nao copiar e colar essa parte por script.

    Fora do mercado passar do limiar (r['marcou']), grava TODA avaliacao
    com amostra suficiente por padrao (logar=True) -- diferente de
    varredura_lote.py do futebol, que so grava os que passam do limiar.
    Aqui o objetivo agora nao e so achar candidato, e ACUMULAR amostra
    o suficiente pra medir se 'desv' prevê acerto de verdade -- so gravar
    quem passa do limiar deixaria sem grupo de controle (baixo desv) pra
    comparar depois."""
    mercados = odds_evento(evento["id"])

    # resolve os 2 ids ANTES de avaliar -- precisa dos dois pra logar a
    # previsao (o adversario_id fica gravado pra conferir_previsoes.py
    # achar a partida certa no historico depois que ela terminar)
    ids = {}
    for lado_nome in (evento["home"], evento["away"]):
        achados = id_time(jogo, lado_nome)
        if len(achados) != 1:
            if verboso:
                print(f"  {lado_nome}: nao achei (ou achei mais de um) id no historico "
                      f"({len(achados)} candidato(s)) -- pulando esse lado.", file=sys.stderr)
            continue
        ids[lado_nome] = achados[0]

    avaliacoes = []

    # --- ML: mercado "por lado" -- pro lado home, mais=vencer=odd_home,
    # menos=perder=odd_away (a odd do adversario), e vice-versa pro lado
    # away. Linha fixa 0,5 (simetrica, e so o truque binario -- funciona
    # igual dos 2 lados sem precisar inverter nada).
    odds_ml = ml(mercados)
    mercados_por_lado = []
    if odds_ml is not None:
        mercados_por_lado.append(("ML", 0.5, odds_ml[0], odds_ml[1], serie_vitoria))
    elif verboso:
        print(f"  Sem odd ML postada ainda pra {evento['home']} x {evento['away']}.")

    # Spread DESLIGADO de proposito (15/08/2026) -- diferente de ML, o hdp
    # do Spread e um handicap de verdade que precisaria inverter de sinal
    # pro lado away (ex: home hdp=-1.5 -> away hdp=+1.5). Testei o sinal
    # contra 10 confrontos reais pra confirmar que "hdp negativo = home
    # favorito" -- NAO bateu: 3 dos 10 tinham hdp negativo com o VISITANTE
    # favorito (ex: "ENCE x WBT", hdp=-1.5, away favorito por larga
    # margem). Ativar isso sem entender a convencao certa arriscava
    # publicar sinal com o lado invertido, com cara de valido -- pior que
    # nao ter o mercado. spread() em esports_odds.py e serie_handicap_mapas()
    # em modelo_esports.py continuam prontos, so nao plugados aqui ainda.

    for mercado_nome, linha_mercado, odd_home, odd_away, serie_fn in mercados_por_lado:
        lados = [
            (evento["home"], odd_home, odd_away, evento["away"]),
            (evento["away"], odd_away, odd_home, evento["home"]),
        ]
        for lado_nome, odd_proprio, odd_oponente, oponente_nome in lados:
            if lado_nome not in ids:
                continue
            time_id, nome_historico = ids[lado_nome]
            s = serie_fn(jogo, time_id, torneio=torneio, bo_type=bo_type, dias_max=dias_max)
            if verboso:
                filtro_torneio = f", torneio={torneio}" if torneio else ", TODOS os torneios"
                print(f"\n{lado_nome} [{mercado_nome} {linha_mercado}] (historico como "
                      f"'{nome_historico}', id={time_id}{filtro_torneio}):")
            resultado = avaliar_2way(f"{lado_nome}-{mercado_nome}", s, linha_mercado, odd_proprio, odd_oponente,
                                      n_linhas_escada=1, n_minimo=n_minimo)
            if resultado is None:
                continue
            oponente_id = ids[oponente_nome][0] if oponente_nome in ids else ""
            linha = _linha_log(jogo, evento, mercado_nome, linha_mercado, lado_nome, time_id,
                                oponente_nome, oponente_id, torneio, bo_type, dias_max, resultado, odd_proprio)
            if logar:
                gravar_previsao(linha)
            avaliacoes.append(linha)

    # --- Totals: mercado COMPARTILHADO (total de mapas da serie, nao e
    # "por lado" -- over/under vale igual pros 2 times). Avalia da
    # perspectiva historica de CADA time (2 series diferentes, mesma odd)
    # -- e um proxy indireto, nao controla pelo adversario especifico.
    odds_totals = totais_mapas(mercados)
    if odds_totals is not None:
        linha_total, odd_over, odd_under = odds_totals
        for lado_nome, oponente_nome in [(evento["home"], evento["away"]), (evento["away"], evento["home"])]:
            if lado_nome not in ids:
                continue
            time_id, nome_historico = ids[lado_nome]
            s = serie_total_mapas(jogo, time_id, torneio=torneio, bo_type=bo_type, dias_max=dias_max)
            if verboso:
                filtro_torneio = f", torneio={torneio}" if torneio else ", TODOS os torneios"
                print(f"\n{lado_nome} [Totals {linha_total}] (historico como "
                      f"'{nome_historico}', id={time_id}{filtro_torneio}):")
            resultado = avaliar_2way(f"{lado_nome}-Totals", s, linha_total, odd_over, odd_under,
                                      n_linhas_escada=1, n_minimo=n_minimo)
            if resultado is None:
                continue
            oponente_id = ids[oponente_nome][0] if oponente_nome in ids else ""
            linha = _linha_log(jogo, evento, "Totals", linha_total, lado_nome, time_id,
                                oponente_nome, oponente_id, torneio, bo_type, dias_max, resultado, odd_over)
            if logar:
                gravar_previsao(linha)
            avaliacoes.append(linha)
    elif verboso:
        print(f"  Sem odd Totals (de mapa) postada/reconhecida ainda pra {evento['home']} x {evento['away']}.")

    return avaliacoes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jogo", choices=sorted(JOGOS_SUPORTADOS))
    ap.add_argument("time1")
    ap.add_argument("time2")
    ap.add_argument("--torneio", help="filtra o historico por torneio exato (recomendado -- "
                                       "sem isso mistura todos os torneios do time, ver aviso "
                                       "em modelo_esports.serie_vitoria())")
    ap.add_argument("--dias-max", type=int, default=None,
                     help="so usa jogo dos ultimos N dias (proxy pra troca de roster, ver "
                          "modelo_esports.serie_vitoria() -- recomendado, ex: 90)")
    ap.add_argument("--bo-type", type=int, nargs="*", default=None,
                     help="filtra por formato (3=Bo3, 5=Bo5, 1=Bo1) -- ex: --bo-type 3 5 pra "
                          "excluir Bo1, que tem variancia de mapa unico maior")
    ap.add_argument("--n-minimo", type=int, default=10,
                     help="minimo de jogos historicos pra avaliar (padrao 10 -- mais baixo que "
                          "o n_minimo=15 do futebol de proposito, historico de esports ainda "
                          "e raso; SUBIR isso conforme o historico crescer)")
    ap.add_argument("--sem-log", action="store_true",
                     help="nao grava a previsao em previsoes_esports.csv (padrao: grava -- "
                          "e a unica forma de acumular backtest prospectivo, ver topo do arquivo)")
    args = ap.parse_args()

    evento = buscar_evento_esports(args.jogo, args.time1, args.time2)
    if evento is None:
        sys.exit(f"Nao achei (ou achei mais de um) evento na Odds-API pra "
                  f"'{args.time1}' x '{args.time2}' em {args.jogo}. Confira com "
                  f"esports_odds.eventos('{args.jogo}') os nomes exatos.")

    print(f"Evento: {evento['home']} x {evento['away']} ({evento['league']['name']}, id={evento['id']})")
    avaliar_evento(args.jogo, evento, torneio=args.torneio, bo_type=args.bo_type,
                    dias_max=args.dias_max, n_minimo=args.n_minimo, logar=not args.sem_log)


if __name__ == "__main__":
    main()
