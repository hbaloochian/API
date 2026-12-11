$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Target = Join-Path $Root 'static\boundaries'
New-Item -ItemType Directory -Force -Path $Target | Out-Null

$Files = @(
    @{
        Url = 'https://maps.pispace.eu/data-download/?file=iran-boundary.geojson&set=iran'
        Path = (Join-Path $Target 'iran-boundary.geojson')
        Label = 'مرز کشور ایران'
    },
    @{
        Url = 'https://maps.pispace.eu/data-download/?file=iran-regions.geojson&set=iran'
        Path = (Join-Path $Target 'iran-provinces.geojson')
        Label = 'مرز ۳۱ استان ایران'
    }
)

foreach ($File in $Files) {
    Write-Host "دریافت $($File.Label) ..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri $File.Url -OutFile $File.Path
    $Json = Get-Content -Raw -Encoding UTF8 $File.Path | ConvertFrom-Json
    if ($Json.type -ne 'FeatureCollection' -or !$Json.features -or $Json.features.Count -lt 1) {
        throw "فایل دریافت‌شده معتبر نیست: $($File.Path)"
    }
    Write-Host "تأیید شد: $($File.Path)" -ForegroundColor Green
}
Write-Host ''
Write-Host 'مرز کشور و استان‌ها آماده است. سرور را اجرا یا دوباره راه‌اندازی کنید.' -ForegroundColor Green
