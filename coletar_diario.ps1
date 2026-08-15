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

"=== coleta diaria local iniciada em $(Get-Date) ===" | Tee-Object -FilePath $log -Append

foreach ($liga in $ligas) {
    "=== $liga ===" | Tee-Object -FilePath $log -Append
    python scraper.py --campeonato $liga 2>&1 | Tee-Object -FilePath $log -Append
}

"=== verificando integridade ===" | Tee-Object -FilePath $log -Append
python verificar_integridade.py 2>&1 | Tee-Object -FilePath $log -Append

if ($LASTEXITCODE -ne 0) {
    "FALHOU: integridade encontrou problema nao reconhecido -- NAO commitando. Ver $log e investigar manualmente." | Tee-Object -FilePath $log -Append
    exit 1
}

git add data/
git diff --staged --quiet
if ($LASTEXITCODE -eq 0) {
    "Nada novo hoje." | Tee-Object -FilePath $log -Append
} else {
    git commit -m "dados: coleta local $(Get-Date -Format 'yyyy-MM-dd')" | Tee-Object -FilePath $log -Append
    git push 2>&1 | Tee-Object -FilePath $log -Append
}

"=== coleta diaria local terminada em $(Get-Date) ===" | Tee-Object -FilePath $log -Append
