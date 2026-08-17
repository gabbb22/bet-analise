"""
Consultas prontas em cima dos CSVs gerados pelo scraper.

Uso:
    python analise.py chutes "Pedro"              # ultimos 10 jogos do jogador
    python analise.py ficha "Pedro" --estatistica chutes  # escada de prob. acumulada, historico completo
    python analise.py escanteios --periodo 1ST --campeonato "Brasileirão"  # escanteios por time, 1o tempo
    python analise.py arbitros --min-jogos 8 --campeonato "Brasileirão"   # media de cartoes por arbitro
    python analise.py cartoes "Nome do Arbitro" --campeonato "Brasileirão"  # detalhe de um arbitro
    # --campeonato e obrigatorio nos 3 comandos acima -- nunca misturar campeonato numa media (ver CONTEXTO.md)
    python analise.py momento "Atletico Mineiro"  # ultimos 5 jogos, qualquer campeonato
    python analise.py confronto "Time A" "Time B" # ultimos 5 confrontos diretos entre os dois
    python analise.py saldo                       # resultado do log_apostas.csv
"""

import argparse
import math
import sys

import pandas as pd

DIR = "futebol/data"

# mercados de time escaneados pelo comando "momento" -- todos vem de time_jogo.csv,
# nenhum depende de julgamento do arbitro (ver CONTEXTO.md, tabela de criterio por mercado)
MERCADOS_MOMENTO = {
    "Corner kicks": "escanteios",
    "Yellow cards": "cartoes",
    "Fouls": "faltas",
    "Total shots": "chutes",
    "Shots on target": "chutes no gol",
    "Offsides": "impedimentos",
    "Tackles": "desarmes",
    "Passes": "passes",
    "Goal kicks": "tiros de meta",
}
# Regra do Gabriel (17/08/2026): momento() e a checagem de contra-odd NAO sao
# especificas de escanteio -- valem pra qualquer mercado (e qualquer time,
# Corinthians foi so o exemplo que motivou a regra). MERCADOS_MOMENTO acima
# cobre agora os principais mercados de time do projeto.
LINHAS_MOMENTO_PADRAO = [0, 1, 2, 3, 4, 5, 6]
# Passes/desarmes/tiros de meta vivem numa escala bem diferente de
# escanteio/cartao/falta/chute (dezenas ou centenas por jogo, nao 0-6) --
# usar a faixa padrao ali faria "mais de 6" bater quase sempre, sem
# diferenciar nada. Faixas escolhidas em volta do p25-p75 da POPULACAO
# inteira (18/08/2026, ver time_jogo.csv: Tackles mediana=16 IQR=[13,20],
# Passes mediana=412 IQR=[338,489], Goal kicks mediana=8 IQR=[6,10]) --
# calibra a ESCALA certa, nao afirma que e a linha certa pra um time
# especifico (isso quem decide e o dado de cada time, como sempre).
# Impedimentos (mediana=1, IQR=[1,2]) cabe direto na faixa padrao, sem
# precisar de entrada propria aqui.
LINHAS_MOMENTO_POR_MERCADO = {
    "Goal kicks": [4, 6, 8, 10, 12, 14],
    "Tackles": [10, 13, 16, 19, 22, 25],
    "Passes": [300, 350, 400, 450, 500, 550],
}

# Classificacao do momento por frequencia -- regra do Gabriel, 02/08/2026.
# Pensada pra janela de 5 jogos (1/5=20% ... 5/5=100%), generalizada por
# percentual pra funcionar com qualquer N. Cortes em ordem decrescente.
CATEGORIAS_MOMENTO = [
    (1.00, "sinal claro"),   # 5 de 5
    (0.80, "sinal forte"),   # 4 de 5
    (0.60, "alerta"),        # 3 de 5
    (0.40, "ruido"),         # 2 de 5
    (0.20, "sinal fraco"),   # 1 de 5
]


def _categoria_momento(acertos, total):
    pct = acertos / total if total else 0
    for corte, nome in CATEGORIAS_MOMENTO:
        if pct >= corte - 1e-9:
            return nome
    return None  # 0 acertos -- linha nunca bateu, nao e um "momento" nessa direcao


_ORDEM_CATEGORIA = {nome: i for i, (_, nome) in enumerate(CATEGORIAS_MOMENTO)}


def _print_destaques(nome_time, destaques, rotulo="ultimos jogos"):
    if destaques is None:
        print(f"  AMOSTRA INSUFICIENTE pra classificar (menos de "
              f"{MIN_JOGOS_CLASSIFICACAO} {rotulo} -- ex: 1/1 nao e sinal, e coincidencia).")
        return
    if not destaques:
        print("  Nenhum padrao encontrado (sem dado suficiente nesses jogos).")
        return
    for mercado, periodo, linha, acertos, total, categoria in sorted(
            destaques, key=lambda x: (_ORDEM_CATEGORIA[x[5]], -x[3])):
        print(f"  [{categoria.upper()}] {nome_time}: {acertos}/{total} dos {rotulo}, "
              f"mais de {linha} {mercado} ({periodo})")


