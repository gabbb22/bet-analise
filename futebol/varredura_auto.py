# -*- coding: utf-8 -*-
"""
Varredura automatizada -- junta odds_api.py (odds ao vivo da bet365 via
Odds-API.io) com o historico local (partidas.csv/time_jogo.csv) e roda
varredura.py, sem precisar transcrever print de tela.

So cobre o que a Odds-API cobre (ver CONTEXTO.md, "Integracao de odds
automatizada", 06-08/08/2026): Brasileirao, Liga Profesional Argentina,
Liga MX Apertura -- NAO cobre Copa do Brasil (continua manual). E so os
mercados diretos (escanteio por time, escanteio 1T combinado, cartao
combinado, cartao por time estimado via proporcao) -- chutes por time
continua manual, essa API nao tem esse mercado.

Cada mercado da Odds-API vem com UMA linha so (formato Asian handicap, 2
vias) -- por isso usa n_linhas_escada=1 (LIMIAR_LINHA_UNICA, mais baixo,
correto pra esse caso: nao ha escolha entre varias linhas, entao nao ha o
problema de multiplas comparacoes que motivou LIMIAR_VARREDURA).

Corrigido em 11/08/2026 (achado pelo Gabriel avaliando Fluminense x
Independiente Rivadavia, Libertadores): serie()/serie_combinada() agora
filtram por campeonato -- antes misturavam TODOS os campeonatos do time
numa serie so (ex: Independiente Rivadavia mostrava n=34 que era 64 jogos
de Liga Profesional Argentina + so 6 de Libertadores dominando o numero),
violando a regra ja documentada em CONTEXTO.md de nao misturar campeonato
(arbitro/ritmo diferente). Efeito pratico: amostra por competicao fica bem
menor pra time que joga varias competicoes ao mesmo tempo (comum -- time
grande joga liga domestica + copa continental na mesma janela) -- times
sem historico na competicao especifica do jogo agora corretamente caem
abaixo de n_minimo e saem do relatorio, em vez de aparecer com numero
inflado e enganoso.

Uso:
    python varredura_auto.py brasileirao "Gremio" "Sao Paulo"
"""
import argparse
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _shared.odds_api import (buscar_evento, odds_evento, escanteios_time, escanteios_1t_combinado,
                       cartoes_combinado, cartoes_time_estimado, defesas_goleiro,
                       gols_time, ambos_marcam,
                       _time_do_jogador, _normalizar, _bate, NOME_ALIAS)
from scraper import buscar_evento_futuro, desfalques, COMPETICOES
from _shared.varredura import avaliar_2way, p0_populacao, devig_2way
from modelo_gols import ajustar_modelo, prever_jogo, prob_time, prob_ambos_marcam
from analise import _linhas_destaque, _print_destaques, _jogos_confronto

P = pd.read_csv("futebol/data/partidas.csv")
P["data"] = pd.to_datetime(P["data_utc"], unit="s", errors="coerce")  # exigido por _jogos_confronto (analise.py)
TJ = pd.read_csv("futebol/data/time_jogo.csv")
_TIMES_CONHECIDOS = pd.concat([P["mandante"], P["visitante"]]).unique()

# Nome exato como a Odds-API devolve -> nome exato em partidas.csv. So entra
# aqui time onde _bate() da AMBIGUO (mais de 1 club parecido na base
# historica ampla, que cobre varias competicoes/paises -- ex: "Internacional"
# tambem bate em "Nacional" e "Inter" por substring, "Vasco da Gama" tambem
# bate no "Gama" (DF), "Gremio" oficial e longo demais pro match generico
# resolver sozinho sem colidir com "Gremio Novorizontino", que e OUTRO clube).
# Descoberto 17/08/2026 -- ver resolver_nome_historico().
ALIAS_HISTORICO = {
    "SC Internacional RS": "Internacional",
    "CR Vasco da Gama RJ": "Vasco da Gama",
    "Gremio FB Porto Alegrense RS": "Grêmio",
    "CA Paranaense PR": "Athletico",  # nome nao tem nenhuma palavra em comum ("Athletico" x "Paranaense")
}


