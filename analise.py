"""
Consultas prontas em cima dos CSVs gerados pelo scraper.

Uso:
    python analise.py chutes "Pedro"              # ultimos 10 jogos do jogador
    python analise.py escanteios --periodo 1ST    # escanteios por time, 1o tempo
    python analise.py arbitros --min-jogos 8      # media de cartoes por arbitro
    python analise.py cartoes "Nome do Arbitro"   # detalhe de um arbitro
"""

import argparse
import sys

import pandas as pd

DIR = "data"


def carregar(nome):
    try:
        return pd.read_csv(f"{DIR}/{nome}")
    except FileNotFoundError:
        sys.exit(f"Arquivo {DIR}/{nome} nao existe. Rode o scraper.py primeiro.")


def partidas():
    p = carregar("partidas.csv")
    p["data"] = pd.to_datetime(p["data_utc"], unit="s", errors="coerce")
    return p


def chutes(nome, n=10):
    """Chutes do jogador nos ultimos N jogos, com taxa por 90 minutos."""
    jg = carregar("jogador_jogo.csv")
    p = partidas()[["jogo_id", "data", "rodada", "mandante", "visitante"]]

    df = jg[jg["jogador"].str.contains(nome, case=False, na=False)]
    if df.empty:
        sys.exit(f"Nenhum jogador encontrado com '{nome}'.")

    nomes = df["jogador"].unique()
    if len(nomes) > 1:
        print("Varios jogadores batem com esse nome:")
        for x in nomes:
            print("  -", x)
        print("Seja mais especifico.\n")

    df = df.merge(p, on="jogo_id").sort_values("data", ascending=False).head(n)
    df["adversario"] = df.apply(
        lambda r: r["visitante"] if r["lado"] == "mandante" else r["mandante"], axis=1
    )
    df["chutes_p90"] = (df["chutes_total"] / df["minutos"].clip(lower=1) * 90).round(2)

    cols = ["data", "rodada", "adversario", "lado", "minutos",
            "chutes_total", "chutes_no_gol", "chutes_p90", "rating"]
    print(df[cols].to_string(index=False))

    tot_chutes = df["chutes_total"].sum()
    tot_min = df["minutos"].sum()
    print(f"\nTotal: {tot_chutes} chutes em {len(df)} jogos ({tot_min} min)")
    print(f"Media por jogo:      {tot_chutes / len(df):.2f}")
    print(f"Media por 90 min:    {tot_chutes / max(tot_min, 1) * 90:.2f}")
    print(f"No gol por 90 min:   {df['chutes_no_gol'].sum() / max(tot_min, 1) * 90:.2f}")

    # quantas vezes bateu cada linha - isso e o que importa pra prop
    print("\nFrequencia (util pra linha de aposta):")
    for linha in (0.5, 1.5, 2.5, 3.5):
        acertos = (df["chutes_total"] > linha).sum()
        pct = acertos / len(df) * 100
        odd_justa = 100 / pct if pct else float("inf")
        print(f"  mais de {linha}: {acertos}/{len(df)} = {pct:.0f}%  "
              f"(odd justa {odd_justa:.2f})")

    casa = df[df["lado"] == "mandante"]["chutes_total"]
    fora = df[df["lado"] == "visitante"]["chutes_total"]
    if len(casa) and len(fora):
        print(f"\nEm casa: {casa.mean():.2f} chutes/jogo ({len(casa)} jogos)")
        print(f"Fora:    {fora.mean():.2f} chutes/jogo ({len(fora)} jogos)")


def escanteios(periodo="1ST"):
    """Escanteios por time no periodo escolhido (ALL, 1ST, 2ND)."""
    tj = carregar("time_jogo.csv")
    p = partidas()[["jogo_id", "mandante", "visitante"]]

    df = tj[(tj["periodo"] == periodo) &
            (tj["estatistica"].str.contains("Corner", case=False, na=False))]
    if df.empty:
        sys.exit(f"Sem dados de escanteio para o periodo {periodo}. "
                 "Confira se o scraper coletou os periodos.")

    df = df.rename(columns={"mandante": "qtd_casa", "visitante": "qtd_fora"})
    df = df.merge(p, on="jogo_id")

    a = df[["mandante", "qtd_casa"]].rename(columns={"mandante": "time", "qtd_casa": "qtd"})
    b = df[["visitante", "qtd_fora"]].rename(columns={"visitante": "time", "qtd_fora": "qtd"})
    todos = pd.concat([a, b])
    todos["qtd"] = pd.to_numeric(todos["qtd"], errors="coerce")

    r = todos.groupby("time")["qtd"].agg(jogos="count", total="sum", media="mean")
    r["media"] = r["media"].round(2)
    print(f"Escanteios no periodo {periodo}:\n")
    print(r.sort_values("media", ascending=False).to_string())