def carregar(nome):
    try:
        return pd.read_csv(f"{DIR}/{nome}")
    except FileNotFoundError:
        sys.exit(f"Arquivo {DIR}/{nome} nao existe. Rode o scraper.py primeiro.")


def partidas():
    p = carregar("partidas.csv")
    p["data"] = pd.to_datetime(p["data_utc"], unit="s", errors="coerce")
    return p


def _resolver_jogador(jg, nome, time=None):
    """Resolve `nome` (substring, sem diferenciar maiusculas) pra um
    jogador_id UNICO. Achado em 10/08/2026 testando ficha_jogador(): nomes
    comuns/apelidos (ex: "Vitinho") batem com varios JOGADORES DIFERENTES
    (jogador_id diferente, times diferentes) que so compartilham o mesmo
    nome -- agrupar so pela string 'jogador' (como o codigo fazia antes)
    mistura pessoas diferentes numa unica serie, o que invalida qualquer
    frequencia/probabilidade calculada em cima disso. Sai com a lista de
    candidatos (jogador_id + time mais recente + jogos) se for ambiguo, em
    vez de silenciosamente escolher um.
    """
    cand = jg[jg["jogador"].str.contains(nome, case=False, na=False)]
    if time:
        cand = cand[cand["time"].str.contains(time, case=False, na=False)]
    if cand.empty:
        extra = f" no time '{time}'" if time else ""
        sys.exit(f"Nenhum jogador encontrado com '{nome}'{extra}.")
    ids = cand["jogador_id"].unique()
    if len(ids) > 1:
        resumo = cand.groupby(["jogador_id", "jogador"]).agg(
            time_mais_recente=("time", "last"), jogos=("jogador_id", "count"),
        ).reset_index().sort_values("jogos", ascending=False)
        print(f"Varios jogadores DIFERENTES batem com '{nome}' (nomes iguais, pessoas diferentes):")
        print(resumo.to_string(index=False))
        sys.exit("\nSeja mais especifico (--time \"Nome do Time\") pra resolver pra um so.")
    return cand[cand["jogador_id"] == ids[0]]


def chutes(nome, n=10, time=None):
    """Chutes do jogador nos ultimos N jogos, com taxa por 90 minutos."""
    jg = carregar("jogador_jogo.csv")
    p = partidas()[["jogo_id", "data", "rodada", "mandante", "visitante"]]

    df = _resolver_jogador(jg, nome, time)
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


ESTATISTICAS_JOGADOR = {
    "chutes": "chutes_total",
    "chutes_no_gol": "chutes_no_gol",
    "faltas": "faltas_cometidas",
    "desarmes": "desarmes",
    "impedimentos": "impedimentos",
    "gols": "gols",
    "assistencias": "assistencias",
}


def _poisson_sf(k, lam):
    """P(X > k) sob Poisson(lam), k inteiro -- sem depender de scipy (nao
    e dependencia do projeto, ver requirements.txt)."""
    if lam <= 0:
        return 0.0
    termo = math.exp(-lam)
    cdf = termo
    for i in range(1, k + 1):
        termo *= lam / i
        cdf += termo
    return max(0.0, 1 - cdf)


