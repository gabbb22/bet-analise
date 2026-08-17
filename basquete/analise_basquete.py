"""
Consultas e varredura de mercado pra WNBA, em cima dos CSVs gerados pelo
scraper_basquete.py. Pipeline separado do futebol (analise.py) porque o
schema e os mercados sao diferentes -- ver CONTEXTO.md, secao "Basquete
(WNBA) -- metodologia".

METODOLOGIA NOVA, CRIADA EM 02/08/2026, AINDA NAO VALIDADA. Nenhum backtest
foi rodado ainda (equivalente ao que foi feito pro futebol -- treino/teste
em rodadas separadas, comparacao com ingenuo). Tratar todo achado daqui como
direcional, nunca como confirmado, ate isso ser feito.

Uso:
    python analise_basquete.py rating                    # forca ofensiva/defensiva de todo time
    python analise_basquete.py jogo "Time A" "Time B"     # estimativa de placar A(casa) x B(fora)
    python analise_basquete.py momento "Time"             # ultimos 5 jogos, classificado em 5 niveis
    python analise_basquete.py confronto "Time A" "Time B" # ultimos confrontos diretos
"""

import argparse
import math
import sys

import pandas as pd

DIR = "basquete/wnba/data"  # so WNBA por enquanto -- quando NBA entrar, isso precisa virar parametro

MERCADOS_MOMENTO_BQ = {
    "pontos": "pontos",
    "rebotes": "rebotes",
    "assistencias": "assistencias",
    "roubos": "roubos",
    "tocos": "tocos",
}
LINHAS_MOMENTO_BQ = [70, 75, 80, 85, 90, 95, 100, 105]  # pontos de time por jogo

CATEGORIAS_MOMENTO = [
    (1.00, "sinal claro"),
    (0.80, "sinal forte"),
    (0.60, "alerta"),
    (0.40, "ruido"),
    (0.20, "sinal fraco"),
]
_ORDEM_CATEGORIA = {nome: i for i, (_, nome) in enumerate(CATEGORIAS_MOMENTO)}
MIN_JOGOS_CLASSIFICACAO = 3

# Amostra minima "validada" pra WNBA -- temporada inteira e so ~40-44 jogos
# por time, entao o criterio de 40 do futebol e inatingivel na pratica.
# Provisorio ate ter dado real pra calibrar (ver CONTEXTO.md).
AMOSTRA_MINIMA_BQ = 15


def _categoria_momento(acertos, total):
    pct = acertos / total if total else 0
    for corte, nome in CATEGORIAS_MOMENTO:
        if pct >= corte - 1e-9:
            return nome
    return None


def carregar(nome):
    try:
        return pd.read_csv(f"{DIR}/{nome}")
    except FileNotFoundError:
        sys.exit(f"Arquivo {DIR}/{nome} nao existe. Rode o scraper_basquete.py primeiro.")


def partidas():
    p = carregar("partidas_bq.csv")
    p["data"] = pd.to_datetime(p["data_utc"], unit="s", errors="coerce")
    return p


def devig_2way(o_mais, o_menos):
    """Mercados de basquete (handicap, total, prop de jogador) sao todos
    2 vias -- mais simples de devigar que o 3-vias do futebol (sem 'exato')."""
    im, ie = 1 / o_mais, 1 / o_menos
    ov = im + ie
    return im / ov, ie / ov, ov


