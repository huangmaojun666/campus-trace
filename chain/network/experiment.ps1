param([ValidateSet('prepare','verify','stop')][string]$Action = 'verify')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
function Invoke-ExperimentCompose {
    docker compose -p campus-m2-experiment -f compose.registry.yaml -f compose.experiment.yaml @args
    if ($LASTEXITCODE -ne 0) { throw "Experiment Compose failed ($LASTEXITCODE)" }
}
Push-Location $root
try {
    if ($Action -eq 'stop') {
        Invoke-ExperimentCompose stop air db
        return
    }
    if ($Action -eq 'prepare') {
        & ./chain/registry/prepare.ps1
        $archive = 'docs/deliverables/registry'
        $hashes = (Get-Content "$archive/registry.json" -Raw -Encoding UTF8 | ConvertFrom-Json).registry.sha256
        New-Item -ItemType Directory -Force -Path build | Out-Null
        foreach ($ext in 'abi','bin') {
            $dest = "build/contracts_Registry_sol_Registry.$ext"
            if (!(Test-Path -LiteralPath $dest)) {
                Copy-Item -LiteralPath "$archive/Registry.$ext" -Destination $dest
            }
            if ((Get-FileHash -LiteralPath $dest).Hash -ne $hashes.$ext) {
                throw "Unexpected contract artifact: $dest"
            }
        }
        Invoke-ExperimentCompose build air
    }
    Invoke-ExperimentCompose up -d --no-build --wait air db
    Invoke-ExperimentCompose run --rm -T runner python -m chain.network.experiment $Action
}
finally {
    Pop-Location
}