def resolver_nome_historico(nome_api):
    """Resolve o nome de time como a Odds-API devolve (ex: 'SC Internacional
    RS', 'Fluminense FC RJ') pro nome equivalente em partidas.csv (ex:
    'Internacional', 'Fluminense'), reaproveitando o mesmo matcher de
    buscar_evento() (_bate, por token/substring). SEM isso, serie()/
    serie_combinada() fazem comparacao exata e retornam SEMPRE vazio (n=0)
    pra qualquer time cujo nome na Odds-API tenha token extra -- o que e
    quase todo time brasileiro (sigla de clube + estado) -- e avaliar_2way
    pula o print silenciosamente (n<n_minimo), sem nenhum aviso de que o
    problema era so o nome, nao falta de sinal.

    Bug achado 17/08/2026: o Gabriel perguntou por que a varredura de
    Brasileirao nao gerava candidato nenhum -- eram 10 jogos, zero
    candidatos, e a resposta certa nao era "nao ha valor no Brasileirao
    agora", era "a comparacao historica nunca rodou de verdade". Retorna o
    nome original sem mudanca se nao achar exatamente 1 match (mesmo
    comportamento de antes -- so melhora quando ha match unico e seguro).
    ALIAS_HISTORICO acima cobre os casos que dao ambiguo (>1 match) mas sao
    conhecidos e verificados a mao."""
    if nome_api in ALIAS_HISTORICO:
        return ALIAS_HISTORICO[nome_api]
    nome_api_aliased = NOME_ALIAS.get(nome_api, nome_api)
    candidatos = [t for t in _TIMES_CONHECIDOS if _bate(t, nome_api_aliased)]
    if len(candidatos) == 1:
        return candidatos[0]
    return nome_api


def serie(estatistica, time, lado, periodo, campeonato):
    """campeonato: nome exato como aparece em partidas.csv (ex:
    "Libertadores", "Brasileirão") -- OBRIGATORIO. Antes de 11/08/2026
    essa funcao misturava todos os campeonatos do time numa serie so (bug
    achado pelo Gabriel avaliando Fluminense x Independiente Rivadavia --
    Libertadores: o "n=34" mostrado pro Independiente Rivadavia era na
    verdade 64 jogos de Liga Profesional Argentina + so 6 de Libertadores
    dominando o numero, violando a regra ja documentada em CONTEXTO.md
    ("campeonatos diferentes nao podem ser misturados numa media so" --
    arbitro de CONMEBOL e outro pool, ritmo diferente)."""
    d = TJ[(TJ["estatistica"] == estatistica) & (TJ["periodo"] == periodo)].copy()
    d["mandante"] = pd.to_numeric(d["mandante"], errors="coerce")
    d["visitante"] = pd.to_numeric(d["visitante"], errors="coerce")
    d = d.merge(P[["jogo_id", "mandante", "visitante", "campeonato"]], on="jogo_id", suffixes=("_val", "_time"))
    d = d[d["campeonato"] == campeonato]
    col_time = "mandante_time" if lado == "mandante" else "visitante_time"
    col_val = "mandante_val" if lado == "mandante" else "visitante_val"
    sub = d[d[col_time] == time][[col_val]].rename(columns={col_val: "valor"})
    return sub


def serie_combinada(estatistica, periodo, time, lado, campeonato):
    """Total dos dois times somados (mandante_val+visitante_val) nos jogos
    de UM periodo especifico onde `time` jogou no lado `lado`, dentro do
    `campeonato` informado -- pra comparar contra mercado combinado (ex:
    escanteio 1T combinado, que e so periodo=1ST). Ainda NAO validado no
    backtest (que so cobriu series por time, nao combinadas) -- tratar com
    mais cautela. Mesmo fix de filtro por campeonato que serie() (ver ali)."""
    d = TJ[(TJ["estatistica"] == estatistica) & (TJ["periodo"] == periodo)].copy()
    d["mandante"] = pd.to_numeric(d["mandante"], errors="coerce")
    d["visitante"] = pd.to_numeric(d["visitante"], errors="coerce")
    d = d.merge(P[["jogo_id", "mandante", "visitante", "campeonato"]], on="jogo_id", suffixes=("_val", "_time"))
    d = d[d["campeonato"] == campeonato]
    col_time = "mandante_time" if lado == "mandante" else "visitante_time"
    sub = d[d[col_time] == time].copy()
    sub["valor"] = sub["mandante_val"] + sub["visitante_val"]
    return sub[["valor"]].dropna()


