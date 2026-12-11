$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Static = Join-Path $Root 'static'
$MapDir = Join-Path $Root 'map'
New-Item -ItemType Directory -Force -Path $Static, $MapDir | Out-Null

function Get-File($Url, $Destination, $Label) {
    if (Test-Path $Destination) {
        $Existing = Get-Item $Destination
        if ($Existing.Length -gt 0) {
            Write-Host "$Label already exists; skipping download." -ForegroundColor Green
            return
        }
        Remove-Item $Destination -Force
    }

    $Temporary = "$Destination.download"
    if (Test-Path $Temporary) { Remove-Item $Temporary -Force }
    Write-Host "Downloading $Label ..."
    & curl.exe -L --fail --retry 3 --retry-delay 3 -o $Temporary $Url
    if ($LASTEXITCODE -ne 0 -or !(Test-Path $Temporary) -or (Get-Item $Temporary).Length -eq 0) {
        if (Test-Path $Temporary) { Remove-Item $Temporary -Force }
        throw "Download failed for $Label. Check your internet connection and run this script again."
    }
    Move-Item $Temporary $Destination -Force
}

# Download MapLibre locally; the application does not use a CDN at runtime.
# Download the RTL shaping plugin locally for correctly ordered Persian labels.
Get-File 'https://unpkg.com/@mapbox/mapbox-gl-rtl-text@0.3.0/dist/mapbox-gl-rtl-text.js' (Join-Path $Static 'mapbox-gl-rtl-text.js') 'Persian/Arabic RTL text plugin'

Get-File 'https://unpkg.com/maplibre-gl@5.6.2/dist/maplibre-gl.js' (Join-Path $Static 'maplibre-gl.js') 'MapLibre JavaScript'
Get-File 'https://unpkg.com/maplibre-gl@5.6.2/dist/maplibre-gl.css' (Join-Path $Static 'maplibre-gl.css') 'MapLibre CSS'


# Download prebuilt Noto Sans glyph PBFs. These are required for map labels
# and are stored locally so Persian place/road names work without internet.
$FontsDir = Join-Path $Static 'fonts'
$FontTarget = Join-Path $FontsDir 'Noto Sans Regular'
$RequiredGlyphs = @('0-255.pbf', '1536-1791.pbf')
$FontsReady = $true
foreach ($Glyph in $RequiredGlyphs) {
    if (!(Test-Path (Join-Path $FontTarget $Glyph))) { $FontsReady = $false }
}
if (!$FontsReady) {
    $FontsZip = Join-Path $env:TEMP 'openmaptiles-fonts-v2.zip'
    $ExtractDir = Join-Path $env:TEMP 'openmaptiles-fonts-v2'
    if (Test-Path $ExtractDir) { Remove-Item $ExtractDir -Recurse -Force }
    Get-File 'https://github.com/openmaptiles/fonts/releases/download/v2.0/v2.0.zip' $FontsZip 'Noto Sans glyph files'
    Expand-Archive -Path $FontsZip -DestinationPath $ExtractDir -Force
    $FontSource = Get-ChildItem -Path $ExtractDir -Directory -Recurse | Where-Object {
        $_.Name -eq 'Noto Sans Regular' -or $_.Name -eq 'KlokanTech Noto Sans Regular' -or $_.Name -eq 'Klokantech Noto Sans Regular'
    } | Select-Object -First 1
    if (!$FontSource) {
        throw 'Noto Sans Regular font folder was not found in the downloaded archive.'
    }
    New-Item -ItemType Directory -Force -Path $FontTarget | Out-Null
    Get-ChildItem -Path $FontSource.FullName -Filter '*.pbf' -File | Copy-Item -Destination $FontTarget -Force
    foreach ($Glyph in $RequiredGlyphs) {
        if (!(Test-Path (Join-Path $FontTarget $Glyph))) {
            throw "Required glyph file $Glyph was not found after extraction."
        }
    }
    Remove-Item $ExtractDir -Recurse -Force
    Remove-Item $FontsZip -Force
} else {
    Write-Host 'Noto Sans glyph files already exist; skipping download.' -ForegroundColor Green
}

# Download the Iran Shortbread vector tiles package from the correct Geofabrik path.
Get-File 'https://download.geofabrik.de/asia/iran/iran-shortbread-1.0.mbtiles' (Join-Path $MapDir 'iran-shortbread.mbtiles') 'Iran offline map data (approximately 623 MB)'

Write-Host ''
Write-Host 'Offline map preparation completed.' -ForegroundColor Green
Write-Host 'You can now start the application with: uvicorn main:app'
