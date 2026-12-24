$ErrorActionPreference = 'Stop'
foreach ($name in 'Qwen/Qwen3-Reranker-0.6B','Qwen/Qwen2.5-0.5B-Instruct','BAAI/bge-small-zh-v1.5') {
    $dir = Join-Path "$PSScriptRoot/../runtime/weights" $name
    New-Item -ItemType Directory -Force $dir | Out-Null
    $files = @('model.safetensors','config.json','tokenizer.json','tokenizer_config.json')
    if ($name.StartsWith('Qwen')) {
        $files += @('generation_config.json','merges.txt','vocab.json')
        $digest = '27cd75a405b9c1b46b59abfd88aaa209e6fed2a1972cde9b70e7659537c5e65b'
        if ($name -eq 'Qwen/Qwen2.5-0.5B-Instruct') {
            $digest = 'fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe'
        }
    } else {
        $files += @('special_tokens_map.json','vocab.txt')
        $digest = '354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026'
    }
    foreach ($file in $files) {
        $target = Join-Path $dir $file
        if (!(Test-Path $target)) {
            Write-Host "Downloading $name/$file"
            curl.exe -fsSL --retry 3 --connect-timeout 20 --speed-limit 1024 --speed-time 60 -C - -o "$target.part" "https://www.modelscope.cn/models/$name/resolve/master/$file"
            if ($LASTEXITCODE -ne 0) { throw "Download failed: $file" }
            if ($file -eq 'model.safetensors' -and (Get-FileHash "$target.part").Hash -ne $digest) { throw "Unexpected hash for $name" }
            Move-Item -LiteralPath "$target.part" -Destination $target
        } elseif ($file -eq 'model.safetensors' -and (Get-FileHash $target).Hash -ne $digest) {
            throw "Unexpected hash for $name"
        }
    }
}
