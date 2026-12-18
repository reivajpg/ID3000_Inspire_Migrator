@echo off
setlocal
cd /d "%~dp0"

if exist "C:\Python315\pythonw.exe" (
    start "" "C:\Python315\pythonw.exe" "%~dp0main.py"
    exit /b 0
)

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw "%~dp0main.py"
    exit /b 0
)

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0main.py"
    exit /b 0
)

python "%~dp0main.py"
pause
