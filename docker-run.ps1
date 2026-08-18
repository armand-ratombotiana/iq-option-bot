# PowerShell launcher for the AI trading bot stack.
# Usage:
#   .\docker-run.ps1 build    build the image and start the bot
#   .\docker-run.ps1 up       start the bot (existing image)
#   .\docker-run.ps1 down     stop the bot
#   .\docker-run.ps1 logs     tail bot logs
#   .\docker-run.ps1 health   show health status
#   .\docker-run.ps1 monitor  run monitor.py (status + stats + trade summary)
#   .\docker-run.ps1 stack    also start Prometheus/Grafana monitoring stack
param(
    [Parameter(Position = 0)]
    [ValidateSet("build", "up", "down", "logs", "health", "monitor", "stack", "status")]
    [string]$Action = "status"
)

$ErrorActionPreference = "Stop"

function Test-DockerDaemon {
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Docker daemon is not running. Start Docker Desktop first, then retry." -ForegroundColor Red
        Write-Host "Hint: if 'WSL is broken' appears, run from an elevated PowerShell:" -ForegroundColor Yellow
        Write-Host "  wsl --update" -ForegroundColor Yellow
        exit 1
    }
}

switch ($Action) {
    "build" {
        Test-DockerDaemon
        docker compose up -d --build
        Start-Sleep -Seconds 5
        docker compose ps
    }
    "up" {
        Test-DockerDaemon
        docker compose up -d
        Start-Sleep -Seconds 5
        docker compose ps
    }
    "down" { docker compose down }
    "logs" {
        Test-DockerDaemon
        docker compose logs -f --tail 50
    }
    "health" {
        Test-DockerDaemon
        docker inspect --format "{{.State.Health.Status}} (restarts: {{.RestartCount}})" ai_trading_bot
    }
    "monitor" {
        Test-DockerDaemon
        python monitor.py --watch 60
    }
    "stack" {
        Test-DockerDaemon
        docker compose -f docker-compose.monitoring.yml up -d
        Write-Host "Grafana: http://localhost:3000 (admin/admin) | Prometheus: http://localhost:9090" -ForegroundColor Green
    }
    "status" {
        Test-DockerDaemon
        docker compose ps
    }
}