def ficha_jogador(nome, estatistica="chutes", time=None, odds_mercado=None):
    """Escada de probabilidade acumulada (mais de 0.5, 1.5, 2.5...) pra um
    jogador, historico completo (nao so ultimos N jogos como chutes()) --
    ver CONTEXTO.md, "O que falta construir" item 1.

    Mostra frequencia OBSERVADA e probabilidade via Poisson(media do
    jogador) lado a lado -- concordancia entre as duas e um sinal de que a
    taxa e razoavelmente estavel; divergencia grande sugere que o papel do
    jogador mudou no meio da amostra (Poisson assume taxa constante).

    odds_mercado: dict opcional {linha: odd_casa} -- se passado, calcula
    vantagem sobre a casa e ordena por ela (maior primeiro), como pede o
    item 1 do roadmap. Sem isso (uso local, sem puxar odd ao vivo), ordena
    por probabilidade observada e deixa isso explicito -- nao existe ainda
    integracao de odds pra prop de jogador nesse projeto (so time_alvo).
    """
    col = ESTATISTICAS_JOGADOR.get(estatistica)
    if col is None:
        sys.exit(f"estatistica '{estatistica}' desconhecida -- opcoes: {list(ESTATISTICAS_JOGADOR)}")

    jj = carregar("jogador_jogo.csv")
    df = _resolver_jogador(jj, nome, time)
    nome_exato = df["jogador"].iloc[0]
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    n = len(s)
    if n < 10:
        print(f"Amostra insuficiente pra '{nome_exato}' em {col}: n={n} (minimo 10).")
        return

    media = s.mean()
    linha_max = min(9, int(s.quantile(0.99)) + 2)
    linhas = [i + 0.5 for i in range(linha_max)]

    print(f"=== FICHA DE JOGADOR: {nome_exato} -- {col} (n={n} jogos, media={media:.2f}/jogo) ===\n")

    calc = []
    for linha in linhas:
        k = int((s > linha).sum())
        p_emp = k / n
        se = (p_emp * (1 - p_emp) / n) ** 0.5 if 0 < p_emp < 1 else 0.0
        ci_lo, ci_hi = max(0.0, p_emp - 1.96 * se), min(1.0, p_emp + 1.96 * se)
        p_poisson = _poisson_sf(int(linha), media)
        item = {
            "linha": linha, "p_emp": p_emp, "ci_lo": ci_lo, "ci_hi": ci_hi,
            "p_poisson": p_poisson,
            "fair_emp": (1 / p_emp) if p_emp > 0 else float("inf"),
            "fair_poisson": (1 / p_poisson) if p_poisson > 0 else float("inf"),
        }
        if odds_mercado and linha in odds_mercado:
            odd = odds_mercado[linha]
            item["odd_casa"] = odd
            item["vantagem_pp"] = (p_emp - 1 / odd) * 100
        calc.append(item)

    tem_mercado = any("odd_casa" in c for c in calc)
    if tem_mercado:
        calc.sort(key=lambda c: c.get("vantagem_pp", float("-inf")), reverse=True)
        print("(ordenado por vantagem sobre a casa)\n")
    else:
        calc.sort(key=lambda c: c["p_emp"], reverse=True)
        print("(sem odd de mercado pra comparar -- ordenado por probabilidade observada)\n")

    for c in calc:
        linha_txt = (f"  mais de {c['linha']}: emp={c['p_emp']*100:5.1f}% "
                     f"[IC95% {c['ci_lo']*100:4.1f}-{c['ci_hi']*100:4.1f}%] fair={c['fair_emp']:.2f}  |  "
                     f"poisson={c['p_poisson']*100:5.1f}% fair={c['fair_poisson']:.2f}")
        if "odd_casa" in c:
            linha_txt += f"  |  odd_casa={c['odd_casa']:.2f} vantagem={c['vantagem_pp']:+.1f}pp"
        print(linha_txt)

    print("\nAVISO: Poisson assume eventos independentes e taxa constante -- divergencia grande entre "
          "emp e poisson sugere que a taxa do jogador nao e estavel na amostra (mudanca de time, "
          "posicao, minutagem). Amostra pequena por linha (extremos da escada) tem IC largo -- "
          "olhar o intervalo, nao so o ponto central. Nunca rotular nada como seguro.")


def _validar_campeonato(p, campeonato):
    """Campeonato e OBRIGATORIO em qualquer agregacao por time -- misturar
    campeonatos diferentes numa media so foi um bug real (achado em
    escanteios()/arbitros() na varredura de 12/08/2026, mesma causa do fix
    de serie()/serie_combinada() em varredura_auto.py, 11/08/2026): times
    que jogam mais de uma competicao ao mesmo tempo tinham a media diluida
    entre ritmos diferentes (ex: Palmeiras 3.07 misturado vs 3.16
    Brasileirao / 2.46 Libertadores -- 22% de diferenca)."""
    validos = sorted(p["campeonato"].dropna().unique())
    if campeonato not in validos:
        sys.exit(f"--campeonato obrigatorio e deve ser um destes: {validos}")
    return campeonato


def escanteios(periodo="1ST", campeonato=None):
    """Escanteios por time no periodo escolhido (ALL, 1ST, 2ND), dentro de
    UM campeonato (obrigatorio -- ver _validar_campeonato)."""
    tj = carregar("time_jogo.csv")
    p = partidas()
    campeonato = _validar_campeonato(p, campeonato)
    p = p[p["campeonato"] == campeonato][["jogo_id", "mandante", "visitante"]]

    df = tj[(tj["periodo"] == periodo) &
            (tj["estatistica"].str.contains("Corner", case=False, na=False))]
    if df.empty:
        sys.exit(f"Sem dados de escanteio para o periodo {periodo}. "
                 "Confira se o scraper coletou os periodos.")

    df = df.rename(columns={"mandante": "qtd_casa", "visitante": "qtd_fora"})
    df = df.merge(p, on="jogo_id")  # merge com inner join -- ja restringe ao campeonato escolhido

    a = df[["mandante", "qtd_casa"]].rename(columns={"mandante": "time", "qtd_casa": "qtd"})
    b = df[["visitante", "qtd_fora"]].rename(columns={"visitante": "time", "qtd_fora": "qtd"})
    todos = pd.concat([a, b])
    todos["qtd"] = pd.to_numeric(todos["qtd"], errors="coerce")

    r = todos.groupby("time")["qtd"].agg(jogos="count", total="sum", media="mean")
    r["media"] = r["media"].round(2)
    print(f"Escanteios no periodo {periodo}, campeonato={campeonato}:\n")
    print(r.sort_values("media", ascending=False).to_string())


