<#
.SYNOPSIS
  Compila el ejecutable único Windows (dist\ID3000_Inspire_Migrator.exe) con PyInstaller.
.DESCRIPTION
  Crea/reutiliza un entorno virtual aislado (.venv-build), ejecuta los tests unitarios
  anonimizados, instala PyInstaller si falta y compila usando migrator.spec.
#>
param(
    [string]$PythonExe = "",
    [switch]$SkipTests,
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

# 1. Localizar intérprete Python (preferencia: parámetro, 3.12/3.13 estable, 3.15, PATH)
if (-not $PythonExe) {
    $candidates = @(
        "C:\Python312\python.exe",
        "C:\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "C:\Python315\python.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $PythonExe = $c; break }
    }
    if (-not $PythonExe) {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($cmd) { $PythonExe = $cmd.Source }
    }
}
if (-not $PythonExe) {
    throw "No se encontró un intérprete de Python válido. Pasa -PythonExe <ruta\python.exe>."
}

Write-Host "[INFO] Usando Python: $PythonExe" -ForegroundColor Cyan
& $PythonExe --version

# 2. Ejecutar suite de pruebas unitarias anonimizadas
if (-not $SkipTests) {
    Write-Host "`n[1/4] Ejecutando pruebas unitarias..." -ForegroundColor Cyan
    & $PythonExe -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw "Fallaron las pruebas unitarias. Compilación cancelada." }
}

# 3. Preparar entorno virtual aislado de compilación
$VenvDir = Join-Path $RepoRoot ".venv-build"
$VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
if ($Clean -and (Test-Path $VenvDir)) {
    Remove-Item -Recurse -Force $VenvDir
}
if (-not (Test-Path $VenvPy)) {
    Write-Host "`n[2/4] Creando entorno virtual de compilación (.venv-build)..." -ForegroundColor Cyan
    & $PythonExe -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "No se pudo crear .venv-build." }
}

Write-Host "`n[3/4] Comprobando PyInstaller en .venv-build..." -ForegroundColor Cyan
$PyInstExe = Join-Path $VenvDir "Scripts\pyinstaller.exe"
if (-not (Test-Path $PyInstExe)) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $VenvPy -m pip install --upgrade pip
    & $VenvPy -m pip install pyinstaller
    $pipExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($pipExit -ne 0 -or -not (Test-Path $PyInstExe)) {
        throw "No se pudo instalar PyInstaller. Si usas Python 3.15 sin wheel publicado, instala Python 3.12 o 3.13 y vuelve a ejecutar."
    }
}
& $VenvPy -c "import PyInstaller; print('PyInstaller', PyInstaller.__version__)"

# 4. Compilar ejecutable único
Write-Host "`n[4/4] Compilando dist\ID3000_Inspire_Migrator.exe..." -ForegroundColor Cyan
if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
if (Test-Path "dist")  { Remove-Item -Recurse -Force "dist" }

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $VenvPy -m PyInstaller --clean --noconfirm migrator.spec
$buildExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($buildExit -ne 0) { throw "PyInstaller finalizó con error ($buildExit)." }

$ExePath = Join-Path $RepoRoot "dist\ID3000_Inspire_Migrator.exe"
if (-not (Test-Path $ExePath)) { throw "No se generó $ExePath." }

$sizeMB = [Math]::Round((Get-Item $ExePath).Length / 1MB, 2)
Write-Host "`n[OK] Ejecutable generado correctamente:" -ForegroundColor Green
Write-Host "     $ExePath ($sizeMB MB)" -ForegroundColor Green
