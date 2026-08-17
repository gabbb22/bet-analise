# -*- coding: utf-8 -*-
"""
Relatorio de 1 tela do estado da coleta -- respondeu na hora a pergunta
que levou ~15min de investigacao manual (cruzar mtime de CSV com lista de
processo do SO) na noite de 13-14/08/2026 (ver CONTEXTO.md, "Esquema de
seguranca"): "a coleta esta rodando, travada, ou parada?"

Uso:
    python status.py
"""
import json
import os
import time

from scraper import LOCK_PATH, STATUS_PATH, LOCK_MAX_IDADE_SEGUNDOS


def _fmt_duracao(segundos):
    if segundos < 60:
        return f"{segundos:.0f}s"
    if segundos < 3600:
        return f"{segundos / 60:.0f}min"
    return f"{segundos / 3600:.1f}h"


def main():
    print("=== STATUS DA COLETA ===\n")

    if not os.path.exists(LOCK_PATH):
        print("Lock: nenhuma coleta em andamento agora.")
    else:
        idade_lock = time.time() - os.path.getmtime(LOCK_PATH)
        if idade_lock > LOCK_MAX_IDADE_SEGUNDOS:
            print(f"Lock: PRESENTE ha {_fmt_duracao(idade_lock)} -- acima do limite de "
                  f"{LOCK_MAX_IDADE_SEGUNDOS / 3600:.0f}h, sera tratado como orfao e "
                  "removido sozinho na proxima vez que scraper.py rodar.")
        else:
            print(f"Lock: presente ha {_fmt_duracao(idade_lock)} (dentro do normal).")

    if not os.path.exists(STATUS_PATH):
        print("\nSem heartbeat registrado ainda (nenhuma coleta rodou desde que essa "
              "feature foi ligada, ou o arquivo foi limpo).")
        return

    with open(STATUS_PATH, encoding="utf-8") as f:
        s = json.load(f)

    idade_status = time.time() - s["atualizado_em"]
    print(f"\nUltima coleta: {s['campeonato']} temporada {s['temporada']}")
    print(f"Jogos processados nessa rodada: {s['jogos_processados']}")
    print(f"Concluida: {'sim' if s['concluido'] else 'nao'}")
    print(f"Ultima atividade: ha {_fmt_duracao(idade_status)} (pid {s['pid']})")

    if not s["concluido"]:
        if idade_status > LOCK_MAX_IDADE_SEGUNDOS:
            print("\nAVISO: mais de 3h sem atividade e nao concluida -- provavel trava "
                  "orfa. Sera auto-corrigida na proxima execucao do scraper.py.")
        elif idade_status > 300:
            print("\nAVISO: mais de 5min sem atividade -- pode estar lenta (bloqueio "
                  "403/429 do Sofascore e normal, causa retry com backoff) ou travada. "
                  "Rode de novo em alguns minutos pra ver se o numero de jogos processados "
                  "avancou antes de assumir que travou.")


if __name__ == "__main__":
    main()