def arbitros(min_jogos=8, campeonato=None):
    """Media de cartoes por jogo de cada arbitro, dentro de UM campeonato
    (obrigatorio -- ver _validar_campeonato). 103 dos 283 arbitros da base
    (36%) apitam mais de uma competicao rastreada -- misturar inflava/
    diluia a media com o ritmo de disciplina de outra competicao (achado
    na varredura de 12/08/2026)."""
    ev = carregar("eventos.csv")
    p = partidas()
    campeonato = _validar_campeonato(p, campeonato)
    p = p[p["campeonato"] == campeonato]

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

    print(f"Arbitros com pelo menos {min_jogos} jogos, campeonato={campeonato}:\n")
    print(r.to_string())
    print("\nAtencao: com menos de ~25 jogos a media e instavel. "
          "Compare com a mediana antes de confiar.")

    sem_arbitro = (p["arbitro"].astype(str).str.strip() == "").sum()
    if sem_arbitro:
        print(f"\n{sem_arbitro} jogo(s) sem arbitro registrado, fora da conta.")


def cartoes_arbitro(nome, campeonato=None):
    """Jogo a jogo de um arbitro especifico, dentro de UM campeonato
    (obrigatorio -- ver _validar_campeonato e arbitros())."""
    ev = carregar("eventos.csv")
    p = partidas()
    campeonato = _validar_campeonato(p, campeonato)
    p = p[p["campeonato"] == campeonato]

    alvo = p[p["arbitro"].astype(str).str.contains(nome, case=False, na=False)]
    if alvo.empty:
        sys.exit(f"Nenhum arbitro com '{nome}' em '{campeonato}'.")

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


def _resolver_time(p, nome_time):
    """Aceita nome parcial; erra se ambiguo ou se nao achar nenhum."""
    todos = pd.concat([p["mandante"], p["visitante"]]).unique()
    if nome_time in todos:
        return nome_time
    bate = [t for t in todos if nome_time.lower() in str(t).lower()]
    if not bate:
        sys.exit(f"Nenhum time encontrado com '{nome_time}'.")
    if len(bate) > 1:
        sys.exit("Varios times batem com esse nome: " + ", ".join(sorted(bate)) +
                  "\nSeja mais especifico.")
    return bate[0]


MIN_JOGOS_CLASSIFICACAO = 3  # abaixo disso, 1/1 ou 2/2 vira "sinal claro" falso -- nao classifica


def _linhas_destaque(jogos, tj, nome_time):
    """Dado um conjunto de jogos e um time, calcula pra cada mercado/periodo
    a linha "mais de X" mais extrema que ainda bateu pelo menos 1 vez, e
    classifica a frequencia em 5 niveis (sinal claro/forte/alerta/ruido/
    sinal fraco -- ver CATEGORIAS_MOMENTO). Compartilhado por momento() e
    confronto_direto().

    Retorna None (em vez de lista vazia) quando ha jogos de menos pra
    classificar com confianca minima -- ver MIN_JOGOS_CLASSIFICACAO. Com
    n=1, "bateu 1 de 1" e tecnicamente 100% mas nao e sinal nenhum; o
    chamador deve tratar None como "amostra insuficiente", nao como
    "nenhum padrao encontrado".
    """
    if len(jogos) < MIN_JOGOS_CLASSIFICACAO:
        return None
    jogos = jogos.copy()
    jogos["mando"] = jogos.apply(
        lambda r: "mandante" if r["mandante"] == nome_time else "visitante", axis=1)

    sub_tj = tj[tj["jogo_id"].isin(jogos["jogo_id"]) & tj["estatistica"].isin(MERCADOS_MOMENTO)]

    registros = []
    for _, jg in jogos.iterrows():
        lado_col = jg["mando"]  # coluna em time_jogo.csv tem o mesmo nome
        sub = sub_tj[sub_tj["jogo_id"] == jg["jogo_id"]]
        for _, row in sub.iterrows():
            valor = pd.to_numeric(row[lado_col], errors="coerce")
            if pd.isna(valor):
                continue
            registros.append({
                "periodo": row["periodo"], "estatistica": row["estatistica"], "valor": valor,
            })

    vals = pd.DataFrame(registros)
    if vals.empty:
        return []

    destaques = []
    for (periodo, estat), grupo in vals.groupby(["periodo", "estatistica"]):
        if len(grupo) != len(jogos):
            continue  # jogo sem esse dado nao entra na comparacao
        total = len(grupo)
        melhor = None
        linhas = LINHAS_MOMENTO_POR_MERCADO.get(estat, LINHAS_MOMENTO_PADRAO)
        for linha in linhas:
            acertos = int((grupo["valor"] > linha).sum())
            if acertos >= 1:
                melhor = (linha, acertos)  # mantem a linha mais extrema com pelo menos 1 acerto
        if melhor:
            linha, acertos = melhor
            categoria = _categoria_momento(acertos, total)
            if categoria is None:
                continue
            destaques.append((MERCADOS_MOMENTO[estat], periodo, linha, acertos, total, categoria))
    return destaques


