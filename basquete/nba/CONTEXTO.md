# NBA — ainda sem coleta

Pasta reservada. Nenhum dado de NBA foi coletado até agora (16/08/2026) —
`basquete/wnba/` é a única liga de basquete em operação.

Quando a coleta de NBA começar, ver `basquete/CONTEXTO.md` primeiro: o
pipeline atual (`scraper_basquete.py`/`analise_basquete.py`) é 100%
hardcoded pra WNBA (`DIR_DADOS`/`DIR` apontam direto pra
`basquete/wnba/data`, sem parâmetro de liga). Vai precisar de um
parâmetro tipo o `--jogo` que já existe em `scraper_esports.py` antes de
gravar em `basquete/nba/data/` sem misturar com WNBA.
