# Coleta diaria local -- plano B pro coleta.yml (15/08/2026).
#
# O coleta.yml roda no GitHub Actions, que usa IP de datacenter (Azure).
# Testamos 4 fingerprints de navegador diferentes (Chrome, Firefox,
# Safari, Edge) contra o Sofascore -- todos deram o mesmo 403
# "challenge", igual ao IP de casa bloqueado. Isso descarta fingerprint
# como causa e aponta pra bloqueio de IP/faixa de rede, que pode ser
# estrutural pra qualquer datacenter (nao so um bloqueio temporario que
# vai passar). Rodando daqui (IP residencial), a chance de nao ser
# bloqueado -- ou de um bloqueio ser temporario -- e maior.
#
# Mesma logica do "Rodar scraper" + "Verificar integridade dos dados" +
# "Commitar dados novos" do coleta.yml, mas local. Cada `python
# scraper.py` que falhar NAO trava o loop (PowerShell continua pro
# proximo item do foreach por padrao com comandos externos -- diferente
# do "bash -e" do GitHub Actions, que foi o bug corrigido no commit
# 09d9f4b).
#
# Configurar no Agendador de Tarefas do Windows (Task Scheduler):
#   1. Abrir "Agendador de Tarefas" (Task Scheduler) no menu Iniciar
#   2. "Criar Tarefa Basica..." (Create Basic Task)
#   3. Nome: "Coleta bet-analise diaria"
#   4. Disparador: Diariamente, horario sugerido 08:00 (depois da coleta.yml
#      as 06:00 UTC / 03:00 Brasilia -- da tempo dela tentar primeiro)
#   5. Acao: "Iniciar um programa"
#      Programa/script: powershell.exe
#      Argumentos: -ExecutionPolicy Bypass -File "C:\Users\gabri\Desktop\SISTEMA BET\bet-analise\coletar_diario.ps1"
#   6. Concluir. Testar com botao direito -> Executar, antes de confiar
#      no agendamento sozinho.
#
# ALTERNATIVA (linha de comando, cria a tarefa direto, sem passar pela
# interface grafica -- rodar uma vez no PowerShell como Admin):
#   schtasks /create /tn "Coleta bet-analise diaria" /tr "powershell.exe -ExecutionPolicy Bypass -File \"C:\Users\gabri\Desktop\SISTEMA BET\bet-analise\coletar_diario.ps1\"" /sc daily /st 08:00

Set-Location "C:\Users\gabri\Desktop\SISTEMA BET\bet-analise"

$pastaLogs = "logs_coleta_local"
if (-not (Test-Path $pastaLogs)) {
    New-Item -ItemType Directory -Path $pastaLogs | Out-Null
}
$log = Join-Path $pastaLogs "coleta_$(Get-Date -Format 'yyyy-MM-dd_HHmmss').log"

$ligas = @(
    "brasileirao", "copa-do-brasil", "libertadores", "sul-americana",
    "liga-argentina", "liga-mx-apertura", "liga-mx-clausura", "mls",
    "premier-league", "champions-league", "europa-league",
    "la-liga", "serie-a", "bundesliga", "ligue-1"
)

# Start-Transcript em vez de "2>&1 | Tee-Object" -- redirecionar stderr
# de um processo nativo (python.exe) com "2>&1" faz o PowerShell 5.1
# embrulhar cada linha de stderr num NativeCommandError (aparece em
# vermelho, parece erro fatal mesmo sendo so o aviso normal de retry
# "! 403, tentando de novo..." do scraper). Transcript captura a tela
# inteira sem mexer nos streams do processo -- acharam esse bug ao vivo
# em 15/08/2026 (o aviso normal de 403 aparecia como "NativeCommandError").
Start-Transcript -Path $log -Append | Out-Null

"=== coleta diaria local iniciada em $(Get-Date) ==="

foreach ($liga in $ligas) {
    "=== $liga ==="
    python futebol/scraper.py --campeonato $liga
}

# Esports (API do bo3.gg, ver esports_stats.py/scraper_esports.py, 15/08/2026)
# -- separado do loop de futebol de proposito: falha aqui NAO deve afetar
# o gate de integridade nem o commit/push de dados/ do futebol (por isso
# fica ANTES da checagem de integridade, mas fora dela). data_esports/
# esta no .gitignore (mesmo tratamento que data_footverse/ recebeu quando
# era experimental) -- coleta local so, sem commit automatico, ate a
# fonte provar estabilidade por uns dias.
$jogosEsports = @("cs2", "lol", "valorant", "dota2")
foreach ($jogo in $jogosEsports) {
    "=== esports: $jogo ==="
    python esports/scraper_esports.py --jogo $jogo
}

# Varredura em lote de esports -- acumula previsao x resultado pra
# construir o backtest prospectivo (ver varredura_lote_esports.py,
# conversa de 15/08/2026 sobre criterio de acertividade). Janela e trava
# de eventos ja vem conservadoras por padrao no proprio script (cota da
# Odds-API e compartilhada com o futebol).
"=== varredura em lote de esports ==="
python esports/varredura_lote_esports.py

# Captura bruta de handicap (Spread + handicap de mapa) -- ainda SEM
# avaliar contra o modelo, ver capturar_handicaps.py/reconciliar_handicaps.py
# e conversa de 15/08/2026 (convencao de sinal do hdp nao decifrada ainda).
"=== capturando handicaps brutos (Spread/mapa) ==="
python esports/capturar_handicaps.py
if (Test-Path "esports/handicaps_brutos.csv") {
    python esports/reconciliar_handicaps.py
}

# Fecha o loop: confere as previsoes pendentes contra o historico ja
# recoletado hoje (ver conferir_previsoes.py) -- depois da varredura de
# proposito, pra nao competir com ela por cota no mesmo instante.
if (Test-Path "esports/previsoes_esports.csv") {
    "=== conferindo previsoes de esports ==="
    python esports/conferir_previsoes.py
}

"=== verificando integridade ==="
python futebol/verificar_integridade.py

if ($LASTEXITCODE -ne 0) {
    "FALHOU: integridade encontrou problema nao reconhecido -- NAO commitando. Ver $log e investigar manualmente."
    Stop-Transcript | Out-Null
    exit 1
}

git add futebol/data/
git diff --staged --quiet
if ($LASTEXITCODE -eq 0) {
    "Nada novo hoje."
} else {
    git commit -m "dados: coleta local $(Get-Date -Format 'yyyy-MM-dd')"
    git push
}

"=== coleta diaria local terminada em $(Get-Date) ==="
Stop-Transcript | Out-Null
