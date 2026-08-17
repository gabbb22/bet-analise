# -*- coding: utf-8 -*-
"""
Modelo de gols: Poisson de ataque/defesa ajustado por maxima verossimilhanca
(mesmo paradigma do modelo Dixon-Coles), por competicao.

Contexto (ver CONTEXTO.md, secao "Modelo de gols"): item 3 do roadmap
ficou bloqueado desde o inicio porque gols nao tem uma serie pronta em
time_jogo.csv como escanteio/cartao/chutes -- so o placar em
partidas.csv. E um problema estruturalmente diferente do resto do
projeto: o gols esperado de um jogo depende do ataque de UM time E da
defesa do OUTRO ao mesmo tempo, entao os times precisam ser ajustados em
conjunto (por maxima verossimilhanca), nao isoladamente por frequencia
historica.

Modelo (por competicao, NUNCA misturando -- mesma disciplina do fix de
mistura de campeonato em varredura_auto.py):

    lambda_mandante  = exp(ataque[mandante]  + defesa[visitante] + home)
    lambda_visitante = exp(ataque[visitante] + defesa[mandante])

Ajustado com peso de decaimento exponencial no tempo (jogo recente pesa
mais que um antigo) -- parte do metodo Dixon-Coles original, evita ter
que escolher um corte arbitrario de "ultimas N temporadas".
Identificabilidade: a verossimilhanca nao muda se somar uma constante em
todo ataque e subtrair a mesma constante de toda defesa -- por isso o
ataque do primeiro time (ordem alfabetica) fica fixo em 0 como
referencia, senao a otimizacao fica com uma direcao livre/instavel.

NAO implementado nessa primeira versao: a correcao de correlacao em
placares baixos (o "rho" que da nome ao Dixon-Coles completo, ajusta
0x0/1x0/0x1/1x1 pra cima ou pra baixo). So adicionar se o backtest
mostrar vies especifico nesses placares -- nao construir sem evidencia.

Shrinkage nos parametros (penalidade L2, `lambda_reg`): primeira versao
sem isso NAO bateu a baseline ingenua (media da liga sem ajuste por time)
no backtest do Brasileirao -- mesmo problema de regressao a media que ja
apareceu em todo canto do projeto (ver CONTEXTO.md, shrinkage de
escanteio/cartao/goleiro), só que aqui em 60 parametros ajustados junto
em vez de uma frequencia por time. Corrigido encolhendo ataque/defesa em
direcao a 0 (o time medio) via penalidade L2 na verossimilhanca -- mesma
ideia do shrink() em varredura.py, aplicada num MLE em vez de numa razao
k/n direta.

Tambem nao ha erro padrao formal pra P(total > linha) nessa versao
(precisaria de bootstrap ou erro delta nos parametros do MLE) -- ao
contrario da frequencia empirica usada em todo o resto do projeto, que
sempre tem SE binomial direto. Qualquer uso pratico (varredura_auto.py)
avisa isso explicitamente.

Uso:
    from modelo_gols import ajustar_modelo, prever_jogo, prob_totais, prob_ambos_marcam

    modelo = ajustar_modelo("Brasileirão")
    lam_m, lam_v = prever_jogo(modelo, "Palmeiras", "Flamengo")
    p = prob_totais(lam_m, lam_v, 2.5)  # P(total de gols > 2.5)

    python modelo_gols.py --campeonato brasileirao --backtest
"""
import argparse
import math
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson

DIR = "futebol/data"
HALF_LIFE_DIAS_PADRAO = 365
LAMBDA_REG_PADRAO = 20
"""Validado via backtest (ver CONTEXTO.md, secao "Modelo de gols") pra
GOLS POR TIME (nao total combinado -- esse nunca bateu a baseline em
nenhum lambda_reg testado). Brasileirao: melhor reducao de erro +2,6% em
lambda_reg~10; Liga Argentina: +0,4% em lambda_reg~20-40. 20 e meio-termo
razoavel entre as duas ligas testadas -- nao calibrado por competicao
individualmente ainda, mesma simplificacao inicial que M_SHRINKAGE teve
antes de ser calibrado por mercado."""

