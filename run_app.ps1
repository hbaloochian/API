$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
if (-not (Test-Path '.venv')) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
Write-Host 'سامانه در نشانی http://127.0.0.1:8000 اجرا می‌شود.' -ForegroundColor Green
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