def rating_times():
    """Rating de ataque/defesa por time, separado por mando -- media de
    pontos vs a media da liga naquele mando. Metodo aditivo simples (tipo
    SRS), nao e Elo nem regressao -- primeira versao, documentar limitacao.
    """
    p = partidas()
    liga_casa = p["pontos_mandante"].mean()
    liga_fora = p["pontos_visitante"].mean()

    times = sorted(set(p["mandante"]) | set(p["visitante"]))
    linhas = []
    for time in times:
        casa = p[p["mandante"] == time]
        fora = p[p["visitante"] == time]
        n_casa, n_fora = len(casa), len(fora)
        if n_casa == 0 or n_fora == 0:
            continue
        ataque_casa = casa["pontos_mandante"].mean() - liga_casa
        defesa_casa = casa["pontos_visitante"].mean() - liga_fora  # >0 = defesa fraca em casa
        ataque_fora = fora["pontos_visitante"].mean() - liga_fora
        defesa_fora = fora["pontos_mandante"].mean() - liga_casa  # >0 = defesa fraca fora
        linhas.append({
            "time": time, "n_casa": n_casa, "n_fora": n_fora,
            "ataque_casa": round(ataque_casa, 1), "defesa_casa": round(defesa_casa, 1),
            "ataque_fora": round(ataque_fora, 1), "defesa_fora": round(defesa_fora, 1),
            "forca_geral": round(ataque_casa - defesa_casa + ataque_fora - defesa_fora, 1),
        })
    df = pd.DataFrame(linhas).sort_values("forca_geral", ascending=False)
    return df, liga_casa, liga_fora


def mostrar_rating():
    df, liga_casa, liga_fora = rating_times()
    print(f"Media liga -- mandante: {liga_casa:.1f} pts | visitante: {liga_fora:.1f} pts\n")
    print(df.to_string(index=False))
    print("\nAVISO: rating aditivo simples (ataque/defesa vs media da liga), nao "
          "e modelo validado -- ver CONTEXTO.md, secao Basquete.")


def residuos_modelo(df, liga_casa, liga_fora):
    """Roda o rating contra todo jogo historico da liga e mede o quanto o
    placar real destoa da previsao (residuo = real - previsto). O
    desvio-padrao desses residuos vira o sigma usado pra transformar a
    estimativa de pontos em probabilidade (assumindo margem e total ~
    normais, razoavel pra basquete -- muitas posses por jogo, diferente do
    escanteio/gol que sao contagens baixas tipo Poisson).

    Limitacao registrada: o rating de cada time usa a temporada inteira
    (incluindo o proprio jogo sendo avaliado), nao e leave-one-out de
    verdade. Sigma pode estar levemente subestimado por causa disso -- mesmo
    tipo de ressalva ja registrada pro k do escanteio de futebol.
    """
    p = partidas()
    idx = df.set_index("time")
    residuos_margem, residuos_total = [], []
    for _, jogo in p.iterrows():
        m, v = jogo["mandante"], jogo["visitante"]
        if m not in idx.index or v not in idx.index:
            continue
        prev_m = liga_casa + idx.loc[m, "ataque_casa"] + idx.loc[v, "defesa_fora"]
        prev_v = liga_fora + idx.loc[v, "ataque_fora"] + idx.loc[m, "defesa_casa"]
        real_m, real_v = jogo["pontos_mandante"], jogo["pontos_visitante"]
        residuos_margem.append((real_m - real_v) - (prev_m - prev_v))
        residuos_total.append((real_m + real_v) - (prev_m + prev_v))
    sigma_margem = pd.Series(residuos_margem).std()
    sigma_total = pd.Series(residuos_total).std()
    return sigma_margem, sigma_total, len(residuos_margem)


def prob_normal_maior(linha, media, sigma):
    """P(X > linha) assumindo X ~ Normal(media, sigma)."""
    z = (linha - media) / sigma
    return 1 - 0.5 * (1 + math.erf(z / math.sqrt(2)))


def avaliar_handicap_bq(nome, nome_mandante, nome_visitante, media_margem_m_menos_v,
                         sigma_margem, linha_mandante, o_mandante, o_visitante):
    """media_margem_m_menos_v = pontos(mandante) - pontos(visitante) esperado.
    linha_mandante e a linha do mandante no handicap bet365 (ex: se o print
    mostra 'Mandante -9.5', passar linha_mandante=-9.5). Mandante cobre
    quando margem_real > -linha_mandante... equivalente a
    (margem_m_menos_v + linha_mandante) > 0, ou seja avaliamos
    P(margem > -linha_mandante).
    """
    fair_m, fair_v, ov = devig_2way(o_mandante, o_visitante)
    p_mandante_cobre = prob_normal_maior(-linha_mandante, media_margem_m_menos_v, sigma_margem)
    p_visitante_cobre = 1 - p_mandante_cobre
    for label, p_real, p_fair, odd in [
            (f"{nome_mandante} cobre ({linha_mandante:+.1f})", p_mandante_cobre, fair_m, o_mandante),
            (f"{nome_visitante} cobre ({-linha_mandante:+.1f})", p_visitante_cobre, fair_v, o_visitante)]:
        gap = (p_real - p_fair) * 100
        marca = " <---" if abs(gap) >= 5 else ""
        print(f"  {nome} handicap -- {label}: modelo={p_real*100:.1f}% "
              f"justo={p_fair*100:.1f}% gap={gap:+.1f}pp odd={odd}{marca}")