CAMPEONATO_DISPLAY = {
    "brasileirao": "Brasileirão",
    "liga-argentina": "Liga Profesional Argentina",
    "liga-mx-apertura": "Liga MX Apertura",
    "liga-mx-clausura": "Liga MX Clausura",
    "libertadores": "Libertadores",
    "sul-americana": "Sul-Americana",
    "copa-do-brasil": "Copa do Brasil",
    "mls": "MLS",
}


def _carregar_partidas(campeonato_display):
    p = pd.read_csv(f"{DIR}/partidas.csv", low_memory=False)
    p = p.dropna(subset=["gols_mandante", "gols_visitante"]).copy()
    p["data"] = pd.to_datetime(p["data_utc"], unit="s", errors="coerce")
    p = p[p["campeonato"] == campeonato_display]
    return p.sort_values("data").reset_index(drop=True)


def ajustar_modelo(campeonato_display, partidas=None, half_life_dias=HALF_LIFE_DIAS_PADRAO,
                    data_referencia=None, lambda_reg=LAMBDA_REG_PADRAO):
    """Ajusta ataque/defesa/mando por MLE Poisson ponderado por tempo,
    pra UMA competicao (campeonato_display = nome exato como aparece na
    coluna 'campeonato' de partidas.csv, ex: "Brasileirão").

    partidas: DataFrame ja carregado e filtrado (usado pelo backtest, que
    so pode enxergar o treino). Se None, carrega e filtra internamente
    (uso normal, fora do backtest).
    data_referencia: data usada como ponto zero do decaimento de peso
    (jogos mais antigos que essa pesam menos). Default: jogo mais recente
    da amostra.
    lambda_reg: peso da penalidade L2 que encolhe ataque/defesa em
    direcao a 0 (o time medio) -- mesma ideia do shrink() em varredura.py,
    aplicada aqui na verossimilhanca em vez de numa razao k/n. 0 = sem
    encolhimento (comportamento original, que nao bateu a baseline no
    backtest -- ver docstring do modulo).

    Retorna dict {'campeonato', 'times', 'ataque': {time: valor},
    'defesa': {time: valor}, 'home': valor, 'n_jogos', 'half_life_dias'}.
    Levanta ValueError se a amostra for pequena demais pra ajustar.
    """
    d = partidas if partidas is not None else _carregar_partidas(campeonato_display)
    if len(d) < 30:
        raise ValueError(f"amostra insuficiente pra ajustar modelo de {campeonato_display} ({len(d)} jogos, minimo 30)")

    times = sorted(set(d["mandante"]) | set(d["visitante"]))
    idx = {t: i for i, t in enumerate(times)}
    n = len(times)

    ref = data_referencia if data_referencia is not None else d["data"].max()
    dias = (ref - d["data"]).dt.total_seconds() / 86400
    decay = math.log(2) / half_life_dias
    peso = np.exp(-decay * dias.clip(lower=0).to_numpy())

    i_mandante = d["mandante"].map(idx).to_numpy()
    i_visitante = d["visitante"].map(idx).to_numpy()
    y_mandante = d["gols_mandante"].to_numpy(dtype=float)
    y_visitante = d["gols_visitante"].to_numpy(dtype=float)

    def desempacotar(x):
        # ataque[0] fixo em 0 (referencia de identificabilidade, ver docstring do modulo)
        ataque = np.concatenate(([0.0], x[: n - 1]))
        defesa = x[n - 1: 2 * n - 1]
        home = x[2 * n - 1]
        return ataque, defesa, home

    def neg_log_verossimilhanca(x):
        ataque, defesa, home = desempacotar(x)
        lam_m = np.exp(ataque[i_mandante] + defesa[i_visitante] + home)
        lam_v = np.exp(ataque[i_visitante] + defesa[i_mandante])
        ll = peso * (y_mandante * np.log(lam_m) - lam_m + y_visitante * np.log(lam_v) - lam_v)
        # penalidade L2 -- ataque[0] fica de fora (e a referencia fixa em
        # 0, nao um parametro livre pra encolher)
        penalidade = lambda_reg * (np.sum(ataque[1:] ** 2) + np.sum(defesa ** 2))
        return -ll.sum() + penalidade

    x0 = np.zeros(2 * n)
    res = minimize(neg_log_verossimilhanca, x0, method="L-BFGS-B")
    if not res.success:
        print(f"AVISO: otimizacao de {campeonato_display} nao convergiu de forma limpa ({res.message})", file=sys.stderr)

    ataque, defesa, home = desempacotar(res.x)
    return {
        "campeonato": campeonato_display,
        "times": times,
        "ataque": dict(zip(times, ataque)),
        "defesa": dict(zip(times, defesa)),
        "home": float(home),
        "n_jogos": len(d),
        "half_life_dias": half_life_dias,
        "lambda_reg": lambda_reg,
    }


