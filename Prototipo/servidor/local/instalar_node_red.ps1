# Instala o Node-RED e o modulo pg em servidor\nodered\node_modules (uso SEM Docker).
# Precisa do Node.js e do npm no PATH. Pode rodar de novo sem problema.
#   .\instalar_node_red.ps1

# ---- configuracao (mude aqui, se precisar) -------------------------------------------------------------------------
$PastaNodeRed = Join-Path $PSScriptRoot '..\nodered'
# --------------------------------------------------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
$PastaNodeRed = (Resolve-Path $PastaNodeRed).Path

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js nao encontrado no PATH.' }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm nao encontrado no PATH.' }
Write-Host "Node $(node -v), npm $(npm -v)"

Push-Location $PastaNodeRed
try {
    # package.json (no repositorio) pede node-red ^4 e pg ^8
    npm install --no-fund --no-audit
    if ($LASTEXITCODE -ne 0) { throw "npm install falhou (codigo $LASTEXITCODE)" }
    $versao = (Get-Content (Join-Path $PastaNodeRed 'node_modules\node-red\package.json') -Raw | ConvertFrom-Json).version
    Write-Host "Node-RED $versao instalado em $PastaNodeRed\node_modules"
} finally {
    Pop-Location
}
Write-Host 'Proximo passo: .\criar_banco.ps1, depois .\iniciar_mosquitto.ps1 e .\iniciar_node_red.ps1'