def momento(nome_time, n=5):
    """Ultimos N jogos do time, qualquer campeonato e qualquer mando, com
    frequencia de linhas que bateram de forma consistente.

    Sinal PRIMARIO do funil de analise (decisao do Gabriel, 02/08/2026) --
    junto com confronto_direto(), e o ponto de partida pra procurar bilhete.
    A base historica com devig entra depois pra confirmar o tamanho da
    vantagem e fixar odd justa/tier de risco. Continua sendo frequencia
    bruta de poucos jogos (nunca passou pelo teste fora da amostra formal
    descrito no CONTEXTO.md) -- prioridade alta na decisao nao quer dizer
    que virou estatisticamente validado, sao coisas diferentes.
    """
    p = partidas()
    nome_time = _resolver_time(p, nome_time)

    jogos = p[(p["mandante"] == nome_time) | (p["visitante"] == nome_time)]
    jogos = jogos.sort_values("data", ascending=False).head(n).copy()
    if jogos.empty:
        sys.exit(f"Nenhum jogo encontrado para {nome_time}.")
    if len(jogos) < n:
        print(f"Aviso: so ha {len(jogos)} jogo(s) de {nome_time} na base "
              f"(pedido: {n}).\n")

    jogos["mando"] = jogos.apply(
        lambda r: "mandante" if r["mandante"] == nome_time else "visitante", axis=1)
    jogos["adversario"] = jogos.apply(
        lambda r: r["visitante"] if r["mando"] == "mandante" else r["mandante"], axis=1)

    print(f"=== Ultimos {len(jogos)} jogos de {nome_time} (qualquer campeonato, "
          f"qualquer mando) ===\n")
    cols = ["data", "campeonato", "adversario", "mando"]
    print(jogos[cols].sort_values("data", ascending=False).to_string(index=False))
    print()

    tj = carregar("time_jogo.csv")
    destaques = _linhas_destaque(jogos, tj, nome_time)

    print(f"=== Classificacao de momento ({len(jogos)} ultimos jogos) ===\n")
    _print_destaques(nome_time, destaques, rotulo="ultimos jogos")

    print("\nAVISO: frequencia bruta de", len(jogos), "jogos -- sinal primario "
          "do funil (ver CONTEXTO.md), mas continua sem passar pelo teste "
          "fora da amostra formal. A base historica (amostra >=20) entra "
          "depois pra confirmar odd justa e tamanho da vantagem.")


def _jogos_confronto(p, time_a, time_b, n):
    cond = ((p["mandante"] == time_a) & (p["visitante"] == time_b)) | \
           ((p["mandante"] == time_b) & (p["visitante"] == time_a))
    return p[cond].sort_values("data", ascending=False).head(n).copy()


def confronto_direto(time_a, time_b, n=5):
    """Ultimos N confrontos diretos entre dois times especificos, qualquer
    campeonato, independente de mando.

    Sinal PRIMARIO do funil junto com momento() (decisao do Gabriel,
    02/08/2026) -- confronto direto pode criar padrao que so existe naquele
    duelo especifico (estilos que se anulam/potencializam, historico de jogo
    aberto ou fechado entre essa dupla) e que o momento geral nao capta.
    """
    p = partidas()
    time_a = _resolver_time(p, time_a)
    time_b = _resolver_time(p, time_b)

    jogos = _jogos_confronto(p, time_a, time_b, n)
    if jogos.empty:
        sys.exit(f"Nenhum confronto encontrado entre {time_a} e {time_b}.")
    if len(jogos) < n:
        print(f"Aviso: so ha {len(jogos)} confronto(s) direto(s) entre "
              f"{time_a} e {time_b} na base (pedido: {n}).\n")

    print(f"=== Ultimos {len(jogos)} confrontos diretos: {time_a} x {time_b} "
          f"(qualquer campeonato) ===\n")
    cols = ["data", "campeonato", "mandante", "visitante"]
    print(jogos[cols].sort_values("data", ascending=False).to_string(index=False))
    print()

    tj = carregar("time_jogo.csv")

    for time in (time_a, time_b):
        destaques = _linhas_destaque(jogos, tj, time)
        print(f"--- Classificacao de confronto direto para {time} ---")
        _print_destaques(time, destaques, rotulo="confrontos diretos")
        print()

    print("AVISO: frequencia bruta de", len(jogos), "confrontos -- padrao "
          "especifico dessa dupla de times, nao e teste estatistico "
          "isolado. Sinal primario do funil junto com momento() geral (ver "
          "CONTEXTO.md) -- a base historica com devig entra depois pra "
          "confirmar tamanho da vantagem e fixar odd justa.")


