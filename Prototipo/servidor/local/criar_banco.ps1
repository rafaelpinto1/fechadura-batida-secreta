# Cria o usuario e o banco da fechadura no PostgreSQL ja instalado e carrega o esquema e os usuarios (uso SEM Docker).
# Antes: py ..\preparar.py --servidor <IP>  (gera .env e postgres\02_usuarios.sql).
# Pede a senha do superusuario "postgres" (a que voce escolheu ao instalar o PostgreSQL). Pode rodar de novo:
# o esquema usa IF NOT EXISTS e a senha do usuario da fechadura e igualada a do .env (e o que cobre o --renovar).
#   .\criar_banco.ps1

# ---- configuracao (mude aqui, se precisar) -------------------------------------------------------------------------
$PastaPostgres = 'C:\Program Files\PostgreSQL\16'   # se nao existir, usa a versao mais nova encontrada em C:\Program Files\PostgreSQL
$Servidor      = 'localhost'
$Porta         = 5432
$SuperUsuario  = 'postgres'
$PastaServidor = Join-Path $PSScriptRoot '..'
# --------------------------------------------------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
$PastaServidor = (Resolve-Path $PastaServidor).Path

if (-not (Test-Path (Join-Path $PastaPostgres 'bin\psql.exe'))) {
    $achada = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue |
        Where-Object { Test-Path (Join-Path $_.FullName 'bin\psql.exe') } |
        Sort-Object { [int]($_.Name -replace '\D', '') } -Descending | Select-Object -First 1
    if (-not $achada) { throw "psql.exe nao encontrado. Instale o PostgreSQL ou ajuste `$PastaPostgres no topo deste script." }
    Write-Host "PostgreSQL 16 nao encontrado; usando $($achada.FullName)"
    $PastaPostgres = $achada.FullName
}
$psql = Join-Path $PastaPostgres 'bin\psql.exe'

# le o .env (gerado por preparar.py)
$envArq = Join-Path $PastaServidor '.env'
if (-not (Test-Path $envArq)) { throw '.env nao existe: rode py preparar.py --servidor <IP> primeiro.' }
$cfg = @{}
Get-Content $envArq | ForEach-Object { if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2].Trim() } }
foreach ($k in 'POSTGRES_DB', 'POSTGRES_USER', 'POSTGRES_PASSWORD') { if (-not $cfg[$k]) { throw "$k ausente no .env" } }
if ($cfg['POSTGRES_PASSWORD'] -notmatch '^[A-Za-z0-9]+$' -or $cfg['POSTGRES_DB'] -notmatch '^[a-z0-9_]+$' -or $cfg['POSTGRES_USER'] -notmatch '^[a-z0-9_]+$') {
    throw 'valores do .env fora do formato esperado (so letras e numeros)'
}

$usuarios = Join-Path $PastaServidor 'postgres\02_usuarios.sql'
$esquema  = Join-Path $PastaServidor 'postgres\01_esquema.sql'
if (-not (Test-Path $usuarios)) { throw '02_usuarios.sql nao existe: rode py preparar.py primeiro.' }

if ($env:PGSUPERSENHA) {
    $env:PGPASSWORD = $env:PGSUPERSENHA    # uso sem teclado (automacao); fora disso o script pergunta
} else {
    $segura = Read-Host "Senha do superusuario '$SuperUsuario' do PostgreSQL" -AsSecureString
    $ponteiro = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ponteiro) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ponteiro) }
}

try {
    $criar = @'
SELECT format('%s ROLE %I LOGIN PASSWORD %L',
              CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'usuario') THEN 'ALTER' ELSE 'CREATE' END,
              :'usuario', :'senha') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'banco', :'usuario')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'banco') \gexec
'@
    $criar | & $psql -X -q -v ON_ERROR_STOP=1 -h $Servidor -p $Porta -U $SuperUsuario -d postgres `
        -v "usuario=$($cfg['POSTGRES_USER'])" -v "senha=$($cfg['POSTGRES_PASSWORD'])" -v "banco=$($cfg['POSTGRES_DB'])" -f -
    if ($LASTEXITCODE -ne 0) { throw 'falha ao criar o usuario ou o banco' }

    # esquema e usuarios entram como o proprio usuario da fechadura
    $env:PGPASSWORD = $cfg['POSTGRES_PASSWORD']
    foreach ($arq in $esquema, $usuarios) {
        & $psql -X -q -v ON_ERROR_STOP=1 -h $Servidor -p $Porta -U $cfg['POSTGRES_USER'] -d $cfg['POSTGRES_DB'] -f $arq
        if ($LASTEXITCODE -ne 0) { throw "falha ao executar $arq" }
    }
    Write-Host "Banco '$($cfg['POSTGRES_DB'])' pronto em ${Servidor}:${Porta}."
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