def arbitros(min_jogos=8):
    """Media de cartoes por jogo de cada arbitro."""
    ev = carregar("eventos.csv")
    p = partidas()

    cartoes = ev[ev["tipo"] == "card"]
    # cartao de comissao tecnica fica de fora por padrao
    cartoes_jog = cartoes[~cartoes["de_banco"].fillna(False).astype(bool)]

    contagem = cartoes_jog.groupby(["jogo_id", "detalhe"]).size().unstack(fill_value=0)
    for col in ("yellow", "red", "yellowRed"):
        if col not in contagem:
            contagem[col] = 0

    df = p[["jogo_id", "arbitro"]].merge(contagem, on="jogo_id", how="left").fillna(0)
    df = df[df["arbitro"].astype(str).str.strip() != ""]

    r = df.groupby("arbitro").agg(
        jogos=("jogo_id", "count"),
        amarelos=("yellow", "sum"),
        vermelhos=("red", "sum"),
        segundo_amarelo=("yellowRed", "sum"),
    )
    r["amarelos_por_jogo"] = (r["amarelos"] / r["jogos"]).round(2)
    r["mediana"] = df.groupby("arbitro")["yellow"].median()
    r = r[r["jogos"] >= min_jogos].sort_values("amarelos_por_jogo", ascending=False)

    print(f"Arbitros com pelo menos {min_jogos} jogos:\n")
    print(r.to_string())
    print("\nAtencao: com menos de ~25 jogos a media e instavel. "
          "Compare com a mediana antes de confiar.")

    sem_arbitro = (p["arbitro"].astype(str).str.strip() == "").sum()
    if sem_arbitro:
        print(f"\n{sem_arbitro} jogo(s) sem arbitro registrado, fora da conta.")


def cartoes_arbitro(nome):
    """Jogo a jogo de um arbitro especifico."""
    ev = carregar("eventos.csv")
    p = partidas()

    alvo = p[p["arbitro"].astype(str).str.contains(nome, case=False, na=False)]
    if alvo.empty:
        sys.exit(f"Nenhum arbitro com '{nome}'.")

    cartoes = ev[(ev["tipo"] == "card") &
                 (~ev["de_banco"].fillna(False).astype(bool))]
    cont = cartoes[cartoes["detalhe"] == "yellow"].groupby("jogo_id").size()

    alvo = alvo.copy()
    alvo["amarelos"] = alvo["jogo_id"].map(cont).fillna(0).astype(int)
    alvo = alvo.sort_values("data")

    cols = ["data", "rodada", "mandante", "visitante", "amarelos"]
    print(alvo[cols].to_string(index=False))
    print(f"\nJogos: {len(alvo)}")
    print(f"Media:   {alvo['amarelos'].mean():.2f}")
    print(f"Mediana: {alvo['amarelos'].median():.1f}")
    print(f"Desvio:  {alvo['amarelos'].std():.2f}")

    print("\nFrequencia por linha:")
    for linha in (3.5, 4.5, 5.5):
        acertos = (alvo["amarelos"] > linha).sum()
        pct = acertos / len(alvo) * 100
        print(f"  mais de {linha}: {acertos}/{len(alvo)} = {pct:.0f}%  "
              f"(odd justa {100 / pct:.2f})" if pct else
              f"  mais de {linha}: 0/{len(alvo)} = 0%")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["chutes", "escanteios", "arbitros", "cartoes"])
    ap.add_argument("alvo", nargs="?", default="")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--periodo", default="1ST", choices=["ALL", "1ST", "2ND"])
    ap.add_argument("--min-jogos", type=int, default=8)
    a = ap.parse_args()

    if a.comando == "chutes":
        chutes(a.alvo, a.n)
    elif a.comando == "escanteios":
        escanteios(a.periodo)
    elif a.comando == "arbitros":
        arbitros(a.min_jogos)
    elif a.comando == "cartoes":
        cartoes_arbitro(a.alvo)
