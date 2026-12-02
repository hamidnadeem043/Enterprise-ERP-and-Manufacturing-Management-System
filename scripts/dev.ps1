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
    [ValidateSet("setup", "run", "down", "logs", "migrate", "seed", "test", "lint", "schema")]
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
                Write-Host "Created .env from .env.example — replace CHANGE_ME values before running."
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
            Write-Host "Synthetic seed command will be populated as domain modules land (Phases 2-7)."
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
        "lint" {
            $py = Get-BackendPython
            Push-Location "backend"
            & $py -m flake8 .
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            & $py -m bandit -r apps config -c pyproject.toml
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
