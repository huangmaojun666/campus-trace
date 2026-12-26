param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$compose = @('compose','-p','campus-full','-f','compose.registry.yaml','-f','compose.full.yaml','--profile','tools')
$running = docker @compose ps --status running --services
if ($LASTEXITCODE -ne 0 -or $running -notcontains 'runner') {
    throw 'Start the full project before applying the update.'
}
if ($CheckOnly) { Write-Output 'Application service found.'; return }
& npm.cmd run build
if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
& docker @compose up -d --no-deps --force-recreate runner
if ($LASTEXITCODE -ne 0) { throw 'Application restart failed.' }
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 2
    try {
        $schema = Invoke-RestMethod -Uri 'http://127.0.0.1:18089/openapi.json' -TimeoutSec 4
    } catch { continue }
    if ($schema.paths.'/api/v1/experiments/preflight' -and $schema.paths.'/api/v1/documents/publication-summary') {
        # Keep old hashed chunks available to tabs opened before this update.
        Copy-Item -LiteralPath 'dist/assets' -Destination 'runtime/full-dist' -Recurse -Force
        Copy-Item -LiteralPath 'dist/index.html' -Destination 'runtime/full-dist/index.html' -Force
        Write-Output 'Application APIs and frontend updated.'
        return
    }
}
throw 'Updated API was not ready within the expected time. Check the runner logs.'