def _calibracao(resolvidos):
    """Brier score e calibracao por faixa: dos bilhetes que a gente marcou
    como "X% de chance real", quantos % de fato bateram? Pega excesso de
    confianca sistematico antes que a taxa de acerto simples consiga
    mostrar -- Nivel 2 item 6 do funil, pedido do Gabriel em 02/08/2026.
    """
    cal = resolvidos[resolvidos["resultado"].isin(["ganhou", "perdeu"])].copy()
    cal["prob_real_pct"] = pd.to_numeric(cal["prob_real_pct"], errors="coerce")
    cal = cal.dropna(subset=["prob_real_pct"])
    if cal.empty:
        return

    cal["acertou"] = (cal["resultado"] == "ganhou").astype(int)
    cal["prob_frac"] = cal["prob_real_pct"] / 100
    brier = ((cal["prob_frac"] - cal["acertou"]) ** 2).mean()

    print("\n=== CALIBRACAO (probabilidade estimada x resultado real) ===\n")
    print(f"Brier score: {brier:.3f}  (0 = perfeito, 0.25 = chutar 50% sempre, "
          f"quanto menor melhor)")

    faixas = [(0, 60), (60, 70), (70, 80), (80, 90), (90, 101)]
    linhas = []
    for lo, hi in faixas:
        grupo = cal[(cal["prob_real_pct"] >= lo) & (cal["prob_real_pct"] < hi)]
        if grupo.empty:
            continue
        linhas.append({
            "faixa": f"{lo}-{hi if hi <= 100 else 100}%",
            "bilhetes": len(grupo),
            "prob_media_estimada": round(grupo["prob_real_pct"].mean(), 1),
            "taxa_real_observada": round(grupo["acertou"].mean() * 100, 1),
        })
    if linhas:
        print(pd.DataFrame(linhas).to_string(index=False))
    print("\nAVISO: com poucos bilhetes por faixa isso e so uma primeira leitura -- "
          "precisa de dezenas de bilhetes na mesma faixa pra dizer se ha excesso "
          "ou falta de confianca sistematico.")


def _clv(df):
    """CLV (closing line value) -- odd tomada no bilhete vs. odd de
    fechamento capturada perto do apito por fechamento.py. Sinal mais
    confiavel de que o modelo bate o mercado, independente do resultado de
    cada jogo -- ver CONTEXTO.md, secao de CLV (10/08/2026).
    """
    com_fechamento = df.copy()
    com_fechamento["odd_fechamento"] = pd.to_numeric(com_fechamento.get("odd_fechamento"), errors="coerce")
    com_fechamento["odd"] = pd.to_numeric(com_fechamento["odd"], errors="coerce")
    com_fechamento = com_fechamento.dropna(subset=["odd_fechamento", "odd"])
    if com_fechamento.empty:
        print("\n=== CLV (odd vs. fechamento) ===\n")
        print("Nenhum bilhete com odd_fechamento capturada ainda -- rode fechamento.py "
              "perto do apito dos jogos pendentes.")
        return

    com_fechamento["clv_pct"] = (com_fechamento["odd"] / com_fechamento["odd_fechamento"] - 1) * 100
    bateu = (com_fechamento["clv_pct"] > 0).sum()

    print("\n=== CLV (odd vs. fechamento) ===\n")
    print(f"Bilhetes com fechamento capturado: {len(com_fechamento)}")
    print(f"CLV medio: {com_fechamento['clv_pct'].mean():+.2f}%")
    print(f"Bateu o fechamento (CLV > 0): {bateu}/{len(com_fechamento)} "
          f"({bateu / len(com_fechamento) * 100:.1f}%)")

    ainda_pendentes = com_fechamento[com_fechamento["resultado"] == "pendente"]
    if not ainda_pendentes.empty:
        print(f"(dos quais {len(ainda_pendentes)} ainda pendentes -- fechamento ja capturado, "
              f"resultado do jogo ainda nao)")

    print("\nAVISO: poucos bilhetes com fechamento capturado ainda nao provam nada sozinhos -- "
          "mesmo criterio de amostra de qualquer achado do projeto (ver Gestao de banca em "
          "CONTEXTO.md). CLV positivo consistente ao longo de dezenas de bilhetes e o sinal "
          "mais forte de que o modelo bate o mercado.")


