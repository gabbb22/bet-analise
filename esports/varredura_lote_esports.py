# -*- coding: utf-8 -*-
"""
Varre TODOS os jogos futuros de esports com odds ML, pula confrontos que
ja estao em previsoes_esports.csv, e avalia via varredura_esports.avaliar_evento()
-- espelha varredura_lote.py do futebol (12/08/2026): acumular amostra
rapido, sem julgamento humano por jogo, pra medir acertividade antes de
codificar criterio subjetivo. Ver conversa de 15/08/2026.

Diferenca da versao de futebol: aqui o objetivo agora e so ACUMULAR
amostra de previsao x resultado (nao achar candidato de aposta ainda),
entao avaliar_evento() grava TODA avaliacao com amostra suficiente, nao
so as que passam do limiar (ver aviso em varredura_esports.py).

Janela BEM mais curta que o futebol de proposito (1 dia, nao 7): esports
tem muito mais jogo simultaneo que as 4 ligas de futebol cobertas (~60-100
evento pendente por dia entre os 4 jogos, contra uma dezena no futebol),
e a chave da Odds-API e COMPARTILHADA com o futebol (100 req/h no plano
free) -- MAX_EVENTOS e uma segunda trava (nao so a janela de dias) pra
garantir que sobra cota pra outras coletas rodando na mesma hora.

Uso:
    python varredura_lote_esports.py                       # todos os 4 jogos, janela de 1 dia
    python varredura_lote_esports.py --jogos cs2 lol        # so esses 2
    python varredura_lote_esports.py --dias 2 --max-eventos 20
"""
import argparse
import os
import sys

import pandas as pd

from esports_odds import JOGOS_SUPORTADOS, JOGOS_COM_ODDS, eventos
from varredura_esports import avaliar_evento, PREVISOES_PATH

JANELA_DIAS_PADRAO = 1
MAX_EVENTOS_PADRAO = 40


def _ja_avaliados():
    if not os.path.exists(PREVISOES_PATH):
        return set()
    df = pd.read_csv(PREVISOES_PATH)
    return set(df["evento_id"].astype(str).unique())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jogos", nargs="*", choices=sorted(JOGOS_SUPORTADOS), default=None,
                     help="restringe a esses jogos (padrao: todos)")
    ap.add_argument("--dias", type=int, default=JANELA_DIAS_PADRAO,
                     help=f"so avalia evento com apito em ate N dias (padrao {JANELA_DIAS_PADRAO} -- "
                          "curto de proposito, ver aviso no topo sobre cota compartilhada)")
    ap.add_argument("--max-eventos", type=int, default=MAX_EVENTOS_PADRAO,
                     help=f"trava dura de quantos evento avaliar nessa execucao (padrao {MAX_EVENTOS_PADRAO})")
    ap.add_argument("--dias-max-historico", type=int, default=None,
                     help="repassado pra avaliar_evento() -- janela de recencia do historico "
                          "(diferente de --dias, que e janela de quando o JOGO vai acontecer)")
    ap.add_argument("--n-minimo", type=int, default=10)
    args = ap.parse_args()

    jogos_alvo = args.jogos or JOGOS_COM_ODDS
    ja_tenho = _ja_avaliados()
    limite = pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=args.dias)

    total_avaliados = 0
    total_gravados = 0
    for jogo in jogos_alvo:
        print(f"\n########## {jogo} ##########")
        try:
            eventos_do_jogo = eventos(jogo)
        except Exception as e:
            # cota da Odds-API esgotando NO MEIO da execucao e um caso
            # real, ja confirmado ao vivo (16/08/2026) -- sem esse try,
            # eventos(jogo) sem protecao (diferente da avaliacao por
            # evento, que ja tinha try/except) derruba o script inteiro
            # com traceback cru. Uma vez esgotada, TODO jogo restante vai
            # falhar igual (mesma cota compartilhada) -- para tudo, nao
            # so pula esse jogo.
            print(f"\n! parando -- {e}", file=sys.stderr)
            break
        for evento in eventos_do_jogo:
            if total_avaliados >= args.max_eventos:
                print(f"\n(limite de {args.max_eventos} eventos avaliados nessa execucao -- parando "
                      "por aqui, pra sobrar cota da Odds-API pro resto do dia)")
                break
            if evento["status"] != "pending":
                continue
            if str(evento["id"]) in ja_tenho:
                continue
            try:
                data_evento = pd.to_datetime(evento["date"], utc=True)
            except (ValueError, TypeError):
                continue
            if data_evento > limite:
                continue

            print(f"\n--- {evento['home']} x {evento['away']} ({evento['league']['name']}, {evento['date']}) ---")
            total_avaliados += 1
            try:
                avaliacoes = avaliar_evento(jogo, evento, dias_max=args.dias_max_historico,
                                             n_minimo=args.n_minimo, logar=True, verboso=True)
            except Exception as e:
                print(f"  ! erro avaliando esse jogo: {e}", file=sys.stderr)
                continue
            total_gravados += len(avaliacoes)
        else:
            continue
        break

    print(f"\n\n=== {total_avaliados} evento(s) avaliado(s), {total_gravados} previsao(oes) "
          f"gravada(s) em {PREVISOES_PATH} ===")


if __name__ == "__main__":
    main()