def avaliar_total_bq(nome, media_total, sigma_total, linha, o_mais, o_menos):
    fair_mais, fair_menos, ov = devig_2way(o_mais, o_menos)
    p_mais = prob_normal_maior(linha, media_total, sigma_total)
    p_menos = 1 - p_mais
    for label, p_real, p_fair, odd in [("MAIS", p_mais, fair_mais, o_mais), ("MENOS", p_menos, fair_menos, o_menos)]:
        gap = (p_real - p_fair) * 100
        marca = " <---" if abs(gap) >= 5 else ""
        print(f"  {nome} total {linha} {label}: modelo={p_real*100:.1f}% "
              f"justo={p_fair*100:.1f}% gap={gap:+.1f}pp odd={odd}{marca}")


def estimar_jogo(mandante, visitante):
    df, liga_casa, liga_fora = rating_times()
    linha_m = df[df["time"] == mandante]
    linha_v = df[df["time"] == visitante]
    if linha_m.empty:
        sys.exit(f"Time mandante '{mandante}' nao encontrado. Times disponiveis: {sorted(df['time'])}")
    if linha_v.empty:
        sys.exit(f"Time visitante '{visitante}' nao encontrado. Times disponiveis: {sorted(df['time'])}")
    m, v = linha_m.iloc[0], linha_v.iloc[0]

    est_mandante = liga_casa + m["ataque_casa"] + v["defesa_fora"]
    est_visitante = liga_fora + v["ataque_fora"] + m["defesa_casa"]
    sigma_margem, sigma_total, n_residuos = residuos_modelo(df, liga_casa, liga_fora)

    print(f"=== Estimativa {mandante} (casa) x {visitante} (fora) ===\n")
    print(f"{mandante}: n_casa={m['n_casa']}, ataque_casa={m['ataque_casa']:+.1f}, defesa_casa={m['defesa_casa']:+.1f}")
    print(f"{visitante}: n_fora={v['n_fora']}, ataque_fora={v['ataque_fora']:+.1f}, defesa_fora={v['defesa_fora']:+.1f}")
    print()
    print(f"Pontos estimados {mandante}: {est_mandante:.1f}")
    print(f"Pontos estimados {visitante}: {est_visitante:.1f}")
    print(f"Total estimado: {est_mandante + est_visitante:.1f}  (sigma={sigma_total:.1f}, n={n_residuos} jogos)")
    print(f"Margem estimada ({mandante} - {visitante}): {est_mandante - est_visitante:+.1f}  (sigma={sigma_margem:.1f})")

    n_min = min(m["n_casa"], v["n_fora"])
    if n_min < AMOSTRA_MINIMA_BQ:
        print(f"\nAVISO: amostra minima entre os dois times e {n_min} jogos, abaixo do "
              f"piso provisorio de {AMOSTRA_MINIMA_BQ}. Nao tratar como validado.")
    print("\nAVISO GERAL: metodologia nova (02/08/2026), nunca testada fora da amostra. "
          "Sigma vem de residuo com leve leakage (rating usa a temporada toda, "
          "nao e leave-one-out de verdade) -- ver CONTEXTO.md.")
    return est_mandante, est_visitante, sigma_margem, sigma_total