def _saldo_paper(df_paper):
    """Bilhetes tipo='paper' (12/08/2026, pedido do Gabriel: gerar bilhete
    em jogo que ele NAO vai apostar de verdade, so pra acumular amostra
    mais rapido e medir acertividade/pontos de melhoria). Secao SEPARADA
    de proposito -- nunca mostrar junto do saldo real, misturar os dois
    infla a amostra "real" com resultado que nao teve dinheiro nenhum
    em jogo."""
    if df_paper.empty:
        return
    pendentes_p = df_paper[df_paper["resultado"] == "pendente"]
    resolvidos_p = df_paper[df_paper["resultado"].isin(["ganhou", "perdeu", "push"])]

    print("\n" + "=" * 60)
    print("=== PAPER TRADING (SEM DINHEIRO REAL -- só acompanhamento) ===")
    print("=" * 60)

    if not resolvidos_p.empty:
        ganhos = (resolvidos_p["resultado"] == "ganhou").sum()
        perdas = (resolvidos_p["resultado"] == "perdeu").sum()
        decididos = ganhos + perdas
        taxa = ganhos / decididos * 100 if decididos else 0
        print(f"\nBilhetes resolvidos: {len(resolvidos_p)} ({ganhos} ganhos, {perdas} perdidos)")
        print(f"Taxa de acerto: {taxa:.1f}%")

        print("\n--- por campeonato ---")
        print(resolvidos_p.groupby("campeonato").agg(
            bilhetes=("resultado", "count"),
            ganhos=("resultado", lambda s: (s == "ganhou").sum()),
        ).to_string())

        print("\n--- por mercado ---")
        print(resolvidos_p.groupby("mercado").agg(
            bilhetes=("resultado", "count"),
            ganhos=("resultado", lambda s: (s == "ganhou").sum()),
        ).to_string())

        _calibracao(resolvidos_p)
    else:
        print("\nNenhum bilhete paper resolvido ainda.")

    if not pendentes_p.empty:
        print(f"\n--- pendentes ({len(pendentes_p)}) ---")
        cols = ["confronto", "mercado", "time_alvo", "linha", "lado", "odd", "categoria"]
        print(pendentes_p[cols].to_string(index=False))

    print("\nAVISO: bilhete paper nao envolveu dinheiro real -- serve pra medir "
          "acertividade e achar ponto de melhoria com amostra maior, nao pra saldo.")


