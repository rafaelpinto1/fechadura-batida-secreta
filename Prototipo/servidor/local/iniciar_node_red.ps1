# Inicia o Node-RED da fechadura (HTTPS na porta 1880, editor desligado) SEM Docker.
# Antes: instalar_node_red.ps1, criar_banco.ps1 e (em outra janela) iniciar_mosquitto.ps1.
# A janela fica aberta mostrando o registro; Ctrl+C para parar.
#   .\iniciar_node_red.ps1

param([string]$HostMqtt = 'localhost', [string]$PortaMqtt = '8883')   # tem de estar nos nomes do certificado (localhost e 127.0.0.1 sempre estao)

# ---- configuracao (mude aqui, se precisar) -------------------------------------------------------------------------
$PastaServidor = Join-Path $PSScriptRoot '..'
$HostBanco     = 'localhost'
$PortaBanco    = '5432'
$PortaHttps    = '1880'
# --------------------------------------------------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
$PastaServidor = (Resolve-Path $PastaServidor).Path
$pasta = Join-Path $PastaServidor 'nodered'
$red = Join-Path $pasta 'node_modules\node-red\red.js'
if (-not (Test-Path $red)) { throw 'Node-RED nao instalado: rode .\instalar_node_red.ps1.' }
foreach ($f in 'segredos\chaves.json', 'flows_cred.json') {
    if (-not (Test-Path (Join-Path $pasta $f))) { throw "nodered\$f nao existe: rode py preparar.py --servidor <IP> primeiro." }
}

$envArq = Join-Path $PastaServidor '.env'
if (-not (Test-Path $envArq)) { throw '.env nao existe: rode py preparar.py primeiro.' }
$cfg = @{}
Get-Content $envArq | ForEach-Object { if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2].Trim() } }

$env:PGHOST     = $HostBanco
$env:PGPORT     = $PortaBanco
$env:PGDATABASE = $cfg['POSTGRES_DB']
$env:PGUSER     = $cfg['POSTGRES_USER']
$env:PGPASSWORD = $cfg['POSTGRES_PASSWORD']
$env:MQTT_HOST  = $HostMqtt
$env:MQTT_PORT  = $PortaMqtt
$env:CERTS_DIR  = Join-Path $PastaServidor 'certs'
$env:CA_CRT     = Join-Path $PastaServidor 'certs\ca.crt'
$env:FUSO       = $cfg['FUSO']
$env:TZ         = $cfg['FUSO']
$env:PORT       = $PortaHttps

Write-Host "Node-RED: https://localhost:$PortaHttps/painel  (o navegador vai avisar do certificado: ele e da autoridade propria; importe certs\ca.crt para tirar o aviso)"
Push-Location $pasta
try {
    & node $red --settings (Join-Path $pasta 'settings.js') --userDir $pasta
} finally {
    Pop-Location
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
