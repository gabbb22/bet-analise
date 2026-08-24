# -*- coding: utf-8 -*-
"""
Backtest de calibracao -- testa se a frequencia historica bruta (o "p_hat"
que alimenta toda varredura em varredura.py) e um estimador estavel fora da
amostra, ANTES de comparar com qualquer odd de mercado -- e ajusta um fator
de shrinkage (encolhimento na direcao da media da populacao) pra corrigir a
regressao a media que o backtest encontrou.

Contexto (ver CONTEXTO.md, "Diagnostico dia 3", 03/08/2026): depois de 38
bilhetes reais com calibracao ruim em toda faixa de probabilidade, o
backtest (primeira rodada, so p_hat bruto) achou desvio-padrao de z-score
1,155 (esperado 1,0 sob so ruido binomial) e um padrao claro de regressao a
media nas faixas extremas -- p_hat muito alto ou muito baixo prevê um p_real
mais proximo da media da populacao do que o p_hat bruto sugere. Isso e
esperado estatisticamente (efeito Stein / encolhimento bayesiano): qualquer
estimador que usa so a media da propria amostra, sem informacao da
populacao, superestima os casos extremos.

Metodo de shrinkage: p_ajustado = (k + p0*m) / (n + m), onde p0 e a taxa
media da populacao (todos os times, mesmo mercado+linha) e m e um "peso" em
unidades de jogos-equivalentes -- quanto maior m, mais o estimador do time
e puxado pra p0. m e ajustado por mercado (estatistica+periodo) via busca em
grade, minimizando erro quadratico contra p_real fora da amostra.

Validacao: o m e ajustado numa divisao cronologica (1a metade -> 2a metade)
e conferido numa divisao intercalada independente (jogos pares -> impares)
-- se os dois modos derem m parecido, e sinal de que o ajuste captura algo
real do mercado, nao ruido de uma divisao especifica.

Uso: python backtest.py
Gera data/backtest_calibracao.csv e data/backtest_shrinkage.csv, imprime o
relatorio agregado (bruto e apos shrinkage).
"""
import numpy as np
import pandas as pd

N_MINIMO = 40  # cada metade (treino/teste) fica com >=20

MERCADOS = [
    ("Corner kicks", "1ST"), ("Corner kicks", "2ND"), ("Corner kicks", "ALL"),
    ("Yellow cards", "1ST"), ("Yellow cards", "2ND"), ("Yellow cards", "ALL"),
    ("Total shots", "1ST"), ("Total shots", "ALL"),
    ("Shots on target", "1ST"), ("Shots on target", "ALL"),
    ("Fouls", "ALL"),
    ("Offsides", "ALL"),
    ("Goalkeeper saves", "ALL"),
]

M_GRID = [0, 3, 5, 8, 12, 18, 25, 35, 50, 75, 100, 150, 250]


def carregar():
    p = pd.read_csv("futebol/data/partidas.csv")
    tj = pd.read_csv("futebol/data/time_jogo.csv")
    p["data_utc"] = pd.to_datetime(p["data_utc"], unit="s")
    return p, tj


