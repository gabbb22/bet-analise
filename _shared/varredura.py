"""
Framework de varredura de mercado (devig + comparacao contra dado historico)
compartilhado entre analises de jogo de futebol.

Antes de 03/08/2026, cada jogo tinha sua propria copia colada de
avaliar_3way/avaliar_2way num script descartavel (pal_for_full.py,
int_cor_full.py, mirassol_gremio_full.py, etc.) -- consolidado aqui depois
do diagnostico do dia 1-2 de operacao real (ver CONTEXTO.md, "Diagnostico
pos dia 1-2"), que achou dois problemas reais nesse codigo duplicado:

1. Limiar de 1,6 desvio-padrao baixo demais pra quando a linha reportada e
   escolhida como "a melhor" entre varias testadas (escada de 0 a 6, por
   exemplo) -- isso e o problema classico de multiplas comparacoes: testar
   7 linhas e destacar so a que passou do limiar infla a confianca
   declarada. Corrigido com LIMIAR_VARREDURA mais alto que LIMIAR_LINHA_UNICA.
2. Nenhuma checagem de quanto o "exato" pesa na linha escolhida -- linha
   perto da moda da distribuicao do time tem "exato" com probabilidade alta,
   e observamos na pratica 3 de 15 bilhetes perderem exatamente na fronteira
   (real = linha, nem passou nem ficou embaixo). Corrigido com aviso quando
   fair_exato > LIMIAR_EXATO_ALTO.

Em 06/08/2026, o backtest de calibracao (backtest.py, ver CONTEXTO.md,
"Diagnostico dia 3") achou um terceiro problema, mais fundamental: mesmo
fora do contexto de escolher a "melhor" linha de uma escada, a frequencia
historica bruta do time (p_hat) sofre regressao a media -- p_hat muito
extremo (perto de 0 ou 1) tende a superestimar o quao extremo o time
realmente e fora da amostra. Corrigido com shrinkage (encolhimento na
direcao da media da populacao), calibrado por mercado em M_SHRINKAGE.

Em 10/08/2026 (ver CONTEXTO.md, "Padrao de fronteira reapareceu"), um
quarto problema: a suposicao original de que avaliar_2way() nao precisava
de aviso de linha-na-moda (por nao ter preco de "exato" pra devigar)
estava errada -- 2 dos 3 losses do lote 08-09/08 foram exatamente real=linha
num mercado 2-vias (escanteio 1T combinado). Corrigido calculando a
frequencia EMPIRICA de v==linha na propria serie historica (ao inves de
devigar um preco de mercado, que nao existe nesse formato) e avisando
com o mesmo LIMIAR_EXATO_ALTO ja validado no 3-vias. Validado contra os
2 casos reais que motivaram a correcao: Independiente Rivadavia (mandante)
tinha 27,8% de frequencia empirica em v==4 -- teria disparado o aviso;
Platense (visitante) tinha 18,0% -- fica ABAIXO do limiar de 20%, ou seja
essa correcao pega um dos dois casos conhecidos, nao os dois. Mantido o
limiar de 20% em vez de recalibrar pra pegar os dois -- ajustar um limiar
pra bater exatamente 2 pontos de dado e overfitting, o mesmo erro que o
projeto evita em outros lugares.

Em 24/08/2026 (ver CONTEXTO.md, "Melhoria de calibracao"), um quinto
problema, o Achado 3 do diagnostico de 03/08/2026 finalmente com amostra
grande o suficiente pra agir: desvio-padrao MUITO extremo nao e sinal de
mais confianca, e o oposto. Com n=112 bilhetes reais (antes so 2 casos
conhecidos, Leon e Boca), a faixa de desvio >=3,5 teve 28,6% de acerto
(n=7) -- pior que a faixa 1,6-2,0 (50,0%, n=30) e MUITO pior que 3,0-3,5
(62,5%, n=8). Nao e monotonico (jogos nao sao i.i.d., a formula
se=sqrt(p*(1-p)/n) subestima a variancia real nos extremos -- ja
levantado como hipotese em 03/08, agora confirmado com mais dado).
Corrigido com LIMIAR_DESVIO_TETO: desvio calculado alem do teto e
mostrado (transparencia) mas tratado como o proprio teto pra decisao de
"marcou" -- nao deixa um desvio de 4,95 parecer mais confiavel que um de
3,5, porque os dados mostram que nao e. NAO criamos uma formula nova de
inflacao de variancia a partir dessa amostra ainda pequena por faixa
(seria o mesmo erro de garimpo que o projeto ja evitou noutros lugares)
-- o teto so impede a falsa leitura "quanto maior o desvio, melhor o
bilhete" acima do ponto onde os dados mostram que isso vira de propria
mao contra o apostador.

Uso tipico num script de analise de jogo (varredura.py mora em _shared/,
compartilhado entre futebol e esports -- ver sys.path.insert no topo de
quem importa daqui):

    from _shared.varredura import devig_3way, devig_2way, avaliar_3way, avaliar_2way, p0_populacao

    s = serie("Corner kicks", "Time", "mandante", "1ST")
    p0_mais, p0_menos = p0_populacao(tj, p, "Corner kicks", "1ST", 3)
    for linha, o in {0: (1.08, 8.0, 999), 1: (1.36, 4.5, 8.0), ...}.items():
        avaliar_3way("TIME-ESC-1T", s, linha, *o, n_linhas_escada=7,
                      estatistica="Corner kicks", periodo="1ST", p0_mais=p0_mais, p0_menos=p0_menos)

p0_mais/p0_menos precisam ser recalculados por linha (a taxa populacional
muda com a linha) -- o shrinkage so entra se voce passar esses parametros;
sem eles, o comportamento e identico ao de antes de 06/08/2026.
"""

