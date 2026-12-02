$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$Python = if ($env:N110_PYTHON) { $env:N110_PYTHON } else { '.venv\Scripts\python.exe' }
$Icon = 'resources\icons\phone.ico'
& $Python -m PyInstaller --clean --noconfirm --onefile --windowed `
    --name Nokia110Explorer --icon $Icon --add-data 'resources:resources' main.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