def rodar(p, tj, modo="cronologico"):
    """modo='cronologico': treino = 1a metade do historico, teste = 2a metade.
    modo='intercalado': treino = jogos de indice par, teste = jogos de indice
    impar (apos ordenar por data) -- divisao independente pra validar se o m
    ajustado no modo cronologico nao e artefato de uma divisao especifica."""
    linhas = []
    for estatistica, periodo in MERCADOS:
        d = tj[(tj["estatistica"] == estatistica) & (tj["periodo"] == periodo)].copy()
        d["mandante"] = pd.to_numeric(d["mandante"], errors="coerce")
        d["visitante"] = pd.to_numeric(d["visitante"], errors="coerce")
        d = d.merge(p[["jogo_id", "mandante", "visitante", "data_utc"]], on="jogo_id", suffixes=("_val", "_time"))
        if d.empty:
            continue

        valores = pd.concat([d["mandante_val"], d["visitante_val"]]).dropna()
        if len(valores) < 200:
            continue
        lo, hi = int(np.floor(valores.quantile(0.10))), int(np.ceil(valores.quantile(0.90)))
        candidatas = list(range(max(lo, 0), max(hi, lo + 1)))
        if not candidatas:
            continue

        for lado, col_time, col_val in [("mandante", "mandante_time", "mandante_val"),
                                          ("visitante", "visitante_time", "visitante_val")]:
            for time, grupo in d.groupby(col_time):
                g = grupo[[col_val, "data_utc"]].dropna().sort_values("data_utc").reset_index(drop=True)
                n = len(g)
                if n < N_MINIMO:
                    continue
                if modo == "cronologico":
                    meio = n // 2
                    treino, teste = g.iloc[:meio], g.iloc[meio:]
                elif modo == "intercalado":
                    treino, teste = g.iloc[::2], g.iloc[1::2]
                else:  # "fold3": teste = todo indice %3==2, treino = resto -- particao numa fase diferente
                    idx = np.arange(n)
                    treino, teste = g.iloc[idx % 3 != 2], g.iloc[idx % 3 == 2]
                n_tr, n_te = len(treino), len(teste)
                if n_tr < 10 or n_te < 10:
                    continue
                for linha in candidatas:
                    k_tr = int((treino[col_val] > linha).sum())
                    k_te = int((teste[col_val] > linha).sum())
                    p_hat, p_real = k_tr / n_tr, k_te / n_te
                    p_pool = (k_tr + k_te) / (n_tr + n_te)
                    se = (p_pool * (1 - p_pool) * (1 / n_tr + 1 / n_te)) ** 0.5 if 0 < p_pool < 1 else None
                    z = (p_hat - p_real) / se if se else np.nan
                    linhas.append({
                        "estatistica": estatistica, "periodo": periodo, "time": time, "lado": lado,
                        "linha": linha, "n_treino": n_tr, "n_teste": n_te, "k_treino": k_tr, "k_teste": k_te,
                        "p_hat": p_hat, "p_real": p_real, "z": z,
                    })
    return pd.DataFrame(linhas)


def relatorio_bruto(res):
    r = res.dropna(subset=["z"])
    print(f"Total de combinacoes testadas (time x mercado x linha): {len(r)}\n")
    print("=== distribuicao agregada do z-score (p_hat vs p_real, corrigido por erro binomial) ===")
    print(f"  media do z:        {r['z'].mean():+.3f}  (esperado ~0 se nao houver vies sistematico)")
    print(f"  desvio-padrao do z: {r['z'].std():.3f}  (esperado ~1.0 se o unico erro for ruido de amostra)")
    print(f"  |z|>=2.0: {(r['z'].abs() >= 2.0).mean()*100:.1f}%  (esperado ~4.5% sob a nula)")


def shrink(k, n, p0, m):
    return (k + p0 * m) / (n + m)


def ajustar_shrinkage(res):
    """Busca em grade o m que minimiza erro quadratico medio contra p_real,
    por mercado (estatistica+periodo). p0 = taxa pooled de TREINO de todos os
    times pra aquele mercado+linha (pequeno vazamento por incluir o proprio
    time na media populacional, mas com dezenas de times por pool o peso
    disso e desprezivel)."""
    res = res.copy()
    p0_tab = res.groupby(["estatistica", "periodo", "linha"]).apply(
        lambda g: g["k_treino"].sum() / g["n_treino"].sum(), include_groups=False
    ).rename("p0")
    res = res.join(p0_tab, on=["estatistica", "periodo", "linha"])

    linhas_m = []
    for (estatistica, periodo), grupo in res.groupby(["estatistica", "periodo"]):
        erros = {}
        for m in M_GRID:
            p_est = grupo["p_hat"] if m == 0 else shrink(grupo["k_treino"], grupo["n_treino"], grupo["p0"], m)
            erros[m] = float(((p_est - grupo["p_real"]) ** 2).mean())
        m_otimo = min(erros, key=erros.get)
        linhas_m.append({
            "estatistica": estatistica, "periodo": periodo, "n": len(grupo),
            "mse_bruto": erros[0], "m_otimo": m_otimo, "mse_shrunk": erros[m_otimo],
            "reducao_pct": (1 - erros[m_otimo] / erros[0]) * 100 if erros[0] > 0 else 0.0,
        })
    return pd.DataFrame(linhas_m).sort_values("reducao_pct", ascending=False), res