LIMIAR_LINHA_UNICA = 1.6   # uma hipotese so, testada uma vez -- nunca usado na pratica ainda
LIMIAR_VARREDURA = 2.5     # linha escolhida como "melhor" entre uma escada testada (o caso normal)
# Subido de 2.0 pra 2.5 em 24/08/2026 (ver CONTEXTO.md, "Melhoria de calibracao"): com n=112
# bilhetes reais, o caminho de escada (LIMIAR_VARREDURA, usado por analise manual tipo Copa do
# Brasil) teve so 37,5% de acerto (n=64) contra 55,6% do caminho de linha unica da Odds-API
# (LIMIAR_LINHA_UNICA=1.6, n=27) -- MESMO com limiar nominal mais alto. Pior ainda: a faixa logo
# acima do proprio limiar de 2.0 (2.0-2.5) foi a PIOR de todas nessa via, 27,3% (n=22, amostra
# decente) -- sinal de que 2.0 nao corrigia o problema de multiplas comparacoes (Achado 1,
# 03/08/2026) o suficiente pra esse caminho especifico. LIMIAR_LINHA_UNICA ficou como estava --
# a via de linha unica nao mostrou o mesmo padrao de degradacao perto do limiar (amostra pequena,
# mas sem sinal de problema).
LIMIAR_EXATO_ALTO = 0.20   # fair_exato acima disso = linha perto da moda, risco de empate na fronteira
LIMIAR_DESVIO_TETO = 3.5   # desvio acima disso NAO conta como mais confianca -- ver Achado 3, 24/08/2026


def _aplicar_teto_desvio(desv):
    """Cap no |desvio| pra LIMIAR_DESVIO_TETO -- devolve (desv_efetivo, capado?).
    Ver nota de 24/08/2026 no topo do arquivo: desvio muito extremo mede
    variancia subestimada, nao confianca extra."""
    if desv != desv:  # nan
        return desv, False
    if abs(desv) > LIMIAR_DESVIO_TETO:
        return (LIMIAR_DESVIO_TETO if desv > 0 else -LIMIAR_DESVIO_TETO), True
    return desv, False

M_SHRINKAGE = {
    ("Corner kicks", "1ST"): 35,
    ("Corner kicks", "2ND"): 50,
    ("Corner kicks", "ALL"): 25,
    ("Yellow cards", "1ST"): 75,
    ("Yellow cards", "2ND"): 125,
    ("Yellow cards", "ALL"): 60,
    ("Total shots", "1ST"): 19,
    ("Total shots", "ALL"): 15,
    ("Shots on target", "1ST"): 30,
    ("Shots on target", "ALL"): 18,
    ("Fouls", "ALL"): 55,
    ("Offsides", "ALL"): 125,
    ("Goalkeeper saves", "ALL"): 35,
}
"""m (pseudo-contagem em jogos-equivalentes) por mercado (estatistica,
periodo), ajustado em backtest.py contra 13.497 combinacoes time x mercado x
linha e validado em dois splits independentes (cronologico e intercalado --
ver CONTEXTO.md, "Diagnostico dia 3", 06/08/2026). Reduz erro quadratico
medio fora da amostra entre ~14% (chutes total, que tem mais diferenca real
entre times, shrinkage mais fraco) e ~41% (cartao 2T e impedimento, que tem
menos diferenca real entre times, shrinkage mais forte). Mercado sem entrada
aqui = m=0 = sem shrinkage, comportamento identico a antes de 06/08/2026."""


def devig_3way(o_mais, o_exato, o_menos):
    """Mercado 3 vias (mais de/exatamente/menos de) -- escanteio e cartao
    de futebol. Some as probabilidades implicitas (sempre > 100%, a margem
    da casa) e normaliza pra tirar a margem antes de comparar com o dado."""
    imp = [1 / o_mais, 1 / o_exato, 1 / o_menos]
    ov = sum(imp)
    return [x / ov for x in imp], ov


