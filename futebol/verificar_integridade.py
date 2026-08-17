# -*- coding: utf-8 -*-
"""
Verifica integridade dos CSVs principais depois de uma coleta, ANTES de
qualquer commit -- ver CONTEXTO.md, "Esquema de segurança" (13-14/08/2026).

Checa, por arquivo: parseia linha a linha (contagem de campo bate com o
cabeçalho, `jogo_id` -- quando existe -- parseia como inteiro), sem
`jogo_id` duplicado em partidas.csv (onde é chave única; nos outros 3
arquivos várias linhas por jogo é normal, não é bug), e a contagem de
linha nunca DIMINUI vs. a última coleta boa conhecida (baseline em
`data/.integridade_baseline.json`).

Padrão de corrupção CONHECIDO (assinatura exata do incidente de
03/08/2026: escrita concorrente sem lock intercalou bytes de dois jogos
numa linha só, manifestando como `jogo_id` não-numérico ou contagem de
campo errada) -- remove só a(s) linha(s) afetada(s), loga exatamente o
que foi removido, e CONTINUA (mesma decisão manual já tomada uma vez em
03/08, agora automática, decisão do Gabriel em 13/08/2026).

Qualquer outro problema (contagem de linha diminuiu sem motivo
reconhecido, `jogo_id` duplicado, arquivo não abre) NÃO tenta reparo --
sai com erro e trava a etapa, pra não arriscar commitar dado ruim que o
script não sabe consertar direito.

Uso:
    python verificar_integridade.py           # checa e repara padrao conhecido
    python verificar_integridade.py --strict   # so reporta, nao repara nada (dry-run)
"""
import argparse
import csv
import json
import os
import sys

DIR = "futebol/data"
BASELINE_PATH = os.path.join(DIR, ".integridade_baseline.json")

ARQUIVOS = {
    "partidas.csv": {"chave_unica": "jogo_id"},
    "time_jogo.csv": {"chave_unica": None},
    "jogador_jogo.csv": {"chave_unica": None},
    "eventos.csv": {"chave_unica": None},
}


def _ler_linhas(caminho):
    """Le o CSV linha a linha via csv.reader puro (nao pandas -- pandas
    pode mascarar linha malformada em vez de sinalizar). Retorna
    (cabecalho, linhas_ok, linhas_ruins) -- linha_ruim = contagem de
    campo != cabecalho, ou (se existir coluna jogo_id) jogo_id nao
    parseia como inteiro -- exatamente a assinatura do incidente de
    03/08/2026 (bytes de dois jogos intercalados numa linha)."""
    with open(caminho, encoding="utf-8", newline="") as f:
        leitor = csv.reader(f)
        cabecalho = next(leitor)
        idx_jogo_id = cabecalho.index("jogo_id") if "jogo_id" in cabecalho else None
        ok, ruins = [], []
        for linha in leitor:
            problema = None
            if len(linha) != len(cabecalho):
                problema = f"contagem de campo {len(linha)} != {len(cabecalho)} esperado"
            elif idx_jogo_id is not None:
                try:
                    int(linha[idx_jogo_id])
                except ValueError:
                    problema = f"jogo_id nao-numerico: {linha[idx_jogo_id]!r}"
            (ruins if problema else ok).append((linha, problema))
    return cabecalho, [l for l, _ in ok], ruins


def _carregar_baseline():
    if os.path.exists(BASELINE_PATH):
        with open(BASELINE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _salvar_baseline(contagens):
    with open(BASELINE_PATH, "w", encoding="utf-8") as f:
        json.dump(contagens, f)


def verificar(reparar=True):
    baseline = _carregar_baseline()
    contagens_novas = {}
    problema_desconhecido = False

    for nome, cfg in ARQUIVOS.items():
        caminho = os.path.join(DIR, nome)
        if not os.path.exists(caminho):
            print(f"[{nome}] arquivo nao existe, pulando")
            continue

        try:
            cabecalho, ok, ruins = _ler_linhas(caminho)
        except Exception as e:
            print(f"[{nome}] ERRO ao ler o arquivo: {e}", file=sys.stderr)
            problema_desconhecido = True
            continue

        if ruins:
            print(f"[{nome}] {len(ruins)} linha(s) com padrao de corrupcao CONHECIDO "
                  "(escrita concorrente intercalada, mesma assinatura do incidente de "
                  "03/08/2026):")
            for linha, problema in ruins:
                print(f"    removendo -- {problema}: {linha[:4]}...")
            if reparar:
                with open(caminho, "w", encoding="utf-8", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(cabecalho)
                    w.writerows(ok)
                print(f"[{nome}] {len(ruins)} linha(s) removida(s), arquivo reescrito limpo.")
            else:
                print(f"[{nome}] --strict: nao reparado, so reportado.")

        if cfg["chave_unica"]:
            idx = cabecalho.index(cfg["chave_unica"])
            vistos, dups = set(), 0
            for linha in ok:
                if linha[idx] in vistos:
                    dups += 1
                vistos.add(linha[idx])
            if dups:
                print(f"[{nome}] ERRO: {dups} '{cfg['chave_unica']}' duplicado(s) -- "
                      "nao bate o padrao conhecido, nao reparando sozinho.", file=sys.stderr)
                problema_desconhecido = True

        n_final = len(ok)
        contagens_novas[nome] = n_final
        n_baseline = baseline.get(nome)
        if n_baseline is not None and n_final < n_baseline:
            print(f"[{nome}] ERRO: {n_final} linhas agora, {n_baseline} na ultima coleta "
                  "boa -- contagem NAO PODE diminuir sem motivo reconhecido.", file=sys.stderr)
            problema_desconhecido = True
        elif n_baseline is None:
            print(f"[{nome}] OK -- {n_final} linhas (primeira verificacao, sem baseline anterior)")
        else:
            print(f"[{nome}] OK -- {n_final} linhas ({n_final - n_baseline:+d} vs. ultima coleta boa)")

    if problema_desconhecido:
        print("\nFALHOU: problema NAO reconhecido encontrado -- baseline nao atualizado, "
              "nao prosseguir pro commit. Precisa de investigacao manual.", file=sys.stderr)
        return False

    if reparar:
        _salvar_baseline(contagens_novas)
    print("\nOK -- integridade confirmada" + (", baseline atualizado." if reparar else " (--strict, baseline nao tocado)."))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="so reporta, nao repara nem atualiza baseline")
    a = ap.parse_args()
    ok = verificar(reparar=not a.strict)
    sys.exit(0 if ok else 1)