def validar_m_fixo(res, m_fixo):
    """Valida o m JA DECIDIDO (dict estatistica,periodo -> m, o mesmo que foi
    pra M_SHRINKAGE em varredura.py) contra um split NOVO -- nao re-otimiza
    nada aqui, so aplica o valor fixo e mede erro fora da amostra. Isso e o
    teste honesto: os splits cronologico/intercalado foram usados pra
    ESCOLHER o m; esse split (fold3, ver rodar()) nunca participou da
    escolha, entao mede se o m escolhido generaliza pra dado que ele nunca
    viu."""
    res = res.copy()
    p0_tab = res.groupby(["estatistica", "periodo", "linha"]).apply(
        lambda g: g["k_treino"].sum() / g["n_treino"].sum(), include_groups=False
    ).rename("p0")
    res = res.join(p0_tab, on=["estatistica", "periodo", "linha"])

    linhas_r = []
    for (estatistica, periodo), grupo in res.groupby(["estatistica", "periodo"]):
        m = m_fixo.get((estatistica, periodo), 0)
        p_shrunk = grupo["p_hat"] if m == 0 else shrink(grupo["k_treino"], grupo["n_treino"], grupo["p0"], m)
        mse_bruto = float(((grupo["p_hat"] - grupo["p_real"]) ** 2).mean())
        mse_shrunk = float(((p_shrunk - grupo["p_real"]) ** 2).mean())
        mae_bruto = float((grupo["p_hat"] - grupo["p_real"]).abs().mean())
        mae_shrunk = float((p_shrunk - grupo["p_real"]).abs().mean())
        linhas_r.append({
            "estatistica": estatistica, "periodo": periodo, "n": len(grupo), "m_usado": m,
            "mse_bruto": mse_bruto, "mse_shrunk": mse_shrunk,
            "reducao_mse_pct": (1 - mse_shrunk / mse_bruto) * 100 if mse_bruto > 0 else 0.0,
            "mae_bruto": mae_bruto, "mae_shrunk": mae_shrunk,
        })
    res["p_shrunk"] = res.apply(
        lambda row: row["p_hat"] if m_fixo.get((row["estatistica"], row["periodo"]), 0) == 0
        else shrink(row["k_treino"], row["n_treino"], row["p0"], m_fixo.get((row["estatistica"], row["periodo"]), 0)),
        axis=1,
    )
    return pd.DataFrame(linhas_r).sort_values("reducao_mse_pct", ascending=False), res


def validar_contra_bilhetes_reais(p, tj):
    """Valida M_SHRINKAGE contra os bilhetes REAIS de verdade apostados
    (log_apostas.csv), nao contra split sintetico de partidas.csv como
    rodar()/validar_m_fixo() fazem acima. Pergunta diferente e mais direta
    (pedido do Gabriel, 24/08/2026, ver CONTEXTO.md "Melhoria de
    calibracao"): a probabilidade ENCOLHIDA que foi de fato usada na hora
    de decidir cada bilhete (prob_real_pct, ja gravada no log) prevê melhor
    o resultado real do que a frequencia BRUTA (sem encolher) teria
    previsto?

    So entram mercados onde o shrinkage e de fato aplicado ao vivo hoje --
    "Escanteio" (periodo ALL, m=25) e "Escanteio 1T" (periodo 1ST, m=35).
    "Escanteio 1T combinado" fica de fora: usa serie_combinada(), que NUNCA
    recebe shrinkage no codigo ao vivo (avaliar_2way e chamado sem
    estatistica/periodo/p0_mais pra esse mercado -- ver varredura_auto.py) --
    incluir aqui testaria uma coisa que o sistema nao faz de verdade.

    BRUTO e recalculado HOJE com a base historica atual (um pouco maior que
    a que existia no momento de cada bilhete -- pequeno lookahead, mas
    aproximacao razoavel pra essa checagem, nao um backtest formal como
    rodar()). O mando (mandante/visitante) de cada bilhete e derivado da
    ordem no campo `confronto` ("Mandante x Visitante", convencao usada em
    todo o projeto), nao de uma nova consulta a partidas.csv."""
    import sys
    sys.path.insert(0, ".")
    from _shared.varredura import M_SHRINKAGE, shrink as shrink_v, p0_populacao

    MAPA_PERIODO = {"Escanteio": "ALL", "Escanteio 1T": "1ST"}

    log = pd.read_csv("futebol/data/log_apostas.csv")
    log = log[(log["tipo"] == "real") & (log["resultado"].isin(["ganhou", "perdeu"]))]
    log = log[log["mercado"].isin(MAPA_PERIODO)].copy()

    linhas = []
    for _, row in log.iterrows():
        periodo = MAPA_PERIODO[row["mercado"]]
        m = M_SHRINKAGE.get(("Corner kicks", periodo), 0)
        if " x " not in str(row["confronto"]):
            continue
        mandante_nome, visitante_nome = row["confronto"].split(" x ", 1)
        time_alvo = str(row["time_alvo"]).strip()
        if time_alvo == mandante_nome.strip():
            lado = "mandante"
        elif time_alvo == visitante_nome.strip():
            lado = "visitante"
        else:
            continue  # nome nao bate exato (ex: variacao de grafia) -- pula, nao adivinha

        d = tj[(tj["estatistica"] == "Corner kicks") & (tj["periodo"] == periodo)].copy()
        d["mandante_v"] = pd.to_numeric(d["mandante"], errors="coerce")
        d["visitante_v"] = pd.to_numeric(d["visitante"], errors="coerce")
        d = d.merge(p[["jogo_id", "mandante", "visitante", "campeonato"]], on="jogo_id", suffixes=("", "_time"))
        d = d[d["campeonato"] == row["campeonato"]]
        col_time = "mandante_time" if lado == "mandante" else "visitante_time"
        col_val = "mandante_v" if lado == "mandante" else "visitante_v"
        serie_time = d[d[col_time] == time_alvo][col_val].dropna()
        n = len(serie_time)
        if n == 0:
            continue

        linha = float(row["linha"])
        k_mais = int((serie_time > linha).sum())
        p_bruto_mais = k_mais / n
        p0_mais, _ = p0_populacao(tj, p, "Corner kicks", periodo, linha)
        p_shrunk_mais = shrink_v(k_mais, n, p0_mais, m) if (m > 0 and p0_mais is not None) else p_bruto_mais

        lado_apostado = row["lado"]
        p_bruto = p_bruto_mais if lado_apostado == "mais" else (1 - p_bruto_mais)
        p_shrunk = p_shrunk_mais if lado_apostado == "mais" else (1 - p_shrunk_mais)
        ganhou = 1 if row["resultado"] == "ganhou" else 0

        linhas.append({
            "id": row["id"], "mercado": row["mercado"], "confronto": row["confronto"],
            "time_alvo": time_alvo, "linha": linha, "lado": lado_apostado, "n_hoje": n,
            "p_bruto": p_bruto, "p_shrunk_recalc": p_shrunk,
            "p_registrado": float(row["prob_real_pct"]) / 100, "ganhou": ganhou,
        })

    return pd.DataFrame(linhas)


