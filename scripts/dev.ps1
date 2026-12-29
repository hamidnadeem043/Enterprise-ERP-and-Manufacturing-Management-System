<#
.SYNOPSIS
    Cross-task developer helper for Windows PowerShell (mirrors Makefile targets).
.EXAMPLE
    .\scripts\dev.ps1 -Task setup
    .\scripts\dev.ps1 -Task test
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("setup", "run", "down", "logs", "migrate", "seed", "demo", "bench-up", "bench-down", "test", "test-local-sqlite", "lint", "schema")]
    [string]$Task
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

function Get-BackendPython {
    foreach ($candidate in @("backend\.venv\Scripts\python.exe", "backend\.venv\bin\python.exe")) {
        $venvPython = Join-Path $RepoRoot $candidate
        if (Test-Path $venvPython) {
            return $venvPython
        }
    }
    $msysPython = "C:\msys64\ucrt64\bin\python3.12.exe"
    if (Test-Path $msysPython) {
        return $msysPython
    }
    return "python"
}

try {
    switch ($Task) {
        "setup" {
            if (-not (Test-Path ".env")) {
                Copy-Item ".env.example" ".env"
                Write-Host "Created .env from .env.example -- replace CHANGE_ME values before running."
            }
            docker compose build
        }
        "run" {
            docker compose up -d --build
        }
        "down" {
            docker compose down
        }
        "logs" {
            docker compose logs -f --tail=100
        }
        "migrate" {
            docker compose exec backend python manage.py migrate
        }
        "seed" {
            docker compose exec backend python manage.py seed_demo_data
        }
        "demo" {
            docker compose down -v
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            docker compose up -d --build
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Write-Host "Waiting for backend and PostgreSQL to accept database checks..."
            $ready = $false
            for ($i = 0; $i -lt 30; $i++) {
                docker compose exec -T backend python manage.py check --database default *> $null
                if ($LASTEXITCODE -eq 0) { $ready = $true; break }
                Start-Sleep -Seconds 2
            }
            if (-not $ready) {
                throw "Backend did not become ready within 60 seconds."
            }
            docker compose exec -T backend python manage.py migrate
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            docker compose exec -T backend python manage.py create_initial_admin
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            docker compose exec -T backend python manage.py seed_demo_data
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            docker compose exec -T backend python manage.py seed_dev_users
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Write-Host "Clean demo stack ready at http://localhost:8080 (zero benchmark rows)."
        }
        "bench-up" {
            docker compose -p erp-bench -f docker-compose.bench.yml up -d --build
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            $ready = $false
            for ($i = 0; $i -lt 30; $i++) {
                docker compose -p erp-bench -f docker-compose.bench.yml exec -T backend python manage.py check --database default *> $null
                if ($LASTEXITCODE -eq 0) { $ready = $true; break }
                Start-Sleep -Seconds 2
            }
            if (-not $ready) { throw "Benchmark stack did not become ready within 60 seconds." }
            docker compose -p erp-bench -f docker-compose.bench.yml exec -T backend python manage.py migrate
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            docker compose -p erp-bench -f docker-compose.bench.yml exec -T backend python manage.py create_initial_admin
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "bench-down" {
            docker compose -p erp-bench -f docker-compose.bench.yml down -v
        }
        "test" {
            $py = Get-BackendPython
            Push-Location "backend"
            & $py -m pytest
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Pop-Location

            Push-Location "frontend"
            npm test
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Pop-Location
        }
        "test-local-sqlite" {
            Write-Warning "Running quick local tests on SQLite (:memory:). PostgreSQL tests are excluded; CI runs the full suite on PostgreSQL 16."
            $py = Get-BackendPython
            $env:USE_SQLITE_LOCAL = "1"
            Push-Location "backend"
            & $py -m pytest -m "not postgres"
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Pop-Location

            Push-Location "frontend"
            npm test
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "lint" {
            $py = Get-BackendPython
            Push-Location "backend"
            & $py -m flake8 .
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            & $py -m bandit -r apps config -c pyproject.toml --severity-level medium --confidence-level medium
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Pop-Location

            Push-Location "frontend"
            npm run lint
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            npm run typecheck
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Pop-Location
        }
        "schema" {
            $py = Get-BackendPython
            $env:DJANGO_SETTINGS_MODULE = "config.settings.test"
            $env:USE_SQLITE_LOCAL = "1"
            Push-Location "backend"
            & $py manage.py spectacular --file ../docs/api/openapi.yaml --validate
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            Pop-Location
        }
    }
}
finally {
    Pop-Location
}