def prever_jogo(modelo, mandante, visitante):
    """(lambda_mandante, lambda_visitante) esperados pro confronto. (None,
    None) se algum dos dois times nao estava na amostra usada pra
    ajustar o modelo (time novo na competicao, ou nome nao bate)."""
    at, de = modelo["ataque"], modelo["defesa"]
    if mandante not in at or visitante not in at:
        return None, None
    lam_m = math.exp(at[mandante] + de[visitante] + modelo["home"])
    lam_v = math.exp(at[visitante] + de[mandante])
    return lam_m, lam_v


def prob_totais(lam_mandante, lam_visitante, linha):
    """P(total de gols do jogo > linha). Soma de duas Poisson
    independentes e uma Poisson so (lambda_m + lambda_v) -- por isso e
    uma sobrevivencia univariada direta, sem precisar de grade 2D."""
    return float(poisson.sf(math.floor(linha), lam_mandante + lam_visitante))


def prob_time(lam_time, linha):
    """P(esse time especifico marca > linha gols), sobrevivencia Poisson
    direta de um lado so -- ver CONTEXTO.md: total combinado nao bateu a
    baseline no backtest, por time pode carregar mais sinal (a diferenca
    de ataque/defesa entre times fica diluida na soma dos dois lados)."""
    return float(poisson.sf(math.floor(linha), lam_time))


def prob_ambos_marcam(lam_mandante, lam_visitante):
    """P(mandante marca >=1 E visitante marca >=1), sob independencia --
    sem a correcao de correlacao do Dixon-Coles completo, ver aviso no
    topo do arquivo."""
    return float((1 - math.exp(-lam_mandante)) * (1 - math.exp(-lam_visitante)))


# ---------------------------------------------------------------------------
# Backtest: split cronologico, MLE so no treino, mede calibracao no teste
# contra uma baseline ingenua (media da liga, sem ajuste por time) -- mesmo
# padrao de prova usado pro shrinkage em backtest.py.
# ---------------------------------------------------------------------------

LINHAS_BACKTEST = [0.5, 1.5, 2.5, 3.5]  # total combinado -- nao bateu a baseline, ver docstring do modulo
LINHAS_BACKTEST_TIME = [0.5, 1.5, 2.5]  # gols por time (mandante e visitante avaliados separado)


def _split_cronologico(d, frac_treino=0.75):
    corte = int(len(d) * frac_treino)
    return d.iloc[:corte].reset_index(drop=True), d.iloc[corte:].reset_index(drop=True)