def tabela_calibracao_comparada(res):
    res = res.copy()
    res["faixa_bruto"] = pd.cut(res["p_hat"], bins=[0, .2, .4, .5, .6, .8, 1.0])
    bruto = res.groupby("faixa_bruto", observed=True).agg(
        n=("p_hat", "size"), p_hat_medio=("p_hat", "mean"), p_real_medio=("p_real", "mean"),
    )
    res["faixa_shrunk"] = pd.cut(res["p_shrunk"], bins=[0, .2, .4, .5, .6, .8, 1.0])
    shrunk = res.groupby("faixa_shrunk", observed=True).agg(
        n=("p_shrunk", "size"), p_shrunk_medio=("p_shrunk", "mean"), p_real_medio=("p_real", "mean"),
    )
    return bruto, shrunk


if __name__ == "__main__":
    p, tj = carregar()

    print("############## MODO CRONOLOGICO (1a metade -> 2a metade) ##############\n")
    res_cron = rodar(p, tj, modo="cronologico")
    res_cron.to_csv("futebol/data/backtest_calibracao.csv", index=False, encoding="utf-8")
    relatorio_bruto(res_cron)
    tab_m_cron, res_cron_p0 = ajustar_shrinkage(res_cron)
    print("\n=== m otimo por mercado (cronologico) ===")
    print(tab_m_cron.to_string(index=False, float_format=lambda x: f"{x:.4f}"))

    print("\n\n############## MODO INTERCALADO (par -> impar, validacao independente) ##############\n")
    res_int = rodar(p, tj, modo="intercalado")
    relatorio_bruto(res_int)
    tab_m_int, res_int_p0 = ajustar_shrinkage(res_int)
    print("\n=== m otimo por mercado (intercalado) ===")
    print(tab_m_int.to_string(index=False, float_format=lambda x: f"{x:.4f}"))

    print("\n\n############## COMPARACAO: m e estavel entre os dois modos? ##############\n")
    comp = tab_m_cron[["estatistica", "periodo", "m_otimo", "reducao_pct"]].merge(
        tab_m_int[["estatistica", "periodo", "m_otimo", "reducao_pct"]],
        on=["estatistica", "periodo"], suffixes=("_cron", "_int"))
    print(comp.to_string(index=False, float_format=lambda x: f"{x:.2f}"))

    tab_m_cron.to_csv("futebol/data/backtest_shrinkage.csv", index=False, encoding="utf-8")

    print("\n\n############## VALIDACAO FINAL: m JA FIXADO (M_SHRINKAGE) contra split NOVO (fold3) ##############\n")
    print("Esse split (indice%3==2 vira teste) nunca participou da escolha do m -- e o teste honesto de generalizacao.\n")
    import sys
    sys.path.insert(0, ".")
    from _shared.varredura import M_SHRINKAGE

    res_fold3 = rodar(p, tj, modo="fold3")
    relatorio_bruto(res_fold3)
    tab_val, res_fold3_shrunk = validar_m_fixo(res_fold3, M_SHRINKAGE)
    print("\n=== reducao de erro por mercado, m fixo (nao reajustado) vs split fold3 ===")
    print(tab_val.to_string(index=False, float_format=lambda x: f"{x:.4f}"))

    mse_bruto_geral = (tab_val["mse_bruto"] * tab_val["n"]).sum() / tab_val["n"].sum()
    mse_shrunk_geral = (tab_val["mse_shrunk"] * tab_val["n"]).sum() / tab_val["n"].sum()
    print(f"\nMSE geral bruto:   {mse_bruto_geral:.5f}")
    print(f"MSE geral shrunk:  {mse_shrunk_geral:.5f}")
    print(f"Reducao geral:     {(1 - mse_shrunk_geral/mse_bruto_geral)*100:.1f}%")

    print("\n=== calibracao (fold3): p_hat medio x p_real medio (BRUTO) ===")
    tab_bruto, tab_shrunk = tabela_calibracao_comparada(res_fold3_shrunk)
    print(tab_bruto.to_string(float_format=lambda x: f"{x:.3f}"))
    print("\n=== calibracao (fold3): p_shrunk medio x p_real medio (SHRUNK, m fixo) ===")
    print(tab_shrunk.to_string(float_format=lambda x: f"{x:.3f}"))

    print("\n\n############## VALIDACAO CONTRA BILHETES REAIS (log_apostas.csv, 24/08/2026) ##############\n")
    print("Pergunta diferente das secoes acima: a probabilidade ENCOLHIDA que foi de fato usada pra "
          "decidir cada bilhete real preve melhor o resultado do que a frequencia bruta (sem encolher) "
          "teria previsto? So mercados onde o shrinkage e aplicado ao vivo hoje (Escanteio ALL, Escanteio 1T).\n")
    reais = validar_contra_bilhetes_reais(p, tj)
    if reais.empty:
        print("Nenhum bilhete real elegivel (Escanteio/Escanteio 1T, ja resolvido) encontrado.")
    else:
        def brier(col):
            return float(((reais[col] - reais["ganhou"]) ** 2).mean())

        print(f"Bilhetes reais avaliados: {len(reais)}")
        print(f"Brier BRUTO (sem encolher, recalculado hoje):        {brier('p_bruto'):.4f}")
        print(f"Brier SHRUNK recalculado hoje (mesmo m, base atual): {brier('p_shrunk_recalc'):.4f}")
        print(f"Brier REGISTRADO (o que foi usado na hora do bilhete): {brier('p_registrado'):.4f}")
        print(f"Taxa real de acerto: {reais['ganhou'].mean()*100:.1f}%")
        print(f"Probabilidade media BRUTA:       {reais['p_bruto'].mean()*100:.1f}%")
        print(f"Probabilidade media SHRUNK hoje: {reais['p_shrunk_recalc'].mean()*100:.1f}%")
        print(f"Probabilidade media REGISTRADA:  {reais['p_registrado'].mean()*100:.1f}%")
        print("\nAVISO: BRUTO/SHRUNK recalculados com a base historica de HOJE, um pouco maior que a que "
              "existia no momento de cada bilhete -- pequeno lookahead, nao e um backtest formal fora da "
              "amostra como as secoes acima. Serve pra responder 'o shrinkage ajuda nos bilhetes reais', "
              "nao pra recalibrar m com precisao.")
        reais.to_csv("futebol/data/backtest_validacao_bilhetes_reais.csv", index=False, encoding="utf-8")

    res_fold3_shrunk.to_csv("futebol/data/backtest_validacao_shrinkage.csv", index=False, encoding="utf-8")