def _ultimos_jogos(time_nome, n=5):
    """Ultimos N jogos do time (qualquer campeonato, qualquer mando) --
    mesma janela do analise.momento(), mas sem sys.exit (a varredura nao
    pode travar o relatorio inteiro so porque um time nao bate 100% com a
    grafia do historico local -- nesse caso melhor avisar "sem dado" e
    seguir pros outros mercados). Retorna DataFrame vazio se nao achar."""
    jogos = P[(P["mandante"] == time_nome) | (P["visitante"] == time_nome)]
    return jogos.sort_values("data_utc", ascending=False).head(n).copy()


def _momento_linha(time_nome, estatistica, periodo, linha, n=5):
    """Frequencia com que `time_nome` bateu a linha EXATA do mercado sendo
    avaliado (normalmente X.5) nos ultimos N jogos, qualquer campeonato --
    complementa `_linhas_destaque` (que so classifica contra LINHAS_MOMENTO,
    inteiras fixas) com a linha real que a casa esta oferecendo. Retorna
    (acertos, total) ou None se nao ha jogo suficiente na base.

    Criado 17/08/2026 depois do bilhete "Corinthians +4,5 escanteios"
    perder com o time ja vindo de 3,6 escanteios/jogo nos 5 anteriores --
    dado que existia na base e nao foi consultado porque o lote automatico
    nunca chamava momento(). Ver CONTEXTO.md, "Diagnostico pos-bilhete" e
    "Criterios de recomendacao combinados" (regra dura, momento obrigatorio)."""
    jogos = _ultimos_jogos(time_nome, n)
    if jogos.empty:
        return None
    valores = []
    for _, jg in jogos.iterrows():
        lado_col = "mandante" if jg["mandante"] == time_nome else "visitante"
        sub = TJ[(TJ["jogo_id"] == jg["jogo_id"]) & (TJ["estatistica"] == estatistica) & (TJ["periodo"] == periodo)]
        if sub.empty:
            continue
        val = pd.to_numeric(sub.iloc[0][lado_col], errors="coerce")
        if pd.notna(val):
            valores.append(val)
    if not valores:
        return None
    acertos = sum(1 for v in valores if v > linha)
    return acertos, len(valores)


LIMIAR_MOMENTO_BAIXO = 0.40  # <=2 de 5 -- momento aponta pra "menos", ver contra-odd
LIMIAR_MOMENTO_MIN_JOGOS = 3  # mesmo piso de MIN_JOGOS_CLASSIFICACAO (analise.py), nao falar nada com menos que isso


def _print_momento_linha(time_nome, estatistica, periodo, linha, resultado_avaliacao, n=5):
    """Imprime a checagem de momento pra linha exata logo abaixo do
    avaliar_2way correspondente, e avisa alto quando diverge muito do
    numero historico/shrinkage que a avaliacao usou -- ver _momento_linha.

    Regra do Gabriel (17/08/2026): quando o momento nao bate com o lado
    "mais" sendo avaliado, o objetivo NAO e so descartar essa odd -- e
    olhar o valor da CONTRA-ODD (o lado "menos" da mesma linha), porque um
    time em baixa producao recente e evidencia A FAVOR do "menos", nao so
    contra o "mais". Caso que motivou isso: bilhete "Corinthians +4,5
    escanteios" perdeu com o time ja vindo de 3,6 escanteios/jogo -- o
    processo antigo so descartaria o "mais", sem nunca chegar a olhar se
    "Corinthians -4,5" tinha preco bom."""
    momento = _momento_linha(time_nome, estatistica, periodo, linha, n)
    if momento is None:
        print(f"    [MOMENTO ULTIMOS {n}] {time_nome}: sem jogo suficiente na base pra checar essa linha")
        return
    acertos, total = momento
    pct = acertos / total * 100
    aviso = ""
    if resultado_avaliacao and resultado_avaliacao.get("marcou"):
        hist_pct = resultado_avaliacao["emp"] * 100
        if abs(pct - hist_pct) >= 25:
            aviso = (f" -- ATENCAO: diverge {abs(pct - hist_pct):.0f}pp do numero historico usado na "
                     f"avaliacao acima (regra dura CONTEXTO.md 17/08/2026: momento atual pesa mais)")
    print(f"    [MOMENTO ULTIMOS {total}] {time_nome}: {acertos}/{total} > {linha} ({pct:.0f}%){aviso}")

    contradiz_historico = resultado_avaliacao and resultado_avaliacao.get("gap_pp", 0) > 0
    if (total >= LIMIAR_MOMENTO_MIN_JOGOS and pct / 100 <= LIMIAR_MOMENTO_BAIXO
            and contradiz_historico and resultado_avaliacao.get("fair_menos") is not None):
        # so dispara quando o BRUTO favorecia "mais" (gap_pp>0) -- se o historico ja
        # favorecia "menos" (gap_pp<=0), a propria linha acima ja aponta pra la, repetir
        # aqui so seria ruido. O caso que interessa e a contradicao de verdade: historico
        # recomendaria "mais", momento diz que o time nao anda produzindo isso.
        fair_menos = resultado_avaliacao["fair_menos"] * 100
        o_menos = resultado_avaliacao["o_menos"]
        print(f"    [CONTRA-ODD] {time_nome} menos de {linha}: fair={fair_menos:.1f}% odd_oferecida={o_menos} "
              f"-- historico apontava 'mais' mas momento recente ({acertos}/{total}) contradiz isso; "
              f"checar se o preco do 'menos' compensa (amostra de momento pequena, n={total} -- nao e "
              f"avaliacao estatistica formal como a linha BRUTO acima)")


