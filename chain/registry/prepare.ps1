# Fetch only versioned Air x86_64 assets and check cached files before building.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$cache = Join-Path $root 'runtime/air3'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
$assets = @(
    @('air.tgz', '2813E97B75A456266FE761B5D8D66351A44EE8EF84C7830F7C27232B47A2566C', 'https://github.com/FISCO-BCOS/FISCO-BCOS/releases/download/v3.17.0/fisco-bcos-linux-x86_64.tar.gz'),
    @('tassl.tgz', '97700126DF491B4AE15AFAE1BAD99979390DED5D7D1655632E00B40003A9A9E8', 'https://github.com/FISCO-BCOS/TASSL/releases/download/V_1.4/tassl-1.1.1b-linux-x86_64.tar.gz'),
    @('libbcos-c-sdk.so', 'B26C984491D65F16E860CB6B5F28CBF674FEB3641F5147F4D3F8877899D5B2F1', 'https://github.com/FISCO-BCOS/bcos-c-sdk/releases/download/v3.7.0/libbcos-c-sdk.so'),
    @('build_chain.sh', '7656CA5C72C45ACCD0D2754ED2ECEE96F46D03B4D21DA979E9C38B40E16CC4B9', 'https://raw.githubusercontent.com/FISCO-BCOS/FISCO-BCOS/v3.17.0/tools/BcosAirBuilder/build_chain.sh'),
    @('get_account.sh', 'B5ED2B5AB820098B26FFA7168C001502CEEAC83C76566B5DE0DA3474C935D6DC', 'https://raw.githubusercontent.com/FISCO-BCOS/console/v3.7.0/tools/get_account.sh')
)
foreach ($asset in $assets) {
    $name, $digest, $url = $asset
    $file = Join-Path $cache $name
    if (-not (Test-Path -LiteralPath $file)) {
        $temporary = $file + '.part'
        curl.exe --http1.1 -fsSL --retry 4 --retry-all-errors -o $temporary $url
        if ($LASTEXITCODE -ne 0) { throw "Download failed for $name" }
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $temporary).Hash -ne $digest) {
            throw "Unexpected SHA256 for $name"
        }
        Move-Item -LiteralPath $temporary -Destination $file
    }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash -ne $digest) {
        throw "Unexpected SHA256 for cached $name"
    }
    Write-Output "OK $name"
}