def backtest(campeonato_display, half_life_dias=365, lambda_reg_lista=(0, 5, 10, 20, 40, 80, 150, 300),
             metrica="time"):
    """metrica='time': avalia gols do mandante e do visitante separados
    (cada time contra a baseline do seu proprio lado). metrica='total':
    avalia a soma dos dois -- NAO bateu a baseline em nenhum lambda_reg
    testado (ver docstring do modulo), mantido so pra comparacao/repeticao
    do teste, nao e o caminho recomendado."""
    d = _carregar_partidas(campeonato_display)
    if len(d) < 80:
        print(f"{campeonato_display}: amostra pequena demais pra backtest ({len(d)} jogos, minimo 80)")
        return
    treino, teste = _split_cronologico(d)
    print(f"=== {campeonato_display}: {len(treino)} treino, {len(teste)} teste (split cronologico), "
          f"half_life={half_life_dias}d fixo, metrica={metrica} ===\n")

    media_m = treino["gols_mandante"].mean()
    media_v = treino["gols_visitante"].mean()
    print(f"baseline ingenua: lambda_mandante={media_m:.2f} lambda_visitante={media_v:.2f} (sem ajuste por time)\n")

    melhor = None
    for lam_reg in lambda_reg_lista:
        modelo = ajustar_modelo(campeonato_display, partidas=treino, half_life_dias=half_life_dias,
                                 data_referencia=treino["data"].max(), lambda_reg=lam_reg)
        erros_modelo, erros_base, pulados = [], [], 0
        pontos_calibracao = []
        for _, jogo in teste.iterrows():
            lam_m, lam_v = prever_jogo(modelo, jogo["mandante"], jogo["visitante"])
            if lam_m is None:
                pulados += 1
                continue
            if metrica == "total":
                total_real = jogo["gols_mandante"] + jogo["gols_visitante"]
                for linha in LINHAS_BACKTEST:
                    p_modelo = prob_totais(lam_m, lam_v, linha)
                    p_base = prob_totais(media_m, media_v, linha)
                    y = 1.0 if total_real > linha else 0.0
                    erros_modelo.append((p_modelo - y) ** 2)
                    erros_base.append((p_base - y) ** 2)
                    pontos_calibracao.append((p_modelo, y))
            else:
                for lam_time, media_time, gols_reais, linhas in [
                    (lam_m, media_m, jogo["gols_mandante"], LINHAS_BACKTEST_TIME),
                    (lam_v, media_v, jogo["gols_visitante"], LINHAS_BACKTEST_TIME),
                ]:
                    for linha in linhas:
                        p_modelo = prob_time(lam_time, linha)
                        p_base = prob_time(media_time, linha)
                        y = 1.0 if gols_reais > linha else 0.0
                        erros_modelo.append((p_modelo - y) ** 2)
                        erros_base.append((p_base - y) ** 2)
                        pontos_calibracao.append((p_modelo, y))
        if not erros_modelo:
            print(f"lambda_reg={lam_reg:>5}  sem pontos de teste utilizaveis")
            continue
        mse_modelo = sum(erros_modelo) / len(erros_modelo)
        mse_base = sum(erros_base) / len(erros_base)
        reducao = (1 - mse_modelo / mse_base) * 100 if mse_base else 0.0
        print(f"lambda_reg={lam_reg:>5}  MSE modelo={mse_modelo:.4f}  MSE baseline={mse_base:.4f}  "
              f"reducao={reducao:+.1f}%  ({pulados} jogos pulados, time novo no teste)")
        if melhor is None or mse_modelo < melhor[1]:
            melhor = (lam_reg, mse_modelo, pontos_calibracao)

    if melhor is None:
        return
    lam_reg, _, pontos = melhor
    print(f"\n--- calibracao (melhor lambda_reg={lam_reg}): P prevista media x frequencia real, por faixa ---")
    cal = pd.DataFrame(pontos, columns=["p_hat", "y"])
    cal["faixa"] = pd.cut(cal["p_hat"], bins=[0, .2, .4, .5, .6, .8, 1.0])
    tab = cal.groupby("faixa", observed=True).agg(n=("p_hat", "size"), p_hat_medio=("p_hat", "mean"),
                                                    freq_real=("y", "mean"))
    print(tab.to_string(float_format=lambda x: f"{x:.3f}"))
    print("\nAVISO: MSE (Brier score) mais baixo = melhor. Comparar sempre contra a baseline ingenua, "
          "nunca so olhar o numero do modelo isolado -- a pergunta certa e 'o ajuste por time ajuda', "
          "nao 'o modelo acerta muito'.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--campeonato", required=True, choices=sorted(CAMPEONATO_DISPLAY))
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--metrica", default="time", choices=["time", "total"])
    a = ap.parse_args()

    nome = CAMPEONATO_DISPLAY[a.campeonato]
    if a.backtest:
        backtest(nome, metrica=a.metrica)
    else:
        m = ajustar_modelo(nome)
        print(f"{nome}: {m['n_jogos']} jogos, {len(m['times'])} times, home={m['home']:+.3f}\n")
        linhas = sorted(m["times"], key=lambda t: m["ataque"][t], reverse=True)
        print("=== top 10 ataque ===")
        for t in linhas[:10]:
            print(f"  {t:<30} ataque={m['ataque'][t]:+.3f}  defesa={m['defesa'][t]:+.3f}")
        print("\n=== bottom 10 defesa (defesa alta = sofre mais gol) ===")
        for t in sorted(m["times"], key=lambda t: m["defesa"][t], reverse=True)[:10]:
            print(f"  {t:<30} ataque={m['ataque'][t]:+.3f}  defesa={m['defesa'][t]:+.3f}")
