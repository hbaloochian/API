$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dataDir = Join-Path $root 'data'
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null

$base = 'https://raw.githubusercontent.com/sajaddp/list-of-cities-in-Iran/main/dist/json'

Write-Host 'Downloading provinces and counties data...'
Invoke-WebRequest -Uri "$base/provinces.json" -OutFile (Join-Path $dataDir 'provinces.json')
Invoke-WebRequest -Uri "$base/counties.json" -OutFile (Join-Path $dataDir 'counties.json')

Write-Host 'Administrative data downloaded successfully.' -ForegroundColor Green
Write-Host 'Source: sajaddp/list-of-cities-in-Iran'
