# -*- coding: utf-8 -*-
"""
Varre TODOS os jogos futuros das 4 ligas com odds ao vivo, pula os
confrontos que ja estao em log_apostas.csv, avalia os mercados
quantitativos (escanteio por time, escanteio 1T combinado, gols por
time) e registra os que cruzam o limiar como bilhete tipo='paper'
(pedido do Gabriel, 12/08/2026: mais amostra rapida pra medir
acertividade, sem dinheiro real).

Aplica so os criterios QUANTITATIVOS (2: odd > justa: 3: desvio >=
limiar; 4: amostra minima, ja embutido em avaliar_2way) -- NAO aplica
criterio 1 (momento/confronto direto) nem criterio 5 (motivo nomeavel),
que exigem julgamento humano e nao escalam pra um lote grande. Isso e
uma decisao consciente, nao um descuido: da pra comparar depois o
desempenho desse lote "so quantitativo" contra os bilhetes reais (que
passam pelos 5 criterios) e medir se os criterios 1/5 realmente
adicionam alguma coisa.

Uso:
    python varredura_lote.py              # so mostra os candidatos
    python varredura_lote.py --registrar  # mostra E grava em log_apostas.csv
"""
import argparse
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

JANELA_DIAS = 7  # limita chamadas -- Odds-API free tier e 100/h, compartilhado com fechamento.yml

from _shared.odds_api import buscar_evento, eventos, odds_evento, escanteios_time, escanteios_1t_combinado, cartoes_combinado, gols_time
from scraper import COMPETICOES
from _shared.varredura import avaliar_2way, p0_populacao, devig_2way
from varredura_auto import serie, serie_combinada, resolver_nome_historico
from modelo_gols import ajustar_modelo, prever_jogo, prob_time

LIGAS = ["brasileirao", "liga-argentina", "liga-mx-apertura", "libertadores"]
GAP_MINIMO_GOLS_PP = 6.0  # sem SE formal pro modelo de gols ainda -- limiar em pontos percentuais, nao desv

P = pd.read_csv("futebol/data/partidas.csv", low_memory=False)
TJ = pd.read_csv("futebol/data/time_jogo.csv", low_memory=False)

_MODELOS_GOLS = {}


def _lado_e_odd(gap_pp, emp_mais, fair_mais, o_mais, o_menos):
    """avaliar_2way()/o gap de gols sempre calculam em cima do lado 'mais'
    -- gap negativo significa que 'mais' esta subvalorizado NA DIRECAO
    CONTRARIA, ou seja, o valor de verdade esta no 'menos' (que acontece
    mais do que o justo sugere). Bug real pego no dry-run de 12/08/2026:
    a primeira versao desse script registrava sempre 'mais' com o_mais,
    mesmo quando o desvio era negativo -- 5 dos 10 candidatos do primeiro
    lote saíram com o lado errado. Essa funcao decide o lado certo e
    devolve (lado, odd, prob_real_pct, prob_justa_pct) ja alinhados."""
    if gap_pp >= 0:
        return "mais", o_mais, emp_mais * 100, fair_mais * 100
    return "menos", o_menos, (1 - emp_mais) * 100, (1 - fair_mais) * 100


def _modelo_gols(campeonato):
    if campeonato not in _MODELOS_GOLS:
        try:
            _MODELOS_GOLS[campeonato] = ajustar_modelo(campeonato)
        except ValueError:
            _MODELOS_GOLS[campeonato] = None
    return _MODELOS_GOLS[campeonato]


def _ja_registrados():
    df = pd.read_csv("futebol/data/log_apostas.csv")
    return set(df["confronto"].unique())