def _secao_momento_confronto(mandante, visitante, n=5):
    print(f"\n========== MOMENTO / CONFRONTO DIRETO (checagem OBRIGATORIA -- CONTEXTO.md 17/08/2026) ==========")
    for time_nome in (mandante, visitante):
        jogos_t = _ultimos_jogos(time_nome, n)
        print(f"--- momento (ultimos {len(jogos_t)} jogos, qualquer campeonato): {time_nome} ---")
        if jogos_t.empty:
            print("  sem jogo encontrado na base pra esse time -- checar grafia")
            continue
        destaques = _linhas_destaque(jogos_t, TJ, time_nome)
        _print_destaques(time_nome, destaques, rotulo="ultimos jogos")

    jogos_h2h = _jogos_confronto(P, mandante, visitante, n)
    print(f"--- confronto direto (ultimos {len(jogos_h2h)} jogos entre os dois) ---")
    if jogos_h2h.empty:
        print("  nenhum confronto direto encontrado na base")
    else:
        for time_nome in (mandante, visitante):
            destaques = _linhas_destaque(jogos_h2h, TJ, time_nome)
            print(f"  {time_nome}:")
            _print_destaques(time_nome, destaques, rotulo="confrontos diretos")

    print("\nAVISO: momento/confronto direto sao o sinal PRIMARIO do funil (CONTEXTO.md, criterio 1). "
          "Se contradizerem a varredura estatistica abaixo (media historica ampla alta mas momento "
          "recente baixo, por exemplo), o momento atual pesa mais -- nao ignorar essa secao antes de "
          "considerar qualquer bilhete dos mercados abaixo.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("liga", choices=["brasileirao", "liga-argentina", "liga-mx-apertura", "libertadores"])
    ap.add_argument("mandante")
    ap.add_argument("visitante")
    args = ap.parse_args()

    campeonato = COMPETICOES[args.liga][1]

    evento = buscar_evento(args.liga, args.mandante, args.visitante)
    if evento is None:
        sys.exit(f"Nao achei (ou achei mais de um) jogo batendo com '{args.mandante}' x "
                  f"'{args.visitante}' na liga {args.liga}. Confira o nome ou use odds_api.eventos() "
                  "pra listar manualmente.")
    print(f"Jogo encontrado: {evento['home']} x {evento['away']} ({evento['date']}, id={evento['id']})")
    print(f"(historico filtrado por campeonato='{campeonato}' -- jogos de outra competicao NAO entram na serie)\n")

    print("========== DESFALQUES / AUSENCIAS (Sofascore, ver CONTEXTO.md 10/08/2026) ==========")
    ev_sofa = buscar_evento_futuro(args.liga, args.mandante, args.visitante)
    if ev_sofa is None:
        print("  jogo nao encontrado no Sofascore (nome pode ter grafia diferente do usado ali)")
    else:
        d = desfalques(ev_sofa["id"])
        if d is None:
            print("  sem dado de escalacao disponivel ainda")
        else:
            status = "CONFIRMADA" if d["confirmado"] else "projecao com base em lesao/suspensao conhecida, AINDA NAO CONFIRMADA"
            print(f"  (escalacao: {status})")
            for lado, nome_time in [("mandante", args.mandante), ("visitante", args.visitante)]:
                if d[lado]:
                    print(f"  {nome_time}:")
                    for j in d[lado]:
                        print(f"    - {j['jogador']} ({j['posicao']}) -- {j['motivo']}")
                else:
                    print(f"  {nome_time}: sem desfalque listado")

    _secao_momento_confronto(args.mandante, args.visitante)

    mercados = odds_evento(evento["id"])

    print("\n========== ESCANTEIO POR TIME (mercado direto) ==========")
    esc = escanteios_time(mercados)
    for lado, time_nome in [("mandante", args.mandante), ("visitante", args.visitante)]:
        if lado not in esc:
            print(f"  [{lado}] mercado nao disponivel")
            continue
        linha, o_mais, o_menos = esc[lado]
        s = serie("Corner kicks", time_nome, lado, "ALL", campeonato)
        p0_mais, _ = p0_populacao(TJ, P, "Corner kicks", "ALL", linha)
        resultado = avaliar_2way(f"{time_nome}-ESC", s, linha, float(o_mais), float(o_menos),
                     n_linhas_escada=1, estatistica="Corner kicks", periodo="ALL", p0_mais=p0_mais)
        _print_momento_linha(time_nome, "Corner kicks", "ALL", linha, resultado)

    print("\n========== ESCANTEIO 1T COMBINADO (mercado direto, nao separa time -- serie combinada nao validada em backtest) ==========")
    esc_1t = escanteios_1t_combinado(mercados)
    if esc_1t:
        linha, o_mais, o_menos = esc_1t
        for lado, time_nome in [("mandante", args.mandante), ("visitante", args.visitante)]:
            sub = serie_combinada("Corner kicks", "1ST", time_nome, lado, campeonato)
            avaliar_2way(f"{time_nome}-ESC1T-COMBINADO", sub, linha, float(o_mais), float(o_menos), n_linhas_escada=1)
    else:
        print("  mercado nao disponivel")

    print("\n========== CARTAO COMBINADO (mercado direto) ==========")
    # Corrigido 24/08/2026: ate aqui so imprimia a odd, nunca comparava contra
    # o historico -- cartao tinha ZERO cobertura no pipeline automatico apesar
    # de ter a 2a melhor taxa de acerto historica do log (60,0%, atras so de
    # gols 61,5%, contra 43,2% de escanteio) -- ver CONTEXTO.md, "Escanteio
    # performa pior que gols/cartao". Mesmo padrao do ESCANTEIO 1T COMBINADO
    # acima: serie por perspectiva de cada time (nao a dupla especifica), sem
    # shrinkage (nao validado pra serie combinada, mesma cautela ja aplicada
    # la em cima).
    cart = cartoes_combinado(mercados)
    if cart:
        linha, o_mais, o_menos = cart
        for lado, time_nome in [("mandante", args.mandante), ("visitante", args.visitante)]:
            sub = serie_combinada("Yellow cards", "ALL", time_nome, lado, campeonato)
            resultado = avaliar_2way(f"{time_nome}-CARTAO-COMBINADO", sub, linha, float(o_mais), float(o_menos), n_linhas_escada=1)
            _print_momento_linha(time_nome, "Yellow cards", "ALL", linha, resultado)
    else:
        print("  mercado nao disponivel")

    print("\n========== CARTAO POR TIME (ESTIMATIVA -- ver aviso em odds_api.cartoes_time_estimado) ==========")
    est = cartoes_time_estimado(mercados, args.mandante, args.visitante)
    if est:
        linha_m, linha_v, n_m, n_v = est
        print(f"  {args.mandante}: linha estimada ~{linha_m} (n_jogadores_mapeados={n_m})")
        print(f"  {args.visitante}: linha estimada ~{linha_v} (n_jogadores_mapeados={n_v})")
        print("  AVISO: estimativa aproximada (proporcao via prop de jogador), nao mercado direto -- "
              "usar so como referencia, nao pra decidir bilhete sozinha.")
    else:
        print("  nao foi possivel estimar (mercado direto ou props de jogador faltando)")

    print("\n========== DEFESAS DE GOLEIRO (mercado direto, escada completa, shrinkage m=35) ==========")
    print("  AVISO: serie historica e por TIME (nao existe goleiro-por-goleiro em time_jogo.csv) -- "
          "assume que o goleiro titular atual concentra a maior parte dos jogos historicos do time. "
          "Time trocando de goleiro titular recentemente invalida essa aproximacao.")
    gks = defesas_goleiro(mercados)
    times_jogo = {"mandante": args.mandante, "visitante": args.visitante}
    for gk, linhas in gks.items():
        time_gk = _time_do_jogador(_normalizar(gk), [args.mandante, args.visitante])
        lado_gk = next((lado for lado, nome in times_jogo.items() if time_gk == nome), None)
        if lado_gk is None:
            print(f"  [{gk}] nao consegui mapear pro time (nome ambiguo ou fora do historico) -- pulando")
            continue
        p0_mais, _ = p0_populacao(TJ, P, "Goalkeeper saves", "ALL", linhas[0][0] if linhas else 0)
        s = serie("Goalkeeper saves", times_jogo[lado_gk], lado_gk, "ALL", campeonato)
        for linha, o_mais, o_menos in sorted(linhas, key=lambda x: x[0] or 0):
            if o_mais is None or o_menos is None:
                continue
            p0_l, _ = p0_populacao(TJ, P, "Goalkeeper saves", "ALL", linha)
            avaliar_2way(f"{gk} ({times_jogo[lado_gk]})-GOLEIRO", s, linha, float(o_mais), float(o_menos),
                         n_linhas_escada=len(linhas), estatistica="Goalkeeper saves", periodo="ALL", p0_mais=p0_l)

    print("\n========== GOLS (mercado direto 'Totals', modelo Poisson ataque/defesa por MLE) ==========")
    print("  AVISO: probabilidade vem de MODELO (nao de frequencia empirica) -- sem erro padrao formal "
          "calculado ainda, diferente de todo outro mercado desse relatorio. Validado em backtest so pra "
          "GOLS POR TIME (mandante/visitante separado, nao a soma) -- +2,6% Brasileirao, +0,4% Liga "
          "Argentina de reducao de erro sobre a media da liga sem ajuste por time. Gap grande e sinal, "
          "nao certeza estatistica -- ver CONTEXTO.md, secao 'Modelo de gols'.")
    try:
        modelo_gols = ajustar_modelo(campeonato)
        lam_m, lam_v = prever_jogo(modelo_gols, args.mandante, args.visitante)
    except ValueError as e:
        lam_m = lam_v = None
        print(f"  nao foi possivel ajustar o modelo: {e}")
    if lam_m is None and lam_v is None:
        pass
    elif lam_m is None:
        print(f"  {args.mandante} ou {args.visitante} sem jogo suficiente em '{campeonato}' pro modelo")
    else:
        print(f"  gols esperados: {args.mandante}={lam_m:.2f}  {args.visitante}={lam_v:.2f}  "
              f"total={lam_m + lam_v:.2f}")
        por_time = gols_time(mercados)
        for lado, lam_time, nome_time in [("mandante", lam_m, args.mandante), ("visitante", lam_v, args.visitante)]:
            ladder = por_time.get(lado, [])
            if not ladder:
                print(f"  [{lado}] {nome_time}: mercado 'Team Total Goals' nao disponivel pra esse jogo ainda")
                continue
            for linha, o_mais, o_menos in ladder:
                if o_mais is None or o_menos is None or linha is None:
                    continue
                p_modelo = prob_time(lam_time, linha)
                fair, _ = devig_2way(float(o_mais), float(o_menos))
                gap = (p_modelo - fair[0]) * 100
                marca = " <---" if abs(gap) >= 6 else ""
                print(f"  [{lado}] {nome_time} >{linha}: modelo={p_modelo*100:5.1f}% fair={fair[0]*100:5.1f}% "
                      f"gap={gap:+5.1f}pp odd={o_mais}{marca}")
        btts = ambos_marcam(mercados)
        if btts and btts[0] and btts[1]:
            odd_sim, odd_nao = btts
            fair_btts, _ = devig_2way(float(odd_sim), float(odd_nao))
            p_btts = prob_ambos_marcam(lam_m, lam_v)
            gap_btts = (p_btts - fair_btts[0]) * 100
            marca = " <---" if abs(gap_btts) >= 6 else ""
            print(f"  Ambos marcam: modelo={p_btts*100:.1f}% fair={fair_btts[0]*100:.1f}% "
                  f"gap={gap_btts:+.1f}pp odd={odd_sim}{marca} "
                  f"(sem correcao Dixon-Coles de correlacao -- ver aviso em modelo_gols.py)")
        else:
            print("  mercado 'Both Teams To Score' nao disponivel")

    print("\n========== CHUTES POR TIME ==========")
    print("  NAO disponivel nessa API (so tem chutes por jogador) -- continua precisando de print manual.")


if __name__ == "__main__":
    main()
