# Inicia o Mosquitto ja instalado, com TLS na porta 8883, usando os arquivos gerados por preparar.py (uso SEM Docker).
# A janela fica aberta mostrando o registro; Ctrl+C para parar.
# Libere a porta 8883 (TCP, entrada) no Firewall do Windows para a placa conseguir chegar ao computador.
#   .\iniciar_mosquitto.ps1

# Se outro programa ja ocupa 127.0.0.1:8883 (ex.: Dell SupportAssist), escute so no IP da rede:
#   .\iniciar_mosquitto.ps1 -Endereco 192.168.0.21     (e inicie o Node-RED com -HostMqtt no mesmo IP)
param([string]$Endereco = '', [int]$Porta = 8883)   # -Porta: use outra (ex.: 8885) se o Windows reservou a 8883 para outro programa

# ---- configuracao (mude aqui, se precisar) -------------------------------------------------------------------------
$PastaMosquitto = 'C:\Program Files\mosquitto'
$PastaServidor  = Join-Path $PSScriptRoot '..'
$PastaDados     = Join-Path $env:LOCALAPPDATA 'fechadura\mosquitto'    # persistencia e conf gerada (fora do repositorio)
$PortaTls       = $Porta
# --------------------------------------------------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
$PastaServidor = (Resolve-Path $PastaServidor).Path
$exe = Join-Path $PastaMosquitto 'mosquitto.exe'
if (-not (Test-Path $exe)) { throw "mosquitto.exe nao encontrado em $PastaMosquitto. Instale o Mosquitto ou ajuste `$PastaMosquitto." }

foreach ($f in 'certs\ca.crt', 'certs\servidor.crt', 'certs\servidor.key', 'mosquitto\senhas', 'mosquitto\acl') {
    if (-not (Test-Path (Join-Path $PastaServidor $f))) { throw "$f nao existe: rode py preparar.py --servidor <IP> primeiro." }
}
New-Item -ItemType Directory -Force -Path $PastaDados | Out-Null

function Barra($caminho) { return ($caminho -replace '\\', '/') }
$conf = @"
# Gerado por iniciar_mosquitto.ps1 (mesmas regras de mosquitto\mosquitto.conf, com caminhos do Windows)
per_listener_settings true
persistence true
persistence_location $(Barra $PastaDados)/
log_dest stdout
log_type error
log_type warning
log_type notice

listener $PortaTls $Endereco
protocol mqtt
allow_anonymous false
password_file $(Barra (Join-Path $PastaServidor 'mosquitto\senhas'))
acl_file $(Barra (Join-Path $PastaServidor 'mosquitto\acl'))
cafile $(Barra (Join-Path $PastaServidor 'certs\ca.crt'))
certfile $(Barra (Join-Path $PastaServidor 'certs\servidor.crt'))
keyfile $(Barra (Join-Path $PastaServidor 'certs\servidor.key'))
tls_version tlsv1.2
require_certificate false
message_size_limit 1024
max_keepalive 120
"@
$confArq = Join-Path $PastaDados 'mosquitto_local.conf'
[IO.File]::WriteAllText($confArq, $conf, (New-Object Text.UTF8Encoding($false)))

Write-Host "Mosquitto na porta $PortaTls (conf: $confArq). Ctrl+C para parar."
& $exe -c $confArq -v
