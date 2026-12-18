<#
.SYNOPSIS
  Inicializa un repositorio Git limpio dentro de ID3000_Inspire_Migrator verificando
  que NO se incluyan archivos de clientes (.mdb, .zip, .xls, .pdf, .csv).
#>
param(
    [string]$RemoteUrl = "",
    [string]$Branch = "main"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] Git no está instalado o no está en el PATH." -ForegroundColor Red
    Write-Host "Instala Git para Windows desde: https://git-scm.com/download/win"
    Write-Host "y vuelve a ejecutar: .\scripts\init_git_repo.ps1"
    exit 1
}

if (-not (Test-Path ".git")) {
    git init -b $Branch
}

git add .

# Auditoría de seguridad: bloquear cualquier archivo de cliente antes del commit
$staged = git diff --cached --name-only
$forbidden = $staged | Where-Object { $_ -match '\.(mdb|ldb|accdb|zip|xls|xlsx|pdf|csv|id3kmap\.json)$' }
if ($forbidden) {
    Write-Host "[ABORTADO] Se detectaron archivos prohibidos en staging:" -ForegroundColor Red
    $forbidden | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
    git reset
    exit 1
}

Write-Host "`nArchivos preparados para el commit inicial ($($staged.Count)):" -ForegroundColor Cyan
$staged | ForEach-Object { Write-Host "  + $_" }

$hasCommit = git rev-parse --verify HEAD 2>$null
if (-not $hasCommit) {
    git commit -m "feat: lanzamiento inicial v1.1.0 Migrador ID3000 -> Inspire E10 (OPAL)"
    git tag -a v1.1.0 -m "Release v1.1.0"
    Write-Host "`n[OK] Commit inicial y etiqueta v1.1.0 creados correctamente." -ForegroundColor Green
} else {
    Write-Host "`n[INFO] El repositorio ya tiene commits. Revisa 'git status' antes de hacer commit." -ForegroundColor Yellow
}

if ($RemoteUrl) {
    git remote remove origin 2>$null
    git remote add origin $RemoteUrl
    Write-Host "`nRemoto configurado: $RemoteUrl" -ForegroundColor Cyan
    Write-Host "Para subir el repositorio ejecuta:"
    Write-Host "  git push -u origin $Branch --tags" -ForegroundColor Green
} else {
    Write-Host "`nSiguiente paso para publicar en GitHub/GitLab:"
    Write-Host "  git remote add origin <URL_DEL_REPOSITORIO>" -ForegroundColor Green
    Write-Host "  git push -u origin $Branch --tags" -ForegroundColor Green
}