def saldo():
    """Le data/log_apostas.csv e mostra taxa de acerto e saldo em unidades de
    stake, geral e por corte (campeonato, categoria de risco, confronto).

    Registrar cada bilhete no log e o unico jeito de saber, depois de dezenas
    de jogos, se a metodologia bate a linha de fechamento -- ver CONTEXTO.md,
    secao "O que falta construir", item 3.

    tipo='real' (aposta que o Gabriel vai/foi fazer de verdade) e
    tipo='paper' (bilhete gerado so pra acompanhar acertividade, sem
    dinheiro -- ver CONTEXTO.md, 12/08/2026) NUNCA se misturam nas contas
    principais -- paper tem secao separada no fim (_saldo_paper).
    """
    df_completo = carregar("log_apostas.csv")
    df_completo["retorno_unidades"] = pd.to_numeric(df_completo["retorno_unidades"], errors="coerce")
    df_completo["stake_unidades"] = pd.to_numeric(df_completo["stake_unidades"], errors="coerce")
    df = df_completo[df_completo["tipo"] == "real"]
    df_paper = df_completo[df_completo["tipo"] == "paper"]

    pendentes = df[df["resultado"] == "pendente"]
    resolvidos = df[df["resultado"].isin(["ganhou", "perdeu", "push"])]

    if resolvidos.empty:
        print("Nenhum bilhete resolvido ainda no log.")
    else:
        ganhos = (resolvidos["resultado"] == "ganhou").sum()
        perdas = (resolvidos["resultado"] == "perdeu").sum()
        pushes = (resolvidos["resultado"] == "push").sum()
        decididos = ganhos + perdas  # push nao entra na taxa de acerto
        taxa = ganhos / decididos * 100 if decididos else 0
        staked = resolvidos["stake_unidades"].sum()
        retorno = resolvidos["retorno_unidades"].sum()

        print("=== SALDO GERAL (bilhetes resolvidos) ===\n")
        print(f"Bilhetes: {len(resolvidos)} ({ganhos} ganhos, {perdas} perdidos, {pushes} push)")
        print(f"Taxa de acerto: {taxa:.1f}%")
        print(f"Total apostado: {staked:.2f}u")
        print(f"Saldo liquido:  {retorno:+.2f}u  ({retorno / staked * 100:+.1f}% sobre o apostado)" if staked else "")

        print("\n=== POR CAMPEONATO ===\n")
        g = resolvidos.groupby("campeonato").agg(
            bilhetes=("resultado", "count"),
            ganhos=("resultado", lambda s: (s == "ganhou").sum()),
            staked=("stake_unidades", "sum"),
            saldo=("retorno_unidades", "sum"),
        )
        print(g.to_string())

        print("\n=== POR CATEGORIA DE RISCO ===\n")
        g2 = resolvidos.groupby("categoria").agg(
            bilhetes=("resultado", "count"),
            ganhos=("resultado", lambda s: (s == "ganhou").sum()),
            staked=("stake_unidades", "sum"),
            saldo=("retorno_unidades", "sum"),
        )
        print(g2.to_string())

        print("\n=== POR JOGO ===\n")
        g3 = resolvidos.groupby("confronto").agg(
            bilhetes=("resultado", "count"),
            ganhos=("resultado", lambda s: (s == "ganhou").sum()),
            staked=("stake_unidades", "sum"),
            saldo=("retorno_unidades", "sum"),
        )
        print(g3.to_string())

        _calibracao(resolvidos)

    _clv(df)  # so real -- CLV de paper entra na secao propria abaixo

    if not pendentes.empty:
        print(f"\n=== PENDENTES REAIS ({len(pendentes)}) ===\n")
        cols = ["confronto", "mercado", "time_alvo", "linha", "lado", "odd", "categoria"]
        print(pendentes[cols].to_string(index=False))

    print("\nAVISO: amostra pequena nao valida nem invalida a metodologia -- "
          "mesmo criterio de n>=20 usado pra qualquer achado estatistico do "
          "projeto. Ver CONTEXTO.md, gestao de banca.")

    _saldo_paper(df_paper)
    if not df_paper.empty:
        _clv(df_paper)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("comando",
                     choices=["chutes", "ficha", "escanteios", "arbitros", "cartoes", "momento", "confronto", "saldo"])
    ap.add_argument("alvo", nargs="?", default="")
    ap.add_argument("alvo2", nargs="?", default="", help="segundo time, so pro comando 'confronto'")
    ap.add_argument("--n", type=int, default=None)
    ap.add_argument("--periodo", default="1ST", choices=["ALL", "1ST", "2ND"])
    ap.add_argument("--min-jogos", type=int, default=8)
    ap.add_argument("--estatistica", default="chutes", choices=list(ESTATISTICAS_JOGADOR),
                     help="so pro comando 'ficha'")
    ap.add_argument("--time", default=None,
                     help="filtra por time -- desambigua jogador com nome/apelido repetido "
                          "(ex: varios 'Vitinho' diferentes). So pros comandos 'chutes'/'ficha'")
    ap.add_argument("--campeonato", default=None,
                     help="OBRIGATORIO pros comandos 'escanteios'/'arbitros'/'cartoes' -- nome exato "
                          "como aparece em partidas.csv (ex: \"Brasileirão\"). Nunca misturar campeonato "
                          "numa media (achado real, ver CONTEXTO.md)")
    a = ap.parse_args()

    if a.comando == "chutes":
        chutes(a.alvo, a.n or 10, a.time)
    elif a.comando == "ficha":
        if not a.alvo:
            sys.exit("Uso: python analise.py ficha \"Nome do Jogador\" [--estatistica chutes] [--time \"Time\"]")
        ficha_jogador(a.alvo, a.estatistica, a.time)
    elif a.comando == "escanteios":
        escanteios(a.periodo, a.campeonato)
    elif a.comando == "arbitros":
        arbitros(a.min_jogos, a.campeonato)
    elif a.comando == "cartoes":
        if not a.alvo:
            sys.exit("Uso: python analise.py cartoes \"Nome do Arbitro\" --campeonato \"Nome\"")
        cartoes_arbitro(a.alvo, a.campeonato)
    elif a.comando == "momento":
        momento(a.alvo, a.n or 5)
    elif a.comando == "confronto":
        if not a.alvo or not a.alvo2:
            sys.exit("Uso: python analise.py confronto \"Time A\" \"Time B\" [--n 5]")
        confronto_direto(a.alvo, a.alvo2, a.n or 5)
    elif a.comando == "saldo":
        saldo()