def _resolver_time(nomes_disponiveis, nome_time):
    if nome_time in nomes_disponiveis:
        return nome_time
    bate = [t for t in nomes_disponiveis if nome_time.lower() in str(t).lower()]
    if not bate:
        sys.exit(f"Nenhum time encontrado com '{nome_time}'.")
    if len(bate) > 1:
        sys.exit("Varios times batem com esse nome: " + ", ".join(sorted(bate)) + "\nSeja mais especifico.")
    return bate[0]


def _linhas_destaque_bq(jogos_jogador, nome_time):
    """Frequencia de linhas de time (pontos/rebotes/assistencias/roubos/tocos)
    batidas nos ultimos jogos -- soma dos titulares+banco por jogo, comparado
    contra uma escada fixa de linhas. Equivalente ao momento() do futebol.
    """
    destaques = []
    for coluna, nome_mercado in MERCADOS_MOMENTO_BQ.items():
        por_jogo = jogos_jogador.groupby("jogo_id")[coluna].sum()
        total = len(por_jogo)
        if total == 0:
            continue
        linhas = LINHAS_MOMENTO_BQ if coluna == "pontos" else range(0, 50, 2)
        melhor = None
        for linha in linhas:
            acertos = int((por_jogo > linha).sum())
            if acertos >= 1:
                melhor = (linha, acertos)
        if melhor:
            linha, acertos = melhor
            categoria = _categoria_momento(acertos, total)
            if categoria:
                destaques.append((nome_mercado, linha, acertos, total, categoria))
    return destaques


def momento_bq(nome_time, n=5):
    p = partidas()
    times = sorted(set(p["mandante"]) | set(p["visitante"]))
    nome_time = _resolver_time(times, nome_time)

    jogos = p[(p["mandante"] == nome_time) | (p["visitante"] == nome_time)]
    jogos = jogos.sort_values("data", ascending=False).head(n)
    if jogos.empty:
        sys.exit(f"Nenhum jogo encontrado para {nome_time}.")
    if len(jogos) < n:
        print(f"Aviso: so ha {len(jogos)} jogo(s) de {nome_time} na base (pedido: {n}).\n")

    print(f"=== Ultimos {len(jogos)} jogos de {nome_time} ===\n")
    cols_show = ["data", "campeonato", "mandante", "visitante", "pontos_mandante", "pontos_visitante"]
    print(jogos[cols_show].to_string(index=False))
    print()

    jj = carregar("jogador_jogo_bq.csv")
    jj_time = jj[(jj["jogo_id"].isin(jogos["jogo_id"])) & (jj["time"] == nome_time)]

    destaques = _linhas_destaque_bq(jj_time, nome_time)
    print(f"=== Classificacao de momento ({len(jogos)} ultimos jogos) ===\n")
    if not destaques:
        print("  Nenhum padrao encontrado.")
    else:
        for mercado, linha, acertos, total, categoria in sorted(
                destaques, key=lambda x: (_ORDEM_CATEGORIA[x[4]], -x[2])):
            print(f"  [{categoria.upper()}] {nome_time}: {acertos}/{total} dos ultimos jogos, "
                  f"mais de {linha} {mercado} (time, somando titulares+banco)")

    print("\nAVISO: sinal primario nao testado fora da amostra ainda (mesma logica do "
          "futebol, mas sem historico de validacao pra basquete). Ver CONTEXTO.md.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["rating", "jogo", "momento", "confronto"])
    ap.add_argument("alvo", nargs="?", default="")
    ap.add_argument("alvo2", nargs="?", default="")
    ap.add_argument("--n", type=int, default=None)
    a = ap.parse_args()

    if a.comando == "rating":
        mostrar_rating()
    elif a.comando == "jogo":
        if not a.alvo or not a.alvo2:
            sys.exit('Uso: python analise_basquete.py jogo "Time Mandante" "Time Visitante"')
        estimar_jogo(a.alvo, a.alvo2)
    elif a.comando == "momento":
        momento_bq(a.alvo, a.n or 5)
    elif a.comando == "confronto":
        sys.exit("Ainda nao implementado -- usar momento() nos dois times por enquanto.")
