param([ValidateSet('start','stop','logs','status','build')][string]$Action='start')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$compose = @('compose','-p','campus-full','-f','compose.registry.yaml','-f','compose.full.yaml','--profile','tools')
function Invoke-FullStep {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed ($LASTEXITCODE)" }
}
switch ($Action) {
    stop { Invoke-FullStep docker ($compose + 'down'); return }
    logs { Invoke-FullStep docker ($compose + @('logs','--tail','80')); return }
    status { Invoke-FullStep docker ($compose + 'ps'); return }
}
if ($Action -eq 'build' -or !(Test-Path 'runtime/full-dist/index.html') -or !(Test-Path 'build/contracts_Registry_sol_Registry.bin')) {
    Invoke-FullStep npm.cmd @('install','--no-audit','--no-fund','--ignore-scripts','--no-save')
    Invoke-FullStep npm.cmd @('run','contract')
    Invoke-FullStep npm.cmd @('run','build','--','--outDir','../runtime/full-dist')
}
& ./chain/registry/prepare.ps1
& ./scripts/full_weights.ps1
New-Item -ItemType Directory -Force runtime/full | Out-Null
$images = docker image ls --format '{{.Repository}}:{{.Tag}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop first.' }
if ($Action -eq 'build' -or $images -notcontains 'campus-m3-air:dev' -or $images -notcontains 'campus-full-models:latest') {
    Invoke-FullStep docker ($compose + @('build','air','models'))
}
Invoke-FullStep docker ($compose + @('up','--no-build','--pull','missing','-d','--wait','--wait-timeout','1500'))
Write-Host 'http://127.0.0.1:18089/    Passwords: runtime/full/accounts.json'
