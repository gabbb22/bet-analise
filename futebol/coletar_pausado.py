# -*- coding: utf-8 -*-
"""
Backfill de temporadas em lotes pequenos com pausa longa entre eles --
criado em 16/08/2026 depois que o bloqueio de ~50h do Sofascore (403
"challenge") liberou e voltou horas depois, batido de novo so com o
volume normal de UMA temporada grande (Premier League 23/24, ~380
jogos). Bater 32 temporadas seguidas de uma vez foi rapido demais.

Abordagem: processa no maximo `--lote` temporadas por execucao (padrao
2), com pausa de `--pausa-min` minutos (padrao 30) ENTRE elas dentro da
mesma execucao, e para -- nao tenta fazer tudo de uma vez. Pra
completar o backfill inteiro, rodar de novo periodicamente (manual ou
via Agendador de Tarefas, ex: a cada poucas horas) ate a fila esvaziar.
Mesmo espirito da cadencia ja documentada pro varredura_lote.py (max
1x/dia) -- evoluir aos poucos em vez de tentar tudo de uma vez.

FILA e a mesma logica de progresso_coleta.py -- ATUALIZAR OS DOIS
JUNTOS se a lista de temporadas faltantes mudar, senao um fica
desatualizado.

Uso:
    python coletar_pausado.py                    # 2 temporadas, pausa 30min entre elas
    python coletar_pausado.py --lote 3 --pausa-min 45
    python coletar_pausado.py --so-listar          # so mostra o que falta, nao coleta nada
"""
import argparse
import subprocess
import sys
import time

FILA = (
    [("premier-league", t) for t in (23, 22, 21)]
    + [("champions-league", t) for t in (24, 23, 22, 21)]
    + [
        (liga, t)
        for liga in ("europa-league", "la-liga", "serie-a", "bundesliga", "ligue-1")
        for t in (25, 24, 23, 22, 21)
    ]
)
# premier-league 23 ficou incompleta no lote anterior (16/08: so 188 de
# ~380 jogos, travou no meio) -- mantida na fila, o scraper e
# idempotente (ids_ja_coletados()) entao so continua de onde parou, nao
# duplica.


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lote", type=int, default=2, help="quantas temporadas processar nessa execucao (padrao 2)")
    ap.add_argument("--pausa-min", type=int, default=30, help="minutos de pausa entre temporadas dentro do lote (padrao 30)")
    ap.add_argument("--so-listar", action="store_true", help="so mostra a fila, nao coleta nada")
    a = ap.parse_args()

    if a.so_listar:
        print(f"{len(FILA)} temporada(s) na fila:")
        for liga, t in FILA:
            print(f"  {liga} {t}")
        return

    lote = FILA[: a.lote]
    if not lote:
        print("Fila vazia -- nada a fazer.")
        return

    print(f"Processando {len(lote)} de {len(FILA)} temporada(s) restantes nessa execucao "
          f"(pausa de {a.pausa_min}min entre elas). Rode de novo mais tarde pra continuar.\n")

    for i, (liga, temporada) in enumerate(lote):
        print(f"=== {liga} {temporada} ({i + 1}/{len(lote)} desse lote) ===")
        r = subprocess.run([sys.executable, "futebol/scraper.py", "--campeonato", liga, "--temporada", str(temporada)])
        if r.returncode != 0:
            print(f"  ! {liga} {temporada} falhou (bloqueio ou outro erro) -- seguindo mesmo assim")
        if i < len(lote) - 1:
            print(f"  ... pausa de {a.pausa_min}min antes da proxima temporada ...")
            time.sleep(a.pausa_min * 60)

    restante = len(FILA) - len(lote)
    print(f"\nLote concluido. {restante} temporada(s) ainda na fila -- rode de novo pra continuar.")


if __name__ == "__main__":
    main()