def _avaliar_jogo(liga, campeonato, evento):
    """Retorna lista de dicts, um por linha candidata (cruzou o limiar).

    mandante/visitante sao resolvidos pro nome exato de partidas.csv
    (resolver_nome_historico) logo aqui, nao o nome cru da Odds-API --
    sem isso, serie()/serie_combinada()/prever_jogo() fazem comparacao
    exata contra um nome que quase nunca bate pra time brasileiro (ver
    docstring de resolver_nome_historico, bug achado 17/08/2026: essa
    era a razao real de nenhum candidato de Brasileirao ter aparecido
    numa varredura inteira, nao falta de valor no mercado)."""
    mandante = resolver_nome_historico(evento["home"])
    visitante = resolver_nome_historico(evento["away"])
    mercados = odds_evento(evento["id"])
    candidatos = []

    # escanteio por time
    esc = escanteios_time(mercados)
    for lado, time_nome in [("mandante", mandante), ("visitante", visitante)]:
        if lado not in esc:
            continue
        linha, o_mais, o_menos = esc[lado]
        if o_mais is None or o_menos is None:
            continue
        s = serie("Corner kicks", time_nome, lado, "ALL", campeonato)
        p0_mais, _ = p0_populacao(TJ, P, "Corner kicks", "ALL", linha)
        r = avaliar_2way(f"{time_nome}-ESC", s, linha, float(o_mais), float(o_menos),
                          n_linhas_escada=1, estatistica="Corner kicks", periodo="ALL", p0_mais=p0_mais)
        if r and r["marcou"]:
            lado_ok, odd_ok, real_pct, justa_pct = _lado_e_odd(r["gap_pp"], r["emp"], r["fair"], float(o_mais), float(o_menos))
            candidatos.append({
                "mercado": "Escanteio", "time_alvo": time_nome, "linha": linha, "lado": lado_ok,
                "odd": odd_ok, "prob_real_pct": real_pct, "prob_justa_pct": justa_pct,
                "desvio_sd": r["desv"], "amostra_n": r["n"],
            })

    # escanteio 1T combinado
    esc_1t = escanteios_1t_combinado(mercados)
    if esc_1t and esc_1t[1] and esc_1t[2]:
        linha, o_mais, o_menos = esc_1t
        for lado, time_nome in [("mandante", mandante), ("visitante", visitante)]:
            sub = serie_combinada("Corner kicks", "1ST", time_nome, lado, campeonato)
            r = avaliar_2way(f"{time_nome}-ESC1T-COMBINADO", sub, linha, float(o_mais), float(o_menos), n_linhas_escada=1)
            if r and r["marcou"]:
                lado_ok, odd_ok, real_pct, justa_pct = _lado_e_odd(r["gap_pp"], r["emp"], r["fair"], float(o_mais), float(o_menos))
                candidatos.append({
                    "mercado": "Escanteio 1T combinado", "time_alvo": f"{time_nome} (perspectiva)",
                    "linha": linha, "lado": lado_ok, "odd": odd_ok,
                    "prob_real_pct": real_pct, "prob_justa_pct": justa_pct,
                    "desvio_sd": r["desv"], "amostra_n": r["n"],
                })

    # cartao combinado -- corrigido 24/08/2026: antes so existia em
    # varredura_auto.py como print sem avaliacao (ver historico ali). Cartao
    # tinha ZERO cobertura automatizada apesar de ter a 2a melhor taxa de
    # acerto historica do log (60,0%, atras so de gols -- ver CONTEXTO.md,
    # "Escanteio performa pior que gols/cartao"). Mesmo padrao do escanteio
    # 1T combinado acima -- sem shrinkage (nao validado pra serie combinada).
    cart = cartoes_combinado(mercados)
    if cart and cart[1] and cart[2]:
        linha, o_mais, o_menos = cart
        for lado, time_nome in [("mandante", mandante), ("visitante", visitante)]:
            sub = serie_combinada("Yellow cards", "ALL", time_nome, lado, campeonato)
            r = avaliar_2way(f"{time_nome}-CARTAO-COMBINADO", sub, linha, float(o_mais), float(o_menos), n_linhas_escada=1)
            if r and r["marcou"]:
                lado_ok, odd_ok, real_pct, justa_pct = _lado_e_odd(r["gap_pp"], r["emp"], r["fair"], float(o_mais), float(o_menos))
                candidatos.append({
                    "mercado": "Cartão combinado", "time_alvo": f"{time_nome} (perspectiva)",
                    "linha": linha, "lado": lado_ok, "odd": odd_ok,
                    "prob_real_pct": real_pct, "prob_justa_pct": justa_pct,
                    "desvio_sd": r["desv"], "amostra_n": r["n"],
                })

    # gols por time (modelo Poisson) -- sem SE formal, limiar em pp
    modelo = _modelo_gols(campeonato)
    if modelo:
        lam_m, lam_v = prever_jogo(modelo, mandante, visitante)
        if lam_m is not None:
            por_time = gols_time(mercados)
            for lado, lam_time, time_nome in [("mandante", lam_m, mandante), ("visitante", lam_v, visitante)]:
                for linha, o_mais, o_menos in por_time.get(lado, []):
                    if o_mais is None or o_menos is None or linha is None:
                        continue
                    p_modelo = prob_time(lam_time, linha)
                    fair, _ = devig_2way(float(o_mais), float(o_menos))
                    gap = (p_modelo - fair[0]) * 100
                    if abs(gap) >= GAP_MINIMO_GOLS_PP:
                        lado_ok, odd_ok, real_pct, justa_pct = _lado_e_odd(gap, p_modelo, fair[0], float(o_mais), float(o_menos))
                        candidatos.append({
                            "mercado": "Gols", "time_alvo": time_nome, "linha": linha, "lado": lado_ok,
                            "odd": odd_ok, "prob_real_pct": real_pct, "prob_justa_pct": justa_pct,
                            "desvio_sd": None, "amostra_n": None,
                        })

    for c in candidatos:
        c["campeonato"] = campeonato
        c["confronto"] = f"{mandante} x {visitante}"
        c["data_jogo"] = evento["date"][:10]
    return candidatos


