param([switch]$InitOnly, [switch]$WithLLM)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path -LiteralPath '.env')) {
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $lines = foreach ($key in @('DB_ADMIN_KEY','API_DB_KEY','WORKER_DB_KEY','REDIS_PASSWORD','JWT_SECRET','MFA_KEY','WEBHOOK_SECRET')) {
            $bytes = New-Object byte[] 32
            $generator.GetBytes($bytes)
            $key + '=' + [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
        }
        [IO.File]::WriteAllLines((Join-Path $PSScriptRoot '.env'),[string[]]$lines,[Text.Encoding]::ASCII)
    } finally { $generator.Dispose() }
    Write-Host 'Created .env with unique secrets. Keep it private and backed up.'
}
if ($InitOnly) { exit 0 }
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop in Linux containers mode first.' }
docker compose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Check your .env file and Docker Compose version.' }
if ($WithLLM) {
    docker compose --profile llm up -d ollama
    if ($LASTEXITCODE -ne 0) { throw 'Could not start Ollama.' }
    for ($i=0; $i -lt 45; $i++) {
        cmd.exe /d /c "docker compose exec -T ollama ollama list >nul 2>&1"
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 2
    }
    docker compose exec -T ollama ollama pull qwen2.5:1.5b
    if ($LASTEXITCODE -ne 0) { throw 'Model download failed. Run without -WithLLM for extractive mode.' }
    $env:GENERATOR = 'ollama'
}
docker compose up --build -d --wait --wait-timeout 240
if ($LASTEXITCODE -ne 0) {
    docker compose ps -a
    throw 'Startup failed. Check docker compose logs --tail 60 setup api worker and check port 8080.'
}
docker compose exec -T api python -m tools.live
if ($LASTEXITCODE -ne 0) { throw 'Services started, but the smoke test failed.' }
Write-Host 'Ready. Open http://localhost:8080 unless you customized ORIGIN.'