def devig_2way(o_mais, o_menos):
    """Mercado 2 vias (mais de/menos de, sem 'exato') -- chutes de futebol,
    handicap/total de basquete."""
    im, ie = 1 / o_mais, 1 / o_menos
    ov = im + ie
    return [im / ov, ie / ov], ov


def _limiar(n_linhas_escada):
    return LIMIAR_VARREDURA if (n_linhas_escada is None or n_linhas_escada > 1) else LIMIAR_LINHA_UNICA


def shrink(k, n, p0, m):
    """Encolhe a frequencia bruta k/n na direcao da media da populacao p0,
    com peso m (em jogos-equivalentes) -- p_ajustado = (k + p0*m) / (n + m).
    m=0 ou n=0 = sem encolhimento (retorna k/n bruto)."""
    if m <= 0 or n == 0:
        return k / n if n else 0.0
    return (k + p0 * m) / (n + m)


def p0_populacao(tj, p, estatistica, periodo, linha):
    """Taxa media da populacao inteira (todos os times, mandante+visitante
    juntos) pra esse mercado+periodo+linha -- o alvo do shrinkage. Chamar
    uma vez por (estatistica, periodo, linha) testada, nao por time -- e a
    mesma conta pra qualquer time avaliado naquele mercado+linha.

    tj/p: os DataFrames de time_jogo.csv e partidas.csv ja carregados pelo
    script chamador (nao le arquivo aqui, so recebe o que ja foi lido).
    Retorna (p0_mais, p0_menos); (None, None) se nao houver dado.
    """
    import pandas as pd
    d = tj[(tj["estatistica"] == estatistica) & (tj["periodo"] == periodo)]
    mand = pd.to_numeric(d["mandante"], errors="coerce")
    vis = pd.to_numeric(d["visitante"], errors="coerce")
    valores = pd.concat([mand, vis]).dropna()
    if len(valores) == 0:
        return None, None
    return float((valores > linha).mean()), float((valores < linha).mean())


def avaliar_3way(nome, s_full, linha, o_mais, o_exato, o_menos,
                  ajuste_label=None, mask_fn=None, n_linhas_escada=7, n_minimo=15,
                  estatistica=None, periodo=None, p0_mais=None, p0_menos=None):
    """Avalia uma linha de mercado 3 vias contra a serie historica (BRUTO,
    e opcionalmente uma versao ajustada por forca de adversario via
    mask_fn). Imprime BRUTO sempre; imprime a versao ajustada se
    ajuste_label/mask_fn forem passados.

    n_linhas_escada: quantas linhas foram testadas nessa mesma escada (pra
    escolher o limiar certo -- ver LIMIAR_VARREDURA). Default 7 porque e o
    tamanho tipico da escada de escanteio/cartao (linhas 0 a 6).

    estatistica/periodo/p0_mais/p0_menos: opcionais -- se passados (e o
    mercado tiver m>0 em M_SHRINKAGE), o "emp" usado no gap/desv/marca e o
    encolhido (ver shrink()), nao o bruto. O grupo BRUTO mostra ambos os
    valores no aviso "[shrink]"; o grupo ajustado (contra-grande etc) nao
    recebe shrinkage -- amostra pequena demais pra confiar num p0
    populacional generico ali.
    """
    fair, ov = devig_3way(o_mais, o_exato, o_menos)
    fair_exato = fair[1]
    aviso_exato = f" [EXATO ALTO {fair_exato*100:.0f}%, risco de empate na linha]" if fair_exato > LIMIAR_EXATO_ALTO else ""
    limiar = _limiar(n_linhas_escada)
    m = M_SHRINKAGE.get((estatistica, periodo), 0) if estatistica and periodo else 0

    grupos = [("BRUTO", s_full)]
    if ajuste_label and mask_fn:
        grupos.append((ajuste_label, mask_fn(s_full)))

    for label_s, s in grupos:
        n = len(s)
        if n < n_minimo:
            continue
        v = s["valor"]
        k_mais, k_menos = int((v > linha).sum()), int((v < linha).sum())
        emp_mais, emp_menos = k_mais / n, k_menos / n

        usar_shrink = m > 0 and p0_mais is not None and p0_menos is not None and label_s == "BRUTO"
        e_mais_uso = shrink(k_mais, n, p0_mais, m) if usar_shrink else emp_mais
        e_menos_uso = shrink(k_menos, n, p0_menos, m) if usar_shrink else emp_menos

        for label, e_bruto, e_uso, f, odd in [("MAIS", emp_mais, e_mais_uso, fair[0], o_mais),
                                                ("MENOS", emp_menos, e_menos_uso, fair[2], o_menos)]:
            gap = (e_uso - f) * 100
            se = (e_uso * (1 - e_uso) / n) ** 0.5 if n > 0 and e_uso not in (0, 1) else None
            desv_bruto = gap / (se * 100) if se else float("nan")
            desv, capado = _aplicar_teto_desvio(desv_bruto)
            marca = " <---" if (se and abs(desv) >= limiar) else ""
            shrink_tag = f" [shrink m={m}: bruto={e_bruto*100:.1f}%]" if usar_shrink else ""
            teto_tag = (f" [DESVIO EXTREMO: {desv_bruto:+.2f} bruto, tratado como {desv:+.2f} -- "
                        f"desvio >{LIMIAR_DESVIO_TETO} nao e mais confianca, ver Achado 3 CONTEXTO.md]" if capado else "")
            print(f"  [{label_s}] {nome} L{linha} {label}: n={n} emp={e_uso*100:5.1f}% fair={f*100:5.1f}% "
                  f"gap={gap:+5.1f}pp desv={desv:+.2f} (limiar={limiar}) odd={odd}{marca}{shrink_tag}{aviso_exato if label_s == 'BRUTO' else ''}{teto_tag}")