def _remover_redundantes(candidatos):
    """Dois+ candidatos do mesmo jogo, mesmo mercado, mesmo time_alvo, mesmo
    lado sao a MESMA escada (ex: Pachuca menos 1.5 e menos 2.5 gols -- a
    mesma variavel em dois pontos de corte) -- regra ja estabelecida no
    projeto (CONTEXTO.md, desempate por correlacao): fica so o de maior
    probabilidade real estimada, o resto e redundante, nao sinal
    independente. Achado manualmente no lote de 13/08/2026 (Pachuca), agora
    automatico."""
    melhores = {}
    for c in candidatos:
        chave = (c["confronto"], c["mercado"], c["time_alvo"], c["lado"])
        if chave not in melhores or c["prob_real_pct"] > melhores[chave]["prob_real_pct"]:
            melhores[chave] = c
    return list(melhores.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--registrar", action="store_true")
    a = ap.parse_args()

    ja_tenho = _ja_registrados()
    todos_candidatos = []
    limite = pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=JANELA_DIAS)

    for liga in LIGAS:
        campeonato = COMPETICOES[liga][1]
        print(f"\n########## {campeonato} ##########")
        for evento in eventos(liga):
            confronto_api = f"{evento['home']} x {evento['away']}"
            confronto = f"{resolver_nome_historico(evento['home'])} x {resolver_nome_historico(evento['away'])}"
            if confronto in ja_tenho or confronto_api in ja_tenho:
                print(f"  [pulado, ja no log] {confronto}")
                continue
            if pd.to_datetime(evento["date"], utc=True) > limite:
                print(f"  [pulado, fora da janela de {JANELA_DIAS}d] {confronto}")
                continue
            print(f"  --- {confronto} ({evento['date']}) ---")
            try:
                cands = _avaliar_jogo(liga, campeonato, evento)
            except Exception as e:
                print(f"    ! erro avaliando esse jogo: {e}", file=sys.stderr)
                continue
            todos_candidatos.extend(cands)

    todos_candidatos = _remover_redundantes(todos_candidatos)

    print(f"\n\n=== {len(todos_candidatos)} candidato(s) cruzaram o limiar (ja sem redundancia de escada) ===\n")
    for c in todos_candidatos:
        print(f"  {c['confronto']} | {c['mercado']} | {c['time_alvo']} {c['lado']} {c['linha']} "
              f"@ {c['odd']} | real={c['prob_real_pct']:.1f}% justa={c['prob_justa_pct']:.1f}%")

    if a.registrar and todos_candidatos:
        df = pd.read_csv("futebol/data/log_apostas.csv", dtype={"odd_fechamento": object})
        prox_id = int(df["id"].max()) + 1
        novas = []
        hoje = pd.Timestamp.now().strftime("%Y-%m-%d")
        for c in todos_candidatos:
            novas.append({
                "id": prox_id, "data_jogo": c["data_jogo"], "campeonato": c["campeonato"],
                "confronto": c["confronto"], "jogo_id": "", "mercado": c["mercado"],
                "time_alvo": c["time_alvo"], "linha": c["linha"], "lado": c["lado"], "odd": c["odd"],
                "odd_fechamento": "", "tipo": "paper", "categoria": "paper_lote",
                "prob_real_pct": round(c["prob_real_pct"], 1), "prob_justa_pct": round(c["prob_justa_pct"], 1),
                "desvio_sd": round(c["desvio_sd"], 2) if c["desvio_sd"] is not None else "",
                "amostra_n": c["amostra_n"] or "", "stake_unidades": 0.0, "resultado": "pendente",
                "retorno_unidades": "", "pernas_combinadas": "",
                "observacoes": "paper trading (12/08/2026) -- so criterios quantitativos (2,3,4), sem momento/confronto direto nem motivo nomeavel",
                "data_registro": hoje,
            })
            prox_id += 1
        df = pd.concat([df, pd.DataFrame(novas)], ignore_index=True)
        df.to_csv("futebol/data/log_apostas.csv", index=False, encoding="utf-8")
        print(f"\n{len(novas)} bilhete(s) paper registrado(s) em log_apostas.csv.")


if __name__ == "__main__":
    main()
