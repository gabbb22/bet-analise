# bet-analise

Sistema pessoal de análise estatística para apostas esportivas, dividido em
três modalidades: **Futebol**, **Basquete** e **Esports**. Cada uma vive na
sua própria pasta com dados, scripts e `CONTEXTO.md` próprios — leia o
`CONTEXTO.md` da raiz primeiro, depois o da modalidade que for usar.

## Como colocar de pé

```bash
pip install -r requirements.txt
```

Scripts são sempre rodados a partir da raiz do repo, nunca de dentro da
pasta da modalidade:

```bash
python futebol/scraper.py --rodadas 1 2 3
python futebol/analise.py chutes "Pedro"
python basquete/analise_basquete.py rating
python esports/scraper_esports.py --jogo lol
```

## Estrutura

| Pasta | O que tem |
|---|---|
| `_shared/` | Código usado por mais de uma modalidade (`odds_api.py`, `varredura.py`) |
| `futebol/` | Coleta do Sofascore (Brasileirão + outras ligas), análise, backtest, odds |
| `basquete/` | WNBA (NBA reservada, sem coleta ainda) |
| `esports/` | CS2, LoL, Dota2, Valorant — odds via Odds-API.io, histórico via bo3.gg |

## Automação

- `.github/workflows/coleta.yml` — coleta diária de futebol (06h UTC)
- `.github/workflows/fechamento.yml` — captura de odd de fechamento (30/30min)
- `coletar_diario.ps1` — plano B local (Agendador de Tarefas do Windows),
  cobre futebol + esports; ver comentário no topo do arquivo pra configurar

## Limites que você precisa conhecer

- A API do Sofascore (futebol/basquete) **não é documentada nem oficialmente
  aberta**. Pode mudar sem aviso e quebrar o scraper.
- `requests` puro leva 403 no Sofascore. **Só funciona com `curl_cffi` +
  `impersonate="chrome"`**, que replica a assinatura TLS do navegador.
- GitHub Actions de futebol às vezes fica bloqueado pelo Sofascore (IP de
  datacenter) — ver `futebol/CONTEXTO.md`, "Bloqueio do Sofascore".

## O que falta para virar operação de verdade

Ver "O que falta construir" em cada `CONTEXTO.md` de modalidade. Enquanto o
backtest histórico e o log de apostas não amadurecerem, trate qualquer
sequência boa ou ruim como ruído.