def avaliar_2way(nome, s_full, linha, o_mais, o_menos,
                  ajuste_label=None, mask_fn=None, n_linhas_escada=7, n_minimo=15,
                  estatistica=None, periodo=None, p0_mais=None):
    """Mesma ideia que avaliar_3way, pra mercado 2 vias (sem preco de
    'exato' pra devigar -- por isso o aviso de linha-na-moda aqui usa a
    frequencia EMPIRICA de v==linha na propria serie historica, nao um
    preco de mercado. Descoberto em 10/08/2026 que a suposicao original
    ("sem zona de recheio nesse formato") estava errada -- ver
    CONTEXTO.md, "Padrao de fronteira reapareceu": 2 dos 3 losses do lote
    08-09/08 foram exatamente esse caso (real=linha) num mercado 2-vias.
    p0_mais opcional pra shrinkage, mesma logica que avaliar_3way.
    """
    fair, ov = devig_2way(o_mais, o_menos)
    limiar = _limiar(n_linhas_escada)
    m = M_SHRINKAGE.get((estatistica, periodo), 0) if estatistica and periodo else 0

    grupos = [("BRUTO", s_full)]
    if ajuste_label and mask_fn:
        grupos.append((ajuste_label, mask_fn(s_full)))

    resultado_bruto = None
    for label_s, s in grupos:
        n = len(s)
        if n < n_minimo:
            continue
        v = s["valor"]
        k_mais = int((v > linha).sum())
        p_mais_bruto = k_mais / n
        p_exato_emp = int((v == linha).sum()) / n
        aviso_exato = (f" [EXATO ALTO {p_exato_emp*100:.0f}% (empirico, sem preco de mercado pra "
                       f"'exato' nesse formato), risco de empate na linha]"
                       if p_exato_emp > LIMIAR_EXATO_ALTO else "")

        usar_shrink = m > 0 and p0_mais is not None and label_s == "BRUTO"
        p_mais_uso = shrink(k_mais, n, p0_mais, m) if usar_shrink else p_mais_bruto

        gap = (p_mais_uso - fair[0]) * 100
        se = (p_mais_uso * (1 - p_mais_uso) / n) ** 0.5 if n > 0 and p_mais_uso not in (0, 1) else None
        desv_bruto = gap / (se * 100) if se else float("nan")
        desv, capado = _aplicar_teto_desvio(desv_bruto)
        marcou = bool(se and abs(desv) >= limiar)
        marca = " <---" if marcou else ""
        shrink_tag = f" [shrink m={m}: bruto={p_mais_bruto*100:.1f}%]" if usar_shrink else ""
        teto_tag = (f" [DESVIO EXTREMO: {desv_bruto:+.2f} bruto, tratado como {desv:+.2f} -- "
                    f"desvio >{LIMIAR_DESVIO_TETO} nao e mais confianca, ver Achado 3 CONTEXTO.md]" if capado else "")
        print(f"  [{label_s}] {nome} >{linha}: n={n} emp={p_mais_uso*100:.1f}% fair={fair[0]*100:.1f}% "
              f"gap={gap:+.1f}pp desv={desv:+.2f} (limiar={limiar}) odd={o_mais}{marca}{shrink_tag}{aviso_exato}{teto_tag}")

        if label_s == "BRUTO":
            resultado_bruto = {
                "n": n, "emp": p_mais_uso, "fair": fair[0], "gap_pp": gap, "desv": desv, "desv_bruto": desv_bruto,
                "limiar": limiar, "marcou": marcou, "exato_alto": bool(p_exato_emp > LIMIAR_EXATO_ALTO),
                "p_exato_emp": p_exato_emp, "fair_menos": fair[1], "o_menos": o_menos, "desv_capado": capado,
            }
    return resultado_bruto
